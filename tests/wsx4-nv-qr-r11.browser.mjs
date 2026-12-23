import assert from "node:assert/strict";
import { createRequire } from "node:module";
import { existsSync, mkdirSync, readFileSync, writeFileSync } from "node:fs";
import { resolve } from "node:path";
import { pathToFileURL } from "node:url";
import { createHash } from "node:crypto";
const require = createRequire(import.meta.url);
const { chromium } = require(
	process.env.PLAYWRIGHT_MODULE ||
		"G:/rime-snow-pinyin/scripts/node_modules/playwright-core",
);
const work = resolve("research/.cache/wsx4-nv-qr-2deb-r11");
const html = resolve(
	process.env.R11_HTML ||
		(existsSync(work + "/candidate.html")
			? work + "/candidate.html"
			: "a7_CKT_R11.html"),
);
const expected = existsSync(work + "/native.json")
	? JSON.parse(readFileSync(work + "/native.json", "utf8"))
	: null;
const spec = JSON.parse(
	readFileSync("research/config/toned-2121-wsx4-nv-qr.json", "utf8"),
);
const browser = await chromium.launch({
	executablePath:
		process.env.EDGE_PATH ||
		"C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe",
	headless: true,
	args: ["--js-flags=--max-old-space-size=2048"],
});
const page = await browser.newPage({ viewport: { width: 1700, height: 1300 } }),
	errors = [];
page.on("pageerror", (e) => errors.push(String(e)));
try {
	await page.goto(pathToFileURL(html).href, { timeout: 180000 });
	await page.waitForFunction(() => window.App7?.ready, null, {
		timeout: 180000,
	});
	const overview = await page.evaluate((id) => {
		UX.view = "selection";
		uxRenderOverview();
		return {
			contains: document
				.querySelector("#view")
				.textContent.includes("QR六同列闭合型"),
			v7Headers: [...document.querySelectorAll("th")].filter((e) =>
				e.textContent.includes("CKT 6.1"),
			).length,
			score: D.cktV61.schemes[id].score,
		};
	}, spec.id);
	assert(overview.v7Headers > 0);
	assert.equal(overview.score, spec.ckt61.score);
	// The overview intentionally shows only a few representatives per capacity.
	// Use its actual full-comparison link to verify this new layout is reachable.
	await page.locator('#view [data-action="nav:benchmark"]').click();
	await page.waitForFunction(
		(id) => document.querySelector("#view").textContent.includes(id),
		spec.id,
	);
	const probe = await page.evaluate((id) => {
		const target = D.cktV52.schemes[id],
			parent = D.cktV52.schemes["T2121-WSX4-G8-M15-BP"];
		const args = [
			["方案", "CKT v5.2"],
			[
				["target", target.v52.score],
				["parent", parent.v52.score],
				["unknown", "9"],
			],
			[id, "T2121-WSX4-G8-M15-BP", "unscored"],
			"qr-v7-probe",
			[],
		];
		const c = cktV52TableColumns(...args);
		document.querySelector("#view").innerHTML = uxTable(...args);
		uxFinish();
		const at = c.headers.findIndex((h) =>
			/6\.1/.test(typeof h === "string" ? h : h.label),
		);
		return {
			raw: c.raws[0][at],
			missing: c.rows[2][at],
			text: document.querySelector('[data-ckt-v61-id="' + id + '"]')
				.textContent,
		};
	}, spec.id);
	assert.equal(probe.raw, spec.ckt61.score);
	assert.equal(probe.text, spec.ckt61.score.toFixed(9));
	assert.equal(probe.missing, "—");
	await page
		.locator('[data-ux-table="qr-v7-probe"] th')
		.filter({ hasText: "CKT 6.1" })
		.locator(".ux-sort")
		.click();
	assert.deepEqual(
		await page
			.locator('[data-ux-table="qr-v7-probe"] tbody tr')
			.evaluateAll((rows) => rows.map((r) => r.dataset.dvScheme)),
		[spec.id, "T2121-WSX4-G8-M15-BP", "unscored"],
	);
	await page.evaluate((id) => {
		CURRENT = id;
		UX.view = "scheme";
		snowJiandaoRenderDetail();
	}, spec.id);
	const result = await page.evaluate((id) => {
		const n = snowJiandaoNative(id);
		return {
			id: n.id,
			name: n.name,
			unique: snowJiandaoSchemes().filter((x) => x.id === id).length,
			memory: n.memory,
			policy: n.contract.wordAuxiliaryPolicy,
			semantics: [
				n.contract.shapeKeysByMeaning,
				n.contract.toneKeysByTone,
				n.contract.toneDigitsByShapeMeaning,
			],
			scores: {
				v5: n.ckt.v5.score,
				v51: n.ckt.v51.score,
				v52: n.ckt.v52.score,
				v61: n.ckt.v61.score,
			},
			top52: D.cktV52.schemes[id].v52.score,
			top61: D.cktV61.schemes[id].score,
			scenarios: n.ckt.v61.scenarios,
			panel: document.querySelector("[data-ckt61-v7]")?.textContent,
			rows: n.filterRows.length,
			word3Valid: n.filterRows
				.filter((r) => r[5] === "word3")
				.every((r) => r[2].length === 3),
			svg: auditTonedKeymapSVG(snowJiandaoKeyboardSVG("semantic", null, n), n),
			columns: Object.values(n.columns.ensemble),
			macro: n.macro["daily|hanzi-only"].score,
			collision: n.columns.collision.fiveCutAverageCrossAffectedRate,
			selectedRightPinky: n.ergonomics.rightPinkyPeak4NativeTracks.value,
		};
	}, spec.id);
	assert.equal(result.unique, 1);
	assert.equal(result.memory.lower, 15);
	assert.equal(result.memory.guard, 20);
	assert.equal(result.memory.D, 2);
	assert.equal(result.memory.F, 0);
	assert.deepEqual(result.policy, spec.wordAuxiliaryPolicy);
	assert.deepEqual(result.semantics, ["AVUIO", "IVUAO", "42310"]);
	assert.deepEqual(result.scenarios, spec.ckt61.scenarios);
	assert(Math.abs(result.scores.v61 - spec.ckt61.score) < 1e-12);
	assert(result.scores.v61 < 9.085);
	if (expected) {
		for (const k of ["v5", "v51", "v52", "v61"])
			assert(Math.abs(result.scores[k] - expected.ckt[k].score) < 1e-10, k);
	}
	assert(Math.abs(result.top52 - result.scores.v52) < 1e-9);
	assert.equal(result.top61, result.scores.v61);
	assert(result.panel.includes("21/231/41"));
	assert(result.panel.includes(spec.ckt61.scenarios["5"].toFixed(9)));
	assert.equal(result.rows, 289644);
	assert(result.word3Valid);
	assert(result.columns.every(Number.isFinite));
	assert(Number.isFinite(result.macro));
	assert(Number.isFinite(result.collision));
	assert(result.selectedRightPinky < 0.045);
	for (const [query, key] of [
		["an4", "R"],
		["en4", "P"],
		["e4", "Q"],
		["nv4", "W"],
		["pa4", "R"],
	]) {
		await page.locator("#nf5Query").fill(query);
		assert(
			await page
				.locator(`#svgbox g[data-key="${key}"][data-active="true"]`)
				.count(),
			query + " did not highlight " + key,
		);
	}
	await page.locator("#nf5Query").fill("");
	for (const mode of [
		"overall",
		"daily",
		"character",
		"word2",
		"word3",
		"word4",
		"semantic",
	])
		await page.locator("#snowJiandaoKeyboardMode").selectOption(mode);
	const [download] = await Promise.all([
		page.waitForEvent("download"),
		page.locator("#snowJiandaoExportRows").click(),
	]);
	assert.match(download.suggestedFilename(), /\.tsv$/);
	if (existsSync(work)) {
		await page.locator("#svgbox").screenshot({ path: work + "/keymap.png" });
	}
	assert.deepEqual(errors, []);
	const output = {
		...result,
		overview,
		probe,
		errors,
		htmlSha256: createHash("sha256").update(readFileSync(html)).digest("hex"),
	};
	if (existsSync(work)) {
		writeFileSync(work + "/browser.json", JSON.stringify(output, null, 2) + "\n");
	}
	console.log(
		JSON.stringify({
			id: spec.id,
			v52: result.scores.v52,
			v61: result.scores.v61,
			rows: result.rows,
			errors: errors.length,
		}),
	);
} finally {
	await browser.close();
}
