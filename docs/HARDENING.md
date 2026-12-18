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
- Semantic lookup scans at most 4096 recent candidates per partition by default, in batches
  of 256 embeddings; only the winning response is fetched. Model-vector format is versioned,
  exact keys use canonical message JSON, writes replace duplicates and prune up to 256 expired
  rows. Old cache entries may miss after upgrade. This is a bounded approximate search, not an
  ANN index or a guarantee of the globally closest match; total disk quotas remain open.
- SQLite rate-limit admission is serialized across connections. Each live chat provider attempt
  reserves an estimated input/output allowance before dispatch, including retries and hedges.
  Provider-reported usage settles the reservation once. Explicit rejection responses release it;
  ambiguous failures, cancellation, and missing usage retain the hold for reconciliation.
  Sandbox calls do not generate billable spend. Estimates are not a provider invoice or hard
  ceiling: pricing, tokenizers, multimodal input, and provider-specific charges may differ.
  Pending holds remain for their UTC admission day; an operator reconciliation UI, per-key
  dollar enforcement, embeddings, and actual invoice reconciliation remain open.
- Gateway SSE responses are bounded and fully validated before release, including late and
  fragmented tool calls. This changes time-to-first-token: live incremental delivery remains
  a follow-up. Unrecognized event formats fail closed; regex detection is not comprehensive.
- CI pins uv and its Node 24 setup action, installs locked dependencies, explicitly selects
  and asserts the Python matrix interpreter, and blocks fixable HIGH/CRITICAL container findings.
  Docker uses the Python lockfile and upgrades the affected OS library. Frontend lockfile,
  immutable base-image digests, unfixed-vulnerability review and full build reproducibility
  remain open. Container scans and matrix checks must confirm these changes.
- Before deployment: pass the full CI matrix, CodeQL, dependency and container scans, provider
  contract tests, independent security review, and sustained load tests.

No production deployment or database migration is performed by this pull request.
