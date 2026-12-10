#!/usr/bin/env bash
set -euo pipefail
cd /workspace/scratch/9f892dd08f7e/verification/ocr-owner-public/source/carr-library
export TMPDIR=/tmp/ocr-owner-public-native-9f892
export TESSDATA_PREFIX=/workspace/scratch/060ec3625a11/receiver-tessdata
export PYTHONDONTWRITEBYTECODE=1
export PYTEST_DISABLE_PLUGIN_AUTOLOAD=1
mkdir -p "$TMPDIR"
/workspace/scratch/9f892dd08f7e/ocr-test-env/bin/python -B scripts/ci_check.py --jobs 1 tests/extract/test_manual_ocr_rotation.py tests/extract/test_ocr_language_detection.py tests/extract/test_ocr_languages.py tests/ui/test_ocr_language_dialog.py tests/ui/test_res13_ocr_selector_locale.py tests/conversion/test_automatic_ocr.py tests/extract/test_manual_ocr_rotation_native.py tests/conversion/test_manual_rotation_conversion.py tests/storage/test_manual_ocr_rotation_replay.py > /workspace/scratch/9f892dd08f7e/verification/ocr-owner-public/source-strict.log.rerun 2>&1
/workspace/scratch/9f892dd08f7e/ocr-test-env/bin/python -B scripts/ci_check.py --jobs 1 tests/packaging/test_installed_bulk_qualification.py > /workspace/scratch/9f892dd08f7e/verification/ocr-owner-public/bulk-policy.log.rerun 2>&1
