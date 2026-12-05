# AZ33 — матрица соответствия КАЖДОГО исходного показателя IDENT → AZ BAZE

**Статус:** SOURCE-ONLY на Draft PR #318, 05.12.2026. **Не допуск к публикации.** Технический источник: `docs/az33-ident-field-mapping-v1.json` (100 именованных полей и производных API). Это список **поддержки текущим исполняемым продуктом**, а не пожеланий к IDENT.

## Обязательный договор

- [AZ-IDENT-AZBAZE-001 v1.0](https://drive.google.com/file/d/11O5YdS97TfvxqQlycA27Hp70W2RSQyFG/view), §12: четыре ручных источника заменяются независимо **после** доказательства полноты и эквивалентности по периоду; при расхождении оставить действующий ручной источник и показать точную разницу
- [AZ-IDENT-AZBAZE-001 v1.1](https://drive.google.com/file/d/1gdfuxOxOQqZm68GShbSAZeMeNytSHgeQ/view), §4: правила кассового Факта, начисления, оплаты и завершённых визитов нельзя смешивать
- [AZ-REPORTS-RULES-ARCH v1.0](https://drive.google.com/file/d/1xwx6sSW7XA5Gp9MnEbzpGuHuMqeAonFE/view), GEN-01…09, M-DATE/M-MONEY/M-BAL: старый интерфейс и источники сохраняются, отсутствующее не становится нулём, оплаты и услуги различаются

## Четыре действующих ручных источника

| Исходный файл | Действующий серверный слой | Требуемая идентичная автоматическая замена | Фактическая готовность |
|---|---|---|---|
| Счета и оплаты | cash_receipts_daily | cash_operations_v1 + cash_registers_v1 | Нет: не активировано; payments_daily_v1 не содержит проверенного распределения по ККМ/ООО/ИП |
| Выручка по направлениям | daily_uploads / doctorServiceDays / laboratoryServiceDays | service_lines_v1 + providers_v1 | ДА для услуг при полном applied-окне и контроле ручного совпадения |
| Выручка по направлениям (новый оплаты) | service_payment_periods / snapshots | paid_services_period_v1 + service_payment_allocations_v1 | Нет: периодные paid и распределения отсутствуют в активных потоках |
| Завершённые приёмы | daily_uploads / completed visits | completed_visits_v1 + completed_visit_daily_v1 | Нет: текущий fact-стрим не активирован/полнота не доказана |

**Точная граница:** на EX-18-4 работают финансовый агрегат `payments_daily_v1` (режим `shadow_only`) и два подтверждённых AZ v2-потока `service_lines_v1` / `providers_v1`. По контракту v1 `PaymentsIn` — это signed поступление, **не** утверждённые кассовые чеки по `LEGAL_BY_KKM` и не `service_paid`. Остальные 5 зарегистрированных AZ v2 профилей не активированы; `paid_services_period_v1`, `completed_visit_daily_v1`, `lab_work_v1` не выдавались как готовый полный источник. Наличие SQL-проекта/поля договора не означает живую выгрузку.

## Поимённая карта полей `report_data` и вспомогательных источников

Статусы:
- **AUTO-READ** — готовый подтверждённый автоматический слой услуг, без записи в исходные ручные таблицы
- **NOT-ACTIVE** — автоматический источник отсутствует или не доказал нужный уровень полноты; текущий ручной источник остаётся
- **INDEPENDENT** — этот показатель не является данными IDENT и не заменяется
- **DERIVED** — существующая формула; зависит от достоверности перечисленных первичных полей, не имеет самостоятельной выгрузки

| Поле текущего контракта | Ручной / действующий источник | Требуемый поток / алгоритм | Статус |
|---|---|---|---|
| `doctorServiceDays.clinicDocs` | Выручка по направлениям / daily_uploads (manual control) | service_lines_v1 + providers_v1 + full_window | AUTO-READ |
| `doctorServiceDays.dentists` | Выручка по направлениям / daily_uploads (manual control) | service_lines_v1 + providers_v1 + full_window | AUTO-READ |
| `laboratoryServiceDays.orders` | Выручка по направлениям / daily_uploads (manual control) | service_lines_v1 + providers_v1 + full_window | AUTO-READ |
| `laboratoryServiceDays.services` | Выручка по направлениям / daily_uploads (manual control) | service_lines_v1 + providers_v1 + full_window | AUTO-READ |
| `_cash_rule` | Счета и оплаты / cash_receipts_daily | cash_operations_v1 + cash_registers_v1 + LEGAL_BY_KKM | NOT-ACTIVE |
| `_cash_source` | Счета и оплаты / cash_receipts_daily | cash_operations_v1 + cash_registers_v1 + LEGAL_BY_KKM | NOT-ACTIVE |
| `billedClinicDocs` | Счета и оплаты / cash_receipts_daily | cash_operations_v1 invoice_due + проверка ККМ/счёта | NOT-ACTIVE |
| `billedDentists` | Счета и оплаты / cash_receipts_daily | cash_operations_v1 invoice_due + проверка ККМ/счёта | NOT-ACTIVE |
| `billedLab` | Счета и оплаты / cash_receipts_daily | cash_operations_v1 invoice_due + проверка ККМ/счёта | NOT-ACTIVE |
| `billedLabRevenue` | Счета и оплаты / cash_receipts_daily | cash_operations_v1 invoice_due + проверка ККМ/счёта | NOT-ACTIVE |
| `billedMedicine` | Счета и оплаты / cash_receipts_daily | cash_operations_v1 invoice_due + проверка ККМ/счёта | NOT-ACTIVE |
| `billedTotal` | Счета и оплаты / cash_receipts_daily | cash_operations_v1 invoice_due + проверка ККМ/счёта | NOT-ACTIVE |
| `cashIP` | Счета и оплаты / cash_receipts_daily | cash_operations_v1 + cash_registers_v1 + LEGAL_BY_KKM | NOT-ACTIVE |
| `cashOOO` | Счета и оплаты / cash_receipts_daily | cash_operations_v1 + cash_registers_v1 + LEGAL_BY_KKM | NOT-ACTIVE |
| `cashPatientTokens` | Счета и оплаты / локальные token evidence | cash_operations_v1 + patient_key + LEGAL_BY_KKM | NOT-ACTIVE |
| `cashReceiptsDaily` | Счета и оплаты / cash_receipts_daily | cash_operations_v1 + cash_registers_v1 | NOT-ACTIVE |
| `cashTotal` | Счета и оплаты / cash_receipts_daily | cash_operations_v1 + cash_registers_v1 + LEGAL_BY_KKM | NOT-ACTIVE |
| `cashUnallocated` | Счета и оплаты / cash_receipts_daily | cash_operations_v1 + cash_registers_v1 + LEGAL_BY_KKM | NOT-ACTIVE |
| `clinicCashIP` | Счета и оплаты / cash_receipts_daily | cash_operations_v1 + cash_registers_v1 + LEGAL_BY_KKM | NOT-ACTIVE |
| `clinicCashOOO` | Счета и оплаты / cash_receipts_daily | cash_operations_v1 + cash_registers_v1 + LEGAL_BY_KKM | NOT-ACTIVE |
| `clinicDocs` | Счета и оплаты / cash_receipts_daily | cash_operations_v1 + cash_registers_v1 + LEGAL_BY_KKM | NOT-ACTIVE |
| `clinicDocsLegal` | Счета и оплаты / cash_receipts_daily | cash_operations_v1 + cash_registers_v1 + LEGAL_BY_KKM | NOT-ACTIVE |
| `clinicPrimary` | Завершённые приёмы / daily_uploads | completed_visits_v1 + completed_visit_daily_v1 | NOT-ACTIVE |
| `clinicRepeat` | Завершённые приёмы / daily_uploads | completed_visits_v1 + completed_visit_daily_v1 | NOT-ACTIVE |
| `completedVisitDaily` | Завершённые приёмы / daily_uploads | completed_visits_v1 + completed_visit_daily_v1 | NOT-ACTIVE |
| `dentCashIP` | Счета и оплаты / cash_receipts_daily | cash_operations_v1 + cash_registers_v1 + LEGAL_BY_KKM | NOT-ACTIVE |
| `dentCashOOO` | Счета и оплаты / cash_receipts_daily | cash_operations_v1 + cash_registers_v1 + LEGAL_BY_KKM | NOT-ACTIVE |
| `dentists` | Счета и оплаты / cash_receipts_daily | cash_operations_v1 + cash_registers_v1 + LEGAL_BY_KKM | NOT-ACTIVE |
| `dentistsLegal` | Счета и оплаты / cash_receipts_daily | cash_operations_v1 + cash_registers_v1 + LEGAL_BY_KKM | NOT-ACTIVE |
| `dentPrimary` | Завершённые приёмы / daily_uploads | completed_visits_v1 + completed_visit_daily_v1 | NOT-ACTIVE |
| `dentRepeat` | Завершённые приёмы / daily_uploads | completed_visits_v1 + completed_visit_daily_v1 | NOT-ACTIVE |
| `doctorPaidPeriods` | новый оплаты / service_payment_periods/snapshots | paid_services_period_v1 + allocations + provider/patient evidence | NOT-ACTIVE |
| `doctorPaidSnapshots` | новый оплаты / service_payment_periods/snapshots | paid_services_period_v1 + allocations + provider/patient evidence | NOT-ACTIVE |
| `factLab` | Счета и оплаты / cash_receipts_daily | cash_operations_v1 + cash_registers_v1 + LEGAL_BY_KKM | NOT-ACTIVE |
| `factMedicine` | Счета и оплаты / cash_receipts_daily | cash_operations_v1 + cash_registers_v1 + LEGAL_BY_KKM | NOT-ACTIVE |
| `labCashIP` | Счета и оплаты / cash_receipts_daily | cash_operations_v1 + cash_registers_v1 + LEGAL_BY_KKM | NOT-ACTIVE |
| `labCashOOO` | Счета и оплаты / cash_receipts_daily | cash_operations_v1 + cash_registers_v1 + LEGAL_BY_KKM | NOT-ACTIVE |
| `labLegal` | Счета и оплаты / cash_receipts_daily | cash_operations_v1 + cash_registers_v1 + LEGAL_BY_KKM | NOT-ACTIVE |
| `laboratoryPaidPeriods` | новый оплаты / service_payment_periods/snapshots | paid_services_period_v1 + allocations + provider/patient evidence | NOT-ACTIVE |
| `labOrders` | AZ BAZE ручной заказный показатель ЗТЛ | lab_work_v1 | NOT-ACTIVE |
| `labRevenue` | Счета и оплаты / cash_receipts_daily | cash_operations_v1 + cash_registers_v1 + LEGAL_BY_KKM | NOT-ACTIVE |
| `paidAsOf` | Выручка по направлениям (новый оплаты) / paid_services_periods | paid_services_period_v1 + service_payment_allocations_v1 | NOT-ACTIVE |
| `paidClassifiedTotal` | Выручка по направлениям (новый оплаты) / paid_services_periods | paid_services_period_v1 + service_payment_allocations_v1 | NOT-ACTIVE |
| `paidClinicDocs` | Выручка по направлениям (новый оплаты) / paid_services_periods | paid_services_period_v1 + service_payment_allocations_v1 | NOT-ACTIVE |
| `paidClinicPatients` | новый оплаты + payer intervals + cash timeline | paid_services_period_v1 + service_payment_allocations_v1 + patient_key | NOT-ACTIVE |
| `paidClinicPatientsByDoctor` | новый оплаты + payer intervals + cash timeline | paid_services_period_v1 + service_payment_allocations_v1 + patient_key | NOT-ACTIVE |
| `paidDataComplete` | Выручка по направлениям (новый оплаты) / paid_services_periods | paid_services_period_v1 + service_payment_allocations_v1 | NOT-ACTIVE |
| `paidDentistry` | Выручка по направлениям (новый оплаты) / paid_services_periods | paid_services_period_v1 + service_payment_allocations_v1 | NOT-ACTIVE |
| `paidDentists` | Выручка по направлениям (новый оплаты) / paid_services_periods | paid_services_period_v1 + service_payment_allocations_v1 | NOT-ACTIVE |
| `paidDentPatients` | новый оплаты + payer intervals + cash timeline | paid_services_period_v1 + service_payment_allocations_v1 + patient_key | NOT-ACTIVE |
| `paidDentPatientsByDoctor` | новый оплаты + payer intervals + cash timeline | paid_services_period_v1 + service_payment_allocations_v1 + patient_key | NOT-ACTIVE |
| `paidLab` | Выручка по направлениям (новый оплаты) / paid_services_periods | paid_services_period_v1 + service_payment_allocations_v1 | NOT-ACTIVE |
| `paidLabDocs` | Выручка по направлениям (новый оплаты) / paid_services_periods | paid_services_period_v1 + service_payment_allocations_v1 | NOT-ACTIVE |
| `paidPatientEvidenceComplete` | новый оплаты + payer intervals + cash timeline | paid_services_period_v1 + service_payment_allocations_v1 + patient_key | NOT-ACTIVE |
| `paidPatientPeriodFrom` | новый оплаты + payer intervals + cash timeline | paid_services_period_v1 + service_payment_allocations_v1 + patient_key | NOT-ACTIVE |
| `paidPatientPeriodTo` | новый оплаты + payer intervals + cash timeline | paid_services_period_v1 + service_payment_allocations_v1 + patient_key | NOT-ACTIVE |
| `paidPatients` | новый оплаты + payer intervals + cash timeline | paid_services_period_v1 + service_payment_allocations_v1 + patient_key | NOT-ACTIVE |
| `paidPatientsByDate` | новый оплаты / service_payment_periods/snapshots | paid_services_period_v1 + allocations + provider/patient evidence | NOT-ACTIVE |
| `paidPatientsMonthly` | новый оплаты / service_payment_periods/snapshots | paid_services_period_v1 + allocations + provider/patient evidence | NOT-ACTIVE |
| `paidServicesTotal` | Выручка по направлениям (новый оплаты) / paid_services_periods | paid_services_period_v1 + service_payment_allocations_v1 | NOT-ACTIVE |
| `paidStructure` | Выручка по направлениям (новый оплаты) / paid_services_periods | paid_services_period_v1 + service_payment_allocations_v1 | NOT-ACTIVE |
| `paidUnclassified` | Выручка по направлениям (новый оплаты) / paid_services_periods | paid_services_period_v1 + service_payment_allocations_v1 | NOT-ACTIVE |
| `paidVisitAttribution` | Выручка по направлениям (новый оплаты) / paid_services_periods | paid_services_period_v1 + service_payment_allocations_v1 | NOT-ACTIVE |
| `paidVisitMatched` | Выручка по направлениям (новый оплаты) / paid_services_periods | paid_services_period_v1 + service_payment_allocations_v1 | NOT-ACTIVE |
| `paidVisitUnmatched` | Выручка по направлениям (новый оплаты) / paid_services_periods | paid_services_period_v1 + service_payment_allocations_v1 | NOT-ACTIVE |
| `payerEvidenceKind` | Счета и оплаты / локальные token evidence | cash_operations_v1 + patient_key + LEGAL_BY_KKM | NOT-ACTIVE |
| `payerEvidenceVersion` | Счета и оплаты / локальные token evidence | cash_operations_v1 + patient_key + LEGAL_BY_KKM | NOT-ACTIVE |
| `payerTokens` | Счета и оплаты / локальные token evidence | cash_operations_v1 + patient_key + LEGAL_BY_KKM | NOT-ACTIVE |
| `primary` | Завершённые приёмы / daily_uploads | completed_visits_v1 + completed_visit_daily_v1 | NOT-ACTIVE |
| `repeat` | Завершённые приёмы / daily_uploads | completed_visits_v1 + completed_visit_daily_v1 | NOT-ACTIVE |
| `serviceBilled` | Выручка по направлениям (новый оплаты) / paid_services_periods | paid_services_period_v1 + service_payment_allocations_v1 | NOT-ACTIVE |
| `serviceDebtClosing` | Выручка по направлениям (новый оплаты) / paid_services_periods | paid_services_period_v1 + service_payment_allocations_v1 | NOT-ACTIVE |
| `serviceDebtOpening` | Выручка по направлениям (новый оплаты) / paid_services_periods | paid_services_period_v1 + service_payment_allocations_v1 | NOT-ACTIVE |
| `avg25` | report_data / existing AZ planning or 2025 baseline | NONE | INDEPENDENT |
| `date` | report_data.date | DATE_ONLY | INDEPENDENT |
| `leadsClinic` | AZ BAZE marketing / CRM / Метрика | CRM linked attribution | INDEPENDENT |
| `leadsDent` | AZ BAZE marketing / CRM / Метрика | CRM linked attribution | INDEPENDENT |
| `leadsDentLost` | AZ BAZE marketing / CRM / Метрика | CRM linked attribution | INDEPENDENT |
| `leadsReserve` | AZ BAZE marketing / CRM / Метрика | CRM linked attribution | INDEPENDENT |
| `marketingSources` | AZ BAZE marketing / CRM / Метрика | CRM linked attribution | INDEPENDENT |
| `marketingSourcesAsOf` | AZ BAZE marketing / CRM / Метрика | CRM linked attribution | INDEPENDENT |
| `plan` | report_data / existing AZ planning or 2025 baseline | NONE | INDEPENDENT |
| `pp25` | report_data / existing AZ planning or 2025 baseline | NONE | INDEPENDENT |
| `avgCheck` | existing reports/index.html derive / reports/period-view.js | existing verified source fields + approved formulas | DERIVED |
| `clinicAvg` | existing reports/index.html derive / reports/period-view.js | existing verified source fields + approved formulas | DERIVED |
| `clinicPPDay` | existing reports/index.html derive / reports/period-view.js | existing verified source fields + approved formulas | DERIVED |
| `clinicRev` | existing reports/index.html derive / reports/period-view.js | existing verified source fields + approved formulas | DERIVED |
| `convClinic` | existing reports/index.html derive / reports/period-view.js | existing verified source fields + approved formulas | DERIVED |
| `convDent` | existing reports/index.html derive / reports/period-view.js | existing verified source fields + approved formulas | DERIVED |
| `dentAvg` | existing reports/index.html derive / reports/period-view.js | existing verified source fields + approved formulas | DERIVED |
| `dentPPDay` | existing reports/index.html derive / reports/period-view.js | existing verified source fields + approved formulas | DERIVED |
| `dentRev` | existing reports/index.html derive / reports/period-view.js | existing verified source fields + approved formulas | DERIVED |
| `due` | existing reports/index.html derive / reports/period-view.js | existing verified source fields + approved formulas | DERIVED |
| `execution` | existing reports/index.html derive / reports/period-view.js | existing verified source fields + approved formulas | DERIVED |
| `factTotal` | existing reports/index.html derive / reports/period-view.js | existing verified source fields + approved formulas | DERIVED |
| `labAvg` | existing reports/index.html derive / reports/period-view.js | existing verified source fields + approved formulas | DERIVED |
| `paidPatientsCalc` | existing reports/index.html derive / reports/period-view.js | existing verified source fields + approved formulas | DERIVED |
| `ppDay` | existing reports/index.html derive / reports/period-view.js | existing verified source fields + approved formulas | DERIVED |
| `totalConv` | existing reports/index.html derive / reports/period-view.js | existing verified source fields + approved formulas | DERIVED |
| `totalLeads` | existing reports/index.html derive / reports/period-view.js | existing verified source fields + approved formulas | DERIVED |

## Проверка соответствия значений и защита от ошибок

1. **Реальный полный день IDENT:** `coverage=full_window`, применён `applied_at`, `day_heads.invalidated=0`, корректное сопоставление исполнителя, неизменный `snapshot_id`.
2. **Нет ручной контрольной выгрузки за день:** разрешено использовать автоматический полный сервисный снимок; показывать происхождение `no_manual_control`, но не заявлять `сверено`.
3. **Есть полная ручная услуга за тот же день:** сравнивать карты начислений по всем стоматологам и специалистам в копейках, отдельно ЗТЛ (услуги и количество счетов). Без сопоставления по ФИО пациента или номеру счёта как идентификатору.
4. **Разница/повреждённая ручная запись:** `MANUAL_CONTROL_MISMATCH`, `used_in_report=false` за этот день, прежний ручной read-view сохраняется; серверный full snapshot хранится отдельно. Причины видны в `identIntegration.comparison_days[*].manual_control` и `blocked_days`.
5. **Совпадение:** `manual_control=matched`, `used_in_report=true`, единственный автоматический сервисный итог замещает ручной в read-view; архив `daily_uploads` и оригинальный XLSX не переписываются.
6. **Завершённый и текущий день:** данные группируются по исходному `report_date` (дате счёта), не дате выгрузки; текущий день предварителен. Повторный полный снимок — **замена** версии, не добавление.
7. **Оплаты и касса:** НЕ брать `billed_amount` из `service_lines_v1` для `factMedicine`, `cashTotal`, `dentists` или `paidServicesTotal`. Кассовый Факт ждёт Q04/Q06+доказанную ККМ, `новый оплаты` — Q07/Q08 и доказанное `recognition_date`, визиты — Q10 с фактическим статусом. Исторический `Назыров Уктам Алиевич` остаётся ключом оригинальной оплаты; показанное ФИО каноническое.
8. **Без изменения UI:** колонки врачей, «Оплачено / Услуги», цвет оплат, календарные диапазоны, сохранение/скрытие, собственный реестр ЗТЛ, планы и маркетинг не перепроектируются. Если нет ручной кассовой записи и платежного факта, денежный ноль не выдумывать.

## Не закрытые в этом разрешении зависимости

- `cash_operations_v1` + проверенные `cash_registers_v1` и `LEGAL_BY_KKM`: пока нет полного ежедневного юридического Факта, данные «Счета и оплаты» нельзя выключать
- `service_payment_allocations_v1` + `paid_services_period_v1`: пока нет признания оплат по услугам и подтверждённой периодной аллокации, «новый оплаты» нельзя выключать
- `completed_visits_v1` + доказанные `completed_visit_daily_v1`: пока нет полного подтверждения первичных/повторных приёмов, «Завершённые приёмы» нельзя выключать
- Справочник `lab_work_v1` и идентичность заказов ЗТЛ: не считать уникальные сервисные счета эквивалентом внутреннего заказа

**Прямой запрет:** не просить владельца запускать SQL на EX-18-4, не изменять IDENT, CRM, VPS или существующие потоки в рамках этого SOURCE-ONLY PR. Пока недостающие потоки не готовы, их статусы — **NOT-ACTIVE**, а не «реализовано». Полностью заменить четыре ручные выгрузки одним имеющимся сервисным пакетом технически невозможно без нарушения договора.

## Автоматические доказательства

- `python -m unittest -v test_ident_management_field_map test_ident_az_v2` — проверка 100 полей, семантики источников, отсутствия синтетического Факта, fail-closed контроля ручной/автоматической суммы и сохранности оригиналов
- `node --test reports/test-management-ident-daily.cjs` — последняя дата подтверждённых услуг, без ручной новой записи, правильное ФИО без дублирования
- `node tests/verify-doctor-balance.cjs` — строка «Оплаты / Услуги», прежние оплаты, новый ФИО, баланс и отсутствие двойного счёта
- Общие workflow GitHub Actions для сохранения версий периодов, кассы, ЗТЛ, финансовой модели и дашборда

