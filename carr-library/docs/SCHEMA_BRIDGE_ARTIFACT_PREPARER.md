# Exact native bridge artifact preparation

This source connects the already reviewed A0→A5→B6 receiver to the real existing
wheel, launcher, bundle, setup and update-target builders. It is a reviewable
preparation command; **no build, host installation, setup execution or native
update has been run for this candidate**. It adds no workflow or branch trigger.

## Inputs and authority

`scripts/prepare_schema_bridge_native_artifacts.py build` requires one
literal JSON input and its independently retained SHA256. The exact fields are:

| Field | Meaning |
| --- | --- |
| `schema` | `carr-schema-bridge-preparation-input/1` |
| `authority` | `ISOLATED_SYNTHETIC_TEST_ONLY` |
| `repositories` | Disjoint, plain absolute checkouts for exact A0, A5 and B6 from the companion native contract. |
| `qualification` | The two original A49/846 source reports and all seven original B phase reports for each OS. |

Missing, rebound, skipped or incomplete source proofs refuse before any
external command or acquisition. The exact clean Git commit/full tree/source
identity, each role's committed wheel oracle, and the three immutable public
tool locks are then checked with read-only Git commands. This is a read-only
source observation, never package or publisher authority.

A0 is a genuine source baseline, not a claimed signed release. A5 remains
genuine canonical schema5. B is presently the explicit457 source candidate
bound to source controlb8ea; newer canonical changes require a deliberate
later source/proof rebind. The current B platform results are pending.

## Fixed public dependencies

The same product CPython archive is used for all three bundles and both A
operator hosts. Its SHA256 is
`f31751f4a8483f5ac7cd77ad83f8dfb80d9f2a7245bff1585e27516c777fb46f`.
The source lock is `packaging/windows-python.json`, blob
`3945fc762a831fcf59c66a5f8afe88f7fef6c97a`. The original archive is
retained, not replaced by an arbitrary generated inventory.

The existing native-launcher lock fixes Zig 0.14.1 and its complete archive
hash/size. The existing Inno 6.7.4 preparation script fixes the public installer
hash/size and requires its ordinary Valid Pyrsys B.V. signature. It installs
only that third-party tool under this new owned output. It does not execute
any Resonance setup.

Third-party wheel acquisition uses only each exact role's committed
`windows-cp311.lock` and the unchanged `trusted-client.lock`, with
`--require-hashes --only-binary=:all: --no-deps`. The independent host
also needs packaging 26.4 for the real source-wheel oracle; its single exact
wheel hash is copied from the unchanged universal test lock
`e3f6eda5976e867abe7267c04e0b867b1fd16f7a`. No model, OCR, audio engine
or dependency version is inferred. The separate uninstalled Windows x64
controller must use CPython 3.11.18, `-I -B -X utf8`, the existing
trusted-client/native-lock closure, and the exact already declared
setuptools 84.2.1, wheel 0.48.0 and packaging 26.4 build tools.

## Actual fixed sequence when separately authorized

1. Acquire and retain the fixed public Python and Zig archives, verify bounded
   ordinary extraction, run the existing signed Inno tool preparation, and
   observe the actual base interpreter. Derive the expected complete Python
   tree from its authenticated tar bytes.
2. For each exact A0, A5, B6 role, archive only the committed wheel source into
   a fresh copy outside Git. Build exactly one wheel with no resolver or build
   isolation. Run that role's actual committed `source_wheel` oracle
   against the original checkout. Preserve its complete six-field A or
   seven-field B receipt, including B's full repository tree.
3. Acquire the exact locked wheelhouses. Run the existing pinned native launcher
   builder and its actual synthetic launcher probe, then the unchanged bundle,
   Inno setup and A5/B6 managed-target builders. Retain their original receipts,
   bytes, command lines, logs, native process IDs and outcomes. The produced
   setup is compiled but **never launched** in this phase.
4. Create two fresh external A operator venvs with the pinned base's normal
   `venv --without-pip` command. Install their exact locked third-party
   wheels and already verified application wheel offline into those hosts;
   run pip's actual dependency check. The real host process observes its own
   package origins, distribution, complete payload, stub, cfg and base.
   These are isolated operator hosts, not a managed application installation.
5. Independently repeat the complete role wheel/source/helper admission and
   all original source proof checks. Require every prior phase, real positive
   PID, zero preparation exit, settled owned family, intact base-runtime
   observation and no cleanup error. Only then write `native-input.json`.

The normal native `Owner` is reused for every preparer child.
Before and after each child, the authenticated base tree and every prepared
cfg/stub are checked; completed hosts additionally retain exact application
payload/receipt checks. The actual family settles before owned logs or input
scopes release. A primary command, copy, read or write failure stays primary
when cleanup/evidence also fails. Partial artifacts and original logs remain
under the owned output for diagnosis and cannot be marked prepared.

## Command and retained output

The build entry requires all arguments below and a new disjoint output with at
least 16 GiB free runner disk. The whole phase has a finite 600–9000 s bound and a
retained 2 GiB reserve. This example documents the interface; it is not a record
of execution:

```text
python -I -B -X utf8 carr-library/scripts/prepare_schema_bridge_native_artifacts.py build
  --input C:/qualification/preparation-input.json
  --input-sha256 <exact input SHA256>
  --control-commit <full checked preparer commit>
  --output C:/qualification/new-bridge-artifacts
  --timeout 7200
  --allow-application-build-and-host-preparation
```

The output keeps `archives/`, `tools/`, exact committed
`sources/`, separate role `artifacts/`, two `hosts/`,
literal original `proofs/`, per-phase `receipts/` and
complete owned-command `logs/`. Final `preparation.json`
records `ARTIFACTS_PREPARED` only after every fixed boundary; it explicitly
records managed installation, DB access and native update as NOT_RUN.
Successful preparation supplies the separately invoked native receiver's
schema3 input and exact digest. It supplies no production signer, released-A0
provenance, Authenticode or NVDA claim.

## Source-only regression scope

`tests/schema_transition/test_native_bridge_artifacts.py` contains
15 portable methods. They exercise real bounded inert ZIP/tar extraction,
changed archive rejection, a real file larger than the package-only 16 MiB bound,
download/read/close and owner/evidence error ordering, fixed helper argument
routing, complete phase/process admission, and refusal before any command.
The sibling native contract has 24 methods, including seven archive-derived
runtime/cfg/stub/worker/owner checks. These 39 methods execute no compiler,
installer, app distribution or product process.

All 39 new/current methods, this preparer, its two actual host observations and
the complete Windows installed transition remain NOT_RUN. Existing original
source and diagnostic results retain their exact prior identities.
