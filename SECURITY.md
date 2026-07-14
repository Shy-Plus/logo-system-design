# Security policy

## Reporting

Please report suspected vulnerabilities privately to `654467141@qq.com`. Do not open a public issue for credential exposure, arbitrary file access, path traversal, unsafe SVG execution or archive extraction flaws.

Include the affected script, minimal reproduction, platform and expected impact. You should receive an acknowledgement within seven days; this is a response target, not a security warranty.

## Security model

The production and verification tools treat SVG, JSON evidence, paths and ZIP members as untrusted input. They enforce local renderer resolution, no-follow snapshots, private temporary permissions, allowlisted SVG structures, normalized package paths, declared manifest membership and evidence-chain consistency.

The routing audit validates a supplied event log or self-report. It does not independently observe the network and cannot prove the absence of omitted activity.
