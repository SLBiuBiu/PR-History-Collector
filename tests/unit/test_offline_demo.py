import json
import runpy
import sys
from pathlib import Path

import pytest

from core.history import History
from providers.storage.filesystem import FileStore

SCRIPT = Path(__file__).resolve().parents[2] / "examples/demo.py"


def run_demo(monkeypatch, output):
    # Run in-process so pytest-socket's network ban applies to the script.
    monkeypatch.setattr(sys, "argv", [str(SCRIPT), "--output", str(output)])
    runpy.run_path(str(SCRIPT), run_name="__main__")


def test_demo_is_local_and_reproducible(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("DATA_DIR", str(tmp_path / "external"))
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    monkeypatch.setenv("STORAGE_PROVIDER", "s3")
    monkeypatch.setenv("REPOS", "private/project")
    results = []
    for name in ("first", "second"):
        dest = tmp_path / name
        run_demo(monkeypatch, dest)
        history = History(FileStore(dest), ["sample/shop"])
        records = sorted(history.records("sample/shop"), key=lambda pr: pr["number"])
        assert [pr["number"] for pr in records] == [41, 42, 43, 44]
        assert all(pr["title"] and pr["reviews"] for pr in records)
        candidates = json.loads((dest / "candidates.json").read_text())
        assert {rule["category"]: rule["evidence_prs"] for rule in candidates} == {
            "testing": [41, 42, 43],
            "other": [42, 43, 44],
        }
        summary = capsys.readouterr().out
        assert "4 pull requests" in summary and "2 candidates" in summary
        assert str(dest / "candidates.json") in summary
        for rule in candidates:
            assert rule["rule"] in summary
            assert ", ".join(f"#{n}" for n in rule["evidence_prs"]) in summary
        files = {p.relative_to(dest): p.read_bytes() for p in dest.rglob("*") if p.is_file()}
        assert len(files) == 5  # Four PRs and candidates only. No approvals.
        results.append(files)
    assert results[0] == results[1]
    assert {p.name for p in tmp_path.iterdir()} == {"first", "second"}


def test_existing_output_is_untouched(tmp_path, monkeypatch, capsys):
    saved = tmp_path / "candidates.json"
    saved.write_text("keep")
    with pytest.raises(SystemExit) as error:
        run_demo(monkeypatch, tmp_path)
    assert error.value.code != 0
    assert "already exists" in capsys.readouterr().err
    assert list(tmp_path.iterdir()) == [saved]
    assert saved.read_text() == "keep"
