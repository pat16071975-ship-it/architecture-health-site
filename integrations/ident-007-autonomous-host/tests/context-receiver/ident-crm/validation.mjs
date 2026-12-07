/** MD64-IDENT-CRM-CONTRACT-001 v1.1. No source IO or implicit normalization. */
export const MAX_PACKET_BYTES = 512 * 1024;
export const ENTITY_TYPES = Object.freeze([
  'patient_index', 'patient_details', 'practitioner',
  'work_interval', 'schedule_block', 'appointment',
]);

const HTTP = Object.freeze({
  CONTRACT_INVALID: 400, SOURCE_BINDING_MISMATCH: 403,
  SNAPSHOT_CONFLICT: 409, PAYLOAD_TOO_LARGE: 413,
  ENTITY_UNSUPPORTED: 422, QUERY_PROFILE_UNKNOWN: 422, ROW_INVALID: 422,
});

export class ContractError extends Error {
  constructor(code) {
    super(code); // Never include a path, value, patient, source payload or secret.
    this.name = 'ContractError';
    this.code = code;
    this.httpStatus = HTTP[code] ?? 400;
    this.retryable = false;
  }
}
const fail = (code = 'CONTRACT_INVALID') => { throw new ContractError(code); };
const ensure = (condition, code = 'CONTRACT_INVALID') => { if (!condition) fail(code); };
const has = (obj, key) => Object.hasOwn(obj, key);
const isObject = value => value !== null && typeof value === 'object' && !Array.isArray(value)
  && (Object.getPrototypeOf(value) === Object.prototype || Object.getPrototypeOf(value) === null);
const integer = (value, min = 0) => Number.isSafeInteger(value) && value >= min;
const text = (value, max = 128, min = 1) => typeof value === 'string'
  && value.isWellFormed() && Array.from(value).length >= min && Array.from(value).length <= max;
const trimmedText = (value, max) => text(value, max) && value === value.trim();
const nullable = (value, predicate) => value === null || predicate(value);
const uuid = value => typeof value === 'string'
  && /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/.test(value)
  && value !== '00000000-0000-0000-0000-000000000000';
const hex = (value, count) => typeof value === 'string' && new RegExp(`^[0-9a-f]{${count}}$`).test(value);

function sqlInteger(value, tiny = false) {
  if (!text(value) || !/^(?:0|[1-9]\d*|-[1-9]\d*)$/.test(value)) return false;
  const parsed = BigInt(value);
  return tiny ? parsed >= 0n && parsed <= 255n : parsed >= -2147483648n && parsed <= 2147483647n;
}

function shape(value, required, optional = [], code = 'CONTRACT_INVALID') {
  ensure(isObject(value), code);
  const permitted = new Set([...required, ...optional]);
  // Unknown keys are a contract error even inside a record (§20).
  ensure(Object.keys(value).every(key => permitted.has(key)));
  ensure(required.every(key => has(value, key)), code);
}

function uniqueArray(value, predicate, { max = Infinity, min = 0, code = 'CONTRACT_INVALID' } = {}) {
  ensure(Array.isArray(value) && value.length >= min && value.length <= max, code);
  ensure(value.every(item => predicate(item)) && new Set(value).size === value.length, code);
}

/** Strict JSON keeps exact input bytes outside the parser; decoded duplicate keys are rejected. */
export function parseBatchBytes(bytes) {
  ensure(bytes instanceof Uint8Array);
  if (bytes.byteLength > MAX_PACKET_BYTES) fail('PAYLOAD_TOO_LARGE');
  ensure(bytes.byteLength > 0);
  let input;
  try { input = new TextDecoder('utf-8', { fatal: true, ignoreBOM: true }).decode(bytes); }
  catch { fail(); }
  let pos = 0;
  const whitespace = () => { while (/[\x20\t\r\n]/.test(input[pos] ?? '\0')) pos++; };
  function readString() {
    ensure(input[pos] === '"');
    const start = pos++;
    while (pos < input.length) {
      const code = input.charCodeAt(pos);
      if (code === 34) {
        pos++;
        let value;
        try { value = JSON.parse(input.slice(start, pos)); } catch { fail(); }
        ensure(value.isWellFormed());
        return value;
      }
      ensure(code >= 0x20);
      if (code === 92) {
        pos++;
        const escaped = input[pos++];
        if (escaped === 'u') {
          ensure(/^[0-9a-fA-F]{4}$/.test(input.slice(pos, pos + 4)));
          pos += 4;
        } else ensure(['"', '\\', '/', 'b', 'f', 'n', 'r', 't'].includes(escaped));
      } else pos++;
    }
    fail();
  }
  function readValue(depth) {
    ensure(depth <= 12);
    whitespace();
    const ch = input[pos];
    if (ch === '"') return readString();
    if (ch === '{') {
      pos++;
      const obj = {};
      const keys = new Set();
      whitespace();
      if (input[pos] === '}') { pos++; return obj; }
      while (pos < input.length) {
        whitespace();
        const key = readString();
        ensure(!keys.has(key));
        keys.add(key);
        whitespace();
        ensure(input[pos++] === ':');
        const value = readValue(depth + 1);
        Object.defineProperty(obj, key, { value, enumerable: true, writable: true, configurable: true });
        whitespace();
        const delimiter = input[pos++];
        if (delimiter === '}') return obj;
        ensure(delimiter === ',');
      }
      fail();
    }
    if (ch === '[') {
      pos++;
      const values = [];
      whitespace();
      if (input[pos] === ']') { pos++; return values; }
      while (pos < input.length) {
        values.push(readValue(depth + 1));
        whitespace();
        const delimiter = input[pos++];
        if (delimiter === ']') return values;
        ensure(delimiter === ',');
      }
      fail();
    }
    for (const [literal, value] of [['true', true], ['false', false], ['null', null]]) {
      if (input.startsWith(literal, pos)) { pos += literal.length; return value; }
    }
    const match = input.slice(pos).match(/^-?(?:0|[1-9]\d*)(?:\.\d+)?(?:[eE][+-]?\d+)?/);
    ensure(match !== null);
    pos += match[0].length;
    const value = Number(match[0]);
    ensure(Number.isFinite(value));
    // A fractional token must not become a valid integer after IEEE-754 rounding.
    // Keep ordinary fractional values for the record/envelope type validator.
    if (Number.isInteger(value)) {
      const parts = /^-?(\d+)(?:\.(\d+))?(?:[eE]([+-]?\d+))?$/.exec(match[0]);
      const digits = parts[1] + (parts[2] ?? '');
      const scale = Number(parts[3] ?? 0) - (parts[2]?.length ?? 0);
      ensure(/^0+$/.test(digits) || scale >= 0
        || (-scale <= digits.length && /^0+$/.test(digits.slice(scale))));
    }
    return value;
  }
  const value = readValue(1);
  whitespace();
  ensure(pos === input.length);
  return value;
}

export function isCalendarDate(value) {
  if (typeof value !== 'string' || !/^\d{4}-\d{2}-\d{2}$/.test(value)) return false;
  const [year, month, day] = value.split('-').map(Number);
  if (year < 1 || month < 1 || month > 12 || day < 1) return false;
  const leap = year % 4 === 0 && (year % 100 !== 0 || year % 400 === 0);
  return day <= [31, leap ? 29 : 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31][month - 1];
}

/** Exact microseconds: Date alone would turn a factual event at cutoff into one before it. */
export function timestampMicros(value, code = 'CONTRACT_INVALID') {
  ensure(typeof value === 'string', code);
  const match = /^(\d{4}-\d{2}-\d{2})T(\d{2}):(\d{2}):(\d{2})(?:\.(\d{1,6}))?Z$/.exec(value);
  ensure(match !== null && isCalendarDate(match[1]), code);
  ensure(Number(match[2]) < 24 && Number(match[3]) < 60 && Number(match[4]) < 60, code);
  const millis = Date.parse(`${match[1]}T${match[2]}:${match[3]}:${match[4]}Z`);
  ensure(Number.isFinite(millis), code);
  return BigInt(millis) * 1000n + BigInt((match[5] ?? '').padEnd(6, '0'));
}
function timestamp(value) {
  try { timestampMicros(value); return true; } catch { return false; }
}

function zoneFormatter(zone) {
  ensure(text(zone, 128) && /^[A-Za-z_]+(?:\/[A-Za-z0-9_+\-]+)*$/.test(zone));
  try {
    return new Intl.DateTimeFormat('en-GB', {
      timeZone: zone, calendar: 'iso8601', numberingSystem: 'latn',
      year: 'numeric', month: '2-digit', day: '2-digit',
      hour: '2-digit', minute: '2-digit', second: '2-digit', hourCycle: 'h23',
    });
  } catch { fail(); }
}
function localParts(value, formatter) {
  const micros = timestampMicros(value);
  const millis = micros < 0n ? (micros - 999n) / 1000n : micros / 1000n;
  const parts = Object.fromEntries(formatter.formatToParts(new Date(Number(millis)))
    .filter(part => part.type !== 'literal').map(part => [part.type, part.value]));
  return {
    date: `${parts.year.padStart(4, '0')}-${parts.month}-${parts.day}`,
    time: `${parts.hour}:${parts.minute}:${parts.second}`,
    micros,
  };
}
function addDays(date, count) {
  const changed = new Date(Date.parse(`${date}T00:00:00Z`) + count * 86400000);
  const result = changed.toISOString().slice(0, 10);
  ensure(isCalendarDate(result));
  return result;
}
function midnightMatches(timestampValue, expectedDate, formatter) {
  const p = localParts(timestampValue, formatter);
  return p.date === expectedDate && p.time === '00:00:00' && p.micros % 1000000n === 0n;
}

const DATA_FIELDS = Object.freeze({
  patient_index: {
    required: ['display_name', 'birth_precision', 'phones', 'record_status', 'source_status'],
    optional: ['last_name', 'first_name', 'patronymic', 'birth_date', 'birth_year', 'external_card_number', 'replacement_external_id'],
    nested: ['phones.raw', 'phones.relation', 'phones.is_primary'],
  },
  patient_details: {
    required: ['visit_summary_coverage'],
    optional: ['email', 'source_gender', 'gender', 'first_visit_date', 'last_visit_date', 'completed_visit_count', 'related_practitioner_ids'],
    nested: ['visit_summary_coverage.kind', 'visit_summary_coverage.from', 'visit_summary_coverage.to_exclusive'],
  },
  practitioner: {
    required: ['display_name', 'is_active', 'branches'],
    optional: ['last_name', 'first_name', 'patronymic', 'specialties', 'rooms'],
    nested: ['specialties.external_id', 'specialties.name', 'branches.external_id', 'branches.name', 'rooms.external_id', 'rooms.branch_external_id', 'rooms.name'],
  },
  work_interval: {
    required: ['practitioner_external_id', 'work_date', 'starts_at', 'ends_at', 'branch_external_id', 'room_external_id'],
    optional: [], nested: [],
  },
  schedule_block: {
    required: ['practitioner_external_id', 'room_external_id', 'branch_external_id', 'starts_at', 'ends_at', 'kind', 'source_kind', 'calendar_linked'],
    optional: [], nested: [],
  },
  appointment: {
    required: ['patient_external_id', 'practitioner_external_id', 'branch_external_id', 'room_external_id', 'starts_at', 'ends_at', 'status', 'source_status', 'actual_started_at', 'actual_ended_at', 'arrived_at', 'cancelled_at', 'source_cancel_reason_id'],
    optional: ['source_created_at', 'completed_at', 'source_visit_type', 'rescheduled_from_external_id', 'rescheduled_to_external_id'],
    nested: [],
  },
});
const ROW = 'ROW_INVALID';

function optionalField(data, key, predicate) { if (has(data, key)) ensure(predicate(data[key]), ROW); }
function uniqueObjects(values, key) { ensure(new Set(values.map(value => value[key])).size === values.length, ROW); }
function commonNames(data) {
  ensure(nullable(data.display_name, value => trimmedText(value, 255)), ROW);
  for (const field of ['last_name', 'first_name', 'patronymic']) {
    optionalField(data, field, value => nullable(value, item => trimmedText(item, 128)));
  }
}
function validatePatientIndex(data, unavailable) {
  commonNames(data);
  ensure(['exact', 'year', 'unknown'].includes(data.birth_precision), ROW);
  optionalField(data, 'birth_date', value => nullable(value, isCalendarDate));
  optionalField(data, 'birth_year', value => nullable(value, item => integer(item, 1) && item <= 9999));
  if (data.birth_precision === 'exact') {
    ensure(isCalendarDate(data.birth_date) && !unavailable.has('birth_date'), ROW);
    if (data.birth_year !== undefined && data.birth_year !== null) ensure(data.birth_year === Number(data.birth_date.slice(0, 4)), ROW);
  }
  if (data.birth_precision === 'year') ensure(integer(data.birth_year, 1) && data.birth_year <= 9999 && !unavailable.has('birth_year'), ROW);
  ensure(data.record_status === 'unknown' && unavailable.has('record_status'), ROW);
  ensure(nullable(data.source_status, value => sqlInteger(value)), ROW);
  if (data.source_status === null) ensure(unavailable.has('source_status'), ROW);
  optionalField(data, 'external_card_number', value => nullable(value, item => trimmedText(item, 128)));
  optionalField(data, 'replacement_external_id', value => value === null);
  ensure(unavailable.has('replacement_external_id'), ROW);
  if (data.phones === null) { ensure(unavailable.has('phones'), ROW); return; }
  ensure(Array.isArray(data.phones) && data.phones.length <= 20, ROW);
  if (unavailable.has('phones')) ensure(data.phones.length > 0, ROW);
  for (const phone of data.phones) {
    shape(phone, ['raw', 'relation', 'is_primary'], [], ROW);
    ensure(trimmedText(phone.raw, 64), ROW);
    ensure(phone.relation === 'unknown' && phone.is_primary === null, ROW);
    ensure(unavailable.has('phones.relation') && unavailable.has('phones.is_primary'), ROW);
  }
  uniqueObjects(data.phones, 'raw');
}

function validatePatientDetails(data, unavailable) {
  optionalField(data, 'email', value => nullable(value, item => trimmedText(item, 320) && /^[^\s@]+@[^\s@]+$/.test(item)));
  optionalField(data, 'source_gender', value => nullable(value, item => sqlInteger(item, true)));
  optionalField(data, 'gender', value => value === 'unknown' && unavailable.has('gender'));
  for (const field of ['first_visit_date', 'last_visit_date']) optionalField(data, field, value => nullable(value, isCalendarDate));
  optionalField(data, 'completed_visit_count', value => nullable(value, item => integer(item)));
  shape(data.visit_summary_coverage, ['kind', 'from', 'to_exclusive'], [], ROW);
  const coverage = data.visit_summary_coverage;
  ensure(['all_available_history', 'window', 'unavailable'].includes(coverage.kind), ROW);
  if (coverage.kind === 'window') ensure(isCalendarDate(coverage.from) && isCalendarDate(coverage.to_exclusive) && coverage.from < coverage.to_exclusive, ROW);
  else ensure(coverage.from === null && coverage.to_exclusive === null, ROW);
  if (coverage.kind === 'unavailable') {
    for (const field of ['first_visit_date', 'last_visit_date', 'completed_visit_count']) {
      ensure(data[field] === undefined || data[field] === null, ROW);
      if (has(data, field)) ensure(unavailable.has(field), ROW);
    }
  }
  if (data.first_visit_date && data.last_visit_date) ensure(data.first_visit_date <= data.last_visit_date, ROW);
  if (data.completed_visit_count === 0 && !unavailable.has('completed_visit_count')) {
    ensure(coverage.kind !== 'unavailable' && (data.first_visit_date == null) && (data.last_visit_date == null), ROW);
  }
  if (has(data, 'related_practitioner_ids')) uniqueArray(data.related_practitioner_ids, sqlInteger, { code: ROW });
}

function branchAllowed(branch, scope) {
  ensure(sqlInteger(branch), ROW);
  if (scope) ensure(scope.branch_external_ids.includes(branch), 'SOURCE_BINDING_MISMATCH');
}
function validatePractitioner(data, unavailable, scope) {
  commonNames(data);
  if (data.display_name === null) ensure(unavailable.has('display_name'), ROW);
  ensure(nullable(data.is_active, value => typeof value === 'boolean'), ROW);
  if (data.is_active === null) ensure(unavailable.has('is_active'), ROW);
  if (has(data, 'specialties')) {
    ensure(Array.isArray(data.specialties) && data.specialties.length <= 50, ROW);
    for (const specialty of data.specialties) {
      shape(specialty, ['external_id', 'name'], [], ROW);
      ensure(sqlInteger(specialty.external_id) && trimmedText(specialty.name, 255), ROW);
    }
    uniqueObjects(data.specialties, 'external_id');
  }
  if (data.branches === null) ensure(unavailable.has('branches'), ROW);
  else {
    ensure(Array.isArray(data.branches), ROW);
    for (const branch of data.branches) {
      shape(branch, ['external_id', 'name'], [], ROW);
      branchAllowed(branch.external_id, scope);
      ensure(nullable(branch.name, value => trimmedText(value, 255)), ROW);
    }
    uniqueObjects(data.branches, 'external_id');
  }
  if (has(data, 'rooms')) {
    if (data.rooms === null) ensure(unavailable.has('rooms'), ROW);
    else {
      ensure(Array.isArray(data.rooms), ROW);
      for (const room of data.rooms) {
        shape(room, ['external_id', 'branch_external_id', 'name'], [], ROW);
        ensure(sqlInteger(room.external_id, true), ROW);
        branchAllowed(room.branch_external_id, scope);
        ensure(nullable(room.name, value => trimmedText(value, 400)), ROW);
      }
      uniqueObjects(data.rooms, 'external_id');
    }
  }
}

function validateInterval(data, scope) {
  ensure(timestamp(data.starts_at) && timestamp(data.ends_at), ROW);
  ensure(timestampMicros(data.starts_at) < timestampMicros(data.ends_at), ROW);
  branchAllowed(data.branch_external_id, scope);
  ensure(sqlInteger(data.room_external_id, true), ROW);
}

export function deriveAppointmentStatus(data, asOfAt, unavailableFields = []) {
  const cutoff = timestampMicros(asOfAt, ROW);
  const unavailable = new Set(unavailableFields);
  const facts = ['actual_started_at', 'actual_ended_at', 'arrived_at', 'cancelled_at'];
  if (facts.some(key => unavailable.has(key)) || unavailable.has('source_cancel_reason_id')) return 'unknown';
  const [start, end, arrived, cancelled] = facts.map(key => data[key] === null ? null : timestampMicros(data[key], ROW));
  if ([start, end, arrived, cancelled].some(value => value !== null && value >= cutoff)
    || (end !== null && (start === null || end <= start))
    || (cancelled !== null && (start !== null || end !== null))) return 'unknown';
  if (cancelled !== null) return 'cancelled';
  if (data.source_cancel_reason_id !== null) return 'unknown';
  if (start !== null && end !== null) return 'done';
  if (start !== null) return 'in_progress';
  if (arrived !== null) return 'arrived';
  return 'unknown';
}

/** Validate a single normalized source record. context uses envelope snake_case names. */
export function validateRecord(entityType, record, context = {}) {
  ensure(ENTITY_TYPES.includes(entityType), 'ENTITY_UNSUPPORTED');
  shape(record, ['external_id', 'operation', 'source_updated_at', 'source_version', 'unavailable_fields', 'data', 'tombstone'], [], ROW);
  ensure(sqlInteger(record.external_id) && record.operation === 'upsert' && record.tombstone === null, ROW);
  ensure(nullable(record.source_updated_at, timestamp), ROW);
  ensure(nullable(record.source_version, value => hex(value, 16)), ROW);
  const fields = DATA_FIELDS[entityType];
  const unavailablePaths = new Set(['source_updated_at', 'source_version', ...fields.required, ...fields.optional, ...fields.nested]);
  uniqueArray(record.unavailable_fields, value => typeof value === 'string' && unavailablePaths.has(value), { code: ROW });
  const unavailable = new Set(record.unavailable_fields);
  if (entityType === 'patient_index' || entityType === 'patient_details') {
    ensure(record.source_updated_at === null && record.source_version === null
      && unavailable.has('source_updated_at') && unavailable.has('source_version'), ROW);
  } else if (record.source_version === null) ensure(unavailable.has('source_version'), ROW);
  shape(record.data, fields.required, fields.optional, ROW);
  const data = record.data;
  const scope = context.scope;
  if (entityType === 'patient_index') validatePatientIndex(data, unavailable);
  if (entityType === 'patient_details') validatePatientDetails(data, unavailable);
  if (entityType === 'practitioner') validatePractitioner(data, unavailable, scope);
  if (['work_interval', 'schedule_block', 'appointment'].includes(entityType)) {
    validateInterval(data, scope);
    ensure(nullable(data.practitioner_external_id, sqlInteger), ROW);
    if (entityType !== 'schedule_block') ensure(data.practitioner_external_id !== null, ROW);
    for (const field of ['practitioner_external_id', 'room_external_id', 'branch_external_id']) {
      if (entityType === 'schedule_block' && field === 'practitioner_external_id') continue;
      ensure(!unavailable.has(field), ROW);
    }
    const selection = scope?.selection;
    if (selection?.kind === 'time_window') {
      ensure(timestampMicros(data.ends_at) > timestampMicros(selection.from)
        && timestampMicros(data.starts_at) < timestampMicros(selection.to_exclusive), ROW);
    }
    if (selection?.kind === 'id_set') ensure(selection.external_ids.includes(record.external_id), 'SOURCE_BINDING_MISMATCH');
    if (selection?.kind === 'patient_set') ensure(timestampMicros(data.ends_at) > timestampMicros(selection.history_from), ROW);
  }
  if (entityType === 'work_interval') {
    ensure(isCalendarDate(data.work_date), ROW);
    if (scope) ensure(data.work_date >= scope.selection.date_from && data.work_date < scope.selection.date_to_exclusive, ROW);
    if (context.source_timezone) {
      const formatter = zoneFormatter(context.source_timezone);
      ensure(localParts(data.starts_at, formatter).date === data.work_date
        && localParts(data.ends_at, formatter).date === data.work_date, ROW);
    }
  }
  if (entityType === 'schedule_block') {
    ensure(data.kind === 'reserve' && sqlInteger(data.source_kind) && typeof data.calendar_linked === 'boolean', ROW);
  }
  if (entityType === 'appointment') {
    ensure(sqlInteger(data.patient_external_id) && !unavailable.has('patient_external_id'), ROW);
    ensure(data.source_status === null && unavailable.has('source_status'), ROW);
    optionalField(data, 'source_visit_type', value => value === null);
    ensure(unavailable.has('source_visit_type'), ROW);
    for (const field of ['actual_started_at', 'actual_ended_at', 'arrived_at', 'cancelled_at', 'source_created_at', 'completed_at']) {
      optionalField(data, field, value => nullable(value, timestamp));
    }
    ensure(nullable(data.source_cancel_reason_id, sqlInteger), ROW);
    for (const field of ['rescheduled_from_external_id', 'rescheduled_to_external_id']) {
      optionalField(data, field, value => nullable(value, sqlInteger));
      if (data[field] != null) ensure(data[field] !== record.external_id, ROW);
    }
    ensure(context.as_of_at !== undefined, ROW);
    ensure(data.status === deriveAppointmentStatus(data, context.as_of_at, record.unavailable_fields), ROW);
    if (data.completed_at != null) ensure(data.status === 'done'
      && timestampMicros(data.completed_at) === timestampMicros(data.actual_ended_at), ROW);
  }
  return record;
}

function validateSelection(batch, formatter) {
  const { entity_type: entity, scope: { selection }, as_of_at: asOf } = batch;
  ensure(isObject(selection) && typeof selection.kind === 'string');
  const localDate = localParts(asOf, formatter).date;
  const workFrom = addDays(localDate, -7);
  const endDate = addDays(localDate, 181);
  const observedFrom = addDays(localDate, -30);
  switch (selection.kind) {
    case 'all':
      shape(selection, ['kind']);
      ensure(entity === 'patient_index');
      break;
    case 'date_window':
      shape(selection, ['kind', 'date_from', 'date_to_exclusive']);
      ensure(entity === 'work_interval' && selection.date_from === workFrom && selection.date_to_exclusive === endDate);
      break;
    case 'time_window': {
      shape(selection, ['kind', 'from', 'to_exclusive']);
      ensure(['schedule_block', 'appointment'].includes(entity));
      ensure(timestampMicros(selection.from) < timestampMicros(selection.to_exclusive));
      ensure(midnightMatches(selection.from, entity === 'schedule_block' ? workFrom : observedFrom, formatter)
        && midnightMatches(selection.to_exclusive, endDate, formatter));
      break;
    }
    case 'patient_set':
      shape(selection, ['kind', 'interest_revision', 'history_from', 'history_to_exclusive', 'include_all_future']);
      ensure(['patient_details', 'appointment'].includes(entity) && text(selection.interest_revision));
      ensure(timestampMicros(selection.history_to_exclusive) === timestampMicros(asOf));
      if (entity === 'patient_details') ensure(selection.history_from === null && selection.include_all_future === false);
      else ensure(selection.include_all_future === true && midnightMatches(selection.history_from, addDays(localDate, -365), formatter));
      break;
    case 'id_set':
      shape(selection, ['kind', 'external_ids']);
      ensure(['schedule_block', 'appointment'].includes(entity));
      uniqueArray(selection.external_ids, sqlInteger, { min: 1, max: 500 });
      break;
    case 'practitioner_scope':
      shape(selection, ['kind', 'work_date_from', 'work_date_to_exclusive', 'observed_from', 'observed_to_exclusive', 'interest_revision']);
      ensure(entity === 'practitioner' && text(selection.interest_revision));
      ensure(selection.work_date_from === workFrom && selection.work_date_to_exclusive === endDate);
      ensure(midnightMatches(selection.observed_from, observedFrom, formatter)
        && midnightMatches(selection.observed_to_exclusive, endDate, formatter));
      break;
    default: fail();
  }
}

/** Pure validation. Stateful sequence, snapshot, id_set and interests checks live in the store. */
export function validateBatch(batch, registration) {
  shape(batch, ['contract_version', 'dataset', 'entity_type', 'source_id', 'stream_id', 'batch_id', 'sequence', 'source_timezone', 'query_started_at', 'as_of_at', 'observed_at', 'query_sha256', 'scope', 'extraction', 'snapshot', 'records']);
  ensure(batch.contract_version === 1 && batch.dataset === 'md_crm_v1');
  ensure(ENTITY_TYPES.includes(batch.entity_type), 'ENTITY_UNSUPPORTED');
  ensure(uuid(batch.source_id) && uuid(batch.stream_id) && uuid(batch.batch_id));
  ensure(integer(batch.sequence, 1) && hex(batch.query_sha256, 64));
  const queryStarted = timestampMicros(batch.query_started_at);
  const asOf = timestampMicros(batch.as_of_at);
  const observed = timestampMicros(batch.observed_at);
  ensure(queryStarted <= asOf && asOf <= observed);
  const formatter = zoneFormatter(batch.source_timezone);
  shape(batch.scope, ['source_unit_id', 'branch_external_ids', 'selection']);
  ensure(text(batch.scope.source_unit_id));
  uniqueArray(batch.scope.branch_external_ids, sqlInteger, { min: batch.entity_type === 'patient_index' ? 0 : 1 });
  shape(batch.extraction, ['mode', 'cursor_from', 'cursor_to']);
  ensure(batch.extraction.mode === 'snapshot' && batch.extraction.cursor_from === null && batch.extraction.cursor_to === null);
  shape(batch.snapshot, ['id', 'page_index', 'is_last', 'expected_total_records', 'coverage']);
  ensure(uuid(batch.snapshot.id) && integer(batch.snapshot.page_index) && typeof batch.snapshot.is_last === 'boolean');
  ensure(['complete_scope', 'partial_scope'].includes(batch.snapshot.coverage));
  ensure(batch.snapshot.is_last ? integer(batch.snapshot.expected_total_records) : batch.snapshot.expected_total_records === null);
  ensure(Array.isArray(batch.records) && batch.records.length <= 500);
  validateSelection(batch, formatter);

  ensure(isObject(registration), 'SOURCE_BINDING_MISMATCH');
  for (const key of ['source_id', 'stream_id', 'entity_type', 'source_timezone']) {
    ensure(batch[key] === registration[key], 'SOURCE_BINDING_MISMATCH');
  }
  ensure(batch.scope.source_unit_id === registration.source_unit_id, 'SOURCE_BINDING_MISMATCH');
  ensure(Array.isArray(registration.allowed_branch_ids)
    && batch.scope.branch_external_ids.every(id => registration.allowed_branch_ids.includes(id)), 'SOURCE_BINDING_MISMATCH');
  if (batch.entity_type === 'patient_index') ensure(registration.whole_patient_registry_authorized === true, 'SOURCE_BINDING_MISMATCH');
  ensure(Array.isArray(registration.query_profiles) && registration.query_profiles.some(profile =>
    profile.query_sha256 === batch.query_sha256 && Array.isArray(profile.selection_kinds)
    && profile.selection_kinds.includes(batch.scope.selection.kind)), 'QUERY_PROFILE_UNKNOWN');
  const ids = new Set();
  for (const record of batch.records) {
    validateRecord(batch.entity_type, record, batch);
    ensure(!ids.has(record.external_id), 'SNAPSHOT_CONFLICT');
    ids.add(record.external_id);
  }
  if (batch.snapshot.is_last && batch.snapshot.page_index === 0) ensure(batch.snapshot.expected_total_records === batch.records.length, 'SNAPSHOT_CONFLICT');
  return batch;
}
