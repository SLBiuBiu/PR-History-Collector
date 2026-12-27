import io
import json

import pytest

from collector.config import ConfigError
from collector.repo_config import (
    REPOS_CONFIG_KEY,
    RepoConfigConflict,
    RepoEntry,
    load_repo_config,
    parse_repo,
    save_repo_config,
    set_repo_state,
)


class FakeClientError(Exception):
    def __init__(self, code, status=None):
        super().__init__(code)
        self.response = {"Error": {"Code": code}}
        if status is not None:
            self.response["ResponseMetadata"] = {"HTTPStatusCode": status}


class FakeS3:
    def __init__(self):
        self.objects = {}  # key -> (body bytes, etag)
        self.puts = 0
        self._n = 0

    def get_object(self, Bucket, Key):
        if Key not in self.objects:
            raise FakeClientError("NoSuchKey", 404)
        body, etag = self.objects[Key]
        return {"Body": io.BytesIO(body), "ETag": f'"{etag}"'}

    def put_object(self, Bucket, Key, Body, IfMatch=None, IfNoneMatch=None, **kw):
        if IfNoneMatch == "*" and Key in self.objects:
            raise FakeClientError("PreconditionFailed", 412)
        if IfMatch is not None:
            if Key not in self.objects:
                raise FakeClientError("404", 404)
            if f'"{self.objects[Key][1]}"' != IfMatch:
                raise FakeClientError("PreconditionFailed", 412)
        self.puts += 1
        self._n += 1
        self.objects[Key] = (Body, f"e{self._n}")
        return {"ETag": f'"e{self._n}"'}


def entry(org="acme", repo="web", state="active"):
    return RepoEntry(org, repo, True, state, "2026-01-01T00:00:00Z", "tester")


def test_parse_repo_normalises():
    assert parse_repo(" ExampleOrg/Foo ") == ("exampleorg", "foo")
    assert parse_repo("https://github.com/ExampleOrg/Foo/pulls") == ("exampleorg", "foo")
    assert parse_repo("github.com/Acme/Web") == ("acme", "web")


@pytest.mark.parametrize("raw", ["foo", "a/b/c", "a b/c", "https://gitlab.com/a/b", "", "a/b$"])
def test_parse_repo_rejects(raw):
    with pytest.raises(ConfigError):
        parse_repo(raw)


def test_load_missing_is_config_error():
    with pytest.raises(ConfigError, match="repos.json"):
        load_repo_config(FakeS3(), "b")


def test_load_rejects_duplicate_entries():
    s3 = FakeS3()
    e = {"org": "a", "repo": "b", "mine": True, "state": "active", "added_at": "x", "added_by": "y"}
    s3.objects[REPOS_CONFIG_KEY] = (json.dumps({"repos": [e, e]}).encode(), "e0")
    with pytest.raises(ConfigError, match="duplicate"):
        load_repo_config(s3, "b")


@pytest.mark.parametrize("body", [b"not json", b"[]", b'{"repos": [{"org": "a"}]}'])
def test_load_rejects_bad_shape(body):
    s3 = FakeS3()
    s3.objects[REPOS_CONFIG_KEY] = (body, "e0")
    with pytest.raises(ConfigError):
        load_repo_config(s3, "b")


def test_save_then_load_roundtrip():
    s3 = FakeS3()
    etag = save_repo_config(s3, "b", [entry("z", "q"), entry("acme", "web")], None, "2026-02-02T00:00:00Z")
    stored = json.loads(s3.objects[REPOS_CONFIG_KEY][0])
    assert [f"{r['org']}/{r['repo']}" for r in stored["repos"]] == ["acme/web", "z/q"]
    assert stored["updated_at"] == "2026-02-02T00:00:00Z"
    entries, loaded_etag = load_repo_config(s3, "b")
    assert loaded_etag == etag
    assert [e.full_name for e in entries] == ["acme/web", "z/q"]


def test_create_when_object_exists_is_conflict():
    s3 = FakeS3()
    save_repo_config(s3, "b", [entry()], None, "t")
    with pytest.raises(RepoConfigConflict):
        save_repo_config(s3, "b", [entry()], None, "t")


def test_save_with_stale_etag_raises_conflict():
    s3 = FakeS3()
    save_repo_config(s3, "b", [entry()], None, "t0")
    _, old = load_repo_config(s3, "b")
    entries, _ = load_repo_config(s3, "b")
    save_repo_config(s3, "b", entries + [entry("x", "y")], old, "t1")
    first_body = s3.objects[REPOS_CONFIG_KEY][0]
    with pytest.raises(RepoConfigConflict):
        save_repo_config(s3, "b", entries, old, "t2")
    assert s3.objects[REPOS_CONFIG_KEY][0] == first_body


def test_save_after_concurrent_delete_is_conflict():
    s3 = FakeS3()
    with pytest.raises(RepoConfigConflict):
        save_repo_config(s3, "b", [entry()], '"e1"', "t")


def test_set_repo_state_flips_and_reports_missing():
    s3 = FakeS3()
    save_repo_config(s3, "b", [entry(state="pending_backfill")], None, "t0")
    assert set_repo_state(s3, "b", "acme", "web", "active", "t1") is True
    entries, _ = load_repo_config(s3, "b")
    assert entries[0].state == "active"
    puts = s3.puts
    assert set_repo_state(s3, "b", "nope", "repo", "active", "t2") is False
    assert s3.puts == puts


def test_set_repo_state_retries_conflict_then_gives_up():
    s3 = FakeS3()
    save_repo_config(s3, "b", [entry(state="pending_backfill")], None, "t0")
    real_put = s3.put_object
    fails = {"n": 2}

    def flaky(**kw):
        if fails["n"] > 0 and kw.get("IfMatch"):
            fails["n"] -= 1
            raise FakeClientError("PreconditionFailed", 412)
        return real_put(**kw)

    s3.put_object = flaky
    assert set_repo_state(s3, "b", "acme", "web", "active", "t1") is True
    fails["n"] = 99
    with pytest.raises(RepoConfigConflict):
        set_repo_state(s3, "b", "acme", "web", "pending_backfill", "t2")


def test_parse_repo_strips_dot_git_suffix():
    assert parse_repo("https://github.com/Acme/Web.git") == ("acme", "web")
    assert parse_repo("acme/web.git") == ("acme", "web")


@pytest.mark.parametrize("raw", ["./web", "acme/..", "../x", "acme/."])
def test_parse_repo_rejects_dot_only_names(raw):
    with pytest.raises(ConfigError):
        parse_repo(raw)


def test_parse_repo_error_caps_echoed_input():
    bad = "x" * 500
    with pytest.raises(ConfigError) as exc:
        parse_repo(bad)
    assert len(str(exc.value)) < 150
    assert "x" * 41 not in str(exc.value)


def test_set_repo_state_lowercases_org_and_repo():
    s3 = FakeS3()
    save_repo_config(s3, "b", [entry(state="pending_backfill")], None, "t0")
    assert set_repo_state(s3, "b", "Acme", "Web", "active", "t1") is True
    assert load_repo_config(s3, "b")[0][0].state == "active"


def test_parse_repo_rejects_names_over_github_limits():
    assert parse_repo(f"{'o' * 39}/{'r' * 100}") == ("o" * 39, "r" * 100)
    for raw in (f"{'o' * 40}/r", f"o/{'r' * 101}", "o/" + "r" * 5000, "https://github.com/o/" + "r" * 5000):
        with pytest.raises(ConfigError) as ei:
            parse_repo(raw)
        assert len(str(ei.value)) < 200
