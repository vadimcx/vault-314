#!/usr/bin/env node
'use strict';

const crypto = require('node:crypto');
const fs = require('node:fs');
const net = require('node:net');
const path = require('node:path');

const AGENTS = [
  'claude', 'claude-agent-teams', 'openclaude', 'codex', 'antigravity', 'grok',
  'copilot', 'opencode2', 'opencode', 'mimo-code', 'minimax-code', 'ante', 'trae',
  'muse', 'dsh', 'reasonix', 'qoder', 'qoder-cn', 'zcode', 'pi', 'omp',
  'prime-agent', 'gemini', 'aider', 'goose', 'amp', 'kilo', 'kiro', 'crush', 'aug',
  'autohand', 'cline', 'codebuff', 'freebuff', 'command-code', 'continue', 'cursor',
  'droid', 'kimi', 'mistral-vibe', 'qwen-code', 'rovo', 'hermes', 'devin',
  'openclaw', 'codebuddy', 'jcode',
];
const MARKER_VERSION = 1;

function log(message) {
  console.error(`[orca-defaults] ${message}`);
}

function parseBoolean(name, fallback) {
  const value = (process.env[name] ?? fallback).trim().toLowerCase();
  if (value !== 'true' && value !== 'false') {
    throw new Error(`${name} expects true or false.`);
  }
  return value === 'true';
}

function parseConfiguration() {
  const defaultAgent = (process.env.ORCA_DEFAULT_AGENT || 'pi').trim();
  const enabledAgents = (process.env.ORCA_ENABLED_AGENTS || 'pi')
    .split(',').map(value => value.trim()).filter(Boolean);
  const knownAgents = new Set([...AGENTS, 'blank']);
  for (const agent of [defaultAgent, ...enabledAgents]) {
    if (!knownAgents.has(agent)) throw new Error('Unknown agent in ORCA_DEFAULT_AGENT or ORCA_ENABLED_AGENTS.');
  }
  if (defaultAgent !== 'blank' && !enabledAgents.includes(defaultAgent)) {
    throw new Error('ORCA_ENABLED_AGENTS must include ORCA_DEFAULT_AGENT.');
  }
  const surface = (process.env.ORCA_AGENT_SURFACE || 'chat').trim();
  if (!['chat', 'terminal'].includes(surface)) {
    throw new Error('ORCA_AGENT_SURFACE expects chat or terminal.');
  }
  let mcpServers;
  try {
    mcpServers = JSON.parse(process.env.ORCA_MCP_SERVERS_JSON || '[]');
  } catch {
    throw new Error('ORCA_MCP_SERVERS_JSON must be a JSON array.');
  }
  if (!Array.isArray(mcpServers)) throw new Error('ORCA_MCP_SERVERS_JSON must be a JSON array.');
  const names = new Set();
  for (const server of mcpServers) {
    if (!server || Array.isArray(server) || typeof server !== 'object' ||
        Object.keys(server).some(key => !['name', 'source'].includes(key)) ||
        typeof server.name !== 'string' || !/^[A-Za-z0-9_-]+$/.test(server.name) ||
        typeof server.source !== 'string' || !server.source.trim()) {
      throw new Error('Each MCP entry needs only a valid name and a nonempty source.');
    }
    if (names.has(server.name)) throw new Error('Duplicate name in ORCA_MCP_SERVERS_JSON.');
    names.add(server.name);
  }
  return {
    settings: {
      defaultTuiAgent: defaultAgent,
      disabledTuiAgents: AGENTS.filter(agent => !enabledAgents.includes(agent)),
      agentDefaultSurface: surface,
      agentStatusHooksEnabled: parseBoolean('ORCA_AGENT_STATUS_HOOKS', 'true'),
    },
    mcpServers,
    browserProfile: (process.env.ORCA_BROWSER_DEFAULT_PROFILE ?? 'default').trim(),
  };
}

function userDataPath() {
  return process.env.ORCA_USER_DATA_PATH || path.join(process.env.HOME || '/home/vault', 'orca', 'state');
}

function markerPath() {
  return path.join(path.dirname(userDataPath()), '.orca-defaults.json');
}

function readMarker() {
  const file = markerPath();
  try {
    if (!fs.lstatSync(file).isFile()) throw new Error('Defaults marker must be a regular file.');
    const content = fs.readFileSync(file, 'utf8');
    let value;
    try { value = JSON.parse(content); } catch { throw new Error('Invalid defaults marker.'); }
    if (value?.version !== MARKER_VERSION) throw new Error('Unsupported defaults marker.');
    return value;
  } catch (error) {
    if (error.code === 'ENOENT') return null;
    throw error;
  }
}

function writeMarker(value) {
  const file = markerPath();
  const temporary = `${file}.${crypto.randomUUID()}.tmp`;
  fs.writeFileSync(temporary, `${JSON.stringify(value)}\n`, { mode: 0o600, flag: 'wx' });
  try {
    fs.renameSync(temporary, file);
  } finally {
    fs.rmSync(temporary, { force: true });
  }
}

function prepareFreshProfile() {
  if (readMarker()) return;
  const dir = userDataPath();
  try {
    if (!fs.lstatSync(dir).isDirectory() || fs.readdirSync(dir).length) return;
  } catch (error) {
    if (error.code !== 'ENOENT') throw error;
  }
  // Before Orca starts we can tell an empty profile from one restored during an upgrade.
  fs.mkdirSync(path.dirname(dir), { recursive: true, mode: 0o700 });
  fs.writeFileSync(markerPath(), `${JSON.stringify({ version: MARKER_VERSION })}\n`,
    { mode: 0o600, flag: 'wx' });
}

function readMetadata() {
  const content = fs.readFileSync(path.join(userDataPath(), 'orca-runtime.json'), 'utf8');
  let value;
  try { value = JSON.parse(content); } catch { throw new Error('Invalid Orca runtime metadata.'); }
  if (!value?.authToken || !Array.isArray(value.transports)) throw new Error('Incomplete Orca runtime metadata.');
  return value;
}

function rpc(metadata, method, params, timeoutMs = 5000) {
  return new Promise((resolve, reject) => {
    const transport = metadata.transports.find(value => value.kind === 'unix');
    if (typeof transport?.endpoint !== 'string' || !path.isAbsolute(transport.endpoint) ||
        !fs.lstatSync(transport.endpoint).isSocket()) {
      return reject(new Error('No local Orca socket.'));
    }
    const id = crypto.randomUUID();
    const socket = net.createConnection(transport.endpoint);
    let buffer = '';
    let done = false;
    const timer = setTimeout(() => finish(new Error(`Timed out calling ${method}.`)), timeoutMs);
    function finish(error, result) {
      if (done) return;
      done = true;
      clearTimeout(timer);
      socket.destroy();
      if (error) reject(error); else resolve(result);
    }
    socket.setEncoding('utf8');
    socket.on('error', error => finish(error));
    socket.on('close', () => finish(new Error(`Orca closed the connection during ${method}.`)));
    socket.on('data', chunk => {
      buffer += chunk;
      if (buffer.length > 4 * 1024 * 1024) return finish(new Error('Orca response is too large.'));
      for (;;) {
        const end = buffer.indexOf('\n');
        if (end < 0) return;
        const line = buffer.slice(0, end);
        buffer = buffer.slice(end + 1);
        if (!line.trim()) continue;
        let response;
        try { response = JSON.parse(line); } catch { return finish(new Error('Invalid Orca response.')); }
        if (response._keepalive) continue;
        if (response.id !== id) return finish(new Error('Mismatched Orca response.'));
        if (response._meta?.runtimeId && response._meta.runtimeId !== metadata.runtimeId) {
          return finish(new Error('Orca restarted while applying defaults.'));
        }
        if (response.ok !== true) return finish(new Error(`${method} failed.`));
        return finish(null, response.result);
      }
    });
    socket.on('connect', () => {
      const request = { id, authToken: metadata.authToken, method };
      if (params !== undefined) request.params = params;
      socket.write(`${JSON.stringify(request)}\n`);
    });
  });
}

async function waitForMetadata() {
  const timeoutMs = Number(process.env.ORCA_DEFAULTS_WAIT_MS ?? 60000);
  if (!Number.isSafeInteger(timeoutMs) || timeoutMs < 1) {
    throw new Error('ORCA_DEFAULTS_WAIT_MS must be a positive integer.');
  }
  const deadline = Date.now() + timeoutMs;
  for (;;) {
    try {
      const metadata = readMetadata();
      await rpc(metadata, 'status.get');
      return metadata;
    } catch (error) {
      if (Date.now() >= deadline) throw error;
      await new Promise(resolve => setTimeout(resolve, 500));
    }
  }
}

function sameMembers(left, right) {
  return Array.isArray(left) && left.length === right.length && right.every(value => left.includes(value));
}

async function applySettings(metadata, config) {
  const current = (await rpc(metadata, 'settings.get')).settings;
  const patch = {};
  for (const [key, value] of Object.entries(config.settings)) {
    const unchanged = key === 'disabledTuiAgents'
      ? sameMembers(current[key], value)
      : current[key] === value;
    if (!unchanged) patch[key] = value;
  }
  if (Object.keys(patch).length) await rpc(metadata, 'settings.update', patch);
}

async function addMcpServers(metadata, servers) {
  if (!servers.length) return;
  const existing = (await rpc(metadata, 'mcpServers.list', {})).servers;
  const names = new Set(existing.map(entry => entry.server?.name ?? entry.name));
  for (const server of servers) {
    if (!names.has(server.name)) await rpc(metadata, 'mcpServers.add', server, 15000);
  }
}

async function applyBrowserProfile(metadata, label, force) {
  const { profiles, defaultProfileId } = await rpc(metadata, 'browser.profileList');
  if (!force && defaultProfileId && defaultProfileId !== 'default') return;
  const profile = label === 'default' ? { id: 'default' }
    : profiles.find(value => value.id === label || value.label === label)
      ?? (await rpc(metadata, 'browser.profileCreate', { label, scope: 'isolated' })).profile;
  if (!profile?.id) throw new Error('Orca did not return a browser profile id.');
  if (profile.id !== defaultProfileId) {
    await rpc(metadata, 'browser.profileSetDefault', { profileId: profile.id });
  }
}

async function main() {
  if (process.argv.includes('--help')) {
    console.log('Usage: orca-defaults [--force]\nApply configured Orca defaults once; --force reapplies them.');
    return;
  }
  if (process.argv.includes('--prepare')) return prepareFreshProfile();
  const force = process.argv.includes('--force');
  const marker = readMarker();
  if (!marker && !force) return; // An existing profile without a marker is not managed.
  const state = marker ?? { version: MARKER_VERSION };
  const config = parseConfiguration();
  if (!force && state.settingsDone && state.mcpDone &&
      (state.browserDone || !config.browserProfile)) return;

  const metadata = await waitForMetadata();
  if (force || !state.settingsDone) {
    await applySettings(metadata, config);
    state.settingsDone = true;
    writeMarker(state);
    log('Agent defaults applied.');
  }
  if (force || !state.mcpDone) {
    await addMcpServers(metadata, config.mcpServers);
    state.mcpDone = true;
    writeMarker(state);
  }
  if (force || !state.browserDone) {
    if (config.browserProfile) {
      if (force) {
        // Retry an explicit override only for the same profile, even after a restart.
        delete state.browserDone;
        state.forcedBrowserProfile = config.browserProfile;
        writeMarker(state);
      }
      try {
        const override = state.forcedBrowserProfile === config.browserProfile;
        await applyBrowserProfile(metadata, config.browserProfile, override);
      } catch {
        log('Browser profile deferred; check server browser availability.');
        return;
      }
    }
    delete state.forcedBrowserProfile;
    state.browserDone = true;
    writeMarker(state);
  }
}

main().catch(error => {
  log(error.message);
  process.exitCode = 1;
});
