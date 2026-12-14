// Report a launch test for the bundled server, not the state of a future Pi session.
const fs = require('node:fs');
const { createRequire } = require('node:module');
const { join } = require('node:path');
const { isDeepStrictEqual } = require('node:util');

function playwrightEntry(file) {
  if (!fs.lstatSync(file).isFile()) throw new Error('Not a regular MCP config');
  const config = JSON.parse(fs.readFileSync(file, 'utf8').replace(/^\uFEFF/, ''));
  return config?.mcpServers?.playwright;
}

async function status() {
  const file = join(process.env.HOME, '.pi/agent/mcp.json');
  if (!fs.existsSync(file)) return 'Playwright MCP: missing';
  const server = playwrightEntry(file);
  if (!server) return 'Playwright MCP: missing';
  if (server.enabled === false) return 'Playwright MCP: off';

  // Never run user-supplied commands or assume custom arguments honor the switch.
  const defaults = process.env.PI_DEFAULTS_DIR || '/opt/pi-defaults';
  if (!isDeepStrictEqual(server, playwrightEntry(join(defaults, 'config/mcp.json')))) {
    return 'Playwright MCP: custom';
  }
  if (process.env.PLAYWRIGHT_MCP_SANDBOX === 'false') return 'Browser sandbox: off';

  // Use MCP's own Playwright installation and a disposable, blank profile.
  const cli = fs.realpathSync(join(__dirname, 'playwright-mcp'));
  const { chromium } = createRequire(cli)('playwright');
  try {
    const context = await chromium.launchPersistentContext('', {
      headless: true, channel: 'chrome-for-testing', chromiumSandbox: true, timeout: 3000,
    });
    await context.close();
    return 'Browser sandbox: ready';
  } catch (error) {
    // Chromium can report both failures. Prefer the specific one, never raw logs.
    const { message } = error;
    if (message.includes('sys_chroot(')) return 'Browser sandbox: blocked (chroot)';
    if (message.includes('namespace sandbox')) return 'Browser sandbox: blocked (namespace)';
    if (/Chromium sandboxing failed|No usable sandbox/.test(message)) return 'Browser sandbox: blocked';
    if (error.name === 'TimeoutError') return 'Browser sandbox: timeout';
    return 'Browser sandbox: failed';
  }
}

status().then(console.log, () => { process.exitCode = 1; });
