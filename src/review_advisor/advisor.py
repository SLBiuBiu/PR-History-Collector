"""Keep standalone. The trusted workflow embeds this file verbatim."""

import json
import os
import re
import unicodedata
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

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
    with build_opener(NoRedirect()).open(req, timeout=10) as response:
        raw = response.read(2_000_001)
        if len(raw) > 2_000_000:
            raise ValueError
        return json.loads(raw)


def guidance(repo):
    url = os.environ["MCP_URL"]
    parsed = urlsplit(url)
    if parsed.scheme != "https" or not parsed.hostname or parsed.username is not None:
        raise ValueError
    payload = {
        "jsonrpc": "2.0",
        "id": 1,
        "method": "tools/call",
        "params": {"name": "get_repo_rules", "arguments": {"repo": repo}},
    }
    result = request(url, os.environ["MCP_BEARER_TOKEN"], "POST", payload)["result"]
    doc = result["structuredContent"]
    if result.get("isError") or doc.get("truncated"):
        raise ValueError
    if doc["status"] == "not_approved":
        return None
    if doc["status"] != "ok" or not re.fullmatch("[a-f0-9]{64}", doc["rules_hash"]):
        raise ValueError
    if not isinstance(doc["rules"], list) or not doc["rules"]:
        raise ValueError
    return doc


def terms(text):
    return set(re.findall(r"\w{4,}", text.casefold())) - {"this", "that", "with", "from", "when"}


def checklist(repo, sha, title, doc):
    if doc is None:
        return f"{MARKER}\nNo approved review guidance is currently available."
    words = terms(title[:256])
    ranked = sorted(doc["rules"], key=lambda r: -len(words & terms(r["rule"])))
    lines = [
        MARKER,
        f"### Review checklist for `{sha[:12]}`",
        "Consider these approved practices where relevant. No code was analyzed.",
        "",
    ]
    for rule in ranked[:5]:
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
    body = checklist(repo, sha, pr["title"], doc)
    if previous and previous["body"] == body:
        return
    if guidance(repo) != doc:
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
