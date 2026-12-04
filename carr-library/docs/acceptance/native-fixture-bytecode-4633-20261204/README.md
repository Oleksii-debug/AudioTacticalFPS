# Native fixture bytecode observation — original 4633 source

The complete four-arm observation is retained here as **37 original files**, each independently checked against its original announced byte length and SHA-256. The native observation was run once successfully at [47264965966 / 144813235976](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47264965966/job/144813235976). Later jobs only read that completed public log.

## Observed result

| Original runtime copy | Fixture environment | Changed runtime files | Base64 cache rewritten | Owned families settled |
| --- | --- | ---: | --- | --- |
| Pristine f317 extraction | Original, no bytecode flag | 30 | Yes | Yes |
| Pristine f317 extraction | Fixture-only PYTHONDONTWRITEBYTECODE=1 | 0 | No | Yes |
| Authored stale base64 header | Original, no bytecode flag | 30 | Yes | Yes |
| Authored stale base64 header | Fixture-only PYTHONDONTWRITEBYTECODE=1 | 0 | No | Yes |

Every arm starts from the exact public CPython 3.11.18 archive, SHA-256 `f31751f4a8483f5ac7cd77ad83f8dfb80d9f2a7245bff1585e27516c777fb46f`, and inventories all **4,019 runtime files** before and after. All changes in the original-environment arms are Python cache files; source bytes remain exact. Both treatment arms preserve the complete runtime inventory byte for byte.

The pristine archive's base64.pyc header contains timestamp **1792957289**, while the actual extracted base64.py timestamp is **1704067200**. The unchanged copied-Python native fixture imports base64 without inheriting its parent's `-B` process flag, and rewrites that stale cache. The fixture environment flag is observed inside the real native child and prevents the write. The authored stale-header controls show the same opposing outcomes independently. Two original JobProcess launches per arm and the actual native child are observed, with normal family settlement required.

## Scope

The reproduced mechanism is confirmed. **The unique cause of the historical 4633 full-build failure remains NOT_ESTABLISHED**, because its original cache header was not retained. This evidence does not replace the canonical full installed suite or its final immutable bundle check.

The proposed canonical correction is [70de325723ba2360b8824f2c575379cf3ccf1dec](https://github.com/Oleksii-debug/AudioTacticalFPS/commit/70de325723ba2360b8824f2c575379cf3ccf1dec): one fixture environment assignment after the existing PYTHONHOME assignment. It does not change the 36-case population, native argv, production verification, or selector plan. Its separate full-candidate result is not inferred here.

## Complete raw records and recovery

- `originals/` contains all 37 original native records, including full before/after inventories, source/cache metadata, test and process observations, controls, empty raw stdout/stderr, authority and summary.
- `recovery/` contains the four original reader attestations and the exact observed log-envelope spans.
- `failures/` retains the original emitter failure and both earlier failed reader attempts without replacing their outcomes.
- `index.json` binds every retained file to its Git blob, byte length and SHA-256, and records the independently checked relationships.

The original completed log is **10,190,654 bytes**, SHA-256 `6f467f14ed2087532f9f6d6111e22543a3380a00b28422c6885c59062b904f4b`. Four independent GET-only reads agree on that identity. Recovery run [47269269795](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47269269795) succeeded for all four fixed output partitions.

The transport issue was observed directly: four internal log lines begin with a UTF-8 BOM followed by the ordinary timestamp. Each adds **32 bytes** if interpreted as record content. Recovery removes only that exact physical-line envelope, retains its original hexadecimal span, and still requires the original size and SHA-256 for every record. The relay logs exhibited the same envelope and were independently checked using the same bounded rule. No JSON reserialization, content substitution, guessed deletion, or native rerun was used to recover these original bytes.
