import assert from "node:assert/strict";
import { createRequire } from "node:module";
import { readFileSync, writeFileSync } from "node:fs";
import { resolve } from "node:path";
import { pathToFileURL } from "node:url";
import { createHash } from "node:crypto";
const require = createRequire(import.meta.url),
	{ chromium } = require("playwright");
const work = resolve("research/.cache/qaz7-er-r11"),
	html = resolve(process.env.R11_HTML || work + "/candidate.html");
const spec = JSON.parse(
	readFileSync("research/config/toned-2126-qaz7-m15-er.json", "utf8"),
);
const expected = JSON.parse(readFileSync(work + "/native.json", "utf8"));
expected.ckt.v61 = spec.ckt61;
const browser = await chromium.launch({
	executablePath:
		process.env.EDGE_PATH ||
		"C:\\Program Files (x86)\\Microsoft\\Edge\\Application\\msedge.exe",
	headless: true,
	args: ["--js-flags=--max-old-space-size=4096"],
});
const page = await browser.newPage({ viewport: { width: 1700, height: 1300 } }),
	errors = [];
page.on("pageerror", (e) => errors.push(String(e)));
try {
	await page.goto(pathToFileURL(html).href, { timeout: 180000 });
	await page.waitForFunction(() => window.App7?.ready, null, {
		timeout: 180000,
	});
	await page.evaluate((id) => {
		CURRENT = id;
		UX.view = "scheme";
		snowJiandaoRenderDetail();
	}, spec.id);
	const result = await page.evaluate((id) => {
		const n = snowJiandaoNative(id),
			svg = document.querySelector("#svgbox svg");
		return {
			id: n.id,
			name: n.name,
			unique: snowJiandaoSchemes().filter((x) => x.id === id).length,
			memory: n.memory,
			score: n.ckt.v52.score,
			topScore: D.cktV52.schemes[id].v52.score,
			v61: n.ckt.v61.scenarios,
			v61panel: document.querySelector("[data-ckt61-v7]")?.textContent,
			policy: n.contract.wordAuxiliaryPolicy,
			columns: Object.values(n.columns.ensemble),
			rows: n.filterRows.length,
			shapes: svg.querySelectorAll("[data-shape]").length,
			word3Valid: n.filterRows
				.filter((r) => r[5] === "word3")
				.every((r) => r[2].length === 4),
			svgAudit: auditTonedKeymapSVG(
				snowJiandaoKeyboardSVG("semantic", null, n),
				n,
			),
			clipped: [...svg.querySelectorAll("[data-rhyme]")]
				.filter((t) => {
					const b = t.getBBox(),
						r = t
							.closest("g[data-key]")
							.querySelector("clipPath rect")
							.getBBox();
					return (
						b.x < r.x ||
						b.x + b.width > r.x + r.width ||
						b.y < r.y ||
						b.y + b.height > r.y + r.height
					);
				})
				.map((t) => t.textContent),
			parent:
				D.tonedContractBenchmark.schemes.research["T2126-QAZ7-M15-RP34"].ckt.v52
					.score,
		};
	}, spec.id);
	assert.equal(result.unique, 1);
	assert.equal(result.memory.lower, 15);
	assert.equal(result.memory.guard, 19);
	assert.equal(result.memory.D, 2);
	assert.equal(result.memory.F, 0);
	assert.ok(Math.abs(result.score - expected.ckt.v52.score) < 1e-9);
	assert.equal(result.topScore, result.score);
	assert.ok(Math.abs(result.parent - 8.634578531995846) < 1e-9);
	assert.deepEqual(result.v61, expected.ckt.v61.scenarios);
	assert.ok(result.v61panel.includes(expected.ckt.v61.scenarios[5].toFixed(9)));
	assert.match(result.v61panel, /经典键道／三拼/);
	assert.deepEqual(result.policy, spec.contract.wordAuxiliaryPolicy);
	assert.equal(result.rows, 289644);
	assert.ok(result.word3Valid);
	assert.ok(result.columns.every(Number.isFinite));
	assert.equal(result.shapes, 5);
	assert.deepEqual(result.clipped, []);
	for (const [query, key] of [
		["er2", "Q"],
		["er4", "A"],
	]) {
		await page.locator("#nf5Query").fill(query);
		assert.ok(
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
	await page.locator("#svgbox").screenshot({ path: work + "/keymap.png" });
	assert.deepEqual(errors, []);
	const output = {
		...result,
		errors,
		htmlSha256: createHash("sha256").update(readFileSync(html)).digest("hex"),
	};
	writeFileSync(work + "/browser.json", JSON.stringify(output, null, 2) + "\n");
	console.log(
		JSON.stringify({
			id: spec.id,
			score: result.score,
			rows: result.rows,
			errors: errors.length,
		}),
	);
} finally {
	await browser.close();
}
