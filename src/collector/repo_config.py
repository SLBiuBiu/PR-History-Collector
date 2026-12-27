from __future__ import annotations
import json
import re
from dataclasses import dataclass, replace

from collector.config import ConfigError

REPOS_CONFIG_KEY = "_config/repos.json"
STATES = frozenset({"pending_backfill", "active"})
_NAME = re.compile(r"[a-z0-9._-]+")
_CONFLICT_CODES = frozenset({"PreconditionFailed", "ConditionalRequestConflict", "NoSuchKey"})
_MAX_ATTEMPTS = 3
_MAX_ORG = 39
_MAX_REPO = 100


class RepoConfigConflict(Exception):
    """The repo list changed (or vanished) between load and save."""


@dataclass(frozen=True)
class RepoEntry:
    org: str
    repo: str
    mine: bool
    state: str
    added_at: str
    added_by: str

    @property
    def full_name(self) -> str:
        return f"{self.org}/{self.repo}"


def parse_repo(entry: str) -> tuple[str, str]:
    text = entry.strip().lower()
    for prefix in ("https://github.com/", "github.com/"):
        if text.startswith(prefix):
            parts = text[len(prefix) :].split("/")
            org, repo = parts[0], parts[1] if len(parts) > 1 else ""
            break
    else:
        parts = text.split("/")
        if len(parts) != 2 or any(ch.isspace() for ch in text):
            raise ConfigError(f"repo {entry[:40]!r} must be exactly org/repo")
        org, repo = parts
    repo = repo.removesuffix(".git")
    if not _NAME.fullmatch(org) or not _NAME.fullmatch(repo) or not org.strip(".") or not repo.strip("."):
        raise ConfigError(f"repo {entry[:40]!r} must be exactly org/repo (letters, digits, '.', '_', '-')")
    if len(org) > _MAX_ORG or len(repo) > _MAX_REPO:
        raise ConfigError(f"repo {entry[:40]!r} is longer than GitHub allows")
    return org, repo


def _error_code(exc: Exception) -> tuple[str | None, int | None]:
    response = getattr(exc, "response", None) or {}
    code = response.get("Error", {}).get("Code")
    status = response.get("ResponseMetadata", {}).get("HTTPStatusCode")
    return code, status


def _is_missing(exc: Exception) -> bool:
    code, status = _error_code(exc)
    return code in ("NoSuchKey", "404") or status == 404


def _entry_from_json(raw) -> RepoEntry:
    try:
        org, repo = parse_repo(f"{raw['org']}/{raw['repo']}")
        state = raw["state"]
        mine = raw["mine"]
        added_at, added_by = raw["added_at"], raw["added_by"]
    except (KeyError, TypeError) as exc:
        raise ConfigError(f"{REPOS_CONFIG_KEY}: malformed entry {raw!r}") from exc
    if state not in STATES or not isinstance(mine, bool):
        raise ConfigError(f"{REPOS_CONFIG_KEY}: invalid state/mine in entry for {org}/{repo}")
    return RepoEntry(org, repo, mine, state, str(added_at), str(added_by))


def load_repo_config(s3, bucket: str) -> tuple[list[RepoEntry], str]:
    try:
        obj = s3.get_object(Bucket=bucket, Key=REPOS_CONFIG_KEY)
    except Exception as exc:
        if _is_missing(exc):
            raise ConfigError(f"{REPOS_CONFIG_KEY} not found in bucket {bucket!r}; Terraform must create it") from exc
        raise
    try:
        data = json.loads(obj["Body"].read())
        raw_repos = data["repos"]
    except (ValueError, KeyError, TypeError) as exc:
        raise ConfigError(f"{REPOS_CONFIG_KEY} is not valid JSON of the form {{'repos': [...]}}") from exc
    if not isinstance(raw_repos, list):
        raise ConfigError(f"{REPOS_CONFIG_KEY}: 'repos' must be a list")
    entries = [_entry_from_json(raw) for raw in raw_repos]
    names = [e.full_name for e in entries]
    dupes = sorted({n for n in names if names.count(n) > 1})
    if dupes:
        raise ConfigError(f"{REPOS_CONFIG_KEY}: duplicate entries {dupes}")
    return entries, obj["ETag"]


def save_repo_config(s3, bucket: str, entries: list[RepoEntry], etag: str | None, now_iso: str) -> str:
    body = {
        "repos": [
            {
                "org": e.org,
                "repo": e.repo,
                "mine": e.mine,
                "state": e.state,
                "added_at": e.added_at,
                "added_by": e.added_by,
            }
            for e in sorted(entries, key=lambda e: e.full_name)
        ],
        "updated_at": now_iso,
    }
    condition = {"IfMatch": etag} if etag is not None else {"IfNoneMatch": "*"}
    try:
        resp = s3.put_object(
            Bucket=bucket,
            Key=REPOS_CONFIG_KEY,
            Body=json.dumps(body, indent=2).encode("utf-8"),
            ContentType="application/json",
            **condition,
        )
    except Exception as exc:
        code, status = _error_code(exc)
        if code in _CONFLICT_CODES or status in (404, 409, 412):
            raise RepoConfigConflict(f"{REPOS_CONFIG_KEY} changed concurrently ({code})") from exc
        raise
    return resp["ETag"]


def set_repo_state(s3, bucket: str, org: str, repo: str, state: str, now_iso: str) -> bool:
    if state not in STATES:
        raise ConfigError(f"unknown repo state {state!r}")
    org, repo = org.lower(), repo.lower()
    for attempt in range(_MAX_ATTEMPTS):
        entries, etag = load_repo_config(s3, bucket)
        if not any(e.org == org and e.repo == repo for e in entries):
            return False
        updated = [replace(e, state=state) if (e.org == org and e.repo == repo) else e for e in entries]
        try:
            save_repo_config(s3, bucket, updated, etag, now_iso)
            return True
        except RepoConfigConflict:
            if attempt == _MAX_ATTEMPTS - 1:
                raise
    return False
