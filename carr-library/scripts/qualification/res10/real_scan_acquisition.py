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
    if len(truth) < 100:
        raise ValueError("no sufficiently substantial verified page body")
    info_page = only_page(api("commons.wikimedia.org", action="query",
        prop="imageinfo", titles="File:" + filename, iiprop="url|sha1|timestamp|extmetadata",
        iiurlwidth=1800, iiurlparam=f"page{n}-1800px"))
    info = info_page["imageinfo"][0]
    license_name = validate_rights(info)
    thumb = info["thumburl"]
    # Reject page substitutions even if URL carries a different image.
    if not re.search(r"/page" + str(n) + r"[-_]", thumb):
        raise ValueError("thumbnail does not bind requested page number")
    scan = fetch(thumb)
    scanpath = root / "scan.jpg"
    scanpath.write_bytes(scan)
    with Image.open(scanpath) as im:
        if im.format not in {"JPEG", "PNG"} or im.width * im.height > 15_000_000:
            raise ValueError("invalid or over-budget page raster")
        im.verify()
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
              "quality_status": "PROVISIONAL_LAYOUT_SCORE_ONLY"}
    write_json(root / "source.json", result)
    return truth, scanpath, result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--tessdata", type=Path, required=True)
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=False)
    models = {l: digest((args.tessdata / (l + ".traineddata")).read_bytes()) for l in LANG.values()}
    report = {"scope": "REAL_PUBLIC_SCAN_ACQUISITION; NOT_RELEASE_ACCEPTANCE",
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
