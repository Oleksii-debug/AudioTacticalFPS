# Actual original-render evidence recovered by 8d

Collector run47195651275/job144572889226 at exact8d1371e completed successfully. Its ten stdlib contracts passed with zero failures/skips. The full collector primary is 153704 UTF-8 bytes, SHA-256 e071e325b6ecbab81c7156017d70871bd96d4425de1be3306d7284b63f2260ac. The original4a58 native run remains FAIL; this result qualifies retrieval only.

## Exact original files

Ten complete original members were reconstructed from the printed base64 frames, preserving every byte, and independently rehashed against each frame and the admitted archive member receipt. The two profiles are510 and597bytes; the complete nvda.log is2820bytes. Empty removal stderr remains a real zero-byte file. The original1,491,603-byte ZIP and complete report remain in original artifact15766782387 and the new collector artifact15772855099. Whole-archive authentication, every-member CRC and source/run/attempt/job checks were completed by the collector before/after.

## Concrete observations

- Both profiles select exactly the same literal eRender endpoint. All existing settings remain in the after file. The after file adds schemaVersion25 and braille.auto.excludedDisplays=dotPad, changes indentation, and removes optional quotes around the same endpoint. This explains the byte-difference guard; a configuration migration cause still requires its pinned NVDA source to be checked.
- The complete log records NVDA2026.3.2 initialized and exited cleanly, with eSpeak NG1.52.0 loaded. It includes the warning Invalid voice:None. There is no fatal startup/audio traceback in this small log. This observation is not proof of the cause of silence.
- All six render observations use the same selected endpoint and owned NVDA PID5076. During the window, the exact matching session becomes ACTIVE, stays unmuted at master volume1, and reports nonzero peaks including0.336771 and0.265051. Endpoint peaks are also nonzero. The native loopback capture still reports206400frames/1651200audio bytes,430packets,0nonzero samples,0SILENT-flag packets and one discontinuity. Its mix format is48kHz/stereo/32-bit float. Both facts are retained; meter activity is not substituted for captured acoustic evidence.
- The queued nonce row is a focused-edit announcement with FocusLossCancellableSpeechCommand. Its timestamp falls inside the retained render interval. It does not establish that the requested keyboard gesture caused that utterance.
- All14 complete keyed property differences are added properties on the eCapture endpoint. Existing property values, selected endpoint/adapter/connector fields and the render-side keys do not differ in that keyed comparison. Many added blobs have WAVEFORMAT-shaped bytes; no undocumented property name or mechanism is asserted here.
- Fresh pnputil stdout says ROOT\\MEDIA\\0000 was removed successfully. The exact original command exits0 and its process-family receipt isSETTLED. This differs from older attempts' removal outcomes.
- Cleanup correctly remainsFAIL: no published INF, software key or native driver row remains, but the service key still exists, with Start4 and DeleteFlag1. No extra deletion or cleanup PASS is inferred.

The JSONL files retain the original JSON strings printed by the collector; the full original primary retains their exact log framing. The raw member files were created from base64 without text normalization. The parsed reconstruction index is derived evidence, labelled accordingly. Full packet-by-packet observations were not printed by this collector and remain in the authenticated report; the packet counts and format above come from its original capture summary. No new NVDA, driver, privacy, routing or audio operation was performed for this evidence.
