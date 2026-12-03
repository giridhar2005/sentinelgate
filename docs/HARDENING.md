# Hardening release gate

This branch is a candidate for review, not a production security certification.

- Standard authentication no longer accepts predictable default administrator credentials.
  Explicit loopback demo mode is separate. Configure a unique administrator token.
- Virtual-key identifiers in new cache and gateway audit records are hashes, not bearer tokens.
  Old records may still contain credentials. Rotate affected credentials and review database,
  WAL, backup and audit retention before production use. Do not delete evidence automatically.
- Cache namespaces now include protocol, max tokens and additional request settings.
  Auto-routed and recognized sensitive requests bypass caching. Old chat entries are not reused.
  Regex detection is not comprehensive data-loss prevention.
- SQLite rate-limit admission is serialized across connections. Dollar-budget reservations,
  billing for speculative hedges, and streaming usage reconciliation remain open. A transactional
  reservation/settlement API is available but is not yet wired into provider dispatch.
- Gateway SSE responses are bounded and fully validated before release, including late and
  fragmented tool calls. This changes time-to-first-token: live incremental delivery remains
  a follow-up. Unrecognized event formats fail closed; regex detection is not comprehensive.
- Before deployment: pass the full CI matrix, CodeQL, dependency and container scans, provider
  contract tests, independent security review, and sustained load tests.

No production deployment or database migration is performed by this pull request.
