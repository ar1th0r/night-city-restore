'use strict';

const fs = require('node:fs');
const path = require('node:path');
const crypto = require('node:crypto');
const {execFileSync} = require('node:child_process');
const {createController, terminal} = require('./core');

function safePath(file) {
  const full = path.resolve(file);
  let parent = full;
  while (true) {
    if (fs.existsSync(parent) && fs.lstatSync(parent).isSymbolicLink()) throw new Error('Reparse path refused.');
    const next = path.dirname(parent);
    if (next === parent) break;
    parent = next;
  }
  if (fs.existsSync(full) && fs.realpathSync(full).toLowerCase() !== full.toLowerCase()) throw new Error('Aliased path refused.');
  return full;
}

function read(file) {
  safePath(file);
  const info = fs.lstatSync(file);
  if (!info.isFile() || info.size > 32768) throw new Error('Invalid protocol file.');
  return JSON.parse(fs.readFileSync(file, 'utf8'));
}

function privateRoot(root) {
  safePath(root);
  // Verify the exact protected current-user-only ACL created by Python. No ACL changes here.
  const script = "$ErrorActionPreference='Stop'; $a=[IO.Directory]::GetAccessControl($env:NCR_DEPLOY_ACL_ROOT); "
    + "$sid=[Security.Principal.WindowsIdentity]::GetCurrent().User.Value; "
    + "$owner=$a.GetOwner([Security.Principal.SecurityIdentifier]).Value; "
    + "$r=@($a.GetAccessRules($true,$true,[Security.Principal.SecurityIdentifier])); "
    + "if(!$a.AreAccessRulesProtected -or $owner -ne $sid -or $r.Count -ne 1 "
    + "-or $r[0].IdentityReference.Value -ne $sid -or $r[0].AccessControlType -ne 'Allow') {exit 1}";
  const system = process.env.SystemRoot || 'C:\\Windows';
  execFileSync(path.join(system, 'System32/WindowsPowerShell/v1.0/powershell.exe'),
    ['-NoProfile', '-NonInteractive', '-EncodedCommand', Buffer.from(script, 'utf16le').toString('base64')],
    {env: {...process.env, NCR_DEPLOY_ACL_ROOT: root}, windowsHide: true, stdio: 'ignore', timeout: 10000});
}

function main(context) {
  context.requireVersion('2.12.0');
  context.once(() => {
    const api = context.api;
    const vortex = require('@nexusmods/vortex-api');
    const root = path.join(process.env.LOCALAPPDATA, 'NightCityRestore/vortex-deploy');
    const hostInstance = crypto.randomBytes(16).toString('hex');
    let trustedIdentity;
    let lastWarning;
    let lastEncoded;
    const writes = new Map();
    function operation(request) { return safePath(path.join(root, request.id)); }
    function write(request, value) {
      const encoded = JSON.stringify(value);
      if (lastEncoded?.id === request.id && lastEncoded.text === encoded) return;
      lastEncoded = {id: request.id, text: encoded};
      const target = path.join(operation(request), 'result.json');
      const temporary = target + '.' + crypto.randomBytes(8).toString('hex') + '.tmp';
      const task = (writes.get(request.id) || Promise.resolve()).then(async () => {
        try {
          await fs.promises.writeFile(temporary, encoded, {flag: 'wx'});
          for (let attempt = 0; ; attempt++) {
            try { await fs.promises.rename(temporary, target); break; }
            catch (error) {
              if (!['EPERM', 'EACCES', 'EBUSY'].includes(error.code) || attempt >= 19) throw error;
              await new Promise(resolve => setTimeout(resolve, 25));
            }
          }
        } finally { if (fs.existsSync(temporary)) await fs.promises.unlink(temporary); }
      }).catch(() => {
        // A missing result remains an uncertain operation at the CLI, never a successful deploy.
        lastEncoded = undefined;
        api.log?.('warn', 'NCR could not publish its deployment result. Inspect the coordination records.');
      }).finally(() => { if (writes.get(request.id) === task) writes.delete(request.id); });
      writes.set(request.id, task);
    }
    const controller = createController(api, {
      roots: state => ({data: safePath(api.getPath('userData')),
        game: safePath(state.settings.gameMode.discovered.cyberpunk2077.path),
        staging: safePath(vortex.selectors.installPathForGame(state, 'cyberpunk2077'))}),
      update: write,
      claim: request => {
        try { fs.writeFileSync(path.join(operation(request), 'claim.json'), JSON.stringify({hostPid: process.pid, hostInstance}), {flag: 'wx'}); return true; }
        catch (error) { if (error.code === 'EEXIST') return false; throw error; }
      },
    });
    function inspect() {
      try {
        if (!fs.existsSync(root)) return;
        const info = fs.lstatSync(root);
        const identity = `${info.dev}:${info.ino}:${info.birthtimeMs}`;
        if (trustedIdentity !== identity) { privateRoot(root); trustedIdentity = identity; }
        const pointer = read(path.join(root, 'current.json'));
        if (pointer.schema !== 1 || !/^[a-f0-9]{32}$/.test(pointer.id)) return;
        const dir = safePath(path.join(root, pointer.id));
        const request = read(path.join(dir, 'request.json'));
        if (request.id !== pointer.id) return;
        const output = path.join(dir, 'result.json');
        if (fs.existsSync(output) && terminal.has(read(output).state)) return;
        if (request.data?.toLowerCase() !== path.resolve(api.getPath('userData')).toLowerCase()) return;
        const claimed = path.join(dir, 'claim.json');
        if (fs.existsSync(claimed) && read(claimed).hostInstance !== hostInstance) {
          write(request, {schema: 1, id: request.id, token: request.token, profileId: request.profileId,
            state: 'unknown', started: true, message: 'A prior Vortex host claimed this operation. Inspect file effects; no replay.'});
          return;
        }
        const optional = name => fs.existsSync(path.join(dir, name)) ? read(path.join(dir, name)) : undefined;
        controller.step(request, optional('commit.json'), optional('permit.json'), !!optional('cancel.json'));
      } catch (error) {
        if (error.code !== 'ENOENT' && lastWarning !== error.message) {
          lastWarning = error.message;
          api.log?.('warn', 'NCR deployment request refused', {message: error.message});
        }
      }
    }
    const timer = setInterval(inspect, 250);
    timer.unref?.();
    const stop = () => clearInterval(timer);
    process.once('exit', stop);
    if (typeof window !== 'undefined') window.addEventListener('beforeunload', stop, {once: true});
    inspect();
  });
  return true;
}

module.exports = {default: main};
