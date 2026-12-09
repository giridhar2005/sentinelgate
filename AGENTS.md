# SentinelGate engineering guidance

The accepted baseline audit is in [docs/audit/BASELINE_AUDIT.md](docs/audit/BASELINE_AUDIT.md). [ROADMAP_V2.md](ROADMAP_V2.md) defines the implementation order and acceptance criteria. Read [HANDOFF.md](HANDOFF.md) for the latest verified checkpoint and next action before changing code.

- Work on `v2/foundation-audit` in small verified local commits. Do not push to main or add AI co-author trailers.
- The current scope is Phase 2B, Security Boundaries and Atomic Resource Accounting. Preserve routing and UI behavior outside the security and accounting changes. Defer Phase 3, learned routing, and frontend redesign.
- Compare relevant changes against `origin/hardening/production-readiness` at `631b1b3`. Reuse verified work selectively and document the disposition.
- Test against the committed locks. Report missing tools, denied access, or unavailable verification explicitly. Keep every vulnerability gate blocking per its configured policy.
- Keep offline tests independent of downloaded model weights. Use the separate model-dependent job to prove that the real ONNX path still works.
- Add regression coverage for changed behavior and update the handoff after each milestone with commands, results, commit references, and the next action.
