from collector.kb_doc import MAX_DOC_CHARS, MAX_FIELD_CHARS, is_ci_fix, render_kb_document

POINTER = "_Diff not embedded. Fetch it from the PR record (MCP tool get_pr_record with include_diff=true)._"

FULL = {
    "number": 42,
    "title": "Fix login\nredirect",
    "body": "Body text",
    "author": "alice",
    "merged_at": "2025-03-01T00:00:00Z",
    "labels": ["bug", "auth"],
    "linked_issues": [{"number": 7, "title": "Login loops"}],
    "check_state": "SUCCESS",
    "files": [{"path": "app/login.py", "additions": 10, "deletions": 2}],
    "commit_messages": ["Fix redirect\n\nlong body"],
    "reviews": [
        {"author": "bob", "state": "APPROVED", "body": "LGTM"},
        {"author": "carol", "state": "COMMENTED", "body": ""},
    ],
    "review_threads": [
        {"is_resolved": False, "comments": [{"author": "bob", "body": "Add a test", "path": "app/login.py"}]}
    ],
    "diff": "--- a/app/login.py\n+++ b/app/login.py\n+x = 1\n",
}


def test_full_record_layout_order_and_values():
    doc = render_kb_document("example", "widgets", FULL)
    assert doc.startswith("# PR #42: Fix login redirect\n")
    for line in [
        "- Repository: example/widgets",
        "- Author: alice",
        "- Merged: 2025-03-01T00:00:00Z",
        "- Labels: bug, auth",
        "- Linked issues: #7 Login loops",
        "- Check state: SUCCESS",
        "## Files changed (1)",
        "- app/login.py (+10 -2)",
        "- Fix redirect",
        "- bob (APPROVED): LGTM",
        "- carol (COMMENTED)",
        "### Thread 1: app/login.py (unresolved)",
        "- bob: Add a test",
        "## Diff",
        POINTER,
    ]:
        assert line in doc
    headings = ["## Files changed", "## Description", "## Commits", "## Reviews", "## Review threads", "## Diff"]
    assert [doc.index(h) for h in headings] == sorted(doc.index(h) for h in headings)
    assert "long body" not in doc


def test_minimal_record_renders():
    doc = render_kb_document(
        "example", "widgets", {"number": 1, "title": "t", "author": None, "body": None, "check_state": None}
    )
    for s in [
        "- Author: unknown",
        "- Merged: not merged",
        "- Labels: none",
        "- Check state: unknown",
        "_No description._",
        "_None._",
        POINTER,
    ]:
        assert s in doc


def test_diff_unavailable_message():
    doc = render_kb_document("example", "widgets", dict(FULL, diff="", diff_unavailable=True))
    assert "_Diff unavailable: GitHub did not return a diff for this PR (too large or fetch failed)._" in doc
    assert POINTER not in doc


def test_diff_text_is_not_embedded():
    doc = render_kb_document("example", "widgets", dict(FULL, diff="+SECRET_MARKER_LINE\n" + "a" * 500_000))
    assert "SECRET_MARKER_LINE" not in doc
    assert "```diff" not in doc
    assert "## Diff" in doc and POINTER in doc
    assert doc.endswith(POINTER + "\n")
    assert len(doc) < 20_000


def test_doc_without_diff_equals_head_plus_pointer():
    record = {k: v for k, v in FULL.items() if k != "diff"}
    doc = render_kb_document("example", "widgets", record)
    assert doc == render_kb_document("example", "widgets", dict(FULL, diff="x"))
    assert doc.endswith(f"## Diff\n\n{POINTER}\n")


def test_huge_diff_tiny_review_still_useful():
    doc = render_kb_document("example", "widgets", dict(FULL, diff="d" * 2_000_000))
    for s in ["# PR #42", "- app/login.py (+10 -2)", "- bob (APPROVED): LGTM", POINTER]:
        assert s in doc


def test_field_cap():
    doc = render_kb_document("example", "widgets", dict(FULL, body="b" * (MAX_FIELD_CHARS + 3)))
    assert "[truncated: 3 more characters]" in doc


def test_head_cap_still_applies():
    threads = [
        {"is_resolved": True, "comments": [{"author": "x", "body": "c" * MAX_FIELD_CHARS, "path": None}] * 50}
    ] * 3
    doc = render_kb_document("example", "widgets", dict(FULL, review_threads=threads))
    assert len(doc) <= MAX_DOC_CHARS + 500
    assert f"_[Document truncated at {MAX_DOC_CHARS:,} characters.]_" in doc
    assert doc.endswith(f"## Diff\n\n{POINTER}\n")


CI_FIX_BODY = (
    "<!-- ci-fix v1 -->\n### CI fix: lint\n\n**Root cause:** stale lock\n"
    "**Prevention:** Run `uv lock` after editing pyproject.toml"
)


def test_kb_doc_renders_ci_fix_section():
    record = {
        **FULL,
        "conversation_comments": [
            {"author": "dev", "body": CI_FIX_BODY, "created_at": "2026-11-03T10:00:00Z"},
            {"author": "bot", "body": "sticky advisor comment", "created_at": None},
        ],
    }
    doc = render_kb_document("example", "widgets", record)
    assert "## CI fixes" in doc
    assert "**Prevention:** Run `uv lock` after editing pyproject.toml" in doc
    assert "sticky advisor comment" not in doc
    assert doc.index("## Review threads") < doc.index("## CI fixes") < doc.index("## Diff")


def test_kb_doc_has_no_ci_fix_section_without_marked_comments():
    record = {**FULL, "conversation_comments": [{"author": "bot", "body": "hello", "created_at": None}]}
    assert "CI fixes" not in render_kb_document("example", "widgets", record)
    assert "CI fixes" not in render_kb_document("example", "widgets", FULL)


def test_is_ci_fix_detection():
    assert is_ci_fix("<!-- ci-fix v1 -->\nbody")
    assert is_ci_fix("  \n<!-- ci-fix v2 -->")
    assert not is_ci_fix("x" * 300 + "<!-- ci-fix v1 -->")
    assert not is_ci_fix("no marker")
    assert not is_ci_fix(None)


def test_legacy_ci_fix_marker_is_additive_and_bounded(monkeypatch):
    marker = "<!-- old-build v"
    record = dict(FULL, conversation_comments=[{"body": marker + "1 -->"}])
    monkeypatch.delenv("LEGACY_CI_FIX_MARKER_PREFIX", raising=False)
    assert "## CI fixes" not in render_kb_document("example", "widgets", record)
    monkeypatch.setenv("LEGACY_CI_FIX_MARKER_PREFIX", marker)
    assert "## CI fixes" in render_kb_document("example", "widgets", record)
    assert is_ci_fix("<!-- ci-fix v1 -->")
    assert not is_ci_fix("x" * 200 + marker)
    monkeypatch.setenv("LEGACY_CI_FIX_MARKER_PREFIX", " ")
    assert not is_ci_fix("ordinary comment")
