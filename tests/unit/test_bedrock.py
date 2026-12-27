import logging
import types
from unittest.mock import MagicMock

import pytest

from collector import metrics, bedrock


def test_emit_calls_put_metric_data():
    cw = MagicMock()
    metrics.emit(cw, "PRCollector", "EmbeddingSpendUSD", 12.5, "None")
    cw.put_metric_data.assert_called_once()
    kwargs = cw.put_metric_data.call_args.kwargs
    assert kwargs["Namespace"] == "PRCollector"
    assert kwargs["MetricData"][0]["MetricName"] == "EmbeddingSpendUSD"
    assert kwargs["MetricData"][0]["Value"] == 12.5
    assert kwargs["MetricData"][0]["Unit"] == "None"


def test_start_ingestion_returns_job_id():
    agent = MagicMock()
    agent.start_ingestion_job.return_value = {"ingestionJob": {"ingestionJobId": "job-1"}}
    job_id = bedrock.start_ingestion(agent, "kb-123", "ds-123")
    assert job_id == "job-1"
    agent.start_ingestion_job.assert_called_once_with(knowledgeBaseId="kb-123", dataSourceId="ds-123")


class Conflict(Exception):
    pass


class Validation(Exception):
    pass


class FakeAgent:
    exceptions = types.SimpleNamespace(ConflictException=Conflict)

    def __init__(self, exc=None):
        self.exc = exc

    def start_ingestion_job(self, **kw):
        if self.exc:
            raise self.exc
        return {"ingestionJob": {"ingestionJobId": "job-1"}}


def test_start_ingestion_conflict_is_skipped(caplog):
    with caplog.at_level(logging.WARNING, logger="collector.bedrock"):
        assert bedrock.start_ingestion(FakeAgent(Conflict()), "kb", "ds") is None
    assert "ingestion_skipped reason=conflict kb_id=kb" in caplog.text


def test_start_ingestion_other_errors_propagate():
    with pytest.raises(Validation):
        bedrock.start_ingestion(FakeAgent(Validation()), "kb", "ds")


def test_emit_many_single_call():
    cw = MagicMock()
    metrics.emit_many(cw, "PRCollector", [("RunFailed", 0.0, "Count"), ("EmbeddingSpendUSD", 1.5, "None")])
    md = cw.put_metric_data.call_args.kwargs["MetricData"]
    assert cw.put_metric_data.call_count == 1
    assert md == [
        {"MetricName": "RunFailed", "Value": 0.0, "Unit": "Count"},
        {"MetricName": "EmbeddingSpendUSD", "Value": 1.5, "Unit": "None"},
    ]


@pytest.mark.parametrize(
    ("publish", "args"),
    [(metrics.emit, ("RunFailed", 1.0)), (metrics.emit_many, ([("RunFailed", 1.0, "Count")],))],
)
def test_metric_errors_propagate(publish, args):
    cw = MagicMock()
    cw.put_metric_data.side_effect = RuntimeError("metric write failed")
    with pytest.raises(RuntimeError, match="metric write failed"):
        publish(cw, "PRCollector", *args)
