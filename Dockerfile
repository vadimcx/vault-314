# syntax=docker/dockerfile:1

# ==========================================
# Base image versions
# ==========================================
ARG UBUNTU_VERSION
ARG NODE_VERSION
ARG UV_VERSION

# Only the selected npm version is copied into the runtime image.
FROM node:${NODE_VERSION} AS node-runtime
ARG NPM_VERSION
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
# base image's APT cleanup policy after installing dependencies.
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
    zip; \
    ln -sf /usr/bin/fdfind /usr/local/bin/fd; \
    if [ -f /tmp/docker-clean ]; then \
        mv /tmp/docker-clean /etc/apt/apt.conf.d/docker-clean; \
    fi

# ==========================================
# Node.js and npm
# ==========================================
COPY --from=node-runtime /usr/local/bin/node /usr/local/bin/node
COPY --from=node-runtime /opt/npm/lib/node_modules/npm/ /usr/local/lib/node_modules/npm/

RUN ln -sf ../lib/node_modules/npm/bin/npm-cli.js /usr/local/bin/npm \
    && ln -sf ../lib/node_modules/npm/bin/npx-cli.js /usr/local/bin/npx

# ==========================================
# Orca server (includes its own Node runtime)
# ==========================================
ARG ORCA_VERSION
COPY docker/orca-${ORCA_VERSION}.sha256 /tmp/orca.sha256
RUN set -eu; \
    case "$TARGETARCH" in amd64) arch=x64 ;; arm64) arch=arm64 ;; *) exit 1 ;; esac; \
    cd /tmp; archive="orca-server-linux-$arch.tar.gz"; \
    curl -fsSL --retry 3 -o "$archive" "https://github.com/stablyai/orca/releases/download/$ORCA_VERSION/$archive"; \
    sha256sum --check --strict --ignore-missing orca.sha256; \
    mkdir -p /opt/orca-server; \
    tar -xzf "$archive" -C /opt/orca-server --strip-components=1 --no-same-owner; \
    rm "$archive" orca.sha256

# Pi and uv
ARG PI_VERSION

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
        "$HOME/tools/python/uv-tools" \
        "$HOME/tools/python/uv-python" \
        "$HOME/.cache" \
        /workdir; \
    install -d -m 0700 "$HOME/orca"; \
    ln -s /workdir "$HOME/!workdir"; \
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
    ORCA_USER_DATA_PATH=${HOME}/orca/state \
    PATH="/opt/orca-server/bin:${HOME}/tools/bin:${PATH}"

WORKDIR /workdir

USER vault

# ==========================================
# Verify required tools as runtime user
# ==========================================
RUN set -eu; \
    test "$(id -un):$(id -gn)" = vault:vault; \
    test "$(getent passwd vault | cut -d: -f6)" = "$HOME"; \
    test "$(readlink -f "$HOME/!workdir")" = /workdir; \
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
        pi orca-ide; \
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
    orca-ide serve --help >/dev/null

# Copy frequently edited files last so they don't invalidate tool checks.
USER root
COPY docker/init.sh /usr/local/bin/pi-init
COPY docker/pi-init.cjs /usr/local/bin/pi-init.cjs
COPY docker/orca-defaults.cjs /usr/local/bin/orca-defaults
RUN sed -i 's/\r$//' /usr/local/bin/pi-init /usr/local/bin/orca-defaults && \
    chmod +x /usr/local/bin/pi-init /usr/local/bin/orca-defaults && \
    orca-defaults --help >/dev/null
COPY pi-defaults/ /opt/pi-defaults/

USER vault
ENTRYPOINT ["/usr/local/bin/pi-init"]
CMD ["orca-ide", "serve", "--no-pairing", "--refuse-public"]
