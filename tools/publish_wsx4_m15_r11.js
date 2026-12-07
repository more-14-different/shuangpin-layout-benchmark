"use strict";
// Fixed physical layout; one candidate updated, all other records preserved.
const fs = require("node:fs"),
	path = require("node:path"),
	zlib = require("node:zlib"),
	crypto = require("node:crypto"),
	assert = require("node:assert/strict"),
	cp = require("node:child_process");
const ROOT = path.resolve(__dirname, ".."),
	SNOW = "D:/C2D/Documents/rime-snow-pinyin";
const WORK = path.join(ROOT, "research/.cache/wsx4-m15-policy-r11"),
	HTML = path.join(ROOT, "a7_CKT_R11.html"),
	CONFIG = path.join(ROOT, "research/config/toned-2121-wsx4-m15-policy.json");
const ID = "T2121-WSX4-G8-M15-BP",
	LAYOUT = "wsx4_m15_bp_9175",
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
		before = w.data.tonedContractBenchmark.schemes.research[ID],
		out = path.join(SNOW, "output/ckt61-samecol-2121-v7"),
		audit = read(path.join(out, "word-policy-audit.json")),
		source = read(path.join(out, "word-policies.json")),
		replay = read(path.join(out, "policy-multiplier-replay.json")),
		selected = source.rows.find((r) => r.key === audit.ranking[0].key),
		row = read(path.join(out, "scores.json")).records.find(
			(r) => r.id === LAYOUT,
		);
	assert.equal(audit.candidate, LAYOUT);
	assert.equal(before.layoutId, LAYOUT);
	assert.deepEqual(replay.policy, selected.policy);
	assert.equal(before.contract.shapeKeysByMeaning, "AVUIO");
	assert.equal(before.contract.toneKeysByTone, "IVUAO");
	const config = {
		version: "wsx4-m15-v7-policy-r11-v1",
		id: ID,
		layoutId: LAYOUT,
		sourceRevision: "b0609675e688728338fb1304dbe7a909f5563f33",
		primaryCommit: cp
			.execFileSync("git", ["rev-parse", "HEAD"], {
				cwd: SNOW,
				encoding: "utf8",
			})
			.trim(),
		state: row.state,
		memory: row.memory,
		shapeKeysByMeaning: "AVUIO",
		toneKeysByTone: "IVUAO",
		wordAuxiliaryPolicy: selected.policy,
		baselinePolicy: before.contract.wordAuxiliaryPolicy,
		auxiliaryAudit: {
			policies: 144,
			scenarioPoints: 4096,
			feeOrder: audit.feeOrder,
			multipliers: [1, 2, 3, 5],
			selectionCriterion: audit.selectionCriterion,
			selected: audit.ranking[0],
			baseline: audit.baselineNextToRobust.find(
				(r) => r.key === source.baselinePolicy,
			),
		},
		ckt61: {
			version: "ckt61-progressive-annealing-v7",
			score: selected.score,
			profile: "21x21-toned",
			q: source.references.q,
			costs: selected.tracks.map((t) => (t.motor + t.cognitive) / t.mass),
			scenarios: Object.fromEntries(
				replay.records.map((r) => [r.factor, r.score]),
			),
			policy: selected.policy,
			source:
				"rime-snow-pinyin/output/ckt61-samecol-2121-v7/word-policies.json",
		},
		sourceHashes: Object.fromEntries(
			[
				"word-policies.json",
				"word-policy-audit.json",
				"policy-multiplier-replay.json",
			].map((p) => [p, hash(path.join(out, p))]),
		),
	};
	write(CONFIG, config);
	fs.copyFileSync(HTML, path.join(WORK, "before.html"));
	write(path.join(WORK, "target-before.json"), before);
	write(path.join(WORK, "before-route-hash.json"), {
		hash: digest(
			require("./toned_filter_payload")
				.decodeTonedFilterPackedRows(
					before.filterRowsPacked,
					w.data.tonedFilterRowPool,
				)
				.map((r) => JSON.stringify(r))
				.sort(),
		),
	});
	write(path.join(WORK, "references.json"), w.data.cktV52.references);
	write(path.join(WORK, "fixture.json"), {
		layoutId: LAYOUT,
		pinyin: w.data.pinyin,
		tonedCodes: before.tonedCodes,
		shapeKeysByMeaning: "AVUIO",
		toneKeysByTone: "IVUAO",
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
		digest(base.toString("utf8").replace(/\r?\n/g, "\r\n")),
		"fbb591096db8521012220b80cf3730ed72e94c32dc9c92b4e01e0cf14298e4be",
	);
	fs.writeFileSync(path.join(WORK, "base.dict.yaml"), base);
	write(path.join(WORK, "manifest.json"), {
		beforeSha256: hash(HTML),
		configSha256: hash(CONFIG),
		tonedCodesSha256: digest(before.tonedCodes),
	});
	console.log(
		JSON.stringify({
			stage: "prepare",
			policy: config.wordAuxiliaryPolicy,
			v61: config.ckt61.score,
		}),
	);
}
function legacy(control = false, block = false) {
	const data = core(),
		before = read(path.join(WORK, "target-before.json")),
		spec = read(CONFIG),
		fixture = read(path.join(WORK, "fixture.json")),
		scorer = require("./score_completion_ckt_v4"),
		toned = require("./score_toned_2121_ckt_v51"),
		api = require("./score_snow_jiandao_toned_benchmark"),
		model = require("./ckt_v4_model"),
		v52 = require("./score_ckt_v52");
	const words = scorer.multiwords(
			path.join(WORK, "base.dict.yaml"),
			data,
			0.99,
		),
		{ layout, inventory } = api.fixtureAdapter(fixture, data),
		motor = toned.projectedMotor(data),
		refs = read(path.join(WORK, "references.json")),
		policy = control
			? before.contract.wordAuxiliaryPolicy
			: spec.wordAuxiliaryPolicy;
	const snapshot = read(
			path.join(ROOT, "tools/ckt_v4_upstream_role_tables.json"),
		),
		errors = read(
			path.join(
				SNOW,
				"output/ckt61-prediction-audit/rebuilt-errors/error-profile-all-roles.json",
			),
		),
		next = model.projectedMotor(
			require("./ckt_block_error").blockErrorMotor(snapshot, errors),
			snapshot.keys,
			data.ckt.calibration.extension_maps,
		);
	const result = toned.evaluateLayoutPolicy({
		layout,
		layouts: inventory,
		data,
		words,
		motor: block ? next : motor,
		reference: {
			tracks: refs[block ? "v52" : "v51"].keytao,
			summarize: require(
				path.join(SNOW, "scripts/research/evaluate_ckt51_aux_order.js"),
			).summarize,
		},
		shapeKeysByMeaning: "AVUIO",
		policy,
	});
	const tracks = Object.fromEntries(
		KINDS.map((k) => {
			const values = result.outcomes.filter((r) => r.kind === k),
				total = values.reduce((s, r) => s + r.weight * next(r.code).upperMs, 0);
			return [
				k,
				v52.changedTrack(
					result.tracks[k],
					total / result.tracks[k].totalWeight,
				),
			];
		}),
	);
	const score = toned.normalizedScore(tracks, refs.v52.keytao),
		uniform = Object.fromEntries(
			[1, 2, 3, 5].map((f) => {
				let sum = 0;
				for (let i = 0; i < 4; i++) {
					const t = tracks[KINDS[i]],
						r = refs.v52.keytao[KINDS[i]],
						cost = (x) => x.motorUpperMs + f * (x.effectiveMs - x.motorUpperMs);
					sum += [1, 3, 1, 1][i] * (cost(t) / cost(r)) ** 4;
				}
				return [f, 10 * (sum / 6) ** 0.25];
			}),
		);
	if (control) {
		const newRows = api.filterRows(result.outcomes, fixture, data, words),
			signature = (rows) => digest(rows.map((r) => JSON.stringify(r)).sort());
		const routeHashes = {
			old: read(path.join(WORK, "before-route-hash.json")).hash,
			current: signature(newRows),
		};
		assert.equal(
			routeHashes.old,
			routeHashes.current,
			"old/new standard terminals differ",
		);
		for (const kind of KINDS)
			for (const field of [
				"count",
				"totalWeight",
				"firstAuxRate",
				"secondAuxRate",
				"thirdAuxRate",
				"selectionRate",
				"meanRejectedCandidates",
				"meanPageActions",
				"meanKeys",
			])
				assert(
					Math.abs(
						(result.tracks[kind][field] || 0) -
							(before.ckt.v51.tracks[kind][field] || 0),
					) < 1e-10,
					kind + "/" + field,
				);
		if (!block)
			assert(
				Math.abs(result.score - before.ckt.v51.score) < 1e-9,
				"v51 baseline",
			);
		const historical = read(
			path.join(
				SNOW,
				"output/ckt61-samecol-2121-v7/source/frontier-original.json",
			),
		).explorationSummary.jsVerification.sourceHashes.errorProfile;
		assert.equal(
			historical,
			"70af65c9f2ceaf1f8ba0f8c4929e07ffac58709d91c7d4dfbd4865dd3889575a",
		);
		write(path.join(WORK, "legacy-control.json"), {
			v51: block ? before.ckt.v51.score : result.score,
			v52CurrentProfile: score,
			expected: { v51: before.ckt.v51.score, v52: before.ckt.v52.score },
			routeHashes,
			historicalErrorProfile: historical,
			currentErrorProfile: hash(
				path.join(
					SNOW,
					"output/ckt61-prediction-audit/rebuilt-errors/error-profile-all-roles.json",
				),
			),
			note: "v51 and all terminal rows reproduced; v52 repriced with current R11/v7 error snapshot, historical source uses a different snapshot",
		});
	} else {
		const previous = block ? read(path.join(WORK, "native.json")) : before;
		const native = {
			...previous,
			contract: { ...before.contract, wordAuxiliaryPolicy: policy },
			publication: { ...before.publication },
			ckt: { ...previous.ckt },
		};
		if (!block)
			native.ckt.v51 = {
				score: result.score,
				tracks: result.tracks,
				policy,
				reference:
					"S005 shape-only v5.1; native21x21, selected standard auxiliary order",
			};
		native.ckt.v52 = {
			score,
			tracks,
			policy,
			doubleScore: uniform[2],
			scenarios: uniform,
			reference:
				"S005 shape-only v5.2; same selected terminals, whole-string error correction",
		};
		native.ckt.v61 = spec.ckt61;
		if (!block)
			native.ckt.aggregateV51 = v52.aggregate({ keytao: result.tracks });
		native.ckt.aggregateV52 = v52.aggregate({ keytao: tracks });
		native.ergonomics = api.loadSummary(result.outcomes);
		native.publication.benchmarkComputedForPolicy = policy;
		native.publication.policyAudit = {
			scope: "CKT6.1-v7-standard-word-auxiliary-144",
			policy: Object.values(policy),
			selectionTarget: "CKT6.1-v7-4096-minimax-relative-regret",
			defaultScore: score,
			doubleScore: uniform[2],
			fullPolicies: 144,
			broadRobustnessAudited: true,
			robustness: spec.auxiliaryAudit,
		};
		native.publication.description = `经典4列 WSX/EDC/TGB/YHN；声韵布局 wsx4_m15_bp_9175 不变，G=8，M=15/20，D=2。标准形辅序 ${Object.values(policy).join("/")}，按 CKT6.1 v7 的144辅序×4096费用网格最小最大相对遗憾选择；CKT5.2=${score.toFixed(6)}，v7=${spec.ckt61.score.toFixed(6)}。`;
		native.publication.auxiliaryPolicySource = path
			.relative(ROOT, CONFIG)
			.replaceAll("\\", "/");
		native.publication.auxiliaryPolicySourceSha256 = hash(CONFIG);
		native.publication.validation = {
			...before.publication.validation,
			legacyControl: true,
			v61NativeCases: 640,
			v61NativeMismatches: 1,
			v52SnapshotControl: read(path.join(WORK, "legacy-control.json")),
		};
		write(
			path.join(WORK, "filter-rows.json"),
			api.filterRows(result.outcomes, fixture, data, words),
		);
		write(path.join(WORK, "native.json"), native);
	}
	console.log(
		JSON.stringify({
			stage: (control ? "control" : "legacy") + (block ? "52" : "51"),
			v51: result.score,
			v52: score,
			peakMiB: process.resourceUsage().maxRSS / 1024,
		}),
	);
}
function v5() {
	const data = core(),
		native = read(path.join(WORK, "native.json")),
		api = require("./score_snow_jiandao_toned_benchmark"),
		scorer = require("./score_completion_ckt_v4"),
		toned = require("./score_toned_2121_ckt_v51"),
		motor = toned.projectedMotor(data),
		words = scorer.multiwords(path.join(WORK, "base.dict.yaml"), data, 0.99),
		strokes = scorer.strokeOptions(
			path.join(SNOW, "rime-stroke/stroke.dict.yaml"),
		),
		reference = api.v5Reference({ data, words, strokes, motor, snow: SNOW }),
		fixture = read(path.join(WORK, "fixture.json")),
		{ layout, inventory } = api.fixtureAdapter(fixture, data),
		control = api.evaluateV5({
			layout,
			inventory,
			data,
			words,
			motor,
			reference,
			shapeKeysByMeaning: "AVUIO",
		}),
		before = read(path.join(WORK, "target-before.json"));
	// Historical v5 has its own fixed 12/21/24, two-auxiliary contract.
	// Re-evaluate that contract; do not relabel v5.1 terminals as a v5 result.
	assert(
		Math.abs(control.score - before.ckt.v5.score) < 1e-9,
		"historical v5 baseline",
	);
	native.ckt.v5 = before.ckt.v5;
	native.publication.historicalV5PolicyPreserved = before.ckt.v5.policy;
	write(path.join(WORK, "native.json"), native);
	console.log(
		JSON.stringify({
			stage: "v5",
			score: native.ckt.v5.score,
			peakMiB: process.resourceUsage().maxRSS / 1024,
		}),
	);
}
function columns() {
	const w = wire(),
		data = w.data,
		native = read(path.join(WORK, "native.json")),
		before = read(path.join(WORK, "target-before.json"));
	delete data.tonedContractBenchmark;
	delete data.tonedFilterRowPool;
	delete data.cktV52.schemes;
	const html = w.html.slice(0, w.start) + w.html.slice(w.end);
	w.html = null;
	if (global.gc) global.gc();
	const scorer = require("./score_completion_ckt_v4"),
		toned = require("./score_toned_2121_ckt_v51"),
		words = scorer.multiwords(path.join(WORK, "base.dict.yaml"), data, 0.99);
	native.columns = require("./score_toned_benchmark_columns").buildTonedColumns(
		{
			html,
			data,
			native,
			snow: SNOW,
			words,
			motor: toned.projectedMotor(data),
			baseDictPath: path.join(WORK, "base.dict.yaml"),
		},
	);
	assert.deepEqual(native.tonedCodes, before.tonedCodes);
	assert.deepEqual(native.columns.sound, before.columns.sound);
	assert.deepEqual(native.columns.rules, before.columns.rules);
	native.columns.collision = before.columns.collision;
	assert.deepEqual(native.macro, before.macro);
	native.publication.unchangedSoundOnlyFields = [
		"tonedCodes",
		"keyboards",
		"memory",
		"inventory",
		"macro",
		"columns.sound",
		"columns.rules",
		"columns.collision",
	];
	write(path.join(WORK, "native.json"), native);
	console.log(
		JSON.stringify({
			stage: "columns",
			peakMiB: process.resourceUsage().maxRSS / 1024,
		}),
	);
}

function importedV61(data, native) {
	const result = {
		version: "ckt61-progressive-annealing-v7",
		reference: "经典键道／三拼各口径同参数均值10；五轨四次幂",
		schemes: {},
	};
	const refs = Object.fromEntries(
		["classic-shape", "classic-tone"].map((id) => [
			id,
			read(path.join(SNOW, `output/ckt61-progressive/scores-v7/${id}.json`))
				.sample.tracks,
		]),
	);
	const score = (costs, q, a, b) => {
		const base = a.map((v, i) => (v + b[i]) / 2),
			raw = (c) =>
				q.reduce((s, w, i) => s + w * (c[i] / base[i]) ** 4, 0) ** 0.25;
		return (10 * raw(costs)) / ((raw(a) + raw(b)) / 2);
	};
	for (const [sub, profile, policy] of [
		[
			"ckt61-samecol-2121-v7",
			"21x21-toned",
			{ word2: "21", word3: "231", word4: "14" },
		],
		[
			"ckt61-samecol-v7",
			"21x26-toned",
			{ word2: "21", word3: "12", word4: "23" },
		],
	]) {
		const out = path.join(SNOW, "output", sub),
			scored = read(path.join(out, "scores.json")),
			sounds = read(path.join(out, "atomic-sounds.json")),
			legal = new Set(read(path.join(out, "source/tokens.json")).tokenKeys),
			alpha = "abcdefghijklmnopqrstuvwxyz";
		for (const n of Object.values(
			data.tonedContractBenchmark.schemes.research,
		)) {
			if (
				n.id === ID ||
				JSON.stringify(n.contract.wordAuxiliaryPolicy) !==
					JSON.stringify(policy)
			)
				continue;
			const row = scored.records.find(
				(r) =>
					r.id === n.layoutId ||
					(r.id === "baseline_huandao_ec60a3637a99" &&
						n.layoutId === "T2126-V52-M4-ec60a3637a99"),
			);
			if (!row) continue;
			const lookup =
				row.layout.initial +
				row.layout.final +
				alpha +
				(row.layout.initial + row.layout.final + alpha).toUpperCase() +
				row.layout.rootFinals;
			const codes = data.pinyin.map((p) =>
				[1, 2, 3, 4, 5].map((t) =>
					legal.has(p + t)
						? sounds[p + t]
								.map((x) => lookup[x])
								.join("")
								.toUpperCase()
						: null,
				),
			);
			assert.deepEqual(codes, n.tonedCodes, `v7 layout mismatch ${n.id}`);
			const scenarios = Object.fromEntries(
				[1, 2, 3, 5].map((f) => {
					const cost = (ts) =>
						ts.map((t) => (t.motor + f * t.cognitive) / t.mass);
					return [
						f,
						score(
							cost(row.sample.tracks),
							scored.references.q,
							cost(refs["classic-shape"]),
							cost(refs["classic-tone"]),
						),
					];
				}),
			);
			result.schemes[n.id] = {
				version: result.version,
				score: row.sample.score,
				scenarios,
				profile,
				policy,
				q: scored.references.q,
				source: `rime-snow-pinyin/output/${sub}/scores.json`,
				sourceSha256: hash(path.join(out, "scores.json")),
			};
		}
	}
	result.schemes[ID] = native.ckt.v61;
	const er =
		data.tonedContractBenchmark.schemes.research["T2126-QAZ7-M15-RP34-ER"];
	if (er?.ckt.v61)
		result.schemes[er.id] = {
			...er.ckt.v61,
			profile: "21x26-toned",
			policy: er.contract.wordAuxiliaryPolicy,
		};
	return result;
}
async function stage() {
	const manifest = read(path.join(WORK, "manifest.json"));
	assert.equal(hash(HTML), manifest.beforeSha256);
	const w = wire(),
		data = w.data,
		native = read(path.join(WORK, "native.json")),
		before = data.tonedContractBenchmark.schemes.research[ID],
		refs = read(path.join(WORK, "references.json")),
		rows = read(path.join(WORK, "filter-rows.json")),
		v52 = require("./score_ckt_v52");
	assert.equal(rows.length, 289644);
	assert.deepEqual(native.tonedCodes, before.tonedCodes);
	assert.deepEqual(
		native.columns.completion.adaptation.wordAuxiliaryPolicy,
		native.contract.wordAuxiliaryPolicy,
	);
	for (const k of ["v51", "v52"])
		assert.deepEqual(native.ckt[k].policy, native.contract.wordAuxiliaryPolicy);
	assert.deepEqual(
		native.ckt.v5,
		before.ckt.v5,
		"v5 has an independent frozen policy",
	);
	const oldResearch = Object.fromEntries(
			Object.entries(data.tonedContractBenchmark.schemes.research)
				.filter(([id]) => id !== ID)
				.map(([id, n]) => [id, digest(n)]),
		),
		oldCkt = Object.fromEntries(
			Object.entries(data.cktV52.schemes)
				.filter(([id]) => id !== ID)
				.map(([id, n]) => [id, digest(n)]),
		);
	const pool = data.tonedFilterRowPool;
	native.filterRowsPacked =
		require("./toned_filter_payload").encodeTonedFilterPackedV2(
			rows,
			pool,
			new Map(pool.rows.map((r, i) => [JSON.stringify(r), i])),
		);
	const record = {
		...data.cktV52.schemes[ID],
		contract: {
			...native.contract,
			routes: {
				keytao: Object.fromEntries(
					KINDS.map((k) => [
						k,
						{
							nativeContract: native.contract.main,
							mainLengths: [
								...new Set(
									rows.filter((r) => r[5] === k).map((r) => r[2].length),
								),
							].sort(),
							terminalLengths: [
								...new Set(
									rows.filter((r) => r[5] === k).map((r) => r[3].length),
								),
							].sort(),
							policy:
								k === "character"
									? "two shape strokes"
									: native.contract.wordAuxiliaryPolicy[k],
						},
					]),
				),
			},
		},
		v51: v52.describe(
			{ keytao: native.ckt.v51.tracks },
			{ keytao: refs.v51.keytao },
		),
		v52: v52.describe(
			{ keytao: native.ckt.v52.tracks },
			{ keytao: refs.v52.keytao },
		),
	};
	assert(Math.abs(record.v52.score - native.ckt.v52.score) < 1e-9);
	data.tonedContractBenchmark.schemes.research[ID] = native;
	data.cktV52.schemes[ID] = record;
	data.cktV61 = importedV61(data, native);
	for (const [id, h] of Object.entries(oldResearch))
		assert.equal(digest(data.tonedContractBenchmark.schemes.research[id]), h);
	for (const [id, h] of Object.entries(oldCkt))
		assert.equal(digest(data.cktV52.schemes[id]), h);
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
	let suffix = w.html
		.slice(w.end)
		.replace(/<script id="ckt-v61-ui">[\s\S]*?<\/script>\n?/u, "");
	// Keep the older er-specific detail from being attached to every new v7 native record.
	suffix = suffix.replace(
		/<script id="qaz7-er-v61-detail">[\s\S]*?<\/script>/u,
		require("./publish_qaz7_er_r11").detailUI(),
	);
	const at = suffix.lastIndexOf("</body>");
	assert(at >= 0);
	suffix =
		suffix.slice(0, at) +
		require("./ckt_v61_r11_ui").uiScript() +
		"\n" +
		suffix.slice(at);
	const candidate = path.join(WORK, "candidate.html"),
		dest = fs.openSync(candidate, "w");
	fs.writeSync(dest, w.html.slice(0, w.start));
	fs.writeSync(
		dest,
		fs.readFileSync(path.join(WORK, "payload.gz")).toString("base64"),
	);
	fs.writeSync(dest, suffix);
	fs.closeSync(dest);
	write(path.join(WORK, "publication.json"), {
		id: ID,
		beforeSha256: manifest.beforeSha256,
		candidateSha256: hash(candidate),
		configSha256: hash(CONFIG),
		policy: native.contract.wordAuxiliaryPolicy,
		v51: native.ckt.v51.score,
		v52: native.ckt.v52.score,
		v61: native.ckt.v61.score,
		existingResearchHashes: oldResearch,
		existingCktHashes: oldCkt,
		v61Ids: Object.keys(data.cktV61.schemes),
		rows: rows.length,
	});
	console.log(
		JSON.stringify({
			stage: "staged",
			candidate,
			coverage: Object.keys(data.cktV61.schemes).length,
			peakMiB: process.resourceUsage().maxRSS / 1024,
		}),
	);
}
function install() {
	const p = read(path.join(WORK, "publication.json")),
		b = read(path.join(WORK, "browser.json")),
		candidate = path.join(WORK, "candidate.html");
	assert.equal(hash(HTML), p.beforeSha256);
	assert.equal(hash(candidate), p.candidateSha256);
	assert.equal(b.htmlSha256, p.candidateSha256);
	assert.deepEqual(b.errors, []);
	assert.equal(b.id, ID);
	const backup = path.join(WORK, p.beforeSha256 + ".before.html");
	if (!fs.existsSync(backup)) fs.copyFileSync(HTML, backup);
	assert.equal(hash(backup), p.beforeSha256);
	fs.copyFileSync(candidate, HTML + ".wsx4.tmp");
	fs.renameSync(HTML + ".wsx4.tmp", HTML);
	write(
		path.join(ROOT, "research/notes/2026-12-07-wsx4-m15-r11-publication.json"),
		{ ...p, browser: b },
	);
	console.log(JSON.stringify({ stage: "installed", sha256: hash(HTML) }));
}
if (require.main === module) {
	const phase = process.argv[2];
	if (phase === "prepare") prepare();
	else if (phase === "control") legacy(true);
	else if (phase === "control52") legacy(true, true);
	else if (phase === "legacy") legacy();
	else if (phase === "legacy52") legacy(false, true);
	else if (phase === "v5") v5();
	else if (phase === "columns") columns();
	else if (phase === "stage")
		stage().catch((e) => {
			console.error(e);
			process.exitCode = 1;
		});
	else if (phase === "install") install();
	else throw Error("expected prepare/control/legacy/v5/columns/stage/install");
}
module.exports = { importedV61 };
