"""Diagnostic only: extend a float Tesseract model's alphabet on synthetic lines.

No product installation, model registration, remote inference, or automatic
text correction. A synthetic pass is not production OCR acceptance.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import time
import unicodedata

from PIL import Image, ImageDraw, ImageFilter, ImageFont
from ocr_charset_corpus import corpus, counts, prepare_samples
from ocr_training_contract import training_command, training_receipt

TARGET = {"ukr": "Ґґ", "slk": "ĹĺŔŕ"}
TRAIN = {
    "ukr": [
        "Ґанок біля будинку, ґудзик на пальті.",
        "Гора над річкою, гілка біля вікна.",
        "Ґрунт на ділянці і ґрати біля саду.",
        "Гуска й гусак гуляють на подвір'ї.",
        "Ґава сидить на даху, а ґедзь летить.",
        "Гарний день, гаряча вода і холодний чай.",
        "На ґанку лежить ґудзик і невелика книжка.",
        "Глибока криниця поруч із зеленим гаєм.",
        "Ґрунтовий шлях веде до ґуральні.",
        "Учні читають текст і перевіряють джерело.",
        "Їжак, єдність, українська мова, щирість.",
        "Абетка: АБВГҐДЕЄЖЗИІЇЙКЛМНОПРСТУФХЦЧШЩЬЮЯ.",
        "абвгґдеєжзиіїйклмнопрстуфхцчшщьюя.",
        "Наукова бібліотека, перша редакція 1234567890.",
        "Ґрунт і грунт, ґанок і ганок, ґудзик і гудзик.",
        "Слова з літерою Ґ та малою літерою ґ.",
    ],
    "slk": [
        "Dĺžka cesty a dĺžka mosta je rozdielna.",
        "Vŕba pri vode, vŕšok nad lúkou.",
        "Lipa pri dome a ruka pri stole.",
        "Vĺča kráča cez les, vlk hľadá potravu.",
        "Stĺp stojí pri ceste, stĺpec je v tabuľke.",
        "Prst, krtko, vrch a krk sú krátke slová.",
        "Mŕtvy strom a mŕtve drevo ležia pri lese.",
        "Hĺbka jazera, hĺbka studne a žltý piesok.",
        "Tŕň na vetve, tŕnie pri plote.",
        "Slnko svieti, ľudia čítajú novú knihu.",
        "DĹŽKA, VŔBA, STĹP, HĹBKA, TŔŇ.",
        "LIPA, RUKA, VLK, VRCH, STĹPEC.",
        "Abeceda: ĺ Ĺ ŕ Ŕ ľ Ľ l L r R.",
        "Vedecká knižnica, prvé vydanie 1234567890.",
        "Čitateľ overuje zdroj a presnú citáciu.",
        "Vŕtačka v dielni, vrták a vrtná súprava.",
    ],
}
HOLDOUT = {
    "ukr": [
        "Ґречний господар відкрив нову книгу.",
        "На подвір'ї ґелґочуть гуси.",
        "Ґрунтові води досліджує інженер.",
        "Мандрівник знайшов ґудзика у траві.",
        "ҐАНОК І ҐРАТИ БІЛЯ САДУ.",
        "Ганна готує гарячий суп для гостей.",
        "Горобець сховався серед гілок.",
        "Географія та історія першого видання.",
        "Потрібно перевірити точну цитату.",
        "Євген читає українські наукові праці.",
    ],
    "slk": [
        "Kŕdeľ vtákov letí ponad vŕšky.",
        "Dĺžku úsečky meriame pravítkom.",
        "Stĺpy stoja na okraji námestia.",
        "Hŕba kníh leží na stole.",
        "DĹŽKA ÚSEČKY A HĹBKA RIEKY.",
        "VŔŠOK, KŔDEĽ A MŔTVE DREVO.",
        "Ruka drží knihu a pero leží vedľa.",
        "Vlk prešiel lesom na druhú stranu.",
        "Čítanie a presná citácia dokumentu.",
        "Slovenský jazyk má krásnu výslovnosť.",
    ],
}
TRAIN_FONTS = ("DejaVu Sans", "Liberation Serif")
EVAL_FONTS = ("DejaVu Serif", "Liberation Sans")

def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

def run(args, log, timeout=120):
    args = [str(x) for x in args]
    proc = subprocess.run(args, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                          timeout=timeout, env={**os.environ, "OMP_THREAD_LIMIT": "1"})
    log.write_bytes(proc.stdout)
    if proc.returncode:
        raise RuntimeError(f"{args[0]} exit {proc.returncode}; see {log.name}")
    return proc.stdout.decode("utf-8", "replace")

def entries(path):
    rows = path.read_text(encoding="utf-8").splitlines()
    result = [row.split(" ", 1)[0] for row in rows[1:]]
    if len(result) != int(rows[0]) or len(set(result)) != len(result):
        raise ValueError(f"invalid unicharset: {path.name}")
    return result

def normalize(text):
    return " ".join(unicodedata.normalize("NFC", text).split())

def alignment(expected, actual, glyphs):
    # Levenshtein alignment with deterministic diagonal-first tie breaking.
    n, m = len(expected), len(actual)
    dp = [[0] * (m + 1) for _ in range(n + 1)]
    for i in range(n + 1):
        dp[i][0] = i
    for j in range(m + 1):
        dp[0][j] = j
    for i in range(1, n + 1):
        for j in range(1, m + 1):
            dp[i][j] = min(dp[i-1][j]+1, dp[i][j-1]+1,
                           dp[i-1][j-1]+(expected[i-1] != actual[j-1]))
    i, j, correct, false = n, m, 0, 0
    while i or j:
        if i and j and dp[i][j] == dp[i-1][j-1]+(expected[i-1] != actual[j-1]):
            correct += int(expected[i-1] == actual[j-1] and actual[j-1] in glyphs)
            false += int(actual[j-1] in glyphs and expected[i-1] != actual[j-1])
            i -= 1
            j -= 1
        elif i and dp[i][j] == dp[i-1][j]+1:
            i -= 1
        else:
            false += int(actual[j-1] in glyphs)
            j -= 1
    return {"edits": dp[n][m], "characters": n,
            "target_expected": sum(c in glyphs for c in expected),
            "target_correct": correct, "target_false": false}

def font_path(family):
    raw = subprocess.check_output(["fc-match", "-f", "%{family}\t%{file}", family], text=True)
    name, path = raw.split("\t", 1)
    if family not in name.split(","):
        raise ValueError(f"font substitution: {family} -> {name}")
    return Path(path)

def evaluate(lang, old, new, out):
    rows = []
    variants = [(lang, old.parent), (lang+"_res10", new.parent)]
    fonts = {family: font_path(family) for family in EVAL_FONTS}
    if set(fonts.values()) & {font_path(family) for family in TRAIN_FONTS}:
        raise ValueError("font holdout overlap")
    if set(TRAIN[lang]) & set(HOLDOUT[lang]):
        raise ValueError("text holdout overlap")
    images = out / "line-images"
    images.mkdir(exist_ok=False)
    for font_index, (family, path) in enumerate(fonts.items()):
        font = ImageFont.truetype(str(path), 38)
        for index, expected in enumerate(HOLDOUT[lang]):
            for degraded in (False, True):
                with Image.new("L", (1800, 130), 255) as base:
                    draw = ImageDraw.Draw(base)
                    left, top, right, bottom = draw.textbbox((25, 30), expected, font=font)
                    if left < 0 or top < 0 or right > base.width or bottom > base.height:
                        raise ValueError("clipped line fixture")
                    draw.text((25, 30), expected, font=font, fill=0)
                    image = base.filter(ImageFilter.GaussianBlur(0.7)) if degraded else base.copy()
                    with image:
                        inp = images / f"{font_index}-{index}-{int(degraded)}.png"
                        image.save(inp, dpi=(300, 300))
                image_sha = sha(inp)
                for model, directory in variants:
                    proc = subprocess.run(["tesseract", str(inp), "stdout", "-l", model,
                                           "--tessdata-dir", str(directory), "--oem", "1",
                                           "--psm", "7"], capture_output=True, timeout=30,
                                          env={**os.environ, "OMP_THREAD_LIMIT": "1"})
                    if proc.returncode:
                        raise RuntimeError(f"native OCR failed: {model}: {proc.stderr!r}")
                    if sha(inp) != image_sha:
                        raise ValueError("line input mutated")
                    raw = proc.stdout.decode("utf-8")
                    rows.append({"model": model, "font": family, "line": index,
                                 "degraded": degraded, "image_sha256": image_sha,
                                 "expected": expected, "raw": raw,
                                 **alignment(normalize(expected), normalize(raw), TARGET[lang]),
                                 "per_glyph": {g: alignment(normalize(expected), normalize(raw), g)
                                               for g in TARGET[lang]}})
    summary = {}
    for model, _ in variants:
        group = [r for r in rows if r["model"] == model]
        totals = {key: sum(r[key] for r in group) for key in
                  ("edits", "characters", "target_expected", "target_correct", "target_false")}
        totals["cer"] = totals["edits"] / totals["characters"]
        totals["per_glyph"] = {g: {key: sum(r["per_glyph"][g][key] for r in group)
                                  for key in ("target_expected", "target_correct", "target_false")}
                               for g in TARGET[lang]}
        summary[model] = totals
    old_score, new_score = (summary[model] for model, _ in variants)
    passed = (new_score["target_correct"] == new_score["target_expected"] and
              new_score["target_false"] == 0 and
              new_score["cer"] <= old_score["cer"] + 0.005)
    return rows, summary, passed

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--lang", choices=TARGET, required=True)
    parser.add_argument("--base", type=Path, required=True)
    parser.add_argument("--script-dir", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--train-config", type=Path, default=Path("/usr/share/tesseract-ocr/5/tessdata/configs/lstm.train"))
    parser.add_argument("--iterations", type=int, default=5000)
    parser.add_argument("--learning-rate", type=float, default=0.001)
    parser.add_argument("--prepare-only", action="store_true")
    args = parser.parse_args()
    lang, old = args.lang, args.base.resolve()
    extra, control = corpus(lang)
    TRAIN[lang] = TRAIN[lang] + extra
    HOLDOUT[lang] = HOLDOUT[lang] + control
    out = args.out.resolve()
    out.mkdir(parents=True, exist_ok=False)
    if not args.train_config.is_file():
        raise ValueError("native lstm.train config is required")
    started = time.monotonic()
    report = {"lang": lang, "base_sha256": sha(old), "target": TARGET[lang], "train_config_sha256": sha(args.train_config),
              "engine": subprocess.check_output(["tesseract", "--version"], text=True).splitlines()[0],
              "training_fonts": {f: sha(font_path(f)) for f in TRAIN_FONTS},
              "holdout_fonts": {f: sha(font_path(f)) for f in EVAL_FONTS},
              "training_lines": TRAIN[lang], "holdout_lines": HOLDOUT[lang],
              "execution": "NOT_RUN", "quality": "NOT_RUN"}
    def save():
        report["elapsed_seconds"] = round(time.monotonic()-started, 3)
        (out/"report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2)+"\n")
    save()
    base_chars = out/"base.lstm-unicharset"
    run(["combine_tessdata", "-e", old, base_chars], out/"extract-charset.log")
    original = entries(base_chars)
    if any(c in original for c in TARGET[lang]):
        raise ValueError("baseline changed: expected absent target glyphs")
    boxes, samples, receipts = prepare_samples(lang, TRAIN[lang], TRAIN_FONTS, old,
                                               args.train_config, out)
    report.update(training_target_counts=counts(lang, TRAIN[lang]),
                  holdout_target_counts=counts(lang, HOLDOUT[lang]),
                  serialized_training_lines=sum(r["lines"] for r in receipts),
                  training_sample_count=len(receipts))
    synthetic = out/"synthetic.unicharset"
    expanded = out/"expanded.unicharset"
    run(["unicharset_extractor", "--output_unicharset", synthetic, "--norm_mode", "2", *boxes],
        out/"extract-synthetic.log")
    run(["merge_unicharsets", base_chars, synthetic, expanded], out/"merge-charset.log")
    new_entries = entries(expanded)
    if not set(original) <= set(new_entries) or not set(TARGET[lang]) <= set(new_entries):
        raise ValueError("incomplete expanded alphabet")
    report.update(original_entries=len(original), expanded_entries=len(new_entries),
                  added_entries=sorted(set(new_entries)-set(original)),
                  sample_sha256={p.name: sha(p) for p in samples},
                  preparation="PASS")
    save()
    if args.prepare_only:
        return
    mode = run(["combine_tessdata", "-l", old], out/"base-mode.log")
    if "int_mode=0" not in mode:
        raise ValueError("float Best required; integer model cannot continue training")
    starter = out/"starter"
    starter.mkdir()
    new_name = lang+"_res10"
    run(["combine_lang_model", "--input_unicharset", expanded, "--script_dir",
         args.script_dir.resolve(), "--output_dir", starter, "--lang", new_name],
        out/"starter.log")
    starter_data = starter/new_name/(new_name+".traineddata")
    base_lstm = out/"base.lstm"
    run(["combine_tessdata", "-e", old, base_lstm], out/"extract-network.log")
    train_list = out/"train.list"
    train_list.write_text("\n".join(str(p) for p in samples)+"\n", encoding="utf-8")
    prefix = out/"adapt"
    command = training_command(base_lstm, old, starter_data, train_list, prefix,
                               args.iterations, args.learning_rate)
    report.update(requested_iterations=args.iterations, learning_rate=args.learning_rate,
                  training_command=[str(x) for x in command])
    save()
    log = run(command, out/"training.log", timeout=4200)
    checkpoint = out/"adapt_checkpoint"
    report.update(training_receipt(log, checkpoint))
    report["training"] = "PASS"
    save()
    final = out/"candidate"/(new_name+".traineddata")
    final.parent.mkdir()
    run(["lstmtraining", "--stop_training", "--continue_from", checkpoint,
         "--traineddata", starter_data, "--model_output", final], out/"export.log")
    final_charset = out/"candidate.lstm-unicharset"
    run(["combine_tessdata", "-e", final, final_charset], out/"verify-export.log")
    if set(entries(final_charset)) != set(new_entries):
        raise ValueError("exported alphabet differs")
    rows, summary, qualified = evaluate(lang, old, final, out)
    report.update(execution="PASS", quality="PASS_SYNTHETIC_ONLY" if qualified else "FAIL",
                  requested_iterations=args.iterations, learning_rate=args.learning_rate, checkpoint_sha256=sha(checkpoint),
                  candidate_sha256=sha(final), summary=summary, rows=rows)
    save()
    print(json.dumps({"lang":lang,"execution":report["execution"],
                      "quality":report["quality"],"summary":summary}, ensure_ascii=False))

if __name__ == "__main__":
    main()
