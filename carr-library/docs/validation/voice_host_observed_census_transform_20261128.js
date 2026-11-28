// Review-only finite extension after the actual 5a01 and 3e7a collection deltas.
// This helper does not run pytest, write files, launch CI, or accept runtime results.
// It requires exact emitted collection JSONL, completed-job metadata, all current
// test blobs, and reviewed source-declared Counters for precisely five new modules.
function refreshVoiceHostObservedCensus(input, sha256, canonical) {
  const assert = (value, message) => { if (!value) throw Error(message); };
  const object = value => value !== null && typeof value === "object" && !Array.isArray(value);
  const copy = value => JSON.parse(JSON.stringify(value));
  const same = (left, right) => JSON.stringify(canonical(left)) === JSON.stringify(canonical(right));
  const sorted = values => [...values].sort();
  const bytes = value => unescape(encodeURIComponent(value)).length;
  const sum = counter => Object.values(counter).reduce((value, count) => value + count, 0);
  const total = modules => Object.values(modules).reduce((value, counter) => value + sum(counter), 0);
  const keys = value => Object.keys(value);
  const sha40 = value => typeof value === "string" && /^[0-9a-f]{40}$/.test(value);
  const sha64 = value => typeof value === "string" && /^[0-9a-f]{64}$/.test(value);
  const positive = value => Number.isSafeInteger(value) && value > 0;
  const moduleFor = path => path.slice(0, -3).replaceAll("/", ".");
  const NEW_PATHS = [
    "tests/audio/test_voice_references.py",
    "tests/storage/test_voice_reference_backup.py",
    "tests/audio/test_voice_package_maintenance.py",
    "tests/ui/test_voice_profiles.py",
    "tests/e2e/test_voice_profiles_cli.py"
  ];
  const CHANGED_EXISTING = "tests/audio/test_dordiai_discovery.py";
  const OLD_SOURCE = "3e7a0c50d117accadd380587a49e0c5a16251a0c";
  const PRIOR_FOCUS_SOURCE = "5a01ebb8933eb0b6795832d50071c2a603b9c155";
  const FIRST_FOUR_RECEIPTS_SHA256 =
    "569f16a8c9dc522b9f916a322e747b9e37810181a03f6005c42f18853a817487";
  const BASELINE = {
    commit: "4442517145c6752d275f3efc319ad56c351309e3",
    canonical_sha256: {
      oldFunctions: "adb2cfc688770fd074872b0a57b6fd77a2ff4e7fac2c83680d0ded9d6d3f1172",
      oldQualified: "c746d711c9834ff36830c10dd4cfa4e2a595a098c07764682f85d12479483710",
      oldSelected: "e2e566ddefb94556002b8809beb2bd4852d08410621dd4e476a4f89e662b7a40",
      oldReconciliation: "9fc145105a34a82fd52585a5014e70ef05fb703e6de1f3552d11e96763515ebe",
      oldOracle: "23c27280a27fd84f614af8f95666ace5e59d34908b93ec38cb449651dc1803ca"
    }
  };
  const NATIVE_PROBE = "carr-library/scripts/voice_profiles_native.py";
  const OUTSIDE_TRACKED = [
    "tests/ui/probe_advanced_query_builder.py",
    "tests/ui/probe_catalog_insights_actions.py",
    "tests/ui/probe_workspace_shell.py"
  ];

  assert(object(input) && typeof sha256 === "function" && typeof canonical === "function",
         "Explicit actual inputs and digest/canonical helpers are required.");
  const {
    oldFunctions, oldQualified, oldSelected, oldReconciliation, oldOracle,
    collection, plan, planText, tree, sourceCommit, source,
    run, job, attempt, completedJob, rawLog, artifacts,
    expectedNewModules, expectedFocused, expectedSelected,
    unchangedDependentSelectors, expectedNativeProbeBlob
  } = input;
  for (const [name, value] of Object.entries({
    oldFunctions, oldQualified, oldSelected, oldReconciliation, oldOracle,
    collection, plan, tree, sourceCommit, completedJob,
    expectedNewModules, expectedFocused, expectedSelected
  })) assert(object(value), "Missing explicit input: " + name);
  assert(typeof rawLog === "string" && rawLog.length > 0, "Complete decoded actual job log is required.");
  assert(typeof planText === "string" && bytes(planText) <= 2 * 1024**2,
         "Exact bounded plan text is required.");
  assert(same(JSON.parse(planText), plan), "The parsed plan differs from its exact source text.");
  assert(sha40(source) && positive(run) && positive(job) && positive(attempt),
         "Actual source/run/job/attempt identities are required.");
  assert(completedJob.status === "completed" &&
         completedJob.id === job && completedJob.run_id === run &&
         completedJob.head_sha === source && completedJob.run_attempt === attempt,
         "Completed actual job metadata does not bind this collection.");
  assert(["success", "failure", "cancelled", "timed_out", "action_required",
          "neutral", "stale"].includes(completedJob.conclusion),
         "A real completed-job conclusion is required; a skipped job cannot emit this collection.");
  assert(sourceCommit.sha === source && object(sourceCommit.tree) &&
         sourceCommit.tree.sha === tree.sha && sha40(tree.sha) &&
         tree.truncated === false && Array.isArray(tree.tree),
         "The complete Git tree must belong to the exact actual source commit.");
  assert(Array.isArray(artifacts), "Actual artifact metadata, including an explicit empty array, is required.");

  for (const [name, value] of Object.entries({
    oldFunctions, oldQualified, oldSelected, oldReconciliation, oldOracle
  })) assert(sha256(JSON.stringify(canonical(value))) === BASELINE.canonical_sha256[name],
             "The immutable actual baseline document differs: " + name);
  for (const artifact of artifacts)
    assert(object(artifact) && positive(artifact.id) && positive(artifact.size_in_bytes) &&
           typeof artifact.digest === "string" && /^sha256:[0-9a-f]{64}$/.test(artifact.digest) &&
           object(artifact.workflow_run) && artifact.workflow_run.id === run &&
           artifact.workflow_run.head_sha === source,
           "Artifact metadata must belong to the same exact observed run/source.");
  assert(new Set(artifacts.map(artifact => artifact.id)).size === artifacts.length,
         "Duplicate actual artifact metadata.");

  // Preserve the four original executed collection receipts, including the
  // failed historical population and later identity corrections. The previous
  // pure transform must already have applied actual 5a01(37 rows) and 3e7a(1 row).
  for (const value of [oldFunctions, oldQualified, oldSelected, oldReconciliation])
    assert(value.subject_source === OLD_SOURCE, "Apply the actual 5a01 and 3e7a deltas first.");
  assert(Array.isArray(oldSelected.collection_receipts) &&
         oldSelected.collection_receipts.length === 6 &&
         same(oldSelected.collection_receipts, oldReconciliation.collection_receipts),
         "All six prior actual collection receipts must agree.");
  assert(sha256(JSON.stringify(canonical(oldSelected.collection_receipts.slice(0, 4)))) ===
         FIRST_FOUR_RECEIPTS_SHA256, "The four original receipt objects changed.");
  const previous = oldSelected.collection_receipts.slice(4);
  assert(previous[0].source_commit === PRIOR_FOCUS_SOURCE &&
         previous[1].source_commit === OLD_SOURCE,
         "The prior 37-row and 1-row receipts have the wrong source order.");
  assert(previous.every(receipt => positive(receipt.run_id) && positive(receipt.job_id) &&
         object(receipt.payload) && sha64(receipt.payload.sha256) &&
         positive(receipt.payload.bytes) && typeof receipt.conclusion === "string"),
         "Prior actual receipt identities must remain complete.");
  assert(!oldSelected.collection_receipts.some(receipt => receipt.run_id === run),
         "A collection run cannot be appended twice.");

  const oldFs = oldFunctions.functions;
  const oldQs = oldQualified.qualified_functions;
  assert(object(oldFs) && keys(oldFs).length === 662 && object(oldQs) &&
         keys(oldQs).length === 681, "The complete prior module/class inventory is required.");
  assert(total(oldFs) === 14644 && total(oldQs) === 14644 &&
         oldReconciliation.all_collected_cases === 14644 &&
         oldSelected.counts.source_cases === 13227 &&
         oldSelected.source_executed_cases === 14113 &&
         oldSelected.counts.installed_cases === 10327,
         "The actual repaired baseline totals must remain exact.");
  assert(oldSelected.source_selectors.length === 550 &&
         oldSelected.installed_selectors.length === 425 &&
         oldSelected.counts.source_modules === 548 &&
         oldSelected.counts.installed_modules === 421 &&
         keys(oldSelected.test_blobs).length === 553,
         "The exact pre-host selected populations must be retained.");
  assert(object(oldReconciliation.current_test_blobs) &&
         keys(oldReconciliation.current_test_blobs).length === 662,
         "The complete prior tracked test inventory is required.");

  // Reconstruct the receipt bytes from the actual printed JSON lines. Hash the
  // original strings and LF framing; never hash parsed/reserialized substitutes.
  const schemas = new Set([
    "carr.integration-collection/1",
    "carr.integration-collection-summary/1",
    "carr.integration-collection-payload/1"
  ]);
  const emitted = [];
  for (const decorated of rawLog.split(/\r?\n/)) {
    const line = decorated.replace(/^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d+)?Z /, "");
    if (!line.startsWith("{")) continue;
    let value;
    try { value = JSON.parse(line); } catch (_) { continue; }
    if (object(value) && schemas.has(value.schema)) emitted.push({ line, value });
  }
  assert(emitted.length >= 3, "No complete actual collection payload was printed.");
  const descriptors = emitted.filter(row => row.value.schema === "carr.integration-collection-payload/1");
  const reports = emitted.filter(row => row.value.schema === "carr.integration-collection/1");
  const summaries = emitted.filter(row => row.value.schema === "carr.integration-collection-summary/1");
  assert(descriptors.length === 1 && summaries.length === 1 &&
         emitted[emitted.length - 1] === descriptors[0] &&
         emitted[emitted.length - 2] === summaries[0] &&
         emitted.slice(0, -2).every(row => row.value.schema === "carr.integration-collection/1"),
         "The actual payload must contain ordered rows, one summary, then one descriptor.");
  const payloadText = emitted.slice(0, -1).map(row => row.line).join("\n") + "\n";
  const descriptor = descriptors[0].value;
  assert(bytes(payloadText) <= 32 * 1024**2 &&
         descriptor.bytes === bytes(payloadText) &&
         descriptor.sha256 === sha256(payloadText) &&
         descriptor.runtime_acceptance === "NOT_RUN",
         "The original emitted payload bytes or digest do not match their actual descriptor.");
  assert(same(collection.rows, reports.map(row => row.value)) &&
         same(collection.summary, summaries[0].value) &&
         same(collection.descriptor, descriptor),
         "Supplied parsed collection differs from the actual raw receipt.");
  const summary = collection.summary;
  assert(summary.status === "COLLECTED_NOT_EXECUTED" &&
         summary.source_commit === source && summary.run_id === run &&
         summary.run_attempt === attempt && summary.plan_sha256 === sha256(planText) &&
         summary.test_files === 667 && same(summary.required_failed, []) &&
         summary.test_bodies_executed === false && summary.runtime_acceptance === "NOT_RUN",
         "A complete successful collection-only summary is required.");
  assert(plan.schema === "carr.integration-collection-plan/1" &&
         object(plan.test_blobs) && Array.isArray(plan.selectors) &&
         keys(plan.test_blobs).length === 667,
         "The host plan must contain exactly the 662 retained plus five new test files.");
  assert(plan.selectors.every(row => object(row) && same(sorted(keys(row)), ["required", "selector"]) &&
         row.required === true && typeof row.selector === "string" && row.selector.endsWith(".py")),
         "Only explicit required whole-file collection selectors are permitted.");
  assert(same(collection.rows.map(row => row.selector), plan.selectors.map(row => row.selector)) &&
         summary.required_selectors === collection.rows.length &&
         summary.all_selectors === collection.rows.length,
         "The ordered required actual selectors differ from the reviewed plan.");

  const files = {};
  for (const entry of tree.tree) {
    if (entry.type !== "blob") continue;
    assert(!(entry.path in files), "Duplicate Git tree leaf.");
    files[entry.path] = entry.sha;
  }
  for (const [path, blob] of Object.entries(plan.test_blobs))
    assert(sha40(blob) && files["carr-library/" + path] === blob,
           "Actual plan/tree test identity mismatch: " + path);
  const actualTestFiles = {};
  for (const [path, blob] of Object.entries(files)) {
    if (!path.startsWith("carr-library/")) continue;
    const relative = path.slice("carr-library/".length);
    const filename = relative.split("/").pop();
    if ((relative.startsWith("tests/") || relative === "bootstrap/semantic_compat/test_probe.py") &&
        filename.endsWith(".py") &&
        (filename.startsWith("test_") || filename.endsWith("_test.py")))
      actualTestFiles[relative] = blob;
  }
  assert(same(actualTestFiles, plan.test_blobs),
         "The reviewed plan must bind every actual tracked pytest source file.");
  assert(sha40(expectedNativeProbeBlob) && files[NATIVE_PROBE] === expectedNativeProbeBlob,
         "The separately reviewed native probe must be source-bound, outside pytest.");
  assert(!(NATIVE_PROBE.slice("carr-library/".length) in plan.test_blobs),
         "The native probe must not be fabricated as a pytest module.");

  const oldPaths = keys(oldReconciliation.current_test_blobs);
  const addedPaths = keys(plan.test_blobs).filter(path => !(path in oldReconciliation.current_test_blobs));
  const removedPaths = oldPaths.filter(path => !(path in plan.test_blobs));
  const changedOld = oldPaths.filter(path => plan.test_blobs[path] !== oldReconciliation.current_test_blobs[path]);
  assert(same(sorted(addedPaths), sorted(NEW_PATHS)) && removedPaths.length === 0 &&
         same(changedOld, [CHANGED_EXISTING]),
         "Only five specified additions and the existing Dordiai fixture byte change are permitted.");
  assert(Array.isArray(unchangedDependentSelectors) &&
         new Set(unchangedDependentSelectors).size === unchangedDependentSelectors.length &&
         unchangedDependentSelectors.every(path => path in oldReconciliation.current_test_blobs &&
           path !== CHANGED_EXISTING &&
           plan.test_blobs[path] === oldReconciliation.current_test_blobs[path]),
         "Dependents must be explicit unique unchanged existing whole-file selectors.");
  const expectedPaths = [...NEW_PATHS, CHANGED_EXISTING, ...unchangedDependentSelectors];
  assert(new Set(collection.rows.map(row => row.selector)).size === collection.rows.length &&
         same(sorted(collection.rows.map(row => row.selector)), sorted(expectedPaths)),
         "Every changed/new test and only explicit unchanged dependents must actually collect.");
  assert(same(sorted(keys(expectedNewModules)), sorted(NEW_PATHS.map(moduleFor))),
         "Source declarations must name precisely the five new modules.");

  const validateCounter = (counter, label) => {
    assert(object(counter) && keys(counter).length > 0, "Nonempty counter required: " + label);
    for (const [name, count] of Object.entries(counter))
      assert(/^[A-Za-z_][A-Za-z0-9_]{0,999}$/.test(name) && positive(count),
             "Invalid observed function identity or multiplicity: " + label + "." + name);
  };
  const validateQualified = (module, functions, owners, label) => {
    assert(object(owners) && keys(owners).length > 0, "Class-qualified counter required: " + label);
    const merged = {};
    for (const [owner, counter] of Object.entries(owners)) {
      assert(owner === module || owner.startsWith(module + "."),
             "Foreign class-qualified owner: " + owner);
      if (owner !== module)
        assert(owner.slice(module.length + 1).split(".").every(
          part => /^[A-Za-z_][A-Za-z0-9_]{0,999}$/.test(part)),
          "Invalid observed class identity: " + owner);
      validateCounter(counter, owner);
      for (const [name, count] of Object.entries(counter)) merged[name] = (merged[name] || 0) + count;
    }
    assert(same(merged, functions), "Class-qualified and module counters differ: " + label);
  };

  const functions = copy(oldFunctions);
  const qualified = copy(oldQualified);
  const selected = copy(oldSelected);
  const reconciliation = copy(oldReconciliation);
  const oracle = copy(oldOracle);
  const additions = {};
  let focusedCases = 0, focusedFunctions = 0, focusedOwners = 0, newOwners = 0;
  for (const row of collection.rows) {
    assert(row.schema === "carr.integration-collection/1" &&
           row.status === "COLLECTED_NOT_EXECUTED" && row.required === true &&
           row.test_bodies_executed === false && row.collection_exit === 0 &&
           row.process_exit === 0 && same(row.collection_failures, []),
           "Every selected row must be actual successful collection, never a missing/failing fallback.");
    const module = moduleFor(row.selector);
    assert(object(row.functions) && same(keys(row.functions), [module]),
           "Each actual whole-file row must contain its exact one module.");
    const observed = row.functions[module];
    validateCounter(observed, module);
    validateQualified(module, observed, row.qualified_functions, module);
    assert(row.case_count === sum(observed), "Observed row item total differs from its full Counter.");
    focusedCases += row.case_count;
    focusedFunctions += keys(observed).length;
    focusedOwners += keys(row.qualified_functions).length;
    if (NEW_PATHS.includes(row.selector)) {
      const declared = expectedNewModules[module];
      assert(object(declared) && same(sorted(keys(declared)), ["functions", "qualified_functions"]),
             "Each new module requires explicit leaf and qualified source declarations.");
      validateCounter(declared.functions, module);
      validateQualified(module, declared.functions, declared.qualified_functions, module);
      assert(same(observed, declared.functions) && same(row.qualified_functions, declared.qualified_functions),
             "Actual new collection differs from its reviewed source declaration: " + module);
      assert(!(module in oldFs) && !(module in oldOracle.source) && !(module in oldOracle.installed),
             "A new module must not replace an existing owner or selected population.");
      additions[module] = copy(observed);
      functions.functions[module] = copy(observed);
      for (const [owner, counter] of Object.entries(row.qualified_functions)) {
        assert(!(owner in oldQs), "A new class scope must not replace old history.");
        qualified.qualified_functions[owner] = copy(counter);
        selected.qualified_functions.source[owner] = copy(counter);
        selected.qualified_functions.installed[owner] = copy(counter);
        newOwners++;
      }
      oracle.source[module] = copy(observed);
      oracle.installed[module] = copy(observed);
      selected.test_blobs[row.selector] = plan.test_blobs[row.selector];
    } else {
      assert(module in oldFs && same(observed, oldFs[module]),
             "The existing fixture/dependent must retain its exact complete Counter: " + module);
      const previousOwners = Object.fromEntries(Object.entries(oldQs).filter(
        ([owner]) => owner === module || owner.startsWith(module + ".")));
      assert(same(row.qualified_functions, previousOwners),
             "The existing fixture/dependent class-qualified Counter changed: " + module);
    }
    reconciliation.module_origins[module] = {
      cases: row.case_count, git_blob: plan.test_blobs[row.selector],
      job_id: job, path: "carr-library/" + row.selector, run_id: run, source
    };
  }
  assert(collection.rows.length === expectedFocused.modules &&
         focusedCases === expectedFocused.cases &&
         focusedFunctions === expectedFocused.function_keys &&
         focusedOwners === expectedFocused.qualified_owners &&
         collection.cases === focusedCases && collection.function_keys === focusedFunctions &&
         collection.qualified_owners === focusedOwners &&
         summary.required_collected_cases === focusedCases,
         "The exact actual focused population differs from the declared collection plan.");
  const addedCases = total(additions);
  assert(keys(functions.functions).length === 667 &&
         keys(qualified.qualified_functions).length === keys(oldQs).length + newOwners &&
         total(functions.functions) === total(oldFs) + addedCases &&
         total(qualified.qualified_functions) === total(oldQs) + addedCases,
         "Only the five actually collected module populations may extend the complete maps.");
  for (const [module, counter] of Object.entries(oldFs))
    assert(same(functions.functions[module], counter), "Old complete module changed: " + module);
  for (const [owner, counter] of Object.entries(oldQs))
    assert(same(qualified.qualified_functions[owner], counter), "Old qualified owner changed: " + owner);

  const selectedOutsideTracked = keys(oldSelected.test_blobs).filter(path => !(path in plan.test_blobs));
  assert(same(sorted(selectedOutsideTracked), OUTSIDE_TRACKED), "The three old selected UI probes must remain explicit.");
  for (const [path, previousBlob] of Object.entries(oldSelected.test_blobs)) {
    const currentBlob = files["carr-library/" + path];
    assert(sha40(currentBlob), "Selected source binding missing: " + path);
    if (path in plan.test_blobs)
      assert(currentBlob === plan.test_blobs[path], "Selected plan/tree test binding changed: " + path);
    else
      assert(currentBlob === previousBlob, "An uncollected selected UI probe changed.");
    selected.test_blobs[path] = currentBlob;
  }
  assert(keys(selected.test_blobs).length === 558, "Only five selected test-source bindings may be added.");
  reconciliation.current_test_blobs = copy(plan.test_blobs);
  for (const phase of ["source", "installed"]) {
    for (const [module, counter] of Object.entries(oldOracle[phase]))
      assert(same(oracle[phase][module], counter), "Old partial/full selected oracle changed: " + phase + " " + module);
    for (const [owner, counter] of Object.entries(oldSelected.qualified_functions[phase]))
      assert(same(selected.qualified_functions[phase][owner], counter),
             "Old selected class-qualified node changed: " + phase + " " + owner);
  }
  // The order and directory/explicit-file multiplicity of every old selector
  // remain exact. These five full-module selectors are appended once per phase.
  selected.source_selectors = [...oldSelected.source_selectors, ...NEW_PATHS];
  selected.installed_selectors = [...oldSelected.installed_selectors, ...NEW_PATHS];
  const countSelector = (selector, map) => {
    const parts = selector.split("::"), path = parts[0];
    if (path.endsWith(".py")) {
      const module = moduleFor(path);
      assert(module in map, "Selected module absent: " + selector);
      if (parts.length === 1) return sum(map[module]);
      assert(parts.length === 2 && parts[1] in map[module], "Unsupported or absent selected node: " + selector);
      return map[module][parts[1]];
    }
    assert(parts.length === 1, "A directory cannot have a partial node selector.");
    const prefix = path.replaceAll("/", ".") + ".";
    const found = Object.entries(map).filter(([module]) => module.startsWith(prefix));
    assert(found.length > 0, "Selected directory population is missing.");
    return found.reduce((count, [, functions]) => count + sum(functions), 0);
  };
  const weightedSource = selected.source_selectors.reduce((count, selector) =>
    count + countSelector(selector, functions.functions), 0);
  const weightedInstalled = selected.installed_selectors.reduce((count, selector) =>
    count + countSelector(selector, functions.functions), 0);
  const oldWeightedSource = oldSelected.source_selectors.reduce((count, selector) =>
    count + countSelector(selector, oldFs), 0);
  const oldWeightedInstalled = oldSelected.installed_selectors.reduce((count, selector) =>
    count + countSelector(selector, oldFs), 0);
  selected.counts = {
    source_modules: keys(oracle.source).length, source_cases: total(oracle.source),
    source_selectors: selected.source_selectors.length,
    installed_modules: keys(oracle.installed).length, installed_cases: total(oracle.installed),
    installed_selectors: selected.installed_selectors.length
  };
  assert(selected.counts.source_modules === 553 && selected.counts.installed_modules === 426 &&
         selected.counts.source_selectors === 555 && selected.counts.installed_selectors === 430 &&
         selected.counts.source_cases === oldSelected.counts.source_cases + addedCases &&
         selected.counts.installed_cases === oldSelected.counts.installed_cases + addedCases &&
         weightedSource === oldWeightedSource + addedCases &&
         weightedInstalled === oldWeightedInstalled + addedCases &&
         weightedInstalled === selected.counts.installed_cases,
         "Selected counts or preserved directory/partial-node multiplicities changed.");
  assert(same(selected.counts, expectedSelected.counts) &&
         weightedSource === expectedSelected.source_executed_cases,
         "The actual final selected population differs from its reviewed expected declaration.");
  assert(total(selected.qualified_functions.source) === selected.counts.source_cases &&
         total(selected.qualified_functions.installed) === selected.counts.installed_cases,
         "Selected qualified and leaf totals do not agree.");

  const receipt = {
    source_commit: source, run_id: run, job_id: job, run_attempt: attempt,
    conclusion: completedJob.conclusion,
    payload: copy(descriptor),
    selected_policy: "Exactly five new voice-host modules, the existing Dordiai discovery fixture with unchanged function multiplicities, and explicit unchanged dependents were collected from this exact source. Counters come only from successful complete actual collection rows. The real job conclusion is retained, including failure after successful collection; test-body and native runtime acceptance remain separate.",
    log: {bytes: bytes(rawLog), sha256: sha256(rawLog)},
    artifact: artifacts.length === 1 ? copy(artifacts[0]) : null,
    ...(artifacts.length === 1 ? {} : {artifacts: copy(artifacts)})
  };
  selected.collection_receipts.push(copy(receipt));
  reconciliation.collection_receipts.push(copy(receipt));
  assert(same(selected.collection_receipts.slice(0, 6), oldSelected.collection_receipts) &&
         same(reconciliation.collection_receipts.slice(0, 6), oldReconciliation.collection_receipts),
         "Every prior actual receipt must remain verbatim.");
  for (const value of [functions, qualified, selected]) {
    assert(value.status === "COLLECTED_NOT_EXECUTED", "Collection-only status must remain explicit.");
    value.subject_source = source;
    value.runtime_acceptance = "NOT_RUN";
  }
  assert(reconciliation.status === "ALL_SELECTED_REQUIRED_IDENTITIES_OBSERVED_NO_TEST_BODIES_EXECUTED",
         "Historical reconciliation status must remain explicit.");
  reconciliation.subject_source = source;
  reconciliation.runtime_acceptance = "NOT_RUN";
  reconciliation.application_and_test_source = source;
  reconciliation.counts = copy(selected.counts);
  reconciliation.source_executed_cases = weightedSource;
  reconciliation.all_collected_modules = keys(functions.functions).length;
  reconciliation.all_collected_cases = total(functions.functions);
  reconciliation.all_collected_qualified_owners = keys(qualified.qualified_functions).length;
  selected.source_executed_cases = weightedSource;
  selected.census_sha256 = sha256(JSON.stringify(canonical({
    qualified_functions: selected.qualified_functions, test_blobs: selected.test_blobs
  })));
  for (const name of keys(oldOracle).filter(name => !["source", "installed"].includes(name)))
    assert(same(oracle[name], oldOracle[name]), "Native/nonpopulation oracle field changed: " + name);
  assert(same(reconciliation.corrected_identity_rows, oldReconciliation.corrected_identity_rows) &&
         same(reconciliation.advisory_uncollected_selectors, oldReconciliation.advisory_uncollected_selectors),
         "Historical corrections and advisories must not be rewritten.");
  return {
    functions, qualified, selected, reconciliation, oracle, receipt,
    changedTests: sorted([...NEW_PATHS, CHANGED_EXISTING]),
    unchangedDependents: copy(unchangedDependentSelectors),
    additions, weightedSource, weightedInstalled,
    originalPayloadBytes: bytes(payloadText),
    originalPayloadSha256: sha256(payloadText)
  };
}
