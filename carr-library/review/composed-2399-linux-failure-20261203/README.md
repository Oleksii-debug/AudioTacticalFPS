# Original composed 2399 Linux failure

The exact source controller 2399c20eddfa9a70d4e0e9fd344d4441c349d65e ran product d4842a9bc8bd3c44fcd4ee7a55e527668dec9781 in GitHub run 47115109734, job 144283883569. The original job and final acceptance failed. All 193 required complete modules finished; the actual totals are 6,662 passed, 6 failed and the one explicitly required Linux platform skip. The eight separate receiver contracts passed and are not included in those product totals.

All six failures are the positive registered-route scenarios in tests/audio/test_omnivoice_output_signal.py. That module passed 83 cases and failed six. The public traceback preserves the actual worker argv and bounded exit1, but deliberately does not expose the private engine stderr. Its fixture resolves sys.executable to the base interpreter, while the parent suite and successful direct-worker cases use the prepared dependency venv. A lost-dependency fixture boundary is therefore a source-backed diagnosis to reproduce, not an observed stderr verdict. The production linked-path refusal stays unchanged.

The complete original decoded log is retained byte-for-byte as UTF-8 with its computed length and SHA256. Exact original per-module rows, printed phase results, mixed case observations, step outcomes and artifact metadata are separate files. The artifact ZIP has not been downloaded or independently hashed here. No raw artifact receipt is reconstructed or claimed. The original result remains FAIL regardless of later corrections.

The full repaired Qwen adapter module completed 40 passing cases in 18.56 seconds; its unchanged first scenario took 16.39 seconds. This is Linux source evidence only. No model, native accessibility, NVDA, application build or installation acceptance is granted.
