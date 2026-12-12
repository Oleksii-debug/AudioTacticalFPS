"""Diagnostic only: real public-domain textual snippets and separately reported authored controls.
Not independent human acoustic assessment, not an acceptance threshold or a training corpus.
Short excerpts manually transcribed from cited HTML (paragraph breaks normalized to LF).
Selected and labelled before this execution, after source inspection; not blind or statistically representative.
No speaker identity inferred. Never automatically approve a proposal.
"""
import hashlib
import json
from pathlib import Path
import subprocess
import sys
from carr_library.audio import dialogue_suggestions as detector

BASE = "f8abe0f89b1797f65d3bceefde987fc5cb4719a2"
EXPECTED_BLOB = "02dab14d6f76cff1555ca29d9633b76cab16d168"
PREVIOUS_DIAGNOSTIC = "a2ed4115af3a294b4f69d7055aff428939665c94"
CORPUS = json.loads(r'''[{"case":"en_dickens_curly","language":"en","url":"https://www.gutenberg.org/files/46/46-h/46-h.htm","work":"Charles Dickens, A Christmas Carol (1843), Project Gutenberg #46, Stave Two","rows":[["He felt the Spirit’s glance, and stopped.",false,null],["“What is the matter?” asked the Ghost.",true,"What is the matter?"],["“Nothing particular,” said Scrooge.",true,"Nothing particular,"],["“Something, I think?” the Ghost insisted.",true,"Something, I think?"]]},{"case":"en_dickens_single","language":"en","url":"https://www.gutenberg.org/files/24022/24022-h/24022-h.htm","work":"Charles Dickens, A Christmas Carol, Project Gutenberg #24022, Stave One (alternate typography; not an independent author)","rows":[["'Good afternoon!' said Scrooge.",true,"Good afternoon!"],["'And A Happy New Year!'",true,"And A Happy New Year!"],["'Good afternoon!' said Scrooge.",true,"Good afternoon!"]]},{"case":"en_austen_unattributed","language":"en","url":"https://www.gutenberg.org/files/1342/1342-h/1342-h.htm","work":"Jane Austen, Pride and Prejudice (1813), Chapter I","rows":[["“What is his name?”",true,"What is his name?"],["“Bingley.”",true,"Bingley."],["“Is he married or single?”",true,"Is he married or single?"]]},{"case":"uk_kotsyubynsky","language":"uk","url":"https://uk.wikisource.org/wiki/Твори_(Коцюбинський,_1955)/1/Дорогою_ціною","work":"Mykhailo Kotsiubynsky, Дорогою ціною (1901), I, edition 1955; separate short excerpts","rows":[["— То ти, Остапе?",true,"То ти, Остапе?"],["— Ось я! — і перед Остапом зачорніла велика, як на доброго мужика, постать. — Ходім до ставка, посидимо під вербами.",true,["Ось я!","Ходім до ставка, посидимо під вербами."]],["Вони мовчали.",false,null]]},{"case":"uk_karpenko","language":"uk","url":"https://uk.wikisource.org/wiki/Мартин_Боруля_(1921)/V","work":"Ivan Tobilevych, Мартин Боруля (1921 edition), Act V","rows":[["Входять Степан і Омелько. Степан одягнений по дорожньому, Омелько несе за ним скриньку.",false,null],["Степан. Ну, слава Богу — дома! (Роздягається).",true,"Ну, слава Богу — дома!"],["Омелько. Де його поставить?",true,"Де його поставить?"]]},{"case":"uk_lesia","language":"uk","url":"https://uk.wikisource.org/wiki/Сторінка:Леся_Українка._Лісова_пісня_(1914).pdf/22","work":"Lesia Ukrainka, Лісова пісня (1914 edition), page 22 HTML transcription; display spacing retained","rows":[["Мавк а. Німого в лісі в нас нема нічого.",true,"Німого в лісі в нас нема нічого."],["Лука ш. Чи то ти все отак сидиш у лісі?",true,"Чи то ти все отак сидиш у лісі?"],["Мавк а. Я зроду не виходила ще з нього.",true,"Я зроду не виходила ще з нього."]]},{"case":"en_control","language":"en","url":null,"work":"Authored controls, not external literature","rows":[["Author: Ada Lake",false,null],["Publisher: Blue House",false,null],["ADA: Are you ready?",true,"Are you ready?"],["LEE: Yes.",true,"Yes."]]},{"case":"uk_control","language":"uk","url":null,"work":"Authored controls, not external literature","rows":[["Автор: Анна Лісова",false,null],["Видавництво: Синій дім",false,null],["АННА: Готова?",true,"Готова?"],["ІВАН: Так.",true,"Так."]]}]''')

# These are additional authored controls, not fresh or independent external cases.
EXTRA = json.loads(r'''[{"case":"adversarial_period_geography","language":"en","url":null,"work":"Authored geographic notes, not theatre","rows":[["London. Population is rising. (See Appendix).",false,null],["Paris. Population is declining.",false,null]]},{"case":"adversarial_period_uk_notes","language":"uk","url":null,"work":"Authored geographic notes, not theatre","rows":[["Київ. Населення зростає. (Див. таблицю).",false,null],["Львів. Населення зменшується.",false,null]]},{"case":"adversarial_period_uk_narration","language":"uk","url":null,"work":"Authored prose with elliptical sentences, not theatre","rows":[["Олена. Вона повернулася додому. (Вранці).",false,null],["Марко. Він залишився у лісі.",false,null]]},{"case":"adversarial_dash_uk","language":"uk","url":null,"work":"Authored narrative tail vs. spoken pause","rows":[["— Так! — він озирнувся.",true,"Так!"],["— Я — твій друг.",true,"Я — твій друг."],["— Зачекай! — сказала Олена.",true,"Зачекай!"]]},{"case":"adversarial_quote_en","language":"en","url":null,"work":"Authored straight quote with lexical typographic apostrophe and curly single quote","rows":[["'I’m ready,' said Alice.",true,"I’m ready,"],["‘I am ready,’ said Alice.",true,"I am ready,"],["'I'm ready,' said Alice.",true,"I'm ready,"]]},{"case":"adversarial_period_positive","language":"en","url":null,"work":"Authored positive theatre control","rows":[["Alice. Wait! (Opens the door).",true,"Wait!"],["David. Who is there?",true,"Who is there?"]]}]''')

def digest(b):
    return hashlib.sha256(b).hexdigest()

def metric(rows):
    tp = sum(r["expected_dialogue"] and r["detected"] for r in rows)
    fp = sum(not r["expected_dialogue"] and r["detected"] for r in rows)
    fn = sum(r["expected_dialogue"] and not r["detected"] for r in rows)
    tn = sum(not r["expected_dialogue"] and not r["detected"] for r in rows)
    exact = sum(r["expected_dialogue"] and r["spoken_exact"] for r in rows)
    return dict(rows=len(rows), tp=tp, fp=fp, fn=fn, tn=tn,
                precision=tp/(tp+fp) if tp+fp else None,
                recall=tp/(tp+fn) if tp+fn else None,
                exact_spoken_rows=exact, expected_dialogue_rows=tp+fn)

def main():
    repo = Path(__file__).resolve().parents[2]
    module = Path(detector.__file__).resolve()
    expected = repo / "carr-library/src/carr_library/audio/dialogue_suggestions.py"
    assert module == expected.resolve(), str(module)
    before = module.read_bytes()
    blob = hashlib.sha1(f"blob {len(before)}\0".encode() + before).hexdigest()
    assert blob == EXPECTED_BLOB, blob
    head = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=repo, text=True).strip()
    parent = subprocess.check_output(["git", "rev-parse", "HEAD^"], cwd=repo, text=True).strip()
    assert parent == BASE, parent
    results = []
    for case in CORPUS + EXTRA:
        source = "\n".join(row[0] for row in case["rows"])
        source_hash = digest(source.encode("utf-8"))
        p = detector.suggest(source)
        assert p.source_sha256 == source_hash
        assert p == detector.suggest(source)
        assert all(source[t.start:t.end] == t.raw for t in p.turns)
        assert len({t.line for t in p.turns}) == len(p.turns)
        actual = {t.line: t for t in p.turns}
        rows = []
        for n, (raw, positive, expected_spoken) in enumerate(case["rows"], 1):
            t = actual.get(n)
            exact = bool(t and isinstance(expected_spoken, str) and t.spoken == expected_spoken)
            rows.append(dict(line=n, expected_dialogue=positive, detected=t is not None,
                expected_spoken=expected_spoken, spoken_exact=exact,
                actual_spoken=t.spoken if t else None,
                actual_narration_before=t.narration_before if t else None,
                actual_narration_after=t.narration_after if t else None,
                proposed_role=t.suggested_role if t else None))
        results.append(dict(case=case["case"], language=case["language"], work=case["work"],
            url=case["url"], source_sha256=source_hash, counts=metric(rows), rows=rows))
    assert module.read_bytes() == before
    partitions = {key: metric([r for c in results if predicate(c) for r in c["rows"]])
        for key, predicate in (
            ("external_all", lambda c: c["url"] is not None),
            ("external_en", lambda c: c["url"] is not None and c["language"] == "en"),
            ("external_uk", lambda c: c["url"] is not None and c["language"] == "uk"),
            ("authored_controls", lambda c: c["url"] is None and not c["case"].startswith("adversarial_")),
            ("adversarial_controls", lambda c: c["case"].startswith("adversarial_")))}
    report = dict(status="EXPOSED_REGRESSION_OBSERVATION_ONLY", base=BASE, diagnostic_commit=head,
        previous_diagnostic=PREVIOUS_DIAGNOSTIC,
        extra_controls_sha256=digest(json.dumps(EXTRA, ensure_ascii=False, sort_keys=True, separators=(",",":")).encode("utf-8")),
        detector_blob=blob, corpus_sha256=digest(json.dumps(CORPUS, ensure_ascii=False,
            sort_keys=True, separators=(",",":")).encode("utf-8")), python=sys.version,
        partitions=partitions, cases=results,
        not_run=["human annotation","blind held-out final quality","speaker identity",
                 "actual synthesis","manual NVDA","physical devices","approval/render"])
    target = Path(sys.argv[1])
    target.write_text(json.dumps(report, ensure_ascii=False, indent=2)+"\n", encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False))
if __name__ == "__main__":
    main()
