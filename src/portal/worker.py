"""Run the selected CLI in this process so its deadline survives a parent crash."""

import runpy
import signal
import sys


def main():
    signal.signal(signal.SIGALRM, signal.SIG_DFL)
    signal.alarm(3600)
    sys.argv.pop(0)
    if sys.argv[0] not in {"collector", "knowledge_base", "rules_miner"}:
        raise SystemExit(2)
    runpy.run_module(sys.argv[0], run_name="__main__", alter_sys=True)


if __name__ == "__main__":
    main()
