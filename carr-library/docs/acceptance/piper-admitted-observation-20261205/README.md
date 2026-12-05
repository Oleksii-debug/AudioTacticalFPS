# Piper admitted-synthesis observation correction

Code donor: `ad1f4b6afc9219d686e6974821a1b3609c811f9f`, sole parent `fd94a0d98d417f5b1a9a64748ac0b802b9e7ae3f`, root `2edd0f8239c15441ea405c8b3b9debadc4cbe94d`. This docs-only child does not change code, controls or active owner refs.

The observed registry originally delegated `synthesize_admitted` to its inner registry through `__getattr__`; real synthesis succeeded but bypassed call recording. The baseline uses the actual resource dispatcher and original regional-language fixture: 2 actual calls and 0 observations, versus 2/2 for the ordinary control. The corrected helper explicitly observes the admitted route with the identical resource lease and settings; observations are appended only after success and PCM hashing. No voice/language/order assertion was weakened.

All 17 original fixture/function ASTs and 94 original test cases are retained. Four added parametrized cases cover legacy/admitted successful calls and primary interruption propagation without retry or a success record. The original failing direct-route case was reproduced on composed `fc9ca82f1733c121b1fb54add13e3d4f5348794d`; its baseline and first complete 98-case corrected run remain separate from the exact published donor run.

After Git readback, the complete module on exact published ad1 passed 98 cases, with zero failures or skips. This is portable qualification and does not establish a native Windows/model/listening or whole-product outcome. Published-head receipt and original full stdout are authoritative for that source. Independent source review is retained alongside the patch and microprobe.

The archive contains original evidence files and an embedded manifest. Each original member is hashed in the standalone manifest. Existing final-source authors should receive only the two code donor files and recollect containing inventories for the four added cases.
