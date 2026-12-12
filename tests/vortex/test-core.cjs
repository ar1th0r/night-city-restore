'use strict';

const test = require('node:test');
const assert = require('node:assert/strict');
const {createController} = require('../../src/ncr_vortex/extension/core');

function fixture() {
  let time = 100000;
  const request = {schema: 1, id: 'a'.repeat(32), token: 'b'.repeat(64), profileId: 'test',
    data: 'C:\\SyntheticVortex', expires: time + 30000, expected: [{id: 'alpha', enabled: true}]};
  const state = {app: {appVersion: '2.12.0'}, settings: {profiles: {activeProfileId: 'test'}, mods: {}},
    persistent: {profiles: {test: {gameId: 'cyberpunk2077', modState: {alpha: {enabled: true}}}},
      mods: {cyberpunk2077: {alpha: {state: 'installed'}}}, deployment: {needToDeploy: {cyberpunk2077: true}}},
    session: {base: {activity: {}}}};
  let latest, callback, emits = 0, claims = 0;
  const api = {getState: () => state, events: {emit: (event, cb, profile, progress, options) => {
    assert.equal(event, 'deploy-mods'); assert.equal(profile, 'test'); assert.equal(options.manual, true);
    callback = cb; emits++; return true;
  }}};
  const settings = {now: () => time, roots: () => ({data: request.data, game: 'C:\\FakeGame', staging: 'C:\\FakeStage'}),
    update: (_, value) => latest = value, claim: () => {claims++; return true;}};
  const controller = createController(api, settings);
  function step(commit, permit = {id: request.id, token: request.token, until: time + 3000}, cancel = false) {
    controller.step(request, commit, permit, cancel);
  }
  function ready() {step(); return {id: request.id, token: request.token, host: latest.host, digest: latest.digest};}
  return {request, state, settings, step, ready, latest: () => latest, emits: () => emits, claims: () => claims,
    advance: ms => time += ms, callback: error => callback(error)};
}

test('requires fresh permit and commit; callback confirms complete profile deployment once', () => {
  const f = fixture(); f.step(undefined, undefined, true); assert.equal(f.emits(), 0);
  const commit = f.ready(); assert.equal(f.latest().state, 'ready'); assert.equal(f.emits(), 0);
  f.step(commit); f.step(commit); assert.equal(f.emits(), 1); assert.equal(f.claims(), 1);
  assert.equal(f.latest().state, 'running');
  f.state.persistent.deployment.needToDeploy.cyberpunk2077 = false;
  f.callback(null); assert.equal(f.latest().state, 'succeeded');
  f.callback(new Error('late duplicate')); assert.equal(f.latest().state, 'succeeded');
  f.step(commit); assert.equal(f.emits(), 1); assert.equal(f.latest().state, 'succeeded');
});

test('missing, expired and wrong-token permits never deploy', () => {
  for (const permit of [null, {until: 1}, {id: 'a'.repeat(32), token: 'c'.repeat(64), until: 102000}]) {
    const f = fixture(); const commit = f.ready(); f.step(commit, permit); assert.equal(f.emits(), 0);
  }
});

test('busy activities wait without claiming and finish after idle', () => {
  const f = fixture(); f.state.session.base.activity.mods = ['deployment']; f.step();
  assert.equal(f.latest().state, 'waiting'); assert.equal(f.claims(), 0);
  f.state.session.base.activity.mods = []; const commit = f.ready(); f.step(commit); assert.equal(f.emits(), 1);
});

test('wrong profile, pending switch, version, expected flags and session are rejected', () => {
  for (const change of [f => f.state.settings.profiles.activeProfileId = 'other',
                       f => f.state.settings.profiles.nextProfileId = 'other',
                       f => f.state.app.appVersion = '2.13.0',
                       f => f.state.persistent.profiles.test.modState.alpha.enabled = false]) {
    const f = fixture(); change(f); f.step(); assert.equal(f.latest().state, 'failed'); assert.equal(f.emits(), 0);
  }
  const f = fixture(); const commit = f.ready(); commit.host = 'c'.repeat(32); f.step(commit);
  assert.equal(f.latest().state, 'failed'); assert.equal(f.emits(), 0);
});

test('profile drift between readiness and commit fails before deployment', () => {
  const f = fixture(); const commit = f.ready(); f.state.persistent.profiles.test.name = 'changed'; f.step(commit);
  assert.equal(f.latest().state, 'failed'); assert.equal(f.claims(), 0);
});

test('persistent claim prevents replay after host restart', () => {
  const f = fixture(); f.settings.claim = () => false; const commit = f.ready(); f.step(commit);
  assert.equal(f.latest().state, 'unknown'); assert.equal(f.emits(), 0);
});

test('native errors or a pending deployment flag cannot become success', () => {
  for (const error of [new Error('deployment failed'), null]) {
    const f = fixture(); f.step(f.ready()); f.callback(error); assert.equal(f.latest().state, 'failed');
  }
});

test('expired requests and malformed IDs or duplicate expected flags are rejected', () => {
  for (const change of [f => f.advance(40000), f => f.request.profileId = 'bad###id',
                       f => f.request.expected.push({id: 'alpha', enabled: false})]) {
    const f = fixture(); change(f); f.step(); assert.equal(f.latest().state, 'failed'); assert.equal(f.emits(), 0);
  }
});
