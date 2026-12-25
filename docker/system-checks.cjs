// Once per interactive menu. Show either a success summary or one row per problem.
const fs = require('node:fs');
const { join } = require('node:path');
const browser = require('./browser-status.cjs');

const home = process.env.HOME || '/home/vault';
const agent = join(home, '.pi/agent');
const tools = join(home, 'tools');
const workdir = process.cwd();

function filesystem() {
  const mounts = new Map();
  for (const line of fs.readFileSync('/proc/self/mountinfo', 'utf8').trim().split('\n')) {
    const [, , , , path, flags] = line.split(' ', 6);
    mounts.set(path, flags.split(','));
  }
  const issues = [];
  const paths = [['pi-data', agent], ['tools', tools], ['/workdir', workdir]];
  if (mounts.has('/readonly')) paths.push(['/readonly', '/readonly']);
  for (const [name, path] of paths) {
    const flags = mounts.get(path);
    const readonly = path === '/readonly';
    if (!flags) issues.push(`${name} not mounted`);
    else if (readonly && !flags.includes('ro')) issues.push(`${name} mounted writable`);
    else if (!readonly && !flags.includes('rw')) issues.push(`${name} not writable`);
    else if (path === workdir || readonly) {
      // init.sh already validates access to both persistent volumes.
      try {
        if (!fs.statSync(path).isDirectory()) issues.push(`${name} not a directory`);
        else fs.accessSync(path, fs.constants.R_OK | fs.constants.X_OK | (readonly ? 0 : fs.constants.W_OK));
      } catch {
        issues.push(`${name} inaccessible`);
      }
    }
  }
  return issues;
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

async function main() {
  const checks = { Filesystem: filesystem, Security: security, Browser: () => browser(agent), Storage: storage };
  const rows = [];
  let skipped = 0;
  for (const [name, check] of Object.entries(checks)) {
    let result;
    try { result = await check(); } catch { result = 'unavailable'; }
    for (const state of Array.isArray(result) ? result : [result]) {
      if (state === 'ready') continue;
      if (state === 'skipped') {
        skipped++;
        continue;
      }
      const severity = /^(low |timeout|unavailable)/.test(state) ? 'warning' : 'error';
      rows.push(`${severity} ${name}: ${state}`);
    }
  }
  if (!rows.length) rows.push(skipped ? `neutral 0 issues (${skipped} skipped)` : 'ok 0 issues');
  console.log(rows.join('\n'));
}

main().catch(() => { process.exitCode = 1; });
