"use strict";
// ID-based publication only: equal old scores do not establish a v7 contract.
function tableColumns(publication, headers, rows, ids, key, raws) {
	if (
		!publication ||
		key.startsWith("ckt-v52-") ||
		headers.some((h) => /6\.1/.test(typeof h === "string" ? h : h.label))
	)
		return { headers, rows, ids, raws };
	const at = headers.findIndex((h) =>
		/CKT(?:-T)?\s*v?5\.2/.test(typeof h === "string" ? h : h.label),
	);
	if (
		at < 0 &&
		!key.startsWith("selection-") &&
		!["benchmark", "fair", "r11-results"].includes(key)
	)
		return { headers, rows, ids, raws };
	const insertAt = at < 0 ? headers.length : at + 1;
	const esc = (s) =>
		String(s).replace(
			/[&<>"']/g,
			(c) =>
				({
					"&": "&amp;",
					"<": "&lt;",
					">": "&gt;",
					'"': "&quot;",
					"'": "&#39;",
				})[c],
		);
	const h = headers.slice(),
		r = rows.map((x) => x.slice()),
		v = rows.map((x, i) => (raws[i] || Array(x.length).fill(null)).slice());
	h.splice(insertAt, 0, { label: "CKT 6.1 (v7) ↓", help: "cktV61" });
	for (let i = 0; i < r.length; i++) {
		const id =
				ids[i] || String(r[i][at]).match(/data-ckt-v52-id="([^"]+)"/)?.[1],
			record = publication.schemes[id],
			score = record?.score;
		r[i].splice(
			insertAt,
			0,
			Number.isFinite(score)
				? `<span data-production-ckt="v61" data-ckt-v61-id="${esc(id)}" title="冻结 v7；${esc(record.profile || "")}；五轨四次幂；经典键道／三拼均值10">${score.toFixed(9)}</span>`
				: "—",
		);
		v[i].splice(insertAt, 0, Number.isFinite(score) ? score : null);
	}
	return { headers: h, rows: r, ids, raws: v };
}
function uiScript() {
	return `<script id="ckt-v61-ui">\n${tableColumns.toString()}\n(function(){
 const old=cktV52TableColumns;
 cktV52TableColumns=function(...args){const r=old(...args);return tableColumns(D.cktV61,r.headers,r.rows,r.ids,args[3],r.raws)};
 UG.cktV61={title:'CKT 6.1 (v7)',brief:'标准路径五轨、分口径比例、四次幂；经典键道／三拼同参数均值10。',detail:'单字及二三四五字以上；按冻结 v7 标准路径、同口径比例计算。此列为默认费用，仅导入布局及辅序均核对的已评测条目，未评测为 —。历史 v6-CW150 是另一指标。',direction:'越低越好'};
 const panel=snowJiandaoPolicyPanel;
 snowJiandaoPolicyPanel=function(native){const old=panel(native),c=D.cktV61?.schemes[native.id];if(!c||native.id==='T2126-QAZ7-M15-RP34-ER')return old;
 const a=native.publication?.policyAudit,robust=a?.selectionTarget==='CKT6.1-v7-4096-minimax-relative-regret'&&a.robustness?.selected?
 '<p>144 组标准辅序、4096 点费用网格，按最大相对遗憾值选择；当前 '+num(a.robustness.selected.maxRelativeRegretPercent,6)+'%，原辅序 '+num(a.robustness.baseline.maxRelativeRegretPercent,6)+'%。此稳定性范围是离散费用网格。</p>':'';
 return old+'<section class="card" data-ckt61-v7="'+esc(native.id)+'"><h3>CKT 6.1 (v7) · 五轨复评</h3><p>经典键道／三拼同参数主分均值10；五轨四次幂。当前辅序：'+esc(Object.values(c.policy).join('/'))+'。默认费用分数 '+num(c.score,9)+'；以下倍数统一放大加辅、选重、扫描和翻页费。</p>'+uxTable(['费用倍数','CKT 6.1 (v7)'],[1,2,3,5].map(f=>[f+'×',num(c.scenarios[f],9)]),[],'ckt-v61-scenarios')+robust+'</section>'};
})();\n</script>`;
}
module.exports = { tableColumns, uiScript };
