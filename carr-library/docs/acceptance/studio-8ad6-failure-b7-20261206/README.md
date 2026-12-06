# Original 8ad6 Studio failure — diagnosis only

This packet preserves the ONE original artifact15966746260 from run47587810359/attempt1/job145889690774 on source8ad6aaa133e2c3659032ac4ddb28f17471a8119f. The job completed FAILURE at2026-12-06T02:52:56Z; step14 failed at02:52:50Z. The prepared retirement29a837a7 was never referenced/activated and no cancellation POST was sent. Actual successor Studio47598046632 started naturally on f8bb.

The original ZIP is390408 bytes, SHA256 d05183e73c3bcd64ba219848a5df27843e4bf0b05597321c0731d91f08c29e9b. All35members pass CRC and SHA256 checks. It includes the unmodified audio-source.xml and original collection/last-case markers; it contains no PCM or runtime payloads. Two prior decoded job-log requests returned transport errors and zero bytes; no complete job log is claimed. Exactly one artifact was captured.

The XML contains29485 unique testcase entries:29268 without adverse nodes,6failures and211skips. Its suite attribute declares29519tests. The34difference remains uninterpreted. All six failures are in the18-case duration-disclosure fixture; the other12cases in that module pass. Its unconfigured Mock translator returnsMock into string join/concatenation before existing disclosure assertions.

The complete fixture bytes match at8ad6 and f8bb (Git9d20f354ce4aecc366700ad7c771d607de035dd3). A separate current-source fixture correction is being qualified under PR2227 comment7450477926. This packet is neither qualification of that correction nor final owner/wheel/NVDA or user-product acceptance. Its commit ancestry is an evidence-storage choice, not the execution source.
