import {createHash,timingSafeEqual} from 'node:crypto';
import {Buffer} from 'node:buffer';
import {parseBatchBytes,timestampMicros,MAX_PACKET_BYTES} from '../ident-crm/validation.mjs';
import {PROFILES,QUERIES,DATASET} from './manifest.mjs';
export {MAX_PACKET_BYTES,DATASET};
const plain=v=>v!==null&&typeof v==='object'&&!Array.isArray(v)&&[Object.prototype,null].includes(Object.getPrototypeOf(v));
const bad=code=>{const e=new Error(code);e.code=code;throw e;};
const need=(v,code='CONTRACT_INVALID')=>{if(!v)bad(code);};
const keys=(v,k,code='CONTRACT_INVALID')=>need(plain(v)&&Object.keys(v).length===k.length&&k.every(x=>Object.hasOwn(v,x)),code);
const hex=v=>typeof v==='string'&&/^[a-f0-9]{64}$/.test(v);
const uuid=v=>typeof v==='string'&&/^[a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12}$/.test(v)&&v!=='00000000-0000-0000-0000-000000000000';
const id=v=>typeof v==='string'&&/^(0|[1-9]\d*|-[1-9]\d*)$/.test(v)&&v.length<=11&&BigInt(v)>=-2147483648n&&BigInt(v)<=2147483647n;
const str=(v,max=512)=>typeof v==='string'&&v.isWellFormed()&&v.length>0&&v.length<=max&&!/[\u0000-\u001f\u007f]/u.test(v);
const phone=v=>typeof v==='string'&&/^\d{1,19}$/.test(v);
const int=(v,min=0)=>Number.isSafeInteger(v)&&v>=min;
const freeze=v=>{if(v&&typeof v==='object'){Object.values(v).forEach(freeze);Object.freeze(v);}return v;};
const canonical=v=>Array.isArray(v)?'['+v.map(canonical).join(',')+']':plain(v)?'{'+Object.keys(v).sort().map(k=>JSON.stringify(k)+':'+canonical(v[k])).join(',')+'}':JSON.stringify(v);
const profileOf=type=>Object.entries(PROFILES).find(([,p])=>p.entity_type===type)?.[0];
const definition=k=>QUERIES.find(x=>x.kind===k);
const dict=new Set(['contact_group','contact_topic','job_type','cancel_reason','profession','direction','staff_ref']);
const call=new Set(['call_ref']),chat=new Set(['chat_ref','chat_message_ref','message_context']);
const patientOnly=new Set(['patient_admin_context','treatment_plan_context','treatment_plan_stage','treatment_episode_link','treatment_service_link']);
const timeFields=new Set(['requested_start','requested_end','plan_start','plan_end','deadline','valid_from','valid_to']);
const boolFields=new Set(['need_call','is_trash','need_reminder','is_active','archived']);
const extraIds=new Set(['interaction_staff','communication_staff','created_by','changed_by','inserted_by','booked_by','notified_by','cancelled_by','completed_by','record_added_by','chat_external_pk']);
const regKeys=['contract_version','environment','organization_id','clinic_id','source_id','stream_id','entity_type','source_unit_id','source_timezone','allowed_branch_ids','query_sha256','enabled','enabled_kinds','call_accounts','chat_accounts','whole_registry_context_authorized','credential_sha256'];
export function manifestDigest(profile){
  const payload='AZ-CRM-06-12-A/1\n'+profile+'\n'+QUERIES.filter(x=>x.profile===profile).sort((a,b)=>a.kind<b.kind?-1:a.kind>b.kind?1:0).map(x=>x.kind+' '+x.sql_sha256+'\n').join('');
  return createHash('sha256').update(payload,'utf8').digest('hex');
}
export function createContextRegistry(registrations,environment){
  need(Array.isArray(registrations)&&registrations.length>0&&['production','test'].includes(environment),'REGISTRATION_INVALID');
  const hashes=new Set(),streams=new Set(),slots=new Set(),sources=new Map(),entries=[];
  for(const input of registrations){
    keys(input,regKeys,'REGISTRATION_INVALID');
    const r=structuredClone(input),p=profileOf(r.entity_type);
    need(r.contract_version===1&&r.environment===environment&&p&&r.query_sha256===manifestDigest(p)&&hex(r.credential_sha256)&&
      ['organization_id','clinic_id','source_id','stream_id'].every(k=>uuid(r[k]))&&str(r.source_unit_id,128)&&str(r.source_timezone,128)&&
      typeof r.enabled==='boolean'&&typeof r.whole_registry_context_authorized==='boolean'&&Array.isArray(r.allowed_branch_ids)&&r.allowed_branch_ids.length===1&&id(r.allowed_branch_ids[0]),'REGISTRATION_INVALID');
    try{new Intl.DateTimeFormat('en',{timeZone:r.source_timezone}).format(0);}catch{bad('REGISTRATION_INVALID');}
    const slot=canonical([r.environment,r.organization_id,r.clinic_id,r.source_id,r.entity_type]);
    const srcScope=canonical([r.environment,r.organization_id,r.clinic_id,r.source_unit_id,r.source_timezone,r.allowed_branch_ids]);
    need(!hashes.has(r.credential_sha256)&&!streams.has(r.stream_id)&&!slots.has(slot)&&(!sources.has(r.source_id)||sources.get(r.source_id)===srcScope),'REGISTRATION_INVALID');
    hashes.add(r.credential_sha256);streams.add(r.stream_id);slots.add(slot);sources.set(r.source_id,srcScope);
    need(Array.isArray(r.enabled_kinds)&&r.enabled_kinds.every(k=>definition(k)?.profile===p)&&new Set(r.enabled_kinds).size===r.enabled_kinds.length&&(!r.enabled||r.enabled_kinds.length>0),'REGISTRATION_INVALID');
    need(Array.isArray(r.call_accounts)&&Array.isArray(r.chat_accounts),'REGISTRATION_INVALID');
    for(const a of r.call_accounts){keys(a,['provider_id','own_phone','phone_side'],'REGISTRATION_INVALID');need(id(a.provider_id)&&phone(a.own_phone)&&[1,2].includes(a.phone_side),'REGISTRATION_INVALID');}
    for(const a of r.chat_accounts){keys(a,['provider_id','channel_uid'],'REGISTRATION_INVALID');need(id(a.provider_id)&&str(a.channel_uid),'REGISTRATION_INVALID');}
    if(r.enabled_kinds.some(k=>call.has(k)))need(r.call_accounts.length>0,'REGISTRATION_INVALID');
    if(r.enabled_kinds.some(k=>chat.has(k)))need(r.chat_accounts.length>0,'REGISTRATION_INVALID');
    if(r.enabled_kinds.includes('patient_admin_context'))need(r.whole_registry_context_authorized,'REGISTRATION_INVALID');
    const hash=r.credential_sha256;delete r.credential_sha256;entries.push({hash:Buffer.from(hash,'hex'),binding:freeze(r)});
  }
  return Object.freeze({authenticate(value){
    if(typeof value!=='string'||!/^Bearer [a-f0-9]{64}$/.test(value))return null;
    const digest=createHash('sha256').update(value.slice(7),'ascii').digest();
    let result=null;for(const e of entries)if(timingSafeEqual(digest,e.hash))result=e.binding;
    return result;
  }});
}
const header=['contract_version','dataset','environment','organization_id','clinic_id','source_id','stream_id','entity_type','source_unit_id','source_timezone','query_sha256','sequence','batch_id','as_of_at','snapshot','scope','records'];
const scopeKeys=['record_kind','branch_id','mode','from','to','external_pk','patient_id','interest_revision','provider_id','channel_uid','own_phone','phone_side'];
const recordKeys=['record_kind','external_id','source_updated_at','source_version','data','unavailable_fields'];
const snapshotKeys=['id','page_index','is_last','expected_total_records','coverage'];
function time(s){return timestampMicros(s);}
function scope(s,b,asof){
  keys(s,scopeKeys);
  const k=s.record_kind;
  need(definition(k)?.profile===profileOf(b.entity_type)&&b.enabled_kinds.includes(k),'ENTITY_UNSUPPORTED');
  need(s.branch_id===b.allowed_branch_ids[0]&&[0,1,2].includes(s.mode),'SOURCE_BINDING_MISMATCH');
  if(dict.has(k))need(s.mode===1,'OPERATION_FORBIDDEN');
  if(patientOnly.has(k))need(s.mode===2,'OPERATION_FORBIDDEN');
  if(call.has(k)||k==='chat_ref'||k==='chat_message_ref')need(s.mode!==2,'OPERATION_FORBIDDEN');
  if(k==='patient_admin_context')need(b.whole_registry_context_authorized,'OPERATION_FORBIDDEN');
  if(s.mode===0){need(s.external_pk===null&&s.patient_id===null&&s.interest_revision===null);const from=time(s.from),to=time(s.to);need(from<to&&to-from<=2678400000000n&&to<=asof+15638400000000n);}
  if(s.mode===1)need(id(s.external_pk)&&s.from===null&&s.to===null&&s.patient_id===null&&s.interest_revision===null);
  if(s.mode===2)need(id(s.patient_id)&&str(s.interest_revision,128)&&s.from===null&&s.to===null&&s.external_pk===null);
  if(call.has(k)){
    need(s.channel_uid===null&&b.call_accounts.some(a=>a.provider_id===s.provider_id&&a.own_phone===s.own_phone&&a.phone_side===s.phone_side),'SOURCE_BINDING_MISMATCH');
  }else if(chat.has(k)){
    need(s.own_phone===null&&s.phone_side===null&&b.chat_accounts.some(a=>a.provider_id===s.provider_id&&a.channel_uid===s.channel_uid),'SOURCE_BINDING_MISMATCH');
  }else if(k==='chat_comment'){
    need(s.own_phone===null&&s.phone_side===null&&((s.provider_id===null&&s.channel_uid===null)||b.chat_accounts.some(a=>a.provider_id===s.provider_id&&a.channel_uid===s.channel_uid)),'SOURCE_BINDING_MISMATCH');
  }else need([s.provider_id,s.channel_uid,s.own_phone,s.phone_side].every(v=>v===null));
}
function validateRecord(r,s){
  keys(r,recordKeys,'ROW_INVALID');
  const k=s.record_kind,d=definition(k);
  need(r.record_kind===k&&typeof r.external_id==='string'&&r.external_id.startsWith(k+':'),'ROW_INVALID');
  const pk=r.external_id.slice(k.length+1);
  need(id(pk)&&(s.mode!==1||pk===s.external_pk),'ROW_INVALID');
  const dataFields=d.fields.filter(f=>f!=='external_pk'&&f!=='source_version');
  keys(r.data,dataFields,'ROW_INVALID');
  need(r.source_updated_at===null||typeof r.source_updated_at==='string','ROW_INVALID');
  if(r.source_updated_at!==null)time(r.source_updated_at);
  need(r.source_version===null||(d.fields.includes('source_version')&&/^[a-f0-9]{16}$/.test(r.source_version)),'ROW_INVALID');
  const allowedUnavailable=new Set([...dataFields,'source_updated_at','source_version']);
  need(Array.isArray(r.unavailable_fields)&&r.unavailable_fields.every(f=>allowedUnavailable.has(f))&&new Set(r.unavailable_fields).size===r.unavailable_fields.length,'ROW_INVALID');
  for(const f of r.unavailable_fields)need((f==='source_updated_at'||f==='source_version'?r[f]:r.data[f])===null,'ROW_INVALID');
  for(const [f,v] of Object.entries(r.data)){
    if(v===null)continue;
    need(typeof v==='string'&&v.isWellFormed()&&v.length<=MAX_PACKET_BYTES&&!v.includes('\u0000'),'ROW_INVALID');
    if(f.endsWith('_at')||timeFields.has(f))time(v);
    else if(boolFields.has(f))need(v==='0'||v==='1','ROW_INVALID');
    else if((f.endsWith('_id')&&f!=='messenger_id')||extraIds.has(f))need(id(v),'ROW_INVALID');
    else if(['provider_event_uid','channel_uid','chat_uid','message_uid'].includes(f))need(str(v),'ROW_INVALID');
  }
  if(s.mode===2){
    if(k==='patient_admin_context')need(pk===s.patient_id,'SOURCE_BINDING_MISMATCH');
    else if(Object.hasOwn(r.data,'patient_id'))need(r.data.patient_id===s.patient_id,'SOURCE_BINDING_MISMATCH');
    // manual_ticket_message is resolved by its parent in SQL at final apply.
  }
  if(call.has(k))need(r.data.provider_id===s.provider_id&&r.data[s.phone_side===1?'phone_in':'phone_out']===s.own_phone,'SOURCE_BINDING_MISMATCH');
  if(chat.has(k))need(r.data.provider_id===s.provider_id&&r.data.channel_uid===s.channel_uid,'SOURCE_BINDING_MISMATCH');
  if(k==='chat_comment'&&r.data.chat_external_pk!==null)need(s.provider_id!==null&&r.data.provider_id===s.provider_id,'SOURCE_BINDING_MISMATCH');
}
export function parseContextBatch(bytes,b){
  const p=parseBatchBytes(bytes);
  keys(p,header);
  need(b.enabled&&p.contract_version===1&&p.dataset===DATASET,'ENTITY_UNSUPPORTED');
  for(const f of ['environment','organization_id','clinic_id','source_id','stream_id','entity_type','source_unit_id','source_timezone','query_sha256'])need(p[f]===b[f],'SOURCE_BINDING_MISMATCH');
  need(int(p.sequence,1)&&uuid(p.batch_id));
  const asof=time(p.as_of_at);
  keys(p.snapshot,snapshotKeys);
  const t=p.snapshot;
  need(uuid(t.id)&&int(t.page_index)&&typeof t.is_last==='boolean'&&['complete_scope','partial_scope'].includes(t.coverage)&&
    (t.is_last?int(t.expected_total_records):t.expected_total_records===null));
  scope(p.scope,b,asof);
  need(Array.isArray(p.records)&&p.records.length<=500,'ROW_INVALID');
  const seen=new Set();
  for(const r of p.records){validateRecord(r,p.scope);need(!seen.has(r.external_id),'ROW_INVALID');seen.add(r.external_id);}
  if(p.scope.mode===1)need(p.records.length<=1,'ROW_INVALID');
  return p;
}
