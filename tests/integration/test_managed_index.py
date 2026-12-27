import json
import sys
from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from collector.collector import run
from collector.run_lock import LOCK_KEY, acquire_collector_lock
from collector.spend_guard import SpendGuard
from collector.spend_state import SpendState
from collector.storage import Storage
from knowledge_base.__main__ import main


@pytest.fixture
def managed(s3, monkeypatch):
    for name, value in dict(
        STORAGE_PROVIDER="s3",
        INGESTION_PROVIDER="bedrock",
        VECTOR_PROVIDER="bedrock",
        S3_BUCKET="lake",
        REPOS="org/repo",
        KB_ID="kb",
        KB_DATA_SOURCE_ID="source",
    ).items():
        monkeypatch.setenv(name, value)
    agent = Mock()
    agent.exceptions.ConflictException = FileExistsError
    agent.start_ingestion_job.return_value = {"ingestionJob": {"ingestionJobId": "one"}}
    clients = {"s3": s3, "bedrock-agent": agent}
    monkeypatch.setitem(sys.modules, "boto3", SimpleNamespace(client=lambda name, **kwargs: clients[name]))
    spend = SpendState(s3, "lake")
    spend.write_pending_tokens(100)
    cfg = SimpleNamespace(kb_id="kb", kb_data_source_id="source", repos=["org/repo"], since_months=1)
    gh = Mock()
    gh.iter_pr_pages.return_value = []

    def collect():
        guard = SpendGuard(1, initial_tokens=spend.read_pending_tokens())
        return run(cfg, gh, Storage("lake", s3), guard, Mock(), agent, str, "2026-03-04T00:00:00Z", spend_state=spend)

    def status(value, failed=0):
        agent.get_ingestion_job.return_value = {
            "ingestionJob": {
                "ingestionJobId": "one",
                "status": value,
                "statistics": {"numberOfDocumentsFailed": failed},
            }
        }

    return SimpleNamespace(agent=agent, spend=spend, collect=collect, status=status)


def test_restart_status_and_newer_writes(managed, capsys):
    m = managed
    m.collect()
    assert m.spend.read_pending_tokens() == 0
    m.status("IN_PROGRESS")
    m.spend.write_pending_tokens(42)
    m.collect()
    main(["--retry"])
    assert m.agent.start_ingestion_job.call_count == 1
    m.status("COMPLETE")
    main([])
    assert "pending" in capsys.readouterr().out
    assert m.spend.read_pending_tokens() == 42
    main(["--retry"])
    assert m.agent.start_ingestion_job.call_count == 2
    assert m.spend.read_pending_tokens() == 0
    main([])
    main(["--retry"])
    assert m.agent.start_ingestion_job.call_count == 2
    assert "completed" in capsys.readouterr().out


@pytest.mark.parametrize(("status", "failed"), [("FAILED", 0), ("STOPPED", 0), ("COMPLETE", 1)])
def test_retry_terminal_failure_checks_budget(managed, monkeypatch, status, failed, capsys):
    m = managed
    m.collect()
    m.status(status, failed)
    main([])
    assert "failed" in capsys.readouterr().out
    monkeypatch.setenv("SPEND_LIMIT_USD", "0.000001")
    with pytest.raises(SystemExit):
        main(["--retry"])
    assert m.agent.start_ingestion_job.call_count == 1
    monkeypatch.setenv("SPEND_LIMIT_USD", "1")
    main(["--retry"])
    a, b = m.agent.start_ingestion_job.call_args_list
    assert a.kwargs["clientToken"] != b.kwargs["clientToken"]


def test_lost_response_reuses_token_and_preserves_newer_work(managed, s3):
    m = managed

    def timeout(**kwargs):
        state = json.loads(s3.objects["_checkpoints/_ingestion.json"])
        assert state["status"] == "pending"
        assert state["token"] == kwargs["clientToken"]
        raise TimeoutError

    m.agent.start_ingestion_job.side_effect = timeout
    with pytest.raises(TimeoutError):
        m.collect()
    m.spend.write_pending_tokens(135)
    m.agent.start_ingestion_job.side_effect = None
    main([])
    assert m.agent.start_ingestion_job.call_count == 1
    main(["--retry"])
    a, b = m.agent.start_ingestion_job.call_args_list
    assert a == b
    assert m.spend.read_pending_tokens() == 35
    assert LOCK_KEY not in s3.objects


def test_unknown_status_and_scope_and_lock(managed, monkeypatch, s3):
    m = managed
    m.collect()
    m.status("UNKNOWN")
    main(["--retry"])
    m.agent.get_ingestion_job.side_effect = TimeoutError
    with pytest.raises(SystemExit):
        main(["--retry"])
    assert LOCK_KEY not in s3.objects
    monkeypatch.setenv("REPOS", "other/name")
    with pytest.raises(SystemExit):
        main(["--retry"])
    monkeypatch.setenv("REPOS", "org/repo")
    acquire_collector_lock(s3, "lake", "other", datetime.now(UTC))
    with pytest.raises(SystemExit):
        main(["--retry"])
    assert LOCK_KEY in s3.objects
    assert m.agent.start_ingestion_job.call_count == 1
    assert m.agent.get_ingestion_job.call_count == 2


@pytest.mark.parametrize("already_reset", [False, True])
def test_restart_after_job_saved_before_spend_reset(managed, monkeypatch, s3, already_reset):
    m = managed
    write = m.spend.write_pending_tokens

    def fail_reset(n):
        if n == 0:
            if already_reset:
                write(0)
            raise OSError
        write(n)

    monkeypatch.setattr(m.spend, "write_pending_tokens", fail_reset)
    with pytest.raises(OSError):
        m.collect()
    assert m.spend.read_pending_tokens() == (0 if already_reset else 100)
    assert json.loads(s3.objects["_checkpoints/_ingestion.json"])["job_id"] == "one"
    m.status("COMPLETE")
    main(["--status"])
    main(["--retry"])
    assert m.spend.read_pending_tokens() == 0
    assert m.agent.start_ingestion_job.call_count == 1


def test_damaged_state_cannot_skip_budget(managed, s3):
    managed.collect()
    key = "_checkpoints/_ingestion.json"
    state = json.loads(s3.objects[key])
    del state["estimate"]
    s3.objects[key] = json.dumps(state).encode()
    managed.status("FAILED")
    with pytest.raises(SystemExit):
        main(["--retry"])
    assert managed.agent.start_ingestion_job.call_count == 1


@pytest.mark.parametrize("balance", [99, 101])
def test_unexpected_balance_preserved_after_interrupted_reset(managed, monkeypatch, balance):
    write = managed.spend.write_pending_tokens

    def fail_reset(n):
        if n == 0:
            raise OSError
        write(n)

    monkeypatch.setattr(managed.spend, "write_pending_tokens", fail_reset)
    with pytest.raises(OSError):
        managed.collect()
    write(balance)
    managed.status("COMPLETE")
    with pytest.raises(SystemExit):
        main(["--retry"])
    assert managed.spend.read_pending_tokens() == balance
    managed.agent.get_ingestion_job.assert_not_called()
    assert managed.agent.start_ingestion_job.call_count == 1
