from collections.abc import Iterator
from contextlib import AbstractContextManager
from typing import Protocol


class ObjectStore(Protocol):
    def iter_keys(self, prefix: str) -> Iterator[str]: ...
    def read(self, key: str) -> bytes | None: ...
    def write(self, key: str, data: bytes, content_type: str) -> None: ...
    def lease(self, org: str, repo: str, run_id: str) -> AbstractContextManager[bool]: ...


def repository_lock_key(org: str, repo: str) -> str:
    for name in (org, repo):
        if name in ("", ".", "..") or "/" in name or "\\" in name or "\0" in name:
            raise ValueError("Invalid repository name")
    return f"_checkpoints/_collector/{org.lower()}/{repo.lower()}.lock"


def directory_prefix(prefix: str) -> str:
    path = prefix.removesuffix("/")
    if "\\" in path or "\0" in path or any(part in ("", ".", "..") for part in path.split("/")):
        raise ValueError("Invalid object prefix")
    return path + "/"
