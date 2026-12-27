# Foundation and collector baseline implementation plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Package the existing GitHub collector as a sanitized, independently tested Python distribution with a credential-free test suite.

**Architecture:** Preserve the existing collector's behavior behind the pr-collector CLI while moving its Python package into src/collector. This milestone retains the AWS runtime dependencies and the current lock granularity. Filesystem collection, per-repository leases, optional AI and provider extraction belong to the second milestone. The next four plans cover knowledge and review, portal and Compose, cloud deployment, and release checks.

**Tech Stack:** Python 3.12, Hatchling, uv, pytest, Ruff, HTTPX, PyJWT, boto3 and GitHub Actions.

---

## Working boundaries

Run every command from the new repository root. The original checkout is read-only input. Read only the named files from its src/pr_collector and tests directories. Review each file in memory before writing it here. Exclude organization names, account numbers, private URLs, internal comments, credentials and local paths. Never copy fixtures, history, lockfiles, deployment settings or a whole directory. Use invented examples such as example/widgets and account 123456789012. Preserve required upstream notices. Document unresolved rights without naming private parties in public files and keep publication blocked until cleared.

Before each commit run `bounded_run gitleaks stdin --redact --no-banner < path/to/reviewed-file` for each named file, substituting its actual path. Resolve findings before staging. Use the project identity for each local commit to avoid embedding a work address. Check Git author and committer overrides first. The following shell function stages only named paths and stops on whitespace errors.

```sh
commit_collector_change() {
  local message="$1"
  shift
  git add -- "$@" && git diff --cached --check &&
  GIT_AUTHOR_NAME="PR History Collector Contributors" \
  GIT_COMMITTER_NAME="PR History Collector Contributors" \
  GIT_AUTHOR_EMAIL="contributors@pr-history-collector.invalid" \
  GIT_COMMITTER_EMAIL="contributors@pr-history-collector.invalid" \
  git -c commit.gpgsign=false commit -m "$message"
}
```

Run one foreground command at a time. Bound each build and test to 180 seconds using the runner timeout or the following wrapper. Use single-process pytest. No live collector invocation, cloud provisioning, push or publication.

```sh
bounded_run() {
  python3 -c 'import subprocess,sys; sys.exit(subprocess.run(sys.argv[1:],timeout=180).returncode)' "$@"
}
```

## File map

Root metadata defines packaging and licensing. tests/conftest.py owns isolated credentials and object-store fakes. tests/unit contains module-level regression tests. tests/integration contains orchestration and CLI tests. The module groups below are the complete input allowlist, including tests with the same basenames. Rename pr_collector to collector in absolute imports, mock targets, logger assertions and subprocess snippets. Retain relative imports and the pr-collector command. Use the reviewed source as the implementation for each named module, with the specific changes below. Keep file names and behavior stable within the package.

### Task 1 — Package and license

- [ ] Check `git status --short --branch` for a clean main branch. Review source headers, distribution rights and existing notices. Record the scope and outstanding permissions in docs/development/attribution.md. Include required NOTICE material when applicable. Do not claim ownership of third-party code.
- [ ] Write tests/unit/test_package.py with this metadata contract.

```python
from importlib.metadata import distribution

def test_collector_entry_point():
    dist = distribution("pr-collector")
    assert dist.version == "0.1.0"
    entries = {e.name: e.value for e in dist.entry_points if e.group == "console_scripts"}
    assert entries == {"pr-collector": "collector.__main__:main"}
```

- [ ] Run `bounded_run uv run --isolated --no-project --with pytest pytest -q tests/unit/test_package.py`. Expect PackageNotFoundError.
- [ ] Create .gitignore with one pattern per line for .env, .env.*, !.env.example, *.pem, *.key, *.tfstate*, *.tfvars, .terraform/, .venv/, __pycache__/, .pytest_cache/, .ruff_cache/, .coverage, dist/, build/ and .DS_Store. Create empty src/collector/__init__.py. Obtain LICENSE using `curl --fail --max-time 30 https://www.apache.org/licenses/LICENSE-2.0.txt -o LICENSE` and verify the complete Apache 2.0 text including its appendix.
- [ ] Write pyproject.toml as follows.

```toml
[project]
name = "pr-collector"
version = "0.1.0"
requires-python = ">=3.12"
license = "Apache-2.0"
license-files = ["LICENSE", "NOTICE*"]
dependencies = ["httpx>=0.27", "pyjwt[crypto]>=2.8", "boto3>=1.34"]

[project.scripts]
pr-collector = "collector.__main__:main"

[dependency-groups]
dev = ["pytest>=8", "respx>=0.21", "moto>=5", "pytest-mock>=3", "ruff>=0.6", "pytest-socket>=0.7"]

[build-system]
requires = ["hatchling>=1.27"]
build-backend = "hatchling.build"

[tool.hatch.build.targets.wheel]
packages = ["src/collector"]

[tool.pytest.ini_options]
testpaths = ["tests"]
addopts = "--disable-socket"

[tool.ruff]
line-length = 120
target-version = "py312"

[tool.ruff.lint]
select = ["E", "F", "W"]
```

- [ ] Run `bounded_run uv lock --python 3.12`, inspect uv.lock for private indexes, then `bounded_run uv sync --locked --python 3.12`. Expect a new local environment. Run `bounded_run uv run --offline --frozen pytest -q tests/unit/test_package.py` and expect one pass.
- [ ] Run `commit_collector_change "Set up collector packaging and licensing" .gitignore LICENSE pyproject.toml uv.lock src/collector/__init__.py tests/unit/test_package.py docs/development/attribution.md` including NOTICE if required.

### Task 2 — Isolated fixtures and configuration

- [ ] Migrate tests/unit/test_config.py and tests/unit/test_repo_config.py. Exclude only the two test_miner_consolidate functions and their decorators until the miner milestone. Replace the FAKE assertion with `assert cfg.github_private_key_pem.splitlines()[1] not in repr(cfg)`. Retain absent versus blank REPOS cases. Use ExampleOrg/Foo and exampleorg/foo in normalization assertions.
- [ ] Rebuild tests/conftest.py from the reviewed base_env, _Body, RecordingS3 and s3 definitions. Replace the SNS account with the synthetic number. Remove the disk key hook, fake key literal and unused runtime fake. Give base_env a test_private_key argument and use it for GITHUB_PRIVATE_KEY_PEM. Add this fixture setup.

```python
import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa

@pytest.fixture(scope="session")
def test_private_key():
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    return key.private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.TraditionalOpenSSL,
        serialization.NoEncryption(),
    ).decode("ascii")

@pytest.fixture(autouse=True)
def isolate_cloud(monkeypatch):
    monkeypatch.setenv("AWS_EC2_METADATA_DISABLED", "true")
    monkeypatch.setenv("AWS_ACCESS_KEY_ID", "testing")
    monkeypatch.setenv("AWS_SECRET_ACCESS_KEY", "testing")
    for name in ("AWS_PROFILE", "AWS_SESSION_TOKEN", "REPOS", "FULL_BACKFILL", "SPEND_LIMIT_USD"):
        monkeypatch.delenv(name, raising=False)
```

- [ ] Run `bounded_run uv run --offline --frozen pytest -q tests/unit/test_config.py tests/unit/test_repo_config.py`. Expect missing collector.config or collector.repo_config.
- [ ] Migrate src/collector/config.py and src/collector/repo_config.py together. Preserve lazy imports and the strict knowledge base IDs for this baseline. Repeat the command and expect all tests to pass.
- [ ] Run `commit_collector_change "Validate collector configuration with isolated fixtures" tests/conftest.py tests/unit/test_config.py tests/unit/test_repo_config.py src/collector/config.py src/collector/repo_config.py`.

### Task 3 — GitHub reads

- [ ] Adapt the following tests from their reviewed source counterparts in tests/. Create `tests/unit/test_github_auth.py tests/unit/test_github_client.py`. Remove both Path imports and module-level key reads. Pass test_private_key directly to both auth tests. In test_github_client.py declare `TEST_PRIVATE_KEY: str` and set it with `monkeypatch.setitem(globals(), "TEST_PRIVATE_KEY", test_private_key)` inside a function-scoped `@pytest.fixture(autouse=True)` accepting monkeypatch and test_private_key. Keep respx mock routes, JWT claim checks, token caching, pagination, diff errors and bounded retry assertions.

- [ ] Run `bounded_run uv run --offline --frozen pytest -q tests/unit/test_github_auth.py tests/unit/test_github_client.py`. Expect an import failure for the missing github_auth module.
- [ ] Migrate the reviewed modules into `src/collector/github_auth.py src/collector/github_client.py src/collector/queries.py`. Preserve query variables, rate-limit handling and injectable clock and sleep functions.
- [ ] Repeat `bounded_run uv run --offline --frozen pytest -q tests/unit/test_github_auth.py tests/unit/test_github_client.py`. Expect all cases to pass without live service calls.
- [ ] Run `commit_collector_change "Port github reads with offline regression tests" src/collector/github_auth.py src/collector/github_client.py src/collector/queries.py tests/unit/test_github_auth.py tests/unit/test_github_client.py`.

### Task 4 — Records and redaction

- [ ] Adapt the following tests from their reviewed source counterparts in tests/. Create `tests/unit/test_redact.py tests/unit/test_kb_doc.py tests/unit/test_records.py tests/unit/test_bots.py`. Use the neutral `<!-- ci-fix v1 -->` prefix in synthetic comment bodies and assertions, including v2 detection and late-marker rejection. Construct dummy token examples from string fragments where scanners would mistake them for credentials. Create test_bots.py with the test below.

```python
from collector.bots import is_bot

def test_public_bot_logins():
    assert is_bot("GitHub-Actions")
    assert is_bot("automation[bot]")
    assert not is_bot("example-user")
    assert not is_bot(None)
```

- [ ] Run `bounded_run uv run --offline --frozen pytest -q tests/unit/test_redact.py tests/unit/test_kb_doc.py tests/unit/test_records.py tests/unit/test_bots.py`. Expect an import failure for the missing redact module.
- [ ] Migrate the reviewed modules into `src/collector/redact.py src/collector/kb_doc.py src/collector/records.py src/collector/bots.py`. Set `CI_FIX_MARKER_PREFIX = "<!-- ci-fix v"` and use `BOT_LOGINS = frozenset({"github-actions", "dependabot", "renovate", "copilot-pull-request-reviewer"})`. Preserve suffix handling, redaction order, truncation, JSON fields and document metadata.
- [ ] Repeat `bounded_run uv run --offline --frozen pytest -q tests/unit/test_redact.py tests/unit/test_kb_doc.py tests/unit/test_records.py tests/unit/test_bots.py`. Expect all cases to pass without live service calls.
- [ ] Run `commit_collector_change "Port records and redaction with offline regression tests" src/collector/redact.py src/collector/kb_doc.py src/collector/records.py src/collector/bots.py tests/unit/test_redact.py tests/unit/test_kb_doc.py tests/unit/test_records.py tests/unit/test_bots.py`.

### Task 5 — Storage and run state

- [ ] Adapt the following tests from their reviewed source counterparts in tests/. Create `tests/unit/test_storage.py tests/unit/test_run_lock.py tests/unit/test_run_record.py tests/unit/test_spend_guard.py tests/unit/test_spend_state.py`. Retain RecordingS3, ETag preconditions, stale lock handling, redacted error snapshots, invalid spend values and pending-token replay tests.

- [ ] Run `bounded_run uv run --offline --frozen pytest -q tests/unit/test_storage.py tests/unit/test_run_lock.py tests/unit/test_run_record.py tests/unit/test_spend_guard.py tests/unit/test_spend_state.py`. Expect an import failure for the missing storage module.
- [ ] Migrate the reviewed modules into `src/collector/storage.py src/collector/run_lock.py src/collector/run_record.py src/collector/spend_guard.py src/collector/spend_state.py`. Keep key formats, conditional writes and fail-closed behavior for corrupt spend state. Preserve shared lock utilities without importing miner code.
- [ ] Repeat `bounded_run uv run --offline --frozen pytest -q tests/unit/test_storage.py tests/unit/test_run_lock.py tests/unit/test_run_record.py tests/unit/test_spend_guard.py tests/unit/test_spend_state.py`. Expect all cases to pass without live service calls.
- [ ] Run `commit_collector_change "Port storage and run state with offline regression tests" src/collector/storage.py src/collector/run_lock.py src/collector/run_record.py src/collector/spend_guard.py src/collector/spend_state.py tests/unit/test_storage.py tests/unit/test_run_lock.py tests/unit/test_run_record.py tests/unit/test_spend_guard.py tests/unit/test_spend_state.py`.

### Task 6 — Ingestion and metrics

- [ ] Adapt the following tests from their reviewed source counterparts in tests/. Create `tests/unit/test_bedrock.py`. Keep fake ingestion responses and metric error assertions.

- [ ] Run `bounded_run uv run --offline --frozen pytest -q tests/unit/test_bedrock.py`. Expect an import failure for the missing metrics module.
- [ ] Migrate the reviewed modules into `src/collector/metrics.py src/collector/bedrock.py`. Retain client injection, terminal error handling and existing metric units.
- [ ] Repeat `bounded_run uv run --offline --frozen pytest -q tests/unit/test_bedrock.py`. Expect all cases to pass without live service calls.
- [ ] Run `commit_collector_change "Port ingestion and metrics with offline regression tests" src/collector/metrics.py src/collector/bedrock.py tests/unit/test_bedrock.py`.

### Task 7 — Collection orchestration

- [ ] Adapt the following tests from their reviewed source counterparts in tests/. Create `tests/integration/test_collector.py`. Keep the synthetic page failures, stored cursor resume, seeded backlog and early spend halt scenarios.

- [ ] Run `bounded_run uv run --offline --frozen pytest -q tests/integration/test_collector.py`. Expect an import failure for the missing collector module.
- [ ] Migrate the reviewed modules into `src/collector/collector.py`. Preserve the ordering of durable writes, checkpoints and ingestion. Check failed pages cannot move the cursor past an unprocessed PR.
- [ ] Repeat `bounded_run uv run --offline --frozen pytest -q tests/integration/test_collector.py`. Expect all cases to pass without live service calls.
- [ ] Run `commit_collector_change "Port collection orchestration with offline regression tests" src/collector/collector.py tests/integration/test_collector.py`.

### Task 8 — CLI wiring

- [ ] Adapt the following tests from their reviewed source counterparts in tests/. Create `tests/integration/test_collector_main.py`. Change `parents[1]` to `parents[2]` in SRC_DIR. Set `timeout=30` on subprocess.run and keep its import-only test. Preserve mocked AWS clients, SIGTERM cleanup, lock contention and exit codes.

- [ ] Run `bounded_run uv run --offline --frozen pytest -q tests/integration/test_collector_main.py`. Expect an import failure for the missing __main__ module.
- [ ] Migrate the reviewed modules into `src/collector/__main__.py`. Retain delayed SDK imports, run accounting and finally-based lock release. Avoid printing secrets in configuration errors.
- [ ] Repeat `bounded_run uv run --offline --frozen pytest -q tests/integration/test_collector_main.py`. Expect all cases to pass without live service calls.
- [ ] Run `commit_collector_change "Port cli wiring with offline regression tests" src/collector/__main__.py tests/integration/test_collector_main.py`.

### Task 9 — Offline checks and distribution

- [ ] Create README.md with the baseline scope, Python 3.12 setup, commands below, best-effort redaction limits and the distinction between offline tests and an AWS-backed runtime. Document the generic CI marker change. List GitHub App settings, REPOS, S3_BUCKET, KB_ID, KB_DATA_SOURCE_ID and SPEND_LIMIT_USD. Do not include real values or claim local runtime support.
- [ ] Run `bounded_run uv run --offline --frozen ruff check src tests` and `bounded_run uv run --offline --frozen pytest -q`. Resolve failures at the cause. Check that no fixture keys were created via `find tests -name '*.pem'` (empty). Verify no original package imports remain with `git grep -n pr_collector -- src tests` (no matches).
- [ ] Run `bounded_run uv build --wheel` then `python3 -m zipfile -l dist/pr_collector-0.1.0-py3-none-any.whl`. Expect collector modules, license and entry point metadata with no tests, keys or deployment files. Smoke-test the installed wheel outside the source import path via `bounded_run uv run --isolated --no-project --with dist/pr_collector-0.1.0-py3-none-any.whl python -I -c 'from collector.__main__ import main; assert callable(main)'`.
- [ ] Review the full staged and committed file list, detected URLs, email addresses, account numbers and bot names against the private inputs. Keep search terms outside tracked files. Run `bounded_run gitleaks dir --redact --no-banner src` and `bounded_run gitleaks dir --redact --no-banner tests` before committing the respective files. Run `bounded_run gitleaks git --redact --no-banner .` after the final commit. Expect no leaks. Investigate every finding and keep publication blocked on unresolved matches.
- [ ] Create .github/workflows/ci.yml with read-only permissions and no deployment credentials. Dependency installation needs network access. Tests use cached dependencies with sockets disabled.

```yaml
name: Collector checks
on: [push, pull_request]
permissions:
  contents: read
jobs:
  baseline:
    runs-on: ubuntu-latest
    timeout-minutes: 10
    steps:
      - uses: actions/checkout@v4
        with:
          persist-credentials: false
      - uses: astral-sh/setup-uv@v6
      - run: uv sync --locked --python 3.12
      - run: uv run --offline --frozen ruff check src tests
      - run: uv run --offline --frozen pytest -q
      - run: uv build --wheel
```

- [ ] Run `commit_collector_change "Document and verify the offline collector baseline" README.md .github/workflows/ci.yml`. Verify `git status --short` and `git remote -v` are empty. Report test counts, lint, build, privacy findings, attribution status and live checks still unverified. Leave all six-component release claims until the release milestone.
