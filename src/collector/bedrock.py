from __future__ import annotations
import logging

log = logging.getLogger(__name__)


def start_ingestion(agent_client, kb_id: str, data_source_id: str) -> str | None:
    try:
        resp = agent_client.start_ingestion_job(knowledgeBaseId=kb_id, dataSourceId=data_source_id)
    except agent_client.exceptions.ConflictException:
        log.warning("ingestion_skipped reason=conflict kb_id=%s", kb_id)
        return None
    return resp["ingestionJob"]["ingestionJobId"]
