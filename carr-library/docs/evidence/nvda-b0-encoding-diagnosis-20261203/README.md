# Original b0 NVDA encoding failure — exact evidence

The original b0 job remains **FAIL**. Its verified artifact shows both English and Ukrainian child reports passed all five real oneCore queued-speech checks, native keyboard navigation, ordinary app shutdown and native window destruction. The Ukrainian process then failed while printing its final non-ASCII JSON summary through cp1252. The parent's attempt to print that traceback failed through the same encoding.

The original Ukrainian app-process.log contains that first traceback. Both original language reports and the parent FAIL report are retained unchanged. The existing current source adds explicit `-X utf8` to the actual owned child prefix, and its parent workflow uses the same flag. No new application change or relaxed speech assertion follows from this diagnosis.

English parent-owned Job and NVDA ordinary-exit annotations completed. The Ukrainian original transcript records an accepted ordinary exit request and observer shutdown, but its parent did not finish its exit/Job annotations after the print failure. These internal observations do not convert the failed original overall job to PASS.

A separate current e2 source-contract job completed with **72 passed in 1.05s**. Its original log is retained separately. The actual current native job was still queued when this receipt was written. Manual NVDA acceptance, listening quality and physical Braille remain NOT_RUN.

## Original evidence and derivations

The readback job verified artifact15698748228 (42885 bytes, SHA256 `01a5f0195fc7fab216c45d77a00d64be83039c8b360dbb0b4d3bb6be73cedf53`) without extracting or executing it. The three result JSON files and two app-process logs here reproduce original bytes; their hashes were independently recomputed after readback. Each `nvda-events-last48.json` is explicitly a derived fixed-field selection, with the original whole-member hash and event count recorded. It is not a substitute for the complete original JSONL.

See diagnosis.json for exact sources, run/job IDs, member identities and scope boundaries. This directory contains public synthetic regression data only.
