import { readFileSync, statSync } from "node:fs";
import { join } from "node:path";
import { CONFIG_DIR_NAME, getAgentDir, VERSION } from "@earendil-works/pi-coding-agent";
import type { ExtensionAPI, ExtensionContext } from "@earendil-works/pi-coding-agent";

// Pi startup header and MCP footer for interactive sessions.
// Installed from pi-defaults/custom-extensions/ to ~/.pi/agent/extensions/pi-info.ts.

const color = {
  coral: "\x1b[38;2;240;144;130m", // #F09082
  blue: "\x1b[38;2;77;154;191m",   // #4D9ABF
  yellow: "\x1b[38;2;241;190;88m", // #F1BE58
  white: "\x1b[38;2;255;255;255m",
  muted: "\x1b[38;2;143;154;165m",
  reset: "\x1b[39m",
};

const stems = `${color.blue}██   ${color.yellow}██${color.reset}   `;
const logo = [
  `${color.coral} ▄███████████${color.reset}`,
  `${color.coral}▀▀ ${stems}`,
  `   ${stems}`,
  `   ${stems}`,
  `  ${color.blue}▄█▀   ${color.yellow}██  ▄${color.reset}`,
  ` ${color.blue}▀▀      ${color.yellow}▀▀▀${color.reset} `,
];
const compactLogo = [
  `${color.coral}▄██████${color.reset}`,
  `  ${color.blue}█ ${color.yellow}█${color.reset}`,
  ` ${color.blue}▄▀ ${color.yellow}▀▄▀${color.reset}`,
];

const names: Record<string, string> = {
  "openai-codex": "OpenAI Codex",
  "opencode-go": "OpenCode Go",
  "opencode": "OpenCode Zen",
  "zai": "Z.AI",
};

interface Service {
  name: string;
  oauth: boolean;
}

function safeName(input: string): string {
  return input
    .replace(/\x1b\[[0-?]*[ -/]*[@-~]/g, "")
    .replace(/[\x00-\x1f\x7f-\x9f]/g, "")
    .replace(/\s+/g, " ")
    .trim();
}

function configuredServices(ctx: ExtensionContext): Service[] {
  const models = ctx.modelRegistry.getAvailable();
  const byProvider = new Map<string, Service>();

  for (const model of models) {
    const id = model.provider;
    if (byProvider.has(id)) continue;

    const preferred = names[id];
    const registry = ctx.modelRegistry;
    const registryName = typeof registry.getProviderDisplayName === "function"
      ? registry.getProviderDisplayName(id)
      : id;
    const name = safeName(preferred || registryName || id) || id;
    const oauth = typeof registry.isUsingOAuth === "function"
      ? registry.isUsingOAuth(model)
      : false;

    byProvider.set(id, { name, oauth });
  }

  return [...byProvider.values()].sort((a, b) =>
    a.name.localeCompare(b.name, "en"),
  );
}

function trimTo(text: string, max: number): string {
  if (max <= 0) return "";
  const chars = [...text];
  if (chars.length <= max) return text;
  return chars.slice(0, Math.max(0, max - 1)).join("") + "…";
}

function serviceLines(services: Service[], width: number, error = false): string[] {
  const version = String(VERSION).replace(/^v/i, "");
  // Both dots are placed in EXACTLY the same terminal column (zero-based 12).
  // Do not insert an empty line between these two entries.
  const separatorColumn = 12;
  const metadata = (label: string, value: string) => {
    const prefix = `${label}${" ".repeat(Math.max(0, separatorColumn - label.length))}· `;
    const text = trimTo(prefix + value, width);
    return `${color.white}${text.slice(0, prefix.length)}${color.yellow}${text.slice(prefix.length)}${color.reset}`;
  };

  const lines = [
    metadata("PI VERSION", `v${version}`),
    metadata("SERVICES", `${services.length} configured`),
    `${color.blue}${"─".repeat(Math.max(0, Math.min(width, 28)))}${color.reset}`,
  ];

  if (error) {
    lines.push(`${color.muted}${trimTo("Unable to read services", width)}${color.reset}`);
  } else if (services.length === 0) {
    lines.push(`${color.muted}${trimTo("No configured services", width)}${color.reset}`);
  } else {
    for (const service of services) {
      const tag = service.oauth ? "  · OAuth" : "";
      const maxName = Math.max(0, width - 3);
      const showTag = tag.length > 0 && (3 + [...service.name].length + tag.length <= width);
      const name = trimTo(service.name, maxName - (showTag ? tag.length : 0));
      lines.push(
        `●  ${name}` +
        (showTag ? `${color.yellow}${tag}${color.reset}` : ""),
      );
    }
  }

  return lines;
}

function renderHeader(width: number, services: Service[], error = false): string[] {
  const pad = "  ";
  const gap = "   ";
  if (width >= 46) {
    const logoWidth = 13;
    const rightWidth = width - pad.length - logoWidth - gap.length;
    const info = serviceLines(services, rightWidth, error);
    const height = Math.max(logo.length, info.length);
    // Every item occupies one real terminal row: version at row 0,
    // services immediately beneath it at row 1.
    const result: string[] = [];

    for (let i = 0; i < height; i++) {
      const left = logo[i] || " ".repeat(logoWidth);
      result.push(pad + left + gap + (info[i] || ""));
    }

    return result;
  }

  const info = serviceLines(services, width - pad.length, error);
  return [
    ...(width >= 34 ? logo : compactLogo).map((line) => pad + line),
    ...info.map((line) => pad + line),
  ];
}

function showHeader(ctx: ExtensionContext): void {
  if (ctx.mode !== "tui") return;
  ctx.ui.setHeader(() => {
    // Reuse the provider list across redraws until Pi invalidates the header.
    let services: Service[] | undefined;
    return {
      render(width: number): string[] {
        if (width < 12) return [];
        try {
          services ??= configuredServices(ctx);
        } catch {
          return renderHeader(width, [], true);
        }
        return renderHeader(width, services);
      },
      invalidate(): void { services = undefined; },
    };
  });
}

interface McpEntry {
  enabled?: boolean;
  command?: string;
  url?: string;
  type?: string;
}

function mcpConfigReader(path: string): () => [string, McpEntry][] {
  let revision: string | undefined;
  let entries: [string, McpEntry][] = [];
  return () => {
    let next: string | undefined;
    try {
      const stat = statSync(path, { throwIfNoEntry: false });
      if (stat?.isFile()) next = `${stat.ino}:${stat.ctimeMs}:${stat.mtimeMs}:${stat.size}`;
    } catch {
      // An unreadable config is treated like a missing one.
    }
    if (next === revision) return entries;
    revision = next;
    entries = [];
    if (!next) return entries;

    try {
      const config = JSON.parse(readFileSync(path, "utf8").replace(/^\uFEFF/, ""));
      const servers = config?.mcpServers;
      if (servers && typeof servers === "object" && !Array.isArray(servers)) {
        entries = Object.entries(servers).filter((entry): entry is [string, McpEntry] => {
          const [name, value] = entry;
          return /^[\w-]+$/.test(name) && !!value && typeof value === "object" && !Array.isArray(value);
        });
      }
    } catch {
      // Pi reports config errors in /mcp. Never show file contents in the footer.
    }
    return entries;
  };
}

function mcpNamespace(name: string): string {
  return `mcp__${name.replace(/-/g, "_")}`;
}

function startMcpFooter(pi: ExtensionAPI, ctx: ExtensionContext): (() => void) | undefined {
  if (ctx.mode !== "tui" || !pi.getCommands().some((command) =>
    command.name === "mcp" && command.sourceInfo.path === "builtin:mcp")) return;

  const readGlobal = mcpConfigReader(join(getAgentDir(), "mcp.json"));
  const readProject = mcpConfigReader(join(ctx.cwd, CONFIG_DIR_NAME, "mcp.json"));
  let previous: string | undefined;

  function refresh(): void {
    const configured = new Map<string, boolean>();
    for (const [name, entry] of readGlobal()) {
      if (entry.command || entry.url) configured.set(name, entry.enabled !== false);
    }
    if (ctx.isProjectTrusted()) {
      for (const [name, entry] of readProject()) {
        if (entry.command || entry.url) configured.set(name, entry.enabled !== false);
        else if (!entry.type && configured.has(name) && typeof entry.enabled === "boolean") {
          configured.set(name, entry.enabled);
        }
      }
    }
    const servers = new Map([...configured].map(([name, active]) => [mcpNamespace(name), active]));
    for (const { name, config } of pi.getMcpServers()) {
      const namespace = mcpNamespace(name);
      if (!servers.has(namespace)) servers.set(namespace, config.enabled !== false);
    }

    const enabled = [...servers.values()].filter(Boolean).length;
    const disabled = servers.size - enabled;
    let status: string | undefined;
    if (servers.size) {
      status = `🔌 MCP: ${enabled} ${enabled === 1 ? "server" : "servers"} enabled`;
      if (disabled) status += ` (${disabled} disabled)`;
    }
    if (status === previous) return;
    previous = status;
    ctx.ui.setStatus("mcp", status ? ctx.ui.theme.fg("accent", status) : undefined);
  }

  refresh();
  const timer = setInterval(refresh, 1000);
  timer.unref();
  return () => clearInterval(timer);
}

export default function piInfoExtension(pi: ExtensionAPI): void {
  let enabled = true;
  let stopMcpFooter: (() => void) | undefined;

  pi.on("session_start", (_event, ctx) => {
    enabled = true;
    showHeader(ctx);
    stopMcpFooter?.();
    stopMcpFooter = startMcpFooter(pi, ctx);
  });

  pi.on("session_shutdown", () => {
    stopMcpFooter?.();
    stopMcpFooter = undefined;
  });

  pi.on("model_select", (_event, ctx) => {
    if (enabled) showHeader(ctx);
  });

  pi.registerCommand("pi-logo", {
    description: "Show the Pi version, π logo and configured services",
    handler: (_args, ctx) => {
      enabled = true;
      showHeader(ctx);
    },
  });

  pi.registerCommand("pi-services", {
    description: "Refresh the configured services in the header",
    handler: (_args, ctx) => {
      enabled = true;
      showHeader(ctx);
    },
  });

  pi.registerCommand("pi-logo-off", {
    description: "Restore the built-in Pi header",
    handler: (_args, ctx) => {
      enabled = false;
      if (ctx.mode === "tui") ctx.ui.setHeader(undefined);
    },
  });
}
