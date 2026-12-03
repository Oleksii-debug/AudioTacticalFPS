# Exact original retention after the source-fixture failure

The original d6f5 run remains FAILURE with 214 passes and three fixture errors;
its native job was skipped. The exclusive production JSON writer is unchanged.
The fixture-only predecessor repairs replacement of already-existing inert JSON
in the three affected methods. All 217 complete methods and the separate complete
historical product4fb resource-broker module remain mandatory.

The successor emits exact original bytes to primary logs in bounded ASCII JSON
frames: one BEGIN, contiguous indexed base64 CHUNKs, and one matching END per
file, followed by a complete inventory frame. Raw chunks are at most 6 KiB and
every frame at most 16 KiB. A retained native deny-write/delete reader covers
body emission and readback; END follows successful reader release. Full file and
chunk byte counts and SHA256 hashes permit exact independent reconstruction.

The four source originals are the unmodified source-contract report and the
historical resource command receipt/stdout/stderr. Their aggregate raw bound is
16 MiB. Native output has sixteen literal allowed originals with an aggregate
32 MiB bound: qualification and original producer reports, original request and
reference, actual PCM, settled command/stdout/stderr, durable phases, and both
guard-command receipt/stdout/stderr sets. Existing per-file report/log/PCM limits
also apply. Model, runtime DLL and archive binaries are never selected for log
emission. Missing outputs after an actual failure are named explicitly and
cannot produce a passing retention gate; no empty or synthetic PCM is created.

Every successful source/native operation now requires full primary retention.
A framing, short-write, flush, reader, hash, absence or size failure keeps the
job unsuccessful. Existing operation errors remain primary across additional
retention errors. Neither artifacts nor logs alone change the qualification,
CPU, model, request, seed, eight-step, CFG2 or 600-second conditions.

Only the two upload-artifact steps become optional. Each always records its
actual outcome separately from the source/native operation and source-cleanliness
outcomes. Native still requires a successful source job. Actual failed historical
jobs are not relabelled. The prior private MusicGen source13 jobs passed all
source cases but failed upload quota; those originals motivate retaining a second
durable evidence channel, not changing their completed job outcomes.

Existing methods now cover literal UTF-8/binary/empty byte reconstruction for
both fixed inventories, missing/changed/oversized originals, full reader release,
short output writes, flush/chunk/close failures, and preservation of a native
timeout with missing output. Method inventory remains 16 new / 217 total.
All new source is unexecuted pending the reviewed remote source gate.

The final reference path is independently bound to the unchanged actual
acquire_reference/validate_reference_payload result under original-public-reference/.
The contract performs that real acquisition against a hashed inert ZIP, then
frames the returned reference bytes. No reference is copied to a guessed root path.
