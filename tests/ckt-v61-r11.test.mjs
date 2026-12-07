import test from "node:test";
import assert from "node:assert/strict";
import { createRequire } from "node:module";
const require = createRequire(import.meta.url);
const { tableColumns } = require("../tools/ckt_v61_r11_ui");

test("selection overview also exposes v7 when it has no old production column", () => {
	const r = tableColumns(
		{ schemes: { a: { score: 9 } } },
		["方案", "M"],
		[["A", 15]],
		["a"],
		"selection-21x21",
		[["a", 15]],
	);
	assert.equal(r.headers[2]?.label, "CKT 6.1 (v7) ↓");
	assert.equal(r.raws[0][2], 9);
});

test("v7 column uses verified IDs and raw numeric values; unscored stays missing", () => {
	const p = {
		schemes: { a: { score: 9.099383522215486, profile: "21x21-toned" } },
	};
	const h = ["方案", "CKT v5.2"],
		rows = [
			["A", "9.1"],
			["B", "9.1"],
		];
	const r = tableColumns(p, h, rows, ["a", "b"], "compare", [
		[null, 9.1],
		[null, 9.1],
	]);
	assert.equal(r.headers.length, 3);
	assert.equal(r.headers[2].label, "CKT 6.1 (v7) ↓");
	assert.match(r.rows[0][2], /9\.099383522/);
	assert.equal(r.raws[0][2], p.schemes.a.score);
	assert.equal(r.rows[1][2], "—");
	assert.equal(r.raws[1][2], null);
	assert.deepEqual(h, ["方案", "CKT v5.2"]);
	assert.deepEqual(rows, [
		["A", "9.1"],
		["B", "9.1"],
	]);
});

test("v7 resolves a v5.2 identified cell but never guesses from equal scores or duplicates a column", () => {
	const p = { schemes: { a: { score: 9 } } };
	const r = tableColumns(
		p,
		["方案", "CKT-T v5.2"],
		[
			["A", '<span data-ckt-v52-id="a">9.1</span>'],
			["B", "9.1"],
		],
		[],
		"performance",
		[],
	);
	assert.equal(r.raws[0][2], 9);
	assert.equal(r.raws[1][2], null);
	assert.equal(
		tableColumns(p, r.headers, r.rows, r.ids, "performance", r.raws).headers
			.length,
		3,
	);
	assert.equal(
		tableColumns(p, ["CKT v5.2"], [["9"]], [], "ckt-v52-tracks", []).headers
			.length,
		1,
	);
});
