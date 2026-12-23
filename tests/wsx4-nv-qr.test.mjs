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
		word4: "41",
	});
	assert(Math.abs(spec.ckt61.scenarios[5] - 8.483301438134822) < 1e-12);
	assert.equal(spec.auxiliaryAudit.selected.key, "21/231/41");
});
test("QR mapping retains six same-column rhyme groups and k->S / p->R initials", () => {
	const triples = new Set(
		spec.state.groupKeys[0].map((_, g) =>
			spec.state.groupKeys.map((r) => r[g]).join(""),
		),
	);
	for (const col of ["WSX", "EDC", "TGB", "YHN", "RFN", "QLZ", "PKM", "WJB"])
		assert(triples.has(col), "missing triple " + col);
	// Frozen Mars root ordering: a ai an ang ao e ei en eng er i n ng o ong ou u v.
	const roots = "a ai an ang ao e ei en eng er i n ng o ong ou u v".split(" "),
		fourth = (root) =>
			spec.state.groupKeys[0][spec.state.partition[roots.indexOf(root)]];
	assert.equal(fourth("an"), "R");
	for (const root of ["e", "ei", "n"]) assert.equal(fourth(root), "Q");
	for (const root of ["en", "ng", "o", "ou"]) assert.equal(fourth(root), "P");
	for (const root of ["a", "er", "ong", "v"]) assert.equal(fourth(root), "W");
	for (const root of ["ao", "eng"]) assert.equal(fourth(root), "E");
	// Atom slots k=8 (k->S) and p=12 (p->R) from 2-hop certified 2debfa94 [C].
	assert.equal(spec.state.firstKeys[8], "S");
	assert.equal(spec.state.firstKeys[12], "R");
	assert.equal(spec.memory.lower, 15);
	assert.equal(spec.memory.guard, 20);
	assert.equal(spec.memory.D, 2);
});
