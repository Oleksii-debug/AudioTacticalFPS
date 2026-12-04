# Hy-MT3 package and owned-runtime source checks

The exact source candidate `ff015675ea3d52b1f4291b9b1f4d8ca53ca5065d` passed all six complete source suites on ordinary GitHub-hosted Windows 2022 / CPython 3.11.9 and Ubuntu 24.04 / CPython 3.11.18. The fixed workflow was `c83442d38fe0918c632b98b6cac842e1409e5232`, run `47253046599`.

Each host completed 369 cases: Hy-MT3 package 93, Hy-MT3 owner 66, shared host 52, original Qwen package 75, original planner owner 52, and complete Windows bundle 31. Each suite reported zero failures, zero skips, and process exit zero under the original owned offline test policy. These tests use real bounded files and harmless owned processes with explicitly synthetic native responses.

The eight files in `windows/` and `linux/` are the complete original inline receipts, preserved without newline rewriting. Their original lengths and SHA-256 values are listed in `record.json` and were independently rechecked after retrieval.

No model was acquired or executed. The assembled native companion, installed translation UI, linguistic accuracy and model admission were not qualified by this source run. `QUALIFIED_MANIFESTS` remains empty. The separate 64-sentence Hy-MT3 investigation and its material translation failures remain separate evidence.
