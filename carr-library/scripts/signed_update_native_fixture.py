"""Synthetic local TLS/TUF fixture for the installed signed-update GUI gate.

Keys are generated only in the disposable qualification directory. They are
never a production publisher, a shipped trust root, or an application override.
The target is the actual complete sealed bundle, copied without executing it.
"""
from __future__ import annotations

import argparse
import base64
from datetime import datetime, timedelta, timezone
from hashlib import sha256
import http.server
import ipaddress
import json
import os
from pathlib import Path
import re
import socket
import ssl
import stat
import threading
import zipfile

SCHEMA = "resonance-synthetic-native-update-fixture/1"
PRODUCT = "resonance-native-update-fixture"
CHANNEL = "synthetic"
TARGET = "release.zip"
MAXIMUM = 2 * 1024**3
ROLES = ("root", "targets", "snapshot", "timestamp")


def plain(path):
    path = Path(path)
    info = path.lstat()
    if (not stat.S_ISREG(info.st_mode) or info.st_nlink != 1
            or getattr(info, "st_file_attributes", 0) & 0x400):
        raise ValueError("Use one ordinary retained fixture file.")
    return info


def read_small(path, maximum=1024**2):
    info = plain(path)
    if not 0 < info.st_size <= maximum:
        raise ValueError("The fixture file exceeds its bound.")
    raw = Path(path).read_bytes()
    if len(raw) != info.st_size or not os.path.samestat(info, Path(path).lstat()):
        raise ValueError("The fixture file changed while reading.")
    return raw


def digest_file(path, maximum=MAXIMUM):
    info = plain(path)
    if not 0 <= info.st_size <= maximum:
        raise ValueError("The fixture payload exceeds its bound.")
    value, used = sha256(), 0
    with Path(path).open("rb") as stream:
        if not os.path.samestat(info, os.fstat(stream.fileno())):
            raise ValueError("The fixture file changed before reading.")
        for block in iter(lambda: stream.read(1024**2), b""):
            used += len(block)
            if used > maximum:
                raise ValueError("The fixture payload grew beyond its bound.")
            value.update(block)
        after = os.fstat(stream.fileno())
    if (used != info.st_size or info.st_size != after.st_size
            or info.st_mtime_ns != after.st_mtime_ns
            or not os.path.samestat(info, Path(path).lstat())):
        raise ValueError("The fixture file changed while hashing.")
    return value.hexdigest(), used


def write_new(path, raw):
    with Path(path).open("xb") as stream:
        stream.write(raw)
        stream.flush()
        os.fsync(stream.fileno())


def encoded(value):
    return (json.dumps(value, sort_keys=True, ensure_ascii=True, indent=2) + "\n").encode("utf-8")


def prepare(work, source_commit, source_tree, port):
    if (not re.fullmatch("[0-9a-f]{40}", source_commit)
            or not re.fullmatch("[0-9a-f]{40}", source_tree)
            or type(port) is not int or not 1024 <= port <= 65535):
        raise ValueError("Use exact source identities and one unprivileged local port.")
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import ed25519, rsa
    from cryptography.x509.oid import NameOID, ExtendedKeyUsageOID
    from securesystemslib.signer import CryptoSigner
    from tuf.api.metadata import Metadata, Root
    from carr_library.security.update_source import PROFILE_SCHEMA, parse_owner_source

    work = Path(work).absolute()
    work.mkdir(parents=False, exist_ok=False)
    (work / "keys").mkdir()
    (work / "repository").mkdir()
    (work / "repository/metadata").mkdir()
    (work / "repository/targets").mkdir()
    expires = datetime.now(timezone.utc) + timedelta(days=2)
    root = Metadata(Root(expires=expires, consistent_snapshot=True))
    signers = {}
    for role in ROLES:
        private = ed25519.Ed25519PrivateKey.generate()
        signers[role] = CryptoSigner(private)
        root.signed.add_key(signers[role].public_key, role)
        write_new(work / "keys" / (role + ".pem"), private.private_bytes(
            serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
            serialization.NoEncryption()))
    root.sign(signers["root"])
    bootstrap = root.to_bytes()
    write_new(work / "repository/metadata/1.root.json", bootstrap)
    endpoint = f"https://127.0.0.1:{port}/updates/"
    profile = encoded({
        "schema": PROFILE_SCHEMA, "installed_source_commit": source_commit,
        "product": PRODUCT, "channel": CHANNEL, "current_build": 1,
        "target": TARGET, "endpoint": endpoint,
        "bootstrap_root_base64": base64.b64encode(bootstrap).decode("ascii"),
        "bootstrap_sha256": sha256(bootstrap).hexdigest(),
    })
    checksum = sha256(profile).hexdigest()
    parse_owner_source(profile, expected_sha256=checksum, source_commit=source_commit)
    write_new(work / "owner-source.json", profile)

    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    subject = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME,
        "Resonance synthetic local update qualification")])
    now = datetime.now(timezone.utc)
    certificate = (x509.CertificateBuilder().subject_name(subject).issuer_name(subject)
        .public_key(key.public_key()).serial_number(x509.random_serial_number())
        .not_valid_before(now - timedelta(minutes=5)).not_valid_after(now + timedelta(days=1))
        .add_extension(x509.SubjectAlternativeName([
            x509.IPAddress(ipaddress.ip_address("127.0.0.1"))]), critical=False)
        .add_extension(x509.BasicConstraints(ca=True, path_length=0), critical=True)
        .add_extension(x509.ExtendedKeyUsage([ExtendedKeyUsageOID.SERVER_AUTH]), critical=False)
        .sign(key, hashes.SHA256()))
    der = certificate.public_bytes(serialization.Encoding.DER)
    write_new(work / "tls.der", der)
    write_new(work / "tls.pem", certificate.public_bytes(serialization.Encoding.PEM))
    write_new(work / "keys/tls.pem", key.private_bytes(serialization.Encoding.PEM,
        serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))
    state = {
        "schema": SCHEMA, "source_commit": source_commit, "source_tree": source_tree,
        "endpoint": endpoint, "port": port, "profile_sha256": checksum,
        "bootstrap_sha256": sha256(bootstrap).hexdigest(),
        "tls_der_sha256": sha256(der).hexdigest(),
        "tls_thumbprint": certificate.fingerprint(hashes.SHA1()).hex().upper(),
        "authority": "SYNTHETIC_LOCAL_QUALIFICATION_ONLY",
    }
    write_new(work / "fixture.json", encoded(state))
    return state


def read_state(work):
    work = Path(work).resolve(strict=True)
    value = json.loads(read_small(work / "fixture.json"))
    if (type(value) is not dict or value.get("schema") != SCHEMA
            or value.get("authority") != "SYNTHETIC_LOCAL_QUALIFICATION_ONLY"
            or value.get("endpoint") != f"https://127.0.0.1:{value.get('port')}/updates/"):
        raise ValueError("This is not the exact local synthetic fixture.")
    for name, field in (("owner-source.json", "profile_sha256"),
                        ("repository/metadata/1.root.json", "bootstrap_sha256"),
                        ("tls.der", "tls_der_sha256")):
        if sha256(read_small(work / name)).hexdigest() != value[field]:
            raise ValueError("An admitted synthetic fixture input changed.")
    from carr_library.security.update_source import parse_owner_source
    from cryptography import x509
    from cryptography.hazmat.primitives import serialization
    pem = read_small(work / "tls.pem")
    certificate = x509.load_pem_x509_certificate(pem)
    if (certificate.public_bytes(serialization.Encoding.DER) != read_small(work / "tls.der")
            or certificate.public_bytes(serialization.Encoding.PEM) != pem):
        raise ValueError("The served TLS certificate differs from the admitted root.")
    source = parse_owner_source(read_small(work / "owner-source.json"),
        expected_sha256=value["profile_sha256"], source_commit=value["source_commit"])
    if source.endpoint != value["endpoint"]:
        raise ValueError("The sealed profile and local endpoint disagree.")
    return value


def bundle_inventory(bundle, manifest):
    from carr_library.security.updates import relative_path
    files = manifest.get("files")
    if type(files) is not dict or not 1 <= len(files) <= 50000:
        raise ValueError("The complete bundle has no bounded sealed inventory.")
    actual, paths, total = set(), 0, 0
    for parent, directories, names in os.walk(bundle, followlinks=False):
        paths += len(directories) + len(names)
        if paths > 100001:
            raise ValueError("The complete fixture inventory exceeds its path bound.")
        for name in directories:
            info = (Path(parent) / name).lstat()
            if (not stat.S_ISDIR(info.st_mode)
                    or getattr(info, "st_file_attributes", 0) & 0x400):
                raise ValueError("The bundle contains a redirected directory.")
        for name in names:
            path = Path(parent) / name
            plain(path)
            actual.add(path.relative_to(bundle).as_posix())
    if actual != set(files) | {"bundle-manifest.json"}:
        raise ValueError("The complete bundle inventory changed.")
    if ".venv" in {name.split("/")[0] for name in actual}:
        raise ValueError("The fixture target must be an uninstalled complete bundle.")
    for name, checksum in files.items():
        relative_path(name)
        if not re.fullmatch("[0-9a-f]{64}", checksum):
            raise ValueError("The complete bundle has an invalid file identity.")
        actual_hash, size = digest_file(bundle / name, 4 * 1024**3)
        total += size
        if total > 4 * 1024**3 or actual_hash != checksum:
            raise ValueError("A sealed bundle byte changed or exceeds the aggregate bound.")
    return files


def publish(work, bundle, verify_bundle):
    from cryptography.hazmat.primitives.serialization import load_pem_private_key
    from securesystemslib.signer import CryptoSigner
    from tuf.api.metadata import Metadata, Targets, Snapshot, Timestamp, TargetFile, MetaFile
    from carr_library.storage.revisions import SCHEMAS

    work, bundle = Path(work).resolve(strict=True), Path(bundle).resolve(strict=True)
    state = read_state(work)
    if work.is_relative_to(bundle) or bundle.is_relative_to(work):
        raise ValueError("Keep the synthetic fixture separate from the sealed application.")
    if (work / "target.json").exists():
        raise FileExistsError("This synthetic fixture was already published.")
    raw = read_small(bundle / "bundle-manifest.json", 16 * 1024**2)
    manifest = json.loads(raw)
    verify_bundle(bundle, manifest_bytes=raw)
    if (manifest.get("source_commit") != state["source_commit"]
            or manifest.get("source_tree") != state["source_tree"]
            or not manifest.get("bundled_python") or not manifest.get("bundled_native_runtime")):
        raise ValueError("The target is not the exact full native application bundle.")
    files = bundle_inventory(bundle, manifest)
    if files.get("updates/owner-source.json") != state["profile_sha256"]:
        raise ValueError("The synthetic owner source was not sealed by the actual builder.")
    application = json.loads(read_small(bundle / "application-source.json", 16384))
    if (application.get("source_commit") != state["source_commit"]
            or application.get("source_tree") != state["source_tree"]
            or application.get("project_name") != "universal-research-library"):
        raise ValueError("The target application source receipt differs.")
    archive_path = work / "release.zip"
    with archive_path.open("xb") as output:
        with zipfile.ZipFile(output, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=1) as archive:
            for name in sorted(set(files) | {"bundle-manifest.json"}):
                expected = sha256(raw).hexdigest() if name == "bundle-manifest.json" else files[name]
                path = bundle / name
                before = plain(path)
                digest = sha256()
                with path.open("rb") as source, archive.open(name, "w", force_zip64=True) as target:
                    if not os.path.samestat(before, os.fstat(source.fileno())):
                        raise ValueError("The sealed source changed before archive reading.")
                    for block in iter(lambda: source.read(1024**2), b""):
                        digest.update(block)
                        target.write(block)
                    if (not os.path.samestat(before, path.lstat())
                            or os.fstat(source.fileno()).st_size != before.st_size
                            or digest.hexdigest() != expected):
                        raise ValueError("The sealed source changed during archive reading.")
        output.flush()
        os.fsync(output.fileno())
    if read_small(bundle / "bundle-manifest.json", 16 * 1024**2) != raw:
        raise ValueError("The sealed manifest changed during archiving.")
    bundle_inventory(bundle, manifest)
    checksum, size = digest_file(archive_path)
    info = TargetFile(size, {"sha256": checksum}, TARGET)
    info.unrecognized_fields["custom"] = {
        "schema": 1, "kind": "carr-application", "product": PRODUCT, "channel": CHANNEL,
        "version": application["project_version"], "build": 2,
        "source_commit": state["source_commit"], "data_schema": max(SCHEMAS),
        "notes": "Synthetic owner and build counter; actual unchanged application payload. No live publisher.",
    }
    expires = datetime.now(timezone.utc) + timedelta(days=1)
    targets = Metadata(Targets(expires=expires))
    targets.signed.targets[TARGET] = info
    root = Metadata.from_bytes(read_small(work / "repository/metadata/1.root.json"))

    def signed(role, metadata):
        private = load_pem_private_key(read_small(work / "keys" / (role + ".pem")), password=None)
        metadata.sign(CryptoSigner(private))
        root.signed.verify_delegate(role, metadata.signed_bytes, metadata.signatures)
        return metadata.to_bytes()

    targets_raw = signed("targets", targets)
    snapshot = Metadata(Snapshot(expires=expires))
    snapshot.signed.meta = {"targets.json": MetaFile.from_data(1, targets_raw, ["sha256"])}
    snapshot_raw = signed("snapshot", snapshot)
    timestamp = Metadata(Timestamp(expires=expires))
    timestamp.signed.snapshot_meta = MetaFile.from_data(1, snapshot_raw, ["sha256"])
    timestamp_raw = signed("timestamp", timestamp)
    destination = work / "repository/targets" / (checksum + "." + TARGET)
    if os.path.lexists(destination):
        raise FileExistsError("The synthetic target destination already exists.")
    archive_path.rename(destination)
    for name, value in (("1.targets.json", targets_raw), ("1.snapshot.json", snapshot_raw),
                        ("timestamp.json", timestamp_raw)):
        write_new(work / "repository/metadata" / name, value)
    receipt = {
        "schema": SCHEMA, "status": "PREPARED_SYNTHETIC_FIXTURE",
        "source_commit": state["source_commit"], "source_tree": state["source_tree"],
        "manifest_sha256": sha256(raw).hexdigest(), "profile_sha256": state["profile_sha256"],
        "target": TARGET, "sha256": checksum, "bytes": size,
        "version": application["project_version"], "build": 2,
        "sealed_files": len(files), "publisher": "SYNTHETIC_ONLY",
    }
    write_new(work / "target.json", encoded(receipt))
    return receipt


class LocalHttpsSource:
    """Actual local TLS bytes, including one deliberately paused real transfer."""
    def __init__(self, work):
        self.work = Path(work).resolve(strict=True)
        self.state = read_state(self.work)
        self.target = json.loads(read_small(self.work / "target.json"))
        self.records, self.errors = [], []
        self.lock = threading.Lock()
        self.pause_next, self.paused, self.release, self.stopped = (
            threading.Event() for _ in range(4))
        self.server = self.thread = None

    def __enter__(self):
        owner = self
        class Handler(http.server.BaseHTTPRequestHandler):
            def log_message(self, *_args):
                return

            def do_GET(self):
                row = {"path": self.path, "range": self.headers.get("Range"),
                       "bytes": 0, "status": None, "tls": self.connection.version()}
                with owner.lock:
                    if len(owner.records) >= 128:
                        owner.errors.append("request bound")
                        self.send_error(429)
                        return
                    owner.records.append(row)
                allowed = {
                    "/updates/metadata/1.root.json": owner.work / "repository/metadata/1.root.json",
                    "/updates/metadata/1.targets.json": owner.work / "repository/metadata/1.targets.json",
                    "/updates/metadata/1.snapshot.json": owner.work / "repository/metadata/1.snapshot.json",
                    "/updates/metadata/timestamp.json": owner.work / "repository/metadata/timestamp.json",
                }
                target_path = "/updates/targets/" + owner.target["sha256"] + "." + TARGET
                allowed[target_path] = owner.work / "repository/targets" / (
                    owner.target["sha256"] + "." + TARGET)
                path = allowed.get(self.path)
                if path is None:
                    row["status"] = 404
                    self.send_error(404)
                    return
                target = self.path == target_path
                info = plain(path)
                offset = 0
                if row["range"] is not None:
                    match = re.fullmatch(r"bytes=(0|[1-9][0-9]*)-", row["range"])
                    if not target or not match or not 0 < int(match[1]) < info.st_size:
                        row["status"] = 416
                        self.send_error(416)
                        return
                    offset = int(match[1])
                row["status"] = 206 if offset else 200
                self.send_response(row["status"])
                self.send_header("Content-Length", str(info.st_size - offset))
                self.send_header("Connection", "close")
                if offset:
                    self.send_header("Content-Range", f"bytes {offset}-{info.st_size - 1}/{info.st_size}")
                self.end_headers()
                pause = target and owner.pause_next.is_set()
                if pause:
                    owner.pause_next.clear()
                try:
                    with path.open("rb") as stream:
                        if not os.path.samestat(info, os.fstat(stream.fileno())):
                            raise ValueError("The actual local response file changed.")
                        stream.seek(offset)
                        while not owner.stopped.is_set():
                            block = stream.read(65536)
                            if not block:
                                row["complete"] = True
                                return
                            self.wfile.write(block)
                            self.wfile.flush()
                            with owner.lock:
                                row["bytes"] += len(block)
                            if pause:
                                pause = False
                                owner.paused.set()
                                while not owner.release.wait(.05):
                                    if owner.stopped.is_set():
                                        return
                except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError, ssl.SSLError):
                    row["client_disconnected"] = True
                except Exception as error:
                    owner.errors.append(type(error).__name__ + ": " + str(error)[:512])

        context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        context.minimum_version = ssl.TLSVersion.TLSv1_2
        context.load_cert_chain(self.work / "tls.pem", self.work / "keys/tls.pem")
        class OwnedServer(http.server.ThreadingHTTPServer):
            daemon_threads = False
            allow_reuse_address = False

            def get_request(self):
                connection, address = super().get_request()
                connection.settimeout(5)
                try:
                    return context.wrap_socket(connection, server_side=True), address
                except BaseException:
                    connection.close()
                    raise
        server = OwnedServer(("127.0.0.1", self.state["port"]), Handler,
                             bind_and_activate=False)
        if os.name == "nt":
            server.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        try:
            server.server_bind()
            server.server_activate()
            self.server = server
            self.thread = threading.Thread(target=server.serve_forever,
                kwargs={"poll_interval": .05}, name="owned-synthetic-update-server")
            self.thread.start()
        except BaseException:
            server.server_close()
            raise
        return self

    def snapshot(self):
        with self.lock:
            return [dict(row) for row in self.records]

    def __exit__(self, *_args):
        self.stopped.set()
        self.release.set()
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(5)
        if self.thread.is_alive():
            raise RuntimeError("The owned synthetic TLS server did not stop.")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="operation", required=True)
    first = sub.add_parser("prepare")
    first.add_argument("--work", type=Path, required=True)
    first.add_argument("--source-commit", required=True)
    first.add_argument("--source-tree", required=True)
    first.add_argument("--checkout", type=Path, required=True)
    first.add_argument("--port", type=int, default=18443)
    second = sub.add_parser("publish")
    second.add_argument("--work", type=Path, required=True)
    second.add_argument("--bundle", type=Path, required=True)
    second.add_argument("--checkout", type=Path, required=True)
    args = parser.parse_args(argv)
    # Preparation is a declared source/build role, never the installed GUI role.
    import sys
    checkout = args.checkout.resolve(strict=True)
    sys.path[:0] = [str(checkout / "src"), str(checkout)]
    if args.operation == "prepare":
        result = prepare(args.work, args.source_commit, args.source_tree, args.port)
    else:
        import runpy
        verifier = runpy.run_path(str(args.checkout / "packaging/install_windows.py"))["verify"]
        result = publish(args.work, args.bundle, verifier)
    print(json.dumps(result, sort_keys=True), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
