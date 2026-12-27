import json
import signal
from unittest.mock import Mock

import boto3
import httpx
import pytest

from collector import __main__ as cli
from collector.config import Config, ConfigError
from test_collector import _node, _page

API = "https://api.github.com"
S3 = {"STORAGE_PROVIDER": "s3", "S3_BUCKET": "sample-bucket"}
KB = {"KB_ID": "kb-example", "KB_DATA_SOURCE_ID": "ds-example"}


@pytest.fixture
def portable(base_env, monkeypatch, tmp_path, s3):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(signal, "signal", lambda *_: None)
    for name in ("S3_BUCKET", *KB):
        monkeypatch.delenv(name)
    monkeypatch.setenv("REPOS", "example/widgets")
    monkeypatch.setenv("FULL_BACKFILL", "true")
    client = Mock(return_value=s3)
    monkeypatch.setattr(boto3, "client", client)
    return client


@pytest.fixture
def github(respx_mock):
    respx_mock.post(f"{API}/app/installations/987654/access_tokens").respond(
        json={"token": "synthetic", "expires_at": "2099-01-01T00:00:00Z"}
    )
    respx_mock.get(f"{API}/repos/example/widgets/pulls/1").respond(text="+demo")
    return respx_mock.post(f"{API}/graphql")


def page_response(page):
    return httpx.Response(200, json={"data": {"repository": {"pullRequests": page}}})


@pytest.mark.parametrize("explicit", [False, True])
def test_filesystem_restart(portable, github, tmp_path, monkeypatch, capsys, explicit):
    root = tmp_path / "data"
    if explicit:
        root = tmp_path / "private"
        monkeypatch.setenv("DATA_DIR", str(root))
        monkeypatch.setenv("STORAGE_PROVIDER", "filesystem")
        monkeypatch.setenv("INGESTION_PROVIDER", "none")
    github.mock(side_effect=[page_response(_page([], True)), httpx.Response(401), page_response(_page([_node(1)]))])
    with pytest.raises(SystemExit) as exc:
        cli.main()
    assert exc.value.code == 1
    assert json.loads(capsys.readouterr().out)["run_failed"]
    cli.main()
    summary = json.loads(capsys.readouterr().out)
    assert summary["collected"] == 1 and not summary["run_failed"]
    assert json.loads(github.calls.last.request.content)["variables"]["cursor"] == "C1"
    assert (root / "prs/org=example/repo=widgets/year=2026/1.json").is_file()
    assert len(list((root / "_runs").glob("*.json"))) == 2
    portable.assert_not_called()


@pytest.mark.parametrize("endpoint", [None, "https://objects.example.org", "http://127.0.0.1:9000"])
def test_s3_collection_only(portable, github, monkeypatch, s3, endpoint):
    for key, value in S3.items():
        monkeypatch.setenv(key, value)
    if endpoint:
        monkeypatch.setenv("S3_ENDPOINT_URL", endpoint)
    github.mock(return_value=page_response(_page([_node(1)])))
    cli.main()
    portable.assert_called_once_with("s3", region_name="us-east-1", endpoint_url=endpoint)
    assert "kb/org=example/repo=widgets/year=2026/1.md" in s3.objects
    assert not any("spend" in key for key in s3.objects)


@pytest.mark.parametrize(
    "settings",
    [
        {"STORAGE_PROVIDER": "sensitive"},
        {"INGESTION_PROVIDER": ""},
        {"REPOS": None},
        {"GITHUB_APP_ID": " "},
        {"GITHUB_INSTALLATION_ID": "-1"},
        {"GITHUB_PRIVATE_KEY_PEM": ""},
        {"DATA_DIR": " "},
        {"S3_BUCKET": "bucket"},
        {"STORAGE_PROVIDER": "s3"},
        {**S3, "S3_BUCKET": " "},
        {**S3, "DATA_DIR": "data"},
        {**S3, **KB},
        {**KB, "S3_BUCKET": "bucket", "S3_ENDPOINT_URL": "https://example.org"},
        {**KB, "S3_BUCKET": "bucket", "INGESTION_PROVIDER": "bedrock"},
        {**KB, "STORAGE_PROVIDER": "filesystem", "INGESTION_PROVIDER": "bedrock"},
        {**S3, "INGESTION_PROVIDER": "bedrock"},
        {**S3, **KB, "INGESTION_PROVIDER": "bedrock", "S3_ENDPOINT_URL": "https://example.org"},
        *[
            {**S3, "S3_ENDPOINT_URL": url}
            for url in (
                "",
                "http://remote.example",
                "https://sensitive@example.org",
                "https://host/?sensitive",
                "https://host/#sensitive",
                "https://foo:99999",
                "ftp://foo",
                "https://",
                "https://foo bar",
            )
        ],
    ],
)
def test_invalid_before_clients(portable, monkeypatch, settings, caplog):
    http = Mock()
    monkeypatch.setattr(httpx, "Client", http)
    for key, value in settings.items():
        if value is None:
            monkeypatch.delenv(key)
        else:
            monkeypatch.setenv(key, value)
    with pytest.raises(ConfigError) as exc:
        cli.main()
    assert "sensitive" not in str(exc.value) + caplog.text
    portable.assert_not_called()
    http.assert_not_called()


def test_explicit_managed(base_env, monkeypatch):
    monkeypatch.setenv("STORAGE_PROVIDER", "s3")
    monkeypatch.setenv("INGESTION_PROVIDER", "bedrock")
    assert Config.from_env().ingestion_provider == "bedrock"


def test_service_errors_do_not_leak(caplog):
    cli._report_startup_failure(None, "example", RuntimeError("sensitive"))
    assert "sensitive" not in caplog.text


def test_disabled_ingestion_ignores_spend_limit(portable, monkeypatch):
    monkeypatch.setenv("SPEND_LIMIT_USD", "unused")
    assert Config.from_env().ingestion_provider == "none"
