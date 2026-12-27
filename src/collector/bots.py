from __future__ import annotations

# The collector stores GraphQL `author { login }`, a bare slug without the REST "[bot]" suffix.
BOT_LOGINS = frozenset({"github-actions", "dependabot", "renovate", "copilot-pull-request-reviewer"})


def is_bot(login: str | None) -> bool:
    if not login:
        return False
    lowered = login.lower()
    return lowered.endswith("[bot]") or lowered in BOT_LOGINS
