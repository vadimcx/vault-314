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
  if (!fs.existsSync(file)) return 'Playwright MCP: not configured';
  const server = playwrightEntry(file);
  if (!server) return 'Playwright MCP: not configured';
  if (server.enabled === false) return 'Playwright MCP: disabled';

  // Never run user-supplied commands or assume custom arguments honor the switch.
  const defaults = process.env.PI_DEFAULTS_DIR || '/opt/pi-defaults';
  if (!isDeepStrictEqual(server, playwrightEntry(join(defaults, 'config/mcp.json')))) {
    return 'Playwright MCP: custom config, not tested';
  }
  if (process.env.PLAYWRIGHT_MCP_SANDBOX === 'false') return 'Chromium sandbox: disabled';

  // Use MCP's own Playwright installation and a disposable, blank profile.
  const cli = fs.realpathSync(join(__dirname, 'playwright-mcp'));
  const { chromium } = createRequire(cli)('playwright');
  try {
    const context = await chromium.launchPersistentContext('', {
      headless: true, channel: 'chrome-for-testing', chromiumSandbox: true, timeout: 3000,
    });
    await context.close();
    return 'Chromium sandbox: launch test passed';
  } catch (error) {
    // Never put raw browser logs or private paths into the menu.
    if (error.message.includes('Chromium sandboxing failed')) return 'Chromium sandbox: blocked';
    return 'Chromium sandbox: launch test failed';
  }
}

status().then(console.log, () => { process.exitCode = 1; });
