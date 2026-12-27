# Project attribution review

**Publication is blocked pending clearance.** The proposed project license is
[Apache License 2.0](../../LICENSE). The package metadata records that choice.
Redistribution rights for the adapted code remain unverified.

The baseline review covered the 18 collector modules and 16 existing test and
fixture files listed in tasks 2 through 8 of the
[collector plan](../superpowers/plans/2026-12-27-collector-baseline.md).
Their headers and contents showed no copyright, license or attribution notices
to reproduce. This review excluded upstream repository-level documents.
Third-party dependencies retain their own licenses. See the
[runtime license inventory](runtime-licenses.md) for the current lockfile.

Before publication, confirm permission from the rights holders to distribute
the adapted source and tests under Apache 2.0. Review upstream terms and
third-party obligations for the release contents, preserve required notices
and add a root NOTICE file if applicable. Record the clearance here and obtain
explicit authorization from the project owner to publish.

## Expanded release scope

The candidate now also includes provider adapters, indexing, mining, MCP,
the advisor and embedded workflow copy, portal code and static assets,
additional tests, deployment templates and documentation. The dashboard
image shows the local portal with synthetic data. A text search of tracked
source, tests, deployment files and workflows found no explicit copyright,
SPDX, attribution or “licensed under” markers. This limited check cannot
establish provenance or permission.

The following items remain open.

- Confirm the origins and redistribution terms of all adapted components,
  fixtures, prompts, icons, images and documentation, including material
  governed by repository-level agreements. Record rights-holder approval
  and contributor authority, including applicable employer permissions.
- Inventory the actual contents of each distribution separately. Review
  dependency, base image, bundled binary and other third-party terms. Keep
  required license texts, acknowledgments, change notices and any applicable
  NOTICE material with the relevant artifacts.
- Record the reviewed revisions, evidence and remaining exclusions without
  exposing private agreements or identities. Verify author metadata and scan
  the complete history and release artifacts before seeking publication approval.
