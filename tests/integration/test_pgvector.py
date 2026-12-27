"""Opt in only with an empty disposable database."""

import os

import pytest

from core.history import History
from providers.storage.filesystem import FileStore
from knowledge_base import search
from knowledge_base.__main__ import main


@pytest.mark.skipif(not os.getenv("PGVECTOR_TEST_DSN"), reason="requires disposable PostgreSQL with pgvector")
def test_database(monkeypatch, tmp_path, mocker):
    import psycopg

    dsn = os.environ["PGVECTOR_TEST_DSN"]
    for key in ("KB_ID", "KB_DATA_SOURCE_ID", "S3_BUCKET"):
        monkeypatch.delenv(key, raising=False)
    for key, value in dict(
        VECTOR_PROVIDER="pgvector",
        PGVECTOR_DSN=dsn,
        EMBEDDING_DIMENSIONS="2",
        DATA_DIR=str(tmp_path),
        REPOS="a/b,c/b",
        EMBEDDING_PROVIDER="ollama",
        EMBEDDING_MODEL="example",
    ).items():
        monkeypatch.setenv(key, value)
    embed = mocker.patch("providers.ai.embedder_from_env").return_value.embed
    embed.return_value = [1.0, 0.0]
    history = History(FileStore(tmp_path), ["a/b", "c/b"])

    def save(owner, title):
        history.store.write(
            f"prs/org={owner}/repo=b/year=2025/1.json",
            ('{"number":1,"title":"' + title + '"}').encode(),
            "application/json",
        )

    save("a", "initial" + "x" * 3000)
    save("c", "other")
    with psycopg.connect(dsn, autocommit=True) as db:
        assert db.execute("SELECT to_regclass('pr_chunks'), to_regclass('pr_embedding')").fetchone() == (None, None)
        main(["--init"])
        main([])
        assert embed.call_count == 3
        main([])
        assert embed.call_count == 3
        assert len(search(history, "a/b", "example")) == 2
        save("a", "replacement")
        db.execute("ALTER TABLE pr_chunks ADD CHECK (body NOT LIKE '%replacement%')")
        with pytest.raises(SystemExit):
            main(["--repo", "a/b"])
        assert len(search(history, "a/b", "example")) == 2
        save("a", "updated")
        main(["--retry"])
        hits = search(history, "a/b", "example")
        assert len(hits) == 1 and "updated" in hits[0]["text"] and hits[0]["score"] == pytest.approx(1.0)
        assert "other" in search(history, "c/b", "example")[0]["text"]
        monkeypatch.setenv("EMBEDDING_MODEL", "incompatible")
        with pytest.raises(RuntimeError):
            search(history, "a/b", "example")
