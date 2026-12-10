function wire7PreservationDocuments(d, rawLog, role, logReads) {
 const base="carr-library/docs/release-control/evidence/plan6-first-wire7-983a-20261209/";
 const bytes = {schema:"res11-wire7-preserved-member-streams/1",
   role,original_run:d.original_run,original_source:d.original_source,original_attempt:1,
   original_artifact_id:d.intake.id,original_zip_sha256:d.original_zip.sha256,
   custody_run:d.custody_run,custody_source:d.custody_source,custody_job_id:d.custody_job_id,
   original_custody_log_sha256:d.raw_log_sha256,manifest_sha256:d.manifest_sha256,
   status:d.status,original_member_inventory_count:d.intake.inspection.members,
   selected_original_members_expected:d.intake.selected_text_members.length,
   selected_original_members_complete:d.members.length,
   missing_streams:d.missing_streams||[],
   members:d.members.map(m=>({path:m.path,bytes:m.bytes,sha256:m.sha256,crc32:m.crc32,
     encoding:"base64",base64:m.base64,content_was_rewritten:false})),
   note:"Exact original member bytes in base64; full original ZIP preserved separately. Duplicate backup copies stay inside ZIP.",
   model_calls:0,evaluation_calls:0,original_outputs_replaced:false,
   semantic_quality:"NOT_ASSESSED_BY_BYTE_ARCHIVE"};
 const intake={schema:"res11-wire7-independent-cloud-intake/1",
   status:d.status,role,original_run:d.original_run,original_source:d.original_source,original_attempt:1,
   artifact:d.intake,original_zip:{path:base+"originals/"+role+".zip",bytes:d.original_zip.bytes,sha256:d.original_zip.sha256},
   custody_run:d.custody_run,custody_source:d.custody_source,custody_job_id:d.custody_job_id,
   custody_log:{path:base+"custody/logs/"+role+".log",bytes:utf8Bytes(rawLog).length,sha256:d.raw_log_sha256},
   strict_receiver:{source_git_blob:"0f64c1a1823ded3e620e5d696dd4aac564f232df",
     sha256:"2a4fb7cf0a74ed0538e3eaf949886afbbc02c3b92130a65eb93ca2eb93a92d16",
     result:d.strict_receiver_status||"VERIFIED",error:d.strict_receiver_error||null},
   missing_streams:d.missing_streams||[],
   subsequent_same_original_log_read:logReads||null,
   member_stream_archive:{path:base+"custody/member-streams/"+role+".json",
     complete_members:d.members.length,expected_members:d.intake.selected_text_members.length},
   original_worker_result:d.result,original_worker_process:d.process,
   immutable_original_output_policy:{model_calls:0,evaluation_calls:0,original_outputs_replaced:false},
   independence:"Cloud JavaScript reader checks SHA-256, length, strict JSON/marker identity and member CRC. Full ZIP decompression/CRC performed by frozen stdlib CI collector.",
   quality:"NOT_ASSESSED_BY_BYTE_INTAKE",plan6_acceptance:"NOT_DECIDED"};
 return [
  {path:base+"custody/logs/"+role+".log",content:rawLog},
  {path:base+"custody/member-streams/"+role+".json",content:JSON.stringify(bytes,null,2)+"\n"},
  {path:base+"custody/intake/"+role+".json",content:JSON.stringify(intake,null,2)+"\n"}
 ];
}