# Phase X-R container evidence

## Historical published image

Recovered both complete Trivy 0.77.0 JSON reports from `/private/tmp/sentinelgate-x8-pinned-image-scan.json` and `/private/tmp/sentinelgate-x8-pinned-image-arm64.json`. Both refer to the previously published deployment index `sha256:67a7640aa113f1bae5832976f1ed6fbbe996732df883b4e877b01affc4b2e313`. The amd64 config digest is `sha256:ca0f229f5ad38ad21e037f830dd9484ef21e03eb71eec9add176da8988d7ee95`. The arm64 config digest is `sha256:1547b13a8147d699ebd00b37fb56d614824d1ad17ebd098396ba606dc616c2f2`.

The [deduplicated inventory](artifacts/phase-xr/historical-image-high-findings.json) binds the original reports by SHA-256 and lists every affected binary package, installed and fixed version, source category and advisory context. Each architecture has 59 HIGH package findings across 18 CVEs and zero CRITICAL. Fifty-seven package findings are from Debian. Two are Python packaging utilities vendored by the published image's Python 3.11 setuptools. The X.8 prose list omitted `CVE-2026-78410`; the source reports and their count already included it. The reports identify vulnerable components and prerequisites. Application reachability has not been established, and no scanner result was waived on reachability grounds.

## Candidate base and source changes

Verified the official Docker Hub Python 3.12.16 slim Trixie index bytes and platform entries. The tag resolves to the existing pin `sha256:5b5fe805d367f8f5a359ded6ab2652b7f9a206453ee6ee789c0045ba6ec15016`, with amd64 child `sha256:4a68d3169325c47e1bafbb86425220f03fbdff6f079a419e8d39407183288217` and arm64 child `sha256:d85015f061f0c189e6cc615135bf107d344b9eedcfaaf9d13c45aca0377c6a35`. The Node builder index also resolves to the existing official pin for both architectures. [Official Python image](https://hub.docker.com/_/python) · [Python build sources](https://github.com/docker-library/python)

Trivy pulled database schema 2 from `mirror.gcr.io/aquasec/trivy-db:2` using its OCI artifact client. The local database was updated `2026-12-12T01:13:03Z` and has SHA-256 `128919c335177d21247763f6b989685d76e444dce1cd9a95cfcfab3c5f431abf`. Remote base scans used that database. These figures represent unique CVEs per severity for Linux arm64.

| Base | Index | HIGH | CRITICAL | Disposition |
|---|---|---:|---:|---|
| Python 3.12.16 slim Trixie | `sha256:5b5fe805d367f8f5a359ded6ab2652b7f9a206453ee6ee789c0045ba6ec15016` | 15 | 0 | Match the locked Python/glibc build and patch the packages with available Debian fixes. |
| Python 3.12.16 slim Bookworm | `sha256:44cf1793efa7c7a476bb0f2cff81443f4a072c90c1cb127e2924933daa3e8c64` | 28 | 2 | Rejected. |
| Distroless Python Debian 13 nonroot | `sha256:ea9e345788506e3b546f48ac256f461ab4c98bd08360878ae27fb1ec500304f0` | 19 | 0 | Rejected. The alternative does not establish fewer release-blocking findings or a drop-in Python ABI. |

The final runtime stage pins the available glibc (`2.41-12+deb13u6`), OpenSSL (`3.5.10-1~deb13u1`) and zstd (`1.5.7+dfsg-1+deb13u1`) package fixes. The signed Debian repository lookup fails the build if a pin is unavailable. The final stage removes the unused global pip install and bundled ensurepip wheel directory. The builder continues using the unchanged uv lock and pinned model. The patch reuses the hardening branch's intent to remove unused packaging tools and add targeted OS updates. It retains the supported 3.12 base, exact Debian versions and blocking scanner policy. [glibc advisory](https://security-tracker.debian.org/tracker/CVE-2026-136270) · [OpenSSL advisory](https://security-tracker.debian.org/tracker/CVE-2026-124709) · [zstd advisory](https://security-tracker.debian.org/tracker/CVE-2026-124851)

## Rebuilt architecture results

Built source `96341598314b18574c7fc8d43736f5782285bc33` in a disposable Ubuntu 24.04 Lima VM with native arm64 and emulated amd64. The first amd64 attempt with Ubuntu QEMU 8.2.2 failed Debian APT signature verification. A digest-verified QEMU 10.2.3 from the upstream binfmt image passed signatures and completed the exact same Dockerfile on amd64. Both builds used `SOURCE_DATE_EPOCH` from the source commit and `org.opencontainers.image.revision` with the commit. No image or Git refs were pushed.

| Platform | Local image manifest | Image config digest | Trivy gate | Restricted runtime |
|---|---|---|---|---|
| Linux ARM64 native | `sha256:6cdc9b9d7db7dc54e5d0b1bb6cf3df6babfda14cbd1504b954b84076ccd8c77d` | `sha256:0c698cb689205a699086ebb55a8f68e0fe337c31060b37b044933b8ec6166c63` | FAIL, 11 unique HIGH, zero CRITICAL | PASS |
| Linux AMD64 emulated | `sha256:bf565421b0c67cd47a4f160a955da3ceeec7b6259432cd5f5b547ee34f320ece` | `sha256:f1f0df9c2423c54d4a1c6313ce8b241937d8723169aed11738c214f750baee51` | FAIL, 11 unique HIGH, zero CRITICAL | PASS on QEMU |

[Rebuilt-image evidence](artifacts/phase-xr/rebuilt-image-evidence.json) records the local OCI index digests, archive/SBOM/provenance/scan/smoke checksums and all remaining HIGH package records. The build-produced in-toto SLSA provenance blobs were rehashed from containerd and their subject digests matched the platform manifests in the saved archives. The two CycloneDX inventories each contain 132 components. Full artifacts are in `/private/tmp/sg-xr-evidence`. The provenance records are local BuildKit evidence and have no organizational signature. The GitHub workflow now records Buildx metadata and requires a checksummed SBOM with each scanned archive. Its native release jobs remain unexecuted here. [Buildx metadata documentation](https://docs.docker.com/reference/cli/docker/buildx/build/)

The full-severity blocking scans exited 1 on both archives. The eleven remaining high-severity CVEs affect ncurses (`CVE-2025-69720`), SQLite (`CVE-2026-119373`, `CVE-2026-119374`, `CVE-2026-119379`), systemd (`CVE-2026-16742`), ACL (`CVE-2026-54369`), util-linux (`CVE-2026-76642`, `CVE-2026-78408`, `CVE-2026-78409`, `CVE-2026-78410`), and Perl (`CVE-2026-9538`). Trivy reports no available patched version for any of them on this base. The four fixable glibc/OpenSSL/zstd HIGH IDs are absent. Python tooling findings are absent on both rebuilt images. Lower severity findings remain blocking under the existing archive policy. Release requires a supported patched base or verified remediation of those packages and all other blocking findings, followed by fresh native builds and scans.

## Verified runtime rebuild

Rebuilt the image source including the cancellation and MCP corrections at `f6ebe2123d99a8894a8bd04ce18698685ce3cc71`. Both builds used `SOURCE_DATE_EPOCH=1797049944`, the source revision OCI label and the same pinned Node, Python and uv base inputs. The following local digests supersede the earlier build as current evidence.

| Platform | Image manifest | Image config | Trivy gate | Restricted runtime |
|---|---|---|---|---|
| Linux ARM64 native | `sha256:ed388cc35451ec98cec0784021c3de7087b1491381565d5d77ccf67b02641fe4` | `sha256:4d3e14257bec301939bbb5103b1005db340cc7faf7e196f71c55ee51e5c42606` | FAIL · 11 HIGH, zero CRITICAL | PASS |
| Linux AMD64 emulated | `sha256:fa32c0dfa4b46fc0e5e15b41b207b10d5fd1d29220881945f81714a01f8163ba` | `sha256:4b27d99019ecfc678f1abd91fab9efc59c2318dc3fe45638f1208a24b328c842` | FAIL · 11 HIGH, zero CRITICAL | PASS on QEMU 10.2.3 |

The refreshed archives', scans', SBOMs' and startup logs' hashes are in the [final image record](artifacts/phase-xr/verified-image-evidence.json), whose SHA-256 is `dc3eb03324717266d2a20dc2fca8bb057bff63f52cbd23db9b5ca018fb760d26`. The compact record also binds each local index, config, BuildKit attestation manifest and its in-toto subject. Full evidence remains in `/private/tmp/sg-xr-evidence`. Both archives have 132 SBOM components. Both full-severity scans exited 1 and returned the same package/version/advisory tuples as the earlier rebuild, including 47 HIGH package records for the 11 IDs above. Each also has 30 unique MEDIUM, 36 LOW and 14 UNKNOWN advisories. Local provenance is unsigned. The final workflow and smoke-harness edits after this build leave image inputs unchanged.

## Restricted runtime and warnings

`SENTINELGATE_CONTAINER_ENGINE=nerdctl bash scripts/smoke_container.sh IMAGE linux/ARCH` ran in the disposable guest on both source-built images. Both phases of each smoke run passed non-root UID/GID, zero effective and bounding capabilities, no-new-privileges, seccomp, read-only root mount, controlled `/tmp`, health/readiness with the pinned ONNX model, authenticated dashboard access, tenant/admin boundaries, zero-key mock completion, exact-cache miss/hit behavior, cache reset, virtual-key persistence, SQLite quick check and zero provider attempts/charges. Invocation applies 2 CPU, 2 GiB memory and 256 PID limits. Each restart verified an additional application shutdown completion. Source-level accounting tests separately exercise nonzero reservation and settlement.

The emulated amd64 `statvfs` result omitted the read-only bit while the kernel's mountinfo reported `ro`. The smoke now checks kernel mount flags directly on both architectures. Rootless nerdctl emitted existing-volume and helper-unit cleanup notices. Both app shutdown checks passed, and disposable containers and volumes were gone afterward. The ONNX device-ID persistence warning from the first build disappeared after setting the SDK opt-out in the image. Anonymous Hugging Face access at build time can emit a rate-limit advice. No credential was used. Debian debconf fallback and root pip-uninstall notices arose only in the build environment. [ONNX runtime privacy controls](https://github.com/microsoft/onnxruntime/blob/v1.29.0/docs/Privacy.md)

## License metadata closure

Downloaded only the two Windows-conditional wheels identified by `uv export --locked --no-dev --no-emit-project`. Matched both SHA-256 values to `uv.lock` before reading bundled license files. `colorama==0.4.6` is BSD-3-Clause from its bundled three-condition license. `win32-setctime==1.2.1` is MIT from its bundled license and upstream project. The installed `py-rust-stemmers==0.1.8` distribution bundles Qdrant's MIT license. This resolves the known metadata gap. Windows execution remains outside the Linux image checks. [Colorama](https://github.com/tartley/colorama/blob/0.4.6/LICENSE.txt) · [win32-setctime](https://github.com/Delgan/win32-setctime/blob/v1.2.1/LICENSE)
