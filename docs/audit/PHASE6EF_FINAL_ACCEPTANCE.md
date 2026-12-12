# SentinelGate 2.0 Phase 6E and 6F acceptance

**Local reliability and the proposed performance qualification passed. V2 production release and Phase 7 readiness are blocked.** The hardware run used the registered `a946684` source. The test-only changes through `88dd3ee` preserve those container and request-path inputs. The release target remains December 30, 2026.

## Engineering decisions

| Finding | Verification and disposition |
|---|---|
| Worker saturation could discard a paid result after dispatch. | Fixed at `e4e92fd`. A saturated one-slot worker produced 87 503s after 96 synthetic attempts settled. Bounded waiting for mandatory validation protected both complete JSON and SSE paths, and cancelled waiters release their capacity. |
| Admitted authentication audits disappeared under worker saturation. | Fixed at `199ca3e`. Authentication audits use bounded completion within existing inference admission. The one-slot post-fix window returned 96/96 results and persisted 96/96 authentication events and settlements. |
| The native ONNX SDK initialized telemetry outside the Docker environment. | Fixed at `649b0a2`. SDK opt-out occurs before FastEmbed imports ONNX. Restricted pinned-model validation and four closed lifecycle experiments passed. |
| FastAPI endpoint classifier references retained stopped gateways. | Fixed at `99681f3`. Documentation handlers obtain the app from the current request. Retained gateways fell from four to zero and fourth-cycle traced retention from 3,128,272 to 441,964 bytes. Secured docs behavior passed before collection. |
| SQLite rollback loses neither committed spend nor reservations. | Verified at `ea13f18` with pager exhaustion, injected connection failure, and exit during settlement. A surviving hold requires independently supported reconciliation before release or settlement. |
| Python 3.13 surfaced test-owned SQLite connections during app collection. | Fixed at `cf93d22`. Identified the allocation sites with tracemalloc and restored explicit test client and app teardown. |
| A 50 ms post-dispatch test relied on thread scheduling before dispatch. | Fixed at `88dd3ee`. The test asserts the requested timeout and starts the same real 50 ms cancellation boundary when the mock transport enters. The accounting and cancellation assertions remain. |

The reference findings, rejected experiments, prior checksums and historical deployment limitations remain traceable. [6E fault and lifecycle evidence](../research/PHASE6E_RELIABILITY.md) · [6F architecture, paired comparison and holdout](../research/PHASE6F_COMPETITIVE.md) · [Master issue register](PHASE_XR_ISSUES.md)

## Performance and qualification

- The diagnostic 120/s one-minute run completed 7,183 of 7,200. Its 17 local generator drops and the much higher drop rates at 220 and 400 offered requests/s bound the claim. The exact-source holdout used 60/s and completed 3,600/3,600, with p95 121.9–126.3 ms and no client or service errors. c32 burst p99 reached 1.22 s. These are proposed local gates, pending owner-approved production workload and thresholds.
- In six matched local trials against LiteLLM 1.113.3, SentinelGate produced higher concurrent goodput, while several c16 and c32 tails were worse and the isolated circuit recovery took 30.48 s versus 0.013 s. The matched lane retained static authentication and the same upstream fixture, with different durability and full-stream validation behavior. Other reviewed systems were equated architecturally. No general competitive ranking follows from the tested lane.
- Three paired before/after trials held cache classifications, encoder and provider counts, completed responses and financial state equal. Exact-hit c4 p95 rose from 20.6 to 25.5 ms and short-miss c16 p95 from 214.2 to 222.6 ms. Mixed c16 p95 fell from 391.5 to 315.3 ms. Those adverse tails remain open. Current evidence supports retaining the reliability fixes and provides no basis for further changes to canonicalization, SQLite transaction isolation, single-flight or streaming privacy.

## What the engineering changes teach

| Concept | SentinelGate example |
|---|---|
| Queueing theory | `BoundedWorkers` separates submitted work from available threads. In a stable window, Little's law relates mean concurrent work to rate and latency through `L = λW`. A queue that grows across windows signals that the offered rate exceeds service capacity. [Runtime](../../sentinelgate/core/runtime.py) |
| Concurrency | `run_until_disconnect` races the owner operation against a disconnect watcher, then awaits cleanup. A cancelled caller does not stop a running native thread, so the worker slot stays occupied until the underlying future finishes. [Runtime](../../sentinelgate/core/runtime.py) |
| Backpressure | `InferenceAdmission` rejects excess work before provider dispatch, with 503 and a retry hint. The load driver separately counts requests it could not dispatch. Those are different denominators. [Admission](../../sentinelgate/core/runtime.py) · [Load driver](../../benchmarks/gateway_soak.py) |
| Resource ownership | The application lifespan closes the router transport, telemetry, workers, cache and exporter. Endpoint callables stored by a dependency must avoid owning the app graph. The shutdown benchmark checks weak references, tasks and descriptors. [Lifespan](../../sentinelgate/main.py) · [Lifecycle harness](../../benchmarks/gateway_lifecycle.py) |
| Memory locality | `lookup_request` fetches eligible embedding blobs under the cache lock, then scores vectors outside the SQL critical section using buffer-backed NumPy views. This avoids decoding text or holding the connection throughout scoring. Python allocations and native RSS measure different storage. [Cache](../../sentinelgate/services/cache.py) |
| Fault tolerance | The per-provider circuit uses a generation to discard stale results and admits one recovery probe. The mock outage shows the recovery delay that follows from protecting the failing provider. [Circuit breaker](../../sentinelgate/core/circuit.py) |
| Transaction isolation | `BEGIN IMMEDIATE` serializes check-and-reserve. Settlement updates a reserved row and the spend aggregate in the same transaction. A repeated settlement finds no remaining active reservation. [Attempt ledger](../../sentinelgate/services/accounting.py) |
| Latency distributions | `RuntimeMetrics` observes fixed-bucket stage histograms. The client records full-request latency and TTFT separately. Stage percentiles are different distributions from client percentiles and cannot be added. [Runtime metrics](../../sentinelgate/core/runtime_metrics.py) |
| Statistical benchmarking | Identical paired traces, independent warmup, counterbalanced ordering and trial-level resampling distinguish repeatability from huge counts of dependent requests. [Competitive harness](../../benchmarks/gateway_competitive.py) |
| Sustainable throughput | Finite successful bursts give goodput over that interval. Paced runs preserve offered arrivals, dropped work and completed outputs, and allow comparison across several longer windows. [Load driver](../../benchmarks/gateway_soak.py) |
| Production qualification | The registered holdout links source hashes to measured workload and thresholds. Release additionally requires a qualifying image, durable security gates and evidence for the actual operating environment. [Qualification harness](../../benchmarks/gateway_qualification.py) |

## Verification matrix

The test suite uses the committed locks with uv 0.13.12. The final selections all ran with both `ResourceWarning` and `PytestUnraisableExceptionWarning` fatal. The [machine-readable record](../../benchmarks/artifacts/phase6f/verification.json) binds the test logs, source labels and coverage. Full workbench logs are at `/private/tmp/sg-6-evidence`.

| Check | Verdict | Evidence |
|---|---|---|
| Locked Python 3.11.18 project-only | PASS | 634 passed, seven optional skips and two model deselections. Line coverage 89.52%. |
| Locked Python 3.12.16 project-only | PASS | 634 passed, seven optional skips and two model deselections. Line coverage 89.52%. |
| Locked Python 3.13.18 project-only | PASS | 634 passed, seven optional skips and two model deselections. Line coverage 89.52%. |
| Hash-locked research overlay | PASS | 652 passed, two model deselections, zero skips. Line coverage 89.52%. Branch coverage 76.38% (1,491/1,952). Combined coverage 86.36%. |
| Pinned ONNX integration | PASS | Five exact model files verified offline. Two passed, one optional SciPy collection skip and 640 deselections. |
| Ruff lint | PASS | All first-party Python source and benchmarks checked. |
| Ruff formatting | PASS | 245 files verified. |
| Mypy | PASS | 147 modules. It reports that bodies of legacy untyped functions in `runtime_lab.py` are outside normal checking. Changed harness modules were checked. |
| Frontend ESLint | PASS | Locked npm installation and zero lint warnings. |
| Frontend TypeScript | PASS | `npm exec --offline -- tsc -b`. |
| Frontend production build | PASS | Vite 8.4.2 on Node 24.23.0/npm 11.21.3. |
| Python production dependency audit | PASS | 43 hashed dependencies, zero known advisories. |
| Python dev dependency audit | PASS | 81 hashed dependencies, zero known advisories. |
| Python build dependency audit | PASS | One hashed build dependency, zero known advisories. |
| npm security audit | PASS | Zero known vulnerabilities. |
| Actionlint | PASS | Checksum-verified 1.7.12 and syntax checks. |
| Trivy repository policy | PASS | Zero HIGH/CRITICAL, vulnerabilities or secrets. MEDIUM KSV-0125 for GHCR registry trust remains visible. |
| Trivy AMD64 image policy | FAIL | All-severity gate exit 1, 11 HIGH and zero CRITICAL. |
| Trivy ARM64 image policy | FAIL | All-severity gate exit 1, 11 HIGH and zero CRITICAL. |
| Linux AMD64 image build | PASS | Local BuildKit with QEMU 10.2.3. |
| Linux ARM64 image build | PASS | Local native ARM64 BuildKit. |
| Linux AMD64 restricted runtime | PASS | Isolated restricted startup, restart, ONNX, auth, SQLite, cache and zero-charge sandbox in QEMU. |
| Linux ARM64 restricted runtime | PASS | Same checks on native ARM64. |
| Native hosted release CI and signatures | BLOCKED | Native AMD64 runner and organization-owned release signing evidence unavailable. |
| Dependency license verification | PASS | Wheel digest and license text verified for BSD-3-Clause `colorama` and MIT `win32-setctime`. Bundled MIT license confirmed for `py-rust-stemmers`. [Receipt](../../benchmarks/artifacts/phase6f/dependency-licenses.json) |
| Conditional Windows container smoke | NOT APPLICABLE | Supported release image matrix targets Linux. |
| Offline lock | PASS | All 86 entries resolve offline. |
| Frozen research artifact verification | PASS | Frozen route and protocol match the Phase X-R SHA-256 values. |
| Artifact checksum verification | PASS | 26 manifests and 198 entries, including all 174 historical entries. Separate archive, SBOM and provenance hashes reverified. |
| Git integrity and diff | PASS | Strict fsck, diff check and clean final worktree. Existing unreachable objects retained. |

The optional SciPy/scikit-learn tests ran in the overlay. The model job isolates real ONNX execution and retains the research-only collection skip. Python 3.13's initial 12 warnings were traced to test-owned SQLite connections. The strict rerun completed without warnings. One parallel 3.11 attempt exposed dependence on the scheduler in a post-dispatch timeout test. The synchronized case passes on all three interpreters. npm's macOS-only `fsevents` install notice remains visible, and the npm policy stays intact. The local rootless container runner emitted helper-unit and cleanup notices. Both app shutdowns and replay checks passed. The temporary volumes and containers were gone and the guest shut down. Trivy severity-source notices identify the source of recorded severities.

### Bound Linux image evidence

The locally refreshed image archives, scanned configs, CycloneDX inventories and their local SLSA statements are bound in the [exact-image record](../../benchmarks/artifacts/phase6f/release-images.json). Both 132-component SBOMs match the verified release inputs. The Trivy database was updated at 01:13:03 UTC on December 12, with SHA-256 `128919c335177d21247763f6b989685d76e444dce1cd9a95cfcfab3c5f431abf`. Both scans returned the same package findings as Phase X-R. None of the eleven HIGH IDs have a fixed version in this database for the pinned base. Each architecture also reports 30 MEDIUM, 36 LOW and 14 UNKNOWN unique advisories. The existing all-severity release policy remains blocking.

| Platform | Exact local platform image manifest | Outcome |
|---|---|---|
| AMD64 | `sha256:11f1e4fc740d98cd7b614fbc25a909eb92f4de44eed1744da363d0d4e5457bc8` | Emulated build and restricted smoke PASS. Security FAIL. |
| ARM64 | `sha256:d791cf48f5b84125601e8d720a54ff1747ac75b8adcd9da3146ff87a20216b62` | Native guest build and restricted smoke PASS. Security FAIL. |

### Reproduction

Use a fresh checkout or extract the exact candidate archive. Select the pinned Python and uv, and use the hash-verified offline BGE snapshot for model integration. The [6E commands](../research/PHASE6E_RELIABILITY.md) and [6F commands](../research/PHASE6F_COMPETITIVE.md) specify the seed lists, operation order and sandbox.

```sh
uv sync --locked --offline --extra dev --python 3.13.18
uv run --no-sync pytest -m 'not model_integration' --cov=sentinelgate --cov-fail-under=85 \
  -W error::ResourceWarning -W error::pytest.PytestUnraisableExceptionWarning
# Run the research overlay in a separate locked Python 3.12.16 environment.
for kind in audit benefit nonlinear; do
  uv pip install --offline --require-hashes --no-deps -r "research/routing/requirements-$kind.txt"
done
uv run --no-sync pytest -m 'not model_integration' --cov=sentinelgate --cov-branch --cov-fail-under=85 \
  -W error::ResourceWarning -W error::pytest.PytestUnraisableExceptionWarning
HF_HUB_OFFLINE=1 uv run --no-sync python scripts/prepare_embedding_model.py "$FASTEMBED_CACHE_PATH" --offline
HF_HUB_OFFLINE=1 uv run --no-sync pytest --model-integration -m model_integration
```

Repeat project-only verification with 3.11.18 and 3.12.16. Run the repository-config Trivy wrapper and the pinned actionlint script. Build separately for each `linux/$arch` from the `a946684` archive, with `SOURCE_DATE_EPOCH=$(git show -s --format=%ct a946684)` and `org.opencontainers.image.revision` set to the full commit SHA. Use the pinned Dockerfile and local attestation output, run `scripts/smoke_container.sh IMAGE linux/$arch`, export with `docker image save` or `nerdctl save --platform`, and scan the identical archive with Trivy `--scanners vuln --severity UNKNOWN,LOW,MEDIUM,HIGH,CRITICAL --exit-code 1`. The CI job binds the image archive and SBOM checksums. Review the blocking output before any publication.

## Final adversarial review and release decision

The review traced the worker semaphore through fast completion, queued cancellation and shutdown. It checked that expected no-provider rejections take place before settlement, that completed provider responses still pass tool and stream validation, and that the audit path remains bounded by admitted requests. The memory repeat inspected actual references and file descriptors. The benchmark review corrected the original semantically ineligible cold inputs, verifies full SSE and non-stream responses, retains generator drops and accounting totals, and publishes both favorable and adverse trial summaries. No new cache eligibility, learned routing, scientific gate, SQLite durability or Rust serving path was introduced.

**No-go for V2 release, AMD64/ARM64 deployment and Phase 7 transition.** Both image scans must satisfy the existing enforcement policy. Require supported security patches or a compatible signed base, native architecture qualification and reviewed publication artifacts. Owner-approved representative performance requirements and deployment measurements are still pending. Keep Phase 4C-R and Phase 5B blocked on the original requirements for authorized independent evidence. The local results support continued deterministic operation and release preparation. No provider spending, GitHub push, release publication or Phase 7 implementation occurred.

## Local checkpoint record

- `e87691b` Register bounded loopback gateway reliability workloads
- `5b02288` Exercise the actual cold semantic cache eligibility contract
- `c44065a` Verify mixed sustained load and preserve measured capacity loss
- `ea13f18` Verify crash, storage exhaustion and provider connection recovery
- `02d3983` Register admission and worker overload boundary probes
- `e4e92fd` Complete paid response validation through bounded worker contention
- `199ca3e` Retain admitted authentication audits during worker saturation
- `a499959` Record verified overload accounting and admission recovery
- `e855c2c` Register repeated ONNX and gateway ownership measurements
- `649b0a2` Disable native ONNX telemetry before gateway model initialization
- `eeb0d8d` Sample native process resources inside the loopback sandbox
- `10a26b0` Attribute post-shutdown Python allocation retention
- `99681f3` Release stopped gateways from cached documentation handlers
- `17b4214` Verify native telemetry isolation and bounded shutdown resources
- `26284c9` Close Phase 6E local reliability verification
- `b40f8dd` Compare pinned competitor architectures and license boundaries
- `9b83846` Register matched authenticated loopback gateway trials
- `d706a4c` Verify matched gateway results and retain adverse tails and recovery
- `d767bc1` Register paired regression checks against the pre-fix runtime
- `c19579c` Verify paired runtime parity and retain adverse performance findings
- `a946684` Freeze exact-source local qualification criteria before holdout
- `a0793dc` Verify exact-source local qualification at the frozen thresholds
- `cf93d22` Close test-owned clients and SQLite after lifecycle collection
- `88dd3ee` Synchronize provider timeout regression with mock dispatch

The closing checkpoint adds this report, the checksummed verification record, the master issue dispositions and the roadmap/handoff update.
