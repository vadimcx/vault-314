# syntax=docker/dockerfile:1

# ==========================================
# Base image versions
# ==========================================
ARG UBUNTU_VERSION=26.04
ARG NODE_VERSION=26-bookworm-slim
ARG UV_VERSION=0.13.10

# Only the selected npm version is copied into the runtime image.
FROM node:${NODE_VERSION} AS node-runtime
ARG NPM_VERSION=12.2.3
RUN --mount=type=cache,target=/root/.npm \
    npm install -g --prefix /opt/npm --ignore-scripts --no-fund "npm@${NPM_VERSION}"

FROM ghcr.io/astral-sh/uv:${UV_VERSION} AS uv-runtime
FROM ubuntu:${UBUNTU_VERSION}

ARG DEBIAN_FRONTEND=noninteractive
ARG TARGETARCH

# ==========================================
# System dependencies
# ==========================================
# Keep downloaded archives in BuildKit, not in the final image. Restore the
# base image's APT cleanup policy after Playwright installs its dependencies.
RUN --mount=type=cache,id=vault-apt-lists-${TARGETARCH},target=/var/lib/apt/lists,sharing=locked \
    --mount=type=cache,id=vault-apt-cache-${TARGETARCH},target=/var/cache/apt,sharing=locked \
    set -eu; \
    if [ -f /etc/apt/apt.conf.d/docker-clean ]; then \
        mv /etc/apt/apt.conf.d/docker-clean /tmp/docker-clean; \
    fi; \
    apt-get update; \
    apt-get install -y --no-install-recommends \
    build-essential \
    ca-certificates \
    curl \
    fd-find \
    file \
    gh \
    git \
    jq \
    libatomic1 \
    openssh-client \
    pkg-config \
    poppler-utils \
    procps \
    python3 \
    python3-venv \
    ripgrep \
    unzip \
    xz-utils \
    zip \
    && ln -sf /usr/bin/fdfind /usr/local/bin/fd

# ==========================================
# Node.js and npm
# ==========================================
COPY --from=node-runtime /usr/local/bin/node /usr/local/bin/node
COPY --from=node-runtime /opt/npm/lib/node_modules/npm/ /usr/local/lib/node_modules/npm/

RUN ln -sf ../lib/node_modules/npm/bin/npm-cli.js /usr/local/bin/npm \
    && ln -sf ../lib/node_modules/npm/bin/npx-cli.js /usr/local/bin/npx

# ==========================================
# Microsoft Playwright MCP
# ==========================================
ARG PLAYWRIGHT_MCP_VERSION=0.0.86

RUN --mount=type=cache,target=/root/.npm \
    npm install -g --ignore-scripts --no-fund "@playwright/mcp@${PLAYWRIGHT_MCP_VERSION}"

# ==========================================
# Headless Chromium
# ==========================================
ENV PLAYWRIGHT_BROWSERS_PATH=/opt/ms-playwright

# Resolve the Playwright version used by MCP
# rather than installing an independent version.
RUN --mount=type=cache,id=vault-apt-lists-${TARGETARCH},target=/var/lib/apt/lists,sharing=locked \
    --mount=type=cache,id=vault-apt-cache-${TARGETARCH},target=/var/cache/apt,sharing=locked \
    set -eu; \
    playwright_cli="$(node -p \
        'require("node:path").join(require("node:path").dirname(require("node:module").createRequire(process.argv[1]).resolve("playwright/package.json")), "cli.js")' \
        "$(npm root -g)/@playwright/mcp/package.json")"; \
    node "$playwright_cli" install --with-deps --no-shell chromium; \
    chmod -R a+rX /opt/ms-playwright; \
    if [ -f /tmp/docker-clean ]; then \
        mv /tmp/docker-clean /etc/apt/apt.conf.d/docker-clean; \
    fi

# Keep frequent tool updates downstream of the browser download.
ARG PI_VERSION=1.11.0

RUN --mount=type=cache,target=/root/.npm \
    npm install -g --ignore-scripts --no-fund "@earendil-works/pi-coding-agent@${PI_VERSION}"

COPY --from=uv-runtime /uv /uvx /usr/local/bin/

# ==========================================
# Non-root user and directories
# ==========================================
ARG AGENT_UID=1000
ARG AGENT_GID=1000
ENV HOME=/home/vault

# Reuse Ubuntu's default account if necessary, never a system account.
RUN set -eu; \
    for value in "$AGENT_UID" "$AGENT_GID"; do \
        case "$value" in ''|0*|*[!0-9]*) echo 'Expected positive decimal AGENT_UID and AGENT_GID.' >&2; exit 1;; esac; \
        [ "$value" -le 2147483647 ] || { echo 'UID/GID out of range.' >&2; exit 1; }; \
    done; \
    case "$(getent group "$AGENT_GID" | cut -d: -f1)" in \
        '') groupadd -g "$AGENT_GID" vault ;; \
        ubuntu) groupmod -n vault ubuntu ;; \
        vault) ;; \
        *) echo "AGENT_GID $AGENT_GID is already in use." >&2; exit 1 ;; \
    esac; \
    case "$(getent passwd "$AGENT_UID" | cut -d: -f1)" in \
        '') useradd -l -m -u "$AGENT_UID" -g vault -d "$HOME" -s /bin/bash vault ;; \
        ubuntu) usermod -l vault -g vault -d "$HOME" -m -s /bin/bash ubuntu ;; \
        vault) usermod -g vault -d "$HOME" -m -s /bin/bash vault ;; \
        *) echo "AGENT_UID $AGENT_UID is already in use." >&2; exit 1 ;; \
    esac; \
    [ "$(id -u vault)" = "$AGENT_UID" ] && [ "$(id -g vault)" = "$AGENT_GID" ] || exit 1; \
    mkdir -p \
        "$HOME/.pi/agent" \
        "$HOME/tools/bin" \
        "$HOME/tools/browser" \
        "$HOME/tools/python/uv-tools" \
        "$HOME/tools/python/uv-python" \
        "$HOME/.cache" \
        /workdir; \
    chown -R vault:vault "$HOME" /workdir

# ==========================================
# Runtime environment
# ==========================================
ENV NPM_CONFIG_PREFIX=${HOME}/tools \
    GH_CONFIG_DIR=${HOME}/.pi/agent/gh \
    UV_TOOL_BIN_DIR=${HOME}/tools/bin \
    UV_TOOL_DIR=${HOME}/tools/python/uv-tools \
    UV_PYTHON_INSTALL_DIR=${HOME}/tools/python/uv-python \
    UV_LINK_MODE=copy \
    PATH="${HOME}/tools/bin:${PATH}"

WORKDIR /workdir

USER vault

# ==========================================
# Verify required tools as runtime user
# ==========================================
RUN set -eu; \
    test "$(id -un):$(id -gn)" = vault:vault; \
    test "$(getent passwd vault | cut -d: -f6)" = "$HOME"; \
    for cli in \
        bash \
        git gh \
        rg fd jq file \
        curl ssh \
        python3 uv uvx \
        node npm npx \
        gcc g++ make pkg-config \
        pdftotext pdfinfo pdftoppm pdfimages \
        ps pgrep pkill free \
        tar zip unzip xz unxz \
        pi playwright-mcp; \
    do \
        command -v "$cli" >/dev/null || { \
            echo "Missing required CLI: $cli" >&2; \
            exit 1; \
        }; \
    done; \
    for cli in git gh rg fd jq file curl python3 uv uvx gcc pkg-config ps xz node npm pi; do \
        "$cli" --version; \
    done; \
    pdftotext -v; \
    playwright-mcp --help >/dev/null

# Copy frequently edited files last so they don't invalidate tool checks.
USER root
COPY docker/init.sh /usr/local/bin/pi-init
COPY docker/pi-init.cjs /usr/local/bin/pi-init.cjs
COPY docker/startup.sh /usr/local/bin/pi-startup
COPY docker/browser-status.cjs docker/system-checks.cjs /usr/local/bin/
RUN sed -i 's/\r$//' /usr/local/bin/pi-init /usr/local/bin/pi-startup \
    && chmod +x /usr/local/bin/pi-init /usr/local/bin/pi-startup
COPY pi-defaults/ /opt/pi-defaults/

USER vault
ENTRYPOINT ["/usr/local/bin/pi-init"]
CMD ["/usr/local/bin/pi-startup"]
