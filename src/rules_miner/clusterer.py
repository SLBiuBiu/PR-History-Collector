from __future__ import annotations
from collections import defaultdict


def canonical(rule: str) -> str:
    return rule.casefold().rstrip(".!?")


def _confidence(support: int) -> str:
    if support >= 10:
        return "high"
    if support >= 5:
        return "medium"
    return "low"


def group_asks(asks: list[dict]) -> list[dict]:
    """Merge asks whose category and normalised wording match; no support floor."""
    groups: dict[tuple[str, str], dict] = {}
    for ask in asks:
        key = (ask["category"], canonical(ask["rule"]))
        group = groups.setdefault(key, {"category": ask["category"], "rule": ask["rule"], "prs": set()})
        group["prs"].update(int(n) for n in ask.get("pr_numbers", []))
    return list(groups.values())


def finalize_rules(groups: list[dict], min_support: int) -> list[dict]:
    merged = [g for g in groups if len(g["prs"]) >= min_support]
    merged.sort(key=lambda g: (-len(g["prs"]), g["category"], g["rule"]))

    counters: dict[str, int] = defaultdict(int)
    rules = []
    for g in merged:
        counters[g["category"]] += 1
        support = len(g["prs"])
        rules.append(
            {
                "id": f"{g['category']}-{counters[g['category']]}",
                "category": g["category"],
                "rule": g["rule"],
                "support": support,
                "evidence_prs": sorted(g["prs"]),
                "confidence": _confidence(support),
            }
        )
    return rules


def cluster_rules(asks: list[dict], min_support: int = 3) -> list[dict]:
    return finalize_rules(group_asks(asks), min_support)
