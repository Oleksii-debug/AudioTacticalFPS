# Observed exact public Pack46 INF

Read-only collector f5827df37fd538940f10bf8d66493eb0b28e076b completed run47126075815/job144322721454. It downloaded the one literal official public archive, verified all 1,324,680 bytes against the existing SHA256 pin, and read only the exact 11,361-byte INF member through ZIP EOF/CRC and its independent SHA256 pin. The recovered UTF-8 literal text is retained with its original CRLF bytes and was independently rehashed after parsing the original primary stdout report.

The signed-package input defines two render category GUID/name pairs: CABLE Input ends in 1B74 and CABLE In 16 Ch ends in 1B75. Both use the same render topology reference. The OEM override uses the wildcard KSNODETYPE_ANY and assigns the same 48 kHz, 24-bit stereo default format to EP0 and EP1. Those facts do not yet establish which actual observed MMDevice endpoint carries which category. No first-index, default-device or friendly-name selection is admitted.

The collector executed no package code, signature verifier, driver install, native endpoint operation or application build/install. Its status is OBSERVED, not a kernel, WASAPI, NVDA or product acceptance verdict. The original archive is available in the collector's Actions artifact; artifact metadata is retained here without claiming that this evidence assembly downloaded or rehashed that ZIP.
