"""Keep standalone. The trusted workflow embeds this file verbatim."""

import hashlib
import json
import os
import re
import unicodedata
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


def review(github, repo, number, doc):
    files = []
    remaining = MAX_PATCH_CHARS
    for change in github(f"pulls/{number}/files?per_page={MAX_FILES}"):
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
    locations = []
    for rule, index, line in findings:
        # GitHub diff anchors identify the file without reproducing untrusted paths.
        digest = hashlib.sha256(files[index]["filename"].encode()).hexdigest()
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
    if not previous and doc is None:
        return
    pr = github(f"pulls/{number}")
    if pr["state"] != "open" or pr["head"]["sha"] != sha or pr["head"]["repo"]["full_name"] != repo:
        return
    locations = None
    stamp = ""
    if doc and doc.get("ai_review") is True and os.getenv("ENABLE_AI_REVIEW") == "true":
        base = pr["base"]["sha"]
        if not re.fullmatch("[0-9a-f]{40}", base):
            return
        snapshot = f"\n\n<!-- pr-history-collector:review:v1 {sha} {base} {doc['rules_hash']}"
        flagged = snapshot + " flagged -->"
        empty = snapshot + " empty -->"
        if previous and previous["body"].endswith(flagged):
            return
        if previous and previous["body"].endswith(empty):
            # Title edits can change checklist ranking without requiring another model call.
            locations = []
            stamp = empty
        else:
            try:
                locations = review(github, repo, number, doc)
                stamp = flagged if locations else empty
            except Exception:
                # An uncached fallback permits another attempt on the next event.
                locations = []
    body = checklist(repo, sha, pr["title"], doc, locations) + stamp
    if previous and previous["body"] == body:
        return
    if guidance(repo) != doc:
        return
    if locations is not None:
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
        # Network errors can contain secrets or attacker-controlled workflow commands.
        print("Review advisor skipped because guidance or GitHub data was unavailable or invalid.")


if __name__ == "__main__":
    main()
