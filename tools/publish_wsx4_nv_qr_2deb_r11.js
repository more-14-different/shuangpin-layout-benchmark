"use strict";
// Update existing T2121-WSX4-G8-M15-NV-QR (Liandao) in a7_CKT_R11.html in place
// with the 2-hop certified 6/8 same-column champion 2debfa94 [C]
// (k->S, p->R | zh=K ch=P sh=E AEO=C, WSX4 + R-F-N + Q-L-Z, policy 21/231/41),
// preserving every other scheme record byte-for-byte.
const fs = require("node:fs");
const path = require("node:path");
const zlib = require("node:zlib");
const crypto = require("node:crypto");
const assert = require("node:assert/strict");
const cp = require("node:child_process");

const ROOT = path.resolve(__dirname, "..");
const SNOW = "G:/rime-snow-pinyin";
const HTML = path.join(ROOT, "a7_CKT_R11.html");
const WORK = path.join(ROOT, "research/.cache/wsx4-nv-qr-2deb-r11");
const CONFIG = path.join(ROOT, "research/config/toned-2121-wsx4-nv-qr.json");
const PUB_NOTE = path.join(ROOT, "research/notes/2026-12-24-wsx4-nv-qr-2deb-r11-publication.json");

const ID = "T2121-WSX4-G8-M15-NV-QR";
const PARENT = "T2121-WSX4-G8-M15-BP";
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
	const existing = data.tonedContractBenchmark.schemes.research[ID];
	assert(parent, "missing parent " + PARENT);
	assert(existing, "expected existing " + ID + " to overwrite");

	const v61Audit = read(path.join(WORK, "v61-audit.json"));
	const s = v61Audit.state;
	const v61 = v61Audit.v61;
	const robustness = v61Audit.auxiliaryAudit;
	const policy = v61.policy;
	const layoutId = v61Audit.layoutId;
	assert.equal(v61Audit.layoutHash, "2debfa9400679525");
	assert.deepEqual(policy, { word2: "21", word3: "231", word4: "41" });
	assert(v61.score < 9.085);

	const inventory = require("../research/config/ckt-v51-toned-2121-seeds.json");
	const onsetsSrc = require("../research/config/toned-2126-v52-onset-atoms.json");
	const tokensSrc = require("../research/notes/2026-11-19-toned-2126-v52-r2-refine-finalists.json");
	const ROOTS_18 = ["a", "ai", "an", "ang", "ao", "e", "ei", "en", "eng", "er", "i", "n", "ng", "o", "ong", "ou", "u", "v"];
	const toneRowsByTone = { 1: 2, 2: 1, 3: 1, 4: 0, 5: 2 };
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
		layoutId,
		pinyin: data.pinyin,
		toneKeysByTone: "IVUAO",
		shapeKeysByMeaning: "AVUIO",
		soundKeys: "BCDEFGHJKLMNPQRSTWXYZ",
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
	fixture.rhymeAtoms = Array.from({ length: 8 }, (_, g) => {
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

	const prevConfig = read(CONFIG);
	const spec = {
		version: "wsx4-nv-qr-2deb-r11-v3",
		id: ID,
		layoutId,
		layoutHash: v61Audit.layoutHash,
		previousLayoutId: prevConfig.layoutId,
		parent: PARENT,
		name: "21×21 WSX四列 · QR六同列闭合型（2debfa94）",
		state: s,
		memory: prevConfig.memory,
		closureCertificate: v61Audit.closureCertificate,
		shapeKeysByMeaning: "AVUIO",
		toneKeysByTone: "IVUAO",
		toneDigitsByShapeMeaning: "42310",
		toneRowsByTone,
		wordAuxiliaryPolicy: policy,
		ckt61: {
			...v61,
			source: "tools/wsx4_nv_qr_2deb_v61_audit.py",
			sourceSha256: hash(path.join(WORK, "v61-audit.json")),
		},
		latestUpstreamV5: v61Audit.latestUpstreamV5,
		auxiliaryAudit: robustness,
		ergonomicsV61: v61Audit.ergonomicsV61,
		previousScore1x: prevConfig.ckt61?.score ?? null,
	};
	write(CONFIG, spec);

	const occupied = new Set(fixture.tonedCodes.flat().filter(Boolean));
	assert.equal(occupied.size, 429);

	const native = {
		version: "tone-in-main-2121-qr-2deb-v3",
		id: ID,
		name: spec.name,
		layoutId,
		contract: {
			...parent.contract,
			main: "tone-in-main 21x21",
			capacity: [21, 21],
			actual: [21, 21],
			rowCounts: [7, 8, 6],
			wordAuxiliaryPolicy: policy,
		},
		tonedCodes: fixture.tonedCodes,
		filterRowColumns: parent.filterRowColumns,
		ckt: { v61: spec.ckt61 },
		inventory: {
			legalTonedSyllables: byToken.size,
			occupiedBuckets: occupied.size,
			capacity: 441,
			emptyBuckets: 441 - occupied.size,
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
				"WSX/EDC/TGB/YHN 四整列＋纯 R-F-N(an)＋Q-L-Z(e/ei/n) 共 6/8 同列同韵＋W-J-B(u)＋P-K-M(en/ng/o/ou)，M=15/20、D=2（k→S、p→R，zh=K、ch=P、sh=E、AEO=C），占桶 429/441。经 681 个 1-hop 与 545 个 2-hop 精确评测闭合认证 [C]，且在 159 个整组两两置换/三轮换/四列全排列中居全集与可行域双第 1（RP4=4.02%、LP4=9.33%、SFBc=7.20%）。形辅序 21/231/41 为 144×4096 宽扰动 MinMaxRegret 与 MeanRank 双料第一。",
			benchmarkComputedForPolicy: policy,
			closureCertificate: v61Audit.closureCertificate,
			policyAudit: {
				scope: "CKT6.1-v7-standard-word-auxiliary-144",
				policy: Object.values(policy),
				selectionTarget: "CKT6.1-v7-4096-minimax-relative-regret",
				fullPolicies: 144,
				broadRobustnessAudited: true,
				robustness,
			},
			validation: {
				replacedPreviousLayoutId: existing.layoutId,
				previousV61Score: existing.ckt?.v61?.score ?? null,
				latestUpstreamV5: v61Audit.latestUpstreamV5,
			},
		},
	};

	const api = require("./score_snow_jiandao_toned_benchmark");
	native.keyboards = {
		soundKeys: fixture.soundKeys,
		...api.keyboardSemantics(fixture),
	};
	native.memory = require("./toned_memory_audit").tonedMemoryAudit(
		native,
		data.pinyin,
		inventory.decomposition,
	);
	assert.equal(native.memory.lower, 15);
	assert.equal(native.memory.guard, 20);
	assert.equal(native.memory.D, 2);
	assert.equal(native.memory.F, 0);

	const triples = new Set(fixture.rhymeAtoms.map((_, g) => s.groupKeys.map((r) => r[g]).join("")));
	for (const col of ["WSX", "EDC", "TGB", "YHN", "RFN", "WJB", "QLZ", "PKM"]) {
		assert(triples.has(col), "missing expected column/triple " + col);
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
			layoutId,
			v61: v61.score,
			policy,
			occupied: occupied.size,
		}),
	);
}

function legacy(block = false) {
	const data = core();
	const fixture = read(path.join(WORK, "fixture.json"));
	const native = read(path.join(WORK, "native-seed.json"));
	const api = require("./score_snow_jiandao_toned_benchmark");
	const toned = require("./score_toned_2121_ckt_v51");
	const scorer = require("./score_completion_ckt_v4");
	const model = require("./ckt_v4_model");
	const v52 = require("./score_ckt_v52");

	const words = scorer.multiwords(path.join(WORK, "base.dict.yaml"), data, 0.99);
	const { layout, inventory } = api.fixtureAdapter(fixture, data);
	const refs = read(path.join(WORK, "references.json"));
	const snapshot = read(path.join(ROOT, "tools/ckt_v4_upstream_role_tables.json"));
	const errors = read(
		path.join(SNOW, "output/ckt61-prediction-audit/rebuilt-errors/error-profile-all-roles.json"),
	);
	const motor = block
		? model.projectedMotor(
				require("./ckt_block_error").blockErrorMotor(snapshot, errors),
				snapshot.keys,
				data.ckt.calibration.extension_maps,
			)
		: toned.projectedMotor(data);
	const result = toned.evaluateLayoutPolicy({
		layout,
		layouts: inventory,
		data,
		words,
		motor,
		reference: {
			tracks: refs[block ? "v52" : "v51"].keytao,
			summarize: require(path.join(SNOW, "scripts/research/evaluate_ckt51_aux_order.js")).summarize,
		},
		shapeKeysByMeaning: "AVUIO",
		policy: native.contract.wordAuxiliaryPolicy,
	});
	assert.equal(result.outcomes.length, 289644);
	const record = {
		score: result.score,
		tracks: result.tracks,
		policy: result.policy,
		reference:
			"S005 shape-only " +
			(block ? "v5.2 whole-string risk" : "v5.1") +
			"; native21x21, declared standard auxiliary order",
	};
	record.aggregate = v52.aggregate({ keytao: result.tracks });
	if (block) {
		record.ergonomics = api.loadSummary(result.outcomes);
		record.scenarios = Object.fromEntries(
			[1, 2, 3, 5].map((f) => {
				let sum = 0;
				for (let i = 0; i < 4; i++) {
					const t = result.tracks[KINDS[i]];
					const r = refs.v52.keytao[KINDS[i]];
					const cost = (x) => x.motorUpperMs + f * (x.effectiveMs - x.motorUpperMs);
					sum += [1, 3, 1, 1][i] * (cost(t) / cost(r)) ** 4;
				}
				return [f, 10 * (sum / 6) ** 0.25];
			}),
		);
		record.doubleScore = record.scenarios[2];
		fs.writeFileSync(
			path.join(WORK, "filter-rows.json"),
			JSON.stringify(api.filterRows(result.outcomes, fixture, data, words)) + "\n",
		);
	}
	write(path.join(WORK, block ? "v52.json" : "v51.json"), record);
	console.log(
		JSON.stringify({
			stage: block ? "v52" : "v51",
			score: record.score,
			scenarios: record.scenarios || null,
		}),
	);
}

function v5() {
	const data = core();
	const api = require("./score_snow_jiandao_toned_benchmark");
	const scorer = require("./score_completion_ckt_v4");
	const toned = require("./score_toned_2121_ckt_v51");
	const fixture = read(path.join(WORK, "fixture.json"));
	const words = scorer.multiwords(path.join(WORK, "base.dict.yaml"), data, 0.99);
	const motor = toned.projectedMotor(data);
	const strokes = scorer.strokeOptions(path.join(SNOW, "rime-stroke/stroke.dict.yaml"));
	const reference = api.v5Reference({ data, words, strokes, motor, snow: SNOW });
	const { layout, inventory } = api.fixtureAdapter(fixture, data);
	const r = api.evaluateV5({
		layout,
		inventory,
		data,
		words,
		motor,
		reference,
		shapeKeysByMeaning: "AVUIO",
	});
	write(path.join(WORK, "v5.json"), {
		score: r.score,
		tracks: r.tracks,
		policy: { word2: "12", word3: "21", word4: "24" },
		reference: "S005 v5; independent frozen 12/21/24 policy",
	});
	console.log(JSON.stringify({ stage: "v5", score: r.score }));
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
	const oldOtherResearch = Object.fromEntries(
		Object.entries(research)
			.filter(([k]) => k !== ID)
			.map(([k, v]) => [k, digest(v)]),
	);
	const oldOtherCkt = Object.fromEntries(
		Object.entries(data.cktV52.schemes)
			.filter(([k]) => k !== ID)
			.map(([k, v]) => [k, digest(v)]),
	);
	const oldOther61 = Object.fromEntries(
		Object.entries(data.cktV61.schemes)
			.filter(([k]) => k !== ID)
			.map(([k, v]) => [k, digest(v)]),
	);
	assert(research[ID] && data.cktV52.schemes[ID] && data.cktV61.schemes[ID]);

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

	for (const [k, h] of Object.entries(oldTop)) assert.equal(digest(data[k]), h);
	for (const [k, h] of Object.entries(oldOtherResearch)) assert.equal(digest(research[k]), h);
	for (const [k, h] of Object.entries(oldOtherCkt)) assert.equal(digest(data.cktV52.schemes[k]), h);
	for (const [k, h] of Object.entries(oldOther61)) assert.equal(digest(data.cktV61.schemes[k]), h);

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
		layoutId: n.layoutId,
		layoutHash: "2debfa9400679525",
		replacedPreviousLayoutId: n.publication.validation.replacedPreviousLayoutId,
		beforeSha256: manifest.beforeSha256,
		candidateSha256: hash(candidate),
		configSha256: hash(CONFIG),
		scores: {
			v5: n.ckt.v5.score,
			v51: n.ckt.v51.score,
			v52: n.ckt.v52.score,
			v52_5x: n.ckt.v52.scenarios[5],
			v61: n.ckt.v61.score,
			v61_5x: n.ckt.v61.scenarios["5"],
			latestV5: n.publication.validation.latestUpstreamV5.score1x,
			latestV5_5x: n.publication.validation.latestUpstreamV5.scenarios["5"],
			ensembleV5: n.columns.ensemble.v5,
			ensembleV6: n.columns.ensemble.v6,
			lu: n.columns.rules.lu.score,
			fa: n.columns.rules.fa.score,
			macroDaily: n.macro["daily|native-punctuation"].score,
			macroDailyHanzi: n.macro["daily|hanzi-only"].score,
			collisionCrossAffected: n.columns.collision.fiveCutAverageCrossAffectedRate,
		},
		policy: n.contract.wordAuxiliaryPolicy,
		rows: rows.length,
		occupiedBuckets: n.inventory.occupiedBuckets,
		preservedTopHashes: oldTop,
		preservedOtherResearchCount: Object.keys(oldOtherResearch).length,
		sharedPoolPrefix: { count: poolCount, sha256: poolHash },
	});
	console.log(
		JSON.stringify({
			stage: "staged",
			id: ID,
			layoutId: n.layoutId,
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
	fs.copyFileSync(candidate, HTML + ".2deb.tmp");
	fs.renameSync(HTML + ".2deb.tmp", HTML);
	write(PUB_NOTE, { ...p, installedSha256: hash(HTML) });
	console.log(JSON.stringify({ stage: "installed", sha256: hash(HTML) }));
}

if (require.main === module) {
	const phase = process.argv[2];
	if (phase === "prepare") prepare();
	else if (phase === "v51") legacy(false);
	else if (phase === "v52") legacy(true);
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
module.exports = { ID, WORK, CONFIG };
