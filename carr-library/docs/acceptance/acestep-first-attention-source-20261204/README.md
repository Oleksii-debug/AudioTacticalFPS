# ACE first-cross-attention source boundary evidence

Both jobs in [run 47259112758](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47259112758) completed successfully on 2026-12-04 UTC. Each ran all six standard-library boundary contracts, with zero failures, errors, skips, expected failures or unexpected successes.

| Scope | Exact identity |
| --- | --- |
| Reviewed observer and tests | `65a42f93e298e56a7a98c8dabe59928b520e543f` |
| Source tree | `e7967c45fb283f37e3ccdf4a7d3a157ca8247eb4` |
| Source-only workflow | `2a9d7a85d00dc4b9d5fc76e7f786349b19b03073` |
| Windows 3.11.9 job | `144793868985` |
| Linux 3.11.18 job | `144793869328` |

The six contracts exercise exact callable source binding, allocation geometry limits before tensor copying, descriptive FLOAT32 statistics, delegation of unselected attention calls, original attention/decoder/cancellation exceptions and restoration, and the stop before a second decoder forward. The real CPU attention fixtures are separate and **were not run** by these jobs.

The observer source is prepared for one narrowly selected first-layer cross-attention operation. It compares the original eager implementation with the original SDPA output on the same actual inputs, preserves the original result, records the original residual and first Euler boundary, and stops before a second decoder invocation. This is a source-reviewed diagnostic design; this evidence contains **no model attention result**.

Each platform directory preserves the three complete original files emitted inline by its job. Their byte lengths and SHA256 digests were independently recomputed from the raw content, including the Windows CRLF contract log. `acceptance.json` lists all six identities. No decoded log is presented as an original archive.

The earlier six-module native RoPE audit is separately retained at `13a937a805ebf5b26eb28812fef6c592061c0c65`. It is not repeated or transferred into an attention result. The prior near-silent ACE outputs remain unresolved; this source result is not musical-quality acceptance.

**Hold:** no first-attention native runner or workflow was authored or launched. Further ACE native work is held while the canonical product's separate neural-music implementation is reconciled. No weights, inference, waveform, learned-state repair, gain change or product admission belongs to this checkpoint.
