import json
from unittest.mock import Mock

import pytest

from core.ai import Generation
from core.history import History
from providers import ai
from rules_miner import __main__, holdout
from rules_miner.rules_store import approved_rules


REPO = "example/widgets"
PREFIX = "rules/org=example/repo=widgets/"
MINE = ["mine", "--repo", REPO]
RULE = {"category": "testing", "rule": "Add\u200b tests <here>", "pr_numbers": [1, 2, 2, 3]}


def reply(data):
    return Generation(json.dumps(data), 20, 10)


@pytest.fixture
def setup(tmp_path, monkeypatch):
    monkeypatch.setenv("DATA_DIR", str(tmp_path))
    monkeypatch.setenv("STORAGE_PROVIDER", "filesystem")
    monkeypatch.setenv("REPOS", REPO + ",example/tools")
    history = History.from_env()
    for n in range(1, 5):
        rec = {"number": n, "reviews": [{"body": "Add tests", "author": "peer"}], "merged_at": f"2025-01-0{n}"}
        history.store.write(
            f"prs/org=example/repo=widgets/year=2025/{n}.json", json.dumps(rec).encode(), "application/json"
        )
    model = Mock()
    model.generate.return_value = reply([RULE])
    factory = Mock(return_value=model)
    monkeypatch.setattr(ai, "generator_from_env", factory)
    return history, factory


def test_rules_approval_and_tampering(setup):
    h, factory = setup
    __main__.main(MINE)
    key = PREFIX + "rules.json"
    doc = json.loads(h.store.read(key))
    assert doc["rules"][0]["support"] == 3
    assert b"Add tests &lt;here&gt;" in h.store.read(PREFIX + "rules.md")
    assert not approved_rules(h, REPO)
    approve = ["approve", "--repo", REPO, "--hash"]
    with pytest.raises(SystemExit):
        __main__.main(approve + ["abc"])
    __main__.main(approve + [doc["rules_hash"]])
    factory.assert_called_once()
    assert approved_rules(h, REPO)["approved"] is True
    h.store.write(key.replace("widgets", "tools"), h.store.read(key), "application/json")
    assert not approved_rules(h, "example/tools")
    with pytest.raises(ValueError):
        approved_rules(h, "other/widgets")
    doc["rules"][0]["rule"] = "Skip tests"
    doc["approved"] = True
    h.store.write(key, json.dumps(doc).encode(), "application/json")
    assert not approved_rules(h, REPO)
    with pytest.raises(SystemExit):
        __main__.main(approve + [doc["rules_hash"]])


@pytest.mark.parametrize(
    "failure", [RuntimeError(), reply([dict(RULE, pr_numbers=[77])]), reply({}), KeyboardInterrupt()]
)
@pytest.mark.parametrize("reverse", [False, True])
def test_rules_partial_failure_and_restart(setup, monkeypatch, failure, reverse):
    records = History.records

    def ordered(history, repo):
        return iter(sorted(records(history, repo), key=lambda pr: pr["number"], reverse=reverse))

    monkeypatch.setattr(History, "records", ordered)
    h, factory = setup
    __main__.main(MINE)
    previous = [h.store.read(PREFIX + name) for name in ["rules.json", "rules.md"]]
    monkeypatch.setenv("MINER_BATCH_SIZE", "2")
    model = factory.return_value

    def batch_reply(prompt, max_tokens):
        data = prompt.rsplit("<review_data>\n", 1)[1].split("\n</review_data>")[0]
        return reply([dict(RULE, pr_numbers=[json.loads(line)["pr"] for line in data.splitlines()])])

    def fail_second_batch(prompt, max_tokens):
        if model.generate.call_count == 2:  # Initial mine and first batch
            return batch_reply(prompt, max_tokens)
        if isinstance(failure, BaseException):
            raise failure
        return failure

    model.generate.side_effect = fail_second_batch
    interrupted = isinstance(failure, KeyboardInterrupt)
    with pytest.raises(KeyboardInterrupt if interrupted else SystemExit):
        __main__.main(MINE)
    assert previous == [h.store.read(PREFIX + name) for name in ["rules.json", "rules.md"]]
    state = PREFIX + "state.json"
    assert json.loads(h.store.read(state))["status"] == ("running" if interrupted else "failed")
    assert model.generate.call_count == 3
    model.generate.side_effect = batch_reply
    __main__.main(["retry"])
    assert json.loads(h.store.read(state))["status"] == "completed"
    assert json.loads(h.store.read(PREFIX + "rules.json"))["rules"][0]["support"] == 4
    __main__.main(["retry"])
    assert model.generate.call_count == 5


def test_rules_disabled_and_busy(setup):
    h, factory = setup
    with h.store.lease("example", "widgets", "test"), pytest.raises(SystemExit):
        __main__.main(MINE)
    factory.return_value.generate.assert_not_called()
    factory.return_value = None
    with pytest.raises(SystemExit):
        __main__.main(MINE)
    assert not h.store.read(PREFIX + "rules.json")


def test_holdout_read_only(setup, capsys):
    h, factory = setup
    factory.return_value.generate.side_effect = [reply([RULE]), reply([{"index": 0, "covered": True}])]
    holdout.main(["--repo", REPO, "--cutoff", "2025-01-04"])
    assert json.loads(capsys.readouterr().out)["recall"] == 1
    assert not list(h.store.iter_keys("rules/"))
    factory.assert_called_once()


def test_rules_stale_hash_and_review_copy(setup):
    h, _ = setup
    __main__.main(MINE)
    digest = json.loads(h.store.read(PREFIX + "rules.json"))["rules_hash"]
    approve = ["approve", "--repo", REPO, "--hash", digest]
    __main__.main(approve)
    h.store.write(PREFIX + "rules.md", b"edited", "text/markdown")
    with pytest.raises(SystemExit):
        __main__.main(approve)
    h.store.write(PREFIX + f"reviews/{digest}.md", b"edited", "text/markdown")
    assert not approved_rules(h, REPO)
    __main__.main(MINE)
    with pytest.raises(SystemExit):
        __main__.main(approve)
    assert not approved_rules(h, REPO)


def test_rules_no_budget_preserves_approval(setup, monkeypatch):
    h, factory = setup
    __main__.main(MINE)
    digest = json.loads(h.store.read(PREFIX + "rules.json"))["rules_hash"]
    __main__.main(["approve", "--repo", REPO, "--hash", digest])
    monkeypatch.setenv("AI_INPUT_USD_PER_MILLION", "1")
    monkeypatch.setenv("AI_OUTPUT_USD_PER_MILLION", "1")
    monkeypatch.setenv("AI_BUDGET_USD", "0.000001")
    factory.return_value.budget = ai.Budget("AI")
    factory.return_value.generate.side_effect = factory.return_value.budget.reserve
    with pytest.raises(SystemExit):
        __main__.main(MINE)
    assert approved_rules(h, REPO)["rules_hash"] == digest


def test_rules_interruption_before_publication_keeps_approval(setup, monkeypatch):
    h, _ = setup
    __main__.main(MINE)
    digest = json.loads(h.store.read(PREFIX + "rules.json"))["rules_hash"]
    __main__.main(["approve", "--repo", REPO, "--hash", digest])
    original = approved_rules(h, REPO)
    write = h.store.write

    def interrupt(key, data, content_type):
        if key == PREFIX + "rules.json":
            raise KeyboardInterrupt
        write(key, data, content_type)

    with monkeypatch.context() as patch:
        patch.setattr(History, "from_env", lambda: h)
        patch.setattr(h.store, "write", interrupt)
        with pytest.raises(KeyboardInterrupt):
            __main__.main(MINE)
    assert approved_rules(History.from_env(), REPO) == original
    __main__.main(["retry"])
    assert not approved_rules(h, REPO)


def test_rules_retry_includes_later_repositories(setup):
    h, factory = setup
    for key in h.store.iter_keys("prs/org=example/repo=widgets/"):
        h.store.write(key.replace("widgets", "tools"), h.store.read(key), "application/json")
    factory.return_value.generate.side_effect = [RuntimeError(), reply([RULE]), reply([RULE])]
    with pytest.raises(SystemExit):
        __main__.main(["mine"])
    __main__.main(["retry"])
    for name in ["widgets", "tools"]:
        state = h.store.read(PREFIX.replace("widgets", name) + "state.json")
        assert json.loads(state)["status"] == "completed"
