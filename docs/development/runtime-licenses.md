# Runtime license inventory

The 0.1.0 candidate locks 81 runtime packages across platforms and extras.
The table uses the local macOS CPython 3.12 environment for 77 packages.
For jeepney, SecretStorage, pywin32 and pywin32-ctypes the inventory uses
wheel metadata verified against SHA-256 hashes in uv.lock. These packages were
not installed. The pywin32 wheel for CPython 3.12 on Windows x64 also bundles
separate license texts for components including Scintilla and adodbapi.
Review those notices and the actual target-platform files before redistribution.
For each installed version the first available field is shown in this order
— License-Expression, license classifier names, then License.

Recreate the package list after changing the lockfile.

```sh
uv sync --locked --all-extras --python 3.12
uv export --frozen --all-extras --no-dev --no-emit-project --no-hashes --no-annotate --no-header
```

Compare the list with installed metadata via Python’s `importlib.metadata`.
Metadata can omit terms, exceptions and notices. Review actual license files
and bundled code for each shipped platform, especially binary wheels such as
psycopg-binary. Check build and development tools, images, operating system
packages and deployment dependencies separately. Follow the
[attribution review](attribution.md) before any distribution.

| Package | Version | Declared license or review status |
| --- | --- | --- |
| aiofile | 3.12.3 | Apache-2.0 |
| annotated-doc | 0.0.7 | MIT |
| annotated-types | 0.8.0 | MIT |
| anyio | 4.16.0 | MIT |
| attrs | 26.1.0 | MIT |
| authlib | 1.10.0 | BSD-3-Clause |
| beartype | 0.23.1 | MIT |
| boto3 | 1.45.8 | Apache-2.0 |
| botocore | 1.45.8 | Apache-2.0 |
| cachetools | 8.0.5 | MIT |
| caio | 0.12.2 | Apache-2.0 |
| certifi | 2026.11.20 | Mozilla Public License 2.0 (MPL 2.0) |
| cffi | 2.1.1 | MIT-0 |
| click | 8.5.1 | BSD-3-Clause |
| cryptography | 51.0.1 | Apache-2.0 OR BSD-3-Clause |
| cyclopts | 5.10.0 | Apache-2.0 |
| dnspython | 2.9.2 | ISC |
| docstring-parser | 0.18.0 | MIT License |
| email-validator | 2.4.0 | The Unlicense (Unlicense) |
| exceptiongroup | 1.3.2 | MIT License |
| fastapi | 0.168.5 | MIT |
| fastmcp | 3.4.17 | Apache-2.0 |
| fastmcp-slim | 3.4.17 | Apache-2.0 |
| griffelib | 2.5.0 | ISC |
| h11 | 0.16.0 | MIT License |
| httpcore | 1.0.9 | BSD-3-Clause |
| httpx | 0.29.0 | BSD-3-Clause |
| httpx-sse | 0.4.3 | MIT |
| idna | 3.22 | BSD-3-Clause |
| jaraco-classes | 3.4.0 | MIT License |
| jaraco-context | 6.1.2 | MIT |
| jaraco-functools | 4.6.0 | MIT |
| jeepney | 0.9.0 | MIT |
| jmespath | 1.1.0 | MIT License |
| joserfc | 1.8.0 | BSD License |
| jsonref | 1.1.0 | MIT |
| jsonschema | 4.26.0 | MIT |
| jsonschema-path | 0.5.0 | Apache Software License |
| jsonschema-specifications | 2025.9.1 | MIT |
| keyring | 25.7.0 | MIT |
| markdown-it-py | 4.4.0 | MIT License |
| mcp | 1.30.0 | MIT License |
| mdurl | 0.1.2 | MIT License |
| more-itertools | 11.2.1 | MIT |
| openapi-pydantic | 0.6.0 | MIT License |
| opentelemetry-api | 1.46.2 | Apache-2.0 |
| packaging | 26.4 | Apache-2.0 OR BSD-2-Clause |
| pathable | 0.6.0 | Apache Software License |
| platformdirs | 4.16.0 | MIT |
| psycopg | 3.3.4 | LGPL-3.0-only |
| psycopg-binary | 3.3.4 | LGPL-3.0-only |
| py-key-value-aio | 0.4.6 | Apache-2.0 |
| pycparser | 3.12 | BSD-3-Clause |
| pydantic | 2.14.4 | MIT |
| pydantic-core | 2.50.5 | MIT |
| pydantic-settings | 2.16.4 | MIT |
| pygments | 2.21.1 | BSD-2-Clause |
| pyjwt | 2.15.1 | MIT |
| pyperclip | 1.11.0 | BSD License |
| python-dateutil | 4.0.0 | BSD-3-Clause |
| python-dotenv | 1.2.5 | BSD-3-Clause |
| python-multipart | 0.0.37 | Apache-2.0 |
| pywin32 | 312 | Python Software Foundation License |
| pywin32-ctypes | 0.2.3 | BSD-3-Clause |
| pyyaml | 6.0.5 | MIT License |
| referencing | 0.37.0 | MIT |
| rich | 15.0.0 | MIT License |
| rich-rst | 2.2.0 | MIT |
| rpds-py | 2026.6.3 | MIT |
| s3transfer | 0.19.5 | Apache Software License |
| secretstorage | 3.5.0 | BSD-3-Clause |
| sse-starlette | 4.0.3 | BSD-3-Clause |
| starlette | 1.11.2 | BSD-3-Clause |
| typing-extensions | 4.16.0 | PSF-2.0 |
| typing-inspection | 0.4.5 | MIT |
| tzdata | 2026.6 | Apache-2.0 |
| uncalled-for | 0.7.0 | MIT |
| urllib3 | 2.8.1 | MIT |
| uvicorn | 0.58.0 | BSD-3-Clause |
| watchfiles | 1.3.0 | MIT License |
| websockets | 15.0.1 | BSD License |
