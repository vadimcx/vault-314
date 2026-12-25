// Only an empty Pi volume can start setup. Recovery fills gaps, never replaces files.
const fs = require('node:fs');
const { join } = require('node:path');
const { randomUUID } = require('node:crypto');
const { spawnSync } = require('node:child_process');

const home = process.env.HOME || '/home/vault';
const agent = join(home, '.pi/agent');
const defaults = process.env.PI_DEFAULTS_DIR || '/opt/pi-defaults';
const pending = join(agent, '.pi-initializing');
const marker = join(agent, '.pi-initialized');
const failures = join(agent, '.pi-failed-packages');
const stat = file => fs.lstatSync(file, { throwIfNoEntry: false });
const log = message => console.error(`[pi-init] ${message}`);

// Validate the entire bundle before writing anything to a fresh volume.
function planDefaults() {
  const directories = [];
  const files = [];

  function planFile(source, target) {
    if (!stat(source)?.isFile() || stat(target)) return;
    if (source.endsWith('.json')) {
      try {
        JSON.parse(fs.readFileSync(source, 'utf8'));
      } catch {
        throw new Error(`Cannot read valid JSON: ${source}`);
      }
    } else {
      fs.accessSync(source, fs.constants.R_OK);
    }
    files.push({ source, target });
  }

  function planDirectory(source, target) {
    const existing = stat(target);
    if (existing && !existing.isDirectory()) return;
    if (!existing) directories.push(target);
    if (!stat(source)?.isDirectory()) return;
    for (const entry of fs.readdirSync(source, { withFileTypes: true })) {
      const src = join(source, entry.name);
      const dst = join(target, entry.name);
      if (entry.isDirectory()) planDirectory(src, dst);
      else if (entry.isFile()) planFile(src, dst);
    }
  }

  const config = join(defaults, 'config');
  if (stat(config)?.isDirectory()) {
    for (const name of ['AGENTS.md', 'mcp.json', 'models.json', 'settings.json']) {
      planFile(join(config, name), join(agent, name));
    }
  }
  for (const kind of ['extensions', 'skills']) {
    planDirectory(join(defaults, `custom-${kind}`), join(agent, kind));
  }
  return { directories, files };
}

function readPackages(failed) {
  const packages = new Set();
  const manifest = join(defaults, 'packages.txt');
  const source = stat(manifest);
  if (!source) return packages;
  if (!source.isFile()) throw new Error('Invalid package manifest');
  for (const [index, raw] of fs.readFileSync(manifest, 'utf8').split('\n').entries()) {
    const line = raw.trim();
    if (!line || line.startsWith('#')) continue;
    if (!/^(npm|git):[^\s\x00-\x1f\x7f]+$/.test(line)) {
      throw new Error(`Invalid package source in packages.txt at line ${index + 1}`);
    }
    // A writable retry list may only select exact declarations from the image.
    if (!failed || failed.has(line)) packages.add(line);
  }
  return packages;
}

function saveQueue(queue) {
  if (!queue.size) return fs.rmSync(failures, { force: true });
  const tmp = `${failures}.${randomUUID()}`;
  try {
    fs.writeFileSync(tmp, [...queue].join('\n') + '\n', { flag: 'wx', mode: 0o600 });
    fs.renameSync(tmp, failures);
  } finally {
    fs.rmSync(tmp, { force: true });
  }
}

function installPackages(queue) {
  for (const source of queue) {
    // pi install writes settings.json. Never let it follow a link.
    const settings = stat(join(agent, 'settings.json'));
    if (settings && !settings.isFile()) {
      log('Warning: deferring packages because settings.json is not a regular file.');
      break;
    }
    log(`Installing ${source}`);
    const result = spawnSync('timeout', ['-k', '5s', '60s', 'pi', 'install', source],
      { cwd: home, stdio: ['ignore', 2, 2] });
    if (result.status !== 0) {
      log(`Warning: failed to install ${source} (${result.error?.code || result.signal || result.status}).`);
      continue;
    }
    queue.delete(source);
    saveQueue(queue);
  }
  if (queue.size) log('Pending packages will retry on the next start.');
}

function initialize() {
  const initialized = stat(marker);
  const state = stat(failures);
  if (initialized) {
    if (!initialized.isFile() || !state?.isFile()) return;
    try {
      const failed = new Set(fs.readFileSync(failures, 'utf8').split('\n'));
      const queue = readPackages(failed);
      saveQueue(queue);
      installPackages(queue);
    } catch (error) {
      log(`Warning: cannot retry packages: ${error.message}`);
    }
    return;
  }

  const fresh = !stat(agent) || !fs.readdirSync(agent).length;
  if (!fresh && (!stat(pending)?.isFile() || fs.readFileSync(pending, 'utf8') !== 'first-setup\n')) return;
  if (state && !state.isFile()) throw new Error('Invalid package retry file');
  const queue = readPackages();
  const { directories, files } = planDefaults();
  fs.mkdirSync(agent, { recursive: true });
  if (fresh) fs.writeFileSync(pending, 'first-setup\n', { flag: 'wx', mode: 0o600 });
  for (const dir of ['bin', 'browser', 'python']) {
    fs.mkdirSync(join(home, 'tools', dir), { recursive: true });
  }
  for (const dir of directories) fs.mkdirSync(dir);
  for (const { source, target } of files) {
    // Publish complete files exclusively, even if setup is interrupted mid-copy.
    const tmp = join(agent, `.pi-copy-${randomUUID()}`);
    try {
      fs.copyFileSync(source, tmp, fs.constants.COPYFILE_EXCL);
      fs.linkSync(tmp, target);
    } finally {
      fs.rmSync(tmp, { force: true });
    }
  }
  saveQueue(queue);
  fs.renameSync(pending, marker);
  installPackages(queue);
}

try {
  initialize();
} catch (error) {
  log(error.message);
  process.exitCode = 1;
}
