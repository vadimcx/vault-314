# ==========================================
# Base image versions
# ==========================================
ARG UBUNTU_VERSION
ARG NODE_VERSION=26-bookworm-slim
ARG UV_VERSION=0.13.9

FROM node:${NODE_VERSION} AS node-runtime
FROM ghcr.io/astral-sh/uv:${UV_VERSION} AS uv-runtime
FROM ubuntu:${UBUNTU_VERSION}

ENV DEBIAN_FRONTEND=noninteractive

# ==========================================
# System dependencies
# ==========================================
RUN apt-get update && apt-get install -y --no-install-recommends \
    git \
    gh \
    python3 \
    python3-pip \
    python3-venv \
    curl \
    ca-certificates \
    libatomic1 \
    openssh-client \
    ripgrep \
    fd-find \
    jq \
    zip \
    unzip \
    && ln -s /usr/bin/fdfind /usr/local/bin/fd \
    && fd --version \
    && rm -rf /var/lib/apt/lists/*

# ==========================================
# Node.js 26 LTS and its bundled npm
# ==========================================
COPY --from=node-runtime /usr/local/ /usr/local/

# ==========================================
# uv and uvx from the official versioned image
# ==========================================
COPY --from=uv-runtime /uv /uvx /usr/local/bin/

# Fail the build if a required CLI is unavailable.
RUN git --version \
    && rg --version \
    && fd --version \
    && jq --version \
    && curl --version \
    && gh --version \
    && python3 --version \
    && uv --version \
    && uvx --version \
    && node --version \
    && npm --version

# ==========================================
# 4. Pi Coding Agent
# ==========================================
ARG PI_VERSION

RUN npm install -g --ignore-scripts \
    "@earendil-works/pi-coding-agent@${PI_VERSION}"

# ==========================================
# Microsoft Playwright MCP
# ==========================================
ARG PLAYWRIGHT_MCP_VERSION

RUN npm install -g --ignore-scripts \
    "@playwright/mcp@${PLAYWRIGHT_MCP_VERSION}"

# ==========================================
# Headless Chromium
# ==========================================
# Persistent browser binaries within image
ENV PLAYWRIGHT_BROWSERS_PATH=/opt/ms-playwright

# Use the Playwright version bundled with
# Playwright MCP to avoid browser mismatches.
RUN node "$(npm root -g)/@playwright/mcp/node_modules/playwright/cli.js" \
    install --with-deps chromium \
    && chmod -R a+rX /opt/ms-playwright

# ==========================================
# Default instructions, custom extensions, skills and configuration
# ==========================================
COPY packages.txt /opt/pi-defaults/packages.txt
COPY custom-extensions/ /opt/pi-defaults/custom-extensions/
COPY custom-skills/ /opt/pi-defaults/custom-skills/
COPY defaults/ /opt/pi-defaults/config/

# ==========================================
# Non-root user and directories
# ==========================================
# Reuse UID/GID 1000 when the base image already provides them (e.g. ubuntu).
# Reject conflicting pi accounts rather than silently changing their IDs.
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
       /home/pi/tools/python \
       /home/pi/.cache \
       /workspace \
    && chown -R pi:pi \
       /home/pi \
       /workspace

# Default files remain under /opt/pi-defaults/config until pi-init installs
# them according to their per-file switches, including on fresh volumes.

# ==========================================
# Runtime environment
# ==========================================
ENV HOME=/home/pi \
    NPM_CONFIG_PREFIX=/home/pi/tools \
    GH_CONFIG_DIR=/home/pi/.pi/agent/gh \
    UV_TOOL_DIR=/home/pi/tools/python/uv-tools \
    UV_TOOL_BIN_DIR=/home/pi/tools/bin \
    UV_PYTHON_INSTALL_DIR=/home/pi/tools/python/uv-python \
    PATH="/home/pi/tools/bin:${PATH}"

WORKDIR /workspace

# ==========================================
# Initialization and separate interactive launcher
# ==========================================
COPY docker/init.sh /usr/local/bin/pi-init
COPY docker/startup.sh /usr/local/bin/pi-startup

RUN sed -i 's/\r$//' /usr/local/bin/pi-init /usr/local/bin/pi-startup \
    && chmod +x /usr/local/bin/pi-init /usr/local/bin/pi-startup

# Run as non-root user
USER pi

ENTRYPOINT ["/usr/local/bin/pi-init"]
CMD ["/usr/local/bin/pi-startup"]
