"""Replay synthetic reviews locally, with the extraction step already done."""

import argparse
import json
from pathlib import Path

from core.history import History
from providers.storage.filesystem import FileStore
from rules_miner.clusterer import cluster_rules

DATA = Path(__file__).resolve().parent / "data"
REPO = "sample/shop"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True, help="New directory for the demo archive")
    output = parser.parse_args().output
    try:
        output.mkdir(mode=0o700)
    except FileExistsError:
        parser.error(f"{output} already exists. Choose a new output directory.")
    except OSError as exc:
        parser.error(str(exc))

    store = FileStore(output)
    for pr in json.loads((DATA / "prs.json").read_text()):
        key = f"prs/org=sample/repo=shop/year={pr['merged_at'][:4]}/{pr['number']}.json"
        store.write(key, json.dumps(pr, indent=2).encode(), "application/json")

    history = History(store, [REPO])
    numbers = {pr["number"] for pr in history.records(REPO)}
    observations = json.loads((DATA / "observations.json").read_text())
    if any(not numbers.issuperset(ask["pr_numbers"]) for ask in observations):
        parser.error("A review observation references a missing pull request.")

    candidates = cluster_rules(observations)
    store.write("candidates.json", json.dumps(candidates, indent=2).encode(), "application/json")
    print(f"{REPO} · {len(numbers)} pull requests · {len(candidates)} candidates · none approved")
    for rule in candidates:
        evidence = ", ".join(f"#{n}" for n in rule["evidence_prs"])
        print(f"  {rule['rule']} ({evidence})")
    print(f"Saved {output / 'candidates.json'}")


if __name__ == "__main__":
    main()
