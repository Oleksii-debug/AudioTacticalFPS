# ACE turbo timestep configuration: actual source evidence

The accepted production candidate is `763b4589646bb92a1cfdcfecb939874535f32a58`.
Only the exact default turbo profile selects the pinned upstream's recommended
`shift=3.0`. Base and SFT retain `1.0`; the documentation also supports turbo
`1.0`, so this is a documented configuration correction, not a proved remedy
for the previously observed near-silent output.

The source-only composition `84be0501ffa7fd5b70cecd1d59b38d23173f8b6f` adds
the exact accepted production/test/documentation blobs to the original d6bf
tooling and introduces one bounded source workflow. Its full tree has exactly
those four changes. The heavy diffusion workflow was unchanged.

[Actual run 47219164658](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47219164658)
completed successfully on Windows 2022 / CPython 3.11.9 x64 and Ubuntu 24.04 /
CPython 3.11.18 x64. Each platform passed all four complete modules through the
unchanged offline, owned-process `ci_check.py`: 7 new worker/cache cases,
11 duration cases, 22 PCM receipt cases and 54 companion preparation cases.
Each platform reported 94 PASS, zero failures, zero skips and pytest exit zero.

The three new dispatch cases execute the actual isolated production worker
with explicit inert upstream test modules. They verify its complete parameter,
configuration, seed/thread and PCM receipt boundary. Four actual-file cache
cases prove intact refusal of historical turbo checkpoints, reuse of the new
turbo cache and unchanged base/SFT cache identities. No model or musical
inference was executed.

The six accompanying files retain the complete source-binding receipts,
qualification receipts and original test transcripts. Their original byte
counts and SHA256 values are in `acceptance.json`. The Actions log renderer
masked the single public inert credentials-shaped URL in each test transcript;
only that known fixture literal was restored, and the resulting complete bytes
match each independently printed SHA256 and length. The source and qualification
JSON bytes were recovered directly and independently rehashed.

Actual source success does not attest audio quality, native model behavior,
listening, cancellation/resume/export acceptance, or the outcome of a later
one-inference shift comparison. The previous source-bound quiet result and its
complete activations remain unchanged in the separate d6bf evidence.
