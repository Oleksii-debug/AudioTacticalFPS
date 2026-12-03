"""Fixed subprocess roles for the source-bound native schema bridge receiver.

Only the parent receiver creates requests. This file neither builds artifacts
nor substitutes a migration function. A0 is a source baseline, not a claimed
released installer. All mutations remain in a fresh explicitly owned test root.
"""
from __future__ import annotations

from contextlib import closing, contextmanager
from dataclasses import asdict
from hashlib import sha256
import importlib.abc
import importlib.machinery
import importlib.metadata
import importlib.util
import json
import os
from pathlib import Path
import sqlite3
import sys
import tempfile
import time
import types

BOOK = "Original immutable source.\r\nНезмінне джерело — Україна Ω.\r\nNezmenený prameň."
ADDED = "Later authored B text.\r\nНове джерело після оновлення."
OLD_NOTE = "Synthetic private bibliography note — первинна."
NEW_NOTE = "Synthetic private bibliography note after B — збережена."
NEW_EDITION = "Друге, виправлене — native bridge"
MODES = {
    "seed", "check-old", "edit-b", "check-b", "program", "anchor-provision",
    "anchor-check", "anchor-remove", "ordinary-update", "ordinary-refusal",
    "stage-lock", "data-bytes", "backup",
}


def _bootstrap(request_file, expected_sha):
    request_path = Path(request_file)
    if request_path.stat().st_size > 4 * 1024**2:
        raise ValueError("The fixed worker request exceeds its finite bound.")
    with request_path.open("rb") as stream:
        raw = stream.read(4 * 1024**2 + 1)
    if len(raw) > 4 * 1024**2 or sha256(raw).hexdigest() != expected_sha:
        raise ValueError("The fixed worker request changed.")
    request = json.loads(raw)
    contract_path = Path(__file__).with_name("schema_bridge_native_contract.py")
    source = contract_path.read_bytes()
    if sha256(source).hexdigest() != request.get("contract_sha256"):
        raise ValueError("The fixed contract source changed before worker import.")
    module = types.ModuleType("_native_schema_contract")
    module.__file__ = str(contract_path)
    sys.modules[module.__name__] = module
    exec(compile(source, str(contract_path), "exec", dont_inherit=True), module.__dict__)
    if module.decode(raw) != request:
        raise ValueError("The request is not strict bounded JSON.")
    module.require(sha256(module.read_file(Path(__file__), 256 * 1024)).hexdigest() ==
                   request.get("worker_sha256"), "The fixed worker source changed.")
    return module, request


class ExactLoader(importlib.abc.Loader):
    def __init__(self, raw, filename):
        self.raw, self.filename = raw, str(filename)

    def create_module(self, spec):
        return None

    def exec_module(self, module):
        exec(compile(self.raw, self.filename, "exec", dont_inherit=True), module.__dict__)


class ExactPackage(importlib.abc.MetaPathFinder):
    def __init__(self, contract, root, family, payload):
        self.contract, self.root, self.family = contract, root, family
        self.payload = {name[len(family) + 1:]: value for name, value in payload.items()
                        if name.startswith(family + "/")}

    def find_spec(self, fullname, path=None, target=None):
        if fullname != self.family and not fullname.startswith(self.family + "."):
            return None
        c = self.contract
        parts = fullname.split(".")
        c.require(all(p.isidentifier() for p in parts) and target is None,
                  "A native worker cannot import an alias or reload a package.")
        parent = self.root.joinpath(*parts[1:-1])
        if fullname != self.family:
            c.require(tuple(Path(p).absolute() for p in (path or ())) == (parent,),
                      "A native worker package has another import parent.")
        relative = "/".join(parts[1:])
        prefix = relative + "/" if relative else ""
        package, filename = True, prefix + "__init__.py"
        if filename not in self.payload:
            package, filename = False, relative + ".py"
        if filename not in self.payload:
            c.require(relative and any(n.startswith(prefix) for n in self.payload),
                      "The exact wheel does not contain this module.")
            folder = self.root / relative
            c.plain(folder, directory=True)
            spec = importlib.machinery.ModuleSpec(fullname, None, is_package=True)
            spec.submodule_search_locations = [str(folder)]
            return spec
        selected = self.root / filename
        raw = c.read_file(selected, 16 * 1024**2, expected=self.payload[filename]["sha256"])
        return importlib.util.spec_from_file_location(
            fullname, selected, loader=ExactLoader(raw, selected),
            submodule_search_locations=[str(selected.parent)] if package else None)



def _operator_runtime(c, request):
    prefix = Path(request["prefix"])
    installed = Path(request["program"]) / "app/.venv"
    if prefix == installed:
        c.require(request["operator_runtime"] is None and request["pyvenv_cfg"] is None,
                  "An installed worker must retain its managed program inventory boundary.")
        return None
    c.require(request["role"] in ("a0", "a5") and request["operator_runtime"] is not None
              and request["pyvenv_cfg"] is not None,
              "An external worker requires the explicit pinned operator base.")
    runtime = c.admit_runtime(request["operator_runtime"])
    c.host_configuration(prefix, runtime, request["pyvenv_cfg"])
    c.require(Path(sys.base_prefix) == runtime.root
              and Path(sys._base_executable) == runtime.root / "python.exe",
              "The actual external process loaded another base Python runtime.")
    return runtime.recheck()


def _owned(c, request):
    c.require(os.name == "nt" and sys.flags.isolated and sys.dont_write_bytecode
              and sys.flags.utf8_mode and sys.version_info[:3] == (3, 11, 18),
              "Use the exact isolated Windows CPython 3.11.18 worker.")
    c.object_fields(request, ("schema", "mode", "role", "worker_sha256", "contract_sha256",
        "python", "prefix", "site_packages", "python_sha256", "version", "payload",
        "payload_sha256", "source_commit", "root", "owner_sha256", "owner_token",
        "program", "data", "output", "configuration", "operator_runtime", "pyvenv_cfg"), "native worker request")
    c.require(request["schema"] == "carr-native-schema-worker/2" and request["mode"] in MODES
              and request["role"] in c.SOURCES, "Unsupported fixed native worker role.")
    root = Path(request["root"])
    c.plain(root, directory=True)
    owner = c.decode(c.read_file(root / "native-owner.json", 4096,
                                expected=request["owner_sha256"]), 4096)
    c.require(owner == dict(schema="carr-native-schema-owner/1", root=str(root),
                           token=request["owner_token"], authority="ISOLATED_SYNTHETIC_TEST_ONLY"),
              "The worker does not own this fresh qualification root.")
    program, data = Path(request["program"]), Path(request["data"])
    c.require(program == root / "Installed Україна Ω" and data == root / "Research Україна Ω",
              "The fixed worker cannot retarget program or live data.")
    output = Path(request["output"])
    c.require(output.parent == root / "worker-results" and not os.path.lexists(output),
              "Worker evidence must be a new owned result.")
    c.require(Path(sys.executable).resolve(strict=True) == Path(request["python"])
              and Path(sys.prefix).resolve(strict=True) == Path(request["prefix"])
              and c.file_digest(Path(sys.executable), 64 * 1024**2)["sha256"] ==
                  request["python_sha256"], "The actual native interpreter differs from its receipt.")
    _operator_runtime(c, request)
    site = Path(request["site_packages"])
    c.require(site == Path(sys.prefix).resolve(strict=True) / "Lib/site-packages",
              "The worker's installed package directory differs.")
    c.require(request["source_commit"] == c.SOURCES[request["role"]]["commit"],
              "The native worker is bound to another product source.")
    c.require(not any(name == family or name.startswith(family + ".")
                      for name in sys.modules for family in ("carr_library", "bootstrap")),
              "Application modules were loaded before worker admission.")
    roots = {family: site / family for family in ("carr_library", "bootstrap")}
    for family, directory in roots.items():
        spec = importlib.util.find_spec(family)
        c.require(spec is not None and spec.origin is not None
                  and Path(spec.origin).resolve(strict=True) == directory / "__init__.py"
                  and tuple(Path(p).resolve(strict=True) for p in spec.submodule_search_locations) ==
                      (directory,), "The worker discovered another installed package.")
    _packages(c, request, roots)
    finders = [ExactPackage(c, path, name, request["payload"]) for name, path in roots.items()]
    for finder in finders:
        sys.meta_path.insert(0, finder)
    return root, program, data, output, roots, finders


def _packages(c, request, roots):
    actual = {family + "/" + name: record for family, root in roots.items()
              for name, record in c.inventory(root).items()}
    c.require(actual == request["payload"] and sha256(c.json_bytes(actual)).hexdigest() ==
              request["payload_sha256"], "The installed package changed.")
    c.require(importlib.metadata.version("universal-research-library") == request["version"],
              "The installed distribution version differs from the exact wheel.")


def _origins(c, roots):
    result = {}
    for name, module in tuple(sys.modules.items()):
        family = name.split(".")[0]
        if family not in roots:
            continue
        origin = getattr(module, "__file__", None)
        if origin is not None:
            file = Path(origin).resolve(strict=True)
            c.require(file.is_relative_to(roots[family]), "A foreign application module was imported.")
            result[name] = str(file)
        else:
            spec = getattr(module, "__spec__", None)
            c.require(spec is not None and spec.origin is None
                      and isinstance(spec.loader, importlib.machinery.NamespaceLoader)
                      and tuple(Path(p).resolve(strict=True) for p in spec.submodule_search_locations) ==
                          (roots[family].joinpath(*name.split(".")[1:]),),
                      "A foreign namespace package was imported.")
            result[name] = str(roots[family].joinpath(*name.split(".")[1:]))
    return result


def write(c, path, value):
    return c.write_new(path, c.json_bytes(value), 4 * 1024**2)


@contextmanager
def helpers(c, root, request):
    """Capture exact admitted A helper bytes; installed B cannot supply them."""
    sources = request["configuration"]["helpers"]
    c.object_fields(sources, c.HELPERS, "captured helper sources")
    temporary = tempfile.TemporaryDirectory(prefix="host-helpers-", dir=root)
    failure, captured = None, {}
    try:
        for name, record in sources.items():
            raw = c.read_file(Path(record["path"]), 16 * 1024**2, expected=record["sha256"])
            target = Path(temporary.name) / name
            c.write_new(target, raw, 16 * 1024**2)
            captured[name] = target
        raw = c.read_file(captured["maintenance.py"], 16 * 1024**2,
                          expected=sources["maintenance.py"]["sha256"])
        maintenance = types.ModuleType("_native_schema_exact_host_maintenance")
        maintenance.__file__ = str(captured["maintenance.py"])
        exec(compile(raw, maintenance.__file__, "exec", dont_inherit=True), maintenance.__dict__)
        c.require({name: Path(path) for name, path in maintenance.HELPERS.items()} == captured,
                  "The helper imported another maintenance closure.")
        yield maintenance
    except BaseException as error:
        failure = error
    try:
        for name, target in captured.items():
            c.read_file(target, 16 * 1024**2, expected=sources[name]["sha256"])
            c.read_file(Path(sources[name]["path"]), 16 * 1024**2,
                        expected=sources[name]["sha256"])
    except BaseException as error:
        if failure is None:
            failure = error
        else:
            failure.add_note("Final helper identity also failed: " + repr(error))
    try:
        temporary.cleanup()
    except BaseException as error:
        if failure is None:
            failure = error
        else:
            failure.add_note("Private helper cleanup also failed: " + repr(error))
    if failure is not None:
        raise failure


def _anchor(c, request, program):
    from carr_library.security.anchors import WindowsVaultAnchor
    cfg = request["configuration"]
    token = request["owner_token"]
    c.require(cfg["product"] == "res11-native-bridge-" + token
              and cfg["anchor_profile"] == "bridge-native-" + token
              and cfg["anchor_reference"] == "carr/provider/bridge-native-" + token + "/" + token,
              "The protected identity is not this fresh synthetic test identity.")
    return WindowsVaultAnchor(cfg["anchor_reference"], sha256(str(program).encode()).hexdigest(),
                               product=cfg["product"], profile_id=cfg["anchor_profile"])


def _credential_absent(anchor):
    import ctypes
    pointer = ctypes.POINTER(anchor.vault.Credential)()
    target = anchor.vault._target(anchor.vault_reference, anchor.vault_binding)
    if anchor.vault.api.CredReadW(target, 1, 0, ctypes.byref(pointer)):
        if pointer:
            anchor.vault.api.CredFree(pointer)
        return False
    if ctypes.get_last_error() != 1168:
        raise RuntimeError("The protected store could not confirm this test identity is absent.")
    return True


def anchor_role(c, request, root, program):
    from carr_library.security.anchors import Anchor
    anchor = _anchor(c, request, program)
    cfg, mode = request["configuration"], request["mode"]
    claim_path = root / "anchor-ownership.json"
    claim = dict(schema="carr-native-schema-anchor-owner/1", token=request["owner_token"],
                 reference=anchor.reference, profile=anchor.profile_id,
                 binding=anchor.binding, product=anchor.product,
                 previous_credential="ABSENT")
    if mode == "anchor-provision":
        c.require(_credential_absent(anchor), "A preexisting credential is not owned by this test.")
        write(c, claim_path, claim)
        initial = Anchor(1, cfg["a0_setup_sha256"], int(time.time()))
        anchor.vault.put(anchor.vault_reference, anchor.vault_binding, anchor.encode(initial))
        c.require(anchor.load() == initial, "The actual protected anchor was not provisioned.")
        return dict(anchor=asdict(initial), claim_sha256=sha256(c.json_bytes(claim)).hexdigest())
    c.require(c.decode(c.read_file(claim_path, 4096), 4096) == claim,
              "The test did not record ownership before provisioning this credential.")
    if mode == "anchor-remove" and _credential_absent(anchor):
        return dict(removed=True, already_absent=True)
    observed = anchor.load()
    admitted = {1: cfg["a0_setup_sha256"], 2: cfg["a5_target_sha256"], 3: cfg["b6_target_sha256"]}
    c.require(observed.sequence in admitted and observed.digest == admitted[observed.sequence],
              "The current protected credential is not an owned scenario state.")
    if mode == "anchor-remove":
        anchor.vault.delete(anchor.vault_reference, anchor.vault_binding)
        c.require(_credential_absent(anchor), "The owned protected credential remains.")
        return dict(removed=True, anchor=asdict(observed))
    c.require(observed.sequence == cfg["expected_sequence"], "Unexpected protected commit state.")
    return dict(anchor=asdict(observed))


def installed_data(c, request, data):
    from carr_library.application import LibraryApp
    from carr_library.installation_lease import application_lease
    from carr_library.research.academic_library import AcademicLibrary
    from carr_library.storage.revisions import CURRENT_SCHEMA_VERSION
    from carr_library.storage.schema_identity import expected_schema_fingerprint

    mode, cfg = request["mode"], request["configuration"]
    version = c.SOURCES[request["role"]]["schema"]
    c.require(CURRENT_SCHEMA_VERSION == version and
              expected_schema_fingerprint(version) == c.FINGERPRINTS[version],
              "The installed process does not have its exact canonical schema.")
    seed = cfg.get("seed")
    with application_lease():
        if mode == "edit-b":
            c.require(version == 6, "Only installed B may make later B edits.")
            # Closed WAL is supported user state. Mutations below remain public APIs.
            with closing(sqlite3.connect(data / "library.sqlite")) as db:
                c.require(db.execute("PRAGMA journal_mode=WAL").fetchone()[0].lower() == "wal",
                          "The actual B fixture could not select closed WAL mode.")
        app = LibraryApp(data)
        failure = None
        try:
            if mode == "seed":
                c.require(request["role"] == "a0" and seed is None,
                          "Only the installed A0 source baseline seeds this synthetic library.")
                workspace = app.create_workspace("Actual A0 native bibliography")
                imported = app.add_text(workspace, "Original Ω source", BOOK)
                c.require(imported.get("state") == "complete", "The public A0 import did not complete.")
                book, = app.browse(workspace)
                with app.write(workspace) as db:
                    reference = AcademicLibrary(db, workspace).create(
                        title="Original reference — Дослідження", authors=("Original author",),
                        year="1998", notes=OLD_NOTE, edition_id=book.edition_id)
                reference_id = reference.id
            else:
                c.require(type(seed) is dict, "The original public A0 data receipt is required.")
                workspace, reference_id = seed["workspace"], seed["reference"]["id"]
            if mode == "edit-b":
                with app.write(workspace) as db:
                    library = AcademicLibrary(db, workspace)
                    original = library.get(reference_id)
                    c.require(original.edition == "" and original.notes == OLD_NOTE,
                              "The pre-edit reference no longer matches A.")
                    library.update(reference_id, expected=original, edition=NEW_EDITION, notes=NEW_NOTE)
                c.require(app.add_text(workspace, "Added B source", ADDED).get("state") == "complete",
                          "The real B public source addition did not complete.")
            later = mode in ("edit-b", "check-b")
            books = app.browse(workspace)
            c.require(len(books) == (2 if later else 1), "The public catalog count changed.")
            candidates = [book for book in books if seed is None or book.edition_id == seed["edition"]]
            c.require(len(candidates) == 1, "The original exact source is missing or ambiguous.")
            book = candidates[0]
            original = app.assets.resolve(book.asset).read_bytes()
            c.require(original == BOOK.encode("utf-8"), "The original A source bytes changed.")
            found = app.search(workspace, "immutable")
            c.require(found and found[0].quote == "immutable", "The original A search changed.")
            quote = app.copy(workspace, found[0].ref, found[0].revision, field="quote")
            c.require(quote == "immutable", "The original A quote changed.")
            with app.read(workspace) as db:
                reference = AcademicLibrary(db, workspace).get(reference_id)
                c.require(reference.notes == (NEW_NOTE if later else OLD_NOTE)
                          and getattr(reference, "edition", "") == (NEW_EDITION if later else ""),
                          "The public reference edition or private notes changed.")
                record = dict(id=reference.id, title=reference.title, authors=list(reference.authors),
                              year=reference.year, notes=OLD_NOTE, edition_id=reference.edition_id,
                              created_utc=reference.created_utc)
            result = dict(workspace=workspace, edition=book.edition_id, asset=book.asset,
                          revision=found[0].revision, original_bytes=len(original),
                          original_sha256=sha256(original).hexdigest(),
                          quote_sha256=sha256(quote.encode()).hexdigest(), reference=record)
            if seed is not None:
                c.require(result == seed, "The complete original A bibliographic/source identity changed.")
            if later:
                added = next(book for book in books if book.edition_id != result["edition"])
                c.require(app.assets.resolve(added.asset).read_bytes() == ADDED.encode("utf-8"),
                          "The later B source was not retained.")
                result["later"] = dict(edition=NEW_EDITION, notes=NEW_NOTE,
                                     added_asset=added.asset, added_edition=added.edition_id)
            return dict(data=result, schema_version=version, actual_public_api=True)
        except BaseException as error:
            failure = error
            raise
        finally:
            try:
                close = getattr(app, "close_search", None)
                if close is not None:
                    c.require(close() is True, "The actual search owner did not close.")
            except BaseException as error:
                if failure is None:
                    raise
                failure.add_note("Actual search cleanup also failed: " + repr(error))


@contextmanager
def baseline_idle(data):
    """A0 has no borrowed maintenance gate; observe only this fresh idle fixture.

    Its unchanged ordinary transaction still retains its actual installation
    and writer owners. This baseline observation is never claimed as A5's
    stronger retained admission, and holding A0's gate would deadlock its backup.
    """
    from carr_library.operations import ResourceBroker
    broker = ResourceBroker.for_app(data)
    if hasattr(broker, "_maintenance_gate"):
        raise RuntimeError("The baseline worker unexpectedly contains the bridge admission API.")
    with broker._gate(time.monotonic() + 5, lambda: False):
        if broker._active():
            raise RuntimeError("The fresh A0 fixture has an actual active operation.")
    failure = None
    try:
        yield
    except BaseException as error:
        failure = error
    try:
        with broker._gate(time.monotonic() + 5, lambda: False):
            if broker._active():
                raise RuntimeError("An operation entered the exclusively owned A0 test fixture.")
    except BaseException as error:
        if failure is None:
            failure = error
        else:
            failure.add_note("Final baseline idle observation also failed: " + repr(error))
    if failure is not None:
        raise failure


def ordinary(c, request, root, program, data):
    from carr_library.security._files import TrustError
    from carr_library.security.updates import LocalRepositoryClient, UpdatePolicy
    cfg = request["configuration"]
    bootstrap = c.read_file(Path(cfg["bootstrap"]), 512000, expected=cfg["bootstrap_sha256"])
    policy = UpdatePolicy(cfg["product"], "synthetic", bootstrap, cfg["bootstrap_sha256"],
                          1 if request["mode"] == "ordinary-update" else 2, data_schema=5)
    client = LocalRepositoryClient(Path(cfg["cache"]), policy)
    if request["mode"] == "ordinary-refusal":
        c.require(request["role"] == "a5", "The ordinary refusal belongs to the genuine A5 host.")
        try:
            client.check(Path(cfg["repository"]), "application.zip")
        except TrustError as error:
            c.require("unsupported data migration" in str(error),
                      "The ordinary client failed at a different boundary.")
            return dict(refused=True, boundary="ordinary_schema_equality", error=str(error))
        raise RuntimeError("The ordinary V5 client accepted the V6 target.")
    c.require(request["role"] == "a0", "The same-schema hop belongs to the exact A0 source host.")
    from carr_library.application import LibraryApp
    from carr_library.security.managed_installation import ManagedUpdateTransaction, WindowsManagedSetupAdapter
    reviewed = client.check(Path(cfg["repository"]), "bridge.zip")
    c.require(reviewed.source_commit == c.A5 and reviewed.data_schema == 5
              and reviewed.sha256 == cfg["a5_target_sha256"], "The ordinary reviewed bridge changed.")
    package = client.download(Path(cfg["repository"]), "bridge.zip", reviewed_sha256=reviewed.sha256)
    app = LibraryApp(data)
    failure = None
    try:
        with helpers(c, root, request) as maintenance:
            transaction = ManagedUpdateTransaction(
                app, program, Path(cfg["recovery"]), policy, _anchor(c, request, program),
                WindowsManagedSetupAdapter(maintenance), idle_lease=lambda: baseline_idle(data))
            result = transaction.apply(package)
            c.require(result["status"] == "complete", "The actual same-schema hop did not complete.")
            return dict(result=result, ordinary_policy_schema=5, source_baseline=c.A0,
                        bridge_source=c.A5,
                        baseline_resource_admission="observed_idle_before_and_after_only",
                        bridge_maintenance_method_present=False)
    except BaseException as error:
        failure = error
        raise
    finally:
        try:
            close = getattr(app, "close_search", None)
            if close is not None:
                c.require(close() is True, "The ordinary A0 search owner did not close.")
        except BaseException as error:
            if failure is None:
                raise
            failure.add_note("Ordinary A0 search cleanup also failed: " + repr(error))


def inspect_program(c, request, root, program):
    from carr_library.security.managed_installation import WindowsManagedSetupAdapter
    cfg = request["configuration"]
    with helpers(c, root, request) as maintenance:
        adapter = WindowsManagedSetupAdapter(maintenance)
        with maintenance.installation_lease(program, exclusive=True):
            marker = adapter.verify_current(program)
            bundle = maintenance.bundle(program / "app", marker["bundle_sha256"], allow_installed=True)
            c.require(bundle["source_commit"] == cfg["expected_source"]
                      and marker["bundle_sha256"] == cfg["expected_bundle_sha256"]
                      and marker["setup_sha256"] == cfg["expected_setup_sha256"],
                      "The actual installed program differs from its source-bound setup.")
            files, folders = maintenance.inventory(program / "app")
            wrapper = adapter.registration.snapshot(program)
            uninstall = {name: c.file_digest(program / name, 32 * 1024**2)
                         if (program / name).exists() else None
                         for name in ("unins000.exe", "unins000.dat", "unins000.msg")}
            return dict(source_commit=bundle["source_commit"],
                        marker_sha256=sha256(c.read_file(program / maintenance.MARKER, 8192)).hexdigest(),
                        owner_sha256=sha256(c.read_file(program / maintenance.OWNER, maintenance.MAX_MANIFEST)).hexdigest(),
                        inventory_sha256=sha256(c.json_bytes(dict(files=files, directories=folders))).hexdigest(),
                        registration=wrapper, uninstall=uninstall,
                        bundle_sha256=marker["bundle_sha256"], setup_sha256=marker["setup_sha256"])


def bytes_snapshot(c, data):
    from carr_library.ingest.writer_guard import exclusive_writer
    from carr_library.security.schema_transition_snapshot import payload_snapshot
    from carr_library.operations import ResourceBroker
    ResourceBroker.for_app(data)  # settle ordinary coordinator infrastructure before the byte baseline
    with exclusive_writer(data):
        for name in ("library.sqlite-wal", "library.sqlite-shm", "library.sqlite-journal"):
            c.require(not os.path.lexists(data / name), "A live SQLite sidecar blocks the native snapshot.")
        database = c.file_digest(data / "library.sqlite", 512 * 1024**2)
        payload = payload_snapshot(data, lambda: None)
        for name in ("library.sqlite-wal", "library.sqlite-shm", "library.sqlite-journal"):
            c.require(not os.path.lexists(data / name), "A SQLite sidecar appeared during snapshot.")
        c.require(c.file_digest(data / "library.sqlite", 512 * 1024**2) == database,
                  "The native data snapshot changed.")
        return dict(database=database, payload=payload)


def stage_lock(c, request, root, program, data):
    from carr_library.ingest.writer_guard import exclusive_writer
    from carr_library.security.schema_transition_records import _inputs
    cfg = request["configuration"]
    recovery = Path(cfg["recovery"])
    c.require(recovery == root / "failed transition", "The fault must use its own fresh recovery root.")
    journal = recovery / "schema-activation.json"
    ready, release = Path(cfg["ready"]), Path(cfg["release"])
    c.require(ready == root / "staged-writer-ready.json" and release == root / "staged-writer-release.json"
              and not os.path.lexists(ready) and not os.path.lexists(release),
              "The staged writer handshake must use new fixed owned files.")
    deadline = time.monotonic() + 2400
    while not journal.exists():
        c.require(time.monotonic() < deadline, "The real paired journal was not observed in time.")
        time.sleep(.02)
    record = c.decode(c.read_file(journal, 16384), 16384)
    c.require(record.get("kind") == "carr-managed-schema-transition-journal"
              and record.get("program_root") == str(program) and record.get("live_root") == str(data)
              and record.get("update_work") == str(recovery),
              "The observed journal belongs to another transaction.")
    transaction = record["transaction"]
    c.require(type(transaction) is str and len(transaction) == 32
              and all(ch in "0123456789abcdef" for ch in transaction),
              "The real paired transaction token is invalid.")
    work = data.parent / (".resonance-schema-" + transaction)
    inputs = _inputs(program, work / "pairing.json", record["pairing_sha256"])
    stage = inputs["staged_root"]
    binding = inputs["pairing"]["binding"]
    c.require(work.parent == root and stage == work / "staged-data" and stage != data
              and inputs["live"] == data and inputs["update_work"] == recovery
              and binding["bridge_source_commit"] == c.A5
              and binding["application"]["source_commit"] == c.B6
              and binding["application"]["sha256"] == cfg["b6_target_sha256"]
              and binding["plan_sha256"] == cfg["plan_sha256"]
              and binding["capacity_profile"] is None,
              "The actual prepared stage is not the bound fresh A→B attempt.")
    before = (stage.stat().st_dev, stage.stat().st_ino)
    with exclusive_writer(stage, timeout=0):
        again = _inputs(program, work / "pairing.json", record["pairing_sha256"])
        c.require(again["namespace"] == inputs["namespace"]
                  and (stage.stat().st_dev, stage.stat().st_ino) == before,
                  "The prepared stage changed while acquiring its normal writer lease.")
        expected = inputs["prepared"]["staged"]
        c.require(c.file_digest(stage / "library.sqlite", 512 * 1024**2) ==
                  dict(bytes=expected["database_bytes"], sha256=expected["database_sha256"]),
                  "The stage changed before the fault handshake; the boundary was missed.")
        handshake = dict(schema="carr-native-schema-stage-owner/1", status="LOCK_HELD",
                         transaction=transaction, live_root=str(data), staged_root=str(stage),
                         plan_sha256=binding["plan_sha256"], pairing_sha256=record["pairing_sha256"],
                         directory_identity=list(before), pid=os.getpid())
        write(c, ready, handshake)
        while not release.exists():
            c.require(time.monotonic() < deadline, "The parent did not release the owned staged writer.")
            time.sleep(.05)
        c.require(c.decode(c.read_file(release, 4096), 4096) ==
                  dict(schema="carr-native-schema-stage-release/1", transaction=transaction,
                       owner_token=request["owner_token"]),
                  "The staged writer received a foreign release handshake.")
    return dict(transaction=transaction, actual_normal_writer_lease=True, released=True,
                live_root_lease=False, hidden_child_error="NOT_OBSERVED")


def backup(c, request, root):
    from carr_library.library_backup import restore_backup, verify_backup
    cfg = request["configuration"]
    source = Path(cfg["backup"])
    c.require(source.is_relative_to(root) and source.name == "backup-v5",
              "Only this attempt's genuine pre-migration backup may be verified.")
    verified = verify_backup(source, cfg["backup_sha256"])
    restored = restore_backup(source, root / "restored pre-migration V5", cfg["backup_sha256"])
    clone = dict(request, role="a5", mode="check-old")
    return dict(verified=True, restored_data=installed_data(c, clone, Path(restored)))


def main(argv=None):
    args = sys.argv[1:] if argv is None else argv
    if len(args) != 2:
        raise ValueError("Use one exact create-only request and its SHA256.")
    c, request = _bootstrap(*args)
    root, program, data, output, roots, finders = _owned(c, request)
    failure = result = None
    try:
        mode = request["mode"]
        if mode in ("seed", "check-old", "edit-b", "check-b"):
            result = installed_data(c, request, data)
        elif mode.startswith("anchor-"):
            result = anchor_role(c, request, root, program)
        elif mode in ("ordinary-update", "ordinary-refusal"):
            result = ordinary(c, request, root, program, data)
        elif mode == "program":
            result = inspect_program(c, request, root, program)
        elif mode == "data-bytes":
            c.require(request["role"] == "a5", "Read-only live-byte snapshots use the external A host.")
            result = bytes_snapshot(c, data)
        elif mode == "stage-lock":
            c.require(request["role"] == "a5", "The staged fault uses the external A bridge host.")
            result = stage_lock(c, request, root, program, data)
        elif mode == "backup":
            result = backup(c, request, root)
    except BaseException as error:
        failure = error
    try:
        _operator_runtime(c, request)
        _packages(c, request, roots)
        origins = _origins(c, roots)
    except BaseException as error:
        if failure is None:
            failure = error
        else:
            failure.add_note("Final installed package identity also failed: " + repr(error))
    finally:
        for finder in finders:
            if finder in sys.meta_path:
                sys.meta_path.remove(finder)
    if failure is not None:
        raise failure
    record = dict(schema="carr-native-schema-worker-result/1", status="PASS", mode=request["mode"],
                  source_commit=request["source_commit"], role=request["role"],
                  request_sha256=args[1], python=sys.executable, payload_sha256=request["payload_sha256"],
                  origins=origins, result=result)
    write(c, output, record)
    print(json.dumps(dict(schema=record["schema"], status="PASS", mode=request["mode"],
                         output=str(output), request_sha256=args[1]), ensure_ascii=True), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
