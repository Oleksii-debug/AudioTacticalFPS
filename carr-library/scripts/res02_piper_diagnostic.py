"""Diagnostic only: real offline Piper inference via the existing product adapter."""
import argparse
import array
import hashlib
import importlib.metadata
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import time
from urllib.request import Request, urlopen
import wave

SOURCE = "aea31bcbf563a69a216889afe58bf147377e8d88"
MODELS = [
    dict(name="ukrainian_tts", revision="0f820d155f56c1eff931a0089e248431b2194181",
         directory="uk/uk_UA/ukrainian_tts/medium", file="uk_UA-ukrainian_tts-medium.onnx",
         sha256="7920419ac5f6fd8b6450520f24b52ed5a319cb53dd018fbcd71c9e079cbac84f",
         size=76735663, kind="text", speakers=3, sample_rate=22050),
    dict(name="lada-x-low", revision="3475057b92be4689f5c41951c4eb91570a5f8268",
         directory="uk/uk_UA/lada/x_low", file="uk_UA-lada-x_low.onnx",
         sha256="f8d015d3fc19ea6bd8ac3ca1fd0c0fbac5054c609599ee73799235fd2cf5c786",
         size=20628813, kind="espeak", speakers=1, sample_rate=16000),
]
PIPER_WHEEL_SHA256 = "6a7ef29d9cc46f365b06c0487d57f7a30c0dcaa5eb8ace2ef9220bf0020a402db"

def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()

def save(path, data):
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

def source_identity():
    assert subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip() == SOURCE
    assert sys.platform == "win32" and sys.version_info[:2] == (3, 11)
    assert subprocess.check_output(["git", "diff", "--name-only", "HEAD", "--", "."], text=True).strip() == ""
    try:
        importlib.metadata.distribution("universal-research-library")
    except importlib.metadata.PackageNotFoundError:
        pass
    else:
        raise RuntimeError("Product must not be installed.")

def download(url, target, limit):
    with urlopen(Request(url, headers={"User-Agent": "RES02-qualification"}), timeout=90) as response, target.open("xb") as out:
        if not response.url.startswith("https://"):
            raise ValueError("Non-HTTPS asset redirect")
        total = 0
        while block := response.read(1024 * 1024):
            total += len(block)
            if total > limit:
                raise ValueError("Asset exceeds byte limit")
            out.write(block)

def prepare(root, evidence):
    source_identity()
    root.mkdir(parents=True, exist_ok=False)
    wheelhouse = root.parent / "piper-wheelhouse"
    wheelhouse.mkdir()
    requirements = ["piper-tts==1.4.2", "onnxruntime==1.23.2", "numpy==2.3.5"]
    subprocess.run([sys.executable, "-m", "pip", "download", "--only-binary=:all:",
                    "--dest", str(wheelhouse), *requirements], check=True)
    wheels = sorted(wheelhouse.glob("*.whl"))
    piper_wheel, = [p for p in wheels if p.name == "piper_tts-1.4.2-cp39-abi3-win_amd64.whl"]
    assert digest(piper_wheel) == PIPER_WHEEL_SHA256
    save(evidence / "wheels.json", {p.name: digest(p) for p in wheels})
    # Copy the actual runner interpreter and standard library, not the application.
    # ._pth gives the isolated worker only the reviewed local runtime paths.
    base = Path(sys.base_prefix)
    runtime = root / "runtime"
    runtime.mkdir()
    for path in base.iterdir():
        if path.is_file() and (path.suffix.lower() in (".exe", ".dll") or path.name in ("LICENSE.txt",)):
            shutil.copy2(path, runtime / path.name)
    shutil.copytree(base / "DLLs", runtime / "DLLs", ignore=shutil.ignore_patterns("__pycache__"))
    shutil.copytree(base / "Lib", runtime / "Lib",
                    ignore=shutil.ignore_patterns("site-packages", "__pycache__", "test", "tests"))
    (runtime / "python311._pth").write_text(".\nDLLs\nLib\nLib/site-packages\n", encoding="ascii")
    site = runtime / "Lib" / "site-packages"
    subprocess.run([sys.executable, "-m", "pip", "install", "--no-index",
                    "--find-links", str(wheelhouse), "--only-binary=:all:", "--no-compile",
                    "--target", str(site), *requirements], check=True)
    versions = subprocess.check_output([str(runtime / "python.exe"), "-I", "-S", "-B", "-c",
        "import sys, json, importlib.metadata as m, piper, onnxruntime; "
        "print(json.dumps(dict(path=sys.path, piper=m.version('piper-tts'), ort=onnxruntime.__version__, providers=onnxruntime.get_available_providers())))"],
        text=True)
    save(evidence / "runtime.json", json.loads(versions))
    assert json.loads(versions)["piper"] == "1.4.2"
    runtime_files = {p.relative_to(root).as_posix(): digest(p) for p in runtime.rglob("*") if p.is_file()}
    save(evidence / "runtime-files.json", runtime_files)
    receipts = []
    for model in MODELS:
        entry = dict(model, status="NOT_RUN")
        receipts.append(entry)
        try:
            target = root / model["name"]
            target.mkdir()
            prefix = "https://huggingface.co/rhasspy/piper-voices/resolve/" + model["revision"] + "/" + model["directory"] + "/"
            tree_url = "https://huggingface.co/api/models/rhasspy/piper-voices/tree/" + model["revision"] + "/" + model["directory"]
            with urlopen(Request(tree_url, headers={"User-Agent": "RES02-qualification"}), timeout=60) as response:
                tree = json.loads(response.read(1024 * 1024))
            inventory = {Path(row["path"]).name: row for row in tree if row["type"] == "file"}
            card = target / "MODEL_CARD"
            config = target / (model["file"] + ".json")
            for path in (card, config):
                download(prefix + path.name, path, 1024 * 1024)
                data = path.read_bytes()
                git_blob = hashlib.sha1(("blob " + str(len(data)) + "\0").encode() + data).hexdigest()
                assert git_blob == inventory[path.name]["oid"], ("Git blob mismatch", path.name)
            card_text = card.read_text(encoding="utf-8")
            # Scope is private diagnostic execution only, not redistribution.
            assert any(x in card_text.lower() for x in ("license: cc0", "license: apache 2.0", "license: apache-2.0")), card_text
            (evidence / (model["name"] + "-model-card.txt")).write_text(card_text, encoding="utf-8")
            cfg = json.loads(config.read_bytes())
            assert cfg.get("phoneme_type", "espeak") == model["kind"]
            assert cfg["num_speakers"] == model["speakers"]
            assert cfg["audio"]["sample_rate"] == model["sample_rate"]
            weight = target / model["file"]
            download(prefix + weight.name, weight, model["size"])
            assert weight.stat().st_size == model["size"] and digest(weight) == model["sha256"]
            assets = dict(runtime_files)
            assets.update({p.relative_to(root).as_posix(): digest(p) for p in (card, config, weight)})
            settings = dict(cli="python-module", executable="runtime/python.exe",
                            model=weight.relative_to(root).as_posix(),
                            config=config.relative_to(root).as_posix(),
                            language="uk-UA", name=model["name"])
            if model["speakers"] > 1:
                settings["speaker_ids"] = list(range(model["speakers"]))
            manifest = dict(schema_version=1, engine="piper", model_id=model["name"],
                            revision=model["revision"], license="MIT model repository; see exact dataset model card; diagnostic use only",
                            license_accepted=True, trusted_weights=True, files=assets, settings=settings)
            manifest_path = root / (model["name"] + ".json")
            save(manifest_path, manifest)
            entry.update(status="READY", manifest_sha256=digest(manifest_path), assets={p.name:digest(p) for p in (card, config, weight)})
        except Exception as exc:
            entry.update(status="FAILED", error_type=type(exc).__name__, error=str(exc))
        save(evidence / "model-acquisition.json", receipts)
    if not any(row["status"] == "READY" for row in receipts):
        raise SystemExit("No qualified diagnostic model is ready.")

def execute(root, evidence):
    source_identity()
    from carr_library.audio.engines import PiperEngine, EngineUnavailable
    from carr_library.audio.piper_module_worker import prepare_ukrainian_piper_request
    source_path = Path(__import__("carr_library.audio.engines", fromlist=["PiperEngine"]).__file__).resolve()
    assert source_path == (Path.cwd() / "src/carr_library/audio/engines.py").resolve()
    receipts = json.loads((evidence / "model-acquisition.json").read_text(encoding="utf-8"))
    results = []
    output = root.parent / "piper-synthetic-pcm"
    output.mkdir()
    def record(name, callback):
        row = dict(case=name, status="FAIL")
        start = time.monotonic()
        try:
            row.update(callback())
            row["status"] = "PASS"
        except Exception as exc:
            row.update(error_type=type(exc).__name__, error=str(exc))
        row["seconds"] = round(time.monotonic() - start, 3)
        results.append(row)
        save(evidence / "inference.json", dict(source=SOURCE, results=results,
             listening="NOT_RUN", physical_keyboard="NOT_RUN", nvda="NOT_RUN",
             redistribution="NOT_DECIDED", native_egress="NOT_MEASURED"))
        print(json.dumps(row, ensure_ascii=False), flush=True)
    def pcm(engine, voice, label, sentence, rate=0, volume=1):
        target = output / (label + ".wav")
        engine.synthesize(sentence, target, voice=voice.id, language="uk-UA", rate=rate, volume=volume)
        with wave.open(str(target), "rb") as src:
            frames, rate_hz, channels, width = src.getnframes(), src.getframerate(), src.getnchannels(), src.getsampwidth()
            samples = array.array("h", src.readframes(frames))
        assert frames > rate_hz // 10 and width == 2 and channels == 1
        assert samples and max(abs(x) for x in samples) > 0
        return dict(voice=voice.name, voice_id=voice.id, language="uk-UA", frames=frames,
                    sample_rate=rate_hz, peak=max(abs(x) for x in samples), wav_sha256=digest(target))
    for model, receipt in zip(MODELS, receipts):
        if receipt["status"] != "READY":
            record(model["name"] + "/acquisition", lambda: (_ for _ in ()).throw(RuntimeError(receipt["error"])))
            continue
        engine = PiperEngine(root / "runtime/python.exe", root / (model["name"] + ".json"), timeout=90)
        voices = engine.voices()
        assert len(voices) == model["speakers"] and len({v.id for v in voices}) == len(voices)
        for i, voice in enumerate(voices):
            prefix = model["name"] + "-" + str(i)
            record(prefix + "/inventory", lambda: dict(voice=voice.name, voice_id=voice.id,
                   language=voice.languages[0], speaker_id=engine.cache_identity(voice.id).get("speaker_id")))
            for suffix, sentence in [("plain", "Україна. Добрий день!"), ("stress-a", "За́мок."),
                                     ("stress-o", "Замо́к."), ("name-number", "Оле́на, двадцять п'ять.")]:
                record(prefix + "/" + suffix, lambda: pcm(engine, voice, prefix + "-" + suffix, sentence))
        voice = voices[0]
        record(model["name"] + "/rate-volume", lambda: pcm(engine, voice, model["name"]+"-controls", "Україна.", rate=3, volume=0.5))
        def reject(text, lang, label, message):
            target = output / (model["name"] + "-rejected-" + label + ".wav")
            try:
                engine.synthesize(text, target, voice=voice.id, language=lang)
            except EngineUnavailable as exc:
                assert message.lower() in str(exc).lower(), str(exc)
            else:
                raise AssertionError("Unexpected successful synthesis")
            assert not target.exists()
            return dict(rejected=True, language=lang)
        record(model["name"] + "/wrong-language", lambda: reject("English.", "en-US", "lang", "does not advertise"))
        if model["kind"] == "text":
            record(model["name"] + "/reserved", lambda: reject("за́мок $", "uk-UA", "reserved", "reserved Piper"))
            record(model["name"] + "/mixed", lambda: reject("Україна hello", "uk-UA", "mixed", "compatible voice"))
            record(model["name"] + "/unsupported-number", lambda: reject("42", "uk-UA", "number", "compatible voice"))
        else:
            record(model["name"] + "/malformed-stress", lambda: reject("з́амок", "uk-UA", "stress", "stress mark"))
    assert not list(output.glob(".speech-*"))
    assert results and all(r["status"] == "PASS" for r in results), "See exact per-case evidence"

if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("phase", choices=("prepare", "execute"))
    parser.add_argument("root", type=Path)
    parser.add_argument("evidence", type=Path)
    args = parser.parse_args()
    args.evidence.mkdir(exist_ok=True, parents=True)
    (prepare if args.phase == "prepare" else execute)(args.root, args.evidence)
