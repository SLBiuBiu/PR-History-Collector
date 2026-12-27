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
MAX_BATCHES = 4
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


def added_rows(patch):
    line = None
    for row in patch.split("\n"):
        header = re.match(r"^@@ -[0-9]+(?:,[0-9]+)? \+([0-9]{1,8})(?:,[0-9]+)? @@", row)
        if header:
            line = int(header[1])
        elif line is not None and row.startswith((" ", "+")):
            if row.startswith("+") and 0 < line < 100_000_000:
                yield line, row
            line += 1


def added_lines(patch):
    return {line for line, _ in added_rows(patch)}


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


MISSING = "Some file patches were missing."
TRUNCATED = "Review coverage was truncated by input or batch limits."
FAILED = "Some review batches failed."
CONTEXT = "Commit or file lookup failed."
NOTICES = (MISSING, TRUNCATED, FAILED, CONTEXT)


def patch_parts(change, expanded, notices):
    patch = change.get("patch")
    if not patch:
        notices.add(MISSING)
        return
    if not 0 < len(change["filename"]) <= MAX_PATH_CHARS:
        notices.add(TRUNCATED)
        return
    added = added_lines(patch)
    if change.get("additions", len(added)) > len(added):
        notices.add(TRUNCATED)
    if not added:
        return
    if len(patch) <= MAX_PATCH_CHARS:
        yield patch
        return
    # Never separate a multiline private key from its opening delimiter.
    if not expanded or "PRIVATE KEY-----" in patch:
        notices.add(TRUNCATED)
        return

    # Reframe contiguous additions as independent hunks. Never slice a source
    # line, or let diff-looking user content reset the new-file line counter.
    start = size = 0
    rows = []
    for line, row in added_rows(patch):
        if rows and (line != start + len(rows) or size + len(row) + 40 > MAX_PATCH_CHARS):
            yield f"@@ -0,0 +{start},{len(rows)} @@\n" + "\n".join(rows)
            rows = []
            size = 0
        if len(row) + 40 > MAX_PATCH_CHARS:
            notices.add(TRUNCATED)
            continue
        if not rows:
            start = line
        rows.append(row)
        size += len(row) + 1
    if rows:
        yield f"@@ -0,0 +{start},{len(rows)} @@\n" + "\n".join(rows)


def review_batches(changes, expanded, notices):
    batches = [[]]
    remaining = MAX_PATCH_CHARS
    for change in changes:
        for patch in patch_parts(change, expanded, notices):
            if len(patch) > remaining or len(batches[-1]) == MAX_FILES:
                if not expanded:
                    notices.add(TRUNCATED)
                    continue
                if len(batches) == MAX_BATCHES:
                    notices.add(TRUNCATED)
                    return batches
                batches.append([])
                remaining = MAX_PATCH_CHARS
            batches[-1].append(dict(filename=change["filename"], patch=patch))
            remaining -= len(patch)
    return batches if batches[0] else []


def commit_subjects(github, number, pr, notices):
    subjects = []
    try:
        commits = github(f"pulls/{number}/commits?per_page=10")
        if pr.get("commits", len(commits)) > 10:
            notices.add(TRUNCATED)
        for entry in commits[:10]:
            subject = entry["commit"]["message"].partition("\n")[0]
            if len(subject) <= 2048:
                subjects.append(subject)
            else:
                notices.add(TRUNCATED)
    except Exception:
        notices.add(CONTEXT)
    return subjects


def review(batches, repo, doc, notices, **extra):
    references = []
    seen = set()
    for files in batches:
        try:
            result = mcp("review_changes", repo=repo, rules_hash=doc["rules_hash"], files=files, **extra)
            findings = checked_findings(result["findings"], files, len(doc["rules"]))
        except Exception:
            notices.add(FAILED)
            continue
        for rule, index, line in findings:
            if rule in seen:
                continue
            if len(references) == 5:
                notices.add(TRUNCATED)
                break
            seen.add(rule)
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

    notices = set()
    expanded = os.getenv("ENABLE_EXPANDED_REVIEW") == "true"

    @cache
    def changes():
        return github(f"pulls/{number}/files?per_page={MAX_FILES}")[:MAX_FILES]

    def review_files():
        try:
            files = list(changes())
        except Exception:
            notices.add(CONTEXT)
            return []
        total = pr.get("changed_files")
        if expanded:
            for page in range(2, MAX_BATCHES + 1):
                if len(files) < MAX_FILES * (page - 1) or total is not None and len(files) >= total:
                    break
                try:
                    files.extend(github(f"pulls/{number}/files?per_page={MAX_FILES}&page={page}")[:MAX_FILES])
                except Exception:
                    notices.add(CONTEXT)
                    break
        if (total is not None and len(files) != total) or (total is None and len(files) == MAX_BATCHES * MAX_FILES):
            notices.add(TRUNCATED)
        return files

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
        mode = "expanded" if expanded else "bounded"
        snapshot = f"\n\n<!-- pr-history-collector:review:v3 {mode} {sha} {base} {doc['rules_hash']} "
        _, found, cached = old_body.partition(snapshot)
        try:
            if found and cached.endswith(" -->"):
                references, flags = json.loads(cached.removesuffix(" -->"))
                if not isinstance(flags, list) or any(flag not in (MISSING, TRUNCATED) for flag in flags):
                    raise ValueError
                notices.update(flags)
            else:
                batches = review_batches(review_files(), expanded, notices)
                extra = {}
                if expanded and batches:
                    extra["commits"] = commit_subjects(github, number, pr, notices)
                references = review(batches, repo, doc, notices, **extra)
            locations = review_links(repo, number, doc, references)
            if not notices.intersection({FAILED, CONTEXT}):
                stamp = snapshot + json.dumps([references, sorted(notices)]) + " -->"
        except Exception:
            # An uncached fallback permits another attempt on the next event.
            locations = []
            warn("AI review failed. Falling back to title matching. Check MCP, model access and budget.")
    body = checklist(repo, sha, pr["title"], doc, locations)
    if notices:
        notice = " ".join(n for n in NOTICES if n in notices)
        warn(notice)
        body += "\n\n" + notice
    body += stamp + section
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
