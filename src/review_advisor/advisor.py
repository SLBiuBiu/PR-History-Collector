"""Keep standalone. The trusted workflow embeds this file verbatim."""

import hashlib
import json
import os
import re
import unicodedata
from functools import cache
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

MAX_FILES = 10
MAX_PATCH_CHARS = 24000
MAX_PATH_CHARS = 256
MAX_RULES = 50
MARKER = "<!-- pr-history-collector:advisor:v1 -->"


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def request(url, token, method="GET", payload=None):
    if not token.strip():
        raise ValueError
    headers = {
        "Authorization": f"Bearer {token}",
        "Accept": "application/json, text/event-stream" if url == os.environ["MCP_URL"] else "application/json",
        "Content-Type": "application/json",
    }
    data = json.dumps(payload).encode() if payload else None
    req = Request(url, data=data, method=method, headers=headers)
    with build_opener(NoRedirect()).open(
        req, timeout=80 if payload and payload.get("params", {}).get("name") == "review_changes" else 10
    ) as response:
        raw = response.read(2_000_001)
        if len(raw) > 2_000_000:
            raise ValueError
        return json.loads(raw)


def mcp(name, **arguments):
    url = os.environ["MCP_URL"]
    parsed = urlsplit(url)
    if parsed.scheme != "https" or not parsed.hostname or parsed.username is not None:
        raise ValueError
    payload = {
        "jsonrpc": "2.0",
        "id": 1,
        "method": "tools/call",
        "params": {"name": name, "arguments": arguments},
    }
    result = request(url, os.environ["MCP_BEARER_TOKEN"], "POST", payload)["result"]
    doc = result["structuredContent"]
    if result.get("isError") or doc.get("truncated"):
        raise ValueError
    return doc


def guidance(repo):
    doc = mcp("get_repo_rules", repo=repo)
    if doc["status"] == "not_approved":
        return None
    if doc["status"] != "ok" or not re.fullmatch("[a-f0-9]{64}", doc["rules_hash"]):
        raise ValueError
    if not isinstance(doc["rules"], list) or not doc["rules"]:
        raise ValueError
    return doc


def terms(text):
    return set(re.findall(r"\w{4,}", text.casefold())) - {"this", "that", "with", "from", "when"}


def added_lines(patch):
    line = None
    added = set()
    for row in patch.split("\n"):
        header = re.match(r"^@@ -[0-9]+(?:,[0-9]+)? \+([0-9]{1,8})(?:,[0-9]+)? @@", row)
        if header:
            line = int(header[1])
        elif line is not None and row.startswith((" ", "+")):
            if row.startswith("+") and 0 < line < 100_000_000:
                added.add(line)
            line += 1
    return added


def checked_findings(findings, files, rule_count):
    if not isinstance(findings, list) or len(findings) > 5:
        raise ValueError
    seen = set()
    for item in findings:
        if not isinstance(item, list) or len(item) != 3 or any(type(n) is not int for n in item):
            raise ValueError
        rule, index, line = item
        if rule in seen or not 0 <= rule < min(rule_count, MAX_RULES) or not 0 <= index < len(files):
            raise ValueError
        if line not in added_lines(files[index]["patch"]):
            raise ValueError
        seen.add(rule)
    return findings


def warn(message):
    # Use fixed messages only. Exceptions can contain secrets and workflow commands.
    print(f"::warning title=PR review advisor::{message}")
    if summary := os.getenv("GITHUB_STEP_SUMMARY"):
        try:
            with open(summary, "a", encoding="utf-8") as stream:
                print(f"- **PR review advisor** {message}", file=stream)
        except OSError:
            pass


RELATED = "\n\n<!-- pr-history-collector:similar:v1 "


def similar_section(repo, number, pr, changes, previous):
    # Cache empty searches too. Both commits affect the changed paths.
    identity = [repo, number, pr["head"]["sha"], pr["base"]["sha"], pr["title"]]
    key = hashlib.sha256(json.dumps(identity).encode()).hexdigest()
    prefix = f"{key} -->"
    if previous.startswith(prefix):
        # Rebuild links from numbers only. Never forward arbitrary Markdown.
        numbers = [int(n) for n in re.findall(r"\[PR ([0-9]{1,19})\]", previous)]
        if len(numbers) > 3 or any(not 0 < n < 2**63 or n == number for n in numbers):
            raise ValueError
    else:
        paths = [f["filename"] for f in changes() if 0 < len(f["filename"]) <= MAX_PATH_CHARS]
        rows = mcp("get_similar_prs", repo=repo, title=pr["title"], files_changed=paths)["result"]
        if not isinstance(rows, list) or len(rows) > 5:
            raise ValueError
        numbers = []
        for row in rows:
            n = row["number"]
            if row.get("truncated") or row["repo"] != repo.lower() or type(n) is not int or not 0 < n < 2**63:
                raise ValueError
            if n != number and n not in numbers:
                numbers.append(n)
    links = [f"[PR {n}](https://github.com/{repo}/pull/{n})" for n in numbers[:3]]
    return RELATED + prefix + ("\nSimilar pull requests · " + ", ".join(links) if links else "")


def review(changes, repo, number, doc):
    files = []
    remaining = MAX_PATCH_CHARS
    for change in changes():
        patch = change.get("patch")
        name = change["filename"]
        if patch and len(patch) <= remaining and 0 < len(name) <= MAX_PATH_CHARS and added_lines(patch):
            files.append(dict(filename=name, patch=patch))
            remaining -= len(patch)
        if len(files) == MAX_FILES:
            break
    if not files:
        return []
    result = mcp("review_changes", repo=repo, rules_hash=doc["rules_hash"], files=files)
    findings = checked_findings(result["findings"], files, len(doc["rules"]))
    references = []
    for rule, index, line in findings:
        # GitHub diff anchors identify the file without reproducing untrusted paths.
        digest = hashlib.sha256(files[index]["filename"].encode()).hexdigest()
        references.append([rule, digest, line])
    return references


def review_links(repo, number, doc, references):
    # Reconstruct cached findings from approved text and bounded identifiers only.
    if not isinstance(references, list) or len(references) > 5:
        raise ValueError
    locations = []
    for rule, digest, line in references:
        if type(rule) is not int or not 0 <= rule < min(MAX_RULES, len(doc["rules"])):
            raise ValueError
        if not re.fullmatch("[a-f0-9]{64}", digest) or type(line) is not int or not 0 < line < 100_000_000:
            raise ValueError
        link = f"https://github.com/{repo}/pull/{number}/files#diff-{digest}R{line}"
        locations.append((doc["rules"][rule], f"[Changed file, line {line}]({link})"))
    return locations


def checklist(repo, sha, title, doc, locations=None):
    if doc is None:
        return f"{MARKER}\nNo approved review guidance is currently available."
    if locations:
        lines = [
            MARKER,
            f"### Potential issues for `{sha[:12]}`",
            "AI flagged these approved practices from selected patches. Verify each suggestion.",
            "",
        ]
    else:
        attempted = locations is not None
        words = terms(title[:256])
        ranked = sorted(doc["rules"], key=lambda r: -len(words & terms(r["rule"])))
        locations = [(rule, "") for rule in ranked[:5]]
        lines = [
            MARKER,
            f"### Review checklist for `{sha[:12]}`",
            "Consider these approved practices where relevant. No code was analyzed."
            if not attempted
            else "Consider these approved practices where relevant. This checklist uses title matching only.",
            "",
        ]
    for rule, location in locations:
        text, evidence = rule["rule"], rule["evidence_prs"]
        if not 1 <= len(text) <= 200 or not isinstance(evidence, list) or not evidence:
            raise ValueError
        # Keep rule text inside a single inline code span. Never render supplied URLs as links.
        text = "".join(c if unicodedata.category(c)[0] in "LNPS" else " " for c in text)
        text = text.translate(str.maketrans("`@<>!", "′＠＜＞！"))
        links = []
        for n in evidence[:3]:
            if type(n) is not int or not 0 < n < 2**63:
                raise ValueError
            links.append(f"[PR {n}](https://github.com/{repo}/pull/{n})")
        if location:
            links.insert(0, location)
        lines.append(f"- ` {text} ` — {', '.join(links)}")
    return "\n".join(lines + ["", f"Guidance snapshot `{doc['rules_hash']}`"])


def find_comment(github, path):
    for page in range(1, 6):
        comments = github(f"{path}?per_page=100&page={page}")
        if not isinstance(comments, list):
            raise ValueError
        for comment in comments:
            user = comment["user"]
            if (
                user
                and user["type"] == "Bot"
                and user["login"] == "github-actions[bot]"
                and comment["body"].startswith(MARKER + "\n")
            ):
                return comment
        if len(comments) < 100:
            return None
    raise ValueError  # Incomplete scan. Never assume a comment is absent.


def run():
    if os.environ["GITHUB_EVENT_NAME"] != "pull_request_target":
        return
    repo = os.environ["GITHUB_REPOSITORY"]
    if not re.fullmatch(r"[\w-]+/[\w.-]+", repo, re.ASCII) or repo.split("/")[1] in {".", ".."}:
        return
    with open(os.environ["GITHUB_EVENT_PATH"], "rb") as stream:
        event = json.loads(stream.read(1_000_000))
    number = event["number"]
    head = event["pull_request"]["head"]
    sha = head["sha"]
    if type(number) is not int or number < 1 or not re.fullmatch("[0-9a-f]{40}", sha):
        return
    if head["repo"]["full_name"] != repo:
        return

    def github(path, method="GET", payload=None):
        return request(f"https://api.github.com/repos/{repo}/{path}", os.environ["GITHUB_TOKEN"], method, payload)

    path = f"issues/{number}/comments"
    doc = guidance(repo)
    previous = find_comment(github, path)
    include_similar = os.getenv("ENABLE_SIMILAR_PRS") == "true"
    if not previous and doc is None and not include_similar:
        return
    pr = github(f"pulls/{number}")
    if pr["state"] != "open" or pr["head"]["sha"] != sha or pr["head"]["repo"]["full_name"] != repo:
        return

    @cache
    def changes():
        return github(f"pulls/{number}/files?per_page={MAX_FILES}")[:MAX_FILES]

    old_body, _, old_section = (previous["body"] if previous else "").partition(RELATED)
    section = ""
    if include_similar:
        try:
            section = similar_section(repo, number, pr, changes, old_section)
        except Exception:
            warn("Similar PR lookup failed. Check the vector provider, MCP access and search budget.")
    if not previous and doc is None and not section:
        return
    locations = None
    stamp = ""
    ai_requested = os.getenv("ENABLE_AI_REVIEW") == "true"
    if doc and ai_requested and doc.get("ai_review") is not True:
        warn("AI review unavailable. Check the MCP server opt-in and generation settings.")
    if doc and ai_requested and doc.get("ai_review") is True:
        base = pr["base"]["sha"]
        if not re.fullmatch("[0-9a-f]{40}", base):
            return
        snapshot = f"\n\n<!-- pr-history-collector:review:v2 {sha} {base} {doc['rules_hash']} "
        _, found, cached = old_body.partition(snapshot)
        try:
            if found and cached.endswith(" -->"):
                references = json.loads(cached.removesuffix(" -->"))
            else:
                references = review(changes, repo, number, doc)
            locations = review_links(repo, number, doc, references)
            stamp = snapshot + json.dumps(references) + " -->"
        except Exception:
            # An uncached fallback permits another attempt on the next event.
            locations = []
            warn("AI review failed. Falling back to title matching. Check MCP, model access and budget.")
    body = checklist(repo, sha, pr["title"], doc, locations) + stamp
    body += section
    if previous and previous["body"] == body:
        return
    if guidance(repo) != doc:
        return
    if locations is not None or include_similar or old_section:
        latest = github(f"pulls/{number}")
        if (
            latest["state"] != "open"
            or latest["head"]["sha"] != sha
            or latest["head"]["repo"]["full_name"] != repo
            or latest["title"] != pr["title"]
            or latest.get("base", {}).get("sha") != pr.get("base", {}).get("sha")
        ):
            return
    if previous:
        github(f"issues/comments/{int(previous['id'])}", "PATCH", {"body": body})
    else:
        github(path, "POST", {"body": body})


def main():
    try:
        run()
    except Exception:
        warn("Review skipped. Check the MCP endpoint, approved guidance and GitHub permissions.")


if __name__ == "__main__":
    main()
