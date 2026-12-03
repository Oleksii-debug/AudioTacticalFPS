"""Admission for actual NVDA observations; this module never generates speech."""
import argparse
import json
import re
from pathlib import Path

STEPS = ("report_check", "toggle_off", "toggle_on", "tab_choice", "shift_tab", "escape_owner")
NAMES = {
    "en": {"check": "Include subtopics", "choice": "Theme or tag"},
    "uk": {"check": "Включити підтеми", "choice": "Тема або мітка"},
}
LIMITATIONS = {
    "manual_nvda": "NOT_RUN",
    "physical_keyboard": "NOT_RUN",
    "physical_hearing": "NOT_RUN",
    "braille": "NOT_RUN",
}


def require(condition, message):
    if not condition:
        raise AssertionError(message)


def positive_integer(value):
    return type(value) is int and value > 0


def validate_focus(value, *, pid, root, control):
    require(all(positive_integer(x) for x in (pid, root, control)), "Invalid expected window identity")
    require(type(value) is dict, "Missing independent native focus observation")
    require(value.get("foreground_hwnd") == root, "Unexpected foreground HWND")
    require(value.get("foreground_pid") == pid, "Unexpected foreground process")
    require(value.get("focus_hwnd") == control, "Unexpected focused control")
    require(value.get("focus_pid") == pid, "Unexpected focused-control process")
    require(value.get("focus_root") == root, "Focused control belongs to another window")
    require(value.get("visible") is True and value.get("enabled") is True,
            "Focused control is not visible and enabled")


def normalized(text):
    return " ".join(text.split()).casefold()


def validate_observation(row, identity, language):
    require(language in NAMES, "Unsupported interface language")
    require(type(row) is dict and row.get("step") in STEPS, "Unknown NVDA observation")
    step = row["step"]
    pid, dialog = identity["pid"], identity["dialog_hwnd"]
    check, choice = identity["check_hwnd"], identity["choice_hwnd"]
    before_control = choice if step == "shift_tab" else check
    after_control = choice if step == "tab_choice" else check
    after_root = dialog
    if step == "escape_owner":
        after_control, after_root = identity["owner_hwnd"], identity["frame_hwnd"]
    validate_focus(row.get("before"), pid=pid, root=dialog, control=before_control)
    validate_focus(row.get("after"), pid=pid, root=after_root, control=after_control)
    first, last = row.get("speech_start"), row.get("speech_end")
    require(type(first) is int and type(last) is int and 0 <= first < last,
            "No fresh NVDA speech sequence was observed")
    speech = row.get("speech")
    require(type(speech) is str and bool(speech.strip()) and len(speech) <= 65536,
            "Missing or unbounded actual NVDA speech")
    speech = normalized(speech)
    if step in ("report_check", "shift_tab"):
        expected = (NAMES[language]["check"], "check box")
    elif step == "tab_choice":
        expected = (NAMES[language]["choice"], "combo box")
    elif step == "toggle_off":
        expected = ("not checked",)
        require(row.get("native_check_state") == 0, "Native checkbox did not become unchecked")
    elif step == "toggle_on":
        expected = ("checked",)
        require("not checked" not in speech, "NVDA reported the opposite checkbox state")
        require(row.get("native_check_state") == 1, "Native checkbox did not become checked")
    else:
        expected = (identity["owner_name"],)
    require(all(normalized(value) in speech for value in expected),
            "NVDA did not announce the expected real control or state")


def validate_case(case):
    require(type(case) is dict and case.get("status") == "PASS", "NVDA case did not pass")
    language, identity = case.get("language"), case.get("identity")
    require(language in NAMES and type(identity) is dict, "Missing NVDA fixture identity")
    require(all(positive_integer(identity.get(key)) for key in
                ("pid", "dialog_hwnd", "frame_hwnd", "check_hwnd", "choice_hwnd", "owner_hwnd")),
            "Missing live native HWND/process identity")
    require(type(identity.get("owner_name")) is str and
            identity["owner_name"].startswith("Resonance synthetic owner "), "Missing synthetic owner identity")
    require(positive_integer(case.get("launcher_pid")),
            "Missing owned fixture launcher identity")
    require(type(identity.get("nonce")) is str and
            re.fullmatch("[0-9a-f]{32}", identity["nonce"]) is not None and
            identity["owner_name"] == "Resonance synthetic owner " + identity["nonce"],
            "Fixture owner is not bound to the fresh launch nonce")
    require(case.get("fixture_job_membership") is True and
            case.get("fixture_job_cleanup") == "CONFIRMED",
            "Fixture membership or full owned Job cleanup was not confirmed")
    require(type(case.get("fixture_launcher_exit")) is int and
            case["fixture_launcher_exit"] == 0 and type(case.get("fixture_exit")) is int and
            case["fixture_exit"] == 0, "Fixture did not exit successfully")
    rows = case.get("observations")
    require(type(rows) is list and [row.get("step") for row in rows] == list(STEPS),
            "Missing, duplicate or reordered NVDA observations")
    previous = -1
    for row in rows:
        validate_observation(row, identity, language)
        require(row["speech_start"] >= previous, "Stale NVDA speech was reused")
        previous = row["speech_end"]
    return case


def validate_report(report, source_sha):
    require(re.fullmatch(r"[0-9a-f]{40}", source_sha) is not None, "Invalid source identity")
    require(report.get("schema") == "resonance-nvda-announcements/1", "Unexpected report schema")
    require(report.get("source_sha") == source_sha, "Report belongs to another source")
    require(report.get("status") == "PASS", "Actual NVDA qualification did not pass")
    require(report.get("nvda_version") == "2026.3.2" and
            report.get("nvda_source") == "4bdd1e4cacb85f9c9d04bcfd465341abaa53cd42",
            "Wrong NVDA qualification version")
    require(all(report.get(key) == value for key, value in LIMITATIONS.items()),
            "Unsupported manual or physical acceptance claim")
    cases = report.get("cases")
    require(type(cases) is list and [case.get("language") for case in cases] == ["en", "uk"],
            "Both exact interface-language cases must execute")
    for case in cases:
        validate_case(case)
        nvda = case.get("nvda_server")
        require(type(nvda) is dict and positive_integer(nvda.get("pid")) and
                nvda.get("address") == "127.0.0.1" and nvda.get("port") == 8270,
                "Missing actual owned NVDA server")
        require(type(nvda.get("exe_sha256")) is str and
                re.fullmatch(r"[0-9a-f]{64}", nvda["exe_sha256"]) is not None,
                "Missing actual NVDA executable identity")
        origins = case.get("installed_origins")
        require(type(origins) is dict and set(origins) == {
            "carr_library.ui.literature_matrix", "carr_library.ui.studio_dialog_language"},
            "Missing installed application origin checks")
        for value in origins.values():
            require(value.get("matched_checkout") is True and value.get("outside_checkout") is True,
                    "Application was not installed from the exact selected source")
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--report", type=Path, required=True)
    parser.add_argument("--source", required=True)
    options = parser.parse_args()
    validate_report(json.loads(options.report.read_text(encoding="utf-8")), options.source)
    print("PASS: 12 fresh actual-NVDA observations; manual/hearing/Braille remain NOT_RUN")
