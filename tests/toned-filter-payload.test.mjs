import test from 'node:test';
import assert from 'node:assert/strict';
import {execFileSync} from 'node:child_process';
import payload from '../tools/toned_filter_payload.js';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import zlib from 'node:zlib';
import scorer from '../tools/score_completion_ckt_v4.js';
import semantics from '../tools/auxiliary_semantics.js';
test('Python wire compaction and Node/browser restoration are lossless and idempotent',()=>{
 const rows=[['你好','ni3 hao3','ABCD','ABCDE',17,'word2'],['甲','jia0','BA','BAAE',4,'character']];
 const original={tonedContractBenchmark:{schemes:{snowJiandao:{filterRows:rows},research:{a:{filterRows:[rows[0],['你好','ni3 hao3','XYZW','XYZWA',17,'word2']]}}}}};
 const script="import sys,json;sys.path.insert(0,'tools');from toned_filter_payload import compact,restore;d=json.load(sys.stdin);before=json.dumps(d);compact(d);wire=json.dumps(d);restore(d);assert json.dumps(d)==before;print(wire)";
 const wire=JSON.parse(execFileSync('python',['-X','utf8','-c',script],{input:JSON.stringify(original),encoding:'utf8'}));
 assert.equal(wire.tonedFilterRowPool.rows.length,2);
 assert.equal(wire.tonedContractBenchmark.schemes.research.a.filterRowsPacked.rows.length,2);
 assert.deepEqual(payload.restoreTonedFilterPayload(wire),original);
 assert.deepEqual(payload.restoreTonedFilterPayload(wire),original);
});
test('invalid references fail instead of silently corrupting filter rows',()=>{
 const d={tonedFilterRowPool:{version:1,rows:[]},tonedContractBenchmark:{schemes:{snowJiandao:{filterRowsPacked:{version:1,rows:[[0,'A','AA']]}}}}};
 assert.throws(()=>payload.restoreTonedFilterPayload(d),/reference/);
});

test('scoring loader restores legacy and shared-row payloads with auxiliary semantics intact',t=>{
 const directory=fs.mkdtempSync(path.join(os.tmpdir(),'toned-payload-'));
 t.after(()=>fs.rmSync(directory,{recursive:true,force:true}));
 for(const toneKeysByTone of ['IEUAO','IVUAO']){
  const rows=[['甲','jia3','AB','ABCD',4,'character']];
  const expected={entries:[{id:'roundtrip',tone:toneKeysByTone}],tonedContractBenchmark:{schemes:{snowJiandao:{filterRows:rows}}}};
  const packed={entries:expected.entries,tonedFilterRowPool:{version:1,rows:[['甲','jia3',4,'character']]},tonedContractBenchmark:{schemes:{snowJiandao:{filterRowsPacked:{version:1,rows:[[0,'AB','ABCD']]}}}}};
  for(const wire of [expected,packed]){
   const filename=path.join(directory,'artifact.html');
   fs.writeFileSync(filename,`<script id="payload">${zlib.gzipSync(JSON.stringify(wire)).toString('base64')}</script>`);
   const restored=scorer.loadPayload(filename);
   assert.deepEqual(restored,expected);
   const actual=semantics.auxiliarySemantics(restored.entries[0].tone);
   assert.equal(actual.toneKeysByTone,toneKeysByTone);
   assert.equal(actual.shapeKeysByMeaning,toneKeysByTone==='IEUAO'?'AEUIO':'AVUIO');
   assert.equal(semantics.toneKeysFromShapeKeys(actual.shapeKeysByMeaning),toneKeysByTone);
   assert.equal(actual.toneDigitsByShapeMeaning,'42310');
  }
 }
});

test('version 2 compact filterRowsPacked round-trips losslessly across Node and Python',()=>{
 const rows=[
  ['你好','ni3 hao3','ABCD','ABCDE',17,'word2'],
  ['甲','jia0','BA','BA',4,'character'],
  ['乙','yi3','CD','EFGH',9,'character'],
 ];
 const pool={version:1,rows:[]},index=new Map();
 const v2Seq=payload.encodeTonedFilterPackedV2(rows,pool,index);
 assert.equal(v2Seq.version,2);
 assert.equal(v2Seq.sequential,true);
 const v2NonSeq=payload.encodeTonedFilterPackedV2([rows[2],rows[0]],pool,index);
 assert.equal(v2NonSeq.version,2);
 assert.equal(v2NonSeq.sequential,false);
 const wire={tonedFilterRowPool:pool,tonedContractBenchmark:{schemes:{snowJiandao:{filterRowsPacked:v2Seq},research:{b:{filterRowsPacked:v2NonSeq}}}}};
 const expected={tonedContractBenchmark:{schemes:{snowJiandao:{filterRows:rows},research:{b:{filterRows:[rows[2],rows[0]]}}}}};
 assert.deepEqual(payload.restoreTonedFilterPayload(structuredClone(wire)),expected);
 const pyOut=execFileSync('python',['-X','utf8','-c',"import sys,json;sys.path.insert(0,'tools');from toned_filter_payload import restore;d=json.load(sys.stdin);print(json.dumps(restore(d),ensure_ascii=False))"],{input:JSON.stringify(wire),encoding:'utf8'});
 assert.deepEqual(JSON.parse(pyOut),expected);
 const bad={tonedFilterRowPool:{version:1,rows:[]},tonedContractBenchmark:{schemes:{snowJiandao:{filterRowsPacked:{version:2,sequential:true,codes:'AB'}}}}};
 assert.throws(()=>payload.restoreTonedFilterPayload(bad),/reference/);
});
