# Composed checkpoint publication failure fixture

DONE for this narrow fixture scope. Code donor `d6a517d9acdbbd3adcd06fb447a4fbb5570f9108` changes only the mock signature in `tests/assistant/test_res06_durable_review_handoff.py`. It receives the three explicit keyword-only identities passed by the current checkpoint publisher. Production publication guards and all78 test assertions are unchanged. Reversing the signature reproduces the original entire AST and bytes.

The original targeted failure was reproduced on local composed source3afa (rootb5796e58f533ff1e7e0d3d47d4ce8e1ed5c7b09a): `TypeError` prevented the intended synthetic publication `OSError`. With only this fixture corrected, the existing strict runner `python -B scripts/ci_check.py --allow-loopback --jobs 1 tests/assistant/test_res06_durable_review_handoff.py` completed all20 cases with zero failures or skips. The other762 extracted source/helper/configuration files were byte-verified unchanged.

The public donor is based on mergedad61 because its original fixture blob00149ef5 is identical. Receive its single file into the current composition containing the newer recovery checkpoint API. This is a copying donor; the20-case result is explicitly for composed3afa plus this correction, not standalonead61 or a final Windows owner. The archived original logs, JUnit, exact patch, source receipt, corrected fixture and independent AST/byte comparison preserve the failure and successful scope.

The final-source author must include this complete20-case module in both existing numeric-loopback source and installed routes. No network permission, test selector, production source, workflow or active owner ref was changed by this correction.
