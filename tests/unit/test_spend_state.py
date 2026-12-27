import json

import pytest
from collector.spend_state import SPEND_STATE_KEY, SpendState


class NoSuchKey(Exception):
    pass


class FakeS3:
    def __init__(self):
        self.objects = {}
        self.exceptions = type("E", (), {"NoSuchKey": NoSuchKey})

    def put_object(self, Bucket, Key, Body, **kwargs):
        self.objects[Key] = Body

    def get_object(self, Bucket, Key):
        if Key not in self.objects:
            raise NoSuchKey()
        body = self.objects[Key]

        class _Body:
            def read(self_inner):
                return body

        return {"Body": _Body()}


def test_state_key_is_checkpoints_spend_state():
    assert SPEND_STATE_KEY == "_checkpoints/_spend_state.json"


def test_missing_state_reads_zero():
    assert SpendState(FakeS3(), "b").read_pending_tokens() == 0


def test_write_then_read_roundtrip():
    s3 = FakeS3()
    st = SpendState(s3, "b")
    st.write_pending_tokens(1234)
    assert json.loads(s3.objects["_checkpoints/_spend_state.json"]) == {"pending_tokens": 1234}
    assert st.read_pending_tokens() == 1234


def test_write_zero_clears_backlog():
    s3 = FakeS3()
    st = SpendState(s3, "b")
    st.write_pending_tokens(500)
    st.write_pending_tokens(0)
    assert st.read_pending_tokens() == 0


@pytest.mark.parametrize(
    "body",
    [
        b"not json",
        b"[1, 2]",
        b"{}",
        b'{"pending_tokens": "5"}',
        b'{"pending_tokens": -1}',
        b'{"pending_tokens": 1.5}',
        b'{"pending_tokens": true}',
        b'{"pending_tokens": false}',
    ],
)
def test_corrupt_state_fails_fast(body):
    s3 = FakeS3()
    s3.objects["_checkpoints/_spend_state.json"] = body
    with pytest.raises(ValueError):
        SpendState(s3, "b").read_pending_tokens()


@pytest.mark.parametrize("tokens", [-1, True, 1.5, "5"])
def test_write_rejects_invalid_tokens(tokens):
    s3 = FakeS3()
    with pytest.raises(ValueError):
        SpendState(s3, "b").write_pending_tokens(tokens)
    assert SPEND_STATE_KEY not in s3.objects


# A corrupt value can be huge: the error names the key and the type, and shows at most 40 characters of its repr.
OVERSIZED_BAD_VALUES = [
    pytest.param("x" * 10_000, id="str-10k"),
    pytest.param([0] * 10_000, id="list-10k"),
    pytest.param({"k": "v" * 10_000}, id="dict-10k"),
]


def _assert_bounded_message(msg, bad):
    assert SPEND_STATE_KEY in msg
    assert type(bad).__name__ in msg
    assert repr(bad)[:40] in msg
    assert repr(bad)[:41] not in msg
    assert len(msg) < 300


@pytest.mark.parametrize("bad", OVERSIZED_BAD_VALUES)
def test_corrupt_oversized_value_read_error_is_bounded(bad):
    s3 = FakeS3()
    s3.objects[SPEND_STATE_KEY] = json.dumps({"pending_tokens": bad}).encode("utf-8")
    with pytest.raises(ValueError) as exc:
        SpendState(s3, "b").read_pending_tokens()
    _assert_bounded_message(str(exc.value), bad)


@pytest.mark.parametrize("bad", OVERSIZED_BAD_VALUES)
def test_oversized_value_write_error_is_bounded(bad):
    s3 = FakeS3()
    with pytest.raises(ValueError) as exc:
        SpendState(s3, "b").write_pending_tokens(bad)
    _assert_bounded_message(str(exc.value), bad)
    assert SPEND_STATE_KEY not in s3.objects


def test_pending_tokens_count_against_next_run_limit(s3):
    from collector.spend_guard import SpendGuard, SpendLimitExceeded

    SpendState(s3, "b").write_pending_tokens(900_000)
    pending = SpendState(s3, "b").read_pending_tokens()
    guard = SpendGuard(limit_usd=0.10, initial_tokens=pending)
    guard.check()
    with pytest.raises(SpendLimitExceeded):
        guard.add_tokens(100_000)
