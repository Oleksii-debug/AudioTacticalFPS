# Exact B8d4 Linux composed source qualification

The original Ubuntu job [144241725625](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47103115880/job/144241725625) completed successfully at control `485435c6144bda630e2853a71868e760102bfc93`, testing product `8d4c3306f4c7ad88ae25a8a1287d65b260753cf5` and source tree `38a087b48ec625c40bf0ad6512976a6f0c967bfb`.

The complete strict inventory has 156 modules: 152 common modules (5,511 passed), one complete Linux module (10 passed), and the existing three numeric-loopback fixture modules (97 passed). Every original module verdict has zero failures, zero skips and pytest exit zero. Total: **5,618 passed**. The added retained-admission snapshot module ran all eight cases. The exact source identity and final source cleanliness phases passed.

The original full job log is preserved. All 156 module verdicts were parsed and compared against the immutable manifest; no missing, duplicate or unexpected module was accepted. The recorded runtime is actual CPython 3.11.18.

The two Windows-native and five Windows-media modules were explicitly not scheduled on Linux. Their omission is not a skipped test or a Windows verdict. Windows source qualification, native accessibility, driver trust, NVDA speech, actual model inference, application building and installation remain separate gates. Artifact API metadata and the job's upload digest are preserved; this evidence collection did not fetch or inspect the artifact ZIP.
