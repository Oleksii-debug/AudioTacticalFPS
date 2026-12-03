# Original d6f5 source failure and fixture correction

The original run 47226023070 / source job 144680427795 remains FAILURE.
All 217 methods ran: 214 passed and three new optimized-receipt fixtures raised
FileExistsError. Native job 144681583562 was skipped. Exact original primary and
API observations are in source-d6f5/. The uploaded original artifact was not
downloaded for this source review.

Only intentionally mutable, already-existing files under each test-owned temporary
root now use the fixture replacement helper. Initial fixture publication and the
production write_json function still use exclusive creation. All 16 new methods,
the original 201 companion methods, and all immutable native/model/request,
two-CPU and 600-second admission conditions remain unchanged.

This correction has not been parsed or executed locally. A source replay is
required before native qualification. No original failure is relabelled.
