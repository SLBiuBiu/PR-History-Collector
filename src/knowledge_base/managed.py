import os
from datetime import UTC, datetime
from uuid import uuid4

from collector.config import parse_spend_limit_usd
from collector.ingestion import Ingestion
from collector.run_lock import acquire_collector_lock, release_collector_lock
from collector.spend_state import SpendState
from core.history import History
from providers.storage import StorageConfig, aws_client


def reconcile(retry):
    cfg = StorageConfig.from_env()
    kb = os.environ["KB_ID"].strip()
    source = os.environ["KB_DATA_SOURCE_ID"].strip()
    if (
        os.getenv("STORAGE_PROVIDER") != "s3"
        or os.getenv("INGESTION_PROVIDER") != "bedrock"
        or any(not item or item.startswith("REPLACE") for item in (kb, source))
    ):
        raise ValueError("Bedrock requires managed ingestion")
    limit = parse_spend_limit_usd("SPEND_LIMIT_USD", os.getenv("SPEND_LIMIT_USD", "250"))
    history = History.from_env()
    s3 = history.store.client
    spend = SpendState(s3, cfg.s3_bucket)
    etag = acquire_collector_lock(s3, cfg.s3_bucket, uuid4().hex, datetime.now(UTC))
    if etag is None:
        raise RuntimeError("Collector in use")
    try:
        job = Ingestion.load(history.store, kb, source, history.repos)
        agent = aws_client("bedrock-agent", cfg.aws_region)
        job.refresh(agent, spend)
        backlog = spend.read_pending_tokens()
        if retry and (backlog or job.status in ("pending", "failed")):
            job.dispatch(agent, spend, backlog, limit, retry=True)
            backlog = spend.read_pending_tokens()
        print("pending" if backlog and job.status in ("completed", "idle") else job.status)
    finally:
        release_collector_lock(s3, cfg.s3_bucket, etag)
