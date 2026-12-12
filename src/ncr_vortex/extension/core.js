'use strict';

const crypto = require('node:crypto');

const GAME = 'cyberpunk2077';
const terminal = new Set(['succeeded', 'failed', 'cancelled', 'unknown']);
const exactId = value => typeof value === 'string' && value.length > 0 && value.length <= 256
  && !value.includes('###') && !/[\x00-\x1f]/.test(value);

function validate(request, now) {
  if (!request || request.schema !== 1 || !/^[a-f0-9]{32}$/.test(request.id)
      || !/^[a-f0-9]{64}$/.test(request.token) || !exactId(request.profileId)
      || typeof request.data !== 'string' || !Number.isSafeInteger(request.expires)
      || request.expires <= now || request.expires > now + 601000
      || !Array.isArray(request.expected) || request.expected.length > 20000) throw new Error('Invalid or expired request.');
  const seen = new Set();
  for (const change of request.expected) {
    if (!exactId(change.id) || typeof change.enabled !== 'boolean' || seen.has(change.id)) throw new Error('Invalid expected flags.');
    seen.add(change.id);
  }
}

function createController(api, options) {
  let active;
  const claimed = new Set();
  const now = options.now || Date.now;
  const host = crypto.randomBytes(16).toString('hex');
  function snapshot(request) {
    const state = api.getState();
    if (state.app?.appVersion !== '2.12.0') throw new Error('Unsupported Vortex version.');
    const profile = state.persistent?.profiles?.[request.profileId];
    if (!profile || profile.gameId !== GAME) throw new Error('Unknown Cyberpunk profile.');
    if (state.settings?.profiles?.activeProfileId !== request.profileId
        || (state.settings.profiles.nextProfileId != null && state.settings.profiles.nextProfileId !== request.profileId)) {
      throw new Error('Select this profile in Vortex first; NCR does not switch profiles automatically.');
    }
    for (const change of request.expected) {
      const actual = profile.modState?.[change.id]?.enabled === true;
      if (actual !== change.enabled) throw new Error('Profile flags changed before deployment.');
    }
    const roots = options.roots(state);
    if (roots.data.toLowerCase() !== request.data.toLowerCase()) throw new Error('Vortex user-data directory does not match the request.');
    const busy = Object.values(state.session?.base?.activity || {}).some(value => Array.isArray(value) && value.length > 0);
    const digest = crypto.createHash('sha256').update(JSON.stringify({profile,
      mods: state.persistent.mods?.[GAME], roots, settings: state.settings.mods})).digest('hex');
    return {state, roots, busy, digest};
  }
  function update(request, value) {
    options.update(request, {schema: 1, id: request.id, token: request.token,
      profileId: request.profileId, host, ...value});
  }
  function step(request, commit, permit, cancelled = false) {
    if (active?.started || claimed.has(request.id)) return;
    try {
      validate(request, now());
      if (cancelled || !permit || permit.id !== request.id || permit.token !== request.token
          || permit.until < now() || permit.until > now() + 4000) return;
      const view = snapshot(request);
      if (view.busy) {
        update(request, {state: 'waiting', started: false, message: 'Waiting for Vortex activities to finish.'});
        return;
      }
      if (!commit) {
        active = {id: request.id, started: false};
        update(request, {state: 'ready', started: false, data: request.data, game: view.roots.game,
          staging: view.roots.staging, digest: view.digest});
        return;
      }
      if (commit.id !== request.id || commit.token !== request.token || commit.host !== host || commit.digest !== view.digest) {
        throw new Error('Deployment session or profile changed; request was not executed.');
      }
      if (!options.claim(request)) {
        claimed.add(request.id);
        update(request, {state: 'unknown', started: true, message: 'A prior host claimed this request; deployment will not be replayed.'});
        active = undefined;
        return;
      }
      claimed.add(request.id);
      active = {id: request.id, started: true};
      update(request, {state: 'running', started: true, message: 'Vortex is deploying the entire selected profile.'});
      let completed = false;
      const finish = error => {
        if (completed) return;
        completed = true;
        try {
          if (error) throw error;
          const final = snapshot(request);
          if (final.state.persistent.deployment?.needToDeploy?.[GAME] !== false) throw new Error('Vortex still reports pending deployment.');
          update(request, {state: 'succeeded', started: true, message: 'Vortex deployment completed.'});
        } catch (failure) {
          update(request, {state: 'failed', started: true, message: String(failure.message || failure).slice(0, 1000)});
        } finally { active = undefined; }
      };
      try {
        // Vortex 2.12 handler takes callback first. Use the native manual-apply path.
        if (!api.events.emit('deploy-mods', finish, request.profileId, undefined, {manual: true})) {
          finish(new Error('Vortex deployment handler is unavailable.'));
        }
      } catch (failure) { finish(failure); }
    } catch (failure) {
      update(request, {state: 'failed', started: false, message: String(failure.message || failure).slice(0, 1000)});
      active = undefined;
    }
  }
  return {step};
}

module.exports = {createController, validate, terminal};
