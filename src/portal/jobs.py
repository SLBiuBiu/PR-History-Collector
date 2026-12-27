import sqlite3
import subprocess
import sys

from fastapi import HTTPException

from .state import now

COMMANDS = {
    "collect": ["collector"],
    "backfill": ["collector"],
    "mine": ["rules_miner", "mine"],
    "retry-mine": ["rules_miner", "retry"],
    "init": ["knowledge_base", "--init"],
    "index": ["knowledge_base"],
    "retry-index": ["knowledge_base", "--retry"],
}


def local_runner(action, repo, env):
    argv = [sys.executable, "-m", *COMMANDS[action]]
    if action not in {"collect", "backfill", "init"}:
        argv.extend(["--repo", repo])
    return (
        subprocess.run(
            argv, env=env, timeout=3600, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL
        ).returncode
        == 0
    )


def enqueue(state, background, runner, action, repo, env):
    with state.connect() as db:
        try:
            row = db.execute(
                """INSERT INTO runs(repo,action,status,message,started)
                    VALUES(?,?,'running','',?) RETURNING *""",
                (repo, action, now()),
            ).fetchone()
        except sqlite3.IntegrityError:
            raise HTTPException(409, "A job is already running") from None

    def execute():
        message = "Job failed. Check provider configuration, permissions, budget and repository locks."
        try:
            if runner(action, repo, env):
                message = ""
        except subprocess.TimeoutExpired:
            message = "Job exceeded the time limit"
        except Exception:
            pass
        with state.connect() as db:
            db.execute(
                "UPDATE runs SET status=?,message=?,finished=? WHERE id=? AND status='running'",
                ("failed" if message else "succeeded", message, now(), row["id"]),
            )

    background.add_task(execute)
    return dict(row)
