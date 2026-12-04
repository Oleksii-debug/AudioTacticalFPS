# Hy3 final HTTP admission — source review candidate

Parent: cd3fd31eb5bb8f2df1764082304d9d48b98a3bb3.
Product base: 75ffb29717a42551e1d248a17be595ac572446fc.
Execution: NOT_RUN. This checkpoint creates no ref or workflow execution.

The reviewed DirectTransport path checked the original 180-second absolute deadline and Stop after EOF, then retained the original response and closed both HTTP owners without a final admission check. A late observer or owner close could therefore return a successful exchange after the deadline or Stop.

The Hy3-only finalizer now checks the same active closure after original retention and after both response/connection closes. It preserves the first read, original-storage, or close failure and adds a later admission failure as a secondary note. A sole late admission failure refuses success. No deadline is reset or extended. Non-Hy3 provider behavior is unchanged.

The recorded body completeness describes the received entity: complete bytes remain complete originals even when final operation admission fails. Partial bytes and invalid UTF-8 remain exact. The caller must not resend the operation automatically.

The complete real-loopback module retains all12 prior test functions and22 cases with their exact method bodies. Two optional fixture callbacks expose the moment after each actual close; they change no application networking, routes, body caps or owner cleanup. Four new functions add17 cases: deadline and Stop during observer/response-close/connection-close, each under-budget positive boundary, first observer/close failure precedence, and first read failure with exact partial original bytes. Whole module:16 test functions,39 declared cases, all NOT_RUN.

The whole module must remain in the explicitly admitted existing loopback source child and product ci_check allowlist. No model, native process, external listener, credential, build or installation is used by these contracts. Full application source qualification remains pending final composition.
