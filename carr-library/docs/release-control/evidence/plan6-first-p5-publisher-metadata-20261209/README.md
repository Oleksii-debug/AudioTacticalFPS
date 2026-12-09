# First P5 publisher metadata acquisition

This packet preserves the original metadata-only workflow artifact, without repacking or model inference.

- Exact source: 828eff918989aa5da39e1dd38f8639e7bf8732f0.
- Run: https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/48427243047 ; attempt 1, SUCCESS.
- Workflow: .github/workflows/res11-p5-publisher-metadata.yml.
- Original artifact: 16344427400, 3,987,100 bytes.
- Original ZIP SHA256: a297af43cb309129271b507c9bdedbbe388ea70514d2f791e867b4ca9e9dc7e3.
- Publisher: cross-encoder/mmarco-mMiniLMv2-L12-H384-v1.
- Exact publisher revision: 1427fd652930e4ba29e8149678df786c240d8825.
- Read-only metadata outcome: COMPLETE_PINNED_METADATA; zero weights downloaded, runtime imports or model calls.
- All six archive member sizes and hashes, original API artifact digest, safe extraction and CRC result are in intake.json.

The original ZIP contains the exact first README.md, config.json, tokenizer_config.json, special_tokens_map.json, tokenizer.json and metadata-receipt.json. The receipt is duplicated byte-for-byte outside the ZIP for ordinary source review; the large tokenizer is retained inside the original ZIP.

The independently reviewed source bounded each of five publisher responses, restricted HTTPS redirects, preserved raw bytes before content validation, and atomically retained the initial and partial receipts. A hard Linux timer bounded the whole acquisition to 240 seconds and each file to 180 seconds. This first run completed normally.

The exact model card declares Apache-2.0. The exact config declares XLMRobertaForSequenceClassification with one LABEL_0 and Identity activation. tokenizer_config.json declares a 512-token maximum. These metadata do not establish Ukrainian/Slovak retrieval quality, calibrated score probabilities, latency, model graph compatibility, production readiness, or Plan6 completion.

The separately predeclared candidate weight is the official onnx/model_quint8_avx2.onnx at this same revision: 118,620,016 bytes, SHA256 6c2513767fb63d008a4377bef7a7a3555433d9436342bb53e35a3a72ffc52d4b. It was not downloaded or executed by this metadata run. Its first acquisition and old-384 development remain separate frozen steps. No exposed/fresh labels were consulted by this acquisition.

The earlier unreferenced 6290dc source was reviewed and corrected before any branch was published. The only executed metadata source is 828eff; the first actual result has not been retried or replaced.
