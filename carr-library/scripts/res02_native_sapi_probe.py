"""Diagnostic only: explicitly exercise actual native SAPI5 COM, not a mock."""
import json
from pathlib import Path
import tempfile
import wave
import array
import hashlib
import sys
import subprocess
import struct
from carr_library.audio.engines import SAPI5Engine, EngineUnavailable

def main():
    assert sys.platform == "win32"
    assert subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip() == "385460b3dfc444b2eb1220e1ded42862eca43776"
    evidence = Path(sys.argv[1])
    rows = []
    statuses = []
    def save():
        evidence.write_text(json.dumps({"source":"385460b3dfc444b2eb1220e1ded42862eca43776",
            "architecture":struct.calcsize("P")*8,"voices":rows,"checks":statuses,
            "sapi4":"NOT_RUN","nvda":"NOT_RUN","physical_keyboard":"NOT_RUN",
            "listening":"NOT_RUN"}, ensure_ascii=False, indent=2)+"\n", encoding="utf-8")
    engine = SAPI5Engine(native_fallback=True)
    engine._use_native = True
    voices = engine.voices()
    assert voices, "No actual native COM voice"
    for voice in voices:
        rows.append({"id":voice.id,"name":voice.name,"languages":list(voice.languages),
                     "revision":voice.revision})
    save()
    # Do not synthesize arbitrary voices or substitute languages. This runner
    # qualifies only the installed en/uk voices and records the rest.
    with tempfile.TemporaryDirectory(prefix="res02-sapi-") as folder:
        root = Path(folder)
        for i, voice in enumerate(voices):
            language = voice.languages[0]
            primary = language.split("-")[0].lower()
            if primary not in ("uk","en"):
                continue
            for case, rate, volume in (("normal",0,1.0),("controls",-2,0.6)):
                target = root / (str(i) + "-" + case + ".wav")
                row = {"voice":voice.id,"language":language,"case":case,"status":"FAIL"}
                try:
                    text = "Україна, за́мок, замо́к. Олена, двадцять п'ять." if primary == "uk" else "Native Windows speech. New York, twenty five."
                    engine.synthesize(text,target,voice=voice.id,language=language,rate=rate,volume=volume)
                    with wave.open(str(target),"rb") as wav:
                        frames, sample_rate = wav.getnframes(), wav.getframerate()
                        samples = array.array("h",wav.readframes(frames))
                        assert wav.getsampwidth()==2 and wav.getnchannels()==1
                    assert frames>0 and any(samples)
                    row.update(status="PASS",frames=frames,sample_rate=sample_rate,
                               sha256=hashlib.sha256(target.read_bytes()).hexdigest(),
                               peak=max(abs(s) for s in samples))
                except Exception as exc:
                    row.update(error_type=type(exc).__name__,error=str(exc))
                statuses.append(row)
                save()
            bad = root / (str(i)+"-wrong-language.wav")
            row={"voice":voice.id,"case":"wrong-language","status":"FAIL"}
            try:
                engine.synthesize("Synthetic test.",bad,voice=voice.id,language="uk-UA" if primary=="en" else "en-US")
            except EngineUnavailable:
                assert not bad.exists()
                row["status"]="PASS"
            statuses.append(row)
            save()
    assert statuses and all(x["status"]=="PASS" for x in statuses)
    assert any("en" in x.get("language","").lower().split("-") for x in statuses)
    print(evidence.read_text(encoding="utf-8"))
if __name__=="__main__":
    main()
