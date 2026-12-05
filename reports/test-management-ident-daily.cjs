/* Synthetic SOURCE-ONLY tests; no SQL writes or IDENT calls. */
'use strict';
const assert=require('node:assert/strict');
const test=require('node:test');
const fs=require('node:fs');
const path=require('node:path');
const view=require('./management-ident-daily.js');
const old='Назыров Уктам Алиевич';
const correct='Назыров Уктамжон Жумавоевич';
const manual={'2026-12-03':{dentists:{[old]:777}}};
const days=[
  {date:'2026-12-04',complete:true,dentists:{[correct]:2100},clinicDocs:{}},
  {date:'2026-12-05',complete:true,dentists:{[correct]:500},clinicDocs:{}}
];
const integration={
  service_state:'automatic_ready',
  automatic_days:[
    {date:'2026-12-04',observed_at:'2026-12-05T08:00:07Z'},
    {date:'2026-12-05',observed_at:'2026-12-05T08:00:07Z'}
  ]
};

test('applied IDENT days determine latest date without writing manual report_data',()=>{
  const manualBefore=JSON.stringify(manual),servicesBefore=JSON.stringify(days);
  view.configure(days,integration);
  assert.equal(view.latestDate(manual),'2026-12-05');
  assert.equal(view.day('2026-12-04').complete,true);
  assert.match(view.dateStatus('2026-12-04',false),/Ручная запись отсутствует.*IDENT/);
  assert.match(view.dateStatus('2026-12-04',false),/данные оплат отдельно/);
  assert.equal(JSON.stringify(manual),manualBefore);
  assert.equal(JSON.stringify(days),servicesBefore);
});

test('Nazirov uses one displayed name and existing historical payment key',()=>{
  assert.equal(view.displayName(old),correct);
  assert.equal(view.displayName(correct),correct);
  assert.equal(view.stableName(correct),old);
  assert.equal(view.stableName(old),old);
});

test('unapplied, partial, duplicated or invalid days never appear as verified',()=>{
  view.configure([{date:'2026-12-04',complete:false}],integration);
  assert.equal(view.day('2026-12-04'),null);
  view.configure(days,{service_state:'blocked',automatic_days:integration.automatic_days});
  assert.equal(view.latestDate(manual),'2026-12-03');
  view.configure(days,{service_state:'automatic_ready',automatic_days:[
    integration.automatic_days[0],integration.automatic_days[0]]});
  assert.equal(view.day('2026-12-04'),null);
});

test('manual mismatch is visible in the existing date status, without new columns',()=>{
  const contract={service_state:'automatic_ready',automatic_days:[
    {date:'2026-12-03',observed_at:'2026-12-05T08:00:07Z'}],
    comparison_days:[{date:'2026-12-04',status:'different',
      reason:'MANUAL_CONTROL_MISMATCH',manual_control:'manual_lines_mismatch',
      line_discrepancies:{manual_only_bills:2,ident_only_bills:3}}]};
  view.configure(days,contract);
  assert.equal(view.latestDate(manual),'2026-12-04');
  assert.equal(view.day('2026-12-04'),null);
  const status=view.dateStatus('2026-12-04',true);
  assert.match(status,/ТРЕБУЕТ ВНИМАНИЯ/);
  assert.match(status,/не заменили ручной источник/);
  assert.match(status,/ручных 2, IDENT 3/);
});

test('original paid fields and columns survive; no additional money widgets',()=>{
  const index=fs.readFileSync(path.join(__dirname,'index.html'),'utf8');
  const menu=fs.readFileSync(path.join(__dirname,'menu.html'),'utf8');
  const script=fs.readFileSync(path.join(__dirname,'management-ident-daily.js'),'utf8');
  const backend=fs.readFileSync(path.join(__dirname,'../az-baze-auth/ident_az_reports.py'),'utf8');
  const storage=fs.readFileSync(path.join(__dirname,'../az-baze-auth/report_storage.py'),'utf8');
  const period=fs.readFileSync(path.join(__dirname,'period-view.js'),'utf8');
  assert.match(index,/>Оплачено<\/th>/);
  assert.match(index,/management-ident-daily\.js/);
  assert.doesNotMatch(script,/doctorColumn\(|data-ident-header|data-ident-metric|az-ident-daily-metric/);
  assert.doesNotMatch(period,/Начислено врачами \(IDENT\)|Начислено стоматология \(IDENT\)/);
  assert.match(menu,/integration\.automatic_days/);
  assert.match(menu,/Ручные данные по/);
  assert.match(menu,/Услуги IDENT за/);
  assert.match(storage,/IDENT_INTEGRATION=payload\.identIntegration\|\|null/);
  assert.match(storage,/azManagementIdentDaily\?\.configure\(DOCTOR_SERVICE_DAYS,IDENT_INTEGRATION,LAB_SERVICE_DAYS\)/);
  assert.match(storage,/azManagementIdentDaily\?\.latestDate\(SERVER_STORE\)/);
  assert.match(backend,/doctors_by_day\=\{r\["date"\]:r for r in doctor_days\}/);
  assert.match(backend,/for r in new_doctors:\s+doctors_by_day\[r\["date"\]\]=r/);
  assert.match(backend,/No writes in either real DB/);
  assert.doesNotMatch(storage,/data\[day\]\s*=\s*ident_az_reports/);
});
