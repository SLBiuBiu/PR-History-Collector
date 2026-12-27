from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime

from collector.run_lock import acquire_collector_lock, release_collector_lock
from core.storage import directory_prefix, repository_lock_key


class S3Store:
    def __init__(self, bucket: str, client):
        self.bucket = bucket
        self.client = client

    def iter_keys(self, prefix: str) -> Iterator[str]:
        prefix = directory_prefix(prefix)
        paginator = self.client.get_paginator("list_objects_v2")
        for page in paginator.paginate(Bucket=self.bucket, Prefix=prefix):
            for item in page.get("Contents", []):
                key = item["Key"]
                if key.startswith(prefix):
                    yield key

    def read(self, key: str) -> bytes | None:
        try:
            obj = self.client.get_object(Bucket=self.bucket, Key=key)
        except self.client.exceptions.NoSuchKey:
            return None
        return obj["Body"].read()

    def write(self, key: str, data: bytes, content_type: str) -> None:
        self.client.put_object(Bucket=self.bucket, Key=key, Body=data, ContentType=content_type)

    @contextmanager
    def lease(self, org: str, repo: str, run_id: str) -> Iterator[bool]:
        key = repository_lock_key(org, repo)
        etag = acquire_collector_lock(self.client, self.bucket, run_id, datetime.now(UTC), key=key)
        try:
            yield etag is not None
        finally:
            if etag is not None:
                release_collector_lock(self.client, self.bucket, etag, key=key)
