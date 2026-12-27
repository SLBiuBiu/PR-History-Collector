import os
from itertools import batched

from providers import ai
from .clusterer import group_asks, finalize_rules
from .consolidate import consolidate_groups
from .extractor import extract_asks


def require_model():
    model = ai.generator_from_env()
    if model is None:
        raise ValueError("Set AI_PROVIDER to enable mining")
    return model


def mine_records(model, records) -> list[dict]:
    size = int(os.getenv("MINER_BATCH_SIZE", "20"))
    support = int(os.getenv("MIN_SUPPORT", "3"))
    consolidate = os.getenv("CONSOLIDATE_RULES", "true").lower()
    if not 1 <= size <= 20 or support < 1 or consolidate not in ("true", "false"):
        raise ValueError("Invalid miner settings")
    asks = []
    for batch in batched(records, size):
        asks.extend(extract_asks(model, list(batch)))
    groups = group_asks(asks)
    if consolidate == "true":
        groups = consolidate_groups(model, groups)
    rules = finalize_rules(groups, support)
    if not rules:
        raise ValueError("No supported rules")
    return rules
