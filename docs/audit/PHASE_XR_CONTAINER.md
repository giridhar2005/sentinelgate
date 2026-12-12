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

The Trixie base scan reports eleven additional HIGH CVEs with no fixed package version in this database. They affect util-linux, ncurses, SQLite, ACL, systemd and Perl. A verified rebuild, fresh scans and restricted runtime tests are required to determine the release image's exact remaining findings. The published digest remains gated.
