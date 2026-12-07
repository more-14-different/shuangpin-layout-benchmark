"use strict";
// Add one verified tone-in-main layout; never overwrite existing scheme records.
const fs = require("node:fs"),
	path = require("node:path"),
	zlib = require("node:zlib"),
	crypto = require("node:crypto"),
	assert = require("node:assert/strict"),
	cp = require("node:child_process");
const ROOT = path.resolve(__dirname, ".."),
	SNOW = "D:/C2D/Documents/rime-snow-pinyin";
const HTML = path.join(ROOT, "a7_CKT_R11.html"),
	WORK = path.join(ROOT, "research/.cache/wsx4-nv-qr-r11"),
	CONFIG = path.join(ROOT, "research/config/toned-2121-wsx4-nv-qr.json");
const SOURCE = path.join(SNOW, "output/ckt61-wsx4-fivefold-v7"),
	ID = "T2121-WSX4-G8-M15-NV-QR",
	LAYOUT = "WSX4-LOCAL-3adc870fdde4",
	PARENT = "T2121-WSX4-G8-M15-BP",
	KINDS = ["character", "word2", "word3", "word4"];
const read = (p) => JSON.parse(fs.readFileSync(p, "utf8")),
	write = (p, v) => fs.writeFileSync(p, JSON.stringify(v) + "\n");
const digest = (v) =>
		crypto
			.createHash("sha256")
			.update(
				typeof v === "string" || Buffer.isBuffer(v) ? v : JSON.stringify(v),
			)
			.digest("hex"),
	hash = (p) => digest(fs.readFileSync(p));
function wire() {
	const html = fs.readFileSync(HTML, "utf8"),
		tag = html.indexOf('<script id="payload"'),
		start = html.indexOf(">", tag) + 1,
		end = html.indexOf("</script>", start);
	assert(tag >= 0 && end > start);
	return {
		html,
		start,
		end,
		data: JSON.parse(
			zlib.gunzipSync(Buffer.from(html.slice(start, end), "base64")),
		),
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
	const w = wire(),
		data = w.data,
		parent = data.tonedContractBenchmark.schemes.research[PARENT];
	assert(parent);
	assert(
		!data.tonedContractBenchmark.schemes.research[ID],
		"already installed; use verify",
	);
	const layouts = read(path.join(SOURCE, "layouts.json")),
		selected = layouts.layouts.find((r) => r.id === LAYOUT),
		audit = read(path.join(SOURCE, LAYOUT + ".policy-audit.json")),
		policies = read(path.join(SOURCE, "policies", LAYOUT + ".json")),
		row = policies.rows.find((r) => r.key === audit.robust.key);
	assert.equal(policies.rows.length, 144);
	assert.equal(audit.robust.key, "21/231/14");
	assert(Math.abs(row.score - 9.104904989764613) < 1e-12);
	assert.equal(
		hash(path.join(SOURCE, "policies", LAYOUT + ".json")),
		audit.sourceSha256,
	);
	for (const kind of ["single", "word"]) {
		const a = read(
			path.join(
				SOURCE,
				"native",
				LAYOUT + "__policy-21-231-14",
				kind + ".json",
			),
		);
		assert.equal(a.mismatches.length, 0);
		assert.equal(a.cases.length, kind === "single" ? 128 : 512);
	}
	const dataset = read(
			path.join(SNOW, "output/ckt61-samecol-2121-v7/dataset.json"),
		),
		s = selected.state;
	const byToken = new Map(
		dataset.tokenKeys.map((p, i) => [
			p,
			s.firstKeys[dataset.tokenAtoms[i]] +
				s.groupKeys[dataset.tokenRows[i]][s.partition[dataset.tokenRoots[i]]],
		]),
	);
	const inventory = require("../research/config/ckt-v51-toned-2121-seeds.json"),
		decomp = new Map(inventory.decomposition.map((d) => [d.pinyin, d])),
		rootOf = (d) => (d.rhymeBody === "_" ? d.fullFinal : d.rhymeBody);
	const fixture = {
		layoutId: LAYOUT,
		pinyin: data.pinyin,
		toneKeysByTone: "IVUAO",
		shapeKeysByMeaning: "AVUIO",
		soundKeys: "BCDEFGHJKLMNPQRSTWXYZ",
		tonedCodes: data.pinyin.map((p) =>
			[1, 2, 3, 4, 5].map((t) => byToken.get(p + t) || null),
		),
	};
	const {
			marsFirstAtom,
			marsFirstAtomInitial,
		} = require("./mars_toned_factorization"),
		atoms = new Map();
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
	fixture.rhymeAtoms = Array.from({ length: 8 }, (_, g) => {
		const roots = dataset.roots.filter((_, i) => s.partition[i] === g),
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
	const replay = read(
		path.join(SOURCE, "multiplier-replay.json"),
	).records.filter((r) => r.id === LAYOUT);
	assert.equal(replay.length, 4);
	for (const r of replay)
		assert(Math.abs(r.score - audit.uniform[r.factor]) < 1e-10);
	const v61 = {
		version: "ckt61-progressive-annealing-v7",
		correction: "pair-reading-merge",
		profile: "21x21-toned",
		score: row.score,
		policy: row.policy,
		scenarios: audit.uniform,
		q: policies.references.q,
		tracks: row.tracks,
		feeComponents: row.feeComponents,
		costs: row.tracks.map((t) => (t.motor + t.cognitive) / t.mass),
		source:
			"rime-snow-pinyin/output/ckt61-wsx4-fivefold-v7/policies/" +
			LAYOUT +
			".json",
		sourceSha256: audit.sourceSha256,
		exeHash: policies.exeHash,
		reference: "经典键道／三拼，同口径同参数均值10；五轨四次幂",
	};
	const baseline = audit.ranking.find((r) => r.key === policies.baselinePolicy),
		robustness = {
			policies: 144,
			scenarioPoints: 4096,
			multipliers: [1, 2, 3, 5],
			selectionCriterion:
				"minimize maximum within-layout relative regret, then mean relative regret",
			selected: audit.robust,
			baseline,
		};
	const spec = {
		version: "wsx4-nv-qr-r11-v1",
		id: ID,
		layoutId: LAYOUT,
		parent: PARENT,
		name: "21×21 WSX四列 · n/v联动 QR型",
		state: s,
		memory: selected.memory,
		shapeKeysByMeaning: "AVUIO",
		toneKeysByTone: "IVUAO",
		toneDigitsByShapeMeaning: "42310",
		toneRowsByTone: dataset.routing.toneRows,
		wordAuxiliaryPolicy: row.policy,
		ckt61: v61,
		auxiliaryAudit: robustness,
		sourceRevision: "b0609675e688728338fb1304dbe7a909f5563f33",
		primaryCommit: cp
			.execFileSync("git", ["rev-parse", "HEAD"], {
				cwd: SNOW,
				encoding: "utf8",
			})
			.trim(),
		sourceHashes: Object.fromEntries(
			[
				"layouts.json",
				LAYOUT + ".policy-audit.json",
				"multiplier-replay.json",
				"manifest.json",
			].map((p) => [p, hash(path.join(SOURCE, p))]),
		),
	};
	write(CONFIG, spec);
	const occupied = new Set(fixture.tonedCodes.flat().filter(Boolean));
	const native = {
		version: "tone-in-main-2121-qr-v1",
		id: ID,
		name: spec.name,
		layoutId: LAYOUT,
		contract: {
			...parent.contract,
			capacity: [21, 21],
			rowCounts: [7, 8, 6],
			wordAuxiliaryPolicy: row.policy,
		},
		tonedCodes: fixture.tonedCodes,
		filterRowColumns: parent.filterRowColumns,
		ckt: { v61 },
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
			rhymeGroups: fixture.rhymeAtoms.map((a) => ({
				roots: a.roots,
				finals: a.finals,
			})),
			toneRowsByTone: spec.toneRowsByTone,
			description:
				"WSX/EDC/TGB/YHN 四列，M=15/20、D=2。相对原 wsx4_m15_bp_9175：k→S、p→C，er/v→EDC、n→RKM，再交换四声韵键 Q/R。形辅序 21/231/14；按144辅序×4096费用情景的最大相对遗憾选择。5倍成本导向的有限局部候选，未证明全局最优。",
			benchmarkComputedForPolicy: row.policy,
			policyAudit: {
				scope: "CKT6.1-v7-standard-word-auxiliary-144",
				policy: Object.values(row.policy),
				selectionTarget: "CKT6.1-v7-4096-minimax-relative-regret",
				fullPolicies: 144,
				broadRobustnessAudited: true,
				robustness,
			},
			validation: {
				v61NativeCases: 640,
				v61NativeMismatches: 0,
				v61MultiplierReplay: 4,
			},
			historicalV7Ergonomics: {
				rightPinky: selected.rightPinkyHistorical,
				leftPinky: selected.leftPinkyHistorical,
				v7RightPinkyByTrack: selected.v7RightPinkyByTrack,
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
	const triples = new Set(
		fixture.rhymeAtoms.map((_, g) => s.groupKeys.map((r) => r[g]).join("")),
	);
	for (const col of ["WSX", "EDC", "TGB", "YHN"]) assert(triples.has(col));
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
	fs.copyFileSync(
		path.join(ROOT, "research/.cache/wsx4-m15-policy-r11/base.dict.yaml"),
		path.join(WORK, "base.dict.yaml"),
	);
	assert.equal(
		digest(
			fs
				.readFileSync(path.join(WORK, "base.dict.yaml"), "utf8")
				.replace(/\r?\n/g, "\r\n"),
		),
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
			policy: row.policy,
			occupied: occupied.size,
			peakMiB: process.resourceUsage().maxRSS / 1024,
		}),
	);
}
function legacy(block = false) {
	const data = core(),
		fixture = read(path.join(WORK, "fixture.json")),
		native = read(path.join(WORK, "native-seed.json")),
		api = require("./score_snow_jiandao_toned_benchmark"),
		toned = require("./score_toned_2121_ckt_v51"),
		scorer = require("./score_completion_ckt_v4"),
		model = require("./ckt_v4_model"),
		v52 = require("./score_ckt_v52");
	const words = scorer.multiwords(
			path.join(WORK, "base.dict.yaml"),
			data,
			0.99,
		),
		{ layout, inventory } = api.fixtureAdapter(fixture, data),
		refs = read(path.join(WORK, "references.json")),
		snapshot = read(path.join(ROOT, "tools/ckt_v4_upstream_role_tables.json")),
		errors = read(
			path.join(
				SNOW,
				"output/ckt61-prediction-audit/rebuilt-errors/error-profile-all-roles.json",
			),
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
			summarize: require(
				path.join(SNOW, "scripts/research/evaluate_ckt51_aux_order.js"),
			).summarize,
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
					const t = result.tracks[KINDS[i]],
						r = refs.v52.keytao[KINDS[i]],
						cost = (x) => x.motorUpperMs + f * (x.effectiveMs - x.motorUpperMs);
					sum += [1, 3, 1, 1][i] * (cost(t) / cost(r)) ** 4;
				}
				return [f, 10 * (sum / 6) ** 0.25];
			}),
		);
		record.doubleScore = record.scenarios[2];
		write(
			path.join(WORK, "filter-rows.json"),
			api.filterRows(result.outcomes, fixture, data, words),
		);
	}
	write(path.join(WORK, block ? "v52.json" : "v51.json"), record);
	console.log(
		JSON.stringify({
			stage: block ? "v52" : "v51",
			score: record.score,
			peakMiB: process.resourceUsage().maxRSS / 1024,
		}),
	);
}
function v5() {
	const data = core(),
		api = require("./score_snow_jiandao_toned_benchmark"),
		scorer = require("./score_completion_ckt_v4"),
		toned = require("./score_toned_2121_ckt_v51"),
		fixture = read(path.join(WORK, "fixture.json")),
		words = scorer.multiwords(path.join(WORK, "base.dict.yaml"), data, 0.99),
		motor = toned.projectedMotor(data),
		strokes = scorer.strokeOptions(
			path.join(SNOW, "rime-stroke/stroke.dict.yaml"),
		),
		reference = api.v5Reference({ data, words, strokes, motor, snow: SNOW }),
		{ layout, inventory } = api.fixtureAdapter(fixture, data),
		r = api.evaluateV5({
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
	console.log(
		JSON.stringify({
			stage: "v5",
			score: r.score,
			peakMiB: process.resourceUsage().maxRSS / 1024,
		}),
	);
}
function finish() {
	const n = read(path.join(WORK, "native-seed.json"));
	for (const k of ["v5", "v51", "v52"])
		n.ckt[k] = read(path.join(WORK, k + ".json"));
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
			v51: n.ckt.v51.score,
			v52: n.ckt.v52.score,
			v61: n.ckt.v61.score,
		}),
	);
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
		toned = require("./score_toned_2121_ckt_v51"),
		words = require("./score_completion_ckt_v4").multiwords(
			path.join(WORK, "base.dict.yaml"),
			data,
			0.99,
		),
		result = require("./score_toned_benchmark_columns").buildTonedColumns({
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
			peakMiB: process.resourceUsage().maxRSS / 1024,
		}),
	);
}
async function stage() {
	const manifest = read(path.join(WORK, "manifest.json"));
	assert.equal(
		hash(HTML),
		manifest.beforeSha256,
		"HTML changed since preparation",
	);
	assert.equal(hash(CONFIG), manifest.configSha256);
	const w = wire(),
		data = w.data,
		n = read(path.join(WORK, "native.json")),
		rows = read(path.join(WORK, "filter-rows.json")),
		refs = read(path.join(WORK, "references.json")),
		v52 = require("./score_ckt_v52");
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
						![
							"tonedContractBenchmark",
							"tonedFilterRowPool",
							"cktV52",
							"cktV61",
						].includes(k),
				)
				.map(([k, v]) => [k, digest(v)]),
		),
		research = data.tonedContractBenchmark.schemes.research,
		oldResearch = Object.fromEntries(
			Object.entries(research).map(([k, v]) => [k, digest(v)]),
		),
		oldCkt = Object.fromEntries(
			Object.entries(data.cktV52.schemes).map(([k, v]) => [k, digest(v)]),
		),
		old61 = Object.fromEntries(
			Object.entries(data.cktV61.schemes).map(([k, v]) => [k, digest(v)]),
		);
	assert(!research[ID] && !data.cktV52.schemes[ID] && !data.cktV61.schemes[ID]);
	const pool = data.tonedFilterRowPool,
		poolCount = pool.rows.length,
		poolHash = digest(pool.rows);
	n.filterRowsPacked =
		require("./toned_filter_payload").encodeTonedFilterPackedV2(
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
					policy:
						k === "character"
							? "two shape strokes"
							: n.contract.wordAuxiliaryPolicy[k],
				},
			]),
		),
	};
	const record = {
		id: ID,
		name: n.name,
		kind: "tone-in-main",
		contract: { ...n.contract, routes, reference: n.ckt.v51.reference },
		v51: v52.describe(
			{ keytao: n.ckt.v51.tracks },
			{ keytao: refs.v51.keytao },
		),
		v52: v52.describe(
			{ keytao: n.ckt.v52.tracks },
			{ keytao: refs.v52.keytao },
		),
	};
	assert(Math.abs(record.v52.score - n.ckt.v52.score) < 1e-9);
	research[ID] = n;
	data.cktV52.schemes[ID] = record;
	data.cktV61.schemes[ID] = n.ckt.v61;
	if (data.cktV52.counts) {
		data.cktV52.counts.toned++;
		data.cktV52.counts.total++;
	}
	for (const [k, h] of Object.entries(oldTop)) assert.equal(digest(data[k]), h);
	for (const [k, h] of Object.entries(oldResearch))
		assert.equal(digest(research[k]), h);
	for (const [k, h] of Object.entries(oldCkt))
		assert.equal(digest(data.cktV52.schemes[k]), h);
	for (const [k, h] of Object.entries(old61))
		assert.equal(digest(data.cktV61.schemes[k]), h);
	const raw = path.join(WORK, "payload.json"),
		fd = fs.openSync(raw, "w");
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
	const candidate = path.join(WORK, "candidate.html"),
		dest = fs.openSync(candidate, "w");
	fs.writeSync(dest, w.html.slice(0, w.start));
	fs.writeSync(
		dest,
		fs.readFileSync(path.join(WORK, "payload.gz")).toString("base64"),
	);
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
			peakMiB: process.resourceUsage().maxRSS / 1024,
		}),
	);
}
function install() {
	const p = read(path.join(WORK, "publication.json")),
		b = read(path.join(WORK, "browser.json")),
		candidate = path.join(WORK, "candidate.html");
	assert.equal(hash(HTML), p.beforeSha256);
	assert.equal(hash(CONFIG), p.configSha256);
	assert.equal(hash(candidate), p.candidateSha256);
	assert.equal(b.htmlSha256, p.candidateSha256);
	assert.equal(b.id, ID);
	assert.deepEqual(b.errors, []);
	const backup = path.join(WORK, p.beforeSha256 + ".before.html");
	if (!fs.existsSync(backup)) fs.copyFileSync(HTML, backup);
	assert.equal(hash(backup), p.beforeSha256);
	fs.copyFileSync(candidate, HTML + ".nv-qr.tmp");
	fs.renameSync(HTML + ".nv-qr.tmp", HTML);
	write(
		path.join(
			ROOT,
			"research/notes/2026-12-08-wsx4-nv-qr-r11-publication.json",
		),
		{ ...p, browser: b },
	);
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
module.exports = { ID, LAYOUT, WORK };
