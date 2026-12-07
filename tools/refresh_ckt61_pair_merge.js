"use strict";
// Reprice the already-published v7 records after the generic pair-merge fix.
// Old v5.x, code tables, layouts and UI contracts are immutable here.
const fs = require("node:fs"),
	path = require("node:path"),
	zlib = require("node:zlib"),
	crypto = require("node:crypto"),
	assert = require("node:assert/strict");
const ROOT = path.resolve(__dirname, ".."),
	SNOW = "D:/C2D/Documents/rime-snow-pinyin",
	SOURCE = path.join(SNOW, "output/ckt61-pair-merge-v7"),
	WORK = path.join(ROOT, "research/.cache/ckt61-pair-merge-v7"),
	HTML = path.join(ROOT, "a7_CKT_R11.html");
const read = (p) => JSON.parse(fs.readFileSync(p, "utf8")),
	write = (p, v, pretty = false) =>
		fs.writeFileSync(p, JSON.stringify(v, null, pretty ? 2 : undefined) + "\n"),
	digest = (v) =>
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
function stable(n) {
	return digest(
		Object.fromEntries(
			[
				"tonedCodes",
				"keyboards",
				"memory",
				"inventory",
				"columns",
				"macro",
				"ergonomics",
				"filterRowsPacked",
				"contract",
			]
				.map((k) => [k, n[k]])
				.concat(
					["v5", "v51", "v52", "aggregateV51", "aggregateV52"].map((k) => [
						"ckt." + k,
						n.ckt[k],
					]),
				),
		),
	);
}
async function stage() {
	const primaryCommit = require("node:child_process")
		.execFileSync("git", ["-C", SNOW, "rev-parse", "HEAD"], {
			encoding: "utf8",
		})
		.trim();
	fs.mkdirSync(WORK, { recursive: true });
	const w = wire(),
		d = w.data,
		raw = read(path.join(SOURCE, "scores.json")),
		refs = Object.fromEntries(
			raw.rows
				.filter((r) => r.id.startsWith("classic-"))
				.map((r) => [r.id, r.sample.tracks]),
		),
		changes = [],
		configs = [];
	assert.equal(raw.correction, "pair-reading-merge");
	for (const r of raw.rows)
		assert.equal(
			read(path.join(SOURCE, r.id + ".native.json")).mismatches.length,
			0,
		);
	const beforeHashes = {
		entries: digest(d.entries),
		cktV52: digest(d.cktV52),
		pool: digest(d.tonedFilterRowPool),
	};
	const native = d.tonedContractBenchmark.schemes.research;
	const score = (costs, q, a, b) => {
		const base = a.map((v, i) => (v + b[i]) / 2),
			raw = (c) =>
				q.reduce((s, w, i) => s + w * (c[i] / base[i]) ** 4, 0) ** 0.25;
		return (10 * raw(costs)) / ((raw(a) + raw(b)) / 2);
	};
	for (const [id, previous] of Object.entries(d.cktV61.schemes)) {
		const n = native[id];
		assert(n, id + " missing native contract");
		const fixed = stable(n),
			capacity = previous.profile === "21x21-toned" ? "2121" : "2126",
			root = path.join(SOURCE, capacity),
			scored = read(path.join(root, "scores.json"));
		assert.equal(
			n.contract.main,
			`tone-in-main ${capacity === "2121" ? "21x21" : "21x26"}`,
		);
		const full =
			id === "T2121-WSX4-G8-M15-BP" || id === "T2126-QAZ7-M15-RP34-ER";
		let sample,
			policy = n.contract.wordAuxiliaryPolicy,
			source = path.join(root, "scores.json"),
			audit;
		if (full) {
			source = path.join(root, "word-policies.json");
			const p = read(source);
			audit = read(path.join(root, "word-policy-audit.json"));
			assert.equal(
				audit.ranking[0].key,
				Object.values(policy).join("/"),
				"robust policy changed; native/legacy policy migration required",
			);
			sample = p.rows.find((r) => r.key === audit.ranking[0].key);
			assert(sample);
			const folder = p.id + "__policy-" + Object.values(policy).join("-");
			for (const kind of ["single", "word"])
				assert.equal(
					read(path.join(root, "native", folder, kind + ".json")).mismatches
						.length,
					0,
				);
			n.publication.policyAudit.robustness = {
				...n.publication.policyAudit.robustness,
				selected: audit.ranking[0],
				baseline: audit.baselineNextToRobust.find(
					(r) => r.key === p.baselinePolicy,
				),
				uniform: audit.uniform,
				correction: "pair-reading-merge",
			};
			n.publication.validation = {
				...n.publication.validation,
				v61NativeCases: 640,
				v61NativeMismatches: 0,
			};
			const file = path.join(
					ROOT,
					"research/config",
					capacity === "2121"
						? "toned-2121-wsx4-m15-policy.json"
						: "toned-2126-qaz7-m15-er.json",
				),
				config = read(file);
			config.auxiliaryAudit = {
				...config.auxiliaryAudit,
				selected: audit.ranking[0],
				baseline: audit.baselineNextToRobust.find(
					(r) => r.key === p.baselinePolicy,
				),
				uniform: audit.uniform,
				correction: "pair-reading-merge",
			};
			configs.push({ file, config, id });
		} else {
			const row = scored.records.find(
				(r) =>
					r.id === n.layoutId ||
					(r.id === "baseline_huandao_ec60a3637a99" &&
						id === "T2126-V52-M4-ec60a3637a99"),
			);
			assert(row, id + " no corrected record");
			sample = row.sample;
		}
		assert.deepEqual(previous.policy, policy);
		const q = scored.references.q,
			cost = (ts) => ts.map((t) => (t.motor + t.cognitive) / t.mass),
			scenarios = Object.fromEntries(
				[1, 2, 3, 5].map((f) => {
					const c = (ts) => ts.map((t) => (t.motor + f * t.cognitive) / t.mass);
					return [
						f,
						score(
							c(sample.tracks),
							q,
							c(refs["classic-shape"]),
							c(refs["classic-tone"]),
						),
					];
				}),
			);
		const next = {
			...previous,
			version: "ckt61-progressive-annealing-v7",
			correction: "pair-reading-merge",
			score: scenarios[1],
			scenarios,
			costs: cost(sample.tracks),
			tracks: sample.tracks,
			feeComponents: sample.feeComponents,
			profile: previous.profile,
			policy,
			q,
			source: path.relative(SNOW, source).replaceAll("\\", "/"),
			sourceSha256: hash(source),
			exeHash: raw.exeHash,
		};
		assert(Math.abs(next.score - sample.score) < 1e-10);
		d.cktV61.schemes[id] = next;
		n.ckt.v61 = next;
		n.publication.v7Correction = {
			name: "pair-reading-merge",
			source: "rime-snow-pinyin/docs/ckt61-pair-merge-fix.md",
			exeHash: raw.exeHash,
		};
		if (id === "T2121-WSX4-G8-M15-BP")
			n.publication.description = n.publication.description.replace(
				/v7=[0-9.]+/u,
				"v7=" + next.score.toFixed(6),
			);
		changes.push({ id, before: previous.score, after: next.score, policy });
		assert.equal(stable(n), fixed, id + " changed a non-v7 metric");
	}
	const er = native["T2126-QAZ7-M15-RP34-ER"];
	er.ckt.v61.parentScenarios =
		d.cktV61.schemes["T2126-QAZ7-M15-RP34"].scenarios;
	for (const item of configs) {
		item.config.ckt61 = { ...item.config.ckt61, ...d.cktV61.schemes[item.id] };
		item.config.ckt61.correctionCommit = primaryCommit;
		write(item.file, item.config, item.id === "T2126-QAZ7-M15-RP34-ER");
		const pub = native[item.id].publication,
			relative = path.relative(ROOT, item.file).replaceAll("\\", "/");
		if (pub.auxiliaryPolicySource === relative)
			pub.auxiliaryPolicySourceSha256 = hash(item.file);
		if (pub.source === relative) pub.sourceSha256 = hash(item.file);
	}
	d.cktV61.correction = "pair-reading-merge";
	assert.equal(digest(d.entries), beforeHashes.entries);
	assert.equal(digest(d.cktV52), beforeHashes.cktV52);
	assert.equal(digest(d.tonedFilterRowPool), beforeHashes.pool);
	const before = hash(HTML);
	fs.copyFileSync(HTML, path.join(WORK, before + ".before.html"));
	write(path.join(WORK, "native.json"), native["T2121-WSX4-G8-M15-BP"]);
	const payload = path.join(WORK, "payload.json"),
		fd = fs.openSync(payload, "w");
	fs.writeSync(fd, "{");
	let first = true;
	for (const [k, v] of Object.entries(d)) {
		if (!first) fs.writeSync(fd, ",");
		first = false;
		fs.writeSync(fd, JSON.stringify(k) + ":");
		fs.writeSync(fd, JSON.stringify(v));
	}
	fs.writeSync(fd, "}");
	fs.closeSync(fd);
	await require("node:stream/promises").pipeline(
		fs.createReadStream(payload),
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
		correction: "pair-reading-merge",
		beforeSha256: before,
		candidateSha256: hash(candidate),
		fixedHashes: beforeHashes,
		changes,
		exeHash: raw.exeHash,
		productionAuditCases: raw.rows.reduce(
			(s, r) => s + read(path.join(SOURCE, r.id + ".native.json")).cases.length,
			0,
		),
		nativeErrors: 0,
	});
	console.log(
		JSON.stringify({
			stage: "staged",
			changes,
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
	fs.copyFileSync(candidate, HTML + ".pair-merge.tmp");
	fs.renameSync(HTML + ".pair-merge.tmp", HTML);
	write(
		path.join(ROOT, "research/notes/2026-12-08-ckt61-pair-merge-r11.json"),
		{ ...p, browser: b },
	);
	console.log(JSON.stringify({ stage: "installed", sha256: hash(HTML) }));
}
if (require.main === module) {
	if (process.argv[2] === "stage")
		stage().catch((e) => {
			console.error(e);
			process.exitCode = 1;
		});
	else if (process.argv[2] === "install") install();
	else throw Error("expected stage/install");
}
