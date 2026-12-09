# Actual supplied-ASR recovery fixture

This data was produced by the existing reviewed supplied V4.3 worker through
`TranscriptionService`, using a separately admitted private Linux runtime and
actual Small-model inference. Two authored Ukrainian sentences were first
synthesized by the existing public Piper engine. The retained inputs and all
eight TXT/SRT/VTT/JSON outputs are exact completed product bytes.

`fixture.json` records their immutable identities and the execution scope.
The data tree contains only fifteen typed job-data files. It contains no worker
source, model weights, interpreter, runtime manifest, raw logs or user recording.
Generic absolute paths in immutable job/configuration/completion records are
inert provenance; they must never be opened, rewritten or granted execution
authority during historical recovery. These records were not sanitized after
execution: their hashes bind the original bytes.

Recovery tests must copy this exact completed job into the ordinary full-graph
fixture, validate it through the production historical verifier before backup,
perform real crash/direct/protected restoration, and revalidate every input,
output, saved definition and completion hash without reviewing or launching ASR.
This fixture supports recovery testing on Windows and Linux. It does not claim
Windows ASR execution, acoustic quality, human listening or D07 acceptance.
