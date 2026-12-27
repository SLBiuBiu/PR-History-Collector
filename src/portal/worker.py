"""Run the selected CLI in this process so its deadline survives a parent crash."""

import os
import runpy
import signal
import sys

from core.registry import active_repos, enabled
from providers.storage import StorageConfig, make_store


def scheduled_scope(args):
    mining = args in (["rules_miner", "mine"], ["rules_miner", "retry"])
    if not mining and args != ["collector"]:
        raise SystemExit("Unsupported scheduled action")
    repos = active_repos(make_store(StorageConfig.from_env()), mining=mining)
    if not repos:
        return False
    os.environ["REPOS"] = ",".join(repos)
    if not mining:
        os.environ.update(FULL_BACKFILL="false", COLLECTOR_STRICT_EXIT="1", COLLECTOR_PORTAL_JOB="1")
    return True


def main():
    signal.signal(signal.SIGALRM, signal.SIG_DFL)
    signal.alarm(3600)
    sys.argv.pop(0)
    if sys.argv[0] not in {"collector", "knowledge_base", "rules_miner"}:
        raise SystemExit(2)
    if enabled() and not scheduled_scope(sys.argv):
        return
    runpy.run_module(sys.argv[0], run_name="__main__", alter_sys=True)


if __name__ == "__main__":
    main()
