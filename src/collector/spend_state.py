from __future__ import annotations

import json

from providers.storage.s3 import S3Store

SPEND_STATE_KEY = "_checkpoints/_spend_state.json"


def _validate_pending_tokens(value: object, where: str) -> int:
    # bool is an int subclass; a JSON true/false is not a token count.
    if type(value) is not int or value < 0:
        # The value may be a huge string or list from a corrupt object: name its type and show 40 characters at most.
        raise ValueError(
            f"{where}: pending_tokens must be a non-negative int, got {type(value).__name__} {repr(value)[:40]}"
        )
    return value


class SpendState:
    def __init__(self, s3_client, bucket: str):
        self.s3 = s3_client
        self.bucket = bucket
        self.store = S3Store(bucket, s3_client)

    def read_pending_tokens(self) -> int:
        try:
            obj = self.s3.get_object(Bucket=self.bucket, Key=SPEND_STATE_KEY)
        except self.s3.exceptions.NoSuchKey:
            return 0
        where = f"s3://{self.bucket}/{SPEND_STATE_KEY}"
        try:
            doc = json.loads(obj["Body"].read())
        except ValueError as exc:
            raise ValueError(f"{where}: corrupt spend state (not JSON): {exc}") from exc
        if not isinstance(doc, dict) or "pending_tokens" not in doc:
            raise ValueError(f"{where}: spend state must be an object with pending_tokens")
        return _validate_pending_tokens(doc["pending_tokens"], where)

    def write_pending_tokens(self, tokens: int) -> None:
        _validate_pending_tokens(tokens, f"s3://{self.bucket}/{SPEND_STATE_KEY}")
        self.s3.put_object(
            Bucket=self.bucket,
            Key=SPEND_STATE_KEY,
            Body=json.dumps({"pending_tokens": tokens}).encode("utf-8"),
            ContentType="application/json",
        )
