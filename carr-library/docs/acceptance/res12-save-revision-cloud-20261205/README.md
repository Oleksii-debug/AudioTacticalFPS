# RES-12 Save All revision-epoch receiver evidence

The product candidate is PR #2450 at `6d9fed6bbd476954ad89005a468f49f5b01c5596`. This separate evidence branch does not alter its source or workflow and does not request another integration.

`local-observation.json` preserves the previously inspected local result: 16 complete UI modules / 323 PASS / 0 FAIL or SKIP, with the original log checksum and exact candidate/donor identities. The working host reset before the raw local log could be published; the JSON is explicitly an observation record, not a reconstructed raw log. Earlier environment-admission failures are recorded without being converted into product failures.

The exact composed hosted workflow is https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47567731724. Linux and Windows results, including actual native EN/UK reports, remain pending until their primary logs are inspected. Older donor/native results are not transferred to this head.

## Exact composed head local qualification — DONE

After the host reset, a fresh sparse checkout of exact `6d9fed6bbd476954ad89005a468f49f5b01c5596` ran the same existing strict 16-module UI selector in a dependency-only Python 3.12.16 environment. Result: **323 PASS, 0 FAIL/ERROR/SKIP**. The full candidate tree was `83190afc03d0da103b31112b1f276243df88fff5`; tracked source/test/scripts remained unchanged.

`linux-6d9fed6-original.log` is the actual complete runner output captured from this execution, SHA256 `d78de51673f9ed2620435e40313b028a7c2c0899d3a58c36831cbc3780e7cfeb`. `linux-6d9fed6-receipt.json` records per-module counts, dependencies and exact source/test blobs. The existing runner owns and removes its temporary JUnit files; its strict parsed verdicts are preserved in the original log, and no XML was reconstructed.

This new original log qualifies the composed source selector itself and is separate from the earlier lost-log observation. Native Windows, installed-application, NVDA and full hosted source gate acceptance remain pending/NOT_RUN as recorded. No product file or diagnostic harness was changed for this rerun.
