// Exact AZ-CRM-06-12-A source archive SHA256 4a6988e3d7643ea8ea7184428b012da142fe220109dadac7c012a5a8c4514dda.
// Alias list and SQL hashes transcribed from verified mapping.json, not inferred schema.
export const PROFILES=Object.freeze({
  "Q7": {
    "entity_type": "communication_context",
    "stream_id": "f4ed568c-7ea0-5695-80ec-9cd33c0ad40b",
    "query_sha256": "d4cf9374e394ff6210f636dc460cd6a06dc379688e3cda2d7038c24040e68ea6"
  },
  "Q8": {
    "entity_type": "workflow_context",
    "stream_id": "f34c3581-5fa8-519b-abac-c7117d1baa08",
    "query_sha256": "b8f795f3b35db469ec24a391f054af178828cf40f7493d9e2523f34bdc03a615"
  },
  "Q9": {
    "entity_type": "patient_treatment_context",
    "stream_id": "fc33cb6e-1a29-5f76-98db-b7f8d6e56931",
    "query_sha256": "182e4d37e12b1e555116a4dc3bab9b3d8b8734250aec9288cad6e4d8c300ec76"
  }
});
export const QUERIES=Object.freeze([
  {
    "profile": "Q7",
    "kind": "call_ref",
    "sql_sha256": "7fcb0c2c68b0580fae6c0edce1c1daec0435d375f41a895ff9d1ba2fd98d72c5",
    "fields": [
      "external_pk",
      "provider_id",
      "provider_event_uid",
      "event_at",
      "wait_seconds",
      "talk_seconds",
      "direction_raw",
      "phone_in",
      "phone_out",
      "inserted_by",
      "inserted_at",
      "utm_id",
      "utm_referrer_id"
    ]
  },
  {
    "profile": "Q7",
    "kind": "chat_ref",
    "sql_sha256": "1513410fba900894ea20fc482cf8fc63cffe78bf0d5a8285895e46955886581a",
    "fields": [
      "external_pk",
      "provider_id",
      "channel_id",
      "chat_uid",
      "status_raw",
      "event_at",
      "communication_type_raw",
      "initiator_raw",
      "phone",
      "messenger_id",
      "messenger_username",
      "release_cause_raw",
      "utm_id",
      "utm_referrer_id",
      "channel_uid",
      "channel_type_raw"
    ]
  },
  {
    "profile": "Q7",
    "kind": "chat_message_ref",
    "sql_sha256": "79fd37a2c466997fba6b8e5e95abd5ef9d6fac1fd10e88db519075dfbc69581c",
    "fields": [
      "external_pk",
      "chat_external_pk",
      "message_uid",
      "event_at",
      "direction_raw",
      "provider_id",
      "chat_uid",
      "channel_uid"
    ]
  },
  {
    "profile": "Q7",
    "kind": "message_context",
    "sql_sha256": "1c9f569681f419358a29611b5f1d5c2469ca5956897f27cf04d27040dd7efcf0",
    "fields": [
      "external_pk",
      "provider_id",
      "created_by",
      "created_at",
      "person_id",
      "phone",
      "source_raw",
      "message_text",
      "channel_type_raw",
      "channel_uid",
      "chat_uid",
      "message_uid",
      "state_raw",
      "attempt_at",
      "patient_id"
    ]
  },
  {
    "profile": "Q7",
    "kind": "communication_comment",
    "sql_sha256": "72e4b41e2901695ac66a330878595af4ccdc4da13de641246279f5e5ddb07d23",
    "fields": [
      "external_pk",
      "event_at",
      "direction_raw",
      "phone",
      "interaction_staff",
      "patient_id",
      "communication_staff",
      "contact_name",
      "topic_id",
      "contact_group_id",
      "comment_text",
      "created_by",
      "created_at",
      "changed_by",
      "changed_at"
    ]
  },
  {
    "profile": "Q7",
    "kind": "chat_comment",
    "sql_sha256": "f8a8efb5d135bf7fbb6974e491fb960826c87b4d0971e7d664f0bd4e765a22d6",
    "fields": [
      "external_pk",
      "event_at",
      "chat_uid",
      "provider_id",
      "direction_raw",
      "phone",
      "interaction_staff",
      "patient_id",
      "communication_staff",
      "contact_name",
      "topic_id",
      "contact_group_id",
      "comment_text",
      "created_by",
      "created_at",
      "changed_by",
      "changed_at",
      "chat_external_pk"
    ]
  },
  {
    "profile": "Q8",
    "kind": "manual_ticket",
    "sql_sha256": "884a9b783c2b42e1b905c115af8396f77211646ed3d011165bd8a405735b980a",
    "fields": [
      "external_pk",
      "event_at",
      "interaction_staff",
      "patient_id",
      "contact_name",
      "phone",
      "topic_id",
      "contact_group_id",
      "comment_text",
      "need_call",
      "ad_channel_id",
      "ad_detail_id",
      "created_by",
      "created_at",
      "changed_by",
      "changed_at",
      "source_version",
      "communication_comment_id",
      "linked_comment_patient_id"
    ]
  },
  {
    "profile": "Q8",
    "kind": "manual_ticket_message",
    "sql_sha256": "ce3e534dfc2439a22897a0c68a9edd9b1ebf17865d2e12c47d01ef7d08f12efc",
    "fields": [
      "external_pk",
      "message_text",
      "created_by",
      "created_at",
      "changed_by",
      "changed_at"
    ]
  },
  {
    "profile": "Q8",
    "kind": "online_ticket",
    "sql_sha256": "3de07de1ca1ddd94bb72b1471b43b85c76b497fa5f99f89c6e00d31ee7d83973",
    "fields": [
      "external_pk",
      "provider_id",
      "provider_event_uid",
      "created_at",
      "phone_source",
      "phone",
      "email",
      "contact_name",
      "surname",
      "given_name",
      "patronymic",
      "requested_start",
      "requested_end",
      "comment_text",
      "form_name",
      "requested_staff_id",
      "requested_staff_name",
      "utm_id",
      "utm_referrer_id",
      "is_trash",
      "inserted_by",
      "inserted_at",
      "source_version",
      "communication_comment_id",
      "patient_id"
    ]
  },
  {
    "profile": "Q8",
    "kind": "appointment_context",
    "sql_sha256": "c23732747c292d1756420d27c016c6e41db50fdcb2d423b3499b613a1a2c0a5a",
    "fields": [
      "external_pk",
      "patient_id",
      "practitioner_id",
      "booked_by",
      "booking_provider_id",
      "booked_at",
      "comment_text",
      "notified_by",
      "notified_at",
      "arrived_at",
      "started_at",
      "ended_at",
      "plan_start",
      "plan_end",
      "need_reminder",
      "cancel_reason_id",
      "cancel_comment",
      "cancelled_by",
      "cancel_provider_id",
      "cancelled_at",
      "appointment_source_id",
      "created_by",
      "created_at",
      "changed_by",
      "changed_at",
      "source_version",
      "room_id",
      "cancel_reason_name",
      "cancel_group_raw",
      "appointment_source_name",
      "transfer_from_id"
    ]
  },
  {
    "profile": "Q8",
    "kind": "reception_confirmation",
    "sql_sha256": "3b5bd41337cdb7c0de130a6c099c2fedacf295ecf0306ee274ec5b007d0de107",
    "fields": [
      "external_pk",
      "appointment_id",
      "provider_id",
      "sent_at",
      "channel_raw",
      "delivered_at",
      "read_at",
      "action_at",
      "action_raw",
      "action_text_id",
      "created_by",
      "created_at",
      "changed_by",
      "changed_at",
      "patient_id",
      "action_text"
    ]
  },
  {
    "profile": "Q8",
    "kind": "crm_job",
    "sql_sha256": "a626d28c844a764a1b90a6e1869ec8d6084ff956c377fbc674516c8fa3b366b2",
    "fields": [
      "external_pk",
      "patient_id",
      "job_type_id",
      "direction_id",
      "profession_id",
      "practitioner_id",
      "comment_text",
      "length_raw",
      "cancel_reason_id",
      "created_by",
      "created_at",
      "changed_by",
      "changed_at",
      "appointment_from_id",
      "appointment_close_id",
      "delay_close_id",
      "comment_close_id",
      "job_type_name",
      "job_type_raw",
      "cancel_reason_name",
      "cancel_group_raw",
      "direction_name",
      "profession_name"
    ]
  },
  {
    "profile": "Q8",
    "kind": "crm_job_comment",
    "sql_sha256": "62917ce4bed1a2d727ca75a48e062aaff40c6a8e9ce79fd667d7ca336ad742fd",
    "fields": [
      "external_pk",
      "job_id",
      "interaction_staff",
      "event_at",
      "comment_text",
      "transfer_at",
      "created_by",
      "created_at",
      "changed_by",
      "changed_at",
      "communication_type_raw",
      "patient_id"
    ]
  },
  {
    "profile": "Q8",
    "kind": "delay_appointment",
    "sql_sha256": "c0480113b5a143b9ab7ef6d8c6bf2c20e7dc8db60c484287a189d4def1b9087d",
    "fields": [
      "external_pk",
      "delay_type_raw",
      "patient_id",
      "contact_name",
      "mobile_phone",
      "home_phone",
      "profession_id",
      "practitioner_id",
      "comment_text",
      "deadline",
      "length_raw",
      "created_by",
      "created_at",
      "completed_by",
      "completed_at",
      "completion_comment",
      "cancel_reason_id",
      "record_added_by",
      "record_added_at",
      "changed_by",
      "changed_at",
      "transfer_from_id",
      "appointment_id",
      "cancel_reason_name",
      "cancel_group_raw",
      "profession_name"
    ]
  },
  {
    "profile": "Q9",
    "kind": "patient_admin_context",
    "sql_sha256": "dafae3dfa7b98a2f68e5a573c44023545a38d77c0739d3c152366a186e596520",
    "fields": [
      "external_pk",
      "patient_comment",
      "additional_comment",
      "supervisor_id",
      "staff_id",
      "info_source_id",
      "staff_info_source_id",
      "archive_reason_id",
      "consent_to_sending_raw",
      "sms_rejection_raw",
      "min_status_raw",
      "status_raw",
      "changed_by",
      "changed_at"
    ]
  },
  {
    "profile": "Q9",
    "kind": "treatment_plan_context",
    "sql_sha256": "935d7291d4279a745598adff3cc2f00ef4eb5e321c252d0ba5229a998d2faee9",
    "fields": [
      "external_pk",
      "patient_id",
      "practitioner_id",
      "created_by",
      "created_at",
      "valid_from",
      "valid_to",
      "is_active",
      "record_added_by",
      "record_added_at",
      "changed_by",
      "changed_at"
    ]
  },
  {
    "profile": "Q9",
    "kind": "treatment_plan_stage",
    "sql_sha256": "13e8db0f829b51e4cb93a41ea936f8c211abdc512f8d55babdac98c69a151ca1",
    "fields": [
      "external_pk",
      "plan_id",
      "stage_order",
      "max_months",
      "created_at",
      "created_by",
      "changed_at",
      "changed_by",
      "patient_id"
    ]
  },
  {
    "profile": "Q9",
    "kind": "treatment_episode_link",
    "sql_sha256": "ccb4a9e806cc63ec6f63adda0527b1ccaf551fae59367654691b40d3db5298d9",
    "fields": [
      "external_pk",
      "patient_id",
      "practitioner_id",
      "order_at",
      "therapeutic_episode_id",
      "prosthetic_episode_id",
      "orthodontic_episode_id",
      "periodontal_episode_id",
      "surgical_episode_id",
      "created_at",
      "changed_at",
      "appointment_id"
    ]
  },
  {
    "profile": "Q9",
    "kind": "treatment_service_link",
    "sql_sha256": "eff6dbd5abb9371968061dd25cbda82b2de346318401adab0584b92e3e0cf7cf",
    "fields": [
      "external_pk",
      "order_id",
      "plan_id",
      "plan_element_relation_id",
      "direction_id",
      "created_at",
      "changed_at",
      "patient_id",
      "practitioner_id",
      "direction_name"
    ]
  },
  {
    "profile": "Q9",
    "kind": "contact_group",
    "sql_sha256": "3a52b203d14df42471bee53c69ccfa682cef38ce0ccdbfd1d4c481cb70a99c04",
    "fields": [
      "external_pk",
      "name",
      "type_raw",
      "archived"
    ]
  },
  {
    "profile": "Q9",
    "kind": "contact_topic",
    "sql_sha256": "da4311e3c60b7b584476cb571911a82ae6192267ec4b27e2821b99cc4e4ec990",
    "fields": [
      "external_pk",
      "name",
      "archived"
    ]
  },
  {
    "profile": "Q9",
    "kind": "job_type",
    "sql_sha256": "763a2db0693c17fbaaf1e3d68bb4e69503b14bbcc7032b508feb2e050d213dae",
    "fields": [
      "external_pk",
      "name",
      "type_raw",
      "short_name",
      "archived"
    ]
  },
  {
    "profile": "Q9",
    "kind": "cancel_reason",
    "sql_sha256": "931532edaeb74dcd56de776b6bf1ad701fd40b3591120fb24c69c7811ecc170f",
    "fields": [
      "external_pk",
      "name",
      "group_raw",
      "default_action_raw",
      "archived"
    ]
  },
  {
    "profile": "Q9",
    "kind": "profession",
    "sql_sha256": "1ff302c220f73d632c78cc4ba1683a759ebc7097b9a10b1987957752038631a9",
    "fields": [
      "external_pk",
      "name",
      "parent_id",
      "archived"
    ]
  },
  {
    "profile": "Q9",
    "kind": "direction",
    "sql_sha256": "90a9e69790c3bd47c542dcdaa9bb7c4c22d1a92c8310d768ba902750cab3d541",
    "fields": [
      "external_pk",
      "name",
      "short_name",
      "archived"
    ]
  },
  {
    "profile": "Q9",
    "kind": "staff_ref",
    "sql_sha256": "9287f77777fc0f86e5aa4abce7e882443e55ef17be3fbf6c6ccb4efb915e8a1c",
    "fields": [
      "external_pk",
      "surname",
      "given_name",
      "patronymic"
    ]
  }
]);
export const DATASET="md_crm_context_v1";
