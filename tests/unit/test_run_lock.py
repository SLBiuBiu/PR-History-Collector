import datetime as dt
import io
import json
from datetime import timedelta

from collector.run_lock import LOCK_KEY, acquire_collector_lock, release_collector_lock

UTC = dt.timezone.utc
NOW = dt.datetime(2026, 11, 28, 12, 0, tzinfo=UTC)


class FakeClientError(Exception):
    def __init__(self, code, status):
        super().__init__(code)
        self.response = {"Error": {"Code": code}, "ResponseMetadata": {"HTTPStatusCode": status}}


class FakeS3:
    def __init__(self):
        self.objects = {}  # key -> (body, etag)
        self._n = 0

    def put_object(self, Bucket, Key, Body, IfMatch=None, IfNoneMatch=None, **kw):
        if IfNoneMatch == "*" and Key in self.objects:
            raise FakeClientError("PreconditionFailed", 412)
        if IfMatch is not None and (Key not in self.objects or self.objects[Key][1] != IfMatch):
            raise FakeClientError("PreconditionFailed", 412)
        self._n += 1
        self.objects[Key] = (Body, f'"e{self._n}"')
        return {"ETag": f'"e{self._n}"'}

    def get_object(self, Bucket, Key):
        if Key not in self.objects:
            raise FakeClientError("NoSuchKey", 404)
        body, etag = self.objects[Key]
        return {"Body": io.BytesIO(body), "ETag": etag}

    def delete_object(self, Bucket, Key, IfMatch=None):
        if IfMatch is not None and self.objects.get(Key, (None, None))[1] != IfMatch:
            raise FakeClientError("PreconditionFailed", 412)
        del self.objects[Key]


def test_acquire_free_lock():
    s3 = FakeS3()
    etag = acquire_collector_lock(s3, "b", "run-1", NOW)
    assert etag == s3.objects[LOCK_KEY][1]
    body = json.loads(s3.objects[LOCK_KEY][0])
    assert body == {"run_id": "run-1", "acquired_at": "2026-11-28T12:00:00Z"}


def test_second_acquire_returns_none():
    s3 = FakeS3()
    assert acquire_collector_lock(s3, "b", "run-1", NOW)
    assert acquire_collector_lock(s3, "b", "run-2", NOW + timedelta(minutes=5)) is None
    assert json.loads(s3.objects[LOCK_KEY][0])["run_id"] == "run-1"


def test_stale_lock_is_taken_over():
    s3 = FakeS3()
    acquire_collector_lock(s3, "b", "run-1", NOW)
    etag = acquire_collector_lock(s3, "b", "run-2", NOW + timedelta(hours=26))
    assert etag == s3.objects[LOCK_KEY][1]
    assert json.loads(s3.objects[LOCK_KEY][0])["run_id"] == "run-2"


def test_unreadable_lock_is_treated_as_stale():
    s3 = FakeS3()
    s3.objects[LOCK_KEY] = (b"garbage", '"x"')
    assert acquire_collector_lock(s3, "b", "run-2", NOW)


def test_release_removes_lock_with_matching_etag():
    s3 = FakeS3()
    etag = acquire_collector_lock(s3, "b", "run-1", NOW)
    release_collector_lock(s3, "b", etag)
    assert LOCK_KEY not in s3.objects


def test_release_with_wrong_etag_does_not_raise_or_delete():
    s3 = FakeS3()
    acquire_collector_lock(s3, "b", "run-1", NOW)
    release_collector_lock(s3, "b", '"someone-else"')
    assert LOCK_KEY in s3.objects


def test_lock_held_23h_is_not_taken_over_but_26h_is():
    s3 = FakeS3()
    acquire_collector_lock(s3, "b", "run-1", NOW)
    assert acquire_collector_lock(s3, "b", "run-2", NOW + timedelta(hours=23)) is None
    assert acquire_collector_lock(s3, "b", "run-3", NOW + timedelta(hours=26))


def test_custom_key_and_miner_window_are_independent_of_the_collector_lock():
    from collector.run_lock import MINER_STALE_AFTER, miner_lock_key

    s3 = FakeS3()
    key = miner_lock_key("acme", "web")
    assert key == "_checkpoints/_miner/acme/web.lock"
    etag = acquire_collector_lock(s3, "b", "r1", NOW, MINER_STALE_AFTER, key)
    assert etag and key in s3.objects and LOCK_KEY not in s3.objects
    assert acquire_collector_lock(s3, "b", "r2", NOW + timedelta(hours=4), MINER_STALE_AFTER, key) is None
    assert acquire_collector_lock(s3, "b", "r3", NOW + timedelta(hours=6), MINER_STALE_AFTER, key)
    assert acquire_collector_lock(s3, "b", "r4", NOW) is not None  # collector lock free
    release_collector_lock(s3, "b", etag, key)


def test_release_failure_logs_only_exception_type(caplog):
    class BrokenS3(FakeS3):
        def delete_object(self, **kwargs):
            raise RuntimeError("private storage details")

    release_collector_lock(BrokenS3(), "b", "etag")
    assert "collector_lock_release_failed error=RuntimeError" in caplog.text
    assert "private storage details" not in caplog.text
