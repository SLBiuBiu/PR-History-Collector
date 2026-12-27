from __future__ import annotations

import os

MAX_FIELD_CHARS = 10_000
MAX_DOC_CHARS = 1_000_000

_UNAVAILABLE = "_Diff unavailable: GitHub did not return a diff for this PR (too large or fetch failed)._"
_DIFF_POINTER = "_Diff not embedded. Fetch it from the PR record (MCP tool get_pr_record with include_diff=true)._"

# The marker is a convention, not trust: anyone can type it, so the body stays untrusted data.
CI_FIX_MARKER_PREFIX = "<!-- ci-fix v"
CI_FIX_MARKER_WINDOW = 200


def is_ci_fix(body: str | None) -> bool:
    # Only the head of the body counts, so a reply that quotes the marker deep inside is not a CI-fix comment.
    # Call this on the raw body, before any escaping of "<" and ">".
    head = (body or "").lstrip()[:CI_FIX_MARKER_WINDOW]
    legacy = os.getenv("LEGACY_CI_FIX_MARKER_PREFIX", "")
    return CI_FIX_MARKER_PREFIX in head or (bool(legacy.strip()) and legacy in head)


def render_kb_document(org: str, repo: str, record: dict) -> str:
    head = "\n\n".join(_head_sections(org, repo, record)) + "\n\n"
    if len(head) > MAX_DOC_CHARS:
        head = head[:MAX_DOC_CHARS] + f"\n\n_[Document truncated at {MAX_DOC_CHARS:,} characters.]_\n"
    # The diff is not embedded: it dominates the vector index and drowns the review text. It stays in the prs/ record.
    return head + f"## Diff\n\n{_diff_note(record)}\n"


def _head_sections(org: str, repo: str, record: dict) -> list[str]:
    files = record.get("files") or []
    labels = record.get("labels") or []
    linked = record.get("linked_issues") or []
    title = (record.get("title") or "").replace("\r", " ").replace("\n", " ")

    meta = [
        f"- Repository: {org}/{repo}",
        f"- Author: {record.get('author') or 'unknown'}",
        f"- Merged: {record.get('merged_at') or 'not merged'}",
        f"- Labels: {', '.join(labels) if labels else 'none'}",
        f"- Linked issues: {'; '.join(_linked_issue(i) for i in linked) if linked else 'none'}",
        f"- Check state: {record.get('check_state') or 'unknown'}",
    ]
    header = f"# PR #{record['number']}: {title}\n\n" + "\n".join(meta)

    file_lines = [
        f"- {f.get('path') or 'unknown'} (+{f.get('additions') or 0} -{f.get('deletions') or 0})" for f in files
    ]
    commit_lines = [f"- {_cap(_first_line(m))}" for m in record.get("commit_messages") or []]
    review_lines = [_review_line(r) for r in record.get("reviews") or []]
    thread_blocks = [_thread_block(i, t) for i, t in enumerate(record.get("review_threads") or [], start=1)]

    ci_fix_blocks = [
        _ci_fix_block(i, c)
        for i, c in enumerate((c for c in record.get("conversation_comments") or [] if is_ci_fix(c.get("body"))), 1)
    ]

    description = record.get("body")
    description_body = _cap(description) if description else "_No description._"
    threads_body = "\n\n".join(thread_blocks) if thread_blocks else "_None._"
    sections = [
        header,
        f"## Files changed ({len(files)})\n\n{_list_body(file_lines)}",
        f"## Description\n\n{description_body}",
        f"## Commits\n\n{_list_body(commit_lines)}",
        f"## Reviews\n\n{_list_body(review_lines)}",
        f"## Review threads\n\n{threads_body}",
    ]
    if ci_fix_blocks:
        sections.append("## CI fixes\n\n" + "\n\n".join(ci_fix_blocks))
    return sections


def _diff_note(record: dict) -> str:
    return _UNAVAILABLE if record.get("diff_unavailable") else _DIFF_POINTER


def _cap(text: str) -> str:
    if len(text) <= MAX_FIELD_CHARS:
        return text
    omitted = len(text) - MAX_FIELD_CHARS
    return f"{text[:MAX_FIELD_CHARS]}\n[truncated: {omitted} more characters]"


def _first_line(message: str | None) -> str:
    lines = (message or "").splitlines()
    return lines[0] if lines else ""


def _linked_issue(issue: dict) -> str:
    return f"#{issue.get('number')} {issue.get('title') or ''}".rstrip()


def _review_line(review: dict) -> str:
    head = f"- {review.get('author') or 'unknown'} ({review.get('state') or 'unknown'})"
    body = review.get("body")
    return f"{head}: {_cap(body)}" if body else head


def _thread_block(index: int, thread: dict) -> str:
    comments = thread.get("comments") or []
    path = (comments[0].get("path") if comments else None) or "general"
    state = "resolved" if thread.get("is_resolved") else "unresolved"
    heading = f"### Thread {index}: {path} ({state})"
    lines = [f"- {c.get('author') or 'unknown'}: {_cap(c.get('body') or '')}" for c in comments]
    return f"{heading}\n\n" + "\n".join(lines) if lines else heading


def _ci_fix_block(index: int, comment: dict) -> str:
    when = f", {comment['created_at']}" if comment.get("created_at") else ""
    return f"### CI fix {index}: {comment.get('author') or 'unknown'}{when}\n\n{_cap(comment.get('body') or '')}"


def _list_body(lines: list[str]) -> str:
    return "\n".join(lines) if lines else "_None._"
