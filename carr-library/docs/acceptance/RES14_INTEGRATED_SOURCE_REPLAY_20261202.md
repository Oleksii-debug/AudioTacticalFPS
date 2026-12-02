# RES-14 — integrated source-only trust replay (2026-12-02)

Base `3dd9cac7fa71c9376a808b0d550ffc17cd14363a`. The NumPy notice receiver has been merged as `2b9a1186620b9dd31e9effceb6c652cf39106feb`; its exact candidate `f048edfbd0567b628694ab5dd94b6b8b1c822095` passed 1289 tests per OS and actual wheel admission (run 46974432438). The five accepted files are identical in the squash merge. Both dependency locks and the core SBOM were unchanged.

This documentation-only branch activates the existing `res14-source-trust.yml` source-only workflow against the current composed implementation. Test evidence is bound to the workflow's recorded exact checkout. No final application build or installation, production signing, private content or account-authorized calls. The new integrated trust, provider, offline recovery and native Credential Manager results are NOT_RUN until the actual jobs complete; do not inherit them from the prior focused license suite.
