# Independent combined favorites qualification

This separate review accepts remote commit `ea2f389cb2f5f4acbd9e1f51832f5e5e84eaed5f`, tree `b89fa393383181c35da2a265444a7b443ba76f86`, after actual current-source qualification. The earlier exact `220a3e8d` primary proof remains unchanged.

## Actual source and native results

- Source run `48431521207`: Linux and Windows each retain 514 distinct printed passing case IDs across all eleven required modules, with zero failures or skips. This includes the thirteen current voice-discovery editing cases. XML was used by the strict runner but is not retained in the artifact ZIPs; counts are independently bound to the exact logs and source/test trees.
- Native run `48431521230`: both English and Ukrainian product UI journeys pass. Each records 588 operational check events and 238 distinct labels. These are not 588 unique test cases.
- All 27 required assertions remain identical in name and required speech content to the earlier proof: nineteen director assertions and eight favorites assertions. Every cited sequence is an actual `synth_speech` event from the owned NVDA PID and selected eSpeak driver, focused on the current product process. Generated speech never substitutes for these records.
- All 323 product module hashes, exact probe/support/observer hashes, NVDA runtime pins, 509 complete source contract cases per native locale, and seven retained favorite artifacts per locale pass independent verification.
- Retained favorite documents again prove versions 2 → 4 → 4 → 2, one → one → two → two clips, exact rights/provenance/recipe and audio controls, a distinct reused clip identity, removal of only favorite metadata, and byte-identical retained PCM.
- Both owned NVDA processes exit normally with code 0 and no forced termination. The owned temporary audio endpoint is removed.

## Check-count reconciliation

The earlier result recorded 613 check events. The new result records 32 fewer `director_script_* Tab` events, two additional fresh-focus checks and five additional `favorite_open Tab` events: 588 total. The complete ordered sequence of non-navigation checks is byte-for-byte identical between the two receipts. The actual current counts are 282 events before favorites, 300 within favorites and six after them.

The existing keyboard walker records individual focus transitions and still requires a fresh transition when the target already owns focus. Received code keeps the script editable during discovery; the native probe now separately waits for Cancel to become inactive. That same 30-second gate, all speech gates, all artifact checks and cleanup requirements remain. A fixed number of traversal events is not an acceptance threshold.

## Evidence and limits

`independent-review.json` contains exact outcomes, identities, diagnostics and limits. `origin.json` preserves primary run/job/artifact metadata. `native-text-evidence.zip` contains 80 byte-exact selected entries from the two new native artifacts. `native-text-manifest.json` binds each entry to its original artifact ID, archive digest, entry name, length, CRC and SHA256.

The deterministic text archive excludes all WAV/PCM, bytecode, copied plugin source and unrelated addon-store caches. It uses sorted entries, fixed ZIP timestamps and file modes, and fixed compression settings; two assemblies were byte-identical. Original ZIPs containing excluded payloads remain private verification inputs.

Windows exception diagnostics and NVDA DEBUGWARNING entries remain intact in the public logs. Successful gates and normal process exit do not make those logs warning-free. Both loopback receipts report one discontinuity and zero timestamp errors; the captured speaker/process identity remains unestablished. Physical keyboard use, human listening, installed-application qualification, application build, production synthesis and model inference remain `NOT_RUN`.

The native favorite fixture covers same-project save/use/remove/reopen. Cross-project reuse and backup behavior are source-suite coverage. Product UI EN/UK is tested; NVDA's own UI remains English, with its selected `en` or `uk` voice respectively. No whole-plan closure or remote merge is claimed by this review. All original failures at `05dc2340` remain preserved as failures.

## Reproduce the receipt verification

Use the existing project source-test environment and exact accepted source checkout. Place the four original files `en-original.zip`, `uk-original.zip`, `linux-original.zip`, `windows-original.zip` and `origin.json` in an evidence directory. Keep the earlier `220a3e8d` public text archive available separately.

```bash
python -B verify-originals.py --repository /path/to/repository --source-checkout /path/to/exact-ea2-source-checkout --directory /path/to/evidence --previous-text-archive /path/to/220-primary/native-text-evidence.zip
```

This reads artifacts and source. It starts no test suite, UI session, model, build, installation or remote action.
