# Shared receiver policy: actual Windows parsers

The exact reviewed 40,342-byte policy (Git blob `6701c5113eeb1f4642e9a5a9300d6b093a4d2775`) parsed successfully with actual Windows PowerShell 5.1.20348.5773 and PowerShell 7.6.10 in run 47280711633, job 144865340764. Both reported zero syntax errors and the fixed required policy functions. Checkout and policy bytes remained unchanged.

`original-job.log` retains the complete original job log. `acceptance.json` identifies that raw log and the two complete JSON observations recovered from it. The policy body was never executed; this is parser compatibility evidence only. No firewall rule, model, installer, received-core operation or native qualification ran.
