# Fixed receiver carry and normal Plan 7 reception

**DONE for this bounded compatibility review.** The exact normal receiver merge `57b48a1f26fbf4a70cc2852e8d7dae5cadd11c8f` is the complete, conflict-free runtime union of common `02e3e830cd7efaa2677f0e7910cf9d400432ccb0` and the fixed receiver `8fb26b604f8aac0dc5dc5fa0cce0f6ddc31ca540`. No test, native route or model was executed for this review.

## Exact composition

The full nontruncated public Git trees have 6,690 common entries and 6,691 receiver entries. Their public merge base is `85fff374c3a62680d025a08f508fe9c1cd8fe873`. There are exactly **30 runtime differences**: ten elected common additions, six elected common modifications, and fourteen later receiver postimages. All six receiver versions still equal the merge base; all fourteen corresponding common versions still equal the merge base. There is no runtime path independently changed on both sides.

The received normal merge has parents `8fb26b604f8aac0dc5dc5fa0cce0f6ddc31ca540` and `02e3e830cd7efaa2677f0e7910cf9d400432ccb0`, root tree `9e57431ade65e38283b4effd77100ea7d735c310`, product source tree `21b6cf24632b4f2557fa282ca2ea11ac6e3322dd`, and unchanged bootstrap tree `f0122ae5349f55ccf39137ca85961e230bfc2212`. Its complete 6,755-entry public tree was inspected. **All 598 runtime/bootstrap blobs and modes exactly match the expected union**, with no absent, extra or mismatched runtime file. This preserves all sixteen elected common paths and all fourteen later receiver paths wholesale.

| Runtime path under carr_library | Selection | Exact retained Git blob |
|---|---|---|
| audio/book_audio.py | later receiver | `0268966958746b8267530ec8c91647c69b3dd544` |
| audio/book_batch.py | later receiver | `5dd2fd31cc214f1928cc4317d8bb9af13415726e` |
| audio/book_export.py | later receiver | `c59504a00a0614b8058b84948ad5a214cb830014` |
| audio/voice_profiles.py | later receiver | `50e74ee3c855934d9ec7949e51ade89bf665533b` |
| catalog/insights.py | later receiver | `ee4242c89a48ca6f777ff9fcb0e259b2c015a482` |
| library_backup.py | elected common modification | `8eec429796adee793b6d52b3e8a1367277f23bf6` |
| provider_capabilities.py | elected common modification | `d72785c90b266a17227248370987c3ec28077da7` |
| provider_history.py | elected common addition | `7e330ce09496d8ce7999fdb4be8a18fabc862059` |
| provider_job_backup.py | elected common addition | `31792da6c06b0e335b0fe4c06e98431d9b40ff69` |
| provider_jobs.py | elected common addition | `4919ca560831d2fe887fac4a423ef7c78c9a1200` |
| provider_ocr.py | elected common addition | `1743d4d68096185900b8d1d6465faa23711c9e58` |
| providers.py | elected common modification | `4aa6ab59acaca3e1d03e2a362e1fff8c258313db` |
| runtime_settings.py | later receiver | `004f847a5147fb2d7e398dba785b04cea36e23e0` |
| transcription_setup.py | later receiver | `c388e89d32d18d24eb94c08c69840c61a6ff3991` |
| ui/academic_actions.py | later receiver | `357614d529629d3c4500ee400730876964391aa6` |
| ui/api_connection_labels.py | elected common modification | `3e88b626f8ddc0f067bd39726211d76c3361b4dc` |
| ui/api_connections.py | elected common modification | `93aa766b8b3ee85d30e4e6bc5b53b3f207c3480e` |
| ui/book_batch_dialog.py | later receiver | `70e1fab7e92cd3200538d24e316e4beb0ac7e718` |
| ui/catalog_insights_actions.py | later receiver | `d049eb1f8ee7cf27547f3c2241f63ef794eb0dad` |
| ui/portable_sync.py | later receiver | `9e376ede1cc0c3b875a5bbb80c17b8c37b2ad2b3` |
| ui/provider_audio_tasks.py | elected common modification | `2c4cd0d4a403c34df7d4f6a087696810a2e0e6ac` |
| ui/provider_history_dialog.py | elected common addition | `9f7d53a9b211eded656f0e71e09908030d378b53` |
| ui/provider_job_labels.py | elected common addition | `e13506e5d0a6c707ff61a2e73db8bab4c9dcc304` |
| ui/provider_jobs_dialog.py | elected common addition | `a962949d88fb539d6ca17829cf370a0171bfbe56` |
| ui/provider_ocr_labels.py | elected common addition | `425a1ae0d71a2e625b9cabd0287d5d31761f9e90` |
| ui/provider_ocr_tasks.py | elected common addition | `e7d6cb648d117c455a1eb85fe895abb6f3979bc8` |
| ui/provider_request_input.py | elected common addition | `fe38ae13a878c31d87b39fa0199211380a264aa5` |
| ui/research_actions.py | later receiver | `9682d04dd73f7bbd02d98ce85efc10a053ada0b7` |
| ui/source_review.py | later receiver | `50b6c87c009baad87caff29286a1fb8797fdd1db` |
| ui/trust_status.py | later receiver | `4a0a42ccf0506826d7f672bbcddf44de2dd37294` |

## Existing qualified receiver work retained

| Owner | Scope retained | Existing qualification |
|---|---|---|
| [#3716](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/3716), compatible [#3714](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/3714#issuecomment-7559732680) | Three book service/export files preserve pure content cancellation through retained completion, batch, renderer and export. The current book dialog also keeps `content_cancelled=self.stopped`. | Run48348529123:112 source cases per OS; compatible3714 run48348246954:204 per OS. Three backend postimages are byte-identical to the qualified donor. No repeated synthesis or quality claim. |
| [#3713](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/3713) | Managed and registered voice wrappers recheck exact validated PCM through publication/final flush. | Exact71a7b67 run48348743988:276 source cases on Windows and Linux; both postimages equal the receiver. These are material integrity fixes. |
| [#3698](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/3698) | Supplied-ASR setup admits the actual unchanged shipped bridge by its exact SHA256. | Exact82f5047 run48348227672:39 setup+9 UI+7 bridge cases per OS. Current31,633-byte helper independently hashes to6dbcef69…f409ac. No fresh ASR inference. |
| [#3708](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/3708) | Four catalog/reference/research presentation files preserve literal data and the accepted referenced-evidence codec. | Exacted5d214 run48351651763:173 source cases and16 actual native cases per locale,80 checks,14 UIA/MSAA stages,38 rows and3 real exports. Existing composed-source receipt also records173 cases. |
| [#3712](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/3712) | Four source/trust/book/portable dialogs retain EN/UK labels, real native label exposure and owned focus; the prior snapshot merge and pure Stop caller stay present. | Exact5b72011 run48359501049/job148501807044:221 source cases, all8 native groups PASS,34 cases/34 stages/113 rows/18 menu events per locale. All four qualified postimages equal receiver8fb. This is native UIA/MSAA access, not an NVDA speech claim. |

The machine-readable record gives original job/artifact IDs, known original digests, exact qualification commits and scopes. Existing owner receipts are adopted rather than rerun. The decoded exact final logs for3712,3713 and3698 were inspected; this review does not claim another download/rehash of those owner artifacts.

### The one composed catalog postimage

Thirteen of the fourteen receiver files equal their original qualified donor blobs exactly. `catalog/insights.py` retains the already-documented #3708 composition: replace the old snapshot decoder import with `decode_evidence_snapshot`, unpack `primary, _`, then pass `primary` into the existing `validate_span`. Its qualified formatter is unchanged. The new referenced-evidence decoder retains the older empty-reference path; the existing owner already qualified the composed five-suite173-case source. No additional implementation or gate is required for this carried delta.

## Existing Plan 7 evidence keeps its real identity

The accepted common native run remains [48356398720](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/48356398720) on **02e**, with EN job148490684059 and UK148490683490,1,405 checks per locale and the original source/input/observer identities. Its [durable common review](https://github.com/Oleksii-debug/AudioTacticalFPS/tree/2ae11a6b2e55f755f5e8d0374ed84affe991853a/carr-library/docs/acceptance/plan7-20261209/settings-native-02e), [current source review](https://github.com/Oleksii-debug/AudioTacticalFPS/blob/4cf4affe9c76698fc44481b56fc34ce19f80a07a/carr-library/docs/acceptance/plan7-20261209/common-candidate-carry/02e-source-primary-review.json), and [independent OCR primary review](https://github.com/Oleksii-debug/AudioTacticalFPS/blob/da8eb15a7a7b4faa9ee560d17df5797d2169674c/carr-library/docs/acceptance/plan7-20261209/provider-ocr-native-primary-02e/02e-ocr-primary-review.json) are preserved. They are not relabelled as a newly executed whole-head57b run.

No material composition gap was found in the fixed comparison. The separately owned canonical finite-jobs/history native successor remains a separate acceptance condition; this record does not prematurely mark all of Plan7 DONE. Historical failures retain their original outcomes. Installer delivery, paid/live-provider or model quality, physical keyboard use and human listening are outside this review.
