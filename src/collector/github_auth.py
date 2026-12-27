from __future__ import annotations

import datetime as dt
import time
from dataclasses import dataclass

import httpx
import jwt as pyjwt

GITHUB_API = "https://api.github.com"


def build_app_jwt(app_id: str, private_key_pem: str, now: int) -> str:
    payload = {"iat": now - 60, "exp": now + 600, "iss": app_id}
    return pyjwt.encode(payload, private_key_pem, algorithm="RS256")


@dataclass
class InstallationToken:
    token: str
    expires_at: dt.datetime


class TokenProvider:
    def __init__(self, app_id, installation_id, private_key_pem, http: httpx.Client):
        self.app_id = app_id
        self.installation_id = installation_id
        self.private_key_pem = private_key_pem
        self.http = http
        self._cached: InstallationToken | None = None

    def _expired(self) -> bool:
        if self._cached is None:
            return True
        now = dt.datetime.now(dt.timezone.utc)
        return self._cached.expires_at - now < dt.timedelta(minutes=5)

    def get_token(self) -> str:
        if not self._expired():
            return self._cached.token
        app_jwt = build_app_jwt(self.app_id, self.private_key_pem, int(time.time()))
        resp = self.http.post(
            f"{GITHUB_API}/app/installations/{self.installation_id}/access_tokens",
            headers={
                "Accept": "application/vnd.github+json",
                "Authorization": f"Bearer {app_jwt}",
                "X-GitHub-Api-Version": "2022-11-28",
            },
        )
        resp.raise_for_status()
        data = resp.json()
        expires_at = dt.datetime.fromisoformat(data["expires_at"].replace("Z", "+00:00"))
        self._cached = InstallationToken(token=data["token"], expires_at=expires_at)
        return self._cached.token
