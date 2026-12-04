"""Synthetic contrast corpus for the existing RES-10 Tesseract adaptation pilot."""
import hashlib
import json
import os
import subprocess
import unicodedata

PAIRS = {
    "ukr": [("Ґанок", "Ганок"), ("ґанок", "ганок"),
            ("Ґрунт", "Грунт"), ("ґрунт", "грунт"),
            ("Ґудзик", "Гудзик"), ("ґудзик", "гудзик"),
            ("Ґрати", "Грати"), ("ґрати", "грати")],
    "slk": [("DĹŽKA", "DLŽKA"), ("dĺžka", "dlžka"),
            ("VŔBA", "VRBA"), ("vŕba", "vrba"),
            ("STĹP", "STLP"), ("stĺp", "stlp"),
            ("TŔŇ", "TRŇ"), ("tŕň", "trň")],
}
CONTEXTS = {
    "ukr": ["Зразок: {} у рядку.", "На картці написано {}.",
            "Запис {} між двома словами.", "Порівняй напис {} у книзі.",
            "Символи: {} та інший текст.", "У таблиці видно {}.",
            "Точний текст {} на сторінці.", "Літери слова {} збережено."],
    "slk": ["Vzorka: {} v riadku.", "Na karte je text {}.",
            "Zápis {} medzi slovami.", "Porovnaj nápis {} v knihe.",
            "Znaky: {} a ďalší text.", "V tabuľke vidno {}.",
            "Presný text {} na strane.", "Písmená slova {} sú uložené."],
}
HOLDOUT_PAIRS = {
    "ukr": [("Ґава", "Гава"), ("ґава", "гава"), ("Ґедзь", "Гедзь"),
            ("ґедзь", "гедзь"), ("Ґатунок", "Гатунок"), ("ґатунок", "гатунок"),
            ("Ґуральня", "Гуральня"), ("ґуральня", "гуральня")],
    "slk": [("HĹBKA", "HLBKA"), ("hĺbka", "hlbka"), ("KŔDEĽ", "KRDEĽ"),
            ("kŕdeľ", "krdeľ"), ("VĹČA", "VLČA"), ("vĺča", "vlča"),
            ("MŔTVY", "MRTVY"), ("mŕtvy", "mrtvy")],
}
TARGET = {"ukr": "Ґґ", "slk": "ĹĺŔŕ"}
FONT_SIZE = (10, 14)


def corpus(lang):
    train = [template.format(word) for template in CONTEXTS[lang]
             for pair in PAIRS[lang] for word in pair]
    template = "Контрольний напис — {}." if lang == "ukr" else "Kontrolný nápis — {}."
    holdout = [template.format(word) for pair in HOLDOUT_PAIRS[lang] for word in pair]
    for group in (train, holdout):
        if len(set(group)) != len(group) or any(unicodedata.normalize("NFC", x) != x for x in group):
            raise ValueError("duplicate or non-NFC contrast line")
    for group in (train, holdout):
        for positive, negative in zip(group[::2], group[1::2]):
            if (len(positive) != len(negative) or
                    sum(a != b for a, b in zip(positive, negative)) != 1 or
                    sum(positive.count(g) for g in TARGET[lang]) != 1 or
                    any(g in negative for g in TARGET[lang])):
                raise ValueError("contrast must differ only at the target glyph")
    if set(train) & set(holdout):
        raise ValueError("holdout contamination")
    return train, holdout


def run(args, log, timeout=120):
    result = subprocess.run([str(x) for x in args], capture_output=True, timeout=timeout,
                            env={**os.environ, "OMP_THREAD_LIMIT": "1"})
    log.write_bytes(result.stdout + result.stderr)
    if result.returncode:
        raise RuntimeError(f"{args[0]} failed: {log}")


def prepare_samples(lang, lines, fonts, old, train_config, out):
    """Use small native training documents; assert every ground-truth line survives."""
    if len(set(lines)) != len(lines):
        raise ValueError("duplicate training text")
    boxes, samples, receipts = [], [], []
    for fi, font in enumerate(fonts):
        for size in FONT_SIZE:
            for offset in range(0, len(lines), 16):
                chunk = lines[offset:offset+16]
                stem = out / f"train-{fi}-{size}-{offset:04d}"
                source = stem.with_suffix(".txt")
                source.write_text("\n".join(chunk)+"\n", encoding="utf-8")
                run(["text2image", "--text="+str(source), "--outputbase="+str(stem),
                     "--font="+font, "--resolution=300", "--ptsize="+str(size),
                     "--xsize=2400", "--ysize=1800", "--margin=40",
                     "--degrade_image=false", "--rotate_image=false"],
                    out/f"{stem.name}-render.log")
                box, sample = stem.with_suffix(".box"), stem.with_suffix(".lstmf")
                run(["tesseract", stem.with_suffix(".tif"), stem, "-l", lang,
                     "--tessdata-dir", old.parent, "--psm", "6", train_config.resolve()],
                    out/f"{stem.name}-sample.log")
                raw = sample.read_bytes()
                if any(raw.count(line.encode("utf-8")) != 1 for line in chunk):
                    raise ValueError(f"missing or repeated serialized ground truth: {stem.name}")
                boxes.append(box)
                samples.append(sample)
                receipts.append({"sample": sample.name, "font": font, "size": size,
                                 "lines": len(chunk), "sha256": hashlib.sha256(raw).hexdigest()})
    (out/"sample-receipts.json").write_text(json.dumps(receipts, indent=2)+"\n")
    return boxes, samples, receipts


def counts(lang, lines):
    return {c: sum(line.count(c) for line in lines) for c in TARGET[lang]}
