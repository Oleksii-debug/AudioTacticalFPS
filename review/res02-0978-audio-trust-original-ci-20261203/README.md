# Original 0978 audio signature inspection

The original read-only job completed its eight source contracts and all 157 planned ordinary kernel-policy invocations. The workflow succeeded as an inspection; every kernel invocation returned exit 1. This does not establish an admitted driver or a successful native audio path.

`full-job.log` preserves the original decoded job log exactly as returned by GitHub. `stdout-observations.txt` preserves each compact inventory, Authenticode, kernel-result and completion line with only the GitHub timestamp prefix and CRLF removed. There are 1 inventory, 22 Authenticode, 157 kernel-result and 1 completion records.

The original artifact is GitHub artifact 15705446775 for run 47059074299/job 144089700381. Its metadata digest and length are recorded in `result.json`; the ZIP was returned as a downloadable file reference, but local ZIP hash/CRC validation and its detailed SignTool member logs had not been read when this checkpoint was frozen. The reason for the negative kernel results therefore remains unclassified here. In particular, a valid Authenticode result for the Pack46 Win10 catalogue does not substitute for a successful kernel-policy result.

No driver, application, or NVDA was installed or run by this inspection. Existing original failed receipts remain separate. This commit contains evidence only and changes no qualification or product source.
