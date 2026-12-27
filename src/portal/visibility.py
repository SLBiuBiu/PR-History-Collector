from time import monotonic

import httpx
from fastapi import HTTPException

from collector.github_auth import GITHUB_API, TokenProvider
from .auth import secret
from .settings import valid


def check_visibility(repo, values):
    app = values["GITHUB_APP_ID"]
    installation = values["GITHUB_INSTALLATION_ID"]
    key = secret("GITHUB_PRIVATE_KEY_PEM")
    if not (
        app and installation and key and valid("GITHUB_APP_ID", app) and valid("GITHUB_INSTALLATION_ID", installation)
    ):
        raise HTTPException(422, "Configure GitHub App credentials on the portal server to check access")
    # Public repositories are readable without an installation. Check membership explicitly.
    try:
        deadline = monotonic() + 12
        with httpx.Client(timeout=5) as client:
            token = TokenProvider(app, installation, key, client).get_token()
            for page in range(1, 101):
                if monotonic() >= deadline:
                    break
                response = client.get(
                    GITHUB_API + "/installation/repositories",
                    params={"page": page, "per_page": 100},
                    headers={"Authorization": f"Bearer {token}"},
                )
                response.raise_for_status()
                entries = response.json()["repositories"]
                if any(item["full_name"].lower() == repo for item in entries):
                    return
                if len(entries) < 100:
                    raise HTTPException(422, "Repository is outside this GitHub App installation")
    except HTTPException:
        raise
    except Exception:
        raise HTTPException(503, "Could not verify GitHub App access") from None
    raise HTTPException(503, "Could not finish checking the GitHub App repository list")
