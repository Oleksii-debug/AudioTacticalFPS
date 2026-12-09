"""Freeze new real printed glyph controls before any inference. Diagnostic only.

The Wikisource revision is human-proofread, but its exact Unicode apostrophes
may be editorial encodings of identical printed marks. No acceptance or training.
"""
import argparse
from collections import Counter
import json
from pathlib import Path
import re
import subprocess
import os

import real_scan_acquisition as donor

GEOGRAPHY = "Ґінтер З. Часи ґеографічних відкрить. 1906.pdf"
ORTHOGRAPHY = "УАН. Найголовніші правила українського правопису (1925).djvu"
PAGES = (
    (GEOGRAPHY, 37, 718420), (GEOGRAPHY, 38, 487358),
    (GEOGRAPHY, 66, 719805), (GEOGRAPHY, 90, 752526),
    (GEOGRAPHY, 109, 751461), (ORTHOGRAPHY, 5, 593993),
)
TARGETS = "Ґґ’ʼ'—–"
HOST = "uk.wikisource.org"


def counts(text):
    counter = Counter(text)
    return {f"U+{ord(c):04X}": counter[c] for c in TARGETS}


def source_pins(filename, page_number, revision_id):
    title = "Сторінка:" + filename + "/" + str(page_number)
    page = donor.only_page(donor.api(HOST, action="query",
        prop="proofread|revisions", titles=title,
        rvprop="ids|timestamp|content", rvslots="main"))
    if page.get("proofread", {}).get("quality") != 4:
        raise ValueError("unapproved proofreading status")
    if page["revisions"][0]["revid"] != revision_id:
        raise ValueError("predeclared reference revision changed")
    result = donor.api(HOST, action="parse", oldid=revision_id,
                       prop="text|revid")["parse"]
    if result["revid"] != revision_id:
        raise ValueError("rendered revision mismatch")
    soup = donor.BeautifulSoup(result["text"], "html.parser")
    bodies = soup.select(".pagetext")
    if len(bodies) != 1:
        raise ValueError("ambiguous page body")
    body = bodies[0]
    for node in body.select("style, script, .mw-editsection, .noprint"):
        node.decompose()
    truth = donor.normalize_space(body.get_text(" ", strip=True))
    if not 100 <= len(truth) <= 12000:
        raise ValueError("reference outside length budget")
    file = donor.only_page(donor.api("commons.wikimedia.org", action="query",
        prop="imageinfo", titles="File:" + filename,
        iiprop="url|sha1|timestamp|size|extmetadata",
        iiurlwidth=1800, iiurlparam=f"page{page_number}-1800px"))
    info = file["imageinfo"][0]
    donor.validate_rights(info)
    sha = info["sha1"]
    if not re.fullmatch(r"[a-f0-9]{40}", sha):
        raise ValueError("invalid original identity")
    return sha, donor.digest(truth.encode("utf-8")), counts(truth)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--tessdata", type=Path, required=True)
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=False)
    report = {"scope": "NEW_REAL_GLYPH_CONTROL_PREFLIGHT_ONLY",
              "quality_gate": "NOT_ACCEPTED", "human_unicode_review": "NOT_RUN",
              "planned": len(PAGES), "rows": []}
    # Discovery is separate from all OCR output: immutable page/revision
    # inventory, first acquisition digest, repeated download confirmation.
    for i, (filename, number, revision) in enumerate(PAGES):
        root = args.out / f"{i:02}-{number:03}"
        root.mkdir()
        row = {"filename": filename, "page": number, "revision": revision,
               "reference_url": f"https://{HOST}/w/index.php?oldid={revision}"}
        try:
            sha, ref_sha, glyphs = source_pins(filename, number, revision)
            previous = donor.ORIGINAL_SHA1.setdefault(filename, sha)
            if previous != sha:
                raise ValueError("source changed across predeclared pages")
            donor.REFERENCE_PINS[(filename, number)] = (revision, ref_sha)
            truth, scan, source = donor.acquire(root, "uk", filename, number)
            if counts(truth) != glyphs:
                raise ValueError("reference glyph inventory changed")
            row.update(source)
            row.update(status="FROZEN", glyph_counts=glyphs)
        except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError) as exc:
            row.update(status="FAIL_OR_UNAVAILABLE", error=str(exc))
        report["rows"].append(row)
        donor.write_json(args.out / "report.json", report)
        print(number, row["status"], row.get("error", ""), flush=True)
    # No cherry-picking: require all six fixed pages, distinct rasters, and
    # independent original volumes before measuring the stock baseline.
    frozen = [r for r in report["rows"] if r["status"] == "FROZEN"]
    report["frozen"] = len(frozen)
    report["glyph_counts"] = {
        f"U+{ord(c):04X}": sum(r["glyph_counts"][f"U+{ord(c):04X}"] for r in frozen)
        for c in TARGETS}
    donor.write_json(args.out / "frozen.json", report)
    if (len(frozen) != len(PAGES)
            or len({r["scan_sha256"] for r in frozen}) != len(PAGES)
            or len({r["original_sha256"] for r in frozen}) != 2):
        return 1
    model = args.tessdata / "ukr.traineddata"
    model_hash = donor.digest(model.read_bytes())
    report["engine"] = subprocess.check_output(["tesseract", "--version"], text=True).splitlines()[0]
    report["model_sha256"] = model_hash
    for i, row in enumerate(report["rows"]):
        root = args.out / f"{i:02}-{row['page']:03}"
        path = root / "scan.png"
        truth = (root / "reference.txt").read_text(encoding="utf-8")
        if (donor.digest(path.read_bytes()) != row["scan_sha256"]
                or donor.digest(truth.encode("utf-8")) != row["reference_sha256"]):
            raise ValueError("frozen evidence changed before inference")
        row["observations"] = []
        for psm in (3, 6):
            cmd = ["tesseract", str(path), "stdout", "--tessdata-dir",
                   str(args.tessdata), "-l", "ukr", "--psm", str(psm)]
            run = subprocess.run(cmd, capture_output=True, timeout=90,
                env={**os.environ, "OMP_THREAD_LIMIT": "1"})
            (root / f"psm{psm}.txt").write_bytes(run.stdout)
            (root / f"psm{psm}.log").write_bytes(run.stderr)
            observation = {"psm": psm, "command": cmd, "exit": run.returncode,
                           "raw_sha256": donor.digest(run.stdout)}
            row["observations"].append(observation)
            donor.write_json(args.out / "report.json", report)
            if run.returncode:
                raise ValueError("native OCR failed")
            actual = donor.normalize_space(run.stdout.decode("utf-8"))
            errors, chars = donor.cer_counts(truth, actual)
            observation.update(errors=errors, characters=chars,
                               output_glyph_counts=counts(actual))
            if (donor.digest(path.read_bytes()) != row["scan_sha256"]
                    or donor.digest(model.read_bytes()) != model_hash):
                raise ValueError("frozen input or model changed")
            donor.write_json(args.out / "report.json", report)
        row["status"] = "DIAGNOSTIC_MEASURED"
        donor.write_json(args.out / "report.json", report)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
