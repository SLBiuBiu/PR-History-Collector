from pathlib import Path

import yaml


ROOT = Path(__file__).resolve().parents[2]


def test_compose_service_boundaries():
    services = yaml.safe_load((ROOT / "docker-compose.yml").read_text())["services"]
    assert {name for name, spec in services.items() if not spec.get("profiles")} == {"portal"}
    assert services["postgres"]["profiles"] == ["pgvector"]
    assert services["mcp"]["profiles"] == ["mcp"]
    for spec in services.values():
        assert spec["healthcheck"]["test"]
        assert "env_file" not in spec
        assert all(port.startswith("127.0.0.1:") for port in spec.get("ports", []))
    assert "ports" not in services["postgres"]
    assert services["mcp"]["volumes"] == ["history:/history:ro"]
    assert "history:/history" in services["portal"]["volumes"]
    assert "state:/state" in services["portal"]["volumes"]
    for credential, owner in [
        ("OIDC_GOOGLE_WORKSPACE_DOMAIN", "portal"),
        ("OIDC_ADMIN_EMAILS", "portal"),
        ("OIDC_CLIENT_SECRET", "portal"),
        ("GITHUB_PRIVATE_KEY_PEM", "portal"),
        ("OPENAI_API_KEY", "portal"),
        ("GATEWAY_API_KEY", "portal"),
        ("PGVECTOR_DSN", "portal"),
        ("MCP_BEARER_TOKEN", "mcp"),
        ("POSTGRES_PASSWORD", "postgres"),
    ]:
        assert [name for name, spec in services.items() if credential in spec["environment"]] == [owner]


def test_image_build_inputs():
    patterns = (ROOT / ".dockerignore").read_text().splitlines()
    assert patterns[0] == "**"
    for pattern in patterns[1:]:
        if pattern.startswith("!"):
            assert pattern in {"!LICENSE", "!README.md", "!uv.lock", "!pyproject.toml"} or (
                pattern.startswith("!src/") and pattern.endswith((".py", ".html", ".js", ".css"))
            )
    dockerfile = (ROOT / "deploy/docker/Dockerfile").read_text()
    assert "README.md" in dockerfile
    assert "uv sync --frozen" in dockerfile
    assert "USER 10001:10001" in dockerfile
