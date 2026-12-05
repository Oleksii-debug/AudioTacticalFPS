# Loudness fixture UTF-8 correction

PR #2505 changes one keyword in one existing test fixture. It does not alter production decoding, report parsing, case IDs, assertions, selectors, counts, owner activation or workflow gates.

Baseline output is actual Linux FFmpeg7.1.5 stderr for the fixture's Ukrainian filename. Strict CP1252 decoder emulation fails on byte0x81 at offset134; strict UTF-8 plus the unchanged production parser succeeds. This is not a native Windows execution claim.

The corrected complete existing module was run once through unchanged scripts/ci_check.py on Linux Python3.12.16/pytest9.0.2 with actual FFmpeg:42 distinct PASS,0FAIL,0SKIP,exit0. Raw stdout/stderr and the complete original qualification log are retained byte-for-byte; see file-manifest.json. No additional execution was performed for retention.
