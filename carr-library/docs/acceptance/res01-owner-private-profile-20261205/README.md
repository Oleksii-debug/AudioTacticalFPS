# OmniVoice private-profile receiving evidence

[Receiver PR #2468](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/2468) received the accepted private-profile publication guard on the final owner source. [Root and peer review accepted the exact receiver](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/2468#issuecomment-7445473719); the final owner received it in [merge d01f84ea](https://github.com/Oleksii-debug/AudioTacticalFPS/commit/d01f84eacbb83eee3b8f81373c1aa343b4a7e4b9).

- Tested owner base: `d4b0ce997be7401e8e9bbc2990034f7d02950ec4`.
- Accepted original donor: `c85ea6cc9c03104ec6f0bb0686c697a7b543a27e`.
- Reviewed receiving commit: `43ac2c9b3a79415b8c32d6e5bc1b7e2068bd8b60`, tree `04491aa5420b8afe6cc0b44548135166f885228a`.
- Original owner reproduction with the 22 accepted donor cases: OmniVoice **42 PASS / 20 FAIL**, unchanged dialog **135 PASS**. Its original failure log is retained separately.
- Corrected actual Linux / CPython 3.12.16 result: **276 PASS / 0 FAIL / 0 SKIP** across five complete existing modules, unchanged strict runner, exit 0.
- Existing focused cohort: original 3441 IDs + separately reviewed 103 reader additions + actual 22 OmniVoice additions = **3566** IDs in the same 69 modules; expected Windows **3560 PASS + 6 existing skips**. This inventory derivation is not a full focused execution.
- Native/installed acceptance of the receiving composition remains with the existing final successor. This evidence commit adds only the original five proof files and this README.

## Original files

The five files below are byte-for-byte copies of the files independently read during acceptance. Their local timestamps and paths are incidental; their content is identified by SHA256.

| File | Bytes | SHA256 |
| --- | ---: | --- |
| [owner-before.log](owner-before.log) | 115304 | `9c49a416a0291398b4c246dd14814182fb6d365848e64b80c7aa340d42b8111c` |
| [received-after.log](received-after.log) | 44697 | `d61aa59875388e0b0091b378b8f61b41a1c01bbb5188fb97e699d26c26652396` |
| [receiving-review.json](receiving-review.json) | 6045 | `9d4aba612e4eb4996b4791745fb8089ff56ae460d10ad5a81c63a7b5852a1752` |
| [receiver.diff](receiver.diff) | 10089 | `7e8d625fa52da43727d6c9f00e7b4fff4d7fa91790f79a1cb6f408731c697071` |
| [added-nodeids.json](added-nodeids.json) | 2603 | `1a17f5cd6ee52f42c1c4b6a4c5ff8926013b46b21d17215a119b744728136355` |

`receiving-review.json` records the three exact passing postimages, original failure result, corrected module counts, retained and added case identities, and scoped limitations. `receiver.diff` is the exact three-file source correction. `added-nodeids.json` preserves the 22 exact additions for the existing final-owner cohort composer.
