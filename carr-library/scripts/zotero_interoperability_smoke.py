"""Actual Zotero translator interoperability through a disposable local process.

This uses synthetic bibliography records and the pinned upstream translation
server. It never opens a personal Zotero profile, network service or library.
Run after dependency preparation inside a network namespace with loopback only.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request

from carr_library.application import LibraryApp
from carr_library.catalog.reference_exchange import preview_references

ZOTERO_COMMIT = "35d54072bf14a5be674640696a20e4e4095b590a"
TRANSLATORS_COMMIT = "474691f560cf8823de8265f2461c86776e8af0d8"
PORT = 19869


def require(condition, message):
    if not condition:
        raise AssertionError(message)


def sha(path):
    with Path(path).open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def post(endpoint, data, content_type="text/plain"):
    request = urllib.request.Request(
        "http://127.0.0.1:" + str(PORT) + endpoint,
        data=data.encode("utf-8"), headers={"Content-Type": content_type}, method="POST")
    with urllib.request.urlopen(request, timeout=30) as response:
        body = response.read(8 * 1024 * 1024 + 1)
        require(len(body) <= 8 * 1024 * 1024, "Zotero response exceeded the test budget.")
        return body.decode("utf-8"), dict(response.headers)


def git_head(path):
    return subprocess.check_output(
        ["git", "-C", str(path), "rev-parse", "HEAD"], text=True).strip()



def prepare_return_items(imported, source_format):
    """Bind actual API child notes to their parents for the stateless exporter.

    The pinned server imports flat Zotero API objects, but its export ItemGetter
    reads the ordinary embedded notes collection. Preserve the exact returned
    child objects and require the complete two-source graph; no metadata is
    reconstructed from the original input or substituted into a parent field.
    """
    require(source_format in ("csl-json", "ris", "bibtex"), "Unexpected source format.")
    require(type(imported) is list and all(type(item) is dict for item in imported),
            "Zotero import must return item objects.")
    # The pinned RIS translator imports generic TY GEN as journalArticle.
    # This is its fallback, not a publication-type fact supplied by the source
    # catalog. Keep the actual type unchanged and metadata unverified.
    parent_type = "journalArticle" if source_format == "ris" else "document"
    parents = [item for item in imported if item.get("itemType") == parent_type]
    notes = [item for item in imported if item.get("itemType") == "note"]
    require(len(parents) == 2 and len(parents) + len(notes) == len(imported),
            "Zotero must retain exactly two sources of its pinned " + source_format
            + " import type " + parent_type + " and their notes.")
    require(all(type(item.get("key")) is str and item["key"]
                and "parentItem" not in item and item.get("notes", []) == []
                for item in parents), "Zotero returned an ambiguous parent item.")
    by_key = {item["key"]: dict(item) for item in parents}
    require(len(by_key) == 2, "Zotero merged distinct source editions.")
    if source_format == "bibtex":
        require(len(notes) == 2, "Both BibTeX sources must retain their actual child notes.")
        bound = set()
        for note in notes:
            parent = note.get("parentItem")
            require(type(parent) is str and parent in by_key and parent not in bound
                    and type(note.get("note")) is str and bool(note["note"]),
                    "Zotero returned an orphan, duplicate or invalid child note.")
            by_key[parent]["notes"] = [dict(note)]
            bound.add(parent)
        require(bound == set(by_key), "A BibTeX source lost its child note.")
    else:
        require(not notes, "Unexpected child notes in CSL or RIS interchange.")
    return [by_key[item["key"]] for item in parents]


def literal_metadata_roundtrip(root, output, report):
    """Preserve literal punctuation through the actual upstream note parsers."""
    app = LibraryApp(root)
    workspace = app.create_workspace("Literal bibliography metadata")
    title = "Literal metadata {source} — Україна"
    author = "Олена{Організація}"
    editions = ('Друге  {видання}', 'Третє "видання" \\ revised')
    volume = 'II \\ path "$" & ~ ^ _ # %'
    for number, edition in enumerate(editions):
        imported = app.add_text(workspace, title,
            "Independent retained source " + str(number), authors=(author,),
            language="uk", edition=edition, volume=volume)
        require(imported["state"] == "complete", "Literal source did not import.")
    for format in ("csl-json", "ris", "bibtex"):
        payload = app.export_bibliography(workspace, format=format)
        (output / ("literal-export." + format)).write_text(payload, encoding="utf-8")
        imported_text, _headers = post("/import", payload)
        (output / ("literal-zotero-import-" + format + ".json")).write_text(
            imported_text, encoding="utf-8")
        items = prepare_return_items(json.loads(imported_text), format)
        return_format = "ris" if format == "bibtex" else "csl-json"
        translator = "ris" if return_format == "ris" else "csljson"
        export_request = json.dumps(items, ensure_ascii=False)
        (output / ("literal-zotero-export-request-" + format + ".json")).write_text(
            export_request, encoding="utf-8")
        returned, _headers = post("/export?format=" + translator,
                                 export_request, "application/json")
        (output / ("literal-zotero-returned-" + format + "." + return_format)).write_text(
            returned, encoding="utf-8")
        hints = preview_references(returned.encode("utf-8"), format=return_format)
        require(len(hints) == 2 and {h.editions for h in hints} == {(value,) for value in editions},
                "Actual Zotero changed literal edition punctuation: " + format)
        require(all(h.volumes == (volume,) and h.titles == (title,)
                    and h.languages == ("uk",) and h.authors == (author,)
                    and not h.metadata_verified for h in hints),
                "Actual Zotero lost literal metadata or changed source admission: " + format)
        report["checks"].append(format + " actual literal title, author, edition and volume return")


def probe(server_root, source_root, output):
    import carr_library
    installed = Path(carr_library.__file__).resolve().parent
    require(not installed.is_relative_to(source_root / "src"),
            "This gate must import the installed application wheel.")
    require(git_head(server_root) == ZOTERO_COMMIT, "Unexpected Zotero server revision.")
    require(git_head(server_root / "modules/translators") == TRANSLATORS_COMMIT,
            "Unexpected actual translator revision.")
    for relative in ("application.py", "catalog/bibliography.py", "catalog/reference_exchange.py",
                     "catalog/bibliographic_metadata.py", "catalog/ris_preview.py",
                     "research/evidence_export.py"):
        require(sha(installed / relative) == sha(source_root / "src/carr_library" / relative),
                "Installed application differs from selected source: " + relative)

    # A network namespace with only loopback must refuse external IPv4 and IPv6.
    for family, address in ((socket.AF_INET, ("203.0.113.1", 443)),
                            (socket.AF_INET6, ("2001:db8::1", 443))):
        with socket.socket(family, socket.SOCK_STREAM) as connection:
            connection.settimeout(0.5)
            try:
                connection.connect(address)
            except OSError:
                pass
            else:
                raise AssertionError("This acceptance requires external network denial.")

    output.mkdir(parents=True, exist_ok=False)
    report = {
        "status": "RUNNING", "scope": "actual Zotero import/export translators; synthetic sources",
        "zotero_server": ZOTERO_COMMIT, "zotero_translators": TRANSLATORS_COMMIT,
        "application_commit": git_head(source_root.parent),
        "installed_origin": str(installed), "external_network": "DENIED",
        "checks": [], "formats": {}, "desktop_zotero": "NOT_RUN",
        "microsoft_word": "NOT_RUN",
    }
    environment = dict(os.environ)
    environment["NODE_CONFIG"] = json.dumps({"host": "127.0.0.1", "port": PORT})
    environment["DEBUG_LEVEL"] = "0"
    for name in ("HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "http_proxy", "https_proxy", "all_proxy"):
        environment.pop(name, None)
    process = None
    with (output / "zotero-server.log").open("w", encoding="utf-8") as log:
        try:
            process = subprocess.Popen(
                ["node", "src/server.js"], cwd=server_root, env=environment,
                stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT)
            deadline = time.monotonic() + 40
            while True:
                require(process.poll() is None, "The actual Zotero translator process stopped.")
                try:
                    with socket.create_connection(("127.0.0.1", PORT), timeout=0.25):
                        break
                except OSError:
                    if time.monotonic() >= deadline:
                        raise TimeoutError("Zotero did not start within 40 seconds.")
                    time.sleep(0.1)
            with tempfile.TemporaryDirectory(prefix="resonance-zotero-") as work:
                app = LibraryApp(Path(work) / "library")
                workspace = app.create_workspace("Synthetic Zotero interchange")
                excluded = app.create_workspace("Excluded synthetic library")
                collection = app.create_collection(workspace, "Selected editions")
                topic = app.create_topic(workspace, "Private research notes")
                raw_sources = []
                for number, edition in enumerate(("First", "Second"), start=1):
                    raw = "Exact synthetic retained source for edition " + str(number) + "."
                    imported = app.add_text(
                        workspace, "Дослідження залізниць – source study", raw,
                        authors=("Олена",), language="uk", edition=edition,
                        volume="II", collections=(collection,))
                    require(imported["state"] == "complete", "Synthetic source did not import.")
                    raw_sources.append((imported, raw))
                app.add_text(workspace, "Excluded collection marker", "Unselected source.")
                app.add_text(excluded, "Excluded workspace marker", "Another private library.")
                hits = app.search(workspace, "Exact", collection=collection)
                require(len(hits) == 2, "Both real source editions must remain searchable.")
                app.save_hit(workspace, topic, hits[0].ref, hits[0].revision,
                             "PrivateNoteNeverInBibliography")
                before = app.export_outline(workspace, topic)
                evidence_before = app.evidence(workspace, topic)
                manifest_before = {
                    path.relative_to(app.root).as_posix(): sha(path)
                    for path in app.root.rglob("*")
                    if path.is_file() and path.suffix not in (".sqlite", ".sqlite3", ".db")
                    and not path.name.endswith(("-wal", "-shm"))
                }

                for format in ("csl-json", "ris", "bibtex"):
                    payload = app.export_bibliography(
                        workspace, collection=collection, format=format)
                    for excluded_text in ("PrivateNoteNeverInBibliography",
                                          "Excluded collection marker", "Excluded workspace marker"):
                        require(excluded_text not in payload, "Private or unselected data leaked.")
                    (output / ("export." + format)).write_text(payload, encoding="utf-8")
                    imported_text, headers = post("/import", payload)
                    (output / ("zotero-import-" + format + ".json")).write_text(
                        imported_text, encoding="utf-8")
                    imported_items = json.loads(imported_text)
                    items = prepare_return_items(imported_items, format)
                    require(all(item.get("title") == "Дослідження залізниць – source study"
                                for item in items), "Zotero changed the Unicode source title.")
                    require(len({item["key"] for item in items}) == 2,
                            "Zotero merged distinct source editions.")
                    require(all(item.get("language") == "uk" for item in items),
                            "Zotero lost the source language.")
                    require(all(any(c.get("lastName") == "Олена" or c.get("name") == "Олена"
                                    for c in item.get("creators", [])) for item in items),
                            "Zotero lost the Cyrillic author.")
                    # BibTeX metadata notes become genuine Zotero child notes.
                    # Its normal RIS export includes those notes; CSL exports
                    # Extra for the other two formats. No metadata is auto-approved.
                    return_format = "ris" if format == "bibtex" else "csl-json"
                    translator = "ris" if return_format == "ris" else "csljson"
                    export_request = json.dumps(items, ensure_ascii=False)
                    (output / ("zotero-export-request-" + format + ".json")).write_text(
                        export_request, encoding="utf-8")
                    returned, returned_headers = post(
                        "/export?format=" + translator, export_request,
                        "application/json")
                    (output / ("zotero-returned-" + format + "." + return_format)).write_text(
                        returned, encoding="utf-8")
                    hints = preview_references(returned.encode("utf-8"), format=return_format)
                    require(len(hints) == 2, "Returned bibliography did not reopen as two preview records.")
                    require(all(h.titles == ("Дослідження залізниць – source study",) for h in hints),
                            "Returned bibliography did not preserve the exact source title.")
                    require({h.editions for h in hints} == {("First",), ("Second",)},
                            "Zotero lost the distinct source editions during interchange: " + format)
                    require(all(h.volumes == ("II",) and h.languages == ("uk",) for h in hints),
                            "Zotero lost the source volume or language during interchange.")
                    require(all("Олена" in h.authors for h in hints),
                            "Returned bibliography lost the Cyrillic author.")
                    require(all(not h.metadata_verified for h in hints),
                            "External metadata cannot approve a source quotation.")
                    report["formats"][format] = {
                        "status": "PASS", "records": len(items),
                        "imported_objects": len(imported_items),
                        "actual_child_notes": len(imported_items) - len(items),
                        "import_translator": headers.get("Zotero-Translator-ID"),
                        "returned_preview": "PASS", "return_format": return_format,
                        "source_approval": "UNCHANGED",
                        "zotero_item_types": [item.get("itemType") for item in items],
                        "edition_fields": [item.get("edition") for item in items],
                        "extra_fields": [item.get("extra") for item in items],
                    }
                    report["checks"].append(format + " actual import and " + return_format + " return")
                require(app.export_outline(workspace, topic) == before,
                        "External interchange changed the saved research outline.")
                require(app.evidence(workspace, topic) == evidence_before,
                        "External interchange changed saved citation identity.")
                for imported, raw in raw_sources:
                    require(app.assets.resolve(imported["asset"]).read_bytes() == raw.encode("utf-8"),
                            "External interchange changed a retained original.")
                after = {
                    path.relative_to(app.root).as_posix(): sha(path)
                    for path in app.root.rglob("*")
                    if path.is_file() and path.suffix not in (".sqlite", ".sqlite3", ".db")
                    and not path.name.endswith(("-wal", "-shm"))
                }
                require(after == manifest_before, "External interchange altered retained library files.")
                report["checks"].extend(["retained originals unchanged", "saved citations unchanged",
                                         "private notes excluded", "workspace and collection scope"])
                literal_metadata_roundtrip(Path(work) / "literal-library", output, report)
                report["status"] = "PASS"
        except Exception as error:
            report["status"] = "FAIL"
            report["error"] = str(error)
            raise
        finally:
            if process is not None:
                process.terminate()
                try:
                    process.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait(timeout=10)
            (output / "result.json").write_text(
                json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--zotero-root", required=True, type=Path)
    parser.add_argument("--source-root", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    probe(args.zotero_root.resolve(), args.source_root.resolve(), args.output.resolve())


if __name__ == "__main__":
    main()
