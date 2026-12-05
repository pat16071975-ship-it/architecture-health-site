/* SOURCE-ONLY regression tests. No database or live IDENT connection. */
'use strict';
const assert=require('node:assert/strict');
const test=require('node:test');
const fs=require('node:fs');
const path=require('node:path');
const view=require('./management-ident-daily.js');

const correct='Назыров Уктамжон Жумавоевич';
const old='Назыров Уктам Алиевич';
const auto=[
  {date:'2026-12-03',complete:true,dentists:{[correct]:100.25,'Другой врач':90},clinicDocs:{}},
  {date:'2026-12-04',complete:true,dentists:{[correct]:2100,'Другой врач':450},clinicDocs:{'Врач клиники':1300}},
  {date:'2026-12-05',complete:true,dentists:{[correct]:500},clinicDocs:{}}
];
const proof={
  service_state:'automatic_ready',
  automatic_days:[
    {date:'2026-12-03',observed_at:'2026-12-05T08:00:07Z'},
    {date:'2026-12-04',observed_at:'2026-12-05T08:00:07Z'},
    {date:'2026-12-05',observed_at:'2026-12-05T08:00:07Z'}
  ]
};

test('applied full automatic day is visible when manual report_data ends on Dec 3',()=>{
  const manual={'2026-12-03':{date:'2026-12-03',dentists:{[old]:777}}};
  const untouched=JSON.stringify(manual),originalAuto=JSON.stringify(auto);
  view.configure(auto,proof,[{date:'2026-12-04',services:900,orders:3}]);
  assert.equal(view.latestDate(manual),'2026-12-05');
  assert.equal(view.totalFor('2026-12-04','dentists'),2550);
  assert.equal(view.totalFor('2026-12-04','clinicDocs'),1300);
  assert.equal(view.totalDoctors('2026-12-04'),3850);
  assert.equal(view.laboratoryFor('2026-12-04'),900);
  assert.equal(view.amountFor('2026-12-04','dentists',old),2100);
  assert.equal(view.amountFor('2026-12-04','dentists',correct),2100);
  assert.equal(view.amountFor('2026-12-04','dentists','Отсутствующий врач'),0);
  assert.match(view.dateStatus('2026-12-04',false),/Ручная запись отсутствует.*IDENT/);
  assert.equal(JSON.stringify(manual),untouched,'manual data must remain unchanged');
  assert.equal(JSON.stringify(auto),originalAuto,'received auto values must not be mutated');
});

test('Nazirov has exactly one visible name; historical payment key remains usable',()=>{
  assert.equal(view.displayName(old),correct);
  assert.equal(view.displayName(correct),correct);
  assert.equal(view.stableName(correct),old);
  assert.equal(view.stableName(old),old);
  assert.equal(view.amountFor('2026-12-04','dentists',old),
               view.amountFor('2026-12-04','dentists',correct));
});

test('a provider carrying both aliases fails closed instead of doubling sums',()=>{
  view.configure([{date:'2026-12-04',complete:true,
    dentists:{[old]:100,[correct]:100},clinicDocs:{}}],proof,[]);
  assert.equal(view.totalFor('2026-12-04','dentists'),null);
  assert.equal(view.amountFor('2026-12-04','dentists',correct),null);
  assert.equal(view.totalDoctors('2026-12-04'),null);
});

test('invalid amounts and incomplete/unconfirmed days remain absent, not zero',()=>{
  view.configure([{date:'2026-12-04',complete:true,
    dentists:{'Чужой врач':Number.NaN},clinicDocs:{}}],proof,[]);
  assert.equal(view.totalFor('2026-12-04','dentists'),null);
  view.configure([{date:'2026-12-04',complete:false,dentists:{[correct]:0},clinicDocs:{}}],proof,[]);
  assert.equal(view.totalFor('2026-12-04','dentists'),null);
  assert.equal(view.day('2026-12-04'),null);
  view.configure(auto,{service_state:'blocked',automatic_days:proof.automatic_days},[]);
  assert.equal(view.totalFor('2026-12-04','dentists'),null);
  assert.equal(view.latestDate({'2026-12-03':{}}),'2026-12-03');
  assert.equal(view.formatMoney(null),'—');
});

test('accrual surface never replaces cash, paid or stored management data',()=>{
  const index=fs.readFileSync(path.join(__dirname,'index.html'),'utf8');
  const menu=fs.readFileSync(path.join(__dirname,'menu.html'),'utf8');
  const storage=fs.readFileSync(path.join(__dirname,'../az-baze-auth/report_storage.py'),'utf8');
  const period=fs.readFileSync(path.join(__dirname,'period-view.js'),'utf8');
  const identUi=fs.readFileSync(path.join(__dirname,'management-ident-daily.js'),'utf8');
  assert.match(identUi,/Начислено врачами \(IDENT\)/);
  assert.match(identUi,/Начислено стоматология \(IDENT\)/);
  assert.doesNotMatch(identUi,/doctorColumn\(|data-ident-header|data-ident-cell/);
  assert.match(index,/>Оплачено<\/th>/);
  assert.match(index,/management-ident-daily\.js/);
  assert.match(index,/managementStableName\(raw\)/);
  assert.match(index,/managementDisplayName\(name\)/);
  assert.match(menu,/integration\.automatic_days/);
  assert.match(menu,/Ручные данные по/);
  assert.match(menu,/Услуги IDENT за/);
  assert.match(storage,/IDENT_INTEGRATION=payload\.identIntegration\|\|null/);
  assert.match(storage,/azManagementIdentDaily\?\.configure\(DOCTOR_SERVICE_DAYS,IDENT_INTEGRATION,LAB_SERVICE_DAYS\)/);
  assert.match(storage,/azManagementIdentDaily\?\.latestDate\(SERVER_STORE\)/);
  assert.match(period,/Начислено врачами \(IDENT\)/);
  assert.doesNotMatch(storage,/data\[day\]\s*=\s*ident_az_reports/);
});
