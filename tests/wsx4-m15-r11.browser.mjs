import assert from "node:assert/strict";
import { createRequire } from "node:module";
import { readFileSync, writeFileSync } from "node:fs";
import { resolve } from "node:path";
import { pathToFileURL } from "node:url";
import { createHash } from "node:crypto";
const require = createRequire(import.meta.url),
	{ chromium } = require(
		process.env.PLAYWRIGHT_MODULE ||
			"D:/C2D/Documents/rime-snow-pinyin/scripts/node_modules/playwright-core",
	);
const work = resolve(
		process.env.R11_WORK || "research/.cache/wsx4-m15-policy-r11",
	),
	html = resolve(process.env.R11_HTML || work + "/candidate.html"),
	expected = JSON.parse(readFileSync(work + "/native.json", "utf8")),
	id = expected.id;
// Published v7 values can be repriced independently of the frozen v5.x cache.
expected.ckt.v61 = JSON.parse(
	readFileSync("research/config/toned-2121-wsx4-m15-policy.json", "utf8"),
).ckt61;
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
	await page.evaluate(() => {
		UX.view = "selection";
		uxRenderOverview();
	});
	await page.waitForFunction(() =>
		[...document.querySelectorAll('[data-ux-table^="selection-"] th')].some(
			(th) => th.textContent.includes("CKT 6.1"),
		),
	);
	const column = await page.evaluate((id) => {
		const r = cktV52TableColumns(
			["方案", "CKT v5.1"],
			[
				["baseline", D.cktV52.schemes["CR-REF-7e650f7a4c"].v51.score],
				["target", D.cktV52.schemes[id].v51.score],
				["unknown", "9.0"],
			],
			["CR-REF-7e650f7a4c", id, "unscored"],
			"benchmark",
			[],
		);
		document.querySelector("#view").innerHTML = uxTable(
			["方案", "CKT v5.1"],
			[
				["baseline", D.cktV52.schemes["CR-REF-7e650f7a4c"].v51.score],
				["target", D.cktV52.schemes[id].v51.score],
				["unknown", "9.0"],
			],
			["CR-REF-7e650f7a4c", id, "unscored"],
			"v61-browser-probe",
		);
		const th = [...document.querySelectorAll("th")].map((e) => e.textContent),
			span = document.querySelector('[data-ckt-v61-id="' + id + '"]');
		return {
			headers: th,
			scoreText: span?.textContent,
			scoreRaw: r.raws[1][3],
			missing: r.rows[2][3],
			coverage: Object.keys(D.cktV61.schemes).length,
		};
	}, id);
	assert(column.headers.includes("CKT 6.1 (v7) ↓"));
	assert.equal(column.scoreRaw, expected.ckt.v61.score);
	assert.equal(column.scoreText, expected.ckt.v61.score.toFixed(9));
	assert.equal(column.missing, "—");
	await page.evaluate(() => uxFinish());
	await page
		.locator('[data-ux-table="v61-browser-probe"] th')
		.filter({ hasText: "CKT 6.1" })
		.locator(".ux-sort")
		.click();
	const sorted = await page
		.locator('[data-ux-table="v61-browser-probe"] tbody tr')
		.evaluateAll((rows) => rows.map((r) => r.dataset.dvScheme));
	assert.deepEqual(sorted, [id, "CR-REF-7e650f7a4c", "unscored"]);
	await page.evaluate((id) => {
		CURRENT = id;
		UX.view = "scheme";
		snowJiandaoRenderDetail();
	}, id);
	const result = await page.evaluate((id) => {
		const n = snowJiandaoNative(id);
		return {
			id: n.id,
			policy: n.contract.wordAuxiliaryPolicy,
			score: n.ckt.v52.score,
			top: D.cktV52.schemes[id].v52.score,
			v61: n.ckt.v61.score,
			panel: document.querySelector("[data-ckt61-v7]")?.textContent,
			word3Valid: n.filterRows
				.filter((r) => r[5] === "word3")
				.every((r) => r[2].length === 3),
			rows: n.filterRows.length,
			svg: auditTonedKeymapSVG(snowJiandaoKeyboardSVG("semantic", null, n), n),
			unique: snowJiandaoSchemes().filter((x) => x.id === id).length,
		};
	}, id);
	assert.equal(result.unique, 1);
	assert.deepEqual(result.policy, expected.contract.wordAuxiliaryPolicy);
	assert.equal(result.score, expected.ckt.v52.score);
	assert.equal(result.top, result.score);
	assert.equal(result.v61, expected.ckt.v61.score);
	assert.match(result.panel, /21\/231\/42/);
	assert(result.panel.includes(expected.ckt.v61.scenarios[5].toFixed(9)));
	assert(!result.panel.includes("只将 er"));
	assert(result.word3Valid);
	assert.equal(result.rows, 289644);
	// The existing candidate keeps its er-specific wording after the shared v7 column is added.
	const er = await page.evaluate(() =>
		snowJiandaoPolicyPanel(snowJiandaoNative("T2126-QAZ7-M15-RP34-ER")),
	);
	assert.match(er, /只将 er/);
	await page.locator("#svgbox").screenshot({ path: work + "/keymap.png" });
	assert.deepEqual(errors, []);
	const output = {
		...result,
		column,
		errors,
		htmlSha256: createHash("sha256").update(readFileSync(html)).digest("hex"),
	};
	writeFileSync(work + "/browser.json", JSON.stringify(output, null, 2) + "\n");
	console.log(
		JSON.stringify({
			id,
			score: result.score,
			v61: result.v61,
			coverage: column.coverage,
			errors: errors.length,
		}),
	);
} finally {
	await browser.close();
}
