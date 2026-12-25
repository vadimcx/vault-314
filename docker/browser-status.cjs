// Probe only the bundled MCP configuration, never a custom command.
const fs = require('node:fs');
const { createRequire } = require('node:module');
const { join } = require('node:path');
const { isDeepStrictEqual } = require('node:util');

function playwrightEntry(file) {
  if (!fs.lstatSync(file).isFile()) throw new Error('Not a regular MCP config');
  const config = JSON.parse(fs.readFileSync(file, 'utf8').replace(/^\uFEFF/, ''));
  return config?.mcpServers?.playwright;
}

module.exports = async function browser(agent) {
  const file = join(agent, 'mcp.json');
  const defaults = process.env.PI_DEFAULTS_DIR || '/opt/pi-defaults';
  if (!fs.existsSync(file)) return 'MCP missing';
  try {
    const server = playwrightEntry(file);
    if (!server) return 'MCP missing';
    if (typeof server !== 'object' || Array.isArray(server)) return 'invalid mcp.json';
    if (server.enabled === false || !isDeepStrictEqual(server, playwrightEntry(join(defaults, 'config/mcp.json')))) {
      return 'skipped';
    }
  } catch {
    return 'invalid mcp.json';
  }

  let chromium;
  try {
    const cli = fs.realpathSync(join(__dirname, 'playwright-mcp'));
    fs.accessSync(cli, fs.constants.X_OK);
    chromium = createRequire(cli)('playwright').chromium;
  } catch {
    return 'Playwright MCP missing; rebuild image';
  }
  try {
    const binary = chromium.executablePath();
    if (!fs.statSync(binary).isFile()) return 'Chromium not executable';
    fs.accessSync(binary, fs.constants.X_OK);
  } catch {
    return 'Chromium unavailable; rebuild image';
  }
  if (process.env.PLAYWRIGHT_MCP_SANDBOX === 'false') return 'skipped';

  try {
    const context = await chromium.launchPersistentContext('', {
      headless: true, channel: 'chrome-for-testing', chromiumSandbox: true, timeout: 3000,
    });
    await context.close();
    return 'ready';
  } catch (error) {
    // Never print Chromium logs or retry without the sandbox.
    if (/sys_chroot\(|namespace sandbox|Chromium sandboxing failed|No usable sandbox/i.test(error.message)) {
      return 'sandbox blocked; check seccomp profile';
    }
    return error.name === 'TimeoutError' ? 'timeout' : 'Chromium launch failed';
  }
};
