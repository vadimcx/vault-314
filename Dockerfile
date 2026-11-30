
# ==========================================
# Base image versions
# ==========================================
ARG UBUNTU_VERSION
ARG NODE_VERSION
ARG UV_VERSION

FROM node:${NODE_VERSION} AS node-runtime
FROM ghcr.io/astral-sh/uv:${UV_VERSION} AS uv-runtime
FROM ubuntu:${UBUNTU_VERSION}

ARG DEBIAN_FRONTEND=noninteractive

# ==========================================
# System dependencies
# ==========================================
RUN apt-get update && apt-get install -y --no-install-recommends \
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
    pandoc \
    pkg-config \
    poppler-utils \
    procps \
    python3 \
    python3-venv \
    ripgrep \
    unzip \
    xz-utils \
    zip \
    && ln -sf /usr/bin/fdfind /usr/local/bin/fd \
    && rm -rf /var/lib/apt/lists/*

# ==========================================
# Python package and tool management
# ==========================================
COPY --from=uv-runtime /uv /uvx /usr/local/bin/

# ==========================================
# Node.js and npm
# ==========================================
COPY --from=node-runtime \
    /usr/local/bin/node \
    /usr/local/bin/node

COPY --from=node-runtime \
    /usr/local/lib/node_modules/npm/ \
    /usr/local/lib/node_modules/npm/

RUN ln -sf ../lib/node_modules/npm/bin/npm-cli.js /usr/local/bin/npm \
    && ln -sf ../lib/node_modules/npm/bin/npx-cli.js /usr/local/bin/npx

ARG NPM_VERSION

RUN npm install -g --ignore-scripts \
    --cache /tmp/npm-cache \
    "npm@${NPM_VERSION}" \
    && rm -rf /tmp/npm-cache

# ==========================================
# Pi Coding Agent
# ==========================================
ARG PI_VERSION

RUN npm install -g --ignore-scripts \
    --cache /tmp/npm-cache \
    "@earendil-works/pi-coding-agent@${PI_VERSION}" \
    && rm -rf /tmp/npm-cache

# ==========================================
# Microsoft Playwright MCP
# ==========================================
ARG PLAYWRIGHT_MCP_VERSION

RUN npm install -g --ignore-scripts \
    --cache /tmp/npm-cache \
    "@playwright/mcp@${PLAYWRIGHT_MCP_VERSION}" \
    && rm -rf /tmp/npm-cache

# ==========================================
# Headless Chromium
# ==========================================
ENV PLAYWRIGHT_BROWSERS_PATH=/opt/ms-playwright \
    PLAYWRIGHT_MCP_HEADLESS=true \
    PLAYWRIGHT_MCP_BROWSER=chromium

# Resolve the Playwright version used by MCP
# rather than installing an independent version.
RUN set -eu; \
    playwright_cli="$(node -p \
        'require("node:path").join(require("node:path").dirname(require("node:module").createRequire(process.argv[1]).resolve("playwright/package.json")), "cli.js")' \
        "$(npm root -g)/@playwright/mcp/package.json")"; \
    node "$playwright_cli" install --with-deps chromium; \
    chmod -R a+rX /opt/ms-playwright; \
    rm -rf /var/lib/apt/lists/*

# ==========================================
# Non-root user and directories
# ==========================================
# Reuse UID/GID 1000 when the base image
# already provides them.
# Reject conflicting pi accounts.
RUN set -eu; \
    if getent passwd pi >/dev/null && [ "$(id -u pi)" != 1000 ]; then \
        echo "Cannot initialize pi: username pi already has a different UID." >&2; \
        exit 1; \
    fi; \
    if getent group pi >/dev/null; then \
        if [ "$(getent group pi | cut -d: -f3)" != 1000 ]; then \
            echo "Cannot initialize pi: group pi already has a different GID." >&2; \
            exit 1; \
        fi; \
    elif getent group 1000 >/dev/null; then \
        groupmod -n pi "$(getent group 1000 | cut -d: -f1)"; \
    else \
        groupadd -g 1000 pi; \
    fi; \
    if getent passwd 1000 >/dev/null; then \
        existing_user="$(getent passwd 1000 | cut -d: -f1)"; \
        if [ "$existing_user" != pi ]; then \
            usermod -l pi "$existing_user"; \
        fi; \
        if [ "$(getent passwd pi | cut -d: -f6)" != /home/pi ]; then \
            usermod -d /home/pi -m pi; \
        fi; \
        usermod -g pi -s /bin/bash pi; \
    else \
        useradd -m -u 1000 -g pi -s /bin/bash pi; \
    fi; \
    mkdir -p \
        /home/pi/.pi/agent \
        /home/pi/tools/bin \
        /home/pi/tools/browser \
        /home/pi/tools/python/uv-tools \
        /home/pi/tools/python/uv-python \
        /home/pi/.cache \
        /workdir; \
    chown -R pi:pi /home/pi /workdir

# ==========================================
# Runtime environment
# ==========================================
ENV HOME=/home/pi \
    NPM_CONFIG_PREFIX=/home/pi/tools \
    GH_CONFIG_DIR=/home/pi/.pi/agent/gh \
    UV_TOOL_BIN_DIR=/home/pi/tools/bin \
    UV_TOOL_DIR=/home/pi/tools/python/uv-tools \
    UV_PYTHON_INSTALL_DIR=/home/pi/tools/python/uv-python \
    UV_LINK_MODE=copy \
    PATH="/home/pi/tools/bin:${PATH}"

WORKDIR /workdir

# ==========================================
# Bundled Pi defaults
# ==========================================
# Defaults are installed by pi-init according
# to their per-file switches.
COPY pi-defaults/ /opt/pi-defaults/

# ==========================================
# Initialization and interactive launcher
# ==========================================
COPY docker/init.sh /usr/local/bin/pi-init
COPY docker/startup.sh /usr/local/bin/pi-startup

RUN sed -i 's/\r$//' \
        /usr/local/bin/pi-init \
        /usr/local/bin/pi-startup \
    && chmod +x \
        /usr/local/bin/pi-init \
        /usr/local/bin/pi-startup

# ==========================================
# Non-root runtime
# ==========================================
USER pi

# ==========================================
# Verify required tools as runtime user
# ==========================================
RUN set -eu; \
    for cli in \
        bash \
        git gh \
        rg fd jq file \
        curl ssh \
        python3 uv uvx \
        node npm npx \
        gcc g++ make pkg-config \
        pandoc pdftotext pdfinfo pdftoppm pdfimages \
        ps pgrep pkill free \
        tar zip unzip xz unxz \
        pi playwright-mcp; \
    do \
        command -v "$cli" >/dev/null || { \
            echo "Missing required CLI: $cli" >&2; \
            exit 1; \
        }; \
    done; \
    git --version; \
    gh --version; \
    rg --version; \
    fd --version; \
    jq --version; \
    file --version; \
    curl --version; \
    python3 --version; \
    uv --version; \
    uvx --version; \
    gcc --version; \
    pkg-config --version; \
    pandoc --version; \
    pdftotext -v; \
    ps --version; \
    xz --version; \
    node --version; \
    npm --version; \
    pi --version; \
    playwright-mcp --help >/dev/null

ENTRYPOINT ["/usr/local/bin/pi-init"]
CMD ["/usr/local/bin/pi-startup"]
