// Once per interactive menu. Show either the ready count or one row per problem.
const fs = require('node:fs');
const { join } = require('node:path');
const browserChecks = require('./browser-status.cjs');

const home = process.env.HOME || '/home/pi';
const agent = join(home, '.pi/agent');
const tools = join(home, 'tools');
const workdir = process.cwd();

async function network() {
  // One independent fallback, no credentials, redirects or package lookups.
  let failure = 'unreachable';
  for (const url of ['https://registry.npmjs.org/-/ping', 'https://pypi.org/simple/']) {
    try {
      const res = await fetch(url, {
        method: 'HEAD', redirect: 'manual', signal: AbortSignal.timeout(750),
      });
      if (res.ok) return 'ready';
    } catch (error) {
      if (error.name === 'TimeoutError') failure = 'timeout';
      if (['ENETUNREACH', 'EHOSTUNREACH'].includes(error.cause?.code)) failure = 'offline';
    }
  }
  return failure;
}

function mountOptions() {
  const mounts = new Map();
  for (const line of fs.readFileSync('/proc/self/mountinfo', 'utf8').trim().split('\n')) {
    const [, , , , path, flags] = line.split(' ', 6);
    mounts.set(path, flags.split(','));
  }
  return mounts;
}

function access(mounts, paths) {
  if (!mounts) return 'unavailable';
  for (const [name, path] of paths) {
    const flags = mounts.get(path);
    if (!flags) return `${name} not mounted`;
    const readonly = path === '/readonly';
    if (readonly && !flags.includes('ro')) return `${name} mounted writable`;
    try {
      if (!fs.statSync(path).isDirectory()) return `${name} not a directory`;
      fs.accessSync(path, fs.constants.R_OK | fs.constants.X_OK);
    } catch {
      return `${name} inaccessible`;
    }
    if (!readonly) {
      try {
        if (!flags.includes('rw')) return `${name} not writable`;
        fs.accessSync(path, fs.constants.W_OK);
      } catch {
        return `${name} not writable`;
      }
    }
  }
  return 'ready';
}

function security() {
  const status = fs.readFileSync('/proc/self/status', 'utf8');
  const field = name => new RegExp('^' + name + ':\\s*(.*)$', 'm').exec(status)?.[1]?.trim();
  const nonRoot = process.getuid() !== 0;
  const noCaps = ['CapEff', 'CapBnd'].every(key => /^0+$/.test(field(key) ?? ''));
  const sealed = field('NoNewPrivs') === '1';
  const filtered = field('Seccomp') === '2';
  return nonRoot && noCaps && sealed && filtered ? 'ready' : 'reduced';
}

function storage() {
  const free = Math.min(...[workdir, agent, tools].map(path => {
    const { bavail, bsize } = fs.statfsSync(path);
    return Math.floor(bavail * bsize / 1024 ** 2);
  }));
  if (free >= 1024) return 'ready';
  return `${free < 250 ? 'critical' : 'low'} (${free} MiB free)`;
}

function report(checks) {
  const rows = [];
  let skipped = 0;
  for (const [name, state] of Object.entries(checks)) {
    if (state === 'ready') continue;
    if (state === 'skipped') {
      skipped++;
      continue;
    }
    const severity = /^(low |timeout|unavailable)/.test(state) ? 'warning' : 'error';
    rows.push(`${severity} ${name}: ${state}`);
  }
  if (!rows.length) {
    const ready = Object.keys(checks).length - skipped;
    const summary = `${ready}/${ready} ready`;
    rows.push(skipped ? `neutral ${summary} (${skipped} skipped)` : `ok ${summary}`);
  }
  // An aborted fetch can leave DNS work pending. Don't hold up the menu after the report.
  process.stdout.write(rows.join('\n') + '\n', () => process.exit(0));
}

function probe(check, fallback = 'unavailable') {
  try { return check(); } catch { return fallback; }
}

async function main() {
  // Overlap the two slow probes with the local filesystem checks.
  const connection = network();
  const browser = browserChecks(agent);
  const mounts = probe(mountOptions, null);
  const volumes = access(mounts, [['agent-data', agent], ['tools', tools]]);
  const workspace = access(mounts, [['/workdir', workdir], ['/exchange', '/exchange'], ['/readonly', '/readonly']]);
  const protection = probe(security);
  const space = probe(storage);
  const [playwright, sandbox] = await browser;
  report({
    Network: await connection,
    Volumes: volumes,
    Workspace: workspace,
    Security: protection,
    Playwright: playwright,
    'Browser sandbox': sandbox,
    Storage: space,
  });
}

main().catch(() => { process.exitCode = 1; });
