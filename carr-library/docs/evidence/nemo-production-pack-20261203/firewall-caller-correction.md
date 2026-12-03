# Production pack receiver firewall-name correction

Original control b010ac05c2c684739f9bfdd0343d853db8345a47, run 47190216078, completed all 85 product source cases on Linux and all 85 on Windows without failures or skips. The Windows owned native worker then refused its generated firewall rule name before the raw AMI and product adapter cases. The actual production preparation record and both original primary logs are preserved in evidence commit 284155343b991aaf3522de973e265864e1c7eb14 under `actual-b010/`.

The caller-only correction c15fb3837bfee81e34f23955bf7a97475bcec394 changes the generated prefix from `RES07-Native-Pack-` to the unchanged public helper's admitted `RES07-Native-`. The same random UUID suffix and exact create/observe/remove ownership are retained. The product ed90d8f11af6d85699eb199df44fd66e9212ff8a, all production preparation/adapter inputs and every guard are unchanged.

Both existing jobs now run the complete three-case receiver module, with exact count, zero failure/error/skip and a preserved primary JSON verdict, before the unchanged three complete product modules (85 cases). The new fixture calls the actual worker and actual public firewall-name parser with inert process/assets. It verifies old-name refusal before process creation, the same owned rule throughout creation/observation/removal, and the original failure surviving a cleanup error. No new job, dependency, timeout, native parameter, trigger, application build or installation is added.

This successor's source and native results are NOT_RUN until its own execution. The original b010 native failure remains a failure; no result is relabelled.
