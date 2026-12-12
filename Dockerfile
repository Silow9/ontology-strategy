# syntax=docker/dockerfile:1

# Must stay above the first FROM. BuildKit only exposes those ARGs to later
# FROM lines; declared any lower, ${REUSE_DEPS_IMAGE} expands to empty.
# Default is the interpreter base so a clean `docker build` still installs
# from the lockfiles. Compose overrides it with semantica-python-deps:local.
ARG REUSE_DEPS_IMAGE=python:3.13-slim@sha256:8d9d0b8bcf6506481eae4907c18f5e3e7902e629f5f6d684f9e7c32e85e3ddf0

FROM node:26-alpine@sha256:2d984a15c9b54fd0aeb608b8e0d0d83529eb34d2966db27a1fb4f1edc3d298a3 AS frontend-builder

WORKDIR /app
COPY explorer/package*.json ./explorer/
WORKDIR /app/explorer
RUN npm config set registry https://registry.npmmirror.com
RUN npm ci --no-audit --no-fund

COPY explorer/ ./
RUN mkdir -p /app/semantica && npm run build

# OpenSSL (openssl, libssl3t64, openssl-provider-legacy) is patched in the
# runtime stage's --only-upgrade layer below, not by bumping this digest:
# Debian ships fixes to trixie-security well before the python:3.13-slim tag
# is rebuilt on top of them.
#
# Pinned to 3.13, NOT 3.14. The image must stay inside the supported range in
# pyproject.toml (`requires-python = ">=3.11,<3.14"`, Install Matrix 3.11-3.13)
# and on the interpreter explorer-extra-py313.txt below was resolved for.
# Dependabot bumped this to python:3.14-slim in #1290 (which broke the build:
# no cp314 wheel for gensim, so pip compiled it and the slim image has no gcc)
# and again in #1547; .github/dependabot.yml now ignores python minor/major
# bumps for this image. gensim (extras graph-embeddings / split-topic) still
# ships no cp314 wheel. Raise the ceiling in pyproject.toml, the Install Matrix
# and this image together once 3.14 is verified, not with a lone image bump.

FROM ${REUSE_DEPS_IMAGE} AS deps-seed

FROM python:3.13-slim@sha256:168d3a5d10f2152f8e8d77b6843ac82c22a846cfefeef7afdf9aa630404e82a7 AS runtime

# scripts/compose-up.sh and compose-up.exe prune untagged images carrying this label, so a
# rebuild does not leave the previous Explorer image behind as <none>.
LABEL com.semantica.image="explorer"

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    FALKORDB_HOST=falkordb \
    FALKORDB_PORT=6379 \
    ALLOWED_ORIGINS=http://localhost:8000,http://127.0.0.1:8000

WORKDIR /app

# Debian trixie-security already ships fixed builds for these base-image OS
# packages (Trivy library/semantica alerts, all CVE-2026-*):
# - #6151-#6162: perl-base (7 CVEs across perl core, Storable, Archive::Tar
#   and IO::Compress - all fixed by the same upstream perl source upload),
#   libpcre2-8-0 (2 CVEs), libsqlite3-0 (2 CVEs, FTS5), and gzip (1 CVE, LZH
#   decompression).
# - #6167-#6172: openssl, libssl3t64 and openssl-provider-legacy (one source
#   package, fixed in 3.5.7-1~deb13u3) for CVE-2026-84782 (DTLS handshake
#   retransmission out-of-bounds read) and CVE-2026-75804 (QUIC connection
#   flow control not enforced). Neither is reachable here - uvicorn serves
#   plain HTTP/TCP, no DTLS or QUIC - but patching clears the alerts.
#
# --only-upgrade scopes this to just the named packages instead of a
# blanket `apt-get upgrade` (terrascan AC_DOCKER_0052 - that breaks build
# reproducibility), but deliberately WITHOUT a `pkg=version` pin like the
# setuptools pin below: unlike PyPI, Debian's live mirrors only ever serve the current
# point release of a package, not every historical one. A pin to today's
# fixed version (e.g. perl-base=5.40.1-6+deb13u1) would 404 the day Debian
# ships deb13u2 and break every build that hits this layer - CI, Cloud
# Build, and local Compose alike. Leaving the version unpinned means apt
# always resolves to whatever trixie-security currently has, which is
# guaranteed >= today's fixed version since security repos never regress.
RUN apt-get update \
    && apt-get install -y --no-install-recommends --only-upgrade \
        perl-base \
        libpcre2-8-0 \
        libsqlite3-0 \
        gzip \
        openssl \
        libssl3t64 \
        openssl-provider-legacy \
    && rm -rf /var/lib/apt/lists/*

# SQL Server ingestion uses pyodbc, which loads libodbc.so.2, plus
# Microsoft ODBC Driver 18. The bookworm package installs on Debian trixie.
RUN apt-get update \
    && apt-get install -y --no-install-recommends unixodbc curl gnupg ca-certificates \
    && curl -fsSL https://packages.microsoft.com/keys/microsoft.asc | gpg --dearmor -o /usr/share/keyrings/microsoft-prod.gpg \
    && echo "deb [arch=amd64 signed-by=/usr/share/keyrings/microsoft-prod.gpg] https://packages.microsoft.com/debian/12/prod bookworm main" > /etc/apt/sources.list.d/mssql-release.list \
    && apt-get update \
    && ACCEPT_EULA=Y apt-get install -y --no-install-recommends msodbcsql18 \
    && rm -rf /var/lib/apt/lists/*

RUN groupadd --system semantica \
    && useradd --system --gid semantica --home-dir /app --shell /usr/sbin/nologin semantica

# Lockfiles only. Application source and the frontend bundle are copied
# after this install, so edits under semantica/, integrations/, or explorer/
# reuse the layer instead of re-downloading every hashed wheel.
COPY .github/requirements/explorer-extra-py313.txt .github/requirements/pep517-build.txt ./

# explorer-extra-py313.txt is `uv pip compile pyproject.toml --extra explorer
# --python-version 3.13 --constraint requirements-ci.txt --generate-hashes`
# (see ci.yml's explorer-extra-py311.txt for the CI counterpart, resolved
# for CI's python 3.11 instead - the two aren't interchangeable: audioread
# (via librosa) needs standard-aifc/standard-sunau only on python>=3.13,
# since aifc/sunau left stdlib there, so a 3.11-resolved lockfile is
# missing hashes pip needs on this image's actual 3.13 interpreter and
# --require-hashes fails outright rather than silently under-pinning).
# Every fetched package is hash-verified (Scorecard Pinned-Dependencies)
# and pinned to the same versions CI audited, e.g.
# setuptools==84.2.1 (which also replaces the base image's vulnerable
# 70.3.0, CVE-2025-47273 - nothing else in the tree pulls a newer copy).
# pep517-build.txt pins [build-system] requires (setuptools, wheel). The
# later `pip install .` passes --no-build-isolation so pip reuses these
# hash-verified copies instead of fetching its own in an isolated env.
#
# deps-seed is copied in first, so packages already present are not
# downloaded again. The pip cache mount lives on the Docker host, not in
# the image: a rerun of this layer reuses wheels instead of fetching them.
# pip itself is left in place for the local install in the next layer.
RUN --mount=type=cache,target=/root/.cache/pip,sharing=locked \
    --mount=type=bind,from=deps-seed,source=/usr/local/lib/python3.13/site-packages,target=/tmp/deps-seed-site,ro \
    --mount=type=bind,from=deps-seed,source=/usr/local/bin,target=/tmp/deps-seed-bin,ro \
    <<'EOF'
set -eu
python -c 'import shutil; from pathlib import Path
site = Path("/usr/local/lib/python3.13/site-packages")
seed_site = Path("/tmp/deps-seed-site")
bin_dir = Path("/usr/local/bin")
seed_bin = Path("/tmp/deps-seed-bin")
skip_bins = {"python", "python3", "python3.13", "pip", "pip3", "pip3.13"}

def skip_site(name):
    return name == "pip" or name.startswith("pip-")

def replace(src, dest):
    if dest.is_dir() and not dest.is_symlink():
        shutil.rmtree(dest)
    elif dest.exists() or dest.is_symlink():
        dest.unlink()
    if src.is_dir() and not src.is_symlink():
        shutil.copytree(src, dest, symlinks=True)
    else:
        shutil.copy2(src, dest, follow_symlinks=False)

if seed_site.is_dir():
    for child in seed_site.iterdir():
        if not skip_site(child.name):
            replace(child, site / child.name)
if seed_bin.is_dir():
    for child in seed_bin.iterdir():
        name = child.name
        if name not in skip_bins and not name.startswith("python"):
            replace(child, bin_dir / name)
'
pip install -r explorer-extra-py313.txt -r pep517-build.txt --require-hashes \
    -i https://pypi.tuna.tsinghua.edu.cn/simple \
    --trusted-host pypi.tuna.tsinghua.edu.cn
rm -f explorer-extra-py313.txt pep517-build.txt
EOF

COPY pyproject.toml README.md LICENSE MANIFEST.in ./
COPY semantica/ ./semantica/
COPY integrations/ ./integrations/
COPY --from=frontend-builder /app/semantica/static ./semantica/static

# Local tree only. --no-deps / --no-index: dependencies are already installed
# above, and this step must not contact PyPI when source or the frontend
# bundle changes. --no-build-isolation reuses the hash-pinned setuptools
# and wheel from the previous layer.
#
# pip itself is uninstalled once that install is done: nothing in the running
# app shells out to it, and it carries its own vendored urllib3 in
# pip/_vendor that the hash-pinned urllib3==2.8.0 above can't replace.
# pip 26.2.1 (the latest release, and what the base image ships) vendors
# urllib3 2.7.0, which Trivy flags for CVE-2026-97689 (unbounded chunk-size
# buffering) and CVE-2026-97687 (HTTPS proxy TLS settings override) -
# alerts #6173/#6174. Removing pip clears both, and keeps the next vendored
# CVE out of the image too, rather than waiting on a pip release.
RUN pip install --no-cache-dir --no-deps --no-build-isolation --no-index . \
    && python -m pip uninstall --yes pip \
    && mkdir -p /app/data \
    && chown -R semantica:semantica /app

ENV SEMANTICA_DATA_DIR=/app/data

USER semantica

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
    CMD python -c "import json, urllib.request; data=json.load(urllib.request.urlopen('http://127.0.0.1:8000/api/health', timeout=3)); raise SystemExit(0 if data.get('status') == 'ok' else 1)"

CMD ["python", "-m", "uvicorn", "semantica.explorer.app:app", "--host", "0.0.0.0", "--port", "8000"]
