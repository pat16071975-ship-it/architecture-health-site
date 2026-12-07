import fs from 'node:fs';
import path from 'node:path';
import assert from 'node:assert/strict';
import {createContextRegistry,parseContextBatch} from './ident-crm-context/contract.mjs';
const folder=process.argv[2];
const names=fs.readdirSync(folder);
const regs=['Q7','Q8','Q9'].map(k=>JSON.parse(fs.readFileSync(path.join(folder,k+'-registration.json'),'utf8')));
assert.ok(regs.every(r=>r.enabled===false));
const inactive=createContextRegistry(regs,'production');
const tokens=['a','b','c'].map(x=>x.repeat(64));
for(let i=0;i<3;i++)assert.equal(inactive.authenticate('Bearer '+tokens[i]).enabled,false);
const enabled=createContextRegistry(regs.map(r=>({...r,enabled:true})),'production');
let passed=0;
for(let i=0;i<3;i++){
 const code='Q'+(7+i), binding=enabled.authenticate('Bearer '+tokens[i]);
 for(const name of names.filter(n=>n.startsWith(code+'-')&&!n.endsWith('-registration.json'))){
   const raw=fs.readFileSync(path.join(folder,name));
   const page=parseContextBatch(raw,binding);
   assert.equal(page.records.length,1);
   assert.throws(()=>parseContextBatch(raw,inactive.authenticate('Bearer '+tokens[i])));
   passed++;
 }
}
assert.equal(passed,21);
console.log('MD_PR176_EXACT_VALIDATOR=PASS; REGISTRATION_DISABLED=3/3; WIRE_KINDS=21/21; LIVE=NONE');
