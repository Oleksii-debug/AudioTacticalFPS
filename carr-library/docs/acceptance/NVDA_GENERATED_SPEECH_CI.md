# Actual NVDA generated-speech qualification

This is a bounded Windows route, not a result. Its status becomes PASS only
after the exact installed bundle completes the native probe in CI.

## Pinned tool

The [official release metadata](https://api.github.com/repos/nvaccess/nvda/releases/tags/release-2026.3.2)
identifies NVDA 2026.3.2, asset nvda_2026.3.2.exe, 70,215,952 bytes and SHA-256
daf2abfe6f94ba4cb842d39f1a65224a6c6954ad1cb965332d554b70169bd13e.
The [asset URL](https://github.com/nvaccess/nvda/releases/download/release-2026.3.2/nvda_2026.3.2.exe)
is recorded directly in the qualification helper. Release source is
4bdd1e4cacb85f9c9d04bcfd465341abaa53cd42.

The exact release's [argument parser](https://github.com/nvaccess/nvda/blob/4bdd1e4cacb85f9c9d04bcfd465341abaa53cd42/source/argsParsing.py)
supports a portable copy, explicit configuration/log paths, IO logging and
disabled add-ons. Its [entrypoint](https://github.com/nvaccess/nvda/blob/4bdd1e4cacb85f9c9d04bcfd465341abaa53cd42/source/nvda.pyw)
exits without replacing an existing NVDA instance when --ease-of-access is set.
The helper also refuses an existing NVDA window before starting its owned family.

The [speech implementation](https://github.com/nvaccess/nvda/blob/4bdd1e4cacb85f9c9d04bcfd465341abaa53cd42/source/speech/speech.py)
emits Speaking sequences at IO log level before passing them to the speech
manager. The [current-focus command](https://github.com/nvaccess/nvda/blob/4bdd1e4cacb85f9c9d04bcfd465341abaa53cd42/source/globalCommands.py)
obtains the real focused NVDAObject. The probe injects ordinary native keys;
it does not supply text through an NVDA speak-text/controller API.

## Scope and isolation

scripts/windows_installed_nvda_smoke.py uses the installed application interpreter,
the real application entrypoint, wxMSW event loop and four Ukrainian landing
controls. It observes the library chooser, Open, Refresh and status, then native
Shift+Tab returning to Refresh. Each control must retain foreground/focus and
produce its expected name after an actual logged NVDA+Tab query. The parent
rederives all five observations from retained byte ranges in the NVDA IO log.

The new profile explicitly selects the built-in silence synthesizer. This
measures actual NVDA-generated announcement text, without an audio endpoint.
Audio listening, physical keyboard operation, Braille and full human NVDA
acceptance remain NOT_RUN. No user's NVDA configuration or selected voice is used.

Preparation requires an already downloaded installer with the exact pin. It
creates a fresh runner-private portable tree and retains every original file,
including documentation/copying.txt. The installer and all returned portable
executables are blocked outbound by the CI workflow. Both preparation and live
execution have bounded owned process families; cleanup does not issue a global
NVDA quit command. No NVDA binary is added to the application or delivery ZIPs.

The helper never downloads. With the installed Python, call --prepare using
--bundle, --source-commit, --installer, --work-dir and --report. Add the returned
portable executable inventory to the active firewall rules, then call --run
with the same bundle, source and work directory and a new report path.
Preparation and live execution each have a 150-second limit; the native
application child has 85 seconds. Run the independent stdlib evidence contracts
before the live route:

    python -I -B -X utf8 -m unittest discover -s tests/ui -p test_windows_installed_nvda_smoke.py -v

Successful live reports bind the source commit, installed manifest, loaded
application module hashes, pinned NVDA version, captured IO log and exact
announcements. The receipt field nvda_generated_speech may become PASS; the
separate human_nvda_acceptance and audio_listening fields remain NOT_RUN.
