# ASR package setup: current-source union review

Status: SOURCE_CANDIDATE. No candidate execution is claimed.

## Exact inputs

- Current product: `8928ddb6da7a60a1857d07e91c413e7075d6773e`.
- Current root tree: `0fe6bff7eca5b2bff4b678180ab95fb7fff5afeb`.
- Current source tree: `074e7a959bbdf0bfe2bc428175ab3d50964767ad`.
- Reviewed ASR donor: `3611115cda76b9add2868c964eb334d88a772676`.
- Original setup implementation was introduced by `c9278180bca2e3d59e3fc39a1b9130d54e8fb52b`.

The current product lacked the setup module, its two native package actions,
the ASR GUI probe and its shared native-window helper. Its independent NVDA
probe had a different interface and source identity. Copying the ASR probe and
its test alone would therefore leave both product and tooling imports broken.

## Product capability

The existing Local speech transcription command gains Install recognition
package and Select installed recognition package actions. Both require an
explicit native default-No consent and run the existing background session.
They never prepare an input or request recognition. A selected package updates
the existing runtime profile; a prepared job retains its frozen inputs and
settings. Normal Stop and Close continue to use the current session's worker
acknowledgement.

Installation admits only the already qualified archive size/hash and complete
runtime-manifest identity. It retains the input ZIP while hashing and reading,
rejects unsafe or extra members, verifies the complete runtime, publishes to a
new directory through the current identity-bound no-replace publisher, and
registers the existing supplied-whisper engine profile. Registration failure
retains a completed installation for an explicit selection retry.

Only three product source paths change:

| Path under carr-library | New blob | Scope |
| --- | --- | --- |
| src/carr_library/local_transcription_setup.py | a5b8773458b2bf323c20312968d629a4012b4c57 | Donor b54c1ffd3b6875541b05a9434c01239f2a9be0bf with only its cancellation import rebound to current runtime_settings._cancel |
| src/carr_library/ui/transcription_dialog.py | cde55742706143d6ad2a7c8f27b0fd22276d5f1d | Two buttons, bindings, idle enablement and the exact donor package-action method block |
| src/carr_library/ui/transcription_labels.py | 6c8ff7df394486d4bba0242f63db42ffbaa0ed0b | Exact donor blob; adds 19 Ukrainian presentation entries |

The cancellation helper already used by EngineProfileStore raises
InterruptedError on cancellation. Reusing it avoids importing the unrelated,
absent companion acquisition/installer module solely for its three-line
cancellation function.

Removing the four ASR grafts from the new transcription dialog recovers its
current original bytes exactly. The current visible list captions, layout,
settings, session, transcription handlers and existing source UI remain intact.
The donor's separate list-caption accessibility changes are not included.

## Current dependency interactions preserved

| Current dependency | Retained blob | Interaction |
| --- | --- | --- |
| src/carr_library/audio/jobs.py | 55d95a73fd31b79a9c348b0430f0b5ae9538d146 | Retained readers, source and directory identities, exclusive publication |
| src/carr_library/audio/model_manifest.py | fb23c16969c7d149f9db6ba1ae4377ff76b4a2dc | Complete bounded ordinary runtime inventory |
| src/carr_library/runtime_settings.py | 7f6f2d9f978c2aeedfe8b37e6cd63396316fe90b | Existing cancellation and supplied-whisper profile registration |
| src/carr_library/transcription_service.py | 3660bf75ac484301672fc6ec3a76250a3b981750 | Existing review_runtime API, worker admission and recognition ownership |
| src/carr_library/transcription_receipt.py | 59d1099caefc936c21802d6a3fb5d23d741aba27 | Frozen settings and worker protocol |
| src/carr_library/installed_setup.py | 7a2786cd4e64123d694c37578985510e12dafa50 | Actual running per-user installation boundary |
| src/carr_library/ui/research_actions.py | 42030920d26b02485851317f0ca315a5de53f085 | Existing native text prompt and stock-button localization |
| src/carr_library/ui/desktop_app.py | 2eab0df1f1af5e43e761c3e71ad8c74ea318deee | Already installs the transcription command and owns run_job |
| scripts/ci_check.py | a2c674e1c1f1f80290f5a94578716a2f0a864d81 | Existing bounded owned source-test processes and exact installed Python inventory |
| tests/ui/native_nvda_research_smoke.py | 2cf6ea6f318794d1e4e95d57e94d84696618fb1e | Independent current NVDA qualifier; not overwritten or rebound |

The current setuptools declaration already includes the carr_library package.
The new root module is included by the existing packaging and exact installed
Python inventory without changing build metadata.

## Native probe closure

scripts/windows_transcription_native.py, blob
060ae35a45af54a5a5e899f01e73db4a2ea62ef6, contains only standard-library imports
and these unchanged donor definition blocks:

- NativeWindows and installed_identity from donor
  scripts/windows_local_companion_gui_smoke.py, blob
  85d81be9a0252d1b973c823b15dc4f828940d822.
- native_window_belongs_to and NativeModalFailureUnwind from donor
  tests/ui/native_nvda_research_smoke.py, blob
  7f92f69b3b7ededd56c29168ea469f14eeb1f450.

The ASR GUI probe binds both loaders to that exact canonical LF Git blob and
executes the held, checked source snapshot. Its native chooser/consent,
worker-acknowledgement, sequence, receipt and deadline logic is retained.
Only the helper paths/pins and obsolete f317 wording change.

The reused installed_identity still requires actual installed Windows CPython
3.11.18 with isolated mode, the explicit requested source commit/tree, bundled
Python/native flags and byte-for-byte installed application/bootstrap Python
inventory. It is not a source-checkout shortcut.

The old companion model probe, NVDA qualifier and private installed-build
workflows are not imported or activated by this union. The GUI probe has no
default source commit or workflow binding: future native acceptance must supply
the new exact product identity and the already qualified private package.

## Regression closure and evidence limits

Retained complete donor modules:

- tests/test_local_transcription_setup.py:
  4f2f02f7242630ce014f04dcb00be1a2cf69d872, unchanged.
- tests/ui/test_transcription_dialog.py:
  625a224b2a2a0a2b0b28a2d5bf1b0aa2b5e3ddac, unchanged.
- tests/packaging/test_transcription_package_gui_probe.py:
  2fc83efb39c5b1b95bd9d378c36049327503802c, all 75 donor case selections
  retained; only helper fixture paths/directories change.

tests/packaging/test_transcription_native_support.py,
611eec035a31fa3154200f05d23f767a8e2962f3, reuses the donor's four native
class-text contracts and nine modal-unwind test functions (19 intended cases),
including bounded retries, first-error retention and unrelated-window refusal.
The test bodies and fixture definitions are unchanged; their imports load the
new exact-pinned support module.

The existing UI-language, transcription-service, engine-profile and
model-manifest suites remain part of acceptance. Recommended full source
modules for the existing required-suite runner are:

```text
tests/test_local_transcription_setup.py
tests/ui/test_transcription_dialog.py
tests/ui/test_transcription_dialog_language.py
tests/packaging/test_transcription_package_gui_probe.py
tests/packaging/test_transcription_native_support.py
tests/test_transcription_service.py
tests/audio/test_engine_profiles.py
tests/audio/test_model_manifest.py
```

No suite is shortened, filtered or replaced with AST-only acceptance.

GitHub source reads established the input identities and API compatibility.
The retained definition blocks and source/test deltas were compared as text.
The local executor was unavailable and was not probed.

For this union:

- Python compilation and pytest collection: NOT_RUN.
- All source-suite execution, including the planned 75/19 probe cases: NOT_RUN.
- Actual installed Windows GUI sequence and private ASR package import: NOT_RUN.
- Model inference, general ASR quality and listening acceptance: NOT_RUN.
- Application build/install, workflow publication and release: NOT_RUN.

The earlier reported two-OS 75-case success at run 47154685757 belongs to its
historical source. It does not establish execution of this support extraction,
current-source product union or any newly installed application.
