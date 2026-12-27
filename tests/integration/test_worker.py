import json
from types import SimpleNamespace

import pytest

from collector.collector import run
from collector.github_client import DiffUnavailable
from collector.redact import PLACEHOLDER, redact
from collector.spend_guard import SpendGuard
from collector.storage import Storage
from providers.jobs.local import LocalWorker
from providers.storage.filesystem import FileStore
from test_collector import FakeAgent, FakeCW, FakeGH, FakeSpendState, _cfg, _node, _page

NOW = "2026-06-20T00:00:00Z"
SECRET = "ghp_" + "X" * 32
REPO = "example/widgets"


def config(*repos):
    return SimpleNamespace(repos=list(repos), since_months=12, full_backfill=False)


def test_local_pages_redacted_without_token_estimation(tmp_path, monkeypatch):
    monkeypatch.setattr("collector.collector.estimate_embedding_tokens", lambda *_: pytest.fail("unexpected estimate"))
    pages = [_page([_node(2, body=SECRET)], True), _page([_node(1)], end="C2")]
    gh = FakeGH({REPO: pages}, diff_text=SECRET)
    store = FileStore(tmp_path)
    states = []
    write = store.write

    def track(key, data, content_type):
        if key.startswith("_runs/"):
            states.append(json.loads(data))
        write(key, data, content_type)

    monkeypatch.setattr(store, "write", track)
    summary = LocalWorker(store).run(config(REPO), gh, NOW)
    assert summary["collected"] == 2 and not summary["run_failed"]
    assert [s["status"] for s in states] == ["running", "succeeded"]
    assert states[-1]["repos"] == [REPO]
    assert states[-1]["counts"]["collected"] == 2
    assert states[0]["ended_at"] is None
    assert states[-1]["started_at"] == NOW
    assert states[-1]["ended_at"] and states[-1]["kind"] == "collect"
    assert states[-1]["run_id"] == summary["run_id"]
    assert SECRET not in json.dumps([states, summary])
    for prefix, suffix in [("prs", "json"), ("kb", "md")]:
        data = store.read(f"{prefix}/org=example/repo=widgets/year=2026/2.{suffix}").decode()
        assert SECRET not in data and PLACEHOLDER in data


@pytest.mark.parametrize("failure", [OSError, KeyboardInterrupt])
def test_restart_retries_incomplete_record(tmp_path, caplog, failure):
    pages = [_page([_node(2, updated=NOW)], True), _page([_node(1)], end="C2")]

    class InterruptedStore(FileStore):
        def write(self, key, data, content_type):
            if key.endswith("/1.md"):
                raise failure(SECRET)
            super().write(key, data, content_type)

    worker = LocalWorker(InterruptedStore(tmp_path))
    gh = FakeGH({REPO: pages})
    if failure is KeyboardInterrupt:
        with pytest.raises(KeyboardInterrupt):
            worker.run(config(REPO), gh, NOW)
    else:
        summary = worker.run(config(REPO), gh, NOW)
        assert summary["run_failed"] and summary["repos_failed"] == 1
    (state,) = (tmp_path / "_runs").glob("*.json")
    assert json.loads(state.read_text())["status"] == "failed"
    assert SECRET not in caplog.text + state.read_text()
    store = FileStore(tmp_path)
    checkpoint = Storage.from_store(store).read_checkpoint("example", "widgets")
    assert checkpoint["resume_cursor"] == ("C1" if failure is KeyboardInterrupt else None)
    assert (checkpoint["watermark"] or "") <= pages[1]["nodes"][0]["updatedAt"]
    retry = FakeGH({REPO: pages[1:] if checkpoint["resume_cursor"] else pages})
    summary = LocalWorker(store).run(config(REPO), retry, NOW)
    assert retry.cursors_seen == [("example", "widgets", checkpoint["resume_cursor"])]
    assert not summary["run_failed"]
    assert store.read("kb/org=example/repo=widgets/year=2026/1.md")
    assert len(list((tmp_path / "_runs").glob("*.json"))) == 2


@pytest.mark.parametrize("managed", [False, True])
def test_busy_repo_does_not_block_other_repos(tmp_path, managed):
    store = FileStore(tmp_path)
    repos = [REPO, "example/other"]
    gh = FakeGH({"example/other": [_page([_node(1)])]})
    with store.lease("Example", "Widgets", "busy") as acquired:
        assert acquired
        if managed:
            summary = run(
                _cfg(repos),
                gh,
                Storage.from_store(store),
                SpendGuard(100),
                FakeCW(),
                FakeAgent(),
                redact,
                NOW,
                spend_state=FakeSpendState(),
            )
        else:
            summary = LocalWorker(store).run(config(*repos), gh, NOW)
    assert summary["run_failed"] and summary["repos_locked"] == 1
    assert summary["collected"] == 1
    assert gh.cursors_seen == [("example", "other", None)]


def test_source_failure_never_logs_raw_error(tmp_path, caplog):
    gh = FakeGH({REPO: RuntimeError(SECRET)})
    summary = LocalWorker(FileStore(tmp_path)).run(config(REPO), gh, NOW)
    assert summary["run_failed"] and summary["repos_failed"] == 1
    assert SECRET not in caplog.text + json.dumps(summary)


def test_diff_failure_reasons_stay_private(tmp_path, caplog):
    class MissingDiff(FakeGH):
        def get_diff(self, owner, repo, number):
            raise DiffUnavailable(SECRET)

        def get_pull_files_patch(self, owner, repo, number):
            raise DiffUnavailable(SECRET)

    gh = MissingDiff({REPO: [_page([_node(1)])]})
    summary = LocalWorker(FileStore(tmp_path)).run(config(REPO), gh, NOW)
    assert summary["diff_unavailable"] == 1
    assert SECRET not in caplog.text + json.dumps(summary)
