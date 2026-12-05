# RES-12 Save All revision-epoch receiver evidence

The product candidate is PR #2450 at `6d9fed6bbd476954ad89005a468f49f5b01c5596`. This separate evidence branch does not alter its source or workflow and does not request another integration.

`local-observation.json` preserves the previously inspected local result: 16 complete UI modules / 323 PASS / 0 FAIL or SKIP, with the original log checksum and exact candidate/donor identities. The working host reset before the raw local log could be published; the JSON is explicitly an observation record, not a reconstructed raw log. Earlier environment-admission failures are recorded without being converted into product failures.

The exact composed hosted workflow is https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47567731724. Linux and Windows results, including actual native EN/UK reports, remain pending until their primary logs are inspected. Older donor/native results are not transferred to this head.
