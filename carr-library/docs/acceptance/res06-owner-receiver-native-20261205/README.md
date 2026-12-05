# DONE — native source qualification for PR #2445

Qualified source: `a27534eb1b2bebc0baa0dc770a51d409c85e35e5`; exact root tree `22db31fe637ca4dcfbc082cd940675efe7701c7f`.
Product integration: `f4121eebaa4e475dc334e899599ab00851f17ba4`.
Original [run47567271128](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47567271128), attempt1, completed SUCCESS.

| Original job | Runtime | Complete modules | Unique results |
| --- | --- | --- | --- |
| Windows145821766225 | CPython3.11.9 / pytest9.0.2 | 29 | 540 PASS /0 FAIL /0 SKIP |
| Linux145821766052 | CPython3.11.18 / pytest9.0.2 | 29 | 550 PASS /0 FAIL /0 SKIP |

Every strict module receipt reports pytest exit0. Original node IDs and per-module totals agree. Both platforms execute exactly532 shared cases across28 whole modules:512 offline cases plus20 numeric-loopback handoff cases. Linux adds all18 cases in `test_res12_audio_snapshot_reads.py`; Windows adds all8 cases in `test_res12_cache_final_digest.py`. The10-case difference is verified from the original node-ID sets and module receipts.

The complete Windows cache module passes the native retained-reader write exclusion and release test, unchanged-hit reuse, and all six WAV/companion/receipt mutation cases at after-read and Stop-callback boundaries. No native case is skipped.

## Original retained evidence

- `windows-original.zip`: exact artifact15953323613,14466bytes,SHA256 `81a48a204d507d7d6980e00d5b37e399e07844456cdfb85f7561b877e3bccd8e`.
- `linux-original.zip`: exact artifact15953392739,14395bytes,SHA256 `6cc8a76a8de37aa7b6f3e67b51030711e4f0a12b6f147cbeff2666429ebf5cdb`.
- `native-source-receipt.json`: independently parsed original archive member identities, all58 platform module receipts, node-ID set hashes and the exact18/8 platform-only IDs.

ZIP bytes are preserved without repacking. Both contain original test output, dependency versions, tested commit and tested tree. The full job logs were also independently read before the artifact cross-check. This evidence-only branch changes no production, tests or workflow and opens no PR.

These results overlap the earlier local192 execution and each other; they are not added into a larger unique-test claim. Installed owner, real model inference, physical NVDA interaction and final release acceptance remain separate. Retaining this packet runs no additional tests, build, installation or workflow dispatch.
