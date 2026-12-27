import pytest

from collector.config import Config, ConfigError


def test_from_env_parses_repos_and_defaults(base_env):
    cfg = Config.from_env()
    assert cfg.github_app_id == "123456"
    assert cfg.github_installation_id == 987654
    assert cfg.repos == ["acme/web", "acme/api"]
    assert cfg.s3_bucket == "pr-lake"
    assert cfg.since_months == 36
    assert cfg.full_backfill is False
    assert cfg.spend_limit_usd == 250.0
    assert cfg.aws_region == "us-east-1"


def test_from_env_overrides(base_env, monkeypatch):
    monkeypatch.setenv("SINCE_MONTHS", "3")
    monkeypatch.setenv("FULL_BACKFILL", "true")
    monkeypatch.setenv("SPEND_LIMIT_USD", "100")
    cfg = Config.from_env()
    assert cfg.since_months == 3
    assert cfg.full_backfill is True
    assert cfg.spend_limit_usd == 100.0


@pytest.mark.parametrize(
    "var,value",
    [
        ("KB_ID", "REPLACE_AFTER_KB_CREATE"),
        ("KB_ID", ""),
        ("KB_DATA_SOURCE_ID", "REPLACE_AFTER_KB_CREATE"),
        ("KB_DATA_SOURCE_ID", "  "),
    ],
)
def test_placeholder_kb_ids_fail_fast(base_env, monkeypatch, var, value):
    monkeypatch.setenv(var, value)
    with pytest.raises(ConfigError, match=var):
        Config.from_env()


def test_repos_are_lowercased(base_env, monkeypatch):
    monkeypatch.setenv("REPOS", " Acme/Web ,acme/API")
    assert Config.from_env().repos == ["acme/web", "acme/api"]


@pytest.mark.parametrize("raw", ["acme", "acme/web/x", "/web", "acme/", "acme /web", "acme/we b", "acme\t/web"])
def test_repos_entry_must_be_exactly_org_slash_repo(base_env, monkeypatch, raw):
    monkeypatch.setenv("REPOS", f"acme/api,{raw}")
    with pytest.raises(ConfigError, match="org/repo"):
        Config.from_env()


def test_repos_surrounding_whitespace_and_empty_entries_are_tolerated(base_env, monkeypatch):
    monkeypatch.setenv("REPOS", " acme/web , ,acme/api,")
    assert Config.from_env().repos == ["acme/web", "acme/api"]


def test_sns_topic_not_required_and_pem_not_in_repr(base_env, monkeypatch):
    monkeypatch.delenv("SNS_TOPIC_ARN")
    cfg = Config.from_env()
    assert cfg.github_private_key_pem.splitlines()[1] not in repr(cfg)
    assert not hasattr(cfg, "sns_topic_arn")


# nan and inf parse as floats, and 1e309 overflows to inf: none of them may become a limit that never halts.
SPEND_LIMIT_BAD_VALUES = ["nan", "NaN", "inf", "-inf", "1e309", "0", "-1", "", "abc"]


@pytest.mark.parametrize("value", SPEND_LIMIT_BAD_VALUES)
def test_spend_limit_must_be_finite_and_positive(base_env, monkeypatch, value):
    monkeypatch.setenv("SPEND_LIMIT_USD", value)
    with pytest.raises(ConfigError, match="SPEND_LIMIT_USD"):
        Config.from_env()


def test_spend_limit_error_echoes_at_most_40_characters(base_env, monkeypatch):
    monkeypatch.setenv("SPEND_LIMIT_USD", "x" * 10_000)
    with pytest.raises(ConfigError, match="SPEND_LIMIT_USD") as exc:
        Config.from_env()
    assert "x" * 40 in str(exc.value)
    assert "x" * 41 not in str(exc.value)


@pytest.mark.parametrize("raw", ["", " , ", ",,"])
def test_empty_repos_fail_fast(base_env, monkeypatch, raw):
    monkeypatch.setenv("REPOS", raw)
    with pytest.raises(ConfigError, match="REPOS"):
        Config.from_env()


def test_kb_ids_are_stored_stripped(base_env, monkeypatch):
    monkeypatch.setenv("KB_ID", "  kb-123 ")
    monkeypatch.setenv("KB_DATA_SOURCE_ID", "\tds-123\n")
    cfg = Config.from_env()
    assert cfg.kb_id == "kb-123"
    assert cfg.kb_data_source_id == "ds-123"


def test_repos_absent_reads_from_lake(base_env, monkeypatch):
    monkeypatch.delenv("REPOS")
    cfg = Config.from_env()
    assert cfg.repos == []
    assert cfg.repos_from_lake is True


def test_repos_present_is_not_from_lake(base_env):
    assert Config.from_env().repos_from_lake is False


def test_repos_blank_still_errors(base_env, monkeypatch):
    monkeypatch.setenv("REPOS", "")
    with pytest.raises(ConfigError, match="REPOS"):
        Config.from_env()
