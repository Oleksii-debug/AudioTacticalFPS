# Original SignTool diagnostics, exact archive readback

Collector control `3ab0c347ecdaf2734b9f2f66fea2476f1a5e2eb6`, run [47083613408](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47083613408), job 144173711314 completed successfully. It read original inspection run47059074299, artifact15705446775, without repeating signature verification or installing a driver.

The collector independently downloaded and hashed the full original ZIP:49,549 bytes, SHA256 `b924c8da2f9ad90a8cf080fbc631a7a0864e1945836abdaac8a4541b40e76f0e`. It checked exact source/run/branch/artifact metadata, bounded ZIP members and their actual CRCs. Root independently fetched the complete collector primary log and rehashed all four emitted diagnostic texts; their decoded UTF-8 bytes exactly reproduce the original member size/digest, including CRLFs. Original `package-signatures.json` was checked inside the collector; its reported digest is retained, but its complete content is not reconstructed here.

The original standalone catalog invocation failed in the SignTool argument parser because `/o` requires a catalog-selection option. Each of the three selected original member diagnostics reports incompatible `/o` and `/pa`. These errors establish a command-shape defect, not a native kernel trust rejection or acceptance of the package.

The guarded current producer already used `/kp` on every member. Source correction `0c0e5ebf2a70faf0254b756aa561231cb4d89f09` uses the documented standalone `verify /kp /v CAT` form and keeps explicit current-host `/o` plus `/c CAT` for each INF/SYS member. The current-run receipt consumer enforces that exact distinction. Every ordinary native check still must succeed before driver installation; native verification/NVDA results are not supplied by this diagnostic collection.

Primary collector-log UTF-8 identity: {"bytes":23799,"sha256":"c4ebaf6227668188aa2c72e75740bcb263a85f7f2d3899e8966967e39cbac0d2"}.

The derived collector artifact15711031993 is8,508 bytes; GitHub reports SHA256 `f5823ece7c9bfce59a31008146e94bd87ec1081539cf486d6ff4f51a854fcd74`. That derived ZIP was not independently downloaded; this record does not claim otherwise.
