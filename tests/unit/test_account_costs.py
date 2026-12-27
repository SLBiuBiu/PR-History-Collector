from unittest.mock import Mock

from fastapi import FastAPI
from fastapi.testclient import TestClient

from portal import billing
from portal.auth import require


def test_account_costs(monkeypatch):
    import pytest_socket

    pytest_socket.enable_socket()
    pytest_socket.disable_socket(allow_unix_socket=True)
    monkeypatch.delenv("PORTAL_ACCOUNT_COSTS", raising=False)
    app = FastAPI()
    billing.register(app)
    path = "/api/account-costs"
    user = {"role": "reader"}
    app.dependency_overrides[require] = lambda: user
    factory = Mock()
    monkeypatch.setattr(billing, "aws_client", factory)
    with TestClient(app) as client:
        assert client.get(path).status_code == 403
        user["role"] = "admin"
        assert client.get(path).status_code == 404
        factory.assert_not_called()
        monkeypatch.setenv("PORTAL_ACCOUNT_COSTS", "true")
        fetch = factory.return_value.get_cost_and_usage
        fetch.side_effect = [
            {"ResultsByTime": [], "NextPageToken": "next"},
            {
                "ResultsByTime": [
                    {
                        "TimePeriod": {"Start": "2026-03-01"},
                        "Groups": [
                            {
                                "Keys": ["Amazon Bedrock"],
                                "Metrics": {"UnblendedCost": {"Amount": "1.25", "Unit": "USD"}},
                            }
                        ],
                    }
                ]
            },
        ]
        result = client.get(path).json()
        assert result == [{"month": "2026-03", "service": "Amazon Bedrock", "usd": 1.25}]
        assert client.get(path).json() == result
        assert fetch.call_count == 2 and fetch.call_args.kwargs["NextPageToken"] == "next"
        assert client.get(path + "?months=13").status_code == 422
        assert client.get(path + "?months=4").status_code == 503
