# Bounded System32 dependency observation

This source-only Windows receiver answers the unresolved edge question from the actual b5b ABI refusal. It does not load or rebuild the candidate DLL and does not change any producer acceptance rule.

It starts from the exact 1,363-byte PE observation retained from run 47125857571, SHA256 `25dac7cb78fd94bea266f55313116682708937e7978ac208b270015e92b34b79`. Only its 15 ordinary direct import basenames are used. The unchanged reviewed PE parser reads the actual System32 hosts. Normal System32-only loader resolution may be used for API-set aliases; the exact failed `ext-ms-win-security-chambers-l1-1-0.dll` name is never explicitly passed to the loader, and neither is any candidate or archive executable.

The probe stops at the first actual parent whose eager or delayed import table declares the failed name. The report retains the parent image metadata, bytes/hash, declaration kind, full visited prefix and unavailable resolutions. Every observed parent is parsed/hashed again before completion. The file/edge/deadline/report limits are 256/4096/90 seconds/4 MiB. Missing target or an integrity/resource failure produces nonzero exit. Other absent OS resolutions remain explicit observations, never application dependency admission.

Seven inert source contracts execute first. They distinguish eager from delayed declaration, forbid an explicit target request or candidate load, retain unavailable-edge errors, enforce bounds/cancellation and reject parent replacement or altered seed bytes. They do not execute any native module. All new execution is NOT_RUN at this frozen source checkpoint.

The actual observation identifies its own Windows version, CPython executable/version, source commit/tree and all helper hashes. It cannot retroactively establish the parent edge in the earlier failed process. No application build/install, model inference, private audio, runtime admission or listening result is involved.

Normal System32 loader resolution can internally attempt transitive eager imports. The report therefore records `explicit_target_load_attempted: false` and `native_loader_transitive_attempts: NOT_OBSERVED`; it does not claim to trace the loader's internal attempts.
