"""Actual loopback cancellation, process loss and active-profile backup recovery.

This source-only qualifier never calls a remote service or a model. A controlled
HTTP endpoint accepts public synthetic prompts. The actual provider controller,
transport, SQLite ledger, process locks and backup/restore code remain unchanged.
Windows uses its real credential vault for one disposable synthetic credential;
portable runs explicitly use a fixture and make no native-vault claim.
"""
from argparse import ArgumentParser
from contextlib import closing, contextmanager
from hashlib import sha256
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import importlib.metadata
import json
import os
from pathlib import Path
import platform
import sqlite3
import subprocess
import sys
from tempfile import TemporaryDirectory
from threading import Event, Thread
from time import monotonic
import traceback


CHECKOUT = Path(__file__).resolve().parents[3]
MODEL = "plan7-controlled-recovery-fixture"
TASKS = {"complete": "Only public synthetic completion data 42.",
         "cancel": "Only public synthetic cancellation data 43.",
         "crash": "Only public synthetic interruption data 44."}
RESULT = "Controlled local response, not model inference."
SECRET = "plan7-disposable-synthetic-vault-key-not-a-real-credential"


def require(condition, message):
    if not condition:
        raise AssertionError(message)


def admit_source(expected):
    require(sys.flags.isolated and sys.dont_write_bytecode,
            "Use -I -B for the source-bound qualification and its children.")
    actual = subprocess.check_output(
        ["git", "--no-replace-objects", "rev-parse", "HEAD"],
        cwd=CHECKOUT, text=True, timeout=10).strip()
    require(actual == expected, "The exact required source revision changed.")
    verified_paths = ["src", "bootstrap", "pyproject.toml", str(Path(__file__).relative_to(CHECKOUT))]
    difference = subprocess.run(["git", "--no-replace-objects", "diff", "--exit-code", "HEAD", "--",
        *verified_paths], cwd=CHECKOUT, capture_output=True, timeout=10)
    require(difference.returncode == 0, "Uncommitted application or qualifier bytes differ from the required source.")
    untracked = subprocess.check_output(["git", "ls-files", "--others", "--exclude-standard", "--",
        *verified_paths], cwd=CHECKOUT, timeout=10)
    require(not untracked.strip(), "Untracked application or qualifier bytes are outside the required source.")
    try:
        importlib.metadata.distribution("universal-research-library")
    except importlib.metadata.PackageNotFoundError:
        pass
    else:
        raise AssertionError("This qualifier must not install or import an installed product.")
    sys.path[:0] = [str(CHECKOUT / "src"), str(CHECKOUT)]


class FixtureVault:
    """Portable counterpart only; Windows qualification never uses this class."""
    def __init__(self):
        self.values = {}

    def put(self, reference, binding, value):
        self.values[reference, binding] = value

    def get(self, reference, binding):
        return self.values[reference, binding]

    def delete(self, reference, binding):
        self.values.pop((reference, binding), None)


@contextmanager
def endpoint():
    calls = []
    arrived = {key: Event() for key in TASKS}
    release = {key: Event() for key in TASKS}
    failures = []

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *_):
            pass

        def do_POST(self):
            try:
                self.connection.settimeout(8)
                length = int(self.headers.get("Content-Length", "0"))
                require(0 < length < 65536, "Unexpected fixture request length.")
                raw = self.rfile.read(length)
                body = json.loads(raw)
                prompt = body["messages"][0]["content"]
                mode = next((key for key, text in TASKS.items() if text == prompt), None)
                require(mode is not None, "The fixture received unapproved prompt data.")
                require(self.path == "/v1/chat/completions" and body == {
                    "model": MODEL, "messages": [{"role": "user", "content": TASKS[mode]}],
                    "stream": False}, "The exact reviewed request changed.")
                require(not any(self.headers.get(name) for name in (
                    "Authorization", "Proxy-Authorization", "X-Goog-Api-Key", "Xi-Api-Key", "Cookie")),
                    "A local request received an unrelated credential.")
                calls.append({"mode": mode, "path": self.path, "request_sha256": sha256(raw).hexdigest(),
                              "credential_headers": False})
                arrived[mode].set()
                if mode != "complete":
                    require(release[mode].wait(15), "The owned pending fixture was not released.")
                    return  # The cancelled/crashed process must never consume a late result.
                reply = json.dumps({"choices": [{"message": {"role": "assistant", "content": RESULT}}]}).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(reply)))
                self.end_headers()
                self.wfile.write(reply)
            except BaseException:
                failures.append(traceback.format_exc())
                for event in arrived.values():
                    event.set()

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    server.daemon_threads = False
    worker = Thread(target=server.serve_forever, kwargs={"poll_interval": .02})
    worker.start()
    primary = None
    try:
        yield "http://127.0.0.1:" + str(server.server_port) + "/v1", calls, arrived, release, failures
    except BaseException as error:
        primary = error
        raise
    finally:
        try:
            for event in release.values():
                event.set()
            server.shutdown()
            worker.join(timeout=5)
            server.server_close()  # Joins every owned, non-daemon request handler.
            require(not worker.is_alive(), "The controlled HTTP server did not stop.")
            require(not failures, "The owned fixture reported a late handler failure: " + repr(failures))
        except BaseException as cleanup:
            if primary is None:
                raise
            primary.add_note("Controlled endpoint cleanup also failed: " + str(cleanup))


def install_local_network_boundary(port, observations):
    """Reject non-loopback socket activity in this Python process, before I/O."""
    def audit(event, arguments):
        if event == "socket.getaddrinfo":
            host, requested_port = arguments[:2]
            require(host == "127.0.0.1" and requested_port == port,
                    "The provider process attempted an unapproved DNS/port lookup.")
            observations.append({"event": event, "loopback": True, "port": port})
        elif event == "socket.connect":
            address = arguments[1]
            require(isinstance(address, tuple) and address[:2] == ("127.0.0.1", port),
                    "The provider process attempted an unapproved connection.")
            observations.append({"event": event, "loopback": True, "port": port})
    sys.addaudithook(audit)


def ledger_rows(root):
    with closing(sqlite3.connect(root / "api-operations.sqlite")) as database:
        database.row_factory = sqlite3.Row
        return [dict(row) for row in database.execute("SELECT * FROM operation ORDER BY rowid")]


def child(args):
    from urllib.parse import urlsplit
    from carr_library.providers import ProfileStore, ProviderError, ProviderRequest
    from carr_library.ui.api_connections import ConnectionsController
    root = args.root.resolve(strict=True)
    profile, = (row for row in ProfileStore(root / "api-connections.json").profiles() if row.id == "local")
    observed = []
    install_local_network_boundary(urlsplit(profile.endpoint).port, observed)
    try:
        ConnectionsController(root).run(profile, ProviderRequest("llm", TASKS[args.child]),
            root.parent / (args.child + ".txt"), approved=True, estimate_micros=0,
            cancelled=lambda: args.cancel_marker.is_file())
    except ProviderError as error:
        require(args.child == "cancel" and "uncertain charge status" in str(error),
                "Unexpected child provider result: " + str(error))
        print(json.dumps({"status": "CANCELLED_AFTER_SEND", "error": str(error),
                          "network": observed}), flush=True)
        return 0
    raise AssertionError("An interrupted provider request unexpectedly returned a result.")


def run(args, report):
    from urllib.parse import urlsplit
    from carr_library.application import LibraryApp
    from carr_library.library_backup import restore_backup, verify_backup
    from carr_library.providers import (BudgetLedger, JobApproval, ProfileStore, ProviderError,
        ProviderGateway, ProviderProfile, ProviderRequest, WindowsCredentialVault)
    from carr_library.ui.api_connections import ConnectionsController

    def check(name, condition):
        require(condition, name)
        report["checks"].append(name)

    required = ("carr_library.application", "carr_library.library_backup", "carr_library.providers",
                "carr_library.ui.api_connections")
    sources = {name: Path(sys.modules[name].__file__).resolve() for name in required}
    check("all product imports are from the exact uninstalled checkout",
          all(path.is_relative_to(CHECKOUT / "src") for path in sources.values()))
    report["module_sha256"] = {name: sha256(path.read_bytes()).hexdigest() for name, path in sources.items()}
    report["runtime_dependencies"] = {
        name: importlib.metadata.version(name)
        for name in ("filelock", "platformdirs", "pypdf", "pypdfium2", "Pillow", "cryptography")}
    report["native_vault"] = "WINDOWS_CREDENTIAL_MANAGER" if os.name == "nt" else "PORTABLE_FIXTURE_ONLY"
    vault = WindowsCredentialVault() if os.name == "nt" else FixtureVault()
    if args.require_windows_vault:
        check("required native vault really executes on Windows", os.name == "nt")

    with TemporaryDirectory(prefix="plan7-provider-recovery-") as temporary:
        root = Path(temporary)
        library = LibraryApp(root / "library")
        workspace = library.create_workspace("Public synthetic provider recovery")
        original = "Provider recovery retains this exact original. Український текст — 42."
        document = library.add_text(workspace, "Synthetic original", original)
        source_asset = library.assets.resolve(document["asset"])
        before_source = source_asset.read_bytes()
        controller = ConnectionsController(library.root, vault=vault)
        remote = controller.store.save(ProviderProfile("remote", "Inactive remote synthetic account",
            "openai-compatible", "https://example.invalid/v1", "synthetic-unapproved-remote", ("llm",)), secret=SECRET)
        try:
            with endpoint() as (origin, calls, arrived, release, failures):
                network = []
                install_local_network_boundary(urlsplit(origin).port, network)
                local = controller.store.save(ProviderProfile("local", "Controlled local service",
                    "openai-compatible", origin, MODEL, ("llm",), local=True))
                profiles_before = controller.store.path.read_bytes()
                check("active source profile retains its bound credential only in the vault",
                      vault.get(remote.credential_ref, remote.credential_binding) == SECRET
                      and SECRET.encode() not in profiles_before)
                request = ProviderRequest("llm", TASKS["complete"])
                output = root / "complete.txt"
                try:
                    controller.run(local, request, output, estimate_micros=0)
                except ProviderError:
                    pass
                else:
                    raise AssertionError("An unapproved task was accepted.")
                check("explicit refusal has no output, transport or ledger effect",
                      not calls and not output.exists() and not (library.root / "api-operations.sqlite").exists())
                receipt = controller.run(local, request, output, approved=True, estimate_micros=0)
                check("approved local controller publishes one exact retained result",
                      output.read_text(encoding="utf-8") == RESULT and len(calls) == 1)
                report["completed_output_sha256"] = sha256(output.read_bytes()).hexdigest()

                for mode in ("cancel", "crash"):
                    marker = root / (mode + "-cancel")
                    command = [sys.executable, "-I", "-B", "-X", "utf8", str(Path(__file__).resolve()),
                        "--source-commit", args.source_commit, "--child", mode, "--root", str(library.root),
                        "--cancel-marker", str(marker)]
                    process = subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
                    try:
                        if not arrived[mode].wait(10) or failures:
                            if process.poll() is not None:
                                stdout, stderr = process.communicate(timeout=1)
                                report.setdefault("failed_child_diagnostics", {})[mode] = {
                                    "returncode": process.returncode,
                                    "stdout": stdout.decode("utf-8", errors="replace")[-4000:],
                                    "stderr": stderr.decode("utf-8", errors="replace")[-4000:]}
                            raise AssertionError(mode + " request never reached the actual owned HTTP endpoint: " + repr(failures))
                        check(mode + " request reached the actual owned HTTP endpoint", True)
                        active = ledger_rows(library.root)[-1]
                        check(mode + " holds a durable reservation while the response is pending", active["state"] == "reserved")
                        try:
                            BudgetLedger(library.root / "api-operations.sqlite").reconcile_no_charge(active["id"], confirmed=True)
                        except ProviderError:
                            pass
                        else:
                            raise AssertionError("The active child's reservation was mutated by another process.")
                        interrupted_at = monotonic()
                        if mode == "cancel":
                            marker.touch()
                        else:
                            process.terminate()  # Only this disposable owned application's process.
                        stdout, stderr = process.communicate(timeout=10)
                        elapsed = monotonic() - interrupted_at
                        if mode == "cancel":
                            child_receipt = json.loads(stdout)
                            check("actual accepted request cancels promptly without a provider result",
                                  process.returncode == 0 and not stderr
                                  and child_receipt["status"] == "CANCELLED_AFTER_SEND" and elapsed < 5)
                            report["child_network"] = child_receipt["network"]
                        else:
                            check("owned application crash occurs before the pending reply returns", process.returncode != 0)
                        report[mode + "_settlement_seconds"] = elapsed
                        after = ledger_rows(library.root)[-1]
                        check(mode + " preserves exact request identity without a published output",
                              after == {**active, "state": "uncertain" if mode == "cancel" else "reserved"}
                              and not (root / (mode + ".txt")).exists())
                        reopened = BudgetLedger(library.root / "api-operations.sqlite")
                        approved = JobApproval(after["job"], local.fingerprint,
                            (ProviderRequest("llm", TASKS[mode]).fingerprint(local),), allow_loopback=True)
                        count = len(calls)
                        try:
                            ProviderGateway(reopened).perform(local, ProviderRequest("llm", TASKS[mode]),
                                approval=approved, operation_id=after["id"], estimated_micros=0)
                        except ProviderError:
                            pass
                        else:
                            raise AssertionError("Reopening replayed an uncertain/interrupted request.")
                        check(mode + " survives a new process and refuses exact replay without transport",
                              len(calls) == count and ledger_rows(library.root)[-1] == after)
                    finally:
                        if process.poll() is None:
                            process.kill()
                            process.communicate(timeout=10)
                        release[mode].set()

                rows_before = ledger_rows(library.root)
                check("three original operations keep complete, uncertain and reserved states",
                      [row["state"] for row in rows_before] == ["complete", "uncertain", "reserved"])
                reopened = ConnectionsController(library.root, vault=vault)
                check("reopening settings never grants another request or changes profile bytes",
                      reopened.store.path.read_bytes() == profiles_before and len(calls) == 3)
                try:
                    reopened.run(local, request, output, approved=True, estimate_micros=0)
                except FileExistsError:
                    pass
                else:
                    raise AssertionError("Existing provider output was replaced.")
                check("retained output refuses a duplicate before any new reservation or request",
                      len(calls) == 3 and ledger_rows(library.root) == rows_before
                      and sha256(output.read_bytes()).hexdigest() == report["completed_output_sha256"])

                # The source profile, its genuine native credential (on Windows),
                # and all three ledger states are still PRESENT at backup time.
                archive = root / "active-profile-backup"
                digest = library.backup(archive)
                verify_backup(archive, digest)
                archive_files = {str(path.relative_to(archive)): sha256(path.read_bytes()).hexdigest()
                                 for path in archive.rglob("*") if path.is_file()}
                check("backup excludes active credential, connection and spending-authority bytes",
                      not any("api-connections" in name or "api-operations" in name for name in archive_files)
                      and all(SECRET.encode() not in path.read_bytes()
                              and remote.credential_ref.encode() not in path.read_bytes()
                              for path in archive.rglob("*") if path.is_file()))
                restored_root = restore_backup(archive, root / "restored", digest)
                restored = LibraryApp(restored_root)
                check("actual restore keeps source readable without reviving provider authority",
                      restored.assets.resolve(document["asset"]).read_bytes() == before_source
                      and bool(restored.search(workspace, "recovery"))
                      and ProfileStore(restored.root / "api-connections.json", vault).profiles() == ()
                      and not (restored.root / "api-operations.sqlite").exists())
                check("backup and restore preserve the active source account, ledger and original",
                      reopened.store.path.read_bytes() == profiles_before
                      and ledger_rows(library.root) == rows_before
                      and source_asset.read_bytes() == before_source
                      and vault.get(remote.credential_ref, remote.credential_binding) == SECRET
                      and len(calls) == 3)
                check("restoration does not modify its accepted archive",
                      archive_files == {str(path.relative_to(archive)): sha256(path.read_bytes()).hexdigest()
                                        for path in archive.rglob("*") if path.is_file()})
                check("controlled server encountered no hidden failure", not failures)
                report.update(local_calls=calls, network=network, states=[row["state"] for row in rows_before],
                    backup_manifest_sha256=digest, backup_source_had_active_profile=True,
                    backup_source_had_live_vault_reference=True, backup_archive_files=archive_files,
                    restored_original_sha256=sha256(before_source).hexdigest(), remote_calls=0)
        finally:
            vault.delete(remote.credential_ref, remote.credential_binding)
            try:
                vault.get(remote.credential_ref, remote.credential_binding)
            except (ProviderError, KeyError):
                report["owned_credential_removed"] = True
            else:
                raise AssertionError("The owned synthetic credential was not removed.")
    admit_source(args.source_commit)
    check("recorded product modules and tracked source remained unchanged during qualification",
          report["module_sha256"] == {name: sha256(path.read_bytes()).hexdigest() for name, path in sources.items()})


def main(argv=None):
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--source-commit", required=True)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--require-windows-vault", action="store_true")
    parser.add_argument("--child", choices=("cancel", "crash"))
    parser.add_argument("--root", type=Path)
    parser.add_argument("--cancel-marker", type=Path)
    args = parser.parse_args(argv)
    if args.child and (args.root is None or args.cancel_marker is None):
        parser.error("The owned child needs its exact root and cancellation marker.")
    if not args.child and args.output is None:
        parser.error("The parent requires a new output file.")
    admit_source(args.source_commit)
    if args.child:
        return child(args)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    require(not args.output.exists(), "Never overwrite an earlier qualification receipt.")
    report = {"schema": "resonance-plan7-provider-cancel-recovery/1", "status": "FAIL",
              "source_commit": args.source_commit, "python": sys.version, "platform": platform.platform(),
              "application_installed": False, "checks": [], "model_inference": "NOT_RUN",
              "native_ui_nvda": "NOT_RUN", "paid_calls": 0,
              "network_boundary": "Python process audit plus exact numeric-loopback transport; not an OS firewall claim"}
    try:
        run(args, report)
        report["status"] = "PASS"
    except BaseException:
        report["failure"] = traceback.format_exc()
    with args.output.open("x", encoding="utf-8") as target:
        json.dump(report, target, ensure_ascii=False, indent=2)
        target.write("\n")
    print(json.dumps(report, ensure_ascii=False), flush=True)
    return 0 if report["status"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
