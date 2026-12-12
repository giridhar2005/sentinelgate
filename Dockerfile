FROM node:24.23.0-alpine3.23@sha256:5628fc5dfc8988bba1d56977ef27a39c4d42e3f33f6cf59c207e19e1379c8b35 AS frontend-builder

WORKDIR /frontend
COPY frontend/package.json frontend/package-lock.json ./
RUN test "$(npm --version)" = "11.21.3" && npm ci --no-audit --no-fund
COPY frontend/ ./
RUN npm run build

FROM ghcr.io/astral-sh/uv:0.13.12@sha256:9a080616fc96583cc7014041433121eec66b0e00d255a25b4d9ba81397716fbb AS uv

ARG PYTHON_BASE_IMAGE=python:3.12.16-slim-trixie@sha256:5b5fe805d367f8f5a359ded6ab2652b7f9a206453ee6ee789c0045ba6ec15016
FROM ${PYTHON_BASE_IMAGE} AS python-base

FROM python-base AS python-builder

ARG SOURCE_DATE_EPOCH
WORKDIR /app
COPY --from=uv /uv /bin/uv
COPY pyproject.toml uv.lock README.md LICENSE ./
COPY sentinelgate/ ./sentinelgate/
COPY app/ ./app/
RUN uv sync --locked --no-dev --no-editable --python /usr/local/bin/python3 --no-cache

COPY scripts/prepare_embedding_model.py ./scripts/
ENV FASTEMBED_CACHE_PATH=/app/.cache/fastembed
RUN .venv/bin/python scripts/prepare_embedding_model.py "$FASTEMBED_CACHE_PATH"

FROM python-base AS runner

ARG PRUNE_UNUSED_OS_PACKAGES=0

# The pinned base predates these Debian security updates. Keep the whole
# glibc/OpenSSL package sets in lockstep and fail if a pinned version is absent.
RUN if [ "$PRUNE_UNUSED_OS_PACKAGES" = "1" ]; then \
        apt-get -o APT::Update::Error-Mode=any update && \
        installed="$(for package in acl bsdutils libacl1 libblkid1 liblastlog2-2 libmount1 libncursesw6 libsystemd0 libtinfo6 libudev1 libuuid1 login mount ncurses-base ncurses-bin util-linux; do \
            dpkg-query -W -f='${db:Status-Status}' "$package" 2>/dev/null | grep -qx installed && printf '%s\n' "$package"; \
        done)" && \
        if [ -n "$installed" ]; then printf '%s\n' "$installed" | xargs apt-get purge --yes --no-install-recommends; fi && \
        apt-get autoremove --purge --yes && \
        rm -rf /var/lib/apt/lists/*; \
    else \
        apt-get -o APT::Update::Error-Mode=any update && \
        apt-get install --yes --no-install-recommends --only-upgrade \
            libc-bin=2.41-12+deb13u6 libc6=2.41-12+deb13u6 \
            libssl3t64=3.5.10-1~deb13u1 openssl=3.5.10-1~deb13u1 \
            openssl-provider-legacy=3.5.10-1~deb13u1 \
            libzstd1=1.5.7+dfsg-1+deb13u1 && \
        rm -rf /var/lib/apt/lists/*; \
    fi && \
    python3 -m pip uninstall --yes pip && \
    rm -r /usr/local/lib/python3.12/ensurepip/_bundled

WORKDIR /app
RUN groupadd --gid 10001 sentinel && \
    useradd --uid 10001 --gid 10001 --no-create-home --shell /usr/sbin/nologin sentinel && \
    install -d -o sentinel -g sentinel /app/data

COPY --from=python-builder /app/.venv /app/.venv
COPY --from=python-builder --chown=sentinel:sentinel /app/.cache/fastembed /app/.cache/fastembed
COPY --from=frontend-builder /frontend/dist /app/frontend/dist
COPY main.py config.example.yaml ./
RUN cp config.example.yaml config.yaml

ENV PATH="/app/.venv/bin:$PATH" \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    FASTEMBED_CACHE_PATH=/app/.cache/fastembed \
    HF_HUB_OFFLINE=1 \
    ORT_DISABLE_TELEMETRY=1 \
    SENTINELGATE_DB=/app/data/sentinelgate.db

USER sentinel
VOLUME ["/app/data"]
EXPOSE 8000
HEALTHCHECK --interval=15s --timeout=3s --start-period=5s --retries=3 \
  CMD python3 -c "import urllib.request; urllib.request.urlopen('http://localhost:8000/health')"
CMD ["uvicorn", "sentinelgate.main:app", "--host", "0.0.0.0", "--port", "8000", "--workers", "1", "--no-access-log"]
