// Loaded only in the launcher's temporary test copy. No network or host mounts.
const fs = require('node:fs');
const home = process.env.HOME;
const options = JSON.parse(fs.readFileSync(home + '/checks.json', 'utf8'));
const volumes = [home + '/.pi/agent', home + '/tools'];
const mounts = [...volumes, process.cwd(), '/exchange', '/readonly'];
const read = fs.readFileSync;
fs.readFileSync = (path, ...args) => {
  if (path === '/proc/self/mountinfo') {
    return mounts.filter(dir => dir !== options.missing).map(dir => {
      const ro = dir === '/readonly' ? !options.writable : dir === options.readonly;
      return `1 2 3:4 / ${dir} ${ro ? 'ro' : 'rw'},relatime - ext4 disk rw`;
    }).join('\n');
  }
  if (path === '/proc/self/status') {
    return `CapEff: 0000\nCapBnd: 0000\nNoNewPrivs: 1\nSeccomp: ${options.seccomp ?? 2}`;
  }
  return read(path, ...args);
};
process.getuid = () => 1000;
const stat = fs.statSync;
const access = fs.accessSync;
fs.statSync = path => mounts.includes(path) ? { isDirectory: () => true } : stat(path);
fs.accessSync = (path, mode) => {
  if (!mounts.includes(path)) access(path, mode);
};
fs.statfsSync = path => ({ bsize: 1024 ** 2, bavail: path === volumes[1] ? options.free ?? 1024 : 2048 });
global.fetch = async (url, request) => {
  fs.appendFileSync(home + '/network-calls', `${request.method} ${url}\n`);
  if (options.offline) throw new Error('private', { cause: { code: 'ENETUNREACH' } });
  if (options.timeout) throw new DOMException('private', 'TimeoutError');
  return { ok: !options.fallback || url.includes('pypi.org') };
};
