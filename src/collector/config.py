from __future__ import annotations
import math
import os
from dataclasses import dataclass, field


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

    def __post_init__(self) -> None:
        self.kb_id = self.kb_id.strip()
        self.kb_data_source_id = self.kb_data_source_id.strip()
        for env_name, value in (("KB_ID", self.kb_id), ("KB_DATA_SOURCE_ID", self.kb_data_source_id)):
            if not value or value.startswith("REPLACE"):
                raise ConfigError(f"{env_name} is empty or a placeholder ({value!r}); set it to the real Bedrock id")

    @classmethod
    def from_env(cls) -> "Config":
        raw_repos = os.environ.get("REPOS")
        return cls(
            github_app_id=os.environ["GITHUB_APP_ID"],
            github_installation_id=_number("GITHUB_INSTALLATION_ID", int, os.environ["GITHUB_INSTALLATION_ID"]),
            github_private_key_pem=os.environ["GITHUB_PRIVATE_KEY_PEM"],
            repos=[] if raw_repos is None else _parse_repos(raw_repos),
            s3_bucket=os.environ["S3_BUCKET"],
            kb_id=os.environ["KB_ID"],
            kb_data_source_id=os.environ["KB_DATA_SOURCE_ID"],
            since_months=_number("SINCE_MONTHS", int, os.environ.get("SINCE_MONTHS", "36")),
            full_backfill=os.environ.get("FULL_BACKFILL", "false").lower() == "true",
            spend_limit_usd=parse_spend_limit_usd("SPEND_LIMIT_USD", os.environ.get("SPEND_LIMIT_USD", "250")),
            aws_region=os.environ.get("AWS_REGION", DEFAULT_AWS_REGION),
            repos_from_lake=raw_repos is None,
        )
