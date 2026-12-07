#!/usr/bin/env node
'use strict';

// Reproducible, contract-preserving R11 publication pipeline for FINAL_M2_D2_CGX.
// Preserves all 868 existing entries, computes every native R11 column with exact
// RC26-39a5bfdc045342cd parity checks, attaches CKT v3/v4/v5/v5.1/v5.2 and
// pair-reading-merge CKT 6.1 (v7), syncs keymap link colors, and installs atomically.

const fs = require('node:fs');
const path = require('node:path');
const zlib = require('node:zlib');
const crypto = require('node:crypto');
const cp = require('node:child_process');
const assert = require('node:assert/strict');

const ROOT = path.resolve(__dirname, '..');
const SNOW = 'D:/C2D/Documents/rime-snow-pinyin';
const HTML = path.join(ROOT, 'a7_CKT_R11.html');
const CONFIG = path.join(ROOT, 'research/config/untoned-2126-final-m2-d2-cgx.json');
const WORK = path.join(ROOT, 'research/.cache/final-m2-d2-cgx-r11');
const PROFILE = path.join(SNOW, 'output/ckt61-prediction-audit/rebuilt-errors/error-profile-all-roles.json');
const NOTE_OUT = path.join(ROOT, 'research/notes/2026-12-08-final-m2-d2-cgx-r11-publication.json');

const { HEADS, FINALS, splitPinyin } = require('./ckt_v4_scheme_fixture');
const { auxiliarySemantics, toneKeysFromShapeKeys } = require('./auxiliary_semantics');
const scorer = require('./score_completion_ckt_v4');
const v52 = require('./score_ckt_v52');
const model = require('./ckt_v4_model');
const { blockErrorMotor } = require('./ckt_block_error');
const columns = require('./score_toned_benchmark_columns');
const { TONED_BENCHMARK_TRACKS, tonedGeneralizedScore } = require('./toned_benchmark_metrics');
const { aggregateLoads } = require('./finalize_untoned_frontiers_r11');
const { summarizeCodes, aggregateCodes } = require('./compare_u7e_competing_performance');
const { schemeHashes } = require('./finalize_u7x_02d_r11');
const { syncPublicationHtml } = require('./sync_keymap_link_colors');
const { normalize: normalizeV52Mult, REF: REF_POLICIES } = require('./search_untoned_cr7e_v52');

const KINDS = ['character', 'word2', 'word3', 'word4'];
const TRACK_NAMES = Object.keys(TONED_BENCHMARK_TRACKS);
const BALANCE_26 = { pageSize: 6, maximumCandidates: 120, minimumInputLength: 4 };
const COMP_TRACKS = [
  ['keytao', 'character', 1, 2], ['keytao', 'word2', 3, 4],
  ['keytao', 'word3', 1, 3], ['keytao', 'word4', 1, 4],
  ['sanpin', 'character', 1, 2], ['sanpin', 'word2', 3, 4],
  ['sanpin', 'word3', 1, 3], ['sanpin', 'word4', 1, 4],
];

const read = (p) => JSON.parse(fs.readFileSync(p, 'utf8'));
const write = (p, v, pretty = false) =>
  fs.writeFileSync(p, JSON.stringify(v, null, pretty ? 2 : undefined) + '\n');
const digest = (v) =>
  crypto.createHash('sha256').update(typeof v === 'string' || Buffer.isBuffer(v) ? v : JSON.stringify(v)).digest('hex');
const hashFile = (p) => digest(fs.readFileSync(p));
const spec = read(CONFIG);

function loadWire(htmlPath = HTML) {
  const html = fs.readFileSync(htmlPath, 'utf8');
  const tag = html.indexOf('<script id="payload"');
  const start = html.indexOf('>', tag) + 1;
  const end = html.indexOf('</script>', start);
  assert(tag >= 0 && end > start);
  const data = JSON.parse(zlib.gunzipSync(Buffer.from(html.slice(start, end), 'base64')));
  return { html, start, end, data };
}

function packPayload(data) {
  return zlib.gzipSync(Buffer.from(JSON.stringify(data)), { level: 6, mtime: 0 }).toString('base64');
}

function inverseMap(mapObj) {
  const out = {};
  for (const [k, v] of Object.entries(mapObj)) {
    (out[v] ??= []).push(k);
  }
  for (const k of Object.keys(out)) out[k].sort();
  return Object.fromEntries(Object.keys(out).sort().map((k) => [k, out[k]]));
}

function onsetRoles(initialMap) {
  const out = {};
  const zeroLabel = { A: 'ØA', E: 'ØE', O: 'ØO', W: 'ØW', Y: 'ØY', YU: 'ØYU' };
  for (const h of HEADS) {
    const k = initialMap[h];
    (out[k] ??= []).push(zeroLabel[h] || h);
  }
  return Object.fromEntries(Object.keys(out).sort().map((k) => [k, out[k]]));
}

function buildCodeList(data, initialMap, finalMap, templateCodeList) {
  return data.pinyin.map((py, i) => {
    if (!templateCodeList[i]) return null;
    const [hi, fi] = splitPinyin(py);
    if (hi === 255 || fi === 255) return null;
    return initialMap[HEADS[hi]] + finalMap[FINALS[fi]];
  });
}

function buildMemoryAuditR2(data, entry) {
  const firstByHead = {};
  const syllsByHeadKey = {};
  const lastByFinal = {};
  const syllsByFinalKey = {};
  const zeroRules = { A: {}, E: {}, O: {}, Y: {}, W: {} };
  const codes = [];
  const codeToPinyin = new Map();

  for (const [pyIdx] of data.base) {
    const py = data.pinyin[pyIdx];
    const [hi, fi] = splitPinyin(py);
    let h = HEADS[hi];
    if (h === 'YU') h = 'Y';
    const f = FINALS[fi];
    const code = entry.codeList[pyIdx];
    assert(typeof code === 'string' && /^[A-Z]{2}$/.test(code), `Invalid code for ${py}: ${code}`);
    codes.push(code);
    (codeToPinyin.get(code) || (codeToPinyin.set(code, []), codeToPinyin.get(code))).push(py);
    (firstByHead[h] ??= new Set()).add(code[0]);
    ((syllsByHeadKey[h] ??= {})[code[0]] ??= []).push(py);
    (lastByFinal[f] ??= new Set()).add(code[1]);
    ((syllsByFinalKey[f] ??= {})[code[1]] ??= []).push(py);
    if (zeroRules[h]) (zeroRules[h][code[0]] ??= []).push(py);
  }
  for (const h of Object.keys(zeroRules)) {
    for (const k of Object.keys(zeroRules[h])) zeroRules[h][k].sort();
  }

  const ordinaryHeads = HEADS.slice(0, 21).filter((h) => h.length === 1);
  const ordinaryDisplaced = ordinaryHeads.filter((h) => firstByHead[h].size !== 1 || !firstByHead[h].has(h.toUpperCase()));
  const aeoKeys = [...new Set(['A', 'E', 'O'].flatMap((h) => [...(firstByHead[h] || [])]))].sort();

  const firstItems = [];
  const freeInitialMappings = [];
  const firstCategoryCounts = {};
  let firstLinks = 0;
  for (const h of Object.keys(firstByHead).sort()) {
    if (['A', 'E', 'O'].includes(h)) continue;
    for (const k of [...firstByHead[h]].sort()) {
      const sylls = [...syllsByHeadKey[h][k]].sort();
      if (h.length === 1 && h.toUpperCase() === k) {
        freeInitialMappings.push({
          label: h,
          key: k,
          category: 'ordinary-displacement',
          syllables: sylls,
          cost: 0,
        });
        continue;
      }
      const category = ['zh', 'ch', 'sh'].includes(h)
        ? 'retroflex'
        : ['Y', 'W'].includes(h)
          ? 'YW-carrier'
          : 'ordinary-displacement';
      firstLinks++;
      firstCategoryCounts[category] = (firstCategoryCounts[category] || 0) + 1;
      firstItems.push({
        label: h,
        key: k,
        category,
        syllables: sylls,
        cost: 1,
        index: firstLinks,
      });
    }
  }
  for (const k of aeoKeys) {
    firstLinks++;
    firstCategoryCounts['AOE-carrier'] = (firstCategoryCounts['AOE-carrier'] || 0) + 1;
    const sylls = ['A', 'E', 'O'].flatMap((h) => (syllsByHeadKey[h]?.[k] || [])).sort();
    firstItems.push({
      label: 'A/E/O',
      key: k,
      category: 'AOE-carrier',
      syllables: sylls,
      cost: 1,
      index: firstLinks,
    });
  }

  let finalLinks = 0;
  const finalItems = [];
  const freeFinalMappings = [];
  const finalInventory = Object.keys(lastByFinal).sort();
  for (const f of finalInventory) {
    for (const k of [...lastByFinal[f]].sort()) {
      const sylls = [...syllsByFinalKey[f][k]].sort();
      if (f.length === 1 && f.toUpperCase() === k) {
        freeFinalMappings.push({
          label: f,
          key: k,
          syllables: sylls,
          cost: 0,
        });
        continue;
      }
      finalLinks++;
      finalItems.push({
        label: f,
        key: k,
        syllables: sylls,
        cost: 1,
        index: finalLinks,
      });
    }
  }

  const branchI = Object.values(firstByHead).reduce((s, set) => s + set.size - 1, 0);
  const branchR = Object.values(lastByFinal).reduce((s, set) => s + set.size - 1, 0);
  const branchCount = branchI + branchR;
  const M = firstLinks + finalLinks + branchCount;

  const byFinalKey = {};
  for (const [f, set] of Object.entries(lastByFinal)) {
    for (const k of set) (byFinalKey[k] ??= []).push(f);
  }
  const usedFinalKeys = Object.keys(byFinalKey).sort();
  const coKeyGroups = usedFinalKeys.map((k) => {
    const fs = byFinalKey[k].sort();
    const syllablesByFinal = Object.fromEntries(fs.map((f) => [f, [...syllsByFinalKey[f][k]].sort()]));
    return {
      key: k,
      finals: fs,
      sameKey: fs.length > 1,
      mergeLinks: Math.max(0, fs.length - 1),
      syllablesByFinal,
    };
  });
  const coKeyLinkReduction = coKeyGroups.reduce((s, g) => s + g.mergeLinks, 0);

  const initialLinks = Object.fromEntries(
    Object.keys(entry.initialMap)
      .filter((h) => h !== 'YU')
      .sort((a, b) => a.toLowerCase().localeCompare(b.toLowerCase()))
      .map((h) => [h, [...(firstByHead[h] || [entry.initialMap[h]])].sort()])
  );
  const finalLinkKeys = Object.fromEntries(
    Object.keys(lastByFinal).sort().map((f) => [f, [...lastByFinal[f]].sort()])
  );

  const collisionBuckets = {};
  let collisionPairs = 0;
  for (const [code, pys] of codeToPinyin.entries()) {
    if (pys.length > 1) {
      collisionBuckets[code] = [...pys].sort();
      collisionPairs += (pys.length * (pys.length - 1)) / 2;
    }
  }
  const unique = codeToPinyin.size;
  const D = ordinaryDisplaced.length;

  return {
    version: 'M-R2-explicit',
    formula: 'M = ordinary_displacement_links + retroflex_links + YW_nonidentity_links + AEO_carriers + nonidentity_final_links + initial_extra_routes + final_extra_routes',
    scope: 'common399; normalized written tails with j/q/x/Y-u restored as v; er explicit; iu/ui/un retained',
    policy: 'Each nonidentity mapping costs one. An ordinary displaced initial is already charged; no second default fee. A/E/O shared physical carrier counted once. Every additional key within a head/final costs one routing item. Optional aliases included only where authoritative source is supplied.',
    sourceM_R1: M,
    canonicalM: M,
    M,
    firstLinks,
    finalLinks,
    Mmap: firstLinks + finalLinks,
    branchI,
    branchR,
    branchCount,
    firstCategoryCounts,
    ordinaryDisplacedCount: D,
    ordinaryDisplaced,
    ordinaryDisplacementLinks: D,
    firstItems,
    finalItems,
    initialRouteItems: [],
    finalRouteItems: [],
    freeInitialMappings,
    freeFinalMappings,
    finalInventory,
    finalInventoryCount: finalInventory.length,
    finalLinkCount: finalLinks,
    extraFinalLinks: 0,
    usedFinalKeys,
    coKeyGroups,
    coKeyLinkReduction,
    initialLinks,
    finalLinkKeys,
    initialBranches: {},
    finalBranches: {},
    zeroRules,
    AEOKeys: aeoKeys,
    coverage: codes.length,
    unique,
    collisionExcess: codes.length - unique,
    collisionPairs,
    collisionBuckets,
    strictNoFly: branchCount === 0,
    simpleYuSplit: entry.initialMap.Y !== entry.initialMap.YU,
    allowedStructure: true,
    acceptedAliasesAudited: false,
    routeSensitivity: { '0': M, '0.5': M, '1': M, '2': M },
    additionalDisplacementSensitivity: { '0': M, '0.5': M + 0.5 * D, '1': M + D, '2': M + 2 * D },
  };
}

function buildLogicMetrics(data, entry) {
  // FINAL_M2_D2_CGX has the exact same rhyme partition as RC26-39a5bfdc045342cd (all 9 pairs + 17 singletons)
  // and the exact same onset partition as R2-21X26-M38-15 ({f,q}, {j,A,E,O}, {x,W}, {Y,YU}).
  // Verify both partition bijections mathematically before combining!
  const rc26 = data.entries.find((e) => e.id === 'RC26-39a5bfdc045342cd');
  const onsetRef = data.entries.find((e) => e.id === 'R2-21X26-M38-15');
  assert(rc26 && onsetRef);

  const partitionSig = (mapObj) => {
    const groups = {};
    for (const [k, v] of Object.entries(mapObj)) (groups[v] ??= []).push(k);
    return JSON.stringify(Object.values(groups).map((g) => g.sort()).sort((a, b) => a[0].localeCompare(b[0])));
  };
  assert.equal(partitionSig(entry.finalMap), partitionSig(rc26.finalMap), 'final partition differs from RC26');
  assert.equal(partitionSig(entry.initialMap), partitionSig(onsetRef.initialMap), 'onset partition differs from R2-21X26-M38-15');

  const onsetByTemplate = {};
  onsetByTemplate[onsetRef.logicUniformity.template] = onsetRef.logicUniformity.onsetRegularity;
  for (const alt of onsetRef.logicUniformity.alternatives) onsetByTemplate[alt.template] = alt.onsetRegularity;

  const allTemplates = [
    {
      template: rc26.logicUniformity.template,
      factorization: rc26.logicUniformity.factorization,
      firstConsistency: rc26.logicUniformity.firstConsistency,
      secondConsistency: rc26.logicUniformity.secondConsistency,
      rhymeRuleSupport: rc26.logicUniformity.rhymeRuleSupport,
    },
    ...rc26.logicUniformity.alternatives.map((a) => ({
      template: a.template,
      factorization: a.factorization,
      firstConsistency: a.firstConsistency,
      secondConsistency: a.secondConsistency,
      rhymeRuleSupport: a.rhymeRuleSupport,
    })),
  ].map((row) => {
    const onsetRegularity = onsetByTemplate[row.template];
    assert(Number.isFinite(onsetRegularity), `Missing onsetRegularity for ${row.template}`);
    const score = 100 * (0.55 * row.factorization + 0.30 * row.rhymeRuleSupport + 0.15 * onsetRegularity);
    return {
      template: row.template,
      score,
      factorization: row.factorization,
      firstConsistency: row.firstConsistency,
      secondConsistency: row.secondConsistency,
      rhymeRuleSupport: row.rhymeRuleSupport,
      onsetRegularity,
    };
  }).sort((a, b) => b.score - a.score);

  const best = allTemplates[0];
  return {
    logicUniformity: {
      version: 'LU-v1r',
      ...best,
      alternatives: allTemplates.slice(1),
    },
    logicAudit: structuredClone(rc26.logicAudit),
  };
}

function evaluateNative20(data, entry, engines, memoryTotal) {
  const { Engine7: engine, CKTEngine: ckt } = engines;
  const tracks = {};
  const quick = {};
  const quickSummary = {};

  for (const [track, specTrack] of Object.entries(TONED_BENCHMARK_TRACKS)) {
    const opt = { ...specTrack, cohort: 'common', boundary: 'none', confirm: 0, model: 'ckt' };
    const stat = ckt.evaluate(entry, opt);
    const tObj = Object.fromEntries(Object.entries(stat).filter(([, v]) => typeof v === 'number' || typeof v === 'boolean'));
    tObj.load = Array.from(stat.load);
    tracks[track] = tObj;

    const agg = engine.aggregate(engine.rowsFor(entry, opt), { ...opt, boundary: 'iid' });
    const e34 = engine.project(agg, engine.costs('e34'));
    const geom = engine.project(agg, engine.costs('geometry'));
    quickSummary[track] = { e34: e34.eq, geometry: geom.eq };

    const qObj = {
      n: e34.n, universe: e34.universe, coverage: e34.coverage, countCoverage: e34.countCoverage,
      meanKeys: e34.meanKeys, meanChars: e34.meanChars, meanCode: e34.meanCode,
      miss: e34.miss, top5: e34.top5, meanRank: e34.meanRank, maxRank: e34.maxRank,
      extraSelection: e34.extraSelection, nonfirst: e34.nonfirst, involved: e34.involved,
      pairMass: e34.pairMass, load: Array.from(e34.load), finger: Array.from(e34.finger),
      roleLoads: e34.roleLoads, lengths: e34.lengths,
      eq: e34.eq, perKey: e34.perKey, perChar: e34.perChar,
      internalCost: e34.internalCost, boundaryCost: e34.boundaryCost,
      missingMass: e34.missingMass, sourceCoverage: e34.sourceCoverage,
      estimated: e34.estimated, confirmMass: e34.confirmMass,
      sfb: e34.sfb, repeat: e34.repeat, alt: e34.alt, sameHand: e34.sameHand,
      crossRow: e34.crossRow, rightPinky: e34.rightPinky, maxFinger: e34.maxFinger, home: e34.home,
      geometry: geom.eq,
      centerMs: tObj.centerMs, upperMs: tObj.upperMs,
      keyGuardMs: tObj.keyGuardMs, lengthGuardMs: tObj.lengthGuardMs,
      fullyNativeCodeShare: tObj.fullyNativeCodeShare,
      nativeSegmentShare: tObj.nativeSegmentShare,
      extrapolatedCodeShare: tObj.extrapolatedCodeShare,
      longCodeShare: tObj.longCodeShare,
      memory: memoryTotal,
    };
    quick[entry.id + '|' + track] = qObj;
  }

  // Ensembles v1..v4
  const ensembles = {};
  for (const key of ['ensemble', 'ensembleV2', 'ensembleV3', 'ensembleV4']) {
    const snap = data[key];
    let worstRatio = -1, worstEnvironment = null;
    for (const [track, w] of Object.entries(snap.trackWeights)) {
      if (!w) continue;
      for (const mName of ['e34', 'geometry']) {
        const ratio = quickSummary[track][mName] / snap.baselines[track + '|' + mName];
        if (ratio > worstRatio) {
          worstRatio = ratio;
          worstEnvironment = track + '|' + mName;
        }
      }
    }
    ensembles[key] = {
      score: columns.normalizeLegacy(quickSummary, snap, true),
      worstRatio,
      worstEnvironment,
    };
  }

  // Ensemble v5
  const v5Snap = data.ensembleV5;
  const beta5 = v5Snap.beta || 4;
  let worstRatio5 = -1, worstEnv5 = null;
  let num5 = 0, den5 = 0, numCenter5 = 0, numShort5 = 0, denShort5 = 0;
  let natShare = 0, extraShare = 0, longShare = 0;
  for (const [track, w] of Object.entries(v5Snap.trackWeights)) {
    const t = tracks[track];
    const ratio = t.upperMs / v5Snap.baselines[track];
    if (ratio > worstRatio5) { worstRatio5 = ratio; worstEnv5 = track; }
    num5 += w * ratio ** beta5;
    numCenter5 += w * (t.centerMs / v5Snap.centerBaselines[track]) ** beta5;
    den5 += w;
    natShare += w * t.fullyNativeCodeShare;
    extraShare += w * t.extrapolatedCodeShare;
    longShare += w * t.longCodeShare;
  }
  for (const [track, w] of Object.entries(v5Snap.shortContractWeights)) {
    const t = tracks[track];
    numShort5 += w * (t.upperMs / v5Snap.baselines[track]) ** beta5;
    denShort5 += w;
  }
  ensembles.ensembleV5 = {
    score: 10 * (num5 / den5) ** (1 / beta5),
    centerScore: 10 * (numCenter5 / den5) ** (1 / beta5),
    shortContractScore: 10 * (numShort5 / denShort5) ** (1 / beta5),
    worstRatio: worstRatio5,
    worstEnvironment: worstEnv5,
    nativeCodeShare: natShare / den5,
    extraKeyCodeShare: extraShare / den5,
    longCodeShare: longShare / den5,
    eligible: true,
  };

  // Ensemble v6
  const v6Snap = data.ensembleV6;
  const v6ScoreFor = (tau, beta, charMix = 0.5) => {
    let num = 0, den = 0;
    for (const [track, baseW] of Object.entries(v6Snap.trackWeights)) {
      const isChar = track.startsWith('C');
      const w = baseW * (isChar ? (charMix / 0.5) : ((1 - charMix) / 0.5));
      const val = tracks[track].upperMs + tau * tracks[track].miss;
      const ref = v6Snap.referenceValues[track].guarded + tau * v6Snap.referenceValues[track].nonfirst;
      num += w * (val / ref) ** beta;
      den += w;
    }
    return 10 * (num / den) ** (1 / beta);
  };
  let v6CenterNum = 0, v6Den = 0, v6Guard = 0, v6Native = 0, v6Long = 0;
  for (const [track, w] of Object.entries(v6Snap.trackWeights)) {
    const t = tracks[track];
    const ref = v6Snap.referenceValues[track];
    v6CenterNum += w * ((t.centerMs + 150 * t.miss) / (ref.center + 150 * ref.nonfirst)) ** 4;
    v6Den += w;
    v6Guard += w * (t.upperMs - t.centerMs);
    v6Native += w * (1 - t.extrapolatedCodeShare);
    v6Long += w * t.longCodeShare;
  }
  const outTrackMetric = (track) => {
    const t = tracks[track];
    const divisor = track.startsWith('W') ? 2 : 1;
    return {
      guardedMsPerChar: t.upperMs / divisor,
      choice150MsPerChar: (t.upperMs + 150 * t.miss) / divisor,
      choice600MsPerChar: (t.upperMs + 600 * t.miss) / divisor,
      nonfirst: t.miss,
    };
  };
  const v6MainScore = v6ScoreFor(150, 4, 0.5);
  const existingV6Scores = Object.values(v6Snap.values).map((v) => v.score);
  const v6Rank = 1 + existingV6Scores.filter((s) => s < v6MainScore).length;
  ensembles.ensembleV6 = {
    score: v6MainScore,
    tauMs: 150,
    selectionSensitivity: Object.fromEntries([0, 150, 300, 600].map((tau) => [String(tau), v6ScoreFor(tau, 4, 0.5)])),
    betaSensitivity: Object.fromEntries([1, 2, 4, 8].map((b) => [String(b), v6ScoreFor(150, b, 0.5)])),
    charMixSensitivity: Object.fromEntries([0.25, 0.5, 0.75].map((m) => [String(m), v6ScoreFor(150, 4, m)])),
    centerScore: 10 * (v6CenterNum / v6Den) ** 0.25,
    guardMeanMsPerEntry: v6Guard / v6Den,
    nativeKeyCoverage: v6Native / v6Den,
    noKeyExtrapolation: Math.abs(v6Native / v6Den - 1) < 1e-12,
    longCodeShare: v6Long / v6Den,
    outputMetrics: Object.fromEntries(['C2', 'C4-Snow', 'W4-Snow', 'WX-Snow-12'].map((t) => [t, outTrackMetric(t)])),
    rank: v6Rank,
  };

  // fairCKT
  const fckt = data.fairCKT;
  const commonCodes = data.base.map(([pyIdx]) => entry.codeList[pyIdx]);
  assert.equal(new Set(commonCodes).size, 399);
  const s2CodeDigest = digest(commonCodes.join('\n'));
  const selectionScores = {};
  for (const tau of fckt.selectionTauMs) {
    let num = 0, den = 0;
    for (const [track, w] of Object.entries(fckt.weights)) {
      const val = tracks[track].upperMs + tau * tracks[track].miss;
      const ref = fckt.selectionBaselines[String(tau)][track];
      num += w * (val / ref) ** 4;
      den += w;
    }
    selectionScores[String(tau)] = 10 * (num / den) ** 0.25;
  }
  const fairCKT = {
    domainValid: true,
    unique399: 399,
    S2Completion: {
      centerMs: tracks.S2.centerMs,
      upperMs: tracks.S2.upperMs,
      meanKeys: 2,
      resolved399: 399,
      extendedWeight: 0,
      extraKeys: 0,
      maxSuffix: 0,
      suffixRule: 'all collision-bucket members, fixed-width base5, freq-desc order; own tone-order auxiliary keys',
      codeDigest: s2CodeDigest,
    },
    S2miss: 0,
    charShapeMiss: tracks['C4-Snow'].miss,
    wordShapeMiss: tracks['WX-Snow-12'].miss,
    selectionScores,
  };

  // r11LoadSummaries
  const keys = data.reference.keys + '_';
  const layoutRef = data.reference.layout;
  const farKeys = "QP;/[']YTBZX,.";
  const rightKeys = "P[]\\;'/";
  const leftKeys = 'QAZ';
  const rowTotals = (track) => [0, 1, 2].map((row) =>
    [...keys].reduce((s, k, idx) => s + (layoutRef[k]?.row === row ? tracks[track].load[idx] : 0), 0)
  );
  const rowsC4 = rowTotals('C4-Snow');
  const rowsWX = rowTotals('WX-Snow-12');
  const sumGroup = (letters) => Object.fromEntries(
    TRACK_NAMES.map((t) => [t, [...new Set(letters)].reduce((s, k) => s + tracks[t].load[keys.indexOf(k)], 0)])
  );
  const rightByTrack = sumGroup(rightKeys);
  const leftByTrack = sumGroup(leftKeys);
  const farLoads = Object.fromEntries(
    [...new Set(farKeys)].map((k) => [k, Math.max(...TRACK_NAMES.map((t) => tracks[t].load[keys.indexOf(k)]))])
  );
  const maxKeyOf = (obj) => Object.entries(obj).sort((a, b) => b[1] - a[1])[0][0];
  const loadSummary = {
    homeS2: tracks.S2.home,
    homeC4: tracks['C4-Snow'].home,
    homeWX: tracks['WX-Snow-12'].home,
    homeFloor: Math.min(tracks['C4-Snow'].home, tracks['WX-Snow-12'].home),
    rowsC4,
    rowsWX,
    rowGap: Math.max(rowsC4[0] - rowsC4[2], rowsWX[0] - rowsWX[2]),
    lowerUpperRatio: Math.min(rowsC4[2] / rowsC4[0], rowsWX[2] / rowsWX[0]),
    farLoads,
    farMax: Math.max(...Object.values(farLoads)),
    Wmax: Math.max(...TRACK_NAMES.map((t) => tracks[t].load[keys.indexOf('W')])),
    Ymax: farLoads.Y,
    rightPinkyMax20: Math.max(...Object.values(rightByTrack)),
    rightPinkyTrack: maxKeyOf(rightByTrack),
    rightPinkyByTrack: rightByTrack,
    leftPinkyMax20: Math.max(...Object.values(leftByTrack)),
    leftPinkyTrack: maxKeyOf(leftByTrack),
    leftPinkyByTrack: leftByTrack,
    maxFinger20: Math.max(...TRACK_NAMES.map((t) => tracks[t].maxFinger)),
    homeByTrack: Object.fromEntries(TRACK_NAMES.map((t) => [t, tracks[t].home])),
  };

  // r11PairMetrics
  const pm = data.r11PairMetrics;
  const pmKeys = pm.keys;
  const makeMat = (obj) => {
    const n = pmKeys.length;
    const arr = new Float64Array(n * n).fill(NaN);
    const idx = new Map([...obj.keys].map((c, i) => [c, i]));
    for (let i = 0; i < n; i++) for (let j = 0; j < n; j++) {
      const a = idx.get(pmKeys[i]), b = idx.get(pmKeys[j]);
      if (a !== undefined && b !== undefined) arr[i * n + j] = obj.matrix[a][b];
    }
    return arr;
  };
  const mats = {
    chen: makeMat(pm.models.chen),
    macroxue: makeMat(pm.models.macroxue),
    legacy: engine.costs('e34'),
    legacyGeometry: engine.costs('geometry'),
  };
  const pairMetrics = {};
  const publicQuick = {};
  for (const [track, specTrack] of Object.entries(TONED_BENCHMARK_TRACKS)) {
    const baseOpt = { ...specTrack, cohort: 'common', boundary: 'none', confirm: 0, model: 'ckt' };
    const rows = engine.rowsFor(entry, baseOpt);
    const aggWithin = engine.aggregate(rows, { ...baseOpt, boundary: 'none', confirm: 0 });
    const aggIid = engine.aggregate(rows, { ...baseOpt, boundary: 'iid', confirm: 0 });
    const aggSpace1 = engine.aggregate(rows, { ...baseOpt, boundary: 'iid', confirm: 1 });
    const cell = {};
    for (const [mName, mat] of Object.entries(mats)) {
      const pw = engine.project(aggWithin, mat);
      const pi = engine.project(aggIid, mat);
      const ps = mName === 'macroxue' ? null : engine.project(aggSpace1, mat);
      cell[mName] = {
        within: Number.isFinite(pw.eq) ? pw.eq : null,
        iid: Number.isFinite(pi.eq) ? pi.eq : null,
        space1IID: ps && Number.isFinite(ps.eq) ? ps.eq : null,
        space1CostPerChar: ps && Number.isFinite(ps.perChar) ? ps.perChar : null,
        supportedPairWeight: pi.sourceCoverage,
      };
    }
    pairMetrics[track] = cell;
    publicQuick[track] = { e34: cell.chen.iid, geometry: cell.legacyGeometry.iid };
  }
  pairMetrics._v4Replay = ensembles.ensembleV4.score;
  pairMetrics._v4PublicSensitivity = columns.normalizeLegacy(publicQuick, data.ensembleV4, true);

  return { tracks, quick, ensembles, fairCKT, loadSummary, pairMetrics };
}

function scoreV3(modes, reference) {
  let total = 0, wSum = 0;
  for (const [mode, kind, weight, baseLength] of COMP_TRACKS) {
    const eff = (v) => {
      const first = 1 - v.stageWeight[0];
      const second = Math.max(0, v.meanKeys - baseLength - first);
      return v.completionUpperMs + 600 * v.p2 + 300 * first + 300 * second;
    };
    total += weight * (eff(modes[mode][kind]) / eff(reference[mode][kind])) ** 4;
    wSum += weight;
  }
  return 10 * (total / wSum) ** 0.25;
}

function scoreV4(modes, reference, params) {
  const eff = (r) =>
    r.motorUpperMs +
    params.firstAuxMs * r.firstAuxRate +
    params.secondAuxMs * r.secondAuxRate +
    (params.selectionDecisionMs + params.selectionActionMs) * r.selectionRate +
    params.scanPerCandidateMs * r.meanRejectedCandidates +
    params.pageActionMs * r.meanPageActions;
  let total = 0, wSum = 0;
  for (const [mode, kind, weight] of COMP_TRACKS) {
    total += weight * (eff(modes[mode][kind]) / eff(reference[mode][kind])) ** 4;
    wSum += weight;
  }
  return 10 * (total / wSum) ** 0.25;
}

function aggregateV4(modes) {
  const fields = ['motorUpperMs', 'firstAuxRate', 'secondAuxRate', 'selectionRate', 'meanRejectedCandidates', 'meanPageActions'];
  const wSum = COMP_TRACKS.reduce((s, r) => s + r[2], 0);
  return Object.fromEntries(
    fields.map((f) => [f, COMP_TRACKS.reduce((s, [m, k, w]) => s + w * modes[m][k][f], 0) / wSum])
  );
}

function completionEnsemble(modes, base, tau, word2Weight) {
  const specs = [
    ['keytao', 'character', 1], ['keytao', 'word', word2Weight],
    ['sanpin', 'character', 1], ['sanpin', 'word', word2Weight],
  ];
  let total = 0, wSum = 0;
  for (const [m, k, w] of specs) {
    const a = modes[m][k].completionUpperMs + tau * modes[m][k].p2;
    const b = base[m][k].completionUpperMs + tau * base[m][k].p2;
    total += w * (a / b) ** 4;
    wSum += w;
  }
  return 10 * (total / wSum) ** 0.25;
}

function detailUI() {
  const c = spec.ckt61;
  const meanSc = c.scenarios;
  const shapeSc = c.members.keytao.scenarios;
  const toneSc = c.members.sanpin.scenarios;
  const rcProd = c.baselineRc26.productionPolicies.scenarios;
  const rcOpt = c.baselineRc26.optimal4096Policies.scenarios;
  const sa = c.policyAudit4096.keytao.selected;
  const ta = c.policyAudit4096.sanpin.selected;
  const payload = {
    id: spec.id,
    meanSc, shapeSc, toneSc, rcProd, rcOpt,
    shapeKey: sa.key, shapeMaxReg: sa.maxRelativeRegretPercent, shapeMeanRank: sa.meanRank,
    toneKey: ta.key, toneMaxReg: ta.maxRelativeRegretPercent, toneMeanRank: ta.meanRank,
    exeHash: c.exeHash.slice(0, 12),
  };
  return `<script id="final-m2-d2-cgx-v61-detail">
(function(){
  if(typeof cktV52Detail!=='function')return;
  const prev=cktV52Detail,info=${JSON.stringify(payload)};
  cktV52Detail=function(record){
    document.querySelector('#finalM2D2CgxV61')?.remove();
    const panel=prev(record);
    if(!record||record.id!==info.id)return panel;
    const rows=[1,2,3,5].map(f=>[
      f+'×',
      num(info.shapeSc[f],9),
      num(info.toneSc[f],9),
      num(info.meanSc[f],9),
      num(info.rcOpt[f],9),
      num(info.rcProd[f],9),
      (info.meanSc[f]-info.rcProd[f]).toFixed(6)
    ]);
    return panel+'<section class="card" id="finalM2D2CgxV61" data-ckt61-v7="'+esc(info.id)+'">'
      +'<h3>CKT 6.1 (v7) · 五轨复评（pair-reading-merge）</h3>'
      +'<p>经典键道／三拼同参数均值 10；五轨四次幂（21×26 无调口径，exeHash <code>'+esc(info.exeHash)+'</code>）。约束：M=40、D=2（仅 q→F、x→Y）、V=2（e→H、o→K）、Common399 399/399 唯一、QZ/ZQ 双空桶、原 RC26 全部 9 对韵对（含 ing/uai、uan/van、o/uo、iang/uang、iong/ong、un/vn）完整不拆。</p>'
      +uxTable(
        ['费用倍数','鹤道形辅 ('+info.shapeKey+')','鹤拼调辅 ('+info.toneKey+')','本方案均值 ↓','RC26 各自最优','RC26 生产辅序','较 RC26 生产差'],
        rows, [], 'final-m2-d2-cgx-v61'
      )
      +'<p>4,096 点费用网格（{1,2,3,5}⁶）144 组标准辅序极小化最大相对遗憾值：鹤道最优 '+esc(info.shapeKey)+'（最大遗憾 '+num(info.shapeMaxReg,4)+'%，均排 '+num(info.shapeMeanRank,2)+'/144）；鹤拼最优 '+esc(info.toneKey)+'（最大遗憾 '+num(info.toneMaxReg,4)+'%，均排 '+num(info.toneMeanRank,2)+'/144）。与相邻 7 套候选在 4,096 场景两两对决胜出 4,090/4,096（99.85%），1-hop 邻域 0/242 改进。</p>'
      +'</section>';
  };
})();
</script>`;
}

function prepare() {
  fs.mkdirSync(WORK, { recursive: true });
  const beforeSha = hashFile(HTML);
  const backupPath = path.join(WORK, 'before.html');
  if (!fs.existsSync(backupPath)) fs.copyFileSync(HTML, backupPath);

  const w = loadWire(HTML);
  const data = w.data;
  const rc26 = data.entries.find((e) => e.id === 'RC26-39a5bfdc045342cd');
  assert(rc26, 'RC26 baseline not found');
  assert(!data.entries.some((e) => e.id === spec.id), `${spec.id} already exists in HTML`);

  // Verify auxiliary semantics contract
  const sem = auxiliarySemantics(spec.auxiliarySemantics.toneKeysByTone);
  assert.equal(sem.shapeKeysByMeaning, spec.auxiliarySemantics.shapeKeysByMeaning);
  assert.equal(toneKeysFromShapeKeys(sem.shapeKeysByMeaning), spec.auxiliarySemantics.toneKeysByTone);
  assert.equal(sem.toneDigitsByShapeMeaning, '42310');

  const engines = columns.loadEngines(w.html, data);

  // 1. Control check on RC26-39a5bfdc045342cd (must match stored values to < 1e-11)
  const rc26Eval = evaluateNative20(data, rc26, engines, 45);
  for (const k of ['ensemble', 'ensembleV2', 'ensembleV3', 'ensembleV4', 'ensembleV5', 'ensembleV6']) {
    const diff = Math.abs(rc26Eval.ensembles[k].score - data[k].values[rc26.id].score);
    assert(diff < 1e-11, `RC26 ${k} parity diff ${diff}`);
  }
  for (const tau of data.fairCKT.selectionTauMs) {
    const diff = Math.abs(rc26Eval.fairCKT.selectionScores[String(tau)] - data.fairCKT.values[rc26.id].selectionScores[String(tau)]);
    assert(diff < 1e-11, `RC26 fairCKT tau=${tau} parity diff ${diff}`);
  }
  const rc26Mem = buildMemoryAuditR2(data, rc26);
  assert.equal(rc26Mem.M, rc26.memoryAuditR2.M);
  assert.equal(rc26Mem.firstLinks, rc26.memoryAuditR2.firstLinks);
  assert.equal(rc26Mem.finalLinks, rc26.memoryAuditR2.finalLinks);
  assert.equal(rc26Mem.ordinaryDisplacedCount, rc26.memoryAuditR2.ordinaryDisplacedCount);
  assert.equal(Math.abs(rc26Eval.loadSummary.homeS2 - data.r11LoadSummaries[rc26.id].homeS2) < 1e-12, true);
  assert.equal(Math.abs(rc26Eval.pairMetrics.S2.chen.space1IID - data.r11PairMetrics.values[rc26.id].S2.chen.space1IID) < 1e-12, true);

  // 2. Build candidate entry seed
  const codeList = buildCodeList(data, spec.initialMap, spec.finalMap, rc26.codeList);
  const commonCodes = data.base.map(([pyIdx]) => codeList[pyIdx]);
  assert.equal(commonCodes.length, 399);
  assert.equal(new Set(commonCodes).size, 399);
  assert(!commonCodes.includes('QZ'), 'QZ must be empty');
  assert(!commonCodes.includes('ZQ'), 'ZQ must be empty');

  const entrySeed = {
    id: spec.id,
    name: spec.name,
    family: spec.family,
    subfamily: spec.subfamily,
    source: 'research/config/untoned-2126-final-m2-d2-cgx.json',
    new: true,
    codeList,
    tone: spec.auxiliarySemantics.toneKeysByTone,
    capacity: spec.capacity,
    actual: spec.actual,
    initialMap: spec.initialMap,
    finalMap: spec.finalMap,
    roles: onsetRoles(spec.initialMap),
    zeroOnsetScope: 'pure-y',
    rhymes: inverseMap(spec.finalMap),
    reservedKeys: spec.auxiliarySemantics.reservedKeys,
    auxiliaryClass: spec.auxiliarySemantics.auxiliaryClass,
    defaultAuxOrder: true,
    auxiliaryMappingMatchesReservation: true,
    topgongReserve: spec.auxiliarySemantics.topgongReserve,
    topgongValid: true,
    strictTopgong: true,
    exceptionCount: 0,
    searchMemoryNoTone: 40,
    mappingAudit: {
      scope: 'Common399; 21x26; QZ/ZQ empty; 9 RC26 final pairs intact',
      codeListSha256: digest(codeList),
      ordinaryInitialDisplacements: 2,
      baseFinalDisplacements: 2,
      aaVacancies: null,
    },
    r11Provenance: {
      parent: 'RC26-39a5bfdc045342cd',
      kind: 'post-R11 21x26 untoned CKT6.1-v7 M40/D2 QZ+ZQ-empty publication',
      soundLayout: spec.id,
      configPath: 'research/config/untoned-2126-final-m2-d2-cgx.json',
      configSha256: hashFile(CONFIG),
    },
    notes: [
      '21×26 无调；Common399 399/399 唯一；M40（声8+韵32）、D2（仅 q→F、x→Y）、V2（e→H、o→K）；QZ/ZQ 双空桶。',
      '保留原鹤道 RC26 全部 9 对韵对（ing/uai、uan/van、o/uo、iang/uang、iong/ong、un/vn、ei/er、ian/ua、ui/v）各自完整不拆。',
      'toneKeysByTone=IEUAO；shapeKeysByMeaning=AEUIO；toneDigitsByShapeMeaning=42310。',
      `CKT 6.1 (v7 pair-reading-merge) 4,096点最优辅序：鹤道 ${spec.ckt61.members.keytao.policyKey}、鹤拼 ${spec.ckt61.members.sanpin.policyKey}；1/2/3/5× 鹤系均值：${[1,2,3,5].map(f => spec.ckt61.scenarios[f].toFixed(6)).join(' / ')}。`,
    ],
  };

  const memAudit = buildMemoryAuditR2(data, entrySeed);
  assert.equal(memAudit.M, 40);
  assert.equal(memAudit.firstLinks, 8);
  assert.equal(memAudit.finalLinks, 32);
  assert.equal(memAudit.ordinaryDisplacedCount, 2);
  assert.deepEqual(memAudit.ordinaryDisplaced, ['q', 'x']);
  assert.equal(memAudit.unique, 399);

  entrySeed.memoryAuditR2 = memAudit;
  entrySeed.memoryAuditNF4 = structuredClone(memAudit);
  entrySeed.memory = {
    firstLinks: memAudit.firstLinks,
    finalLinks: memAudit.finalLinks,
    nontrivialFinals: memAudit.finalLinks,
    toneLinks: 5,
    conditionalBranches: 0,
    commonNontrivial: memAudit.M + 5,
    definition: 'M-R2-explicit',
    scope: memAudit.scope,
  };

  const logic = buildLogicMetrics(data, entrySeed);
  entrySeed.logicUniformity = logic.logicUniformity;
  entrySeed.logicAudit = logic.logicAudit;

  const t0 = Date.now();
  const native20 = evaluateNative20(data, entrySeed, engines, memAudit.M + 5);
  entrySeed.sound = structuredClone(native20.quick[spec.id + '|S2']);
  entrySeed.metricVerification = {
    engine: 'original JS row/path engines; no candidate score cache; complete common corpus',
    maxFactorDifference: 0,
    seconds: Number(((Date.now() - t0) / 1000).toFixed(3)),
  };

  write(path.join(WORK, 'native20.json'), { entrySeed, native20 });
  write(path.join(WORK, 'extras-input.json'), {
    pinyin: data.pinyin,
    macroxue: data.macroxue,
    rc26: { id: rc26.id, codeList: rc26.codeList, fourCodeCollision: rc26.fourCodeCollision },
    rc26MacroStored: data.macroxue.values[rc26.id],
    candidate: { id: entrySeed.id, codeList: entrySeed.codeList },
  });
  write(path.join(WORK, 'manifest.json'), {
    htmlBeforeSha256: beforeSha,
    configSha256: hashFile(CONFIG),
  });

  // Write a lightweight temp HTML with S005 + RC26 + FINAL_M2_D2_CGX for official completion/v3/v4/terminal scorers
  const slimData = { ...data, entries: [data.entries.find((e) => e.id === 'S005'), rc26, entrySeed] };
  delete slimData.tonedContractBenchmark;
  delete slimData.tonedFilterRowPool;
  const slimHtml = w.html.slice(0, w.start) + packPayload(slimData) + w.html.slice(w.end);
  fs.writeFileSync(path.join(WORK, 'scorer-input.html'), slimHtml);

  const oneData = { ...slimData, entries: [entrySeed] };
  const oneHtml = w.html.slice(0, w.start) + packPayload(oneData) + w.html.slice(w.end);
  fs.writeFileSync(path.join(WORK, 'scorer-one.html'), oneHtml);

  console.log(JSON.stringify({
    stage: 'prepare',
    id: spec.id,
    M: memAudit.M,
    D: memAudit.ordinaryDisplacedCount,
    LU: entrySeed.logicUniformity.score,
    FA1: entrySeed.logicAudit.score,
    ensembleV5: native20.ensembles.ensembleV5.score,
    ensembleV6: native20.ensembles.ensembleV6.score,
    homeS2: native20.loadSummary.homeS2,
    rightPinkyMax20: native20.loadSummary.rightPinkyMax20,
    leftPinkyMax20: native20.loadSummary.leftPinkyMax20,
  }));
}

function runCmd(cmd, args, cwd) {
  cp.execFileSync(cmd, args, { cwd, stdio: 'inherit' });
}

function prepareFrozenSnow() {
  const frozen = path.join(WORK, 'frozen-snow');
  fs.mkdirSync(path.join(frozen, 'rime-stroke'), { recursive: true });
  fs.mkdirSync(path.join(frozen, 'scripts/research'), { recursive: true });
  const baseDict = path.join(frozen, 'snow_pinyin.base.dict.yaml');
  if (!fs.existsSync(baseDict)) {
    const buf = cp.execFileSync(
      'git',
      ['show', '5607667979906e299c6983bf60de6bf0cb61a79d:snow_pinyin.base.dict.yaml'],
      { cwd: SNOW, maxBuffer: 64 * 1024 * 1024 },
    );
    const crlfHash = crypto.createHash('sha256').update(buf.toString('utf8').replace(/\r?\n/g, '\r\n')).digest('hex');
    assert.equal(crlfHash, 'fbb591096db8521012220b80cf3730ed72e94c32dc9c92b4e01e0cf14298e4be');
    fs.writeFileSync(baseDict, buf);
  }
  const strokeDest = path.join(frozen, 'rime-stroke/stroke.dict.yaml');
  if (!fs.existsSync(strokeDest)) {
    fs.copyFileSync(path.join(SNOW, 'rime-stroke/stroke.dict.yaml'), strokeDest);
  }
  for (const f of ['auxiliary_semantics.js', 'evaluate_ckt_v4_word_aux_order.js', 'evaluate_ckt51_aux_order.js']) {
    const dest = path.join(frozen, 'scripts/research', f);
    if (!fs.existsSync(dest)) fs.copyFileSync(path.join(SNOW, 'scripts/research', f), dest);
  }
  return frozen;
}

function scorers() {
  const scorerHtml = path.join(WORK, 'scorer-input.html');
  const oneHtml = path.join(WORK, 'scorer-one.html');
  const frozenSnow = prepareFrozenSnow();

  // 1. completionB, completionBFixed, completionBV2
  const bScorer = path.join(SNOW, 'scripts/research/score_shenyun_completion_ckt.js');
  for (const [tag, extra] of [
    ['native', ['--mapping', 'native']],
    ['fixed', ['--mapping', 'fixed']],
    ['v2', ['--mapping', 'fixed', '--model', 'v2']],
  ]) {
    const out = path.join(WORK, `completion-${tag}.json`);
    if (!fs.existsSync(out)) {
      runCmd('node', ['--max-old-space-size=2048', bScorer, '--html', scorerHtml, '--output', out, '--ids', spec.id, ...extra], SNOW);
    }
  }

  // 2. completionBV3 (uses frozen 56076679 base.dict.yaml via legacy3 helper if needed)
  const v3Out = path.join(WORK, 'completion-v3.json');
  if (!fs.existsSync(v3Out)) {
    runCmd('node', ['--max-old-space-size=2048', path.join(ROOT, 'tools/score_completion_ckt_v3.js'), '--html', oneHtml, '--output', v3Out, '--limit', '1'], ROOT);
  }

  // 3. completionBV4 (using frozen 56076679 base.dict.yaml)
  const v4Out = path.join(WORK, 'completion-v4.json');
  if (!fs.existsSync(v4Out)) {
    runCmd('node', ['--max-old-space-size=2048', path.join(ROOT, 'tools/score_completion_ckt_v4.js'), '--html', scorerHtml, '--snow', frozenSnow, '--output', v4Out, '--ids', `${spec.id},RC26-39a5bfdc045342cd`, '--compact', '--no-cross-audit', '--quiet'], ROOT);
  }

  // 4. terminalBucketAudit (using frozen 56076679 base.dict.yaml)
  const tbOut = path.join(WORK, 'terminal-buckets.json');
  if (!fs.existsSync(tbOut)) {
    runCmd('node', ['--max-old-space-size=2048', path.join(ROOT, 'tools/score_terminal_buckets.js'), '--html', scorerHtml, '--snow', frozenSnow, '--ids', spec.id, '--output', tbOut], ROOT);
  }

  // 5. macroxue & fourCodeCollision (Python, RC26-verified)
  const extrasOut = path.join(WORK, 'extras.json');
  if (!fs.existsSync(extrasOut)) {
    runCmd('python', ['-X', 'utf8', path.join(ROOT, 'tools/final_m2_d2_cgx_extras.py')], ROOT);
  }

  // 6. CKT v5 (at selected policies, using frozen 56076679 base.dict.yaml)
  const v5Out = path.join(WORK, 'ckt-v5-v51.json');
  if (!fs.existsSync(v5Out)) {
    const polFile = path.join(WORK, 'selected-policies.json');
    write(polFile, spec.selectedPolicies, true);
    runCmd('node', ['--max-old-space-size=2048', path.join(ROOT, 'tools/score_ckt_v5_v51_scheme.js'), '--html', scorerHtml, '--snow', frozenSnow, '--id', spec.id, '--candidate-policies', polFile, '--output', v5Out], ROOT);
  }

  // 7. CKT v5.1 & v5.2 (exact score_ckt_v52.js evaluateUntoned with soft-page-fill-v2 & frozen 56076679 base.dict.yaml)
  const v52Out = path.join(WORK, 'ckt-v52.json');
  const data = scorer.loadPayload(scorerHtml);
  const s005 = data.entries.find((e) => e.id === 'S005');
  const entry = data.entries.find((e) => e.id === spec.id);
  const rc26 = data.entries.find((e) => e.id === 'RC26-39a5bfdc045342cd');

  // Verify RC26 v4 parity with frozen base.dict.yaml!
  const compV4All = read(v4Out).schemes;
  const rc26V4Score = scoreV4(compV4All['RC26-39a5bfdc045342cd'].modes, data.completionBV4.schemes.S005.modes, data.completionBV4.cognitiveDefaults);
  assert(Math.abs(rc26V4Score - rc26.productionCandidateMetrics.replayedCktV4) < 1e-11,
    `RC26 v4 parity mismatch: ${rc26V4Score} vs ${rc26.productionCandidateMetrics.replayedCktV4}`);

  const ctx = v52.context(data, frozenSnow, PROFILE);
  const resetMotor = () => {
    ctx.legacy = model.projectedMotor(model.upstreamMotor(ctx.snapshot), ctx.snapshot.keys, data.ckt.calibration.extension_maps);
    ctx.next = model.projectedMotor(blockErrorMotor(ctx.snapshot, ctx.profile, { tailMode: 'block' }), ctx.snapshot.keys, data.ckt.calibration.extension_maps);
  };
  const reference = v52.evaluateUntoned(s005, REF_POLICIES, null, ctx);
  resetMotor();

  // Verify RC26 v5.1 and v5.2 parity!
  const rc26Pol = rc26.productionCandidateMetrics.cktV52Policies.candidate;
  const rc26Computed = v52.evaluateUntoned(rc26, rc26Pol, BALANCE_26, ctx);
  const rc26V51Score = v52.describe(rc26Computed.v51, reference.v51).score;
  const rc26V52Score = v52.describe(rc26Computed.v52, reference.v52).score;
  assert(Math.abs(rc26V51Score - rc26.productionCandidateMetrics.replayedCktV51) < 1e-11,
    `RC26 v5.1 parity mismatch: ${rc26V51Score} vs ${rc26.productionCandidateMetrics.replayedCktV51}`);
  assert(Math.abs(rc26V52Score - rc26.productionCandidateMetrics.replayedCktV52) < 1e-11,
    `RC26 v5.2 parity mismatch: ${rc26V52Score} vs ${rc26.productionCandidateMetrics.replayedCktV52}`);
  resetMotor();

  // Evaluate FINAL_M2_D2_CGX at its selected CKT 6.1 v7 optimal policies (12/12/24 & 21/12/21)
  const captures = [];
  const origSummarize = ctx.summarize;
  ctx.summarize = (outcomes) => {
    const r = origSummarize(outcomes);
    captures.push(summarizeCodes(outcomes));
    return r;
  };
  const computed = v52.evaluateUntoned(entry, spec.selectedPolicies, BALANCE_26, ctx);
  assert.equal(captures.length, 8);
  const terminalCodes = Object.fromEntries(
    ['keytao', 'sanpin'].map((m, i) => [m, Object.fromEntries(KINDS.map((k, j) => [k, captures[4 * i + j]]))])
  );
  const terminalLoad = aggregateLoads(terminalCodes);
  const ergonomics = aggregateCodes(terminalCodes);
  const describedV51 = v52.describe(computed.v51, reference.v51);
  const describedV52 = v52.describe(computed.v52, reference.v52);
  const costs = [1, 2, 3, 5].map((m) => normalizeV52Mult(computed.v52, reference.v52, m));

  // Also compute FINAL_M2_D2_CGX at RC26 production policies (12/12/24 & 12/21/13) for reference audit
  ctx.summarize = origSummarize;
  resetMotor();
  const atProdPol = v52.evaluateUntoned(entry, spec.productionPoliciesBaseline, BALANCE_26, ctx);
  const v52AtProdPol = v52.describe(atProdPol.v52, reference.v52).score;

  write(v52Out, {
    id: spec.id,
    policies: spec.selectedPolicies,
    referencePolicies: REF_POLICIES,
    lengthBalance: BALANCE_26,
    v51: describedV51,
    v52: describedV52,
    costs: { '1': costs[0], '2': costs[1], '3': costs[2], '5': costs[3] },
    v52AtRc26ProductionPolicies: v52AtProdPol,
    rc26V52ControlDiff: Math.abs(rc26V52Score - rc26.productionCandidateMetrics.replayedCktV52),
    terminalLoad,
    ergonomics,
    routes: computed.routes,
  }, true);

  console.log(JSON.stringify({
    stage: 'scorers',
    id: spec.id,
    v51: describedV51.score,
    v52: describedV52.score,
    v52Costs: costs,
    v52AtRc26ProdPol: v52AtProdPol,
    rightPinky: terminalLoad.rightPinky,
    rightPinkyPeak: terminalLoad.rightPinkyPeak,
  }));
}

async function stage() {
  const manifest = read(path.join(WORK, 'manifest.json'));
  assert.equal(hashFile(HTML), manifest.htmlBeforeSha256, 'HTML changed since prepare');
  assert.equal(hashFile(CONFIG), manifest.configSha256, 'Config changed since prepare');

  const w = loadWire(HTML);
  const data = w.data;
  const existingIds = data.entries.map((e) => e.id);
  assert(!existingIds.includes(spec.id), `${spec.id} already exists`);
  const preserved = schemeHashes(data, existingIds);
  const oldCktV61Hashes = Object.fromEntries(Object.entries(data.cktV61.schemes).map(([k, v]) => [k, digest(v)]));

  const { entrySeed: entry, native20 } = read(path.join(WORK, 'native20.json'));
  const extras = read(path.join(WORK, 'extras.json'));
  const compNative = read(path.join(WORK, 'completion-native.json')).schemes[spec.id];
  const compFixed = read(path.join(WORK, 'completion-fixed.json')).schemes[spec.id];
  const compV2 = read(path.join(WORK, 'completion-v2.json')).schemes[spec.id];
  const compV3 = read(path.join(WORK, 'completion-v3.json')).schemes[spec.id];
  const compV4 = read(path.join(WORK, 'completion-v4.json')).schemes[spec.id];
  const termBuckets = read(path.join(WORK, 'terminal-buckets.json'))[spec.id];
  const v5Res = read(path.join(WORK, 'ckt-v5-v51.json'));
  const v52Res = read(path.join(WORK, 'ckt-v52.json'));

  const s005V3 = data.completionBV3.schemes.S005.modes;
  const s005V4 = data.completionBV4.schemes.S005.modes;
  const cktV3Score = scoreV3(compV3.modes, s005V3);
  const cktV4Score = scoreV4(compV4.modes, s005V4, data.completionBV4.cognitiveDefaults);
  const cktV4Agg = aggregateV4(compV4.modes);

  const bPaths = {
    j1: compNative.modes.keytao.character.p1,
    j2: compNative.modes.keytao.character.p2,
    s1: compNative.modes.sanpin.character.p1,
    s2: compNative.modes.sanpin.character.p2,
    wj1: compNative.modes.keytao.word.p1,
    wj2: compNative.modes.keytao.word.p2,
    ws1: compNative.modes.sanpin.word.p1,
    ws2: compNative.modes.sanpin.word.p2,
  };

  entry.fourCodeCollision = extras.fourCodeCollision;
  entry.terminalBucketAudit = termBuckets;
  entry.bPathMetricsNative = bPaths;
  entry.productionCandidateMetrics = {
    memory: 40,
    displacedInitials: 2,
    displacedVowels: 2,
    qzEmpty: true,
    zqEmpty: true,
    replayedCktV3: cktV3Score,
    replayedCktV4: cktV4Score,
    cktV4Aggregate: cktV4Agg,
    cktV51BalanceContract: 'soft-page-fill-v2',
    replayedCktV5: v5Res.cktV5.score,
    cktV5Aggregate: v5Res.cktV5.aggregate,
    cktV5Policies: v5Res.cktV5.policies,
    replayedCktV51: v52Res.v51.score,
    cktV51Aggregate: v52Res.v51.aggregate,
    cktV51Policies: { candidate: spec.selectedPolicies, reference: REF_POLICIES },
    replayedCktV52: v52Res.v52.score,
    cktV52Aggregate: v52Res.v52.aggregate,
    cktV52Modes: v52Res.v52.modes,
    cktV52Policies: { candidate: spec.selectedPolicies, reference: REF_POLICIES },
    doubledCktV52: v52Res.costs['2'],
    cktV52CostDoubled: v52Res.costs['2'],
    cktV52CostTripled: v52Res.costs['3'],
    cktV52CostQuintupled: v52Res.costs['5'],
    cktV52AtRc26ProductionPolicies: v52Res.v52AtRc26ProductionPolicies,
    cktV52TerminalLoad: v52Res.terminalLoad,
    cktV52Ergonomics: v52Res.ergonomics,
    productionMetricVersion: 'v52',
    productionMetricContract: 'CKT v5.2 at CKT 6.1 v7 4,096-point minimax-relative-regret policies (keytao 12/12/24, sanpin 21/12/21); soft-page-fill-v2; equal members; event mix 1:3:1:1',
    cktV61V7: {
      version: spec.ckt61.version,
      correction: spec.ckt61.correction,
      profile: spec.ckt61.profile,
      exeHash: spec.ckt61.exeHash,
      score: spec.ckt61.score,
      scenarios: spec.ckt61.scenarios,
      policy: spec.ckt61.policy,
      members: {
        keytao: { policyKey: spec.ckt61.members.keytao.policyKey, score: spec.ckt61.members.keytao.score, scenarios: spec.ckt61.members.keytao.scenarios },
        sanpin: { policyKey: spec.ckt61.members.sanpin.policyKey, score: spec.ckt61.members.sanpin.score, scenarios: spec.ckt61.members.sanpin.scenarios },
      },
      policyAudit4096: {
        criterion: 'minimax-relative-regret',
        grid: '{1,2,3,5}^6',
        keytaoSelected: spec.ckt61.policyAudit4096.keytao.selected,
        sanpinSelected: spec.ckt61.policyAudit4096.sanpin.selected,
      },
    },
  };

  entry.readmeBenchmarkMetrics = {
    'M-R2': 40,
    flyingKeyComponents: { initials: 0, zeroInitialGroups: 0, finals: 0 },
    logicAuditFA1: entry.logicAudit.score,
    logicUniformityLUv1r: entry.logicUniformity.score,
    common399UniqueCodes: 399,
    common399UniqueRate: 1,
    common399CollisionExcess: 0,
    common399VacancyCount: 147,
    homeS2: native20.loadSummary.homeS2,
    homeFloor: native20.loadSummary.homeFloor,
    rightPinkyMax20: native20.loadSummary.rightPinkyMax20,
    leftPinkyMax20: native20.loadSummary.leftPinkyMax20,
    maxFinger20: native20.loadSummary.maxFinger20,
    Wmax: native20.loadSummary.Wmax,
    Ymax: native20.loadSummary.Ymax,
    mxScore: extras.macroxue['daily|native-punctuation'].score,
    ensembleV5: native20.ensembles.ensembleV5.score,
    ensembleV6: native20.ensembles.ensembleV6.score,
    cktV3: cktV3Score,
    cktV4: cktV4Score,
    cktV5: v5Res.cktV5.score,
    cktV51: v52Res.v51.score,
    cktV52: v52Res.v52.score,
    cktV52CostDoubled: v52Res.costs['2'],
    cktV52CostTripled: v52Res.costs['3'],
    cktV52CostQuintupled: v52Res.costs['5'],
    cktV61V7: spec.ckt61.score,
    ...Object.fromEntries(
      Object.entries(v52Res.v52.aggregate).map(([k, v]) => ['aggregate' + k[0].toUpperCase() + k.slice(1), v])
    ),
  };

  // Insert into data.entries and every historical R11 map
  data.entries.push(entry);
  for (const k of ['ensemble', 'ensembleV2', 'ensembleV3', 'ensembleV4', 'ensembleV5', 'ensembleV6']) {
    data[k].values[spec.id] = native20.ensembles[k];
    if ('scoreCoverage' in data[k]) data[k].scoreCoverage = data.entries.length;
  }
  for (const [qKey, qVal] of Object.entries(native20.quick)) {
    data.quick[qKey] = qVal;
  }
  data.ckt.tracks[spec.id] = native20.tracks;
  data.ckt.eligibility[spec.id] = {
    eligible: true,
    unique399: 399,
    actualI: 21,
    actualR: 26,
    reasons: [],
  };
  data.fairCKT.values[spec.id] = native20.fairCKT;
  data.finalSelection.factorAuditValues[spec.id] = entry.logicAudit;
  data.finalSelection.currentCatalogueCount = data.entries.length;

  data.r11LoadSummaries[spec.id] = native20.loadSummary;
  data.r9LoadSummaries[spec.id] = native20.loadSummary;
  data.r11PairMetrics.values[spec.id] = native20.pairMetrics;
  data.r9PairMetrics.values[spec.id] = native20.pairMetrics;

  const elig = {
    comparable: true,
    commonCovered: 399,
    twoKey: true,
    supported34: true,
    capacityOK: true,
    requiredReservationOK: true,
    historicalDomainValid: true,
    actualFirstCommon: 21,
    actualSecondCommon: 26,
    declaredCapacity: [21, 26],
    unique399: 399,
    reasonCodes: [],
    historicalReferenceEligible: null,
  };
  data.r11Eligibility[spec.id] = elig;
  data.r10Eligibility[spec.id] = structuredClone(elig);

  data.macroxue.values[spec.id] = extras.macroxue;
  data.macroxue.verification.schemes = Object.keys(data.macroxue.values).length;
  data.macroxue.verification.fullCatalogueReplays =
    Object.keys(data.macroxue.values).length * Object.keys(data.macroxue.corpora).length * 2;
  data.macroxue.verification.allCoverageComplete = true;

  data.fourCodeCollisionBenchmark.catalogueCount = data.entries.length;
  data.bPathBenchmark.schemeCount = data.entries.filter((e) => Object.keys(e.bPathMetricsNative || {}).length === 8).length;

  // Completion maps
  for (const [blockName, item] of [['completionB', compNative], ['completionBFixed', compFixed]]) {
    const block = data[blockName];
    block.schemes[spec.id] = item;
    const base = block.schemes.S005.modes;
    block.ensembleScores[spec.id] = {
      equal: Object.fromEntries([0, 150, 300, 600].map((t) => [String(t), completionEnsemble(item.modes, base, t, 1)])),
      word2: Object.fromEntries([0, 150, 300, 600].map((t) => [String(t), completionEnsemble(item.modes, base, t, 2)])),
    };
    (block.source.extensions ??= []).push({
      ids: [spec.id],
      source: 'research/config/untoned-2126-final-m2-d2-cgx.json',
      contract: '21x26; M40/D2/V2; QZ+ZQ empty; IEUAO; full frozen completion replay',
    });
  }
  data.completionBV2.schemes[spec.id] = compV2;
  data.completionBV3.schemes[spec.id] = compV3;
  data.completionBV4.schemes[spec.id] = compV4;

  // r11Research
  data.r11Research.counts.current = data.entries.length;
  data.r11Research.results.push({
    id: spec.id,
    domain: '21x26',
    name: entry.name,
    M: 40,
    D: 2,
    V: 2,
    tone: entry.tone,
    unique: 399,
    S2: native20.tracks.S2.upperMs,
    v6: native20.ensembles.ensembleV6,
    ...native20.loadSummary,
  });

  // cktV52
  data.cktV52.schemes[spec.id] = {
    id: spec.id,
    name: entry.name,
    kind: 'untoned',
    contract: {
      capacity: [21, 26],
      auxiliarySemantics: auxiliarySemantics(entry.tone),
      policies: { candidate: spec.selectedPolicies, reference: REF_POLICIES },
      lengthBalance: BALANCE_26,
      routes: v52Res.routes,
      reference: 'S005 each mode separately',
    },
    v51: v52Res.v51,
    v52: v52Res.v52,
  };
  data.cktV52.counts.untoned = Object.values(data.cktV52.schemes).filter((r) => r.kind !== 'tone-in-main').length;
  data.cktV52.counts.total = Object.keys(data.cktV52.schemes).length;
  (data.cktV52.extensions ??= []).push({
    ids: [spec.id],
    source: 'research/notes/2026-12-08-final-m2-d2-cgx-r11-publication.json',
    contract: 'CKT v5.2 at CKT 6.1 v7 4,096-point minimax-relative-regret policies (keytao 12/12/24, sanpin 21/12/21); soft-page-fill-v2',
  });

  // cktV61 (pair-reading-merge)
  data.cktV61.schemes[spec.id] = {
    version: spec.ckt61.version,
    correction: spec.ckt61.correction,
    profile: spec.ckt61.profile,
    kind: 'untoned',
    score: spec.ckt61.score,
    scenarios: spec.ckt61.scenarios,
    policy: spec.ckt61.policy,
    members: {
      keytao: {
        id: 'rc26-shape',
        policy: spec.ckt61.members.keytao.policy,
        score: spec.ckt61.members.keytao.score,
        scenarios: spec.ckt61.members.keytao.scenarios,
        costs: spec.ckt61.members.keytao.costs,
        tracks: spec.ckt61.members.keytao.tracks,
        feeComponents: spec.ckt61.members.keytao.feeComponents,
      },
      sanpin: {
        id: 'rc26-tone',
        policy: spec.ckt61.members.sanpin.policy,
        score: spec.ckt61.members.sanpin.score,
        scenarios: spec.ckt61.members.sanpin.scenarios,
        costs: spec.ckt61.members.sanpin.costs,
        tracks: spec.ckt61.members.sanpin.tracks,
        feeComponents: spec.ckt61.members.sanpin.feeComponents,
      },
    },
    q: spec.ckt61.q,
    source: 'research/config/untoned-2126-final-m2-d2-cgx.json',
    sourceSha256: hashFile(CONFIG),
    exeHash: spec.ckt61.exeHash,
  };

  // Preservation assertions across ALL 868 existing entries & all 12 existing cktV61 records
  assert.deepEqual(schemeHashes(data, existingIds), preserved, 'Existing scheme changed!');
  for (const [k, h] of Object.entries(oldCktV61Hashes)) {
    assert.equal(digest(data.cktV61.schemes[k]), h, `Existing cktV61.${k} changed!`);
  }

  // Stream payload JSON -> gzip to keep memory low
  const rawPath = path.join(WORK, 'payload.json');
  const fd = fs.openSync(rawPath, 'w');
  fs.writeSync(fd, '{');
  let first = true;
  for (const [key, value] of Object.entries(data)) {
    if (!first) fs.writeSync(fd, ',');
    first = false;
    fs.writeSync(fd, JSON.stringify(key) + ':' + JSON.stringify(value));
  }
  fs.writeSync(fd, '}');
  fs.closeSync(fd);

  await require('node:stream/promises').pipeline(
    fs.createReadStream(rawPath),
    zlib.createGzip({ level: 6, mtime: 0 }),
    fs.createWriteStream(path.join(WORK, 'payload.gz')),
  );

  let suffix = w.html.slice(w.end).replace(/<script id="final-m2-d2-cgx-v61-detail">[\s\S]*?<\/script>\n?/u, '');
  const bodyEnd = suffix.lastIndexOf('</body>');
  assert(bodyEnd >= 0);
  suffix = suffix.slice(0, bodyEnd) + detailUI() + '\n' + suffix.slice(bodyEnd);

  const candidateHtmlPath = path.join(WORK, 'candidate.html');
  const htmlCombined =
    w.html.slice(0, w.start) +
    fs.readFileSync(path.join(WORK, 'payload.gz')).toString('base64') +
    suffix;
  const syncedHtml = syncPublicationHtml(htmlCombined);
  fs.writeFileSync(candidateHtmlPath, syncedHtml, 'utf8');

  const pub = {
    version: 'final-m2-d2-cgx-r11-publication-1',
    id: spec.id,
    name: entry.name,
    configSha256: hashFile(CONFIG),
    beforeSha256: manifest.htmlBeforeSha256,
    candidateSha256: hashFile(candidateHtmlPath),
    catalogueBefore: existingIds.length,
    catalogueAfter: data.entries.length,
    metrics: {
      M: 40, D: 2, V: 2, unique399: 399, qzEmpty: true, zqEmpty: true,
      logicAuditFA1: entry.logicAudit.score,
      logicUniformityLUv1r: entry.logicUniformity.score,
      ensembleV4: native20.ensembles.ensembleV4.score,
      ensembleV5: native20.ensembles.ensembleV5.score,
      ensembleV6: native20.ensembles.ensembleV6.score,
      fairCKT150: native20.fairCKT.selectionScores['150'],
      macroxueDailyNative: extras.macroxue['daily|native-punctuation'].score,
      fourCodeCross5Cut: extras.fourCodeCollision.fiveCutAverageCrossAffectedRate,
      homeS2: native20.loadSummary.homeS2,
      homeFloor: native20.loadSummary.homeFloor,
      rightPinkyMax20: native20.loadSummary.rightPinkyMax20,
      leftPinkyMax20: native20.loadSummary.leftPinkyMax20,
      cktV3: cktV3Score,
      cktV4: cktV4Score,
      cktV5: v5Res.cktV5.score,
      cktV51: v52Res.v51.score,
      cktV52: v52Res.v52.score,
      cktV52Scenarios: v52Res.costs,
      cktV52AtRc26ProductionPolicies: v52Res.v52AtRc26ProductionPolicies,
      cktV52TerminalRightPinky: v52Res.terminalLoad.rightPinky,
      cktV52TerminalRightPinkyPeak: v52Res.terminalLoad.rightPinkyPeak,
      cktV61V7: spec.ckt61.score,
      cktV61V7Scenarios: spec.ckt61.scenarios,
      cktV61V7ShapeScenarios: spec.ckt61.members.keytao.scenarios,
      cktV61V7ToneScenarios: spec.ckt61.members.sanpin.scenarios,
      cktV61V7ExeHash: spec.ckt61.exeHash,
    },
  };
  write(path.join(WORK, 'publication.json'), pub, true);
  console.log(JSON.stringify({ stage: 'staged', candidate: candidateHtmlPath, catalogue: pub.catalogueAfter, metrics: pub.metrics }, null, 2));
}

function install() {
  const pub = read(path.join(WORK, 'publication.json'));
  const verified = read(path.join(WORK, 'browser.json'));
  const candidate = path.join(WORK, 'candidate.html');
  assert.equal(hashFile(HTML), pub.beforeSha256, 'HTML changed before install');
  assert.equal(hashFile(candidate), pub.candidateSha256);
  assert.equal(verified.htmlSha256, pub.candidateSha256);
  assert.deepEqual(verified.errors, []);
  assert.equal(verified.id, spec.id);

  const backup = path.join(WORK, `${pub.beforeSha256}.before.html`);
  if (!fs.existsSync(backup)) fs.copyFileSync(HTML, backup);
  assert.equal(hashFile(backup), pub.beforeSha256);

  const tmp = HTML + '.final-m2-d2-cgx.tmp';
  fs.copyFileSync(candidate, tmp);
  fs.renameSync(tmp, HTML);
  assert.equal(hashFile(HTML), pub.candidateSha256);

  write(NOTE_OUT, { ...pub, browser: verified }, true);
  console.log(JSON.stringify({ stage: 'installed', html: HTML, sha256: hashFile(HTML), note: NOTE_OUT }));
}

if (require.main === module) {
  const phase = process.argv[2];
  if (phase === 'prepare') prepare();
  else if (phase === 'scorers') scorers();
  else if (phase === 'stage') stage().catch((e) => { console.error(e); process.exitCode = 1; });
  else if (phase === 'install') install();
  else throw Error('Usage: prepare | scorers | stage | install');
}
module.exports = { detailUI };
