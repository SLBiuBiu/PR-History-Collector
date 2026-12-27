# Project attribution review

The owner confirmed permission to publish the adapted source and tests under the
[Apache License 2.0](../../LICENSE) and confirmed that required notices are included.
This confirmation covers the source repository based on revision `8873c1c`.
Review new contributions and separately distributed artifacts for their own obligations.

The baseline review covered the 18 collector modules and 16 existing test and
fixture files listed in tasks 2 through 8 of the
[collector plan](../superpowers/plans/2026-12-27-collector-baseline.md).
Their headers and contents showed no copyright, license or attribution notices
to reproduce. This review excluded upstream repository-level documents.
Third-party dependencies retain their own licenses. See the
[runtime license inventory](runtime-licenses.md) for the current lockfile.

## Expanded release scope

The candidate now also includes provider adapters, indexing, mining, MCP,
the advisor and embedded workflow copy, portal code and static assets,
additional tests, deployment templates and documentation. The dashboard
image shows the local portal with synthetic data. A text search of tracked
source, tests, deployment files and workflows found no explicit copyright,
SPDX, attribution or “licensed under” markers. This limited check cannot
establish provenance or permission.

For future releases, verify contributor authority and preserve required notices.
Review the contents of each distribution, including base images and bundled binaries,
and keep private agreements and personal information out of the repository.
