import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { createRequire } from "node:module";
const require = createRequire(import.meta.url);
const spec = JSON.parse(
	readFileSync(
		new URL("../research/config/toned-2121-wsx4-nv-qr.json", import.meta.url),
		"utf8",
	),
);
const { auxiliarySemantics } = require("../tools/auxiliary_semantics");
test("QR publication preserves physical five-key meanings and the confirmed robust order", () => {
	const aux = auxiliarySemantics(spec.toneKeysByTone);
	assert.equal(aux.shapeKeysByMeaning, spec.shapeKeysByMeaning);
	assert.equal(aux.toneDigitsByShapeMeaning, "42310");
	assert.deepEqual(spec.wordAuxiliaryPolicy, {
		word2: "21",
		word3: "231",
		word4: "14",
	});
	assert.equal(spec.ckt61.scenarios[5], 8.513791139868726);
	assert.equal(spec.auxiliaryAudit.selected.key, "21/231/14");
});
test("QR mapping retains four protected columns and routes fourth-tone roots through Q/R correctly", () => {
	const triples = new Set(
		spec.state.groupKeys[0].map((_, g) =>
			spec.state.groupKeys.map((r) => r[g]).join(""),
		),
	);
	for (const col of ["WSX", "EDC", "TGB", "YHN"]) assert(triples.has(col));
	// Frozen Mars root ordering: a ai an ang ao e ei en eng er i n ng o ong ou u v.
	const roots = "a ai an ang ao e ei en eng er i n ng o ong ou u v".split(" "),
		fourth = (root) =>
			spec.state.groupKeys[0][spec.state.partition[roots.indexOf(root)]];
	assert.equal(fourth("an"), "R");
	for (const root of ["en", "n", "ng", "o", "ong"])
		assert.equal(fourth(root), "Q");
	for (const root of ["er", "v"]) assert.equal(fourth(root), "E");
	// Atom slots k=8 and p=12 are retained from the independently audited k/p swap.
	assert.equal(spec.state.firstKeys[8], "S");
	assert.equal(spec.state.firstKeys[12], "C");
	assert.equal(spec.memory.lower, 15);
	assert.equal(spec.memory.guard, 20);
	assert.equal(spec.memory.D, 2);
});
