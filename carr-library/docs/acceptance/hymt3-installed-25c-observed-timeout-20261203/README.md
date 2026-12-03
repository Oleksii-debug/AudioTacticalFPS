# Installed Hy-MT3 long-request timeout: observed original failure

This is the actual observation-only successor of the preserved c60 failure. Run47201363422/job144593595679 at control25c32cbfd9a6b6ef83a300e33f82fbd382af3b70 remains **FAIL**. The application is unchanged fed8a0a6d1074e0bfd00c6337207b84e56a6281c/tree64175542e89a12a4077466d1680ee9d89379514a.

The exact artifact15773599192 is1,209,018bytes, SHA2560a246402a3b6cbf1ebf9bb4e93050cc02fb4f8a2f15b0a9a8411fc07671af3be. All69 original text members, CRCs, UTF-8 bytes, full producer retention rows and observer-index hashes were verified before readback. They are preserved under original-artifact/. The decoded native stderr is also retained separately and matches the original observer's17,326-byte SHA25698d4972e4f6b07bd6f850df82f34bf7348fc52aabfa91e731e6bb7f0091c4b74; it is untruncated.

## Observed cause

The first three actual English-to-Ukrainian POSTs sent13,58 and82 source characters and completed in13.609,32.031 and37.641seconds. The fourth sent4,498 source characters. Its unchanged native completion request had932 prompt tokens. The application total deadline expired after600.015seconds, and the native socket expired after600.0seconds while awaiting response headers.

At that moment the exact native child PID4740 was still alive with no prior owner failure. Native output proves active computation: prompt processing reached896 tokens in154seconds (5.82tokens/s); generation continued to572 tokens at about1.30tokens/s before the deadline. No crash, malformed response or schema refusal was observed. The original two-CPU/12GiB resource limits and600-second deadline remained in force.

The native child then settled; the retained owner reports closed=true and family_quiescent=true. Full product source, installed bundle and all five original inputs remained unchanged. Normal and always firewall cleanup retained their original reports. The overall installed ordinary flow did not complete; neither full two-direction exports nor a new linguistic-quality result is claimed.

## Corrective scope

Root accepted a bounded application fix: newly created jobs for the exact Hy-MT3 profile will use a fixed512UTF-8-byte policy under a new persisted schema, while historical schema4 and other provider policies remain unchanged. Native implementation and targeted source acceptance are separate from this original failure proof. The original long document and every export assertion must remain, and a corrected actual full ordinary run remains required.

The call-through observer changed no input, native request, returned response, retry policy or deadline. It supplied the previously missing causal evidence. Raw requests, completions for the first three short calls, the failing request, exact native traceback, event sequence and full native stderr are retained here.
