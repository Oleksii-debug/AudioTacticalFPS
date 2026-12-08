"""Diagnostic-only real pinned classifier replay on the integrated reader."""
import hashlib
import importlib.metadata as md
import importlib.util
import itertools
import json
import os
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))


def deny_network(event, args):
    if event in {"socket.connect", "socket.getaddrinfo", "socket.gethostbyname",
                 "socket.gethostbyaddr", "socket.sendto"}:
        raise RuntimeError("Network forbidden during actual classifier diagnostic")


def main():
    sys.addaudithook(deny_network)
    assert importlib.util.find_spec("langid") is None
    assert md.version("py3langid") == "0.4.0"
    assert md.version("numpy") == "2.3.5"
    assert "CARR_OCR_LANGUAGE_DETECTOR_DIR" not in os.environ
    from carr_library.reader import language_routing as routing
    from carr_library.extract import language_detection as detector
    assert Path(routing.__file__).resolve() == ROOT / "src/carr_library/reader/language_routing.py"
    assert Path(detector.__file__).resolve() == ROOT / "src/carr_library/extract/language_detection.py"
    identity = detector.detector_identity()
    print(json.dumps({"identity": identity, "python": sys.version,
                      "numpy": md.version("numpy"), "py3langid": md.version("py3langid"),
                      "routing_sha256": hashlib.sha256(Path(routing.__file__).read_bytes()).hexdigest(),
                      "detector_sha256": hashlib.sha256(Path(detector.__file__).read_bytes()).hexdigest()},
                     ensure_ascii=True), flush=True)
    # No mocks or injected ranker: production fallback constructs the pinned
    # raw model from verified bytes and uses the unchanged routing margin.
    results = []
    def check(label, actual, expected):
        passed = actual == expected
        results.append(passed)
        print(json.dumps({"check": label, "actual": actual, "expected": expected,
                          "pass": passed}, ensure_ascii=True), flush=True)

    def rejected(code, default):
        try:
            routing.resolve_detected_language(code, default, {})
        except ValueError as exc:
            return "language " + code in str(exc)
        return False

    pairs = [
        ("Мар'яна пам'ятає п'ять українських слів і читає новий розділ книжки вголос",
         "The reader's English voice reads O'Connor aloud and saves the exact original bookmark"),
        ("На подвір'ї біля старого дерева сім'я обговорювала обов'язкове завдання на п'ятницю",
         "The librarian's assistant didn't change the book's original wording during the evening reading"),
    ]
    cases = 0
    for (uk, en), apostrophe, separator, reverse in itertools.product(
            pairs, ["'", "\u2019", "\u02bc"], ["; ", ": ", " — ", " – "], [False, True]):
        uk = uk.replace("'", apostrophe)
        en = en.replace("'", apostrophe)
        first, second = (en, uk) if reverse else (uk, en)
        code, other = ("en", "uk") if reverse else ("uk", "en")
        prefix = (first + separator).rstrip()
        suffix = second + "."
        source = first + separator + suffix
        raw_digest = hashlib.sha256(source.encode()).hexdigest()
        label = f"mixed {cases} U+{ord(apostrophe):04X} {separator!r} {code}"
        cases += 1
        check(label + " first actual language", routing.detect_language(prefix), code)
        check(label + " second actual language", routing.detect_language(suffix), other)
        result = routing.mixed_language_prefix(source)
        check(label + " exact prefix", result, (len(prefix), code))
        check(label + " remainder", source[result[0]:].lstrip() if result else None, suffix)
        check(label + " selected route", routing.resolve_detected_language(code, other, {code: object()}), code)
        check(label + " missing route status", rejected(code, other), True)
        check(label + " original hash", hashlib.sha256(source.encode()).hexdigest(), raw_digest)

    for label, source in [
        ("short", "42 Київ / Kyiv"),
        ("mixed unseparated", "Марія відкрила книжку and the reader opened a new chapter."),
        ("same script", "The reader opened a book; the assistant saved the original bookmark."),
        ("foreign Cyrillic", "В понедельник Мария открыла книгу и прочитала три страницы; the librarian kept the original book on the shelf."),
    ]:
        check(label + " not a bilingual prefix", routing.mixed_language_prefix(source), None)
    check("short ambiguous", routing.detect_language("42 Київ / Kyiv"), None)
    check("explicit default", routing.resolve_detected_language("uk", "uk-UA", {}), None)
    print(json.dumps({"mixed_cases": cases, "checks": len(results), "passed": sum(results),
                      "failed": len(results) - sum(results),
                      "production_ranker": True, "audio": "NOT_RUN",
                      "native_keyboard_nvda": "NOT_RUN"}), flush=True)
    return 0 if all(results) else 1


if __name__ == "__main__":
    raise SystemExit(main())
