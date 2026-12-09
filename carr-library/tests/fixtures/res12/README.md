# Retained actual ASR on synthetic speech

`saved-synthetic-asr-640b.zip` contains 130 unchanged managed job files from
the previously accepted execution at product commit
`640b0d7c30dbd33ead7c583a6c2b2ae923225bbc`. Four jobs processed 22 inputs
and published 88 original TXT/SRT/VTT/JSON outputs. Inputs are the 11 generated
eSpeak/FFmpeg fixtures from the existing public
`scripts/qualification/res07/make_asr_fixture_corpus.py`. They contain short
train/window/books test phrases, silence, noise and derived video, with no
user recording or personal data.

The saved output was produced by actual Tiny-model execution. It is not a
recognition-quality reference: several words and language decisions are
wrong. Recovery checks compare the accepted bytes exactly and do not claim
new inference, language accuracy or listening acceptance.

The independently reviewed original evidence digest, public generator digest,
original producer report digests and selected-file inventory are recorded in
the archive's `evidence/saved-product-qualification.json`. Its metadata was
derived from the original reports; every selected managed job file is unchanged.
The adjacent JSON pins the reduced archive itself. No original archive extras,
private worker source, executable, model weights, credentials or runtime
manifest files are included.

Historical definitions/configuration retain their exact disposable execution
paths. Those strings carry no authorization, are not opened during receipt
validation, and are deliberately preserved so the original definition and
completion hashes remain valid after moving between operating systems.
The opt-in recovery qualifier verifies current saved completion, reading and
four-format exports without admitting an ASR runtime or launching a worker.
