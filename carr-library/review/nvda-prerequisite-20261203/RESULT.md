# Actual prerequisite result

Exact tested source: `d14281b508b712acf0e621356cc5bca69d55bdc5`.
GitHub run `47023443684`, job `143970526478`: **FAILURE**.

The 24 receipt contract tests and actual installed WDK DevCon qualification passed. Ordinary Windows Authenticode verification rejected the pinned Scream.sys with `UnknownError`, signer Tom Kistner, before any device installation. Device IDs remained empty, the copied DevCon was not invoked to install a driver, portable NVDA was not prepared or launched, and owned cleanup passed. No application was built or installed.

The original GitHub artifact ZIP is retained byte-for-byte alongside the complete recovered job log and independently checked ZIP member receipt. Its SHA-256 is `dc1e577ba85020fa1b25ebbf92594ec25dbe407a90899b1a94a210c3204c5dc2`; all eight members passed CRC verification. The full log SHA-256 is `ccd11987325517e2430597326f03afcc064345551bdd7d0ce16488e5f5f1908c`.

This is failed prerequisite evidence, not native NVDA acceptance. The embedded-signature failure does not by itself establish the separate kernel catalog verdict; subsequent read-only diagnosis must retain that distinction. No signing policy, trust store, system clock, or Secure Boot setting was changed.
