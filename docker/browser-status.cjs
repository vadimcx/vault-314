// Check the bundled MCP and its Chromium build before attempting the sandbox.
const fs = require('node:fs');
const { createRequire } = require('node:module');
const { join } = require('node:path');
const { isDeepStrictEqual } = require('node:util');

function playwrightEntry(file) {
  if (!fs.lstatSync(file).isFile()) throw new Error('Not a regular MCP config');
  const config = JSON.parse(fs.readFileSync(file, 'utf8').replace(/^\uFEFF/, ''));
  return config?.mcpServers?.playwright;
}

async function browserChecks(agent) {
  const file = join(agent, 'mcp.json');
  const defaults = process.env.PI_DEFAULTS_DIR || '/opt/pi-defaults';
  if (!fs.existsSync(file)) return ['MCP missing', 'skipped'];
  try {
    const server = playwrightEntry(file);
    if (!server) return ['MCP missing', 'skipped'];
    if (typeof server !== 'object' || Array.isArray(server)) return ['invalid configuration', 'skipped'];
    // Never run custom commands or assume custom arguments honor the switch.
    if (server.enabled === false || !isDeepStrictEqual(server, playwrightEntry(join(defaults, 'config/mcp.json')))) {
      return ['skipped', 'skipped'];
    }
  } catch {
    return ['invalid configuration', 'skipped'];
  }

  let chromium;
  try {
    const cli = fs.realpathSync(join(__dirname, 'playwright-mcp'));
    fs.accessSync(cli, fs.constants.X_OK);
    chromium = createRequire(cli)('playwright').chromium;
  } catch {
    return ['MCP missing', 'skipped'];
  }

  // Playwright resolves the executable for its own pinned browser revision.
  try {
    const binary = chromium.executablePath();
    if (!fs.statSync(binary).isFile()) return ['Chromium not executable', 'skipped'];
    fs.accessSync(binary, fs.constants.X_OK);
  } catch (error) {
    if (error.code === 'EACCES') return ['Chromium not executable', 'skipped'];
    if (error.code !== 'ENOENT') return ['Chromium incompatible', 'skipped'];
    return ['Chromium missing', 'skipped'];
  }
  if (process.env.PLAYWRIGHT_MCP_SANDBOX === 'false') return ['ready', 'skipped'];
  return ['ready', await sandbox(chromium)];
}

async function sandbox(chromium) {
  try {
    const context = await chromium.launchPersistentContext('', {
      headless: true, channel: 'chrome-for-testing', chromiumSandbox: true, timeout: 3000,
    });
    await context.close();
    return 'ready';
  } catch (error) {
    // Chromium can report both failures. Prefer the specific one, never raw logs.
    const { message } = error;
    if (message.includes('sys_chroot(')) return 'blocked (chroot)';
    if (message.includes('namespace sandbox')) return 'blocked (namespace)';
    if (/Chromium sandboxing failed|No usable sandbox/.test(message)) return 'blocked';
    if (error.name === 'TimeoutError') return 'timeout';
    return 'failed';
  }
}

module.exports = browserChecks;
