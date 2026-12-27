# PR History Collector

The `pr-collector` command collects GitHub pull request history, writes records
and knowledge base documents to Amazon S3, and starts Amazon Bedrock ingestion.
This baseline uses one collector lock across repositories. Live collection
requires AWS services and a GitHub App installation.

**Publication is blocked** pending [redistribution and attribution review](docs/development/attribution.md).

## Check the collector

Use uv and Python 3.12 from the repository root. The initial sync needs network
access. After that, lint and test offline without GitHub or AWS credentials.
Pytest disables sockets and uses simulated services.

```sh
uv sync --locked --python 3.12
uv run --offline --frozen ruff check src tests
uv run --offline --frozen pytest -q
```

For a secret scan of the test directory, set `PYTHONDONTWRITEBYTECODE=1`
before running pytest in a clean checkout. Python bytecode caches can contain
complete synthetic credentials from the redaction tests.

Build and inspect the wheel, then check that its CLI entry point imports in
an isolated environment. These steps may download dependencies. The import
check leaves the collector idle.

```sh
uv build --wheel
python3 -m zipfile -l dist/pr_collector-0.1.0-py3-none-any.whl
uv run --isolated --no-project --with dist/pr_collector-0.1.0-py3-none-any.whl python -I -c 'from collector.__main__ import main; assert callable(main)'
```

## Runtime configuration

Supply AWS credentials through the AWS SDK credential chain and inject the
GitHub App key securely at runtime. Keep private keys out of the checkout.

| Environment variable | Purpose |
| --- | --- |
| `GITHUB_APP_ID` | GitHub App identifier |
| `GITHUB_INSTALLATION_ID` | Numeric installation identifier for the repositories |
| `GITHUB_PRIVATE_KEY_PEM` | PEM contents of the App private key |
| `REPOS` | Comma-separated repositories such as `example/widgets`. Omit to read `_config/repos.json` from S3. |
| `S3_BUCKET` | Bucket for records, documents and collector state |
| `KB_ID` | Bedrock knowledge base identifier |
| `KB_DATA_SOURCE_ID` | Bedrock data source identifier |
| `SPEND_LIMIT_USD` | Positive threshold for estimated embedding costs. Defaults to 250 USD and cannot cap the AWS bill. |
| `AWS_REGION` | AWS region, defaulting to `us-east-1` |

## Handling repository content

Redaction is best effort. Pattern matching can miss secrets and remove harmless
text. Treat stored records and indexed documents as sensitive and restrict
read and query access according to repository permissions.

CI fix comments now use the generic prefix `<!-- ci-fix v` within the first 200
characters after leading whitespace. Update comment producers that use older
markers. Anyone can supply the prefix, so it does not authenticate the author.
