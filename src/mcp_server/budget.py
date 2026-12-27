"""Read-side limits that keep every MCP tool response small enough for an agent's context window."""

from __future__ import annotations
import json


MAX_RESPONSE_CHARS = 40_000
MAX_BODY_CHARS = 2_000
MAX_TOOL_DIFF_CHARS = 30_000
MAX_TOP_K = 10
MAX_SEARCH_HIT_CHARS = 1_500

# Fields kept when a response must be cut down to nothing but its identity.
_IDENTIFYING_KEYS = ("number", "title", "repo", "pr_number", "state", "status", "error", "merged_at")
# Headroom for the truncation markers added after shrinking.
_NOTE_RESERVE = 600
_MIN_SHRINKABLE_STR = 200


def truncate_text(text, limit: int = MAX_BODY_CHARS):
    if not isinstance(text, str) or len(text) <= limit:
        return text
    return f"{text[:limit]}…[truncated {len(text) - limit} chars]"


def _size(value) -> int:
    return len(json.dumps(value))


_ELEMENT_TRIM_THRESHOLD = 2_000


def _shrinkable(v) -> bool:
    return (isinstance(v, list) and bool(v)) or (isinstance(v, str) and len(v) > _MIN_SHRINKABLE_STR)


def _shrink_item(item):
    """Make one value smaller (halve its largest string or list); None when it cannot shrink."""
    if isinstance(item, str):
        return item[: len(item) // 2] if len(item) > _MIN_SHRINKABLE_STR else None
    if isinstance(item, list):
        return item[: len(item) // 2] if item else None
    if isinstance(item, dict):
        pool = [(k, v) for k, v in item.items() if _shrinkable(v) or isinstance(v, dict)]
        for key, value in sorted(pool, key=lambda kv: _size(kv[1]), reverse=True):
            smaller = _shrink_item(value)
            if smaller is not None:
                return dict(item, **{key: smaller})
    return None


def _shrink_list(items: list) -> list:
    # One oversized element is trimmed before whole elements are dropped, so it cannot wipe out the rest.
    idx = max(range(len(items)), key=lambda i: _size(items[i]))
    if _size(items[idx]) > _ELEMENT_TRIM_THRESHOLD:
        smaller = _shrink_item(items[idx])
        if smaller is not None:
            return items[:idx] + [smaller] + items[idx + 1 :]
    return items[: len(items) // 2]


def _shrink_dict(out: dict, limit: int) -> None:
    # Shrink the largest list or long string first; "diff" goes last as it is the thing the caller asked for.
    while _size(out) > limit:
        candidates = [(k, v) for k, v in out.items() if _shrinkable(v)]
        others = [(k, v) for k, v in candidates if k != "diff"]
        pool = others or candidates
        if not pool:
            # Keep identity plus every list key (emptied), so a caller never sees e.g. status ok without its rules.
            kept = {k: ([] if isinstance(v, list) else v) for k, v in out.items() if k in _IDENTIFYING_KEYS}
            for key in ("rules", "reviews", "review_threads", "conversation_comments", "collector_truncated"):
                if key in out:
                    kept[key] = []
            for key in ("diff", "diff_offset", "diff_chars", "diff_truncated", "next_diff_offset", "rules_hash"):
                if key in out:
                    kept[key] = out[key]
            kept.update({k: out[k] for k in ("generated_at",) if k in out})
            out.clear()
            out.update(kept)
            return
        key, value = max(pool, key=lambda kv: _size(kv[1]))
        # Drop whole rules only. Cutting an approved instruction can change its meaning.
        if isinstance(value, list) and key != "rules":
            out[key] = _shrink_list(value)
        else:
            out[key] = value[: len(value) // 2]


def apply_budget(value, hint: str, limit: int = MAX_RESPONSE_CHARS):
    """Guarantee the JSON form of a tool result is at most `limit` chars; mark and explain any trimming."""
    if _size(value) <= limit:
        return value
    note = f"Response exceeded {limit} chars and was trimmed. {hint}"
    if isinstance(value, list):
        items = list(value)
        sentinel = {"truncated": True, "truncation_note": note}
        while items and _size(items + [sentinel]) > limit:
            items = _shrink_list(items)
        return items + [sentinel]
    out = dict(value)
    previous = out.get("truncated")
    original_diff = out.get("diff")
    if isinstance(previous, list):
        out["collector_truncated"] = previous
    out["truncated"] = True
    _shrink_dict(out, max(limit - _NOTE_RESERVE, 0))
    out["truncated"] = True
    out["truncation_note"] = note
    if isinstance(original_diff, str) and "diff" in out and len(out["diff"]) < len(original_diff):
        out["diff_truncated"] = True
        out["next_diff_offset"] = out.get("diff_offset", 0) + len(out["diff"])
    return out if _size(out) <= limit else {"error": "response_too_large", "truncated": True}
