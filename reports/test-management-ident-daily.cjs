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

test('visit-only date is an independent MTD view, without creating cash records',()=>{
  const a={date:'2026-12-04',primary:2,repeat:35,dentPrimary:2,dentRepeat:35,clinicPrimary:null,clinicRepeat:null};
  const b={date:'2026-12-05',primary:3,repeat:39,dentPrimary:3,dentRepeat:39,clinicPrimary:null,clinicRepeat:null};
  const store={'2026-12-03':{date:'2026-12-03',cashTotal:900,primary:1,repeat:10}};
  const before=JSON.stringify(store);
  view.configure([],{completed_visit_days:[a,b]});
  assert.equal(view.latestDate(store),b.date);
  assert.equal(view.visit(a.date).repeat,35);
  assert.equal(view.visitMetric(a.date,'ppDay'),0.5);
  assert.equal(view.visitMetric(a.date,'clinicPPDay'),null);
  assert.equal(view.visitMetric(a.date,'cashTotal'),undefined);
  assert.equal(view.visitMetric(a.date,'totalConv'),null);
  assert.equal(view.visit('2026-12-06'),null);
  assert.match(view.dateStatus(a.date,false),/Ручная запись отсутствует.*завершённые приёмы/);
  const p=view.periodVisits(Object.values(store),'2026-12-01','2026-12-31');
  assert.equal(p.values.repeat,39);
  assert.equal(p.values.clinicPrimary,null);
  assert.equal(p.aligned,false);
  assert.deepEqual(p.dates,[b.date]);
  assert.equal(JSON.stringify(store),before);
  view.configure([],{completed_visit_days:[a,a,b,{date:'2026-12-06',primary:null,repeat:0}]});
  assert.equal(view.visit(a.date),null);
  assert.equal(view.visit('2026-12-06'),null);
  view.configure([],null);
  assert.equal(view.visit(b.date),null);
});

test('cash-only date supplies the existing receipt core and never paid services',()=>{
  const a={date:'2026-12-04',cashTotal:553990,cashOOO:186640,cashIP:367350};
  const b={date:'2026-12-05',cashTotal:554990,cashOOO:187640,cashIP:367350};
  const store={'2026-12-03':{date:'2026-12-03',cashTotal:900,cashOOO:400,cashIP:500,paidServicesTotal:777}};
  const before=JSON.stringify(store);
  view.configure([],{cash_core_days:[a,b]});
  assert.equal(view.latestDate(store),b.date);
  assert.equal(view.cashMetric(a.date,'factTotal'),553990);
  assert.equal(view.cashMetric(a.date,'cashOOO'),186640);
  assert.equal(view.cashMetric(a.date,'paidServicesTotal'),undefined);
  assert.equal(view.cashMetric(a.date,'billedTotal'),undefined);
  assert.equal(view.cashMetric(a.date,'execution'),null);
  assert.equal(view.cashMetric(a.date,'execution',{date:a.date,plan:1107980}),0.5);
  assert.match(view.dateStatus(a.date,false),/кассовый Факт и ООО\/ИП/);
  const p=view.periodCash(Object.values(store),'2026-12-01','2026-12-31');
  assert.equal(p.values.factTotal,554990);
  assert.equal(p.aligned,false);
  assert.deepEqual(p.dates,[b.date]);
  assert.equal(JSON.stringify(store),before);
  view.configure([],{cash_core_days:[a,a,b,{date:'2026-12-06',cashTotal:1,cashOOO:2,cashIP:3}]});
  assert.equal(view.cash(a.date),null);
  assert.equal(view.cash('2026-12-06'),null);
  view.configure([],null);
  assert.equal(view.cash(b.date),null);
});

test('initial report date follows the Novosibirsk closed-day morning cutoff',()=>{
  view.configure([{date:'2026-12-07',complete:true}],{
    service_state:'automatic_ready',automatic_days:[
      {date:'2026-12-07',observed_at:'2026-12-06T20:00:11Z'}]});
  const store={'2026-12-06':{date:'2026-12-06'},'2026-12-07':{date:'2026-12-07'}};
  assert.equal(view.initialDate(store,new Date('2026-12-07T01:55:00Z')),'2026-12-06');
  assert.equal(view.initialDate(store,new Date('2026-12-07T08:00:00Z')),'2026-12-07');
  assert.equal(view.initialDate(store,new Date('2026-12-06T18:00:00Z')),'2026-12-06');
  assert.equal(view.initialDate({},new Date('2026-12-07T01:55:00Z')),'2026-12-06');
});

test('confirmed billed totals are not cash or paid services',()=>{
  const d='2026-12-02';
  view.configure([],{billed_core_days:[{date:d,billedTotal:445580}]});
  assert.equal(view.billedMetric(d,'billedTotal'),445580);
  assert.equal(view.billedMetric(d,'paidServicesTotal'),undefined);
  assert.equal(view.cash(d),null);
  assert.equal(view.billed('2026-12-03'),null);
  assert.equal(view.periodBilled([],'2026-12-01','2026-12-31').value,445580);
  assert.match(view.dateStatus(d,false),/выставлено счетов/);
  view.configure([],{billed_core_days:[{date:d,billedTotal:445580},{date:d,billedTotal:1}]});
  assert.equal(view.billed(d),null);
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
