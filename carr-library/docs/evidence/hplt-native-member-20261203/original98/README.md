# Original Windows HPLT readiness refusal

Exact run 47122865594 / job 144311216850 at control 98eeb830d3d2e2ca37675fb44221c05d747d31e1 completed the full 28 source and six controller contracts, then refused the server before translation. The full unmodified job log and literal JSON observation are retained here. Only the PID predicate was false: leader 6584, observed worker 7884. The other handshake predicates passed.

This is failure evidence. The JSON does not prove that the worker belongs to the retained native job. The later 8138 source candidate performs that separate native observation; it has no execution verdict here. No model quality or translation acceptance is claimed.
