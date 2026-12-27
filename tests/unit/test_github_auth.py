import httpx
import jwt as pyjwt
import respx

from collector.github_auth import TokenProvider, build_app_jwt


def test_build_app_jwt_has_expected_claims(test_private_key):
    token = build_app_jwt("123456", test_private_key, now=1_700_000_000)
    # decode without verifying exp to inspect claims
    decoded = pyjwt.decode(token, options={"verify_signature": False})
    assert decoded["iss"] == "123456"
    assert decoded["iat"] == 1_700_000_000 - 60
    assert decoded["exp"] == 1_700_000_000 + 600


@respx.mock
def test_token_provider_fetches_and_caches(test_private_key):
    respx.post("https://api.github.com/app/installations/987654/access_tokens").mock(
        return_value=httpx.Response(
            201,
            json={
                "token": "v1.abc",
                "expires_at": "2999-01-01T00:00:00Z",
            },
        )
    )
    with httpx.Client() as client:
        tp = TokenProvider("123456", 987654, test_private_key, client)
        assert tp.get_token() == "v1.abc"
        assert tp.get_token() == "v1.abc"  # cached, no second call
    assert respx.calls.call_count == 1
