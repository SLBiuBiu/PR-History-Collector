from __future__ import annotations
import json

from core.storage import ObjectStore
from providers.storage.s3 import S3Store
from collector.kb_doc import render_kb_document


class Storage:
    def __init__(self, bucket: str, s3_client):
        self.store: ObjectStore = S3Store(bucket, s3_client)

    @classmethod
    def from_store(cls, store: ObjectStore) -> Storage:
        storage = cls.__new__(cls)
        storage.store = store
        return storage

    def write_record(self, org, repo, year, number, record) -> None:
        # Render before the first write: a render failure must not leave a record or sidecar without its document.
        # Order otherwise matters: the KB document goes last, so a crash part-way never leaves a KB hit
        # that points at no record, nor an indexable document without its metadata sidecar.
        o, r = org.lower(), repo.lower()
        partition = f"org={o}/repo={r}/year={year}"
        record_key = f"prs/{partition}/{number}.json"
        kb_key = f"kb/{partition}/{number}.md"
        body = render_kb_document(o, r, record).encode("utf-8")
        self.store.write(
            record_key,
            json.dumps(record).encode("utf-8"),
            "application/json",
        )
        self.store.write(
            f"{kb_key}.metadata.json",
            json.dumps(
                {
                    "metadataAttributes": {
                        "org": o,
                        "repo": r,
                        "year": int(year),
                        "pr_number": int(number),
                    }
                }
            ).encode("utf-8"),
            "application/json",
        )
        self.store.write(
            kb_key,
            body,
            "text/markdown; charset=utf-8",
        )

    def _ckpt_key(self, org, repo) -> str:
        return f"_checkpoints/{org.lower()}/{repo.lower()}.json"

    def read_checkpoint(self, org, repo) -> dict:
        body = self.store.read(self._ckpt_key(org, repo))
        data = {} if body is None else json.loads(body)
        return {
            "resume_cursor": data.get("resume_cursor"),
            "watermark": data.get("watermark"),
        }

    def write_checkpoint(self, org, repo, resume_cursor, watermark) -> None:
        self.store.write(
            self._ckpt_key(org, repo),
            json.dumps({"resume_cursor": resume_cursor, "watermark": watermark}).encode("utf-8"),
            "application/json",
        )
