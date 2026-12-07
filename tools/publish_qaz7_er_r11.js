"use strict";
// One-layout, staged R11 publication. Each expensive score is a separate process.
const fs = require("node:fs"),
	path = require("node:path"),
	zlib = require("node:zlib"),
	crypto = require("node:crypto"),
	assert = require("node:assert/strict"),
	cp = require("node:child_process");
const ROOT = path.resolve(__dirname, ".."),
	SNOW = "D:/C2D/Documents/rime-snow-pinyin";
const CONFIG = path.join(ROOT, "research/config/toned-2126-qaz7-m15-er.json");
const WORK = path.join(ROOT, "research/.cache/qaz7-er-r11");
const HTML = path.join(ROOT, "a7_CKT_R11.html");
const spec = JSON.parse(fs.readFileSync(CONFIG, "utf8"));
const read = (p) => JSON.parse(fs.readFileSync(p, "utf8"));
const write = (p, v) => fs.writeFileSync(p, JSON.stringify(v) + "\n");
const hash = (p) =>
	crypto.createHash("sha256").update(fs.readFileSync(p)).digest("hex");
const hashObject = (v) =>
	crypto.createHash("sha256").update(JSON.stringify(v)).digest("hex");
const kinds = ["character", "word2", "word3", "word4"];
function wire() {
	let html = fs.readFileSync(HTML, "utf8");
	const tag = html.indexOf('<script id="payload"'),
		start = html.indexOf(">", tag) + 1,
		end = html.indexOf("</script>", start);
	assert(tag >= 0 && end > start);
	const data = JSON.parse(
		zlib.gunzipSync(Buffer.from(html.slice(start, end), "base64")),
	);
	return { html, start, end, data };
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
	const w = wire(),
		parent = w.data.tonedContractBenchmark.schemes.research[spec.parent];
	assert(parent);
	const byToken = new Map(
		spec.tokenKeys.map((p, i) => [
			p,
			spec.state.firstKeys[spec.tokenAtoms[i]] +
				spec.state.groupKeys[spec.contract.toneRowsByTone[p.at(-1)]][
					spec.state.partition[spec.tokenRoots[i]]
				],
		]),
	);
	const inventory = require("../research/config/ckt-v51-toned-2121-seeds.json"),
		decomp = new Map(inventory.decomposition.map((d) => [d.pinyin, d]));
	const rootOf = (d) => (d.rhymeBody === "_" ? d.fullFinal : d.rhymeBody);
	const fixture = {
		layoutId: spec.id,
		pinyin: w.data.pinyin,
		toneKeysByTone: "IEUAO",
		shapeKeysByMeaning: "AEUIO",
		soundKeys: "BCDFGHJKLMNPQRSTVWXYZ",
		tonedCodes: w.data.pinyin.map((p) =>
			[1, 2, 3, 4, 5].map((t) => byToken.get(p + t) || null),
		),
	};
	const {
		marsFirstAtom,
		marsFirstAtomInitial,
	} = require("./mars_toned_factorization");
	const atoms = new Map();
	fixture.pinyin.forEach((p, i) => {
		if (!fixture.tonedCodes[i].some(Boolean)) return;
		const name = marsFirstAtom(p);
		if (!atoms.has(name))
			atoms.set(name, {
				name,
				initial: marsFirstAtomInitial(name),
				pinyin: [],
			});
		atoms.get(name).pinyin.push(i);
	});
	fixture.atoms = [...atoms.values()];
	fixture.rhymeAtoms = Array.from({ length: 10 }, (_, g) => {
		const roots = spec.roots.filter((_, i) => spec.state.partition[i] === g),
			finals = [
				...new Set(
					inventory.decomposition
						.filter((d) => roots.includes(rootOf(d)))
						.map((d) => d.fullFinal),
				),
			].sort();
		return {
			name: roots.join("-"),
			roots,
			finals,
			pinyin: fixture.pinyin.flatMap((p, i) =>
				roots.includes(
					rootOf(decomp.get(p) || { rhymeBody: "?", fullFinal: "?" }),
				)
					? [i]
					: [],
			),
		};
	});
	const changed = [];
	for (let i = 0; i < fixture.pinyin.length; i++)
		for (let t = 0; t < 5; t++)
			if (fixture.tonedCodes[i][t] !== parent.tonedCodes[i][t])
				changed.push({
					pinyin: fixture.pinyin[i],
					tone: t + 1,
					before: parent.tonedCodes[i][t],
					after: fixture.tonedCodes[i][t],
				});
	assert(changed.length > 0 && changed.every((x) => x.pinyin === "er"));
	assert.deepEqual(
		fixture.tonedCodes.map((r) => r.map((c) => c?.[0] || null)),
		parent.tonedCodes.map((r) => r.map((c) => c?.[0] || null)),
	);
	const native = {
		version: "qaz7-er-r11-v1",
		id: spec.id,
		name: spec.name,
		layoutId: spec.id,
		publication: {
			research: true,
			source: path.relative(ROOT, CONFIG).replaceAll("\\", "/"),
			sourceSha256: hash(CONFIG),
			parent: spec.parent,
			rhymeGroups: fixture.rhymeAtoms.map((a) => ({
				roots: a.roots,
				finals: a.finals,
			})),
			toneRowsByTone: spec.contract.toneRowsByTone,
			description:
				`保留 k→P、s→C、zh→K、ch→V、sh→S、AEO→R；只将 er 从 PHB 移入 QAZ。7 列，M=15/19，形辅序 ${Object.values(spec.contract.wordAuxiliaryPolicy).join('/')}；辅序按CKT6.1 v7大范围费用最小最大遗憾选择，布局非全局最优。`,
			policyAudit: {
				scope: "CKT6.1-v7-standard-word-auxiliary-144",
				policy: Object.values(spec.contract.wordAuxiliaryPolicy),
				selectionTarget: "CKT6.1-v7-4096-minimax-relative-regret",
				fullPolicies: spec.auxiliaryAudit?.policies || 1,
				broadRobustnessAudited: Boolean(spec.auxiliaryAudit),
				robustness: spec.auxiliaryAudit,
			},
			benchmarkComputedForPolicy: spec.contract.wordAuxiliaryPolicy,
			validation: { anchorsVerified: true, tolerance: 1e-9 },
		},
		contract: {
			...parent.contract,
			wordAuxiliaryPolicy: spec.contract.wordAuxiliaryPolicy,
		},
		tonedCodes: fixture.tonedCodes,
		filterRowColumns: parent.filterRowColumns,
		ckt: { v61: spec.ckt61 },
		inventory: {
			legalTonedSyllables: byToken.size,
			occupiedBuckets: new Set(byToken.values()).size,
			capacity: 546,
			emptyBuckets: 546 - new Set(byToken.values()).size,
			qzEmpty: ![...byToken.values()].includes("QZ"),
			zqEmpty: ![...byToken.values()].includes("ZQ"),
		},
	};
	const api = require("./score_snow_jiandao_toned_benchmark");
	native.keyboards = {
		soundKeys: fixture.soundKeys,
		...api.keyboardSemantics(fixture),
	};
	native.memory = require("./toned_memory_audit").tonedMemoryAudit(
		native,
		fixture.pinyin,
		inventory.decomposition,
	);
	assert.equal(native.memory.lower, 15);
	assert.equal(native.memory.guard, 19);
	assert.equal(native.memory.D, 2);
	assert.equal(native.memory.F, 0);
	const summary = read(path.join(SNOW, "output/ckt61-samecol-v7/summary.json"));
	native.ckt.v61.scenarios = spec.ckt61.scenarios || Object.fromEntries(
		summary.fixedPathCognitiveSensitivity
			.filter((r) => [1, 2, 3, 5].includes(r.multiplier))
			.map((r) => [r.multiplier, r.scores["s8_qaz7_m15_rp34__er_to_0"]]),
	);
	native.ckt.v61.reference =
		"经典键道／三拼，同参数两成员主分均值10；五轨四次幂；与本页四轨CKT5.2分开归一";
	native.ckt.v61.source =
		"rime-snow-pinyin/output/ckt61-samecol-v7/multiplier-replay.json";
	const parent61 = {
		...summary.finalists.find((c) => c.id === "s8_qaz7_m15_rp34"),
		scenarios: Object.fromEntries(
			summary.fixedPathCognitiveSensitivity
				.filter((r) => [1, 2, 3, 5].includes(r.multiplier))
				.map((r) => [r.multiplier, r.scores["s8_qaz7_m15_rp34"]]),
		),
	};
	write(path.join(WORK, "fixture.json"), fixture);
	write(path.join(WORK, "native-seed.json"), native);
	write(path.join(WORK, "macro-input.json"), {
		pinyin: w.data.pinyin,
		characters: w.data.characters,
		macroxue: w.data["macroxue"],
		parent: {
			tonedCodes: parent.tonedCodes,
			macro: parent.macro,
			collision: parent.columns.collision,
		},
	});
	write(path.join(WORK, "manifest.json"), {
		htmlBeforeSha256: hash(HTML),
		configSha256: hash(CONFIG),
		changed,
		parent61,
	});
	const base = cp.execFileSync(
		"git",
		[
			"show",
			"5607667979906e299c6983bf60de6bf0cb61a79d:snow_pinyin.base.dict.yaml",
		],
		{ cwd: SNOW, maxBuffer: 40 * 1024 * 1024 },
	);
	assert.equal(
		crypto
			.createHash("sha256")
			.update(base.toString("utf8").replace(/\r?\n/g, "\r\n"))
			.digest("hex"),
		"fbb591096db8521012220b80cf3730ed72e94c32dc9c92b4e01e0cf14298e4be",
	);
	fs.writeFileSync(path.join(WORK, "base.dict.yaml"), base);
	write(path.join(WORK, "references.json"), w.data.cktV52.references);
	console.log(
		JSON.stringify({
			stage: "prepare",
			changed,
			memory: native.memory.lower,
			peakMiB: process.resourceUsage().maxRSS / 1024,
		}),
	);
}
function score(version) {
	const data = core(),
		fixture = read(path.join(WORK, "fixture.json"));
	const scorer = require("./score_completion_ckt_v4"),
		toned = require("./score_toned_2121_ckt_v51"),
		exp = require("./explore_toned_2126"),
		model = require("./ckt_v4_model"),
		api = require("./score_snow_jiandao_toned_benchmark");
	const { blockErrorMotor } = require("./ckt_block_error");
	const snapshot = read(
		path.join(ROOT, "tools/ckt_v4_upstream_role_tables.json"),
	);
	const errors = read(
		path.join(
			SNOW,
			"output/ckt61-prediction-audit/rebuilt-errors/error-profile-all-roles.json",
		),
	);
	const motor = model.projectedMotor(
		version === "v52"
			? blockErrorMotor(snapshot, errors)
			: model.upstreamMotor(snapshot),
		snapshot.keys,
		data.ckt.calibration.extension_maps,
	);
	const words = scorer.multiwords(
			path.join(WORK, "base.dict.yaml"),
			data,
			0.99,
		),
		{ layout, inventory } = api.fixtureAdapter(fixture, data);
	const adapted = exp.adaptWords(layout, inventory.tokenKeys, data, words),
		{ buildRowsForOrder } = require(
			path.join(SNOW, "scripts/research/evaluate_ckt_v4_word_aux_order.js"),
		);
	let chars = toned.buildCharacterRows(layout, inventory, data, "IEUAO");
	let wordRows = Object.entries(spec.contract.wordAuxiliaryPolicy).flatMap(
		([k, p]) =>
			buildRowsForOrder(
				{ capacity: [21, 26], codeList: layout.tonedCodes, tone: "IEUAO" },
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
	const { summarize } = require(
		path.join(SNOW, "scripts/research/evaluate_ckt51_aux_order.js"),
	);
	const tracks = Object.fromEntries(
		kinds.map((k) => [k, summarize(outcomes.filter((o) => o.kind === k))]),
	);
	const references = read(path.join(WORK, "references.json")),
		score = toned.normalizedScore(tracks, references[version].keytao);
	if (version === "v52" && Object.values(spec.contract.wordAuxiliaryPolicy).join('/') === (spec.expectedLegacyPolicy || '21/12/23'))
		assert(Math.abs(score - spec.expectedLegacy.score) < 1e-9);
	const aggregate = api.weightedAggregate(tracks, [
		"motorUpperMs",
		"effectiveMs",
		"firstAuxRate",
		"secondAuxRate",
		"thirdAuxRate",
		"selectionRate",
		"meanRejectedCandidates",
		"meanPageActions",
		"meanKeys",
	]);
	aggregate.cognitiveMs = aggregate.effectiveMs - aggregate.motorUpperMs;
	const scenarios = Object.fromEntries(
		[1, 2, 3, 5].map((f) => {
			let sum = 0;
			for (let i = 0; i < 4; i++) {
				const t = tracks[kinds[i]],
					r = references[version].keytao[kinds[i]],
					cost = (x) => x.motorUpperMs + f * (x.effectiveMs - x.motorUpperMs);
				sum += [1, 3, 1, 1][i] * (cost(t) / cost(r)) ** 4;
			}
			return [f, 10 * (sum / 6) ** 0.25];
		}),
	);
	const result = {
		score,
		tracks,
		aggregate,
		scenarios,
		policy: spec.contract.wordAuxiliaryPolicy,
		reference:
			"S005 shape-only " +
			version +
			"; frozen historical base, native21x26 routing",
	};
	if (version === "v52") {
		result.doubleScore = scenarios[2];
		result.ergonomics = api.loadSummary(outcomes);
		const filterRows = api.filterRows(outcomes, fixture, data, words);
		const byToken = new Map(
			inventory.tokenKeys.map((p, i) => [p, layout.tonedCodes[i]]),
		);
		for (const row of filterRows)
			if (row[5] === "word3")
				row[2] += byToken.get(row[1].split(" ")[2].replace(/0$/, "5"))[1];
		write(path.join(WORK, "filter-rows.json"), filterRows);
	}
	write(path.join(WORK, version + ".json"), result);
	console.log(
		JSON.stringify({
			stage: version,
			score,
			scenarios,
			peakMiB: process.resourceUsage().maxRSS / 1024,
		}),
	);
}
function finish() {
	const native = read(path.join(WORK, "native-seed.json")),
		v51 = read(path.join(WORK, "v51.json")),
		v52 = read(path.join(WORK, "v52.json"));
	native.ckt.v51 = v51;
	native.ckt.v52 = v52;
	native.ckt.aggregateV51 = v51.aggregate;
	native.ckt.aggregateV52 = v52.aggregate;
	native.ergonomics = v52.ergonomics;
	assert(native.ergonomics.rightPinkyPeak4NativeTracks.value<=0.05094640904824553,'selected auxiliary policy exceeds the original P-key limit');
	delete native.ckt.v52.ergonomics;
	native.publication.policyAudit.defaultScore = v52.score;
	native.publication.policyAudit.doubleScore = v52.doubleScore;
	if (fs.existsSync(path.join(WORK, "v5.json")))
		native.ckt.v5 = read(path.join(WORK, "v5.json"));
	if (native.ckt.v5) native.ckt.v5.reference='S005 v5; native21x26 routing, declared selected word policy';
	if (fs.existsSync(path.join(WORK, "extras.json"))) {
		const extras = read(path.join(WORK, "extras.json"));
		native.macro = extras.macro;
		native.columns = read(path.join(WORK, "columns.json"));
		native.columns.collision = extras.collision;
		native.publication.validation.macroParentControl =
			extras.macroParentControl;
		native.publication.validation.collisionParentControl =
			extras.collisionParentControl;
	}
	write(path.join(WORK, "native.json"), native);
	console.log(JSON.stringify({ stage: "finish", id: native.id }));
}
function columns() {
	const w = wire(),
		data = w.data;
	delete data.tonedContractBenchmark;
	delete data.tonedFilterRowPool;
	delete data.cktV52.schemes;
	const html = w.html.slice(0, w.start) + w.html.slice(w.end);
	w.html = null;
	if (global.gc) global.gc();
	const native = read(path.join(WORK, "native.json")),
		scorer = require("./score_completion_ckt_v4"),
		toned = require("./score_toned_2121_ckt_v51");
	const baseDictPath = path.join(WORK, "base.dict.yaml"),
		words = scorer.multiwords(baseDictPath, data, 0.99),
		motor = toned.projectedMotor(data);
	const result = require("./score_toned_benchmark_columns").buildTonedColumns({
		html,
		data,
		native,
		snow: SNOW,
		words,
		motor,
		baseDictPath,
	});
	write(path.join(WORK, "columns.json"), result);
	console.log(
		JSON.stringify({
			stage: "columns",
			ensemble: result.ensemble,
			peakMiB: process.resourceUsage().maxRSS / 1024,
		}),
	);
}
function v5() {
	const data = core(),
		scorer = require("./score_completion_ckt_v4"),
		toned = require("./score_toned_2121_ckt_v51"),
		api = require("./score_snow_jiandao_toned_benchmark"),
		model = require("./ckt_v4_model");
	if (global.gc) global.gc();
	const words = scorer.multiwords(
			path.join(WORK, "base.dict.yaml"),
			data,
			0.99,
		),
		motor = toned.projectedMotor(data),
		strokes = scorer.strokeOptions(
			path.join(SNOW, "rime-stroke/stroke.dict.yaml"),
		);
	const reference = api.v5Reference({
			data,
			words,
			strokes,
			motor,
			snow: SNOW,
		}),
		old = read(path.join(WORK, "v51.json")).tracks;
	// v5 and v5.1 select the same terminals, but v5 has its own normalization/reference.
	// Preserve v5's summary fields directly from the independently evaluated v5.1 terminal statistics.
	const tracks = Object.fromEntries(
		kinds.map((k) => [
			k,
			{
				...old[k],
				cognitiveMs: old[k].effectiveMs - old[k].motorUpperMs,
				meanTerminalRank: 1 + old[k].meanRejectedCandidates,
			},
		]),
	);
	write(path.join(WORK, "v5.json"), {
		score: toned.normalizedScore(tracks, reference),
		tracks,
		policy: spec.contract.wordAuxiliaryPolicy,
		reference: "S005 v5; native21x26 routing, declared selected word policy",
	});
	console.log(
		JSON.stringify({
			stage: "v5",
			score: toned.normalizedScore(tracks, reference),
			peakMiB: process.resourceUsage().maxRSS / 1024,
		}),
	);
}
function detailUI() {
	return `<script id="qaz7-er-v61-detail">\n(function(){const base=snowJiandaoPolicyPanel;snowJiandaoPolicyPanel=function(native){const old=base(native),c=native.ckt?.v61;if(native.id!=='T2126-QAZ7-M15-RP34-ER'||!c?.scenarios)return old;return old+'<section class="card" data-ckt61-v7="'+esc(native.id)+'"><h3>CKT 6.1 v7 · 五轨复评</h3><p>经典键道／三拼的同参数主分均值为10；五轨四次幂。下表倍数统一放大加辅、选重、扫描、翻页费用；与本页四轨CKT5.2分开归一，不能跨版本直接比较数值。</p>'+uxTable(['费用倍数','本候选 CKT 6.1 v7','原 RP34 的 v7'],[1,2,3,5].map(f=>[String(f)+'×',num(c.scenarios[f],9),num(c.parentScenarios[f],9)]),[],'qaz7-er-v61')+'<p>保留原声母 k→P、s→C，只将 er 从 PHB 移入 QAZ。标准形辅序：'+esc(Object.values(native.contract.wordAuxiliaryPolicy).join('/'))+'。144 种辅序、4096 点费用网格；按最大相对遗憾值选择，平均排名也最低。该布局尚未证明全局最优。</p></section>'}})();\n</script>`;
}
async function stage() {
	const manifest = read(path.join(WORK, "manifest.json"));
	assert.equal(
		hash(HTML),
		manifest.htmlBeforeSha256,
		"HTML changed since preparation",
	);
	assert.equal(hash(CONFIG), manifest.configSha256);
	const w = wire(),
		data = w.data,
		native = read(path.join(WORK, "native.json"));
	assert(
		native.ckt.v5 && native.columns?.collision && native.macro,
		"incomplete score columns",
	);
	assert.equal(native.columns.tonedCodesSha256, hashObject(native.tonedCodes));
	assert.deepEqual(native.ckt.v51.policy,native.contract.wordAuxiliaryPolicy,'stale v5.1 policy');
	assert.deepEqual(native.ckt.v52.policy,native.contract.wordAuxiliaryPolicy,'stale v5.2 policy');
	assert.deepEqual(native.columns.completion.adaptation.wordAuxiliaryPolicy,native.contract.wordAuxiliaryPolicy,'stale completion-column policy');
	const nativeRows = read(path.join(WORK, "filter-rows.json"));
	assert.equal(nativeRows.length, 289644);
	const { encodeTonedFilterPackedV2 } = require("./toned_filter_payload");
	const pool = data.tonedFilterRowPool;
	assert.equal(pool.version, 1);
	const index = new Map(pool.rows.map((r, i) => [JSON.stringify(r), i]));
	native.filterRowsPacked = encodeTonedFilterPackedV2(nativeRows, pool, index);
	const { describe } = require("./score_ckt_v52"),
		refs = read(path.join(WORK, "references.json"));
	const routes = {
		keytao: Object.fromEntries(
			kinds.map((kind) => {
				const rows = nativeRows.filter((r) => r[5] === kind);
				return [
					kind,
					{
						nativeContract: native.contract.main,
						mainLengths: [...new Set(rows.map((r) => r[2].length))].sort(),
						terminalLengths: [...new Set(rows.map((r) => r[3].length))].sort(),
						policy:
							kind === "character"
								? "two shape strokes"
								: native.contract.wordAuxiliaryPolicy[kind],
					},
				];
			}),
		),
	};
	const record = {
		id: native.id,
		name: native.name,
		kind: "tone-in-main",
		contract: {
			...native.contract,
			routes,
			reference: native.ckt.v51.reference,
		},
		v51: describe(
			{ keytao: native.ckt.v51.tracks },
			{ keytao: refs.v51.keytao },
		),
		v52: describe(
			{ keytao: native.ckt.v52.tracks },
			{ keytao: refs.v52.keytao },
		),
	};
	assert(Math.abs(record.v52.score - native.ckt.v52.score) < 1e-9);
	native.ckt.v61.parentScenarios = manifest.parent61.scenarios;
	const research = data.tonedContractBenchmark.schemes.research;
	const replacing = Boolean(research[native.id]);
	if (replacing) assert.deepEqual(research[native.id].tonedCodes,native.tonedCodes,'only updating this physical layout auxiliary policy is allowed');
	// Only these two scheme records and the shared wire pool are extended; no existing score is replaced.
	const oldResearchHashes = Object.fromEntries(
		Object.entries(research).filter(([k])=>k!==native.id).map(([k, v]) => [k, hashObject(v)]),
	);
	const oldRecordHashes = Object.fromEntries(
		Object.entries(data.cktV52.schemes).filter(([k])=>k!==native.id).map(([k, v]) => [k, hashObject(v)]),
	);
	research[native.id] = native;
	data.cktV52.schemes[native.id] = record;
	if (data.cktV52.counts && !replacing) {
		data.cktV52.counts.toned++;
		data.cktV52.counts.total++;
	}
	for (const [k, h] of Object.entries(oldResearchHashes))
		assert.equal(hashObject(research[k]), h);
	for (const [k, h] of Object.entries(oldRecordHashes))
		assert.equal(hashObject(data.cktV52.schemes[k]), h);
	const raw = path.join(WORK, "payload.json"),
		fd = fs.openSync(raw, "w");
	fs.writeSync(fd, "{");
	let first = true;
	for (const [key, value] of Object.entries(data)) {
		if (!first) fs.writeSync(fd, ",");
		first = false;
		fs.writeSync(fd, JSON.stringify(key) + ":");
		fs.writeSync(fd, JSON.stringify(value));
	}
	fs.writeSync(fd, "}");
	fs.closeSync(fd);
	await require("node:stream/promises").pipeline(
		fs.createReadStream(raw),
		zlib.createGzip({ level: 6, mtime: 0 }),
		fs.createWriteStream(path.join(WORK, "payload.gz")),
	);
	let suffix = w.html.slice(w.end).replace(/<script id="qaz7-er-v61-detail">[\s\S]*?<\/script>\n?/u,''),
		ui = detailUI(),
		end = suffix.lastIndexOf("</body>");
	assert(end >= 0);
	suffix = suffix.slice(0, end) + ui + "\n" + suffix.slice(end);
	const candidate = path.join(WORK, "candidate.html");
	const target = fs.openSync(candidate, "w");
	fs.writeSync(target, w.html.slice(0, w.start));
	fs.writeSync(
		target,
		fs.readFileSync(path.join(WORK, "payload.gz")).toString("base64"),
	);
	fs.writeSync(target, suffix);
	fs.closeSync(target);
	write(path.join(WORK, "publication.json"), {
		id: native.id,
		configSha256: hash(CONFIG),
		beforeSha256: manifest.htmlBeforeSha256,
		candidateSha256: hash(candidate),
		existingResearchHashes: oldResearchHashes,
		existingCktHashes: oldRecordHashes,
		rows: nativeRows.length,
		score: native.ckt.v52.score,
		v61: native.ckt.v61.scenarios,
	});
	console.log(
		JSON.stringify({
			stage: "staged",
			candidate,
			score: native.ckt.v52.score,
			peakMiB: process.resourceUsage().maxRSS / 1024,
		}),
	);
}
function install() {
	const publication = read(path.join(WORK, "publication.json")),
		verified = read(path.join(WORK, "browser.json")),
		candidate = path.join(WORK, "candidate.html");
	assert.equal(
		hash(HTML),
		publication.beforeSha256,
		"HTML changed before install",
	);
	assert.equal(hash(candidate), publication.candidateSha256);
	assert.equal(verified.htmlSha256, publication.candidateSha256);
	assert.equal(verified.errors.length, 0);
	assert.equal(verified.id, spec.id);
	const backup = path.join(WORK, publication.beforeSha256+'.before.html');
	if (!fs.existsSync(backup)) fs.copyFileSync(HTML, backup);
	assert.equal(hash(backup), publication.beforeSha256);
	fs.copyFileSync(candidate, HTML + ".qaz7-er.tmp");
	fs.renameSync(HTML + ".qaz7-er.tmp", HTML);
	assert.equal(hash(HTML), publication.candidateSha256);
	write(
		path.join(ROOT, "research/notes/2026-12-07-qaz7-er-r11-publication.json"),
		{ ...publication, browser: verified },
	);
	console.log(
		JSON.stringify({ stage: "installed", html: HTML, sha256: hash(HTML) }),
	);
}
if (require.main === module) {
	const phase = process.argv[2];
	if (phase === "prepare") prepare();
	else if (["v51", "v52"].includes(phase)) score(phase);
	else if (phase === "finish") finish();
	else if (phase === "columns") columns();
	else if (phase === "v5") v5();
	else if (phase === "stage")
		stage().catch((e) => {
			console.error(e);
			process.exitCode = 1;
		});
	else if (phase === "install") install();
	else
		throw Error(
			"expected prepare, v51, v52, v5, finish, columns, stage or install",
		);
}
module.exports = { detailUI };
