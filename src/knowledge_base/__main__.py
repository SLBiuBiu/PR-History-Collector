import argparse
import json
from contextlib import contextmanager
from uuid import uuid4

from core.history import History
from . import provider
from .postgres import Index


@contextmanager
def locked(history, repo):
    with history.store.lease(*repo.split("/"), uuid4().hex) as acquired:
        if not acquired:
            raise RuntimeError("Repository in use")
        yield f"_index/{repo}.json"


def state(history, key, status):
    history.store.write(key, json.dumps({"status": status}).encode(), "application/json")


def run(history, repos, retry):
    if not retry:
        schedule_failed = False
        for repo in repos:
            try:
                with locked(history, repo) as key:
                    state(history, key, "pending")
            except Exception:
                schedule_failed = True
        if schedule_failed:
            raise RuntimeError("Could not schedule all repositories")
    index = None
    for repo in repos:
        with locked(history, repo) as key:
            if json.loads(history.store.read(key) or b"{}").get("status") not in ("pending", "failed"):
                continue
            try:
                if index is None:
                    index = Index()
                for record in history.records(repo):
                    index.replace(repo, record)
            except Exception:
                state(history, key, "failed")
                raise
            state(history, key, "completed")
            print(f"Indexed {repo}")


def main(argv=None):
    parser = argparse.ArgumentParser(prog="pr-index")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--init", action="store_true", help="Initialize the pgvector database")
    mode.add_argument("--retry", action="store_true", help="Resume incomplete indexing")
    mode.add_argument("--status", action="store_true", help="Check Bedrock ingestion without submitting work")
    parser.add_argument("--repo", help="Default to all REPOS")
    args = parser.parse_args(argv)
    try:
        selected = provider()
    except (RuntimeError, ValueError) as error:
        parser.exit(1, f"{error}\n")
    if selected == "bedrock":
        from .managed import reconcile

        if args.init or args.repo is not None:
            parser.error("Bedrock reconciliation applies to the entire data source")
        try:
            return reconcile(args.retry)
        except Exception:
            parser.exit(1, "Bedrock reconciliation failed. Check REPOS, collector lock, AWS settings and budget.\n")
    if args.status:
        parser.error("--status requires Bedrock")
    try:
        history = History.from_env()
        repos = [history.require(args.repo)] if args.repo is not None else history.repos
        if args.init:
            Index().initialize()
        else:
            run(history, repos, args.retry)
    except Exception:
        parser.exit(1, "Indexing failed. Check REPOS, lease, pgvector schema, embedding settings and budget.\n")


if __name__ == "__main__":
    main()
