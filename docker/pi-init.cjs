// Run once per initialization, never on a normal start of an initialized volume.
const fs = require('node:fs');
const path = require('node:path');
const { randomUUID } = require('node:crypto');
const { spawnSync } = require('node:child_process');

const home = process.env.HOME || '/home/vault';
const agent = path.join(home, '.pi/agent');
const defaults = process.env.PI_DEFAULTS_DIR || '/opt/pi-defaults';
const pending = path.join(agent, '.pi-initializing');
const marker = path.join(agent, '.pi-initialized');
const failures = path.join(agent, '.pi-failed-packages');
const manifest = path.join(defaults, 'packages.txt');
const enabled = key => process.env[key] !== 'false';
const stat = file => fs.lstatSync(file, { throwIfNoEntry: false });
const log = message => console.error(`[pi-init] ${message}`);

// Collect the complete copy plan before creating directories or replacing files.
function planDefaults() {
  const directories = [];
  const files = [];

  function planFile(source, target) {
    if (!stat(source)?.isFile()) return;
    const existing = stat(target);
    if (existing && !existing.isFile()) {
      log(`Keeping existing symlink or non-file: ${target}`);
      return;
    }
    if (source.endsWith('.json')) {
      try {
        JSON.parse(fs.readFileSync(source, 'utf8'));
      } catch {
        // Never include template contents in an error.
        throw new Error(`Cannot read valid JSON: ${source}`);
      }
    } else {
      fs.accessSync(source, fs.constants.R_OK);
    }
    files.push({ source, target, existing });
  }

  function planDirectory(source, target) {
    const existing = stat(target);
    if (existing && !existing.isDirectory()) {
      log(`Keeping existing symlink or non-directory: ${target}`);
      return;
    }
    if (!existing) directories.push(target);
    if (!source || !stat(source)?.isDirectory()) return;
    for (const entry of fs.readdirSync(source, { withFileTypes: true })) {
      const src = path.join(source, entry.name);
      const dst = path.join(target, entry.name);
      if (entry.isDirectory()) planDirectory(src, dst);
      else if (entry.isFile()) planFile(src, dst);
    }
  }

  for (const kind of ['extension', 'skill']) {
    const install = enabled(`PI_CUSTOM_${kind.toUpperCase()}S_ON_INIT`);
    if (!install) log(`Skipping custom ${kind} installation and overwrites.`);
    planDirectory(install ? path.join(defaults, `custom-${kind}s`) : null, path.join(agent, `${kind}s`));
  }
  const config = path.join(defaults, 'config');
  const templates = {
    'AGENTS.md': 'PI_GLOBAL_AGENTS_ON_INIT',
    'mcp.json': 'PI_DEFAULT_MCP_ON_INIT',
    'models.json': 'PI_DEFAULT_MODELS_ON_INIT',
    'settings.json': 'PI_DEFAULT_SETTINGS_ON_INIT',
  };
  if (stat(config)?.isDirectory()) {
    for (const [file, key] of Object.entries(templates)) {
      if (enabled(key)) planFile(path.join(config, file), path.join(agent, file));
    }
  }
  return { directories, files };
}

function replaceFile(target, write) {
  const tmp = path.join(path.dirname(target), `.pi-copy-${randomUUID()}.tmp`);
  try {
    write(tmp);
    fs.renameSync(tmp, target);
  } finally {
    fs.rmSync(tmp, { force: true });
  }
}

function applyDefaults({ directories, files }) {
  for (const dir of directories) fs.mkdirSync(dir);
  for (const { source, target, existing } of files) {
    if (existing) {
      replaceFile(target, tmp => {
        fs.copyFileSync(source, tmp, fs.constants.COPYFILE_EXCL);
        fs.chmodSync(tmp, existing.mode & 0o777);
      });
    } else {
      fs.copyFileSync(source, target, fs.constants.COPYFILE_EXCL);
    }
    log(`${existing ? 'Updated' : 'Added'}: ${target}`);
  }
}

function planPackages(retry) {
  if (!retry && !enabled('PI_DEFAULT_PACKAGES_ON_INIT')) {
    log('Skipping automatic installation and updates of default Pi packages.');
    return null;
  }
  const state = stat(failures);
  if (state && !state.isFile()) throw new Error(`Invalid package retry file: ${failures}`);
  if (retry && !state?.size) {
    log('No failed default packages to retry.');
    return null;
  }
  const source = stat(manifest);
  if (!source && !retry) return null;
  if (!source?.isFile()) throw new Error(`Invalid package manifest: ${manifest}`);

  // The writable retry file can only filter declarations shipped in the image.
  const failed = retry ? new Set(fs.readFileSync(failures, 'utf8').split('\n')) : null;
  const packages = [];
  const lines = fs.readFileSync(manifest, 'utf8').split('\n');
  for (const [index, raw] of lines.entries()) {
    const line = raw.trim();
    if (!line || line.startsWith('#')) continue;
    if (!/^(npm|git):[^\s\x00-\x1f\x7f]+$/.test(line)) {
      throw new Error(`Invalid package source in packages.txt at line ${index + 1}`);
    }
    if (!failed || failed.has(line)) packages.push(line);
  }
  return packages;
}

function installPackages(packages, retry) {
  if (!packages) return;
  const failed = [];
  for (const [index, source] of packages.entries()) {
    // pi install registers packages in settings.json, independently of template copying.
    const settings = stat(path.join(agent, 'settings.json'));
    if (settings && !settings.isFile()) {
      log('Warning: skipping package installation because settings.json is a symlink or not a regular file.');
      failed.push(...packages.slice(index));
      break;
    }
    log(`Installing or updating package: ${source}`);
    const result = spawnSync('pi', ['install', source], { cwd: home, stdio: ['ignore', 2, 2] });
    if (result.status !== 0) {
      failed.push(source);
      const reason = result.error?.code || result.signal || `exit ${result.status}`;
      log(`Warning: failed to install or update ${source} (${reason})`);
    }
  }
  if (failed.length) {
    replaceFile(failures, tmp => fs.writeFileSync(tmp, failed.join('\n') + '\n', { flag: 'wx', mode: 0o600 }));
    log('Retry with the same docker compose options as at launch (--env-file or -p, if used), followed by: run --rm pi pi-retry-packages');
    if (retry) process.exitCode = 1;
  } else {
    fs.rmSync(failures, { force: true });
  }
}

function initialize(mode) {
  const packages = planPackages(mode === 'retry');
  if (mode === 'retry') return installPackages(packages, true);
  const plan = planDefaults();

  fs.mkdirSync(agent, { recursive: true });
  if (mode === 'first') fs.writeFileSync(pending, 'first-setup\n', { flag: 'wx', mode: 0o600 });
  for (const dir of ['bin', 'browser', 'python']) {
    fs.mkdirSync(path.join(home, 'tools', dir), { recursive: true });
  }
  applyDefaults(plan);
  installPackages(packages, false);
  if (!stat(marker)) fs.writeFileSync(marker, '', { flag: 'wx', mode: 0o600 });
  if (stat(pending)?.isFile()) fs.unlinkSync(pending);
  log('Initialization completed.');
}

try {
  initialize(process.argv[2]);
} catch (error) {
  log(error.message);
  process.exitCode = 1;
}
