"use strict";
// Publish verified 23x30 tone-in-main 10-col closed layout T2330-COL10-M11-D1-RP75
// (c44cc8c9 [C2+S10+PE2h], D=1, 10/10 same-col, merges=0, M=11/14, B=626/690,
// wide-perturbation optimal policy 21/12/41) into a7_CKT_R11.html without modifying
// any existing scheme record.
const fs = require("node:fs");
const path = require("node:path");
const zlib = require("node:zlib");
const crypto = require("node:crypto");
const assert = require("node:assert/strict");
const cp = require("node:child_process");

const ROOT = path.resolve(__dirname, "..");
const SNOW = "G:/rime-snow-pinyin";
const HTML = path.join(ROOT, "a7_CKT_R11.html");
const WORK = path.join(ROOT, "research/.cache/col10-2330-c44-r11");
const CONFIG = path.join(ROOT, "research/config/toned-2330-col10-m11-d1-rp75.json");
const PUB_NOTE = path.join(ROOT, "research/notes/2026-12-24-col10-2330-c44cc8c9-r11-publication.json");

const ID = "T2330-COL10-M11-D1-RP75";
const LAYOUT = "COL10-2330-65d506a4";
const PARENT = "T2126-QAZ7-M15-RP34-ER";
const KINDS = ["character", "word2", "word3", "word4"];

const read = (p) => JSON.parse(fs.readFileSync(p, "utf8"));
const write = (p, v) => fs.writeFileSync(p, JSON.stringify(v, null, 2) + "\n");
const digest = (v) =>
	crypto
		.createHash("sha256")
		.update(typeof v === "string" || Buffer.isBuffer(v) ? v : JSON.stringify(v))
		.digest("hex");
const hash = (p) => digest(fs.readFileSync(p));

function wire() {
	const html = fs.readFileSync(HTML, "utf8");
	const tag = html.indexOf('<script id="payload"');
	const start = html.indexOf(">", tag) + 1;
	const end = html.indexOf("</script>", start);
	assert(tag >= 0 && end > start);
	return {
		html,
		start,
		end,
		data: JSON.parse(zlib.gunzipSync(Buffer.from(html.slice(start, end), "base64"))),
	};
}

function core() {
	const w = wire();
	delete w.data.tonedContractBenchmark;
	delete w.data.tonedFilterRowPool;
	delete w.data.cktV52.schemes;
	return w.data;
}

function prepare() {
	fs.mkdirSync(WORK, { recursive: true });
	const w = wire();
	const data = w.data;
	const parent = data.tonedContractBenchmark.schemes.research[PARENT];
	assert(parent, "missing parent " + PARENT);

	const v61Audit = read(path.join(WORK, "v61-audit.json"));
	const s = v61Audit.state;
	const v61 = v61Audit.v61;
	const robustness = v61Audit.auxiliaryAudit;
	const policy = v61.policy;
	assert(v61Audit.layoutHash.startsWith("65d506a4"), "expected 65d506a4");
	assert(v61.score < 8.084, "unexpected v61 score " + v61.score);

	const inventory = require("../research/config/ckt-v51-toned-2121-seeds.json");
	const onsetsSrc = require("../research/config/toned-2126-v52-onset-atoms.json");
	const tokensSrc = require("../research/notes/2026-11-19-toned-2126-v52-r2-refine-finalists.json");
	const ROOTS_18 = ["a", "ai", "an", "ang", "ao", "e", "ei", "en", "eng", "er", "i", "n", "ng", "o", "ong", "ou", "u", "v"];
	// Huandao / 23x30 tone rows: Upper(0)=tones 2/3, Home(1)=tone 4, Lower(2)=tones 1/5
	const toneRowsByTone = { 1: 2, 2: 0, 3: 0, 4: 1, 5: 2 };
	const decomp = new Map(inventory.decomposition.map((d) => [d.pinyin, d]));
	const rootOf = (d) => (d.rhymeBody === "_" ? d.fullFinal : d.rhymeBody);
	const rootIdx = Object.fromEntries(ROOTS_18.map((r, i) => [r, i]));

	const byToken = new Map();
	for (let i = 0; i < tokensSrc.tokenKeys.length; i++) {
		const tk = tokensSrc.tokenKeys[i];
		const py = tk.slice(0, -1);
		const tone = Number(tk.slice(-1));
		const atomIdx = Number(onsetsSrc.tokenAtoms[i]);
		const rIdx = rootIdx[rootOf(decomp.get(py))];
		const tr = toneRowsByTone[tone];
		byToken.set(tk, s.firstKeys[atomIdx] + s.groupKeys[tr][s.partition[rIdx]]);
	}
	assert.equal(byToken.size, 1407);

	const fixture = {
		layoutId: LAYOUT,
		pinyin: data.pinyin,
		toneKeysByTone: "IEUAO",
		shapeKeysByMeaning: "AEUIO",
		soundKeys: "BCDFGHJKLMNPQRSTVWXYZ;/",
		finalKeys: "ABCDEFGHIJKLMNOPQRSTUVWXYZ;,./",
		tonedCodes: data.pinyin.map((p) => [1, 2, 3, 4, 5].map((t) => byToken.get(p + t) || null)),
	};

	const { marsFirstAtom, marsFirstAtomInitial } = require("./mars_toned_factorization");
	const atoms = new Map();
	fixture.pinyin.forEach((p, i) => {
		if (!fixture.tonedCodes[i].some(Boolean)) return;
		const name = marsFirstAtom(p);
		if (!atoms.has(name)) {
			atoms.set(name, { name, initial: marsFirstAtomInitial(name), pinyin: [] });
		}
		atoms.get(name).pinyin.push(i);
	});
	fixture.atoms = [...atoms.values()];
	fixture.rhymeAtoms = Array.from({ length: 10 }, (_, g) => {
		const roots = ROOTS_18.filter((_, i) => s.partition[i] === g);
		const finals = [
			...new Set(
				inventory.decomposition.filter((d) => roots.includes(rootOf(d))).map((d) => d.fullFinal),
			),
		].sort();
		return {
			name: roots.join("-"),
			roots,
			finals,
			pinyin: fixture.pinyin.flatMap((p, i) =>
				roots.includes(rootOf(decomp.get(p) || { rhymeBody: "?", fullFinal: "?" })) ? [i] : [],
			),
		};
	});

	const polStr = Object.values(policy).join("/");
	const spec = {
		version: "col10-2330-65d5-r11-v2",
		id: ID,
		layoutId: LAYOUT,
		layoutHash: v61Audit.layoutHash,
		parent: PARENT,
		name: `23×30 满十列 · D1极简 ${polStr}`,
		state: s,
		memory: v61Audit.memory,
		closureCertificate: v61Audit.closureCertificate,
		shapeKeysByMeaning: "AEUIO",
		toneKeysByTone: "IEUAO",
		toneDigitsByShapeMeaning: "42310",
		toneRowsByTone,
		wordAuxiliaryPolicy: policy,
		ckt61: {
			...v61,
			source: "research/config/toned-2330-d1-samecol-ckt61-v7-frontier.json",
			sourceSha256: hash(path.join(ROOT, "research/config/toned-2330-d1-samecol-ckt61-v7-frontier.json")),
		},
		latestUpstreamV5: v61Audit.latestUpstreamV5,
		auxiliaryAudit: robustness,
		ergonomicsV61: v61Audit.ergonomicsV61,
	};
	write(CONFIG, spec);

	const occupied = new Set(fixture.tonedCodes.flat().filter(Boolean));
	assert.equal(occupied.size, 626);

	const native = {
		version: "tone-in-main-2330-col10-v1",
		id: ID,
		name: spec.name,
		layoutId: LAYOUT,
		contract: {
			...parent.contract,
			main: "tone-in-main 23x30",
			capacity: [23, 30],
			actual: [23, 30],
			rowCounts: [10, 10, 10],
			wordAuxiliaryPolicy: policy,
		},
		tonedCodes: fixture.tonedCodes,
		filterRowColumns: parent.filterRowColumns,
		ckt: { v61: spec.ckt61 },
		inventory: {
			legalTonedSyllables: byToken.size,
			occupiedBuckets: occupied.size,
			capacity: 690,
			emptyBuckets: 690 - occupied.size,
			qzEmpty: !occupied.has("QZ"),
			zqEmpty: !occupied.has("ZQ"),
		},
		publication: {
			research: true,
			source: path.relative(ROOT, CONFIG).replaceAll("\\", "/"),
			sourceSha256: hash(CONFIG),
			parent: PARENT,
			rhymeGroups: fixture.rhymeAtoms.map((a) => ({ roots: a.roots, finals: a.finals })),
			toneRowsByTone,
			description:
				`23×30 声韵键域（21 声母键追加 ; /；30 韵母键为满排 3×10，含 , . 与五辅 AEUIO 仅作韵不作声），严格 10/10 满编同列同韵同调（merges=0，上排 2/3、中排 4、下排 1/5），M=11/14（r=5）、D=1（仅 k→;，zh=S、ch=V、sh=K、AEO=/），占用 626/690 桶（90.7%）。已通过 571 组全量 1-hop＋双原子声母互换＋单声母重映射及 240 三轮换＋630 双对换＋771 组 P;/与EDC 2-hop 闭合认证 [C2+S10+PE2h+2AtomOnsetSwap]。形辅序 ${polStr}（144×4096 宽扰动均值排名 #1，rk=${robustness.selected.meanRank.toFixed(2)}，名义 1×=${v61.score.toFixed(6)}，Top-1 胜率 ${(robustness.selected.top1Rate * 100).toFixed(1)}%，Top-3 胜率 ${(robustness.selected.top3Rate * 100).toFixed(1)}%，平均相对遗憾 ${robustness.selected.meanRelativeRegretPercent.toFixed(4)}%，最大相对遗憾 ${robustness.selected.maxRelativeRegretPercent.toFixed(4)}%）。`,
			benchmarkComputedForPolicy: policy,
			policyAudit: {
				scope: "CKT6.1-v7-standard-word-auxiliary-144",
				policy: Object.values(policy),
				selectionTarget: "CKT6.1-v7-4096-minimax-relative-regret",
				fullPolicies: 144,
				broadRobustnessAudited: true,
				robustness,
			},
			validation: {
				twoHopClosed: true,
				hop1And2AtomOnsetEvaluated: v61Audit.closureCertificate.d1_rp75_std.hop1And2AtomOnsetEvaluated,
				threeCyclesEvaluated: v61Audit.closureCertificate.d1_rp75_std.threeCyclesEvaluated,
				doubleSwapsEvaluated: v61Audit.closureCertificate.d1_rp75_std.doubleSwapsEvaluated,
				targeted2HopEvaluated: v61Audit.closureCertificate.d1_rp75_std.targeted2HopEvaluated,
				latestUpstreamV5: v61Audit.latestUpstreamV5,
			},
		},
	};

	const api = require("./score_snow_jiandao_toned_benchmark");
	native.keyboards = {
		soundKeys: fixture.soundKeys,
		finalKeys: fixture.finalKeys,
		...api.keyboardSemantics(fixture),
	};
	native.memory = require("./toned_memory_audit").tonedMemoryAudit(
		native,
		data.pinyin,
		inventory.decomposition,
	);
	assert.equal(native.memory.lower, 11);
	assert.equal(native.memory.guard, 14);
	assert.equal(native.memory.D, 1);
	assert.equal(native.memory.F, 0);

	const triples = new Set(fixture.rhymeAtoms.map((_, g) => s.groupKeys.map((r) => r[g]).join("")));
	for (const col of ["QAZ", "WSX", "EDC", "RFV", "TGB", "YHN", "UJM", "IK,", "OL.", "P;/"]) {
		assert(triples.has(col), "missing expected full column " + col);
	}

	write(path.join(WORK, "fixture.json"), fixture);
	write(path.join(WORK, "native-seed.json"), native);
	write(path.join(WORK, "references.json"), data.cktV52.references);
	write(path.join(WORK, "macro-input.json"), {
		pinyin: data.pinyin,
		characters: data.characters,
		macroxue: data.macroxue,
		parent: {
			tonedCodes: parent.tonedCodes,
			macro: parent.macro,
			collision: parent.columns.collision,
		},
	});

	const baseBytes = cp.execFileSync(
		"git",
		["show", "5607667979906e299c6983bf60de6bf0cb61a79d:snow_pinyin.base.dict.yaml"],
		{ cwd: SNOW, maxBuffer: 64 * 1024 * 1024 },
	);
	fs.writeFileSync(path.join(WORK, "base.dict.yaml"), baseBytes);
	assert.equal(
		digest(baseBytes.toString("utf8").replace(/\r?\n/g, "\r\n")),
		"fbb591096db8521012220b80cf3730ed72e94c32dc9c92b4e01e0cf14298e4be",
	);

	fs.copyFileSync(HTML, path.join(WORK, "before.html"));
	write(path.join(WORK, "manifest.json"), {
		beforeSha256: hash(HTML),
		configSha256: hash(CONFIG),
		tonedCodesSha256: digest(native.tonedCodes),
	});
	console.log(
		JSON.stringify({
			stage: "prepared",
			id: ID,
			v61: v61.score,
			policy,
			occupied: occupied.size,
			memory: { lower: native.memory.lower, guard: native.memory.guard, D: native.memory.D },
		}),
	);
}

function legacy(version) {
	const block = version === "v52";
	const data = core();
	const fixture = read(path.join(WORK, "fixture.json"));
	const native = read(path.join(WORK, "native-seed.json"));
	const scorer = require("./score_completion_ckt_v4");
	const toned = require("./score_toned_2121_ckt_v51");
	const exp = require("./explore_toned_2126");
	const model = require("./ckt_v4_model");
	const api = require("./score_snow_jiandao_toned_benchmark");
	const { blockErrorMotor } = require("./ckt_block_error");
	const v52 = require("./score_ckt_v52");

	const snapshot = read(path.join(ROOT, "tools/ckt_v4_upstream_role_tables.json"));
	const errors = read(
		path.join(SNOW, "output/ckt61-prediction-audit/rebuilt-errors/error-profile-all-roles.json"),
	);
	const motor = model.projectedMotor(
		block ? blockErrorMotor(snapshot, errors) : model.upstreamMotor(snapshot),
		snapshot.keys,
		data.ckt.calibration.extension_maps,
	);
	const words = scorer.multiwords(path.join(WORK, "base.dict.yaml"), data, 0.99);
	const { layout, inventory } = api.fixtureAdapter(fixture, data);
	const adapted = exp.adaptWords(layout, inventory.tokenKeys, data, words);
	const { buildRowsForOrder } = require(
		path.join(SNOW, "scripts/research/evaluate_ckt_v4_word_aux_order.js"),
	);
	let chars = toned.buildCharacterRows(layout, inventory, data, "IEUAO");
	let wordRows = Object.entries(native.contract.wordAuxiliaryPolicy).flatMap(([k, p]) =>
		buildRowsForOrder(
			{ capacity: [23, 30], codeList: layout.tonedCodes, tone: "IEUAO" },
			data,
			adapted,
			"keytao",
			"IEUAO",
			k,
			p,
			model,
		),
	);
	let outcomes = [
		...model.resolveCompetition(chars, { motorCost: motor }),
		...model.resolveCompetition(wordRows, {
			motorCost: motor,
			lengthBalance: exp.BALANCE,
		}),
	];
	chars = null;
	wordRows = null;
	if (global.gc) global.gc();
	assert.equal(outcomes.length, 289644);

	const { summarize } = require(
		path.join(SNOW, "scripts/research/evaluate_ckt51_aux_order.js"),
	);
	const tracks = Object.fromEntries(
		KINDS.map((k) => [k, summarize(outcomes.filter((o) => o.kind === k))]),
	);
	const refs = read(path.join(WORK, "references.json"));
	const score = toned.normalizedScore(tracks, refs[version].keytao);
	const aggregate = v52.aggregate({ keytao: tracks });
	const scenarios = Object.fromEntries(
		[1, 2, 3, 5].map((f) => {
			let sum = 0;
			for (let i = 0; i < 4; i++) {
				const t = tracks[KINDS[i]];
				const r = refs[version].keytao[KINDS[i]];
				const cost = (x) => x.motorUpperMs + f * (x.effectiveMs - x.motorUpperMs);
				sum += [1, 3, 1, 1][i] * (cost(t) / cost(r)) ** 4;
			}
			return [f, 10 * (sum / 6) ** 0.25];
		}),
	);
	const record = {
		score,
		tracks,
		aggregate,
		scenarios,
		policy: native.contract.wordAuxiliaryPolicy,
		reference:
			"S005 shape-only " +
			(block ? "v5.2 whole-string risk" : "v5.1") +
			"; native23x30 (four-code-top AAAU word3), declared standard auxiliary order",
	};
	if (block) {
		record.doubleScore = scenarios[2];
		record.ergonomics = api.loadSummary(outcomes);
		const filterRows = api.filterRows(outcomes, fixture, data, words);
		const byToken = new Map(inventory.tokenKeys.map((p, i) => [p, layout.tonedCodes[i]]));
		for (const row of filterRows) {
			if (row[5] === "word3") {
				row[2] += byToken.get(row[1].split(" ")[2].replace(/0$/, "5"))[1];
			}
		}
		fs.writeFileSync(path.join(WORK, "filter-rows.json"), JSON.stringify(filterRows) + "\n");
	}
	write(path.join(WORK, version + ".json"), record);
	console.log(
		JSON.stringify({
			stage: version,
			score: record.score,
			scenarios: record.scenarios,
		}),
	);
}

function v5() {
	const data = core();
	const api = require("./score_snow_jiandao_toned_benchmark");
	const scorer = require("./score_completion_ckt_v4");
	const toned = require("./score_toned_2121_ckt_v51");
	const native = read(path.join(WORK, "native-seed.json"));
	const words = scorer.multiwords(path.join(WORK, "base.dict.yaml"), data, 0.99);
	const motor = toned.projectedMotor(data);
	const strokes = scorer.strokeOptions(path.join(SNOW, "rime-stroke/stroke.dict.yaml"));
	const reference = api.v5Reference({ data, words, strokes, motor, snow: SNOW });
	const old = read(path.join(WORK, "v51.json")).tracks;
	const tracks = Object.fromEntries(
		KINDS.map((k) => [
			k,
			{
				...old[k],
				cognitiveMs: old[k].effectiveMs - old[k].motorUpperMs,
				meanTerminalRank: 1 + old[k].meanRejectedCandidates,
			},
		]),
	);
	const score = toned.normalizedScore(tracks, reference);
	write(path.join(WORK, "v5.json"), {
		score,
		tracks,
		policy: native.contract.wordAuxiliaryPolicy,
		reference: "S005 v5; native23x30 four-code-top routing, declared selected word policy",
	});
	console.log(JSON.stringify({ stage: "v5", score }));
}

function finish() {
	const n = read(path.join(WORK, "native-seed.json"));
	for (const k of ["v5", "v51", "v52"]) n.ckt[k] = read(path.join(WORK, k + ".json"));
	n.ergonomics = n.ckt.v52.ergonomics;
	delete n.ckt.v52.ergonomics;
	for (const k of ["v51", "v52"]) {
		n.ckt[k === "v51" ? "aggregateV51" : "aggregateV52"] = n.ckt[k].aggregate;
		delete n.ckt[k].aggregate;
	}
	if (fs.existsSync(path.join(WORK, "extras.json"))) {
		const e = read(path.join(WORK, "extras.json"));
		n.macro = e.macro;
		n.publication.validation.macroParentControl = e.macroParentControl;
		n.publication.validation.collisionParentControl = e.collisionParentControl;
		n.publication.extrasSources = {
			movingHandSha256: e.movingHandSha256,
			dictHashes: e.dictHashes,
		};
	}
	if (fs.existsSync(path.join(WORK, "columns.json"))) {
		n.columns = read(path.join(WORK, "columns.json"));
		n.columns.collision = read(path.join(WORK, "extras.json")).collision;
	}
	n.publication.policyAudit.defaultScore = n.ckt.v52.score;
	n.publication.policyAudit.doubleScore = n.ckt.v52.doubleScore;
	write(path.join(WORK, "native.json"), n);
	console.log(
		JSON.stringify({
			stage: "assembled",
			v5: n.ckt.v5.score,
			v51: n.ckt.v51.score,
			v52: n.ckt.v52.score,
			v61: n.ckt.v61.score,
		}),
	);
}

function columns() {
	const w = wire();
	const data = w.data;
	delete data.tonedContractBenchmark;
	delete data.tonedFilterRowPool;
	delete data.cktV52.schemes;
	const html = w.html.slice(0, w.start) + w.html.slice(w.end);
	w.html = null;
	if (global.gc) global.gc();
	const native = read(path.join(WORK, "native.json"));
	const toned = require("./score_toned_2121_ckt_v51");
	const words = require("./score_completion_ckt_v4").multiwords(
		path.join(WORK, "base.dict.yaml"),
		data,
		0.99,
	);
	const result = require("./score_toned_benchmark_columns").buildTonedColumns({
		html,
		data,
		native,
		snow: SNOW,
		words,
		motor: toned.projectedMotor(data),
		baseDictPath: path.join(WORK, "base.dict.yaml"),
	});
	write(path.join(WORK, "columns.json"), result);
	console.log(
		JSON.stringify({
			stage: "columns",
			ensembleV5: result.ensemble.v5,
			ensembleV6: result.ensemble.v6,
			lu: result.rules.lu.score,
			fa: result.rules.fa.score,
		}),
	);
}

async function stage() {
	const manifest = read(path.join(WORK, "manifest.json"));
	assert.equal(hash(HTML), manifest.beforeSha256, "HTML changed since preparation");
	assert.equal(hash(CONFIG), manifest.configSha256);
	const w = wire();
	const data = w.data;
	const n = read(path.join(WORK, "native.json"));
	const rows = read(path.join(WORK, "filter-rows.json"));
	const refs = read(path.join(WORK, "references.json"));
	const v52 = require("./score_ckt_v52");
	assert(n.macro && n.columns.collision && n.ckt.v5);
	assert.equal(rows.length, 289644);
	assert.equal(digest(n.tonedCodes), manifest.tonedCodesSha256);
	assert.deepEqual(
		n.columns.completion.adaptation.wordAuxiliaryPolicy,
		n.contract.wordAuxiliaryPolicy,
	);
	assert.equal(n.columns.completion.adaptation.word3BaseLength, 4);
	assert.equal(n.columns.tonedCodesSha256, digest(n.tonedCodes));

	const oldTop = Object.fromEntries(
		Object.entries(data)
			.filter(
				([k]) =>
					!["tonedContractBenchmark", "tonedFilterRowPool", "cktV52", "cktV61"].includes(k),
			)
			.map(([k, v]) => [k, digest(v)]),
	);
	const research = data.tonedContractBenchmark.schemes.research;
	const replacing = Boolean(research[ID]);
	const oldResearch = Object.fromEntries(
		Object.entries(research).filter(([k]) => k !== ID).map(([k, v]) => [k, digest(v)]),
	);
	const oldCkt = Object.fromEntries(
		Object.entries(data.cktV52.schemes).filter(([k]) => k !== ID).map(([k, v]) => [k, digest(v)]),
	);
	const old61 = Object.fromEntries(
		Object.entries(data.cktV61.schemes).filter(([k]) => k !== ID).map(([k, v]) => [k, digest(v)]),
	);

	const pool = data.tonedFilterRowPool;
	const poolCount = pool.rows.length;
	const poolHash = digest(pool.rows);
	n.filterRowsPacked = require("./toned_filter_payload").encodeTonedFilterPackedV2(
		rows,
		pool,
		new Map(pool.rows.map((r, i) => [JSON.stringify(r), i])),
	);
	assert.equal(digest(pool.rows.slice(0, poolCount)), poolHash);

	const routes = {
		keytao: Object.fromEntries(
			KINDS.map((k) => [
				k,
				{
					nativeContract: n.contract.main,
					mainLengths: [
						...new Set(rows.filter((r) => r[5] === k).map((r) => r[2].length)),
					].sort(),
					terminalLengths: [
						...new Set(rows.filter((r) => r[5] === k).map((r) => r[3].length)),
					].sort(),
					policy: k === "character" ? "two shape strokes" : n.contract.wordAuxiliaryPolicy[k],
				},
			]),
		),
	};
	const record = {
		id: ID,
		name: n.name,
		kind: "tone-in-main",
		contract: { ...n.contract, routes, reference: n.ckt.v51.reference },
		v51: v52.describe({ keytao: n.ckt.v51.tracks }, { keytao: refs.v51.keytao }),
		v52: v52.describe({ keytao: n.ckt.v52.tracks }, { keytao: refs.v52.keytao }),
	};
	assert(Math.abs(record.v52.score - n.ckt.v52.score) < 1e-9);

	research[ID] = n;
	data.cktV52.schemes[ID] = record;
	data.cktV61.schemes[ID] = n.ckt.v61;
	if (data.cktV52.counts && !replacing) {
		data.cktV52.counts.toned++;
		data.cktV52.counts.total++;
	}

	for (const [k, h] of Object.entries(oldTop)) assert.equal(digest(data[k]), h);
	for (const [k, h] of Object.entries(oldResearch)) assert.equal(digest(research[k]), h);
	for (const [k, h] of Object.entries(oldCkt)) assert.equal(digest(data.cktV52.schemes[k]), h);
	for (const [k, h] of Object.entries(old61)) assert.equal(digest(data.cktV61.schemes[k]), h);

	const raw = path.join(WORK, "payload.json");
	const fd = fs.openSync(raw, "w");
	fs.writeSync(fd, "{");
	let first = true;
	for (const [k, v] of Object.entries(data)) {
		if (!first) fs.writeSync(fd, ",");
		first = false;
		fs.writeSync(fd, JSON.stringify(k) + ":");
		fs.writeSync(fd, JSON.stringify(v));
	}
	fs.writeSync(fd, "}");
	fs.closeSync(fd);

	await require("node:stream/promises").pipeline(
		fs.createReadStream(raw),
		zlib.createGzip({ level: 6, mtime: 0 }),
		fs.createWriteStream(path.join(WORK, "payload.gz")),
	);
	const candidate = path.join(WORK, "candidate.html");
	const dest = fs.openSync(candidate, "w");
	fs.writeSync(dest, w.html.slice(0, w.start));
	fs.writeSync(dest, fs.readFileSync(path.join(WORK, "payload.gz")).toString("base64"));
	fs.writeSync(dest, w.html.slice(w.end));
	fs.closeSync(dest);

	write(path.join(WORK, "publication.json"), {
		id: ID,
		layoutId: LAYOUT,
		beforeSha256: manifest.beforeSha256,
		candidateSha256: hash(candidate),
		configSha256: hash(CONFIG),
		scores: {
			v5: n.ckt.v5.score,
			v51: n.ckt.v51.score,
			v52: n.ckt.v52.score,
			v61: n.ckt.v61.score,
			v61_5x: n.ckt.v61.scenarios["5"],
			ensembleV5: n.columns.ensemble.v5,
			ensembleV6: n.columns.ensemble.v6,
			lu: n.columns.rules.lu.score,
			fa: n.columns.rules.fa.score,
			macroDaily: n.macro["daily|native-punctuation"].score,
			macroDailyHanzi: n.macro["daily|hanzi-only"].score,
			collisionCrossAffected: n.columns.collision.fiveCutAverageCrossAffectedRate,
			collisionFirstLoss: n.columns.collision.fiveCutAverageCrossFirstChoiceLossRate,
		},
		policy: n.contract.wordAuxiliaryPolicy,
		rows: rows.length,
		preservedTopHashes: oldTop,
		existingResearchHashes: oldResearch,
		existingCktHashes: oldCkt,
		existingV61Hashes: old61,
		sharedPoolPrefix: { count: poolCount, sha256: poolHash },
	});
	console.log(
		JSON.stringify({
			stage: "staged",
			id: ID,
			v61: n.ckt.v61.score,
			candidateSha256: hash(candidate),
		}),
	);
}

function install() {
	const p = read(path.join(WORK, "publication.json"));
	const candidate = path.join(WORK, "candidate.html");
	assert.equal(hash(HTML), p.beforeSha256);
	assert.equal(hash(CONFIG), p.configSha256);
	assert.equal(hash(candidate), p.candidateSha256);
	const backup = path.join(WORK, p.beforeSha256 + ".before.html");
	if (!fs.existsSync(backup)) fs.copyFileSync(HTML, backup);
	assert.equal(hash(backup), p.beforeSha256);
	fs.copyFileSync(candidate, HTML + ".col10.tmp");
	fs.renameSync(HTML + ".col10.tmp", HTML);
	write(PUB_NOTE, { ...p, installedSha256: hash(HTML) });
	console.log(JSON.stringify({ stage: "installed", sha256: hash(HTML) }));
}

if (require.main === module) {
	const phase = process.argv[2];
	if (phase === "prepare") prepare();
	else if (phase === "v51") legacy("v51");
	else if (phase === "v52") legacy("v52");
	else if (phase === "v5") v5();
	else if (phase === "finish") finish();
	else if (phase === "columns") columns();
	else if (phase === "stage")
		stage().catch((e) => {
			console.error(e);
			process.exitCode = 1;
		});
	else if (phase === "install") install();
	else throw Error("expected prepare/v51/v52/v5/finish/columns/stage/install");
}
module.exports = { ID, LAYOUT, WORK, CONFIG };
