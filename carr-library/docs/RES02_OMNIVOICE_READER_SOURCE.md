# Source qualification of OmniVoice through the book reader

This optional source probe exercises the real imported-book reader with the
existing registered KX-47 OmniVoice adapter. It selects immutable product commit
151c05e14ad5a0a75da7a3286c5ba9804e9cb3e1, full tree
8c323afbca5249e9065c9db45b605db93c450c3b, implementation tree
40a55a68e9c79778dbc0ba639e64a004b87e3378. The control checkout contains this probe;
the separate product checkout contains the unchanged application.

The script does not accept an input recording or saved voice profile. After
checking the existing exact KX-47 assets, it uses the unchanged public
setup_local_piper.prepare helper in a new owned temporary directory. The
registered public Ukrainian Piper voice generates this exact authored sentence:

> Українська мова звучить у нашій бібліотеці. Сьогодні ми читаємо нову книжку.

The source text and its SHA256 remain exact. An explicitly selected, hash-bound
FFmpeg converts the generated mono PCM16 from 22050 to 24000 Hz with the existing
fixed resampling filters and an exact frame allowance. No tone, silence padding
to satisfy the minimum duration, person's recording, or alternative voice can
supply the actual reference. The public Piper original and converted reference
are retained separately. The current KX-47 profile preparation/registration
helper binds the exact reference, transcript, interpreter and seven runtime
assets before selecting its one Ukrainian voice.

## Concrete asset availability

The repository pins the required assets but does not contain the DLLs or GGUFs.
The approved owner source snapshot
[00010261552b7868d61de503fd56a00a26b69d3b](https://github.com/Oleksii-debug/kx-47/tree/00010261552b7868d61de503fd56a00a26b69d3b/handoff/resonance)
contains source, documentation and a source inventory. Its README explicitly
leaves binary/model archives and existing private recordings/profiles in local
storage. Its multilingual documentation identifies the C++ runtime as local
OmniVoiceCpp/OmniVoiceVulkan.

A subsequent read-only check identified exact public weights at the publisher's
immutable revision 361609388ae572a820d085185bbbe2a2aac4b30e:
the [base LFS pointer](https://huggingface.co/Serveurperso/OmniVoice-GGUF/raw/361609388ae572a820d085185bbbe2a2aac4b30e/omnivoice-base-Q4_K_M.gguf)
declares 407,485,216 bytes and the production base SHA256;
the [tokenizer LFS pointer](https://huggingface.co/Serveurperso/OmniVoice-GGUF/raw/361609388ae572a820d085185bbbe2a2aac4b30e/omnivoice-tokenizer-Q4_K_M.gguf)
declares 252,474,112 bytes and the production tokenizer SHA256. Only the small
pointer/metadata documents were read; the weights were not downloaded.

The remaining native-package blocker is the exact three Windows DLLs and toolkit
environment. The upstream [omnivoice.cpp source commit](https://github.com/ServeurpersoCom/omnivoice.cpp/commit/a5bd24f6b675335d1c9c0e945793d0de9fabe9a4)
matches the historically named revision, but its public releases API returned an
empty list on 3 December 2026. Source identity alone does not establish the three
existing DLL byte identities. The exact current adapter and the owner snapshot
share the loader/catalog identities. This probe requires an already available
exact toolkit, checks it before Piper preparation, and never guesses a binary
mirror, recompiles a replacement, or substitutes a newer model. The existing
personal/noncommercial admission remains unchanged.

| Required component | Existing SHA256 |
| --- | --- |
| unified_model.py | cbb8c5bcaab838b5a53c6a2662e81e19be71b93149e2302d83bb24a40fe311dc |
| omnivoice_languages.tsv | 0dd1fe85553a32c7b303740065186e64941ea7571ad49c2708ca8c0aaa603a27 |
| libomnivoice.dll | 2af9aac5a9047904ca2917724133917e75739dfcfdea5cb7d6a908f8b338abc9 |
| libc++.dll | a0f7544c848fd671657423163220de50c2cd3ade55344a30846679759a795d0e |
| libunwind.dll | 609c7eec28fb7e53c49b6d9affd5c0332c2997824a1eb8ba064dbaf2013140c4 |
| omnivoice-base-Q4_K_M.gguf | 4836ba5affcb83c04d08b3e96b6e48ac839947ee3864188739807b68e0e159c6 |
| omnivoice-tokenizer-Q4_K_M.gguf | 988fc32bc699bce361c44e9af8383be9811960441f293eb5ab4ec6bf6386378d |

The existing public reference setup uses Piper 1.8.0 and the unchanged Ukrainian
model revision 0f820d155f56c1eff931a0089e248431b2194181, whose exact model card
declares CC0. The setup retains its own engine/dependency notices. This receiver
does not change those terms or establish redistribution clearance.

## Exact native acquisition requirement

The read-only provenance audit is retained in
[evidence/res02-omnivoice-reader-20261203/native-asset-provenance.json](evidence/res02-omnivoice-reader-20261203/native-asset-provenance.json).
It inspected the source-linked Studio commits, the approved owner snapshot,
available release metadata and the upstream source repository. The documented
native Studio results are local evidence: commits
72e6a5c066e3ed791d8d97134aefd65510379d12 and
71a940707148872f419d45c23ad601c65d120db3 both contain the skip-CI marker, have no
GitHub Actions runs, and publish no native toolkit. The current dedicated
OmniVoice workflow qualifies source contracts. It does not acquire these DLLs.
The upstream release list and Actions run list are empty; its exact source tree
contains no workflow. No matching native bundle was located in the inspected
AudioTacticalFPS releases or the 13 KX evidence releases. This bounded inspection
does not claim that no copy exists elsewhere.

The minimum missing native payload consists of these three regular files under
the explicitly supplied toolkit root. Their required directory is
`Інструменти/OmniVoiceVulkan/`; the expected SHA256 values are fixed above.

| Relative path under toolkit | Required SHA256 |
| --- | --- |
| Інструменти/OmniVoiceVulkan/libomnivoice.dll | 2af9aac5a9047904ca2917724133917e75739dfcfdea5cb7d6a908f8b338abc9 |
| Інструменти/OmniVoiceVulkan/libc++.dll | a0f7544c848fd671657423163220de50c2cd3ade55344a30846679759a795d0e |
| Інструменти/OmniVoiceVulkan/libunwind.dll | 609c7eec28fb7e53c49b6d9affd5c0332c2997824a1eb8ba064dbaf2013140c4 |

An admitted existing toolkit or a separately provided binary-only package must
supply those exact bytes, the already pinned loader/catalog and exact public
GGUFs. The toolkit's existing `.venv-host/Scripts/python.exe` must also pass the
unchanged runtime checks. No saved voice, recording, transcript, private profile
or local configuration is needed: this receiver generates its own reference.
An archive URL, archive hash or inferred toolchain build is not invented in place
of the missing source. A newly rebuilt DLL would be a separate runtime admission
change and is outside this receiver.

A separate public-source CPU runtime is feasible for independent qualification;
its [read-only build and identity assessment](RES02_OMNIVOICE_PUBLIC_RUNTIME_DESIGN.md)
describes the exact source closure, missing build proof and separate profile
boundary. It does not change the existing-toolkit receiver or its runtime pins.

## Reader behavior covered

The fixed two-sentence Ukrainian book includes explicit stress marks and CRLF.
The ordinary LibraryApp imports and retains its original bytes. The probe then:

1. Registers the exact generated-reference OmniVoice profile and selects only
   that engine; another installed/system voice cannot substitute.
2. Rejects a missing voice and unsupported profile language before PCM or cursor
   movement.
3. Renders the first sentence, pins its actual PCM, and acknowledges a stop
   without advancing. It renders that same original sentence again.
4. Acknowledges completion for testing, stores the exact speech cursor and a
   bookmark, removes the external intake file, and reopens LibraryApp and the
   configured voice registry.
5. Verifies the same voice identity, reading location, bookmark and saved cursor.
   Changed text cannot reuse that cursor or the original immutable source
   location.
6. Renders the second original sentence, reaches the exact final cursor and
   settles the session directories. It rechecks the generated profile, original
   source, public reference and native runtime.

These are real inference and durable reader-state assertions when the native
probe runs. Completion is an explicit test acknowledgement; no physical audio
device is opened. Linguistic accuracy, stress quality, reference intelligibility
by listening, voice similarity, native keyboard, NVDA and installed-product
acceptance remain separate.

## Invocation

Use a source-only Windows x64 CPython 3.11 controller with the product's third-party
dependencies. The application distribution must remain absent. Both checkouts
must be clean, including ignored executable files, and bytecode must be disabled.

Run the script from its control checkout using the exact control commit. The
product checkout must be the fixed 151 commit above. Select the existing toolkit
and a known FFmpeg explicitly; the FFmpeg digest must match the executable before
and after its owned conversion. The output must be new and separate from both
checkouts and runtime inputs.

    python -I -B -X utf8 control/carr-library/scripts/res02_omnivoice_reader_probe.py --product product --control-commit CONTROL_FULL_SHA --toolkit EXISTING_KX47_ROOT --ffmpeg EXISTING_FFMPEG_EXE --ffmpeg-sha256 ACTUAL_FFMPEG_SHA256 --work-parent OWNED_LOCAL_WORK_PARENT --output NEW_EVIDENCE_DIRECTORY --device CPU --allow-public-reference --personal-noncommercial

The default cooperative deadline is 3600 seconds; an explicitly chosen 120–7200
second limit is accepted. Existing Piper preparation keeps its own bounded
download/setup subprocesses; each OmniVoice inference retains its existing 600
second worker bound. FFmpeg conversion has 60 seconds and an owned process family.
A future automated receiver must also impose an outer wall-clock limit and
retain cleanup time; this source candidate creates no heavy workflow or run.

The new owned temporary directory contains only the newly prepared public Piper
runtime, synthetic book library and generated profile. It is removed after its
children and reader sessions settle. Evidence contains the authored text, five
actual public WAVs, model/profile/runtime/module hashes and phase receipts, never
weights or an existing private profile. Failure evidence preserves the original
exception, partial public results and secondary cleanup errors; a partial
scenario cannot report APPLICATION_PATH_PASS.

## Source tests and acceptance status

tests/reader/test_res02_omnivoice_reader_probe.py contains 25 portable methods.
They use unmistakably synthetic PCM and a synthetic engine while exercising the
actual LibraryApp, ReadingDesk, ReadingState and SpeechSession. They cover the
complete stop/retry/reopen scenario, wrong voice/rate/runtime identity, missing
utterance, silent/truncated/excessive PCM, exact original ranges and hashes,
create-only evidence, pending native-child ownership and first-error preservation.
They do not execute the neural models or qualify a voice.

At candidate creation the executor was unavailable. Python parsing, these source
tests, native Windows reader inference, listening and installed-product acceptance
are NOT_RUN. The historical OmniVoice Studio evidence and PR1544's Piper reader
evidence remain attributed to their original sources; neither is relabeled as
this reader result.
