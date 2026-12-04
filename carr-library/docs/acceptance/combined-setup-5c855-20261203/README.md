# Combined translator and CPU setup: exact source and installed acceptance

Product: `5c855dcea6b536aba860f6406bc1a40c2091b66a`, tree `d66875c0eb761bd78e2ccbdb79e16acde2b7f5d0`.

Actual run [47161019279](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47161019279), controller head `24df08b38584e9e34df92e252a78c1cd6795f63b`, completed successfully on Windows and Linux.

Each OS executed **273 cases from source and the same 273 cases in a fresh installed first-party wheel**, with zero failures and zero skips. These are eight whole modules: translator setup 32, installed setup 68, engine settings 27, Windows bundle 28, staged wheel 53, API locale 16, CPU runtime 33 and CPU setup 16. The installed route verified 471 Python files; the complete tracked source remained unchanged. Both actual interpreters were CPython 3.11.18 x64; Windows used the pinned complete physical prefix.

The two original `caaf` failures remain preserved at commit `1792de9e035a53d751262edd7974d2fdd801ad8b`. The corrected CPU code rejects the real hardlinked importable file without changing its original test. The bundle fixture now distinguishes the explicit separate MusicGen companion CMD while still requiring exactly the main 11 built CMDs and every existing Git/template/sealed CRLF and checksum assertion.

The retained original job logs contain the final strict controller summaries. The frozen runner obtained these from actual suite outcomes and JUnit, with source/installed origin and byte checks. It consumed and removed temporary JUnit files; these are not reconstructed here. Complete per-command source/installed stdout, receipts and inventories are retained in the two listed Actions artifacts. Their sizes/digests are API metadata; this checkpoint does not claim a separate ZIP download.

This qualification covers the declared core dependency environment and the existing portable setup/UI/builder contracts. It does not claim the full 55 desktop installation, actual shipped CMD dispatch, NVDA, native voice/7B inference or ordinary application save/reopen/export acceptance. Those remain separately identified product gates.
