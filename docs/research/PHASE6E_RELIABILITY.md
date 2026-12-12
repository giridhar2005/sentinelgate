# Phase 6E reliability evidence

## 6E.1 sustained-load registration

The baseline is the clean Phase X-R checkpoint `3ce4a29`. Verified the actual Phase X-R logs, 24 historical checksum manifests with 174 entries, the frozen candidate and protocol, and both locally built image archives and their evidence hashes. The 626-per-version project matrix, 644-case overlay and two pinned ONNX results are distinct selections. The prior image gate fails on 11 HIGH advisories per architecture. Phases 4C-R and 5B await the recorded study inputs. The current branch authorization covers 6E and 6F. [Phase X-R acceptance](../audit/PHASE_XR_FINAL_ACCEPTANCE.md)

The existing Phase 6A–6D profiles supply the stage breakdown and historical performance concerns. This protocol adds paced arrivals, measured client capacity loss, validation of full streamed responses, time at a fixed offered rate, and warmed process memory samples. It reuses the existing loopback Uvicorn fixture, provider fixture, stage snapshots and percentile implementation. The hardening reference at `631b1b3` has no equivalent sustained protocol. [6A](PHASE6A_PERFORMANCE_BASELINE.md) · [6B](PHASE6B_CONCURRENCY.md) · [6C](PHASE6C_FINANCIAL_PERFORMANCE.md) · [6D](PHASE6D_COMPUTATIONAL_EFFICIENCY.md)

- Request mix per shuffled block of 40 is 14 primed exact hits, four primed-paraphrase lookups, two unique, syntax-eligible fictional capital questions, six unique short and four unique long requests, seven streams, one 512 KiB body and two repeated requests. The two virtual principals have distinct priming and tokens. Warmup uses distinct non-cache identities. Fictional inputs exercise cold cache publication and encoding with a fixed mock answer. No response-quality inference uses those inputs. Mock authorization never leaves loopback. The large request represents body transfer and accounting rather than provider context capacity.
- Run one 80-request smoke, then 320 requests at each of 1/4/10/16/32 closed-loop concurrency, with seeds 64137 and 64183 in reverse cell order. Then pace five-second cells at 60/120/220/400 arrivals per second, reversing rates for the second seed. The 60-second run offers 7,200 requests at 120/s. Client concurrency is capped at 32 for paced cells. Scheduled work that reaches the cap is counted separately as a generator drop and included in the completion denominator. A slow fixture, primary failure, dual-provider failure and low-budget cell are run after the closed-loop matrix.
- Goodput requires an intact expected response including the SSE terminator when applicable. Use elapsed time through completion or drain. Closed-loop and paced latency use submit time and scheduled arrival respectively. Preserve client dispatch lag, stream TTFT, status, cache classes, stage histograms, encoder calls and provider counts. RSS includes the same-process gateway, harness, upstream and ONNX. SQLite reserve and settlement histograms include their complete calls, with historical lock attribution in 6C. A positive load claim requires the offered denominator, acceptable tails for the stated profile and no rising unresolved backlog. A sixty-second fixed-rate observation cannot establish production capacity.
- The registered safety ceiling is 32 clients, 512 KiB per measured large body and a 150-second per-window deadline. The gateway admission defaults remain intact. The provider fixture, finite scenario settings and disposable database ensure no real provider charges. A separate overload subphase will deliberately use controlled lower admission limits to expose the rejection boundary.

Use the pinned offline environment from repository root.

```sh
export FASTEMBED_CACHE_PATH=/path/to/verified-bge-cache
export HF_HUB_OFFLINE=1 OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1
uv run --locked --offline --extra dev python scripts/prepare_embedding_model.py "$FASTEMBED_CACHE_PATH" --offline
for profile in smoke sweep soak; do
  uv run --locked --offline --extra dev python -m benchmarks.gateway_soak --profile "$profile" --output "/tmp/6e-$profile.json.gz"
done
```
