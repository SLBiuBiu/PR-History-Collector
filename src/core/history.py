import json
import os
import re
from collections.abc import Iterable, Iterator

from collector.repo_config import parse_repo
from core.storage import ObjectStore
from providers.storage import StorageConfig, make_store


def _canonical(repo: str) -> str:
    if not isinstance(repo, str) or repo.count("/") != 1 or not repo.isascii():
        raise ValueError("Expected owner/name")
    try:
        return "/".join(parse_repo(repo))
    except ValueError:
        raise ValueError("Expected owner/name") from None


class History:
    def __init__(self, store: ObjectStore, repos: Iterable[str]):
        self.store = store
        self.repos = tuple(dict.fromkeys(_canonical(repo) for repo in repos))
        if not self.repos:
            raise ValueError("REPOS must list at least one repository")

    @classmethod
    def from_env(cls) -> "History":
        repos = [entry for entry in os.environ.get("REPOS", "").split(",") if entry.strip()]
        if not repos:
            raise ValueError("REPOS is required")
        return cls(make_store(StorageConfig.from_env()), repos)

    def require(self, repo: str) -> str:
        canonical = _canonical(repo)
        if canonical not in self.repos:
            raise ValueError("Repository outside REPOS")
        return canonical

    def _records(self, repo: str, number: int | None) -> Iterator[dict]:
        owner, name = self.require(repo).split("/")
        prefix = f"prs/org={owner}/repo={name}/"
        pattern = re.compile(re.escape(prefix) + r"year=[0-9]{4}/([1-9][0-9]{0,18})\.json")
        for key in self.store.iter_keys(prefix):
            match = pattern.fullmatch(key)
            if not match or (number is not None and int(match[1]) != number):
                continue
            data = self.store.read(key)
            if data is None:
                continue
            record = json.loads(data)
            if (
                not isinstance(record, dict)
                or type(record.get("number")) is not int
                or record["number"] != int(match[1])
            ):
                raise ValueError("Record does not match its key")
            yield record

    def records(self, repo: str) -> Iterator[dict]:
        return self._records(repo, None)

    def record(self, repo: str, number: int) -> dict | None:
        if type(number) is not int or number < 1:
            raise ValueError("Invalid PR number")
        return next(self._records(repo, number), None)
