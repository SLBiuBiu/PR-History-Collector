"""Single-writer portal snapshot. Consumers never fall back to an older scope."""

import json
import os

from core.history import History, _canonical

KEY = "_config/active.json"


def enabled():
    value = os.getenv("SHARED_REGISTRY", "false")
    if value not in {"true", "false"}:
        raise ValueError("SHARED_REGISTRY must be true or false")
    return value == "true"


def unique_fields(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError("Duplicate registry field")
    return result


def active_repos(store, *, mining=False):
    try:
        data = json.loads(store.read(KEY) or b"", object_pairs_hook=unique_fields)
        if not isinstance(data, dict) or data.keys() != {"version", "repos"}:
            raise ValueError
        if type(data["version"]) is not int or data["version"] != 1 or not isinstance(data["repos"], list):
            raise ValueError
        ceiling = {_canonical(r) for r in os.environ["REPOS"].split(",")} if "REPOS" in os.environ else None
        entries = {}
        for row in data["repos"]:
            if not isinstance(row, dict) or row.keys() != {"repo", "mine"} or type(row["mine"]) is not bool:
                raise ValueError
            repo = row["repo"]
            if _canonical(repo) != repo or repo in entries:
                raise ValueError
            entries[repo] = row["mine"]
    except Exception:
        raise ValueError("Shared repository registry unavailable or invalid") from None
    return [r for r, mine in entries.items() if (ceiling is None or r in ceiling) and (mine or not mining)]


class RegistryHistory(History):
    """Recheck membership on each MCP lookup, including History.require."""

    def __init__(self, store):
        self.store = store

    @property
    def repos(self):
        return tuple(active_repos(self.store))
