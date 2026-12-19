import test from 'node:test';
import assert from 'node:assert/strict';
import {localDate,loadRecords,saveRecords,documentationCounts,requestReading,chronologicalRecords} from '../web/core.mjs';
const response=(data,ok=true)=>({ok,text:async()=>JSON.stringify(data)});
test('same-day readings call the server; exact prior sentences are retried',async()=>{
 let calls=0;const records=[{id:'old',date:'2026-12-18',role:'self',sentence:'I keep one place.'}];
 const fetcher=async()=>response({sentence:++calls===1?'I keep one place.':'I keep place '+calls+'.',raw:'raw'});
 const first=await requestReading(fetcher,{},records);records.push({...first,id:'new',date:'2026-12-18',role:'self'});
 await requestReading(fetcher,{},records);assert.equal(calls,3);
});
test('bounded retries do not recycle a repeated sentence',async()=>{
 let calls=0;await assert.rejects(requestReading(async()=>{calls++;return response({sentence:'I keep this.',raw:'raw'});},{},[{sentence:'I keep this.'}]),/four times/);assert.equal(calls,4);
});
test('server JSON errors are preserved',async()=>{await assert.rejects(requestReading(async()=>response({error:'No passage contains this image yet.'},false),{},[]),/No passage/);});
test('empty HTTP body has a useful failure message',async()=>{await assert.rejects(requestReading(async()=>({ok:true,text:async()=>''}),{},[]),/no response/);});
test('invalid stored data cannot crash the journal',()=>{assert.deepEqual(loadRecords({getItem:()=>'{broken'},'k'),[]);assert.deepEqual(loadRecords({getItem:()=>'{"wrong":true}'},'k'),[]);});
test('storage quota failure leaves in-memory data intact',()=>{const records=[{sentence:'I keep this.'}];assert.equal(saveRecords({setItem(){throw Error('quota');}},'k',records),false);assert.equal(records.length,1);});
test('documentation counts people and dates, not clicks',()=>{const counts=documentationCounts([{role:'self',date:'a'},{role:'self',date:'a'},{role:'self',date:'b'},{role:'classmate',participant:'AB'},{role:'classmate',participant:'ab'},{role:'classmate',participant:''},{role:'received',reader:'CD'},{role:'received',reader:'cd'}]);assert.deepEqual(counts,{days:2,classmates:1,received:1});});
test('local date does not depend on locale formatting',()=>{assert.equal(localDate(new Date(2026,11,18,12,0,0)),'2026-12-18');});

test('network failures explain how to reconnect locally',async()=>{
 await assert.rejects(requestReading(async()=>{throw new TypeError('Failed to fetch');},{},[]),/local voice is disconnected/);
});

test('backdated entries sort by trace date without changing saved identity or creation time',()=>{
 const records=[{id:'past',date:'2026-12-10',createdAt:'2026-12-20T12:00:00Z'},{id:'today-early',date:'2026-12-18',createdAt:'2026-12-18T10:00:00Z'},{id:'today-late',date:'2026-12-18',createdAt:'2026-12-18T11:00:00Z'}];
 assert.deepEqual(chronologicalRecords(records).map(r=>r.id),['today-late','today-early','past']);
 assert.equal(records[0].id,'past');assert.equal(records[0].createdAt,'2026-12-20T12:00:00Z');
});
