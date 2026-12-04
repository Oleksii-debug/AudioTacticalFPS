# Canonical producer 1771 — preserved failure

This checkpoint preserves the complete original job log and API metadata for public run 47317273945, job 144987419969, attempt 1. The immutable product is 1771dde9c662e3d781824a70a829d32bdf430300 (tree a02951d7f2ce4305d91b8dd031ab5960e65d8fd7).

The source cohort completed 2,505 cases: 2,499 passed and the six original POSIX-only cases skipped. The original installed runtime's first complete seal passed at 10:55:26 UTC. Its local-model suite completed all 35 cases; the original 60/38 local-translation suites and 383 selected sync cases also passed. The full seal immediately before installed bulk workflows passed at 11:01:25 UTC.

The original installed bulk session collected 6,622 cases. Its retained progress contains 5,960 dots and one failure marker; these are incomplete progress, not a completed-suite PASS. The failure marker occurred in tests/test_transcription_diarization.py at its ninth case. Original source order identifies the corresponding candidate node in observations.json, but the assertion traceback was not emitted before the outer timeout. The final printed row was all six cases of tests/ui/test_backup_capacity.py at 90%, at 11:49:00 UTC. The next source-ordered module is test_measured_book_audio.py; this log does not prove that its first case began or hung.

The original 60-minute step bound stopped execution at 11:50:40 UTC. The following installed cohort, installer lifecycle, transferable core, owner-local setup and canonical 15-file retention steps were skipped. There is no eligible provider or retained user installer from this run.

The diagnostic artifact metadata identifies artifact 15839400704, 593,983 bytes, SHA-256 b098081cd20b4118a309c80bdf0f341763dccc7ed8103da4e2c46dc0fa17a362. Its archive has not been downloaded or inverse-verified in this checkpoint. Its existence does not make the failed build a delivery.

job-144987419969.log is the complete decoded original GitHub job log with its CRLF bytes retained: 1,531,583 bytes, SHA-256 a9f98cf8f8a06594959b45319c779f343556931823bc29432fc15667bcf97dee. All raw files are hashed in observations.json. Historical failures remain unchanged; this checkpoint runs nothing and changes no product or test source.
