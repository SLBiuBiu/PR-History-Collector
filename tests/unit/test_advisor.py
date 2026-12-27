import json
from pathlib import Path
from textwrap import dedent

import pytest

from review_advisor import advisor


REPO = "example/widgets"
URL = "https://review.example.org/mcp"
SHA = "1" * 40
DOC = {
    "status": "ok",
    "generated_at": "2026-06-01",
    "rules_hash": "2" * 64,
    "rules": [{"rule": "Test rollback", "evidence_prs": [7, 9]}],
}


@pytest.fixture
def service(monkeypatch, tmp_path):
    pr = {"head": {"repo": {"full_name": REPO}, "sha": SHA}, "state": "open", "title": "Rollback @malicious"}
    event = tmp_path / "event.json"
    event.write_text(json.dumps({"pull_request": pr, "number": 3}))
    for key, value in {
        "GITHUB_EVENT_NAME": "pull_request_target",
        "GITHUB_EVENT_PATH": str(event),
        "GITHUB_REPOSITORY": REPO,
        "GITHUB_TOKEN": "gh-test",
        "MCP_URL": URL,
        "MCP_BEARER_TOKEN": "mcp-test",
    }.items():
        monkeypatch.setenv(key, value)
    state = {"docs": [DOC], "pr": pr, "comments": [], "writes": [], "calls": []}

    def request(url, token, method="GET", payload=None):
        state["calls"].append(url)
        if url == URL:
            assert token == "mcp-test"
            assert payload["params"] == {"name": "get_repo_rules", "arguments": {"repo": REPO}}
            docs = state["docs"]
            doc = docs.pop(0) if len(docs) > 1 else docs[0]
            return {"result": {"structuredContent": doc}}
        assert token == "gh-test" and url.startswith(f"https://api.github.com/repos/{REPO}/")
        if method != "GET":
            state["writes"].append((method, url, payload["body"]))
        elif url.endswith("/pulls/3"):
            return state["pr"]
        else:
            assert "/issues/3/comments?" in url
            return state["comments"]

    monkeypatch.setattr(advisor, "request", request)
    return state


def marked(body, author="github-actions[bot]"):
    return {"id": 15, "user": {"login": author, "type": "Bot"}, "body": body}


def test_advisor_create_repeat_change_and_retire(service):
    service["comments"] = [marked(advisor.MARKER + "\nspoof", "other[bot]")]
    advisor.main()
    method, url, body = service["writes"].pop()
    assert method == "POST" and url.endswith("/issues/3/comments")
    assert "Test rollback" in body and f"https://github.com/{REPO}/pull/7" in body
    assert "@malicious" not in body and SHA[:8] in body
    service["comments"].append(marked(body))
    advisor.main()
    assert not service["writes"]
    service["docs"] = [dict(DOC, rules_hash="a" * 64)]
    advisor.main()
    method, url, new = service["writes"].pop()
    assert method == "PATCH" and url.endswith("/issues/comments/15") and new != body
    service["docs"] = [{"status": "not_approved"}]
    advisor.main()
    assert "Test rollback" not in service["writes"].pop()[2]


@pytest.mark.parametrize(
    "docs",
    [
        [{"status": "not_approved"}],
        [dict(DOC, rules=[])],
        [dict(DOC, truncated=True)],
        [DOC, {"status": "not_approved"}],
        [DOC, dict(DOC, rules_hash="3" * 64)],
        [dict(DOC, rules=[{"rule": "Check", "evidence_prs": ["1) @team"]}])],
    ],
)
def test_advisor_missing_or_changed_approval(service, docs):
    service["docs"] = docs
    advisor.main()
    assert not service["writes"]


def test_advisor_malicious_text_and_ranking(service):
    rules = [{"rule": f"General guidance {i}", "evidence_prs": [i + 1]} for i in range(10)]
    rules.append({"rule": "Rollback`\n@team ![x](https://bad) <script>\u202e", "evidence_prs": [8]})
    service["docs"] = [dict(DOC, rules=rules)]
    advisor.main()
    body = service["writes"].pop()[2]
    assert "Rollback" in body and "General guidance 9" not in body
    assert all(x not in body for x in ("@team", "<script>", "\u202e", "`\n@", "![x]"))


def test_advisor_fork(service, monkeypatch):
    monkeypatch.setenv("GITHUB_REPOSITORY", "other/widgets")
    advisor.main()
    assert not service["calls"]


def test_advisor_stale_head(service):
    service["pr"]["head"]["sha"] = "a" * 40
    advisor.main()
    assert not service["writes"]


def test_advisor_unavailable(service, monkeypatch, capsys):
    def unavailable(*args, **kwargs):
        raise OSError("private error")

    monkeypatch.setattr(advisor, "request", unavailable)
    advisor.main()
    assert "private" not in str(capsys.readouterr())


def test_advisor_trusted_workflow():
    workflow = Path(".github/workflows/pr-review-advisor.yml").read_text()
    assert "checkout" not in workflow and "continue-on-error: true" in workflow
    assert "github.event.pull_request.head.repo.full_name == github.repository" in workflow
    embedded = dedent(workflow.split("<<'PY'\n", 1)[1]).removesuffix("PY\n")
    assert embedded == Path(advisor.__file__).read_text()
    assert "${{" not in embedded


def test_advisor_incomplete_comment_scan(service):
    service["comments"] = [marked("unrelated")] * 100
    advisor.main()
    assert not service["writes"]
    assert sum("/comments?" in url for url in service["calls"]) == 5


def test_advisor_insecure_endpoint(service, monkeypatch):
    monkeypatch.setenv("MCP_URL", "http://review.example.org/mcp")
    advisor.main()
    assert not service["calls"]


def test_advisor_http_contract(monkeypatch):
    from io import BytesIO

    monkeypatch.setenv("MCP_URL", URL)
    monkeypatch.setenv("MCP_BEARER_TOKEN", "test-value")
    result = {"result": {"structuredContent": DOC}}

    class Opener:
        def open(self, request, timeout):
            assert request.full_url == URL and request.method == "POST" and timeout == 10
            assert request.get_header("Authorization") == "Bearer test-value"
            assert request.get_header("Accept") == "application/json, text/event-stream"
            assert json.loads(request.data)["method"] == "tools/call"
            return BytesIO(json.dumps(result).encode())

    def opener(handler):
        assert handler.redirect_request() is None
        return Opener()

    monkeypatch.setattr(advisor, "build_opener", opener)
    assert advisor.guidance(REPO) == DOC
    result["padding"] = "x" * 2_000_000
    with pytest.raises(ValueError):
        advisor.guidance(REPO)
