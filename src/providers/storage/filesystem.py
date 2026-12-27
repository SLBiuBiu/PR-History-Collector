import fcntl
import os
import secrets
import stat
from collections.abc import Iterator
from contextlib import ExitStack, contextmanager, suppress
from pathlib import Path

from core.storage import directory_prefix, repository_lock_key


def _require_private_directory(info: os.stat_result) -> None:
    if info.st_uid != os.geteuid() or info.st_mode & 0o077:
        raise PermissionError("Storage directories must belong to the current user and deny group and other access")


class FileStore:
    def __init__(self, root: str | Path):
        self.root = Path(root).absolute()
        self.root.mkdir(mode=0o700, parents=True, exist_ok=True)
        info = self.root.lstat()
        if stat.S_ISLNK(info.st_mode):
            raise ValueError("Storage root must not be a symlink")
        _require_private_directory(info)

    @contextmanager
    def _parent(self, key: str, *, create: bool) -> Iterator[tuple[int, str]]:
        parts = key.split("/")
        if "\\" in key or "\0" in key or any(part in ("", ".", "..") for part in parts):
            raise ValueError("Invalid object key")
        # Anchor every lookup to its opened parent so swapping a directory for a
        # symlink between operations cannot redirect an access outside the store.
        flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
        with ExitStack() as stack:
            parent = os.open(self.root, flags)
            stack.callback(os.close, parent)
            _require_private_directory(os.fstat(parent))
            for part in parts[:-1]:
                if create:
                    with suppress(FileExistsError):
                        os.mkdir(part, mode=0o700, dir_fd=parent)
                parent = os.open(part, flags, dir_fd=parent)
                stack.callback(os.close, parent)
                _require_private_directory(os.fstat(parent))
            yield parent, parts[-1]

    def iter_keys(self, prefix: str) -> Iterator[str]:
        prefix = directory_prefix(prefix)
        with ExitStack() as stack:
            try:
                parent, _ = stack.enter_context(self._parent(prefix + "_", create=False))
                names = os.listdir(parent)
            except FileNotFoundError:
                return
            for name in names:
                try:
                    info = os.lstat(name, dir_fd=parent)
                except FileNotFoundError:
                    # A concurrent writer may have renamed its temporary file.
                    continue
                if stat.S_ISDIR(info.st_mode):
                    yield from self.iter_keys(prefix + name)
                elif stat.S_ISREG(info.st_mode):
                    yield prefix + name
                else:
                    raise ValueError("Expected a regular file or directory")

    def read(self, key: str) -> bytes | None:
        try:
            with self._parent(key, create=False) as (parent, name):
                fd = os.open(name, os.O_RDONLY | os.O_NOFOLLOW, dir_fd=parent)
                with os.fdopen(fd, "rb") as stream:
                    return stream.read()
        except FileNotFoundError:
            return None

    def write(self, key: str, data: bytes, content_type: str) -> None:
        with self._parent(key, create=True) as (parent, name):
            with suppress(FileNotFoundError):
                if stat.S_ISLNK(os.lstat(name, dir_fd=parent).st_mode):
                    raise ValueError("Object must not be a symlink")
            temp = f".{secrets.token_hex(16)}.tmp"
            fd = os.open(temp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600, dir_fd=parent)
            try:
                with os.fdopen(fd, "wb") as stream:
                    stream.write(data)
                    stream.flush()
                    os.fsync(stream.fileno())
                os.replace(temp, name, src_dir_fd=parent, dst_dir_fd=parent)
                os.fsync(parent)
            except BaseException:
                with suppress(FileNotFoundError):
                    os.unlink(temp, dir_fd=parent)
                raise

    @contextmanager
    def lease(self, org: str, repo: str, run_id: str) -> Iterator[bool]:
        with self._parent(repository_lock_key(org, repo), create=True) as (parent, name):
            fd = os.open(name, os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW, 0o600, dir_fd=parent)
        # Keep the inode across runs. Closing the descriptor releases the lock.
        try:
            try:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                yield False
            else:
                yield True
        finally:
            os.close(fd)
