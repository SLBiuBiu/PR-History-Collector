import argparse
import json

from core.history import History
from .mining import mine_records, require_model
from .rules_store import approve_rules, locked, prefix, write_candidate


def mine(history, repo, model, retry):
    with locked(history, repo):
        key = prefix(repo) + "state.json"
        if retry and json.loads(history.store.read(key) or b"{}").get("status") not in ("failed", "running"):
            return

        def state(status):
            history.store.write(key, json.dumps({"repo": repo, "status": status}).encode(), "application/json")

        state("running")
        try:
            rules = mine_records(model, history.records(repo))
            digest = write_candidate(history, repo, rules)
        except Exception:
            state("failed")
            raise
        state("completed")
        print(json.dumps({"repo": repo, "rules_hash": digest, "rules": len(rules)}))


def main(argv=None):
    parser = argparse.ArgumentParser(prog="rules-miner")
    sub = parser.add_subparsers(dest="cmd", required=True)
    for cmd in ("mine", "retry"):
        sub.add_parser(cmd).add_argument("--repo", help="Default to all REPOS")
    approve = sub.add_parser("approve")
    approve.add_argument("--repo", required=True)
    approve.add_argument("--hash", required=True)
    args = parser.parse_args(argv)
    try:
        history = History.from_env()
        if args.cmd == "approve":
            approve_rules(history, args.repo, args.hash)
            return
        repos = [history.require(args.repo)] if args.repo else history.repos
        model = require_model()
        for repo in repos:
            mine(history, repo, model, args.cmd == "retry")
    except Exception:
        parser.exit(1, "Rules operation failed. Check AI_PROVIDER, budget, lease, records and candidate hash.\n")


if __name__ == "__main__":
    main()
