'use strict';
// Shared wire representation only; all UI/scoring callers retain six-column rows.
function decodeTonedFilterPackedRows(packed, pool) {
 if (!packed) return null;
 if (packed.version === 1) {
  return packed.rows.map(row => {
   if (!Number.isInteger(row[0]) || row[0] < 0 || row[0] >= pool.rows.length || row.length !== 3) throw new Error('Invalid toned filter reference');
   const [text, reading, weight, kind] = pool.rows[row[0]];
   return [text, reading, row[1], row[2], weight, kind];
  });
 }
 if (packed.version === 2) {
  if (typeof packed.codes !== 'string') throw new Error('Invalid toned filter encoding');
  const lines = packed.codes ? packed.codes.split('\n') : [];
  let indices = null;
  if (!packed.sequential) {
   if (typeof packed.indices !== 'string') throw new Error('Invalid toned filter reference');
   indices = packed.indices ? packed.indices.split(',').map(x => parseInt(x, 36)) : [];
   if (indices.length !== lines.length) throw new Error('Invalid toned filter reference');
  }
  return lines.map((line, i) => {
   const idx = indices ? indices[i] : i;
   if (!Number.isInteger(idx) || idx < 0 || idx >= pool.rows.length) throw new Error('Invalid toned filter reference');
   let main, terminal;
   const tab = line.indexOf('\t');
   if (tab >= 0) { main = line.slice(0, tab); terminal = line.slice(tab + 1); }
   else {
    const sp = line.indexOf(' ');
    if (sp >= 0) { main = line.slice(0, sp); terminal = main + line.slice(sp + 1); }
    else { main = line; terminal = line; }
   }
   const [text, reading, weight, kind] = pool.rows[idx];
   return [text, reading, main, terminal, weight, kind];
  });
 }
 throw new Error('Invalid toned filter encoding');
}
function encodeTonedFilterPackedV2(rows, pool, index) {
 let sequential = true;
 const indices = [];
 const codes = [];
 for (let i = 0; i < rows.length; i++) {
  const [text, reading, main, terminal, weight, kind] = rows[i];
  const descriptor = [text, reading, weight, kind];
  const sig = JSON.stringify(descriptor);
  let idx = index.get(sig);
  if (idx === undefined) { idx = pool.rows.length; pool.rows.push(descriptor); index.set(sig, idx); }
  if (idx !== i) sequential = false;
  indices.push(idx);
  if (terminal === main) codes.push(main);
  else if (terminal.startsWith(main)) codes.push(main + ' ' + terminal.slice(main.length));
  else codes.push(main + '\t' + terminal);
 }
 return sequential
  ? { version: 2, sequential: true, codes: codes.join('\n') }
  : { version: 2, sequential: false, indices: indices.map(x => x.toString(36)).join(','), codes: codes.join('\n') };
}
function restoreTonedFilterPayload(data) {
 const pool=data.tonedFilterRowPool;
 if(!pool)return data;
 if(pool.version!==1||!Array.isArray(pool.rows))throw new Error('Unknown toned filter pool');
 const schemes=data.tonedContractBenchmark?.schemes||{};
 const natives=[schemes.snowJiandao,...Object.values(schemes.research||{})].filter(Boolean);
 for(const native of natives){
  const packed=native.filterRowsPacked;if(!packed)continue;
  if(native.filterRows)throw new Error('Invalid toned filter encoding');
  native.filterRows=decodeTonedFilterPackedRows(packed,pool);delete native.filterRowsPacked;
 }
 delete data.tonedFilterRowPool;return data;
}
if(typeof module!=='undefined')module.exports={restoreTonedFilterPayload,decodeTonedFilterPackedRows,encodeTonedFilterPackedV2};
