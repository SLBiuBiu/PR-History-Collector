import hashlib
import json
from contextlib import contextmanager
from datetime import UTC, datetime
from uuid import uuid4

from core.history import History
from .clusterer import cluster_rules
from .rule_text import CATEGORIES, MIN_RULE_CHARS, clean_rule_text, escape_md


def _render_md(org: str, repo: str, rules: list[dict], generated_at: str, content_hash: str) -> str:
    lines = [
        f"# Review rules — {org}/{repo}",
        "",
        f"Generated: {generated_at}",
        f"Rules hash: {content_hash}",
        f"Approve with: `rules-miner approve --repo {org}/{repo} --hash {content_hash}`",
        "",
    ]
    for r in rules:
        prs = ", ".join(str(n) for n in r["evidence_prs"])
        # One list line per rule. The model-written text is last, so it cannot pose as metadata, and it is
        # escaped so it cannot open its own block or markup.
        lines.append(
            f"- [{escape_md(r['id'])}] Category: {r['category']} | Support: {r['support']} "
            f"| Confidence: {r['confidence']} | PRs: {prs} | Rule: {escape_md(r['rule'])}"
        )
    lines.append("")
    return "\n".join(lines)


def prefix(repo):
    org, name = repo.split("/")
    return f"rules/org={org}/repo={name}/"


class RepositoryBusy(RuntimeError):
    pass


@contextmanager
def locked(history, repo):
    with history.store.lease(*history.require(repo).split("/"), uuid4().hex) as acquired:
        if not acquired:
            raise RepositoryBusy("Repository busy")
        yield


def _digest(repo, generated_at, rules):
    payload = json.dumps([repo, generated_at, rules], sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(payload.encode()).hexdigest()


def _markdown(doc):
    return _render_md(*doc["repo"].split("/"), doc["rules"], doc["generated_at"], doc["rules_hash"]).encode()


def write_candidate(history, repo, rules):
    """Called under the repository lease. Publish the canonical object last."""
    base = prefix(history.require(repo))
    if not _valid_rules(rules):
        raise ValueError("Invalid candidate")
    now = datetime.now(UTC).isoformat()
    doc = {
        "repo": repo,
        "generated_at": now,
        "rules": rules,
        "approved": False,
        "rules_hash": _digest(repo, now, rules),
    }
    # The convenience copy may lead rules.json during a crash. Readers always
    # follow the digest in rules.json to the immutable copy they verified.
    review = _markdown(doc)
    history.store.write(base + f"reviews/{doc['rules_hash']}.md", review, "text/markdown")
    history.store.write(base + "rules.md", review, "text/markdown")
    history.store.write(base + "rules.json", json.dumps(doc, indent=2).encode(), "application/json")
    return doc["rules_hash"]


def import_legacy(history: History, repo: str, doc: dict) -> str:
    """Reissue a local export under a new hash, ignoring all legacy approval metadata."""
    repo = history.require(repo)
    if not isinstance(doc, dict) or doc.get("repo") != repo or not _valid_rules(doc.get("rules")):
        raise ValueError("Invalid legacy rules")
    rules = doc["rules"]
    missing = {number for rule in rules for number in rule["evidence_prs"]}
    with locked(history, repo):
        for record in history.records(repo):
            missing.discard(record["number"])
            if not missing:
                break
        if missing:
            raise ValueError("Missing evidence PRs")
        return write_candidate(history, repo, rules)


def _valid_rules(rules):
    if not isinstance(rules, list) or not rules:
        return False
    asks = []
    fields = {"id", "category", "rule", "support", "confidence", "evidence_prs"}
    for rule in rules:
        if not isinstance(rule, dict) or set(rule) != fields:
            return False
        text = rule["rule"]
        numbers = rule["evidence_prs"]
        if (
            not isinstance(text, str)
            or len(text) < MIN_RULE_CHARS
            or clean_rule_text(text) != text
            or rule["category"] not in CATEGORIES
            or not isinstance(numbers, list)
            or any(type(n) is not int or n < 1 for n in numbers)
            or type(rule["support"]) is not int
        ):
            return False
        asks.append({"category": rule["category"], "rule": text, "pr_numbers": numbers})
    return rules == cluster_rules(asks, min_support=1)


def _verified(history, repo):
    base = prefix(repo)
    try:
        doc = json.loads(history.store.read(base + "rules.json") or b"{}")
        if (
            set(doc) == {"repo", "rules", "generated_at", "rules_hash", "approved"}
            and doc["repo"] == repo
            and doc["rules_hash"] == _digest(repo, doc["generated_at"], doc["rules"])
            and type(doc["approved"]) is bool
            and _valid_rules(doc["rules"])
            and _markdown(doc) == history.store.read(base + f"reviews/{doc['rules_hash']}.md")
        ):
            return doc
    except (ValueError, KeyError, TypeError, RecursionError):
        pass
    return {}


def approve_rules(history: History, repo: str, expected_hash: str):
    repo = history.require(repo)
    with locked(history, repo):
        doc = _verified(history, repo)
        if (
            not doc
            or doc["rules_hash"] != expected_hash
            or history.store.read(prefix(repo) + "rules.md") != _markdown(doc)
        ):
            raise ValueError("Review the current candidate and its hash")
        doc["approved"] = True
        base = prefix(repo)
        history.store.write(base + "approval.sha256", expected_hash.encode(), "text/plain")
        history.store.write(base + "rules.json", json.dumps(doc, indent=2).encode(), "application/json")


def approved_rules(history: History, repo: str) -> dict:
    repo = history.require(repo)
    doc = _verified(history, repo)
    if (
        doc.get("approved") is True
        and history.store.read(prefix(repo) + "approval.sha256") == doc["rules_hash"].encode()
    ):
        return doc
    return {}
