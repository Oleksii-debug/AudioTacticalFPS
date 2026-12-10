function buildWire6PartialReviewBundle(decoded) {
  if (!/^regression-v[67]$/.test(decoded.role) || decoded.status !== "PARTIAL_LOG_TRANSFER" || decoded.authenticated_complete_case_files !== 70 || decoded.missing_case_files !== 0)
    throw Error("Authenticated complete case streams from known partial log required");
  const byPath = new Map(decoded.members.map(m => [m.path, m]));
  const read = path => {
    const member = byPath.get(path);
    if (!member) return {member: null, object: null, parse_status: "NOT_PRESENT_IN_ORIGINAL"};
    if (member.text === null) return {member, object: null, parse_status: "NON_UTF8_ORIGINAL"};
    try { return {member, object: strictJSON(member.text.replace(/^\ufeff/, "")), parse_status: "PARSED_ORIGINAL_JSON"}; }
    catch { return {member, object: null, parse_status: "INVALID_ORIGINAL_JSON"}; }
  };
  const binding = member => member ? {path: member.path, bytes: member.bytes,
    sha256: member.sha256, crc32: member.crc32} : null;
  const frozen = read("actual/frozen-corpus.json");
  if (!frozen.object || !Array.isArray(frozen.object.cases) || frozen.object.cases.length !== 10)
    throw Error("Original ten-case fixture unavailable");
  const cases = frozen.object.cases.map((originalCase, index) => {
    const folder = "actual/case-" + String(index + 1).padStart(2, "0") + "/";
    const original = Object.fromEntries(["input.json","request.json","response.json","draft.json",
      "result.json","source-metadata-binding.json"].map(name => [name, read(folder + name)]));
    const text = byPath.get(folder + "draft.txt");
    const input = original["input.json"].object, request = original["request.json"].object,
      response = original["response.json"].object, draft = original["draft.json"].object,
      result = original["result.json"].object;
    return {
      ordinal: index + 1,
      case_id: originalCase.id,
      original_fixture_case: originalCase,
      original_selected_input: input,
      original_request_parameters: request ? {model: request.model, max_tokens: request.max_tokens,
        stream: request.stream, response_format: request.response_format} : null,
      original_request_messages: request ? request.messages : null,
      original_response_bytes_as_utf8: original["response.json"].member?.text ?? null,
      original_model_message_content: response?.choices?.map(choice => ({
        index: choice.index, finish_reason: choice.finish_reason,
        role: choice.message?.role ?? null, content: choice.message?.content ?? null
      })) ?? null,
      original_saved_claims: draft?.claims ?? null,
      original_draft_status: draft?.status ?? null,
      original_draft_reason: draft?.reason ?? null,
      original_rendered_draft: text?.text ?? null,
      original_result: result,
      original_source_metadata_binding: original["source-metadata-binding.json"].object,
      member_bindings: Object.fromEntries(Object.entries(original).map(([name, item]) =>
        [name, {...(binding(item.member) || {path: folder + name}), parse_status: item.parse_status}])
        .concat([["draft.txt", binding(text)]])),
      structural_observations: {
        fixture_and_input_question_identical: input ? input.question === originalCase.question : null,
        fixture_and_result_id_identical: result ? result.id === originalCase.id : null,
        saved_draft_and_selected_input_identical: draft && input ? same(draft.input, input) : null
      },
      semantic_verdict: "NOT_ASSIGNED"
    };
  });
  const report = read("actual/result.json");
  const mechanical = read("independent-mechanical.json");
  return {
    schema: "res11-wire6-original-reading-aid/1",
    classification: "DERIVED_READING_AID_FROM_AUTHENTICATED_COMPLETE_CASE_STREAMS",
    transport_status: "PARTIAL_LOG_TRANSFER",
    strict_receiver_status: decoded.strict_receiver_status,
    strict_receiver_error: decoded.strict_receiver_error,
    missing_streams: decoded.missing_streams,
    original_log_bytes: decoded.raw_log_bytes,
    cohort: decoded.role,
    original_run: decoded.original_run, original_attempt: decoded.original_attempt,
    original_source: decoded.original_source,
    original_artifact: {id: decoded.intake.id, name: decoded.intake.name,
      bytes: decoded.original_zip.bytes, sha256: decoded.original_zip.sha256},
    custody_run: decoded.custody_run, custody_source: decoded.custody_source,
    custody_job_id: decoded.custody_job_id, custody_log_sha256: decoded.raw_log_sha256,
    manifest_sha256: decoded.manifest_sha256,
    frozen_fixture_binding: binding(frozen.member),
    original_cohort_result_binding: binding(report.member),
    original_cohort_result: report.object,
    original_mechanical_receipt_binding: binding(mechanical.member),
    original_mechanical_receipt_summary: mechanical.object ? {
      schema: mechanical.object.schema, mechanical_verdict: mechanical.object.mechanical_verdict,
      original_status: mechanical.object.original_status,
      original_model_calls: mechanical.object.original_model_calls,
      original_automatic_passes: mechanical.object.original_automatic_passes,
      counts: mechanical.object.counts, errors: mechanical.object.errors,
      unavailable: mechanical.object.unavailable
    } : null,
    cases,
    derivation: "JSON fields copied unchanged; exact HTTP response UTF-8 retained; every input has original member SHA-256/CRC binding. No source, response, saved claim or original result rewritten.",
    model_calls_by_reader: 0, evaluation_calls_by_reader: 0,
    semantic_verdict: "NOT_ASSIGNED", plan6_acceptance: "NOT_DECIDED"
  };
}