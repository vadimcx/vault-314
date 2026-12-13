import { VERSION } from "@earendil-works/pi-coding-agent";
import type { ExtensionAPI, ExtensionContext } from "@earendil-works/pi-coding-agent";

// Pi startup header: original pixel logo, installed version, configured services.
// Installed from pi-defaults/custom-extensions/ to ~/.pi/agent/extensions/pi-info.ts.

const color = {
  coral: "\x1b[38;2;240;144;130m", // #F09082
  blue: "\x1b[38;2;77;154;191m",   // #4D9ABF
  yellow: "\x1b[38;2;241;190;88m", // #F1BE58
  muted: "\x1b[38;2;143;154;165m",
  reset: "\x1b[39m",
};

const pixels = ["RRR ", "B R ", "BB Y", "B  Y"];
const pixelColors: Record<string, string> = {
  R: color.coral,
  B: color.blue,
  Y: color.yellow,
};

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

function logoLines(blockWidth: number, blockHeight: number): string[] {
  const result: string[] = [];

  for (const row of pixels) {
    const chunks = [...row].map((pixel) => {
      if (pixel === " ") return " ".repeat(blockWidth);
      return `${pixelColors[pixel]}${"█".repeat(blockWidth)}${color.reset}`;
    });

    const line = chunks.join("");
    for (let y = 0; y < blockHeight; y++) result.push(line);
  }

  return result;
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
  const metadata = (label: string, value: string) =>
    trimTo(`${label}${" ".repeat(Math.max(0, separatorColumn - label.length))}· ${value}`, width);

  const lines = [
    `${color.coral}${metadata("PI VERSION", `v${version}`)}${color.reset}`,
    `${color.muted}${metadata("SERVICES", `${services.length} configured`)}${color.reset}`,
    `${color.yellow}${"─".repeat(Math.max(0, Math.min(width, 28)))}${color.reset}`,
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
        `${color.blue}●${color.reset}  ${name}` +
        (showTag ? `${color.muted}${tag}${color.reset}` : ""),
      );
    }
  }

  return lines;
}

function renderHeader(width: number, services: Service[], error = false): string[] {
  const pad = "  ";
  const gap = "   ";
  const blockWidth = width >= 34 ? 4 : 2;
  const blockHeight = blockWidth === 4 ? 2 : 1;
  const logo = logoLines(blockWidth, blockHeight);
  const logoWidth = blockWidth * 4;

  if (width >= 46) {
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
    ...logo.map((line) => pad + line),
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

export default function piLogoExtension(pi: ExtensionAPI): void {
  let enabled = true;

  pi.on("session_start", (_event, ctx) => {
    enabled = true;
    showHeader(ctx);
  });

  pi.on("model_select", (_event, ctx) => {
    if (enabled) showHeader(ctx);
  });

  pi.registerCommand("pi-logo", {
    description: "Show the Pi version, pixel logo and configured services",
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
