"""D10-B diagnostic corpus acquisition, not a production OCR acceptance verdict.

Predeclared pages, validated Wikimedia proofreading status and per-file rights.
Preserve raw revision + rendered reference and scan bytes before OCR. No training.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import time
from urllib.parse import urlencode, urlsplit
from urllib.request import Request, urlopen

from bs4 import BeautifulSoup
from PIL import Image

# Fixed source groups, no selection based on OCR output.
SOURCES = (
    ("uk", "Дмитро Яворницький. Оповідання столітнього діда про запорожців. 1923.pdf", (6, 8, 10, 12)),
    ("uk", "Винниченко В. Раб краси (1927).djvu", (10, 12, 14, 16)),
    ("en", "'Tis Sixty Years Since.djvu", (10, 12, 14, 16)),
    ("en", "(Commercial character) The Joseph Fisher lecture in commerce, delivered at the University of Adelaide (IA commercialcharac00jessrich).pdf", (10, 12, 14, 16)),
)
HOSTS = {"uk.wikisource.org", "en.wikisource.org", "commons.wikimedia.org",
         "upload.wikimedia.org", "thumb.wikimedia.org"}
PREFIX = {"uk": "Сторінка:", "en": "Page:"}
LANG = {"uk": "ukr", "en": "eng"}
MAX_BYTES = 16 * 1024 * 1024

# Pinned identities from the initial 15 admitted pages. The refused page stays
# in SOURCES and may not be silently substituted. Render, not optical DPI claim.
ORIGINAL_SHA1 = {
    SOURCES[0][1]: "7d08eed30ef0d63e9f1e97d236e68c6e20ee02ad",
    SOURCES[1][1]: "e301abc7661b3252e5ad320ef4f202a7c0fea891",
    SOURCES[2][1]: "ca13c3e4265c5f05aba8a3f67b68c0bf01bbf232",
    SOURCES[3][1]: "636e05286944f82b5b249b80de3450d638e578b9",
}
REFERENCE_PINS = {
    (SOURCES[0][1], 6): (622914, "0192c8cfd2bbd0834df7dcbc1f4861d382fe46317c93bebf8c7761f8e6e65ad8"),
    (SOURCES[0][1], 8): (756145, "403bba5f26c0f54c2657ab14ddd032e3fbc167d51dcccdce2fca411016323959"),
    (SOURCES[0][1], 10): (695280, "34e0173de8cf9e713f44c37d1908b1c87d68fe6ea5460f4d6f01be4e8e2510a3"),
    (SOURCES[0][1], 12): (622946, "3c955d599e1ea346383f76d654838cf617939ef72f56f4e4358630f66ca82341"),
    (SOURCES[1][1], 10): (876897, "9f0581dd0530f3ba35eef06354fbeec01169763ceb14d943bc31c8653346fb87"),
    (SOURCES[1][1], 12): (876901, "b1201128219fc4eb8d81e9456966d1b04a5c989006a87c1c835c9b2ba5afdcac"),
    (SOURCES[1][1], 14): (876909, "81a818cdeecc9b25499b1a2c6ce9f03129d18ecb6200aa425a2acc38b32faf36"),
    (SOURCES[1][1], 16): (876913, "c7442059b3c21bb268c74628af7c431ceedc80dfa2644db7dca2c18cfdc7c927"),
    (SOURCES[2][1], 12): (13865401, "1f03cf2f1f716a80dee08616f7681ef799bca08b1e25e980e6952a4f2db889a3"),
    (SOURCES[2][1], 14): (13865402, "305eb029e3c4b75eb80425975642fe3fcb542647d9bbbfbf4c1f3cf2b5377b3c"),
    (SOURCES[2][1], 16): (13865403, "2b7f9fa9a9a2f300379916c09033329e296dfdad1770896c93dbd7c3a220325d"),
    (SOURCES[3][1], 10): (11497247, "c6ec98bc9f3760c0c4cf9cdbb1d08ba2ac1f8f17a15160deece5b18c4935b0d7"),
    (SOURCES[3][1], 12): (11497400, "65dd70aec5c98524aceca7407f06e9780c7cdee7c12781a175d24b8d6f305e4c"),
    (SOURCES[3][1], 14): (11497264, "b5d4ae7202d7d30c7b37bf95ea25e3d080f9261a7cd25cd9d0fabf31a167f2c8"),
    (SOURCES[3][1], 16): (11497273, "d0f6b0d9dc6e17116f0ffff1d4c6d4cf754afdbdc5b7da54039bdea7bf20690e"),
}
MAX_ORIGINAL_BYTES = 128 * 1024 * 1024
RENDER_EDGE = 3000

def original_and_render(root, filename, n, info):
    expected = ORIGINAL_SHA1[filename]
    if info.get("sha1") != expected:
        raise ValueError("original revision changed")
    size = info.get("size")
    if type(size) is not int or not 0 < size <= MAX_ORIGINAL_BYTES:
        raise ValueError("original exceeds size budget or size not declared")
    originals = root.parent / "originals"
    originals.mkdir(exist_ok=True)
    suffix = Path(filename).suffix.lower()
    original = originals / (expected + suffix)
    if not original.exists():
        data = fetch(info["url"], limit=size)
        if len(data) != size or hashlib.sha1(data).hexdigest() != expected:
            raise ValueError("downloaded original identity mismatch")
        if suffix == ".pdf" and not data.startswith(b"%PDF-"):
            raise ValueError("invalid PDF original")
        if suffix == ".djvu" and not data.startswith(b"AT&TFORM"):
            raise ValueError("invalid DjVu original")
        original.write_bytes(data)
    if original.stat().st_size != size or hashlib.sha1(original.read_bytes()).hexdigest() != expected:
        raise ValueError("cached original identity mismatch")
    scanpath = root / "scan.png"
    if suffix == ".pdf":
        cmd = ["pdftoppm", "-f", str(n), "-l", str(n), "-singlefile", "-scale-to",
               str(RENDER_EDGE), "-gray", "-png", str(original), str(scanpath.with_suffix(""))]
    elif suffix == ".djvu":
        ppm = root / "render.ppm"
        cmd = ["ddjvu", "-page=" + str(n), "-size=3000x3000", "-aspect=yes",
               "-format=ppm", str(original), str(ppm)]
    else:
        raise ValueError("unsupported original format")
    result = subprocess.run(cmd, capture_output=True, timeout=90)
    (root / "render.log").write_bytes(result.stdout + result.stderr)
    if result.returncode:
        raise ValueError("original render failed")
    if suffix == ".djvu":
        with Image.open(ppm) as im:
            if max(im.size) > RENDER_EDGE or im.width * im.height > 9_000_000:
                raise ValueError("DjVu render exceeds bound")
            im.convert("L").save(scanpath, format="PNG")
        ppm.unlink()
    with Image.open(scanpath) as im:
        if im.format != "PNG" or max(im.size) > RENDER_EDGE or im.width * im.height > 9_000_000 or min(im.size) < 500:
            raise ValueError("invalid or over-budget original-source render")
        dimensions = list(im.size)
        im.verify()
    if hashlib.sha1(original.read_bytes()).hexdigest() != expected:
        raise ValueError("original changed during render")
    return scanpath, {"original_sha1": expected, "original_sha256": digest(original.read_bytes()),
                      "original_size": size, "render_command": cmd, "render_dimensions": dimensions,
                      "render_scope": "bounded original-source render; not optical resolution"}


def digest(b):
    return hashlib.sha256(b).hexdigest()


def write_json(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def fetch(url, limit=MAX_BYTES):
    if urlsplit(url).scheme != "https" or urlsplit(url).hostname not in HOSTS:
        raise ValueError("unapproved source URL")
    request = Request(url, headers={"User-Agent": "ResonanceOCRQualification/1.0 (https://github.com/Oleksii-debug/AudioTacticalFPS; public proofread scan research)"})
    with urlopen(request, timeout=30) as resp:
        if urlsplit(resp.geturl()).hostname not in HOSTS or urlsplit(resp.geturl()).scheme != "https":
            raise ValueError("unapproved final source")
        data = resp.read(limit + 1)
    if len(data) > limit:
        raise ValueError("source exceeds bounded acquisition size")
    time.sleep(0.35)
    return data


def api(host, **params):
    data = json.loads(fetch("https://" + host + "/w/api.php?" + urlencode(
        {"format": "json", "formatversion": 2, **params})))
    if "error" in data:
        raise ValueError(str(data["error"]))
    return data


def only_page(value):
    pages = value["query"]["pages"]
    if len(pages) != 1 or pages[0].get("missing"):
        raise ValueError("expected exactly one source page")
    return pages[0]


def validate_rights(info):
    meta = info["extmetadata"]
    label = meta.get("LicenseShortName", {}).get("value", "").strip()
    if not (label in {"Public domain", "PDM", "CC0", "CC0 1.0"} or
            re.fullmatch(r"CC BY(?:-SA)? [1-4]\.[05]", label)):
        raise ValueError("unreviewed or non-permissive scan license: " + label)
    if not info.get("sha1") or not info.get("descriptionurl") or not info.get("thumburl"):
        raise ValueError("scan identity or attribution missing")
    if meta.get("Restrictions", {}).get("value", "").strip():
        raise ValueError("scan has additional rights restrictions")
    return label


def normalize_space(s):
    # Only whitespace. Do not fold case, punctuation, apostrophes, or letters.
    return " ".join(s.split())


def cer_counts(a, b):
    # Bound complexity; full Unicode codepoints, no typography normalization.
    if not a or max(len(a), len(b)) > 12000:
        raise ValueError("empty or over-budget reference")
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        row = [i]
        for j, cb in enumerate(b, 1):
            row.append(min(row[-1] + 1, prev[j] + 1, prev[j-1] + (ca != cb)))
        prev = row
    return prev[-1], len(a)


def acquire(root, wiki, filename, n):
    host = wiki + ".wikisource.org"
    title = PREFIX[wiki] + filename + "/" + str(n)
    # Fetch current revision and proofreading status in the same response.
    page = only_page(api(host, action="query", prop="proofread|revisions",
                         titles=title, rvprop="ids|timestamp|content", rvslots="main"))
    if page.get("proofread", {}).get("quality") != 4:
        raise ValueError("page not independently validated by Wikisource")
    revision = page["revisions"][0]
    oldid = revision["revid"]
    pin = REFERENCE_PINS.get((filename, n))
    if pin is None or oldid != pin[0]:
        raise ValueError("reference not part of initially admitted pinned revision set")
    raw = revision["slots"]["main"]["content"]
    rendered = api(host, action="parse", oldid=oldid, prop="text|revid")["parse"]
    if rendered["revid"] != oldid:
        raise ValueError("rendered revision mismatch")
    html = rendered["text"]
    # Preserve exact raw and rendered reference; layout-normalized score provisional.
    soup = BeautifulSoup(html, "html.parser")
    bodies = soup.select(".pagetext")
    if len(bodies) != 1:
        raise ValueError("ambiguous rendered page body")
    body = bodies[0]
    for node in body.select("style, script, .mw-editsection, .noprint"):
        node.decompose()
    truth = normalize_space(body.get_text(" ", strip=True))
    if digest(truth.encode("utf-8")) != pin[1]:
        raise ValueError("rendered reference differs from pinned evidence")
    if len(truth) < 100:
        raise ValueError("no sufficiently substantial verified page body")
    info_page = only_page(api("commons.wikimedia.org", action="query",
        prop="imageinfo", titles="File:" + filename, iiprop="url|sha1|timestamp|size|extmetadata",
        iiurlwidth=1800, iiurlparam=f"page{n}-1800px"))
    info = info_page["imageinfo"][0]
    license_name = validate_rights(info)
    scanpath, render = original_and_render(root, filename, n, info)
    scan = scanpath.read_bytes()
    (root / "reference.wikitext").write_text(raw, encoding="utf-8")
    (root / "reference.html").write_text(html, encoding="utf-8")
    (root / "reference.txt").write_text(truth, encoding="utf-8")
    result = {"source_page": title, "revision": oldid, "revision_timestamp": revision["timestamp"],
              "reference_url": "https://" + host + "/w/index.php?oldid=" + str(oldid),
              "contributors": "https://" + host + "/w/index.php?title=" + urlencode({"t": title})[2:] + "&action=history",
              "reference_license": "CC BY-SA 4.0; Wikisource contributors",
              "source_file": info_page["title"], "source_file_sha1": info["sha1"],
              "scan_sha256": digest(scan), "scan_license": license_name, "scan_info": info,
              "reference_sha256": digest(truth.encode("utf-8")), "page_number": n, "language": wiki,
              "quality_status": "PROVISIONAL_LAYOUT_SCORE_ONLY", **render}
    write_json(root / "source.json", result)
    return truth, scanpath, result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--tessdata", type=Path, required=True)
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=False)
    models = {l: digest((args.tessdata / (l + ".traineddata")).read_bytes()) for l in LANG.values()}
    report = {"scope": "PINNED_ORIGINAL_SOURCE_RENDER; NOT_RELEASE_ACCEPTANCE",
              "engine": subprocess.check_output(["tesseract", "--version"], text=True).splitlines()[0],
              "model_sha256": models, "sources": SOURCES, "rows": []}
    for i, (wiki, filename, numbers) in enumerate(SOURCES):
        for n in numbers:
            root = args.out / f"{i:02}-{wiki}-{n:03}"
            root.mkdir()
            row = {"group": i, "lang": wiki, "filename": filename, "page": n}
            try:
                truth, path, source = acquire(root, wiki, filename, n)
                row.update(source)
                row["observations"] = []
                for psm in (3, 6):
                    cmd = ["tesseract", str(path), "stdout", "--tessdata-dir", str(args.tessdata),
                           "-l", LANG[wiki], "--psm", str(psm)]
                    p = subprocess.run(cmd, capture_output=True, timeout=90, env={**os.environ, "OMP_THREAD_LIMIT": "1"})
                    (root / f"psm{psm}.log").write_bytes(p.stderr)
                    (root / f"psm{psm}.txt").write_bytes(p.stdout)
                    if p.returncode:
                        raise ValueError(f"OCR exit {p.returncode}")
                    actual = normalize_space(p.stdout.decode("utf-8"))
                    errors, chars = cer_counts(truth, actual)
                    row["observations"].append({"psm": psm, "command": cmd, "errors": errors,
                                                "characters": chars, "cer": errors/chars,
                                                "actual_sha256": digest(p.stdout)})
                if digest(path.read_bytes()) != source["scan_sha256"]:
                    raise ValueError("scan changed during OCR")
                row["status"] = "ACQUIRED_AND_MEASURED"
            except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError) as exc:
                row.update(status="FAIL_OR_UNAVAILABLE", error=str(exc))
            report["rows"].append(row)
            write_json(args.out / "report.json", report)
            print(row["lang"], row["group"], row["page"], row["status"], row.get("error", ""), flush=True)
    good = [r for r in report["rows"] if r["status"] == "ACQUIRED_AND_MEASURED"]
    report["acquired"] = len(good)
    report["planned"] = sum(len(nums) for _, _, nums in SOURCES)
    report["quality_gate"] = "NOT_ACCEPTED; human comparison of layout/reference and original mandatory glyph gate remain required"
    write_json(args.out / "report.json", report)
    return 0 if len(good) == report["planned"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
