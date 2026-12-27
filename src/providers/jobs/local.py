import json
from dataclasses import asdict
from uuid import uuid4

from collector.collector import CollectionStats, collect_repositories
from collector.redact import redact
from collector.storage import Storage
from core.contracts import CollectionConfig, Source
from core.storage import ObjectStore


class LocalWorker:
    """Run sequentially in the caller, with durable state in the selected object store."""

    def __init__(self, store: ObjectStore):
        self.storage = Storage.from_store(store)

    def run(self, cfg: CollectionConfig, gh: Source, now_iso: str) -> dict:
        run_id = uuid4().hex
        stats = CollectionStats()

        def save(status: str) -> None:
            state = {"status": status, "repos": list(cfg.repos), "counts": asdict(stats)}
            self.storage.store.write(f"_runs/{run_id}.json", json.dumps(state).encode(), "application/json")

        save("running")
        status = "failed"
        try:
            collect_repositories(cfg, gh, self.storage, None, redact, now_iso, stats, run_id)
            if not stats.failed:
                status = "succeeded"
        finally:
            save(status)
        return {"run_id": run_id, "run_failed": stats.failed, **asdict(stats)}
