# Retired native pin-category observation — 2026-12-05

**RETIRED. This is preserved failure evidence, not a source candidate or a native NVDA acceptance.**

Do **not** receive the retired implementation `366d8f868e67f19c87deb5f2b540505d4f04a6b2` or its probe `64e158be9e40cfb4e89309ea8907ad100d606f00` over the current form-factor route:

- selection source [`9f5cae30ddf932e63d12113d6e7d162ef62c4d4f`](https://github.com/Oleksii-debug/AudioTacticalFPS/commit/9f5cae30ddf932e63d12113d6e7d162ef62c4d4f);
- native probe [`758d21867c18e7dfd16884862187ff042feb7bd7`](https://github.com/Oleksii-debug/AudioTacticalFPS/commit/758d21867c18e7dfd16884862187ff042feb7bd7);
- cleanup follow-up [`8db9195378cc2f707d64ae175078e039a5d938fb`](https://github.com/Oleksii-debug/AudioTacticalFPS/commit/8db9195378cc2f707d64ae175078e039a5d938fb).

The existing form-factor route reached preparation PASS in [run 47512977218](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47512977218). Its reader and research native NVDA scenarios then failed and remain under the current flow author's triage. **That run is not a final native PASS.** This retirement record neither changes that result nor transfers acceptance between sources.

## Exact preserved run

- Source: `64e158be9e40cfb4e89309ea8907ad100d606f00`.
- Root tree: `1a8718d26a4a15fe6e887001d24962aee131308a`.
- Run: [47513799767, attempt 1](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47513799767), completed **FAILURE**.
- Job: [145654753167 — native-nvda-source](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47513799767/job/145654753167), completed **FAILURE**.
- Original artifact: `15929453021`, `res02-nvda-source-64e158be9e40cfb4e89309ea8907ad100d606f00-1`.
- Original ZIP: **63,204 bytes**, SHA-256 `7236b5d24149df6d92afb2b9cfcdfce47c8d2ae8d0270a95f84964859e5fff5b`.

[original-artifact.zip](original-artifact.zip) is the original downloaded Actions artifact without repacking. Its byte count and SHA-256 match GitHub's artifact metadata. All 33 members passed ZIP CRC validation. [receipt.json](receipt.json) records the exact metadata, original member hashes, source binding, observed rows and outcomes.

## What the real observation established

The original `nvda-render-endpoints.json` reports two observations of two active `eRender` endpoints, each with one connector, on the same owned adapter `ROOT\MEDIA\0000`. The connected adapter `IPart.GetSubType` values were:

| Observed native GUID | Windows SDK name |
|---|---|
| `dff21fe3-f70f-11d0-b917-00a0c9223196` | `KSNODETYPE_LINE_CONNECTOR` |
| `dff21ce1-f70f-11d0-b917-00a0c9223196` | `KSNODETYPE_SPEAKER` |

Names are defined by the [immutable Microsoft SDK header](https://github.com/microsoft/win32metadata/blob/d31cac6680cadbaf39045301128048baccec92d2/generation/WinSDK/RecompiledIdlHeaders/shared/ksmedia.h). Neither native value equals the experiment's required custom INF category `b961f7fd-8c2d-4378-9da3-5a3a89511b74` or its other admitted custom category ending `1b75`.

The assumed mapping from the INF's custom output identifiers to these connected adapter subtypes was therefore wrong for this actual driver observation. The unchanged guard refused selection with:

> InventoryError: An owned render endpoint has a missing or unknown native pin category.

This is not a missing-driver failure. The original signed-driver receipt records installation PASS, unchanged held inputs and cleanup PASS. The observer completed real MMDevice topology discovery but did not select an endpoint. Its `audio_capture` and `nvda` fields remain `NOT_RUN`; both subsequent NVDA scenario steps were skipped.

## Preserved outcome boundaries

| Scope | Recorded result |
|---|---|
| Original eight Python contract modules | **164 PASS**, zero failures, errors, skips, expected failures or unexpected successes |
| Actual PowerShell validator script with synthetic records | **31 PASS**, zero failures; native execution explicitly `NOT_RUN` |
| Signed audio installation and held inputs | **PASS** |
| Actual native topology observation | Executed; custom-category selection **FAIL** |
| Reader and research NVDA scenarios for this source | **NOT_RUN**; workflow steps skipped |
| Owned audio cleanup | **PASS** |
| Overall required workflow | **FAILURE** |
| Application build/install, owner wheel, final product, physical hearing and keyboard | **NOT_RUN / NOT_QUALIFIED** |

The portable contract results do not override the failed native mapping. No policy was loosened and no replacement source implementation is proposed by this archive.

This documentation commit has the failed probe as its sole parent and adds only this README, the receipt and the original ZIP. Preserve or cherry-pick only those three documentation files if needed elsewhere; do not merge the retired branch into the current product. No producer, consumer, source or owner activation is part of this preservation.
