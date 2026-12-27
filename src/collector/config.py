from __future__ import annotations
import math
import os
import re
from dataclasses import dataclass, field
from urllib.parse import urlsplit


DEFAULT_AWS_REGION = "us-east-1"


class ConfigError(ValueError):
    pass


def _number(name: str, parse, raw: str):
    try:
        return parse(raw)
    except ValueError as exc:
        raise ConfigError(f"{name} must be a valid {parse.__name__}") from exc


def parse_spend_limit_usd(name: str, raw: str) -> float:
    try:
        value = float(raw)
    except ValueError:
        value = math.nan
    if not math.isfinite(value) or value <= 0:
        raise ConfigError(f"{name} must be a finite number greater than 0, got {raw[:40]!r}")
    return value


def _parse_repos(raw: str) -> list[str]:
    # Lazy import: repo_config imports ConfigError from this module.
    from collector.repo_config import parse_repo

    repos = []
    for entry in raw.split(","):
        if not entry.strip():
            continue
        try:
            org, repo = parse_repo(entry)
        except ConfigError as exc:
            raise ConfigError(f"REPOS: {exc}") from exc
        repos.append(f"{org}/{repo}")
    if not repos:
        raise ConfigError("REPOS must list at least one org/repo")
    return repos


def legacy_managed_env() -> bool:
    """Only the complete, unqualified legacy AWS configuration opts in to ingestion."""
    return all(key in os.environ for key in ("S3_BUCKET", "KB_ID", "KB_DATA_SOURCE_ID")) and not any(
        key in os.environ for key in ("STORAGE_PROVIDER", "INGESTION_PROVIDER", "DATA_DIR", "S3_ENDPOINT_URL")
    )


def _required(name: str) -> str:
    value = os.environ.get(name, "").strip()
    if not value:
        raise ConfigError(f"{name} is required")
    return value


def _endpoint(raw: str) -> str:
    try:
        url = urlsplit(raw)
        host = url.hostname or ""
        valid = (
            raw.isascii()
            and raw.isprintable()
            and not any(c in raw for c in " ?#@%\\")
            and url.path in ("", "/")
            and not url.netloc.endswith(":")
            and url.port != 0
            and (":" in host or re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9.-]*", host))
            and (url.scheme == "https" or (url.scheme == "http" and host in ("localhost", "127.0.0.1", "::1")))
        )
    except ValueError:
        valid = False
    if not valid:
        raise ConfigError("S3_ENDPOINT_URL must be a trusted HTTPS origin or local HTTP origin")
    return raw


def providers_from_env() -> tuple[str, str]:
    if legacy_managed_env():
        return "s3", "bedrock"
    env = os.environ
    storage = env.get("STORAGE_PROVIDER", "filesystem")
    ingestion = env.get("INGESTION_PROVIDER", "none")
    if storage not in ("filesystem", "s3"):
        raise ConfigError("STORAGE_PROVIDER must be filesystem or s3")
    if ingestion not in ("none", "bedrock"):
        raise ConfigError("INGESTION_PROVIDER must be none or bedrock")
    if storage == "filesystem":
        if ingestion != "none" or "S3_BUCKET" in env or "S3_ENDPOINT_URL" in env:
            raise ConfigError("STORAGE_PROVIDER must be s3 for S3 or Bedrock settings")
        if "DATA_DIR" in env:
            _required("DATA_DIR")
    elif "DATA_DIR" in env:
        raise ConfigError("DATA_DIR requires filesystem storage")
    if ingestion == "none" and ("KB_ID" in env or "KB_DATA_SOURCE_ID" in env):
        raise ConfigError("INGESTION_PROVIDER must be bedrock for knowledge base settings")
    if ingestion == "bedrock" and "S3_ENDPOINT_URL" in env:
        raise ConfigError("S3_ENDPOINT_URL cannot be used with Bedrock")
    return storage, ingestion


def parse_bedrock_id(name: str, raw: str) -> str:
    value = raw.strip()
    if not value or value.startswith("REPLACE"):
        raise ConfigError(f"{name} is empty or a placeholder ({value!r}); set it to the real Bedrock id")
    return value


def storage_options(storage: str) -> dict:
    if storage == "filesystem" and "DATA_DIR" in os.environ:
        _required("DATA_DIR")
    return dict(
        storage_provider=storage,
        data_dir=os.environ.get("DATA_DIR", "./data"),
        s3_endpoint_url=_endpoint(os.environ["S3_ENDPOINT_URL"]) if "S3_ENDPOINT_URL" in os.environ else None,
        s3_bucket=_required("S3_BUCKET") if storage == "s3" else "",
        aws_region=os.environ.get("AWS_REGION", DEFAULT_AWS_REGION),
    )


@dataclass
class Config:
    github_app_id: str
    github_installation_id: int
    github_private_key_pem: str = field(repr=False)
    repos: list[str]
    s3_bucket: str
    kb_id: str
    kb_data_source_id: str
    since_months: int = 36
    full_backfill: bool = False
    spend_limit_usd: float = 250.0
    aws_region: str = DEFAULT_AWS_REGION
    # True when REPOS was absent: main() fills `repos` from _config/repos.json.
    repos_from_lake: bool = False

    storage_provider: str = "s3"
    ingestion_provider: str = "bedrock"
    data_dir: str = "./data"
    s3_endpoint_url: str | None = None

    def __post_init__(self) -> None:
        if self.ingestion_provider == "none":
            return
        self.kb_id = parse_bedrock_id("KB_ID", self.kb_id)
        self.kb_data_source_id = parse_bedrock_id("KB_DATA_SOURCE_ID", self.kb_data_source_id)

    @classmethod
    def from_env(cls) -> "Config":
        storage, ingestion = providers_from_env()
        managed = ingestion == "bedrock"
        raw_repos = os.environ.get("REPOS") if managed else _required("REPOS")
        installation = _number("GITHUB_INSTALLATION_ID", int, _required("GITHUB_INSTALLATION_ID"))
        if installation <= 0:
            raise ConfigError("GITHUB_INSTALLATION_ID must be positive")
        # Preserve the legacy missing-secret KeyError used by managed startup monitoring.
        if legacy_managed_env() and "GITHUB_PRIVATE_KEY_PEM" not in os.environ:
            raise KeyError("GITHUB_PRIVATE_KEY_PEM")
        months = _number("SINCE_MONTHS", int, os.environ.get("SINCE_MONTHS", "36"))
        if months <= 0:
            raise ConfigError("SINCE_MONTHS must be positive")
        backfill = os.environ.get("FULL_BACKFILL", "false").lower()
        if backfill not in ("true", "false"):
            raise ConfigError("FULL_BACKFILL must be true or false")
        return cls(
            github_app_id=_required("GITHUB_APP_ID"),
            github_installation_id=installation,
            github_private_key_pem=_required("GITHUB_PRIVATE_KEY_PEM"),
            repos=[] if raw_repos is None else _parse_repos(raw_repos),
            ingestion_provider=ingestion,
            **storage_options(storage),
            kb_id=_required("KB_ID") if managed else "",
            kb_data_source_id=_required("KB_DATA_SOURCE_ID") if managed else "",
            since_months=months,
            full_backfill=backfill == "true",
            spend_limit_usd=parse_spend_limit_usd("SPEND_LIMIT_USD", os.environ.get("SPEND_LIMIT_USD", "250"))
            if managed
            else 250.0,
            repos_from_lake=raw_repos is None,
        )
