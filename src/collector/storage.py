from __future__ import annotations
import json

from collector.kb_doc import render_kb_document


class Storage:
    def __init__(self, bucket: str, s3_client):
        self.bucket = bucket
        self.s3 = s3_client

    def write_record(self, org, repo, year, number, record) -> None:
        # Render before the first write: a render failure must not leave a record or sidecar without its document.
        # Order otherwise matters: the KB document goes last, so a crash part-way never leaves a KB hit
        # that points at no record, nor an indexable document without its metadata sidecar.
        o, r = org.lower(), repo.lower()
        partition = f"org={o}/repo={r}/year={year}"
        record_key = f"prs/{partition}/{number}.json"
        kb_key = f"kb/{partition}/{number}.md"
        body = render_kb_document(o, r, record).encode("utf-8")
        self.s3.put_object(
            Bucket=self.bucket,
            Key=record_key,
            Body=json.dumps(record).encode("utf-8"),
            ContentType="application/json",
        )
        self.s3.put_object(
            Bucket=self.bucket,
            Key=f"{kb_key}.metadata.json",
            Body=json.dumps(
                {
                    "metadataAttributes": {
                        "org": o,
                        "repo": r,
                        "year": int(year),
                        "pr_number": int(number),
                    }
                }
            ).encode("utf-8"),
            ContentType="application/json",
        )
        self.s3.put_object(
            Bucket=self.bucket,
            Key=kb_key,
            Body=body,
            ContentType="text/markdown; charset=utf-8",
        )

    def _ckpt_key(self, org, repo) -> str:
        return f"_checkpoints/{org.lower()}/{repo.lower()}.json"

    def read_checkpoint(self, org, repo) -> dict:
        try:
            obj = self.s3.get_object(Bucket=self.bucket, Key=self._ckpt_key(org, repo))
        except self.s3.exceptions.NoSuchKey:
            return {"resume_cursor": None, "watermark": None}
        data = json.loads(obj["Body"].read())
        return {
            "resume_cursor": data.get("resume_cursor"),
            "watermark": data.get("watermark"),
        }

    def write_checkpoint(self, org, repo, resume_cursor, watermark) -> None:
        self.s3.put_object(
            Bucket=self.bucket,
            Key=self._ckpt_key(org, repo),
            Body=json.dumps({"resume_cursor": resume_cursor, "watermark": watermark}).encode("utf-8"),
        )
