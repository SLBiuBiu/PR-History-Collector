# Security reporting

Include the affected release tag or commit in your report. The project has no separate maintenance branches.

Use [GitHub private vulnerability reporting](https://github.com/the-peretz/PR-History-Collector/security/advisories/new) to contact the maintainers. Keep findings out of public issues, pull requests and logs. Include the deployment mode, impact and a minimal synthetic reproduction. Omit tokens, private repository content and identifying infrastructure details.

For suspected exposure, restrict access and notify the deployment operator promptly. Revoke affected credentials, review access and check copies in history, indexes, backups and provider requests. Coordinate remediation and disclosure privately.

See [access boundaries](docs/architecture.md#who-can-read-the-data) and [deployment guidance](docs/deployment.md). Treat retrieved text and model output as untrusted.
