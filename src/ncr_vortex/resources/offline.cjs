'use strict';

// This helper never launches Vortex. Native storage is opened only at explicit caller paths.
const fs = require('node:fs');
const path = require('node:path');
const crypto = require('node:crypto');
const { createRequire } = require('node:module');
const readline = require('node:readline');
const GAME = 'cyberpunk2077';
const SEP = '###';
const MAX_BYTES = 256 * 1024 * 1024;

function insist(ok) { if (!ok) throw new Error('Invalid or unsupported Vortex data'); }
function object(v) { return v !== null && typeof v === 'object' && !Array.isArray(v); }
function text(v) { insist(typeof v === 'string' && v.length > 0 && v.length <= 4096 && !/[\x00-\x1f]/.test(v)); return v; }
function id(v) {
  insist(typeof v === 'string' && v.length > 0 && v.length <= 4096
    && !v.includes(SEP) && !/[\x00-\x1f]/.test(v)
    && !['__proto__', 'prototype', 'constructor'].includes(v));
  return v;
}
function parse(value) {
  // Persisted values are JSON, not loosely typed fallback strings.
  return JSON.parse(value);
}
function insert(root, parts, value) {
  let node = root;
  for (const part of parts.slice(0, -1)) {
    id(part);
    if (!Object.hasOwn(node, part)) node[part] = Object.create(null);
    insist(object(node[part]));
    node = node[part];
  }
  const last = id(parts.at(-1));
  insist(!Object.hasOwn(node, last));
  Object.defineProperty(node, last, { value, writable: true, enumerable: true, configurable: true });
}
function stateOf(rows) {
  const state = Object.create(null);
  const roots = ['persistent###profiles', 'persistent###mods###' + GAME,
    'persistent###deployment', 'persistent###loadOrder###' + GAME, 'settings###profiles',
    'settings###mods###installPath', 'settings###gameMode###discovered###' + GAME];
  for (const [key, raw] of rows) {
    if (roots.some(prefix => key === prefix || key.startsWith(prefix + SEP))) {
      insert(state, key.split(SEP), parse(raw));
    }
  }
  return state;
}
function hashRows(rows) {
  const hash = crypto.createHash('sha256');
  for (const [key, value] of [...rows].sort(([a], [b]) => a < b ? -1 : a > b ? 1 : 0)) {
    for (const item of [key, value]) {
      const bytes = Buffer.from(item);
      const size = Buffer.alloc(4); size.writeUInt32BE(bytes.length);
      hash.update(size); hash.update(bytes);
    }
  }
  return hash.digest('hex');
}
async function readRows(db) {
  const rows = new Map(); let bytes = 0;
  const decoder = new TextDecoder('utf-8', { fatal: true });
  for await (const [keyBytes, valueBytes] of db.iterator({ fillCache: false, keyEncoding: 'buffer', valueEncoding: 'buffer' })) {
    bytes += keyBytes.length + valueBytes.length;
    insist(rows.size < 200000 && bytes <= MAX_BYTES);
    const key = decoder.decode(keyBytes), value = decoder.decode(valueBytes);
    insist(!rows.has(key));
    rows.set(key, value);
  }
  return rows;
}
function projection(rows) {
  const state = stateOf(rows);
  const profiles = state.persistent?.profiles;
  const registry = state.persistent?.mods?.[GAME] ?? Object.create(null);
  insist(object(profiles) && object(registry));
  const output = []; let totalRows = 0;
  for (const [profileId, p] of Object.entries(profiles)) {
    if (p.gameId !== GAME) continue;
    id(profileId); insist(p.id === profileId && !p.pendingRemove); text(p.name);
    const flags = p.modState ?? Object.create(null);
    insist(object(flags));
    const ids = [...new Set([...Object.keys(registry), ...Object.keys(flags)])].sort();
    totalRows += ids.length;
    insist(output.length < 256 && ids.length <= 10000 && totalRows <= 20000);
    const mods = ids.map(modId => {
      id(modId);
      const mod = Object.hasOwn(registry, modId) ? registry[modId] : undefined;
      const entry = Object.hasOwn(flags, modId) ? flags[modId] : undefined;
      const hasMod = Object.hasOwn(registry, modId), hasEntry = Object.hasOwn(flags, modId);
      insist(!hasMod || object(mod) && mod.id === modId && typeof mod.state === 'string');
      insist(!hasEntry || object(entry) && typeof entry.enabled === 'boolean');
      if (hasEntry) for (const field of ['enabledTime', 'disabledTime']) {
        insist(!Object.hasOwn(entry, field) || Number.isSafeInteger(entry[field]) && entry[field] >= 0);
      }
      const row = { id: modId, managerRecord: hasMod, entryPresent: hasEntry,
        enabled: hasEntry ? entry.enabled : null };
      if (mod) {
        row.installationState = text(mod.state);
        // Incomplete installs are not eligible for synchronized capture or writes.
        row.installationPath = mod.installationPath ?? null;
        const attrs = mod.attributes ?? {};
        insist(object(attrs));
        if (attrs.name !== undefined || attrs.modName !== undefined) row.name = text(attrs.name ?? attrs.modName);
        if (attrs.version !== undefined) row.version = text(attrs.version);
      }
      return row;
    });
    insist(mods.length <= 10000);
    output.push({ id: profileId, name: p.name, active: state.settings?.profiles?.activeProfileId === profileId, mods });
  }
  const need = state.persistent?.deployment?.needToDeploy?.[GAME] ?? null;
  insist(need === null || typeof need === 'boolean');
  return { profiles: output.sort((a, b) => a.id.localeCompare(b.id)),
    activeProfileId: state.settings?.profiles?.activeProfileId ?? null,
    nextProfileId: state.settings?.profiles?.nextProfileId ?? null,
    gamePath: state.settings?.gameMode?.discovered?.[GAME]?.path ?? null,
    stagingPattern: state.settings?.mods?.installPath?.[GAME] ?? null,
    needToDeploy: need, logicalDigest: hashRows(rows) };
}
function registration(mod) {
  // Deliberate export allowlist: no account data, URLs, download ids or unknown attributes.
  const attributes = Object.fromEntries(Object.entries(mod.attributes ?? {}).filter(([key]) => [
    'name','modName','version','modVersion','author','source','fileName','fileSize','fileMD5',
    'logicalFileName','additionalLogicalFileNames','customFileName','downloadGame','game','fileType',
    'modId','fileId','category','installTime','installedAsDependency','referenceTag','referenceTags',
    'installerChoices','patches','fileList','scriptExtender','is4GBPatcher','isPrimary','modSize',
  ].includes(key)));
  const rules = (mod.rules ?? []).map(rule => {
    insist(object(rule) && object(rule.reference));
    const ref = Object.fromEntries(Object.entries(rule.reference).filter(([key]) => [
      'id','idHint','md5Hint','tag','repo','fileMD5','fileExpression','logicalFileName','versionMatch','gameId',
    ].includes(key)));
    const result = {type: rule.type, reference: ref, ...Object.fromEntries(Object.entries(rule).filter(([key]) =>
      ['ignored','installerChoices','fileList','patches','phase'].includes(key)))};
    for (const key of ['patches','phase']) if (result[key] === undefined && rule.extra?.[key] !== undefined) result[key] = rule.extra[key];
    return result;
  });
  return {id: mod.id, state: mod.state, type: mod.type ?? '', installationPath: mod.installationPath,
    attributes, rules, fileOverrides: mod.fileOverrides ?? [], enabledINITweaks: mod.enabledINITweaks ?? []};
}
function putAt(rows, parts, value) {
  // Existing blob rows must be updated in place; never add overlapping leaf rows.
  for (let count = 1; count <= parts.length; count++) {
    const key = parts.slice(0, count).join(SEP);
    if (!rows.has(key)) continue;
    if (count === parts.length) { rows.set(key, JSON.stringify(value)); return; }
    const base = parse(rows.get(key)); insist(object(base));
    let node = base;
    for (const part of parts.slice(count, -1)) {
      id(part);
      if (!Object.hasOwn(node, part)) Object.defineProperty(node, part,
        { value: Object.create(null), writable: true, enumerable: true });
      insist(object(node[part])); node = node[part];
    }
    Object.defineProperty(node, id(parts.at(-1)), { value, writable: true, enumerable: true, configurable: true });
    rows.set(key, JSON.stringify(base)); return;
  }
  const key = parts.join(SEP);
  insist(![...rows.keys()].some(k => k.startsWith(key + SEP)));
  rows.set(key, JSON.stringify(value));
}
function planChanges(rows, profileId, changes, now) {
  id(profileId); insist(Array.isArray(changes) && changes.length > 0 && changes.length <= 10000);
  insist(Number.isSafeInteger(now) && now >= 0);
  const view = projection(rows);
  const profile = view.profiles.find(p => p.id === profileId); insist(profile);
  const next = new Map(rows); const seen = new Set(); let changed = 0;
  for (const change of changes) {
    insist(object(change) && Object.keys(change).sort().join(',') === 'enabled,id');
    id(change.id); insist(!seen.has(change.id) && typeof change.enabled === 'boolean'); seen.add(change.id);
    const mod = profile.mods.find(m => m.id === change.id);
    insist(mod?.managerRecord && mod.installationState === 'installed' && typeof mod.installationPath === 'string');
    if ((mod.enabled ?? false) === change.enabled) continue;
    const prefix = ['persistent', 'profiles', profileId, 'modState', change.id];
    putAt(next, [...prefix, 'enabled'], change.enabled);
    putAt(next, [...prefix, change.enabled ? 'enabledTime' : 'disabledTime'], now);
    changed++;
  }
  if (changed) putAt(next, ['persistent', 'deployment', 'needToDeploy', GAME], true);
  return { next, changed, expectedDigest: hashRows(next) };
}

const selections = [
  ['settings', 'profiles', 'activeProfileId'],
  ['settings', 'profiles', 'nextProfileId'],
  ['settings', 'profiles', 'lastActiveProfile', GAME],
  ['persistent', 'deployment', 'needToDeploy', GAME],
];
function at(state, parts) {
  let node = state;
  for (const part of parts) {
    if (!object(node) || !Object.hasOwn(node, part)) return {present: false};
    node = node[part];
  }
  return {present: true, value: node};
}
function canonical(value) {
  if (Array.isArray(value)) return value.map(canonical);
  if (object(value)) return Object.fromEntries(Object.keys(value).sort().map(k => [k, canonical(value[k])]));
  return value;
}
function same(a, b) { return JSON.stringify(canonical(a)) === JSON.stringify(canonical(b)); }
function managedAssert(ok, code) {
  if (!ok) { const error = new Error('Managed precondition failed'); error.managedCode = code; throw error; }
}
function deleteAt(rows, parts) {
  for (let count = 1; count <= parts.length; count++) {
    const key = parts.slice(0, count).join(SEP);
    if (!rows.has(key)) continue;
    if (count === parts.length) { rows.delete(key); return; }
    const base = parse(rows.get(key)); let node = base;
    for (const part of parts.slice(count, -1)) {
      if (!object(node) || !Object.hasOwn(node, part)) return;
      node = node[part];
    }
    insist(object(node)); delete node[parts.at(-1)];
    rows.set(key, JSON.stringify(base)); return;
  }
  const prefix = parts.join(SEP) + SEP;
  for (const key of rows.keys()) if (key.startsWith(prefix)) rows.delete(key);
}
function profileParts(profile) { return ['persistent', 'profiles', profile.id]; }
function putTree(rows, parts, value) {
  // Match Vortex's persistence diff: plain objects become primitive leaves;
  // empty features/modState have no rows. Do not introduce a profile blob
  // that would overlap later native leaf updates.
  if (object(value)) {
    for (const [key, child] of Object.entries(value)) putTree(rows, [...parts, key], child);
  } else putAt(rows, parts, value);
}
function normalizedProfile(value) {
  if (!object(value)) return value;
  return {...value, features: value.features === undefined ? {} : value.features,
    modState: value.modState === undefined ? {} : value.modState};
}
function selectionAfter(profile) { return selections.map((_, i) => ({present: true, value: i === 3 ? true : profile.id})); }
function validateManaged(plan) {
  insist(object(plan) && [1,2].includes(plan.schema) && object(plan.profile) && Array.isArray(plan.before)
    && plan.before.length === selections.length && Array.isArray(plan.prune));
  const p = plan.profile;
  insist(Object.keys(p).sort().join(',') === 'features,gameId,id,lastActivated,modState,name');
  insist(/^[a-f0-9]{32}$/.test(p.id) && p.gameId === GAME && /^state-[a-zA-Z0-9._-]+(?<![.])$/.test(p.name)
    && p.name.length <= 256 && Number.isSafeInteger(p.lastActivated) && p.lastActivated >= 0
    && object(p.features) && Object.keys(p.features).length === 0 && object(p.modState)
    && Object.keys(p.modState).length <= 10000);
  for (const [key, row] of Object.entries(p.modState)) {
    id(key); insist(object(row) && typeof row.enabled === 'boolean');
    const timeKey = row.enabled ? 'enabledTime' : 'disabledTime';
    insist(Object.keys(row).sort().join(',') === ['enabled', timeKey].sort().join(',') && row[timeKey] === p.lastActivated);
  }
  plan.before.forEach((v, i) => {
    insist(object(v) && typeof v.present === 'boolean' && same(Object.keys(v).sort(), v.present ? ['present','value'] : ['present']));
    if (v.present) insist(i === 3 ? v.value === null || typeof v.value === 'boolean' : v.value === null || typeof v.value === 'string');
  });
  const allowed = new Set(selections.flatMap(parts => parts.slice(0, -1).map((_, i) => parts.slice(0, i + 1).join(SEP))));
  insist(plan.prune.length <= allowed.size && plan.prune.every(p => Array.isArray(p) && allowed.has(p.join(SEP))));
  if (plan.schema === 1) insist(!Object.hasOwn(plan, 'registrations'));
  if (plan.schema === 2) {
    insist(Array.isArray(plan.registrations) && plan.registrations.length <= 10000);
    const seen = new Set();
    for (const mod of plan.registrations) {
      insist(object(mod) && !seen.has(id(mod.id)) && mod.state === 'installed'
        && typeof mod.installationPath === 'string' && typeof mod.type === 'string');
      insist(same(registration(mod), mod)); seen.add(mod.id);
    }
  }
}
function managedState(rows, plan) {
  validateManaged(plan);
  const state = stateOf(rows), existing = at(state, profileParts(plan.profile));
  const registrations = plan.registrations ?? [];
  const before = !existing.present && selections.every((p, i) => same(at(state, p), plan.before[i]))
    && registrations.every(mod => !at(state,['persistent','mods',GAME,mod.id]).present);
  const after = existing.present && same(normalizedProfile(existing.value), plan.profile)
    && selections.every((p, i) => same(at(state, p), selectionAfter(plan.profile)[i]))
    && registrations.every(mod => same(at(state,['persistent','mods',GAME,mod.id]),{present:true,value:mod}));
  return before ? 'before' : after ? 'after' : 'conflict';
}
function managedEdit(rows, plan, inverse = false) {
  const status = managedState(rows, plan);
  managedAssert(status !== 'conflict', 'owned-metadata-changed');
  const next = new Map(rows);
  if (inverse && status === 'after') {
    deleteAt(next, profileParts(plan.profile));
    for (const mod of plan.registrations ?? []) deleteAt(next,['persistent','mods',GAME,mod.id]);
    selections.forEach((p, i) => {
      if (plan.before[i].present) putAt(next, p, plan.before[i].value); else deleteAt(next, p);
    });
    for (const p of [...plan.prune].sort((a,b) => b.length-a.length)) {
      const current = at(stateOf(next), p);
      if (current.present && object(current.value) && Object.keys(current.value).length === 0) deleteAt(next, p);
    }
  } else if (!inverse && status === 'before') {
    for (const mod of plan.registrations ?? []) putSavedTree(next,['persistent','mods',GAME,mod.id],mod);
    putTree(next, profileParts(plan.profile), plan.profile);
    selections.forEach((p,i) => putAt(next, p, selectionAfter(plan.profile)[i].value));
  }
  return {next, changed: (inverse ? status === 'after' : status === 'before') ? 1 : 0,
    beforeDigest: hashRows(rows), expectedDigest: hashRows(next)};
}
function availableProfileName(profiles, base) {
  insist(typeof base === 'string' && /^state-[a-zA-Z0-9._-]+(?<![.])$/.test(base) && base.length <= 256);
  const names = new Set(Object.values(profiles).filter(p => p.gameId === GAME).map(p => p.name.toLowerCase()));
  let name = base;
  for (let number = 0; names.has(name.toLowerCase()); number++) {
    const suffix = `-${number}`;
    name = base.slice(0, 256 - suffix.length) + suffix;
  }
  return name;
}
function managedPlan(rows, request) {
  const state = stateOf(rows); const view = projection(rows);
  const active = state.persistent?.profiles?.[view.activeProfileId];
  managedAssert(view.activeProfileId == null || object(active), 'missing-active-profile');
  managedAssert(!active || active.gameId === GAME, 'foreign-active-game');
  managedAssert(view.nextProfileId == null || view.nextProfileId === view.activeProfileId, 'pending-profile-switch');
  managedAssert(!active?.pendingRemove && (active?.features === undefined || object(active.features)
    && Object.values(active.features).every(v => v === false)), 'unsupported-profile-features');
  managedAssert(!Object.hasOwn(state.persistent.profiles, request.id), 'profile-id-collision');
  const name = availableProfileName(state.persistent.profiles, request.name);
  insist(Array.isArray(request.mods) && request.mods.length <= 10000);
  const registry = {...(state.persistent.mods?.[GAME] ?? {})};
  const registrations = request.registrations ?? [];
  insist(Array.isArray(registrations) && registrations.length <= 10000);
  for (const mod of registrations) {
    managedAssert(object(mod) && !Object.hasOwn(registry,id(mod.id)), 'registration-id-collision');
    registry[mod.id] = mod;
  }
  const flags = Object.create(null), seen = new Set();
  for (const row of request.mods) {
    id(row.id); insist(!seen.has(row.id)); seen.add(row.id);
    insist(typeof row.entryPresent === 'boolean' && typeof row.managerRecord === 'boolean');
    if (row.managerRecord) {
      const mod = registry[row.id];
      managedAssert(mod?.state === 'installed' && row.installationState === 'installed'
        && mod.installationPath === row.installationPath, 'manager-instance-mismatch');
      const version = mod.attributes?.version;
      managedAssert(row.version == null || version == null || row.version === version, 'manager-version-mismatch');
    } else managedAssert(row.enabled !== true, 'enabled-orphan');
    if (row.entryPresent) {
      insist(typeof row.enabled === 'boolean');
      flags[row.id] = {enabled: row.enabled, [row.enabled ? 'enabledTime' : 'disabledTime']: request.now};
    } else insist(row.enabled === null);
  }
  const profile = canonical({id: request.id, gameId: GAME, name, features: {},
    modState: flags, lastActivated: request.now});
  const plan = {schema: 1, profile, before: selections.map(p => at(state, p)), prune: []};
  if (Object.hasOwn(request,'registrations')) Object.assign(plan,{schema:2,registrations});
  for (const parts of selections) for (let count=1; count<parts.length; count++) {
    const prefix = parts.slice(0,count);
    if (!at(state,prefix).present && !plan.prune.some(p => same(p,prefix))) plan.prune.push(prefix);
  }
  const change = managedEdit(rows, plan);
  projection(change.next);  // New profiles must remain readable within adapter limits.
  return {...plan, beforeDigest: hashRows(rows), expectedDigest: change.expectedDigest};
}
function scopeOf(rows) {
  const state = stateOf(rows), profiles = state.persistent?.profiles ?? {};
  insist(object(profiles));
  const selected = Object.fromEntries(Object.entries(profiles).filter(([key,p]) => {
    if (p?.gameId !== GAME) return false;
    id(key); insist(object(p) && p.id === key); return true;
  }));
  const paths = [
    ['persistent','mods',GAME], ['persistent','loadOrder',GAME],
    ['settings','profiles','activeProfileId'], ['settings','profiles','nextProfileId'],
    ['settings','profiles','lastActiveProfile',GAME],
    ['settings','mods','installPath',GAME], ['settings','gameMode','discovered',GAME],
  ];
  for (const key of Object.keys(state.persistent?.deployment ?? {})) {
    id(key); paths.push(['persistent','deployment',key,GAME]);
  }
  return {profiles:selected, fields: Object.fromEntries(paths.map(p=>[p.join(SEP),at(state,p)]))};
}
function scopeDigest(rows) {
  const value = scopeOf(rows);
  for (const [key,p] of Object.entries(value.profiles)) value.profiles[key] = normalizedProfile(p);
  // Absent dynamically discovered per-game flags are not records.
  for (const [key,p] of Object.entries(value.fields)) if (!p.present) delete value.fields[key];
  return crypto.createHash('sha256').update(JSON.stringify(canonical(value))).digest('hex');
}
function putSavedTree(rows, parts, value) {
  if (object(value) && Object.keys(value).length) {
    for (const [key,child] of Object.entries(value)) putSavedTree(rows,[...parts,id(key)],child);
  } else putAt(rows,parts,value);
}
function scopeEdit(rows, saved, ownedProfile) {
  insist(/^[a-f0-9]{32}$/.test(ownedProfile));
  const before=scopeOf(rows), wanted=scopeOf(saved), next=new Map(rows);
  const all=stateOf(rows).persistent?.profiles ?? {};
  for (const key of new Set([...Object.keys(before.profiles),...Object.keys(wanted.profiles),ownedProfile])) {
    if (Object.hasOwn(all,key)) insist(all[key].gameId === GAME);
    deleteAt(next,['persistent','profiles',key]);
    if (Object.hasOwn(wanted.profiles,key)) putSavedTree(next,['persistent','profiles',key],wanted.profiles[key]);
  }
  for (const key of new Set([...Object.keys(before.fields),...Object.keys(wanted.fields)])) {
    const parts=key.split(SEP); deleteAt(next,parts);
    if (wanted.fields[key]?.present) putSavedTree(next,parts,wanted.fields[key].value);
  }
  projection(next);
  insist(scopeDigest(next) === scopeDigest(saved));
  return {next,changed:scopeDigest(rows) === scopeDigest(saved)?0:1,
    beforeDigest:hashRows(rows),expectedDigest:hashRows(next),scopeDigest:scopeDigest(saved)};
}
async function main() {
  const [mode, database, runtime] = process.argv.slice(2);
  insist(['dump', 'capture', 'plan', 'write', 'restore', 'managed-plan', 'managed-status', 'managed-inverse-plan', 'managed-write', 'managed-inverse', 'scope-status', 'scope-plan', 'scope-write'].includes(mode));
  const requireRuntime = createRequire(path.join(path.resolve(runtime), 'package.json'));
  insist(requireRuntime('classic-level/package.json').version === '3.0.0');
  const { ClassicLevel } = requireRuntime('classic-level');
  const lines = readline.createInterface({ input: process.stdin, crlfDelay: Infinity });
  const iterator = lines[Symbol.asyncIterator]();
  const first = await iterator.next(); insist(!first.done && first.value.length <= 2 * 1024 * 1024);
  const request = parse(first.value);
  const db = new ClassicLevel(database, { createIfMissing: false, keyEncoding: 'utf8', valueEncoding: 'utf8' });
  try {
    await db.open();
    const rows = await readRows(db);
    if (mode === 'scope-status') { console.log(JSON.stringify({scopeDigest:scopeDigest(rows)})); return; }
    let scoped;
    if (mode === 'scope-plan' || mode === 'scope-write') {
      const backup=new ClassicLevel(request.backupCopy,{createIfMissing:false,keyEncoding:'utf8',valueEncoding:'utf8'});
      let saved;try {await backup.open();saved=await readRows(backup);}finally{await backup.close();}
      scoped=scopeEdit(rows,saved,request.ownedProfile);
      if (mode === 'scope-plan') {
        console.log(JSON.stringify({changed:scoped.changed,beforeDigest:scoped.beforeDigest,
          expectedDigest:scoped.expectedDigest,scopeDigest:scoped.scopeDigest}));return;
      }
    }
    if (mode === 'dump' || mode === 'capture') {
      const view = projection(rows);
      if (mode === 'capture') view.registrations = Object.fromEntries(Object.entries(
        stateOf(rows).persistent?.mods?.[GAME] ?? {}).map(([key, mod]) => [key, registration(mod)]));
      const result = JSON.stringify(view); insist(Buffer.byteLength(result) <= 8 * 1024 * 1024);
      console.log(result); return;
    }
    if (mode === 'managed-plan') {
      try { console.log(JSON.stringify(managedPlan(rows, request))); }
      catch (error) { if (error.managedCode) console.log(JSON.stringify({rejected: error.managedCode})); else throw error; }
      return;
    }
    if (mode === 'managed-status') {
      console.log(JSON.stringify({state: managedState(rows, request.plan), logicalDigest: hashRows(rows)})); return;
    }
    if (mode === 'managed-inverse-plan') {
      const value = managedEdit(rows, request.plan, true);
      console.log(JSON.stringify({changed: value.changed, beforeDigest: value.beforeDigest, expectedDigest: value.expectedDigest})); return;
    }
    let plan;
    if (mode === 'scope-write') plan=scoped;
    else if (mode === 'restore') {
      const backup = new ClassicLevel(request.backupCopy, { createIfMissing: false, keyEncoding: 'utf8', valueEncoding: 'utf8' });
      let restored;
      try { await backup.open(); restored = await readRows(backup); } finally { await backup.close(); }
      plan = { next: restored, changed: 1, expectedDigest: hashRows(restored) };
    } else if (mode === 'managed-write' || mode === 'managed-inverse') {
      plan = managedEdit(rows, request.plan, mode === 'managed-inverse');
    } else plan = planChanges(rows, request.profileId, request.changes, request.now);
    if (mode === 'plan') { console.log(JSON.stringify({ changed: plan.changed, expectedDigest: plan.expectedDigest })); return; }
    insist(hashRows(rows) === request.beforeDigest && plan.expectedDigest === request.expectedDigest);
    console.log(JSON.stringify({ ready: true }));
    const permission = await iterator.next(); insist(!permission.done && permission.value === 'commit');
    const operations = [];
    for (const key of rows.keys()) if (!plan.next.has(key)) operations.push({ type: 'del', key });
    for (const [key, value] of plan.next) if (rows.get(key) !== value) operations.push({ type: 'put', key, value });
    await db.batch(operations, { sync: true });
    insist(hashRows(await readRows(db)) === plan.expectedDigest);
    console.log(JSON.stringify({ verified: true, changed: plan.changed, logicalDigest: plan.expectedDigest }));
  } finally { lines.close(); await db.close(); }
}
main().catch(error => {
  console.error('ncr-vortex-helper: operation failed' + (typeof error.code === 'string' && /^[A-Z_]+$/.test(error.code) ? ' (' + error.code + ')' : ''));
  process.exitCode = 1;
});
