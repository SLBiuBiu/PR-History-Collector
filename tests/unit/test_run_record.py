import datetime as dt
import json

import pytest

from collector.config import ConfigError
from collector.run_record import (
    RunRecorder,
    billed_multiplier,
    estimate_haiku_cost,
    new_run_id,
    recorder_from_env,
)

UTC = dt.timezone.utc


def _recorder(s3, now_fn=lambda: "2026-11-28T10:00:00Z"):
    return RunRecorder(
        s3,
        "bkt",
        run_id="rid",
        kind="mine",
        repos=["o/r"],
        trigger="cron",
        job_name="job-1",
        now_fn=now_fn,
    )


def _finish_kwargs(**over):
    kw = dict(
        counts={"prs": 3},
        input_tokens=10,
        output_tokens=5,
        est_cost_usd=0.01,
        cost_basis="haiku_usage",
    )
    kw.update(over)
    return kw


def test_new_run_id_format():
    now = dt.datetime(2026, 11, 28, 10, 0, 0, tzinfo=UTC)
    assert new_run_id("mine", now, "abc123") == "20261128T100000Z-mine-abc123"
    rid = new_run_id("mine", now)
    assert rid.startswith("20261128T100000Z-mine-") and len(rid.rsplit("-", 1)[1]) == 6


def test_estimate_haiku_cost():
    assert estimate_haiku_cost(1_000_000, 1_000_000, 1.0) == pytest.approx(0.66)
    assert estimate_haiku_cost(1_000_000, 1_000_000, 2.0) == pytest.approx(1.32)


def test_billed_multiplier_default_and_invalid():
    assert billed_multiplier(None) == 4.25
    assert billed_multiplier("  ") == 4.25
    assert billed_multiplier("2.5") == 2.5
    for bad in ("nan", "inf", "0", "-1", "abc"):
        with pytest.raises(ConfigError):
            billed_multiplier(bad)


def test_start_then_finish_writes_full_record(s3):
    rec = _recorder(s3)
    rec.start()
    started = json.loads(s3.objects["_runs/rid.json"])
    assert started["status"] == "running"
    assert started["started_at"] == "2026-11-28T10:00:00Z"
    assert started["ended_at"] is None

    rec.finish("succeeded", **_finish_kwargs())
    final = json.loads(s3.objects["_runs/rid.json"])
    assert set(final) == {
        "run_id",
        "kind",
        "repos",
        "trigger",
        "job_name",
        "status",
        "started_at",
        "ended_at",
        "counts",
        "input_tokens",
        "output_tokens",
        "est_cost_usd",
        "cost_basis",
        "error",
    }
    assert final["status"] == "succeeded"
    assert final["started_at"] == "2026-11-28T10:00:00Z"
    assert final["ended_at"] == "2026-11-28T10:00:00Z"
    assert final["counts"] == {"prs": 3}
    assert final["error"] is None
    assert s3.puts[-1]["ContentType"] == "application/json"


def test_finish_keeps_start_time_from_start(s3):
    times = iter(["2026-11-28T10:00:00Z", "2026-11-28T10:05:00Z"])
    rec = _recorder(s3, lambda: next(times))
    rec.start()
    rec.finish("failed", **_finish_kwargs())
    final = json.loads(s3.objects["_runs/rid.json"])
    assert final["started_at"] == "2026-11-28T10:00:00Z"
    assert final["ended_at"] == "2026-11-28T10:05:00Z"


def test_error_is_redacted_and_truncated(s3):
    rec = _recorder(s3)
    rec.start()
    err = RuntimeError("boom ghp_" + "a" * 36 + " " + "x" * 500)
    rec.finish("failed", **_finish_kwargs(), error=err)
    final = json.loads(s3.objects["_runs/rid.json"])
    assert "ghp_" not in final["error"]
    assert final["error"].startswith("RuntimeError: boom")
    assert len(final["error"]) <= 300


def test_writer_never_raises(caplog):
    class BoomS3:
        def put_object(self, **kw):
            raise RuntimeError("private storage details")

    rec = _recorder(BoomS3())
    with caplog.at_level("ERROR"):
        rec.start()
        rec.finish("failed", **_finish_kwargs(), error=ValueError("x"))
    assert caplog.text.count("run_record_write_failed run_id=rid error=RuntimeError") == 2
    assert "private storage details" not in caplog.text


def test_recorder_from_env_defaults(s3, monkeypatch):
    for k in ("RUN_ID", "TRIGGER", "JOB_NAME", "HOSTNAME"):
        monkeypatch.delenv(k, raising=False)
    now = dt.datetime(2026, 11, 28, 10, 0, 0, tzinfo=UTC)
    rec = recorder_from_env(s3, "bkt", "collect", ["o/r"], now)
    rec.start()
    ((key, body),) = s3.objects.items()
    data = json.loads(body)
    assert data["trigger"] == "cron" and data["job_name"] == ""
    assert "-collect-" in data["run_id"] and key == f"_runs/{data['run_id']}.json"
    assert data["started_at"].endswith("Z")


def test_recorder_from_env_overrides(s3, monkeypatch):
    monkeypatch.setenv("RUN_ID", "fixed")
    monkeypatch.setenv("TRIGGER", "manual")
    monkeypatch.delenv("JOB_NAME", raising=False)
    monkeypatch.setenv("HOSTNAME", "pod-1")
    now = dt.datetime(2026, 11, 28, 10, 0, 0, tzinfo=UTC)
    recorder_from_env(s3, "bkt", "mine", [], now).start()
    data = json.loads(s3.objects["_runs/fixed.json"])
    assert (data["trigger"], data["job_name"]) == ("manual", "pod-1")


@pytest.mark.parametrize("bad", ["../evil", "a/b", "x" * 129, "has space"])
def test_recorder_from_env_rejects_invalid_run_id(s3, monkeypatch, caplog, bad):
    monkeypatch.setenv("RUN_ID", bad)
    now = dt.datetime(2026, 11, 28, 10, 0, 0, tzinfo=UTC)
    with caplog.at_level("WARNING"):
        recorder_from_env(s3, "bkt", "collect", [], now).start()
    ((key, _),) = s3.objects.items()
    assert key.startswith("_runs/20261128T100000Z-collect-")
    assert "RUN_ID ignored" in caplog.text
    assert bad[:40] not in caplog.text


@pytest.mark.parametrize("bad", [float("nan"), float("inf")])
def test_finish_non_finite_cost_stored_as_null(s3, caplog, bad):
    rec = _recorder(s3)
    rec.start()
    with caplog.at_level("WARNING"):
        rec.finish("succeeded", **_finish_kwargs(est_cost_usd=bad))

    def _reject(c):
        raise ValueError(c)

    final = json.loads(s3.objects["_runs/rid.json"], parse_constant=_reject)  # strict JSON
    assert final["est_cost_usd"] is None and final["status"] == "succeeded"
    assert "est_cost_usd" in caplog.text


def test_finish_none_cost_stored_as_null(s3):
    rec = _recorder(s3)
    rec.start()
    rec.finish("succeeded", **_finish_kwargs(est_cost_usd=None))
    final = json.loads(s3.objects["_runs/rid.json"])
    assert final["est_cost_usd"] is None and final["status"] == "succeeded"
