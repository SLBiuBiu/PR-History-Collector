"""One Bedrock data source per bucket. All mutations require the collector lease."""

import json
from dataclasses import asdict, dataclass
from uuid import uuid4

from .bedrock import start_ingestion
from .spend_guard import SpendGuard

KEY = "_checkpoints/_ingestion.json"


@dataclass
class Ingestion:
    kb: str
    source: str
    repos: list[str]
    status: str = "idle"
    token: str = ""
    job_id: str = ""
    # Estimated retry cost includes failed work. Only reserved tokens are
    # still part of the collector's unsubmitted spend backlog.
    estimate: int = 0
    reserved: int = 0
    remaining: int = 0

    @classmethod
    def load(cls, store, kb, source, repos, *, collecting=False):
        raw = store.read(KEY)
        scope = {repo.lower() for repo in repos}
        if raw is None:
            return cls(kb, source, sorted(scope))
        data = json.loads(raw)
        job = cls(**data)
        if data.keys() != asdict(job).keys() or not isinstance(job.repos, list) or not job.repos:
            raise ValueError("Incomplete ingestion state")
        if (job.kb, job.source) != (kb, source) or job.status not in {
            "idle",
            "pending",
            "accepted",
            "submitted",
            "failed",
            "completed",
        }:
            raise ValueError("Invalid ingestion state or target")
        if any(type(n) is not int or n < 0 for n in (job.estimate, job.reserved, job.remaining)):
            raise ValueError("Invalid ingestion estimate")
        if job.status != "idle" and (not job.token or job.reserved > job.estimate):
            raise ValueError("Invalid pending ingestion")
        if job.status not in ("idle", "pending") and not job.job_id:
            raise ValueError("Missing ingestion job ID")
        if not collecting and not scope.issuperset(job.repos):
            raise ValueError("Ingestion outside REPOS")
        return job

    def save(self, store):
        store.write(KEY, json.dumps(asdict(self)).encode(), "application/json")

    def settle(self, spend):
        # If interrupted after saving the ID, finish this exact reset before
        # permitting further writes. Repeating the reset is safe under the lock.
        if self.status == "accepted":
            balance = spend.read_pending_tokens()
            if balance != self.remaining:
                if balance != self.reserved + self.remaining:
                    raise ValueError("Unexpected pending balance during ingestion settlement")
                spend.write_pending_tokens(self.remaining)
            self.status = "submitted"
            self.save(spend.store)

    def refresh(self, agent, spend):
        self.settle(spend)
        if self.status != "submitted":
            return
        result = agent.get_ingestion_job(knowledgeBaseId=self.kb, dataSourceId=self.source, ingestionJobId=self.job_id)[
            "ingestionJob"
        ]
        if result["ingestionJobId"] != self.job_id:
            raise ValueError("Mismatched ingestion job")
        status = result["status"]
        if status in ("FAILED", "STOPPED"):
            self.status = "failed"
        elif status == "COMPLETE":
            failures = result.get("statistics", {}).get("numberOfDocumentsFailed", 0)
            if type(failures) is not int or failures < 0:
                raise ValueError("Invalid ingestion statistics")
            self.status = "failed" if failures else "completed"
        else:
            return
        self.save(spend.store)

    def dispatch(self, agent, spend, backlog, limit, *, retry=False):
        if self.status == "submitted" or (not retry and self.status in ("pending", "failed")):
            return None
        if self.status == "completed" and not backlog:
            return None
        if self.status == "pending":
            if backlog < self.reserved:
                raise ValueError("Missing pending spend")
            prior = self.estimate - self.reserved
        else:
            prior = self.estimate if self.status == "failed" else 0
            self.estimate = prior + backlog
            self.reserved = backlog
            self.token = str(uuid4())
            self.job_id = ""
            self.status = "pending"
        SpendGuard(limit, initial_tokens=prior + backlog).check()
        self.save(spend.store)
        job_id = start_ingestion(agent, self.kb, self.source, self.token)
        if job_id is None:
            return None
        if not isinstance(job_id, str) or not job_id:
            raise ValueError("Missing ingestion job ID")
        self.job_id = job_id
        self.status = "accepted"
        self.remaining = backlog - self.reserved
        self.save(spend.store)
        self.settle(spend)
        return job_id
