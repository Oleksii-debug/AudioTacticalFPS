# Finite Hy3 runtime ownership contracts

Parent: 00c7e03a582e01502879ba12fe7be89a614b5f0a. Source-only, no execution claimed.

The complete new runtime module declares 15 test functions / 25 parametrized cases. It uses ordinary temporary files, actual ResourceBroker reservations, real CPython HTTPResponse/read1 over finite in-memory HTTP bytes, the actual CleanupOwner/Event API, and a finite ordinary Python child through the existing real Windows JobProcess or POSIX family owner. Its model/native/installed-application admission is explicitly inert. No model, network listener, audio device or native application is invoked by these contracts.

The original 1-second exchange and 600-second readiness clocks cover late data, EOF, response/connection close, Stop, final snapshot and final loaded-role admission. The tests preserve first errors and actual returned body bytes. The exact-length response naturally auto-closes. A premature Content-Length EOF leaves valid received JSON but cannot claim a complete response.

Primary source: CPython v3.11.9 Lib/http/client.py Git blob 91ee1b470cfd472c665584ef5e1595626a5af858, read1 lines651–669; v3.11.18 blob a0e3260a08eabfdf7d2bf1aea24c61174570ba4d has the same body at690–708. The actual implementation closes on premature EOF without clearing its remaining length or raising IncompleteRead. The owner now checks remaining declared length before claiming completion; caps/deadlines stay unchanged.

Fallback contracts cover original-before-publication, exact persisted readback, one outstanding create-only file, publication/removal failure and partial write plus later close failure. Adoption tests replace a closed log with identical bytes and a distinct file identity, both before and during readback, and require the replacement to remain untouched. The actual ordinary child keeps its small input/source readers and full configured cooperative lease alive until positive whole-family settlement, including a later cleanup interrupt. The fixed 9 GiB policy is only a declaration in these tests, never a physical allocation or host-capacity claim.

Actual state/service fault contracts remain the next module. All prior production/test originals are retained. No build, ref or native acceptance is inferred.
