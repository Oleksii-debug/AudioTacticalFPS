set -euo pipefail
curl --fail --location --retry 2 --max-time 120 --max-filesize 65536 \
  'https://github.com/bblanchon/pdfium-binaries/releases/download/chromium%2F7999/pdfium-attestation.json' \
  --output pdfium-attestation.json
printf '%s\n' \
  '26a1807dac3c62759f6bb71cf3add45d931ae9c22ae15fe7ccbf3fdd735fe1a4  pdfium-attestation.json' \
  '55329d5cb5de8a379a2fc563106492d7f385a1f795d18970922c71f708f9fbb4  pdfium-win-x64.tgz' | sha256sum --check --strict
policy=(--repo bblanchon/pdfium-binaries
  --bundle pdfium-attestation.json
  --signer-workflow bblanchon/pdfium-binaries/.github/workflows/build-all.yml
  --source-digest b9132659ca171211a8b7a996e0e4df2d317961ad
  --signer-digest b9132659ca171211a8b7a996e0e4df2d317961ad
  --deny-self-hosted-runners
  --predicate-type https://slsa.dev/provenance/v1)
gh attestation verify pdfium-win-x64.tgz "${policy[@]}" --format json > native-attestation-verification.json
cp pdfium-win-x64.tgz modified-native.tgz
printf '\000' >> modified-native.tgz
if gh attestation verify modified-native.tgz "${policy[@]}" > native-attestation-negative.log 2>&1; then
  echo 'ERROR: changed artifact accepted by attestation verifier' >&2
  exit 1
else
  status=$?
  printf 'Changed artifact rejected, exit status %s\n' "$status" | tee -a native-attestation-negative.log
fi
