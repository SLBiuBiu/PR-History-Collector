import json
from unittest.mock import Mock

import pytest

from core.history import History
from mcp_server.server import make_tool_impls
from mcp_server.budget import apply_budget


@pytest.fixture
def history():
    return History(Mock(), ["example/lib", "example/ui", "sample/ui"])


def test_mcp_allowlist(history):
    lookup = Mock()
    tools = make_tool_impls(history, lookup)
    assert [item["name"] for item in tools["list_repos"]()] == list(history.repos)
    for repo in ("missing/lib", "ui", "lib/", "", "../ui", "example/ui/other"):
        for name, args in (
            ("search_pr_history", {"query": "patch"}),
            ("get_similar_prs", {"title": "patch", "files_changed": []}),
            ("get_repo_rules", {}),
            ("get_pr_record", {"pr_number": 3}),
        ):
            with pytest.raises(ValueError, match="repository"):
                tools[name](repo=repo, **args)
    assert not history.store.mock_calls
    lookup.assert_not_called()


def test_mcp_record(history, monkeypatch):
    monkeypatch.setenv("VECTOR_PROVIDER", "invalid")
    history.store.iter_keys.return_value = ["prs/org=example/repo=lib/year=2025/3.json"]
    diff = "🌱" * 31000
    bot = {"author": "robot[bot]", "body": "a" * 4000}
    record = dict(number=3, diff=diff, reviews=[bot], review_threads=[{"comments": [bot]}], truncated=["files"])
    history.store.read.return_value = json.dumps(record)
    tools = make_tool_impls(history)
    get = tools["get_pr_record"]
    assert "diff" not in get("LIB", 3)
    assert get("lib", 3)["bot_comments"]["count"] == 1
    assert get("lib", 3)["reviews"] == []
    assert "truncated" in get("lib", 3, include_bot_reviews=True)["reviews"][0]["body"]
    offset = 0
    pages = []
    while offset is not None:
        page = get("example/lib", 3, include_diff=True, diff_offset=offset)
        assert len(json.dumps(page)) <= 40000
        assert page["diff_offset"] == offset
        pages.append(page["diff"])
        offset = page["next_diff_offset"]
        assert offset is None or offset > page["diff_offset"]
    assert "".join(pages) == diff
    assert get("lib", 2)["error"] == "not_found"
    assert tools["get_repo_rules"]("lib") == {"status": "not_approved"}


def test_mcp_search(history):
    hit = dict(repo="example/lib", pr_number=3, score=1, text="a" * 5000)
    lookup = Mock(return_value=[hit, hit])
    history.record = Mock(return_value={"number": 3})
    tools = make_tool_impls(history, lookup)
    results = tools["search_pr_history"]("fix", "lib", 100)
    lookup.assert_called_once_with("example/lib", "fix", 10)
    assert "truncated" in results[0]["text"]
    assert len(tools["get_similar_prs"]("fix", ["file.py"], "lib")) == 1
    history.record.assert_called_once_with("example/lib", 3)
    lookup.side_effect = RuntimeError("private details")
    with pytest.raises(RuntimeError, match="^History lookup failed$"):
        tools["search_pr_history"]("fix", "lib")


def test_budget():
    result = apply_budget({"truncated": ["files"], "items": ["x" * 50000, "small"]}, "Try fewer.")
    assert result["truncated"] is True and result["collector_truncated"] == ["files"]
    assert result["items"][1] == "small"
    assert len(json.dumps(result)) <= 40000


def test_mcp_http(history, monkeypatch):
    pytest.importorskip("fastmcp")
    import pytest_socket

    pytest_socket.enable_socket()  # Replace the existing pytest guard with one permitting only UNIX sockets.
    pytest_socket.disable_socket(allow_unix_socket=True)  # asyncio wakeup socket pair
    from starlette.testclient import TestClient
    from mcp_server.server import create_app

    with pytest.raises(ValueError):
        create_app(history, " ")
    with TestClient(create_app(history, "testing"), base_url="http://127.0.0.1:8000") as client:
        assert client.get("/health").status_code == 401
        assert client.post("/mcp", headers={"Authorization": "Bearer wrong"}).status_code == 401
        client.headers.update({"Authorization": "Bearer testing", "Accept": "application/json, text/event-stream"})

        def rpc(method, **params):
            message = {"jsonrpc": "2.0", "id": 1, "method": method, "params": params}
            response = client.post("/mcp", json=message)
            assert response.status_code == 200
            return response.json()["result"]

        assert {item["name"] for item in rpc("tools/list")["tools"]} == set(make_tool_impls(history))
        listed = rpc("tools/call", name="list_repos", arguments={})
        assert listed["structuredContent"]["result"][0]["name"] == "example/lib"
        denied = rpc("tools/call", name="get_repo_rules", arguments={"repo": "denied/lib"})
        assert denied["isError"] is True and not history.store.mock_calls
        history.store.read.return_value = None
        result = rpc("tools/call", name="get_repo_rules", arguments={"repo": "lib"})
        assert result["structuredContent"] == {"status": "not_approved"}
        history.store.read.side_effect = RuntimeError("private details")
        failed = rpc("tools/call", name="get_repo_rules", arguments={"repo": "lib"})
        assert failed["isError"] and "private details" not in json.dumps(failed)
        doc = {"rules": [{"rule": "Test all input paths."}], "generated_at": "2025-01-01", "rules_hash": "abc"}
        monkeypatch.setattr("mcp_server.server.approved_rules", lambda history, repo: doc)
        approved = rpc("tools/call", name="get_repo_rules", arguments={"repo": "lib"})
        assert approved["structuredContent"] == {"status": "ok", **doc}


def test_budget_preserves_pagination_and_complete_rules():
    page = apply_budget({"number": 2, "diff": "test", "diff_offset": 12, "extra": {"a": "x" * 50000}}, "Retry.")
    assert page["diff"] == "test" and page["diff_offset"] == 12
    rules = [{"rule": "a" * 5000}] * 10
    result = apply_budget({"status": "ok", "rules": rules}, "Retry.")
    assert result["rules"] and all(item == rules[0] for item in result["rules"])


def test_mcp_rejects_secret_crossing_query_limit_before_lookup(history, monkeypatch):
    from knowledge_base import search_from_env

    monkeypatch.setenv("VECTOR_PROVIDER", "pgvector")
    adapter = Mock()
    adapter.lookup.return_value = []
    monkeypatch.setattr("knowledge_base.Index", lambda: adapter)
    lookup = search_from_env(history)
    tools = make_tool_impls(history, lookup)
    prefix = "fix\nFiles changed: "
    path = "x" * (4086 - len(prefix)) + "ghp_" + "z" * 30
    query = prefix + path
    with pytest.raises(ValueError):
        lookup("example/lib", query)
    with pytest.raises(RuntimeError):
        tools["search_pr_history"](query, "lib")
    with pytest.raises(RuntimeError):
        tools["get_similar_prs"]("fix", [path], "lib")
    adapter.lookup.assert_not_called()

    # The complete token ending exactly at the limit must still be redacted.
    tools["get_similar_prs"]("fix", [path[24:]], "lib")
    sent = adapter.lookup.call_args.args[1]
    assert sent.endswith("***REDACTED***") and "ghp_" not in sent
