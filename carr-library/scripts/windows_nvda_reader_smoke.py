"""Real NVDA speech/focus acceptance for the real source reader on owned CI.

Run with -I -B on a disposable GitHub-hosted Windows VM after the pinned
prepare_nvda_acceptance.ps1. This never launches on a user's desktop and never
replaces an existing NVDA. Both source and installed modes execute production
LibraryApp, DesktopFrame, ReadingDialog, workers, persistence and key handlers.
Only the separate observer's passive NVDA extension points provide speech data.
Physical listening, manual NVDA use and language quality remain NOT_RUN.
"""
from argparse import ArgumentParser
from contextlib import contextmanager
import base64
import binascii
import ctypes
from hashlib import sha256
import importlib.metadata
import importlib.util
import json
import os
from pathlib import Path, PureWindowsPath
import re
import shutil
import socket
import subprocess
import sys
import sysconfig
import threading
import tomllib
from tempfile import TemporaryDirectory
from time import monotonic, monotonic_ns, perf_counter_ns, sleep
import traceback
from uuid import uuid4
import wave


CHECKOUT = Path(__file__).resolve().parents[1]
VERSION = '2026.3.2'
ASSET_URL = ('https://github.com/nvaccess/nvda/releases/download/'
             'release-2026.3.2/nvda_2026.3.2.exe')
ASSET_BYTES = 70215952
ASSET_SHA256 = 'daf2abfe6f94ba4cb842d39f1a65224a6c6954ad1cb965332d554b70169bd13e'
PORTABLE_COPY_PIN = dict(
    files=1878, total_bytes=341143584,
    manifest_sha256='036a3e4ad11513ee64f347d4d3e4bcd8f21ef7783838f4bec0dfd5130eb9130f',
    executable_sha256='23cadc236ad260d237c3ae3e6f2f3a58fc669f8bde6d9529a680a5a921037871',
    alias_source='nvda_noUIAccess.exe',
    upstream_commit='4bdd1e4cacb85f9c9d04bcfd465341abaa53cd42',
)
MAX_TRANSCRIPT_BYTES = 8 * 1024 * 1024
TIMEOUT = 120


def require(condition, message):
    if not condition:
        raise AssertionError(message)


SCREAM_COMMIT = 'aa11ca9127c52dbd84879547ce6609b4ba02522a'
SCREAM_PINS = {
    'Install/driver/x64/Scream.inf': (2467, 'fa8680796299d8e67fb3336577b92f1562974c1e90f3c81fe2ab6ad7cb0f540c'),
    'Install/driver/x64/Scream.sys': (37592, '2a904d9b09162beac9e975330f29712e009a710828e8cb6c63a6c2eff9152ce1'),
    'Install/driver/x64/scream.cat': (7270, '7154ae3ac1a65b1bcf400f1eedb3074c4c018b44a66e3230fc3943b02ceb0737'),
    'LICENSE': (2667, '474efa5ba118453c1f35231db3c3b351f7fbf3575aed105263ddb4e82f8a72b4'),
}


VBCABLE_URL = 'https://download.vb-audio.com/Download_CABLE/VBCABLE_Driver_Pack46.zip'
VBCABLE_BYTES = 1324680
VBCABLE_SHA256 = 'bc44e8974191a5a2427d6c979e2dab08dbb09925f3f435dfa2f0ba3e45b6eb90'
VBCABLE_CATALOG = 'vbaudio_cable64_win10.cat'
VBCABLE_SYS = 'vbaudio_cable64_win10.sys'
VBCABLE_INF = 'vbMmeCable64_win10.inf'
VBCABLE_KERNEL_POLICY = 'CURRENT_HOST_DEFAULT_WITH_EXPLICIT_KP_AND_MATCHING_CATALOG'
VBCABLE_SIGNTOOL_BYTES = 543184
VBCABLE_SIGNTOOL_SHA256 = '0d0189af3356554a462c2a60d0d59f6006b68d743f5c0cc93c530b083706f075'
VBCABLE_PINS = {
    "pin_in.ico": (7358, "934865449455103c1c5997d8220acd160c3891f8a870f8e745b743d12681ac42"),
    "pin_out.ico": (7358, "e8728a811e1f1af7d2ba31f77e47d449d5bba091e3e89a0df325ac7a3e67652c"),
    "readme.txt": (3846, "f865f3e78e37006d48e56c93f51eff4ca79acda9969854400d79bfa3db38a8d5"),
    "vbaudio_cable_2003.cat": (8868, "23a10e3bcd6ffe0de6d3d67830be4c447724b3299e13e954dd6bd2257cf55da1"),
    "vbaudio_cable_2003.sys": (34024, "9650e20c38429d4680a7e603ecbe6601914ec4c94f8473112f21515bf53b84cf"),
    "vbaudio_cable_vista.cat": (8872, "810b30193a400b1559302c23f81ef8aaadf038b3caf3aff9bf200b59688a2def"),
    "vbaudio_cable_vista.sys": (34024, "8b02c26313b75ceb8fb9bd16b6b167cf70d7f3bc977dfc1986c0859f8c72b49f"),
    "vbaudio_cable_win7.cat": (8868, "1c38afacf115818c925bc26faf216e3563e85bbc4d6d793e5f76f2aa670d08e7"),
    "vbaudio_cable_win7.sys": (34024, "d047e3ee66e3ee023e598232ea22aa28dbb39adeabe818adfb2a72ab738df0b9"),
    "vbaudio_cable_xp.cat": (8860, "51434ebbda13caf3c7617ef3035126baacca3e523feaf6828b398d52503d70d2"),
    "vbaudio_cable_xp.sys": (34024, "9f9bc80a96cc94c761887749e51d9b4fb7ee6741ce624b8b2f9f85cd2e3fb02e"),
    "vbaudio_cable64_2003.cat": (8876, "70f88e34c857c999367eb5b0303e23f5676b15a79ed4054f374749232baa0e3a"),
    "vbaudio_cable64_2003.sys": (41192, "5a726f3f1616f587c9f118bf337fd359df3f7cb9fc967a14229d59a31f2a9720"),
    "vbaudio_cable64_vista.cat": (8880, "cc17731e91f2f071e4a108bba34a2b8dcb69ea5975f4b9c39fcbc670e5cf15fb"),
    "vbaudio_cable64_vista.sys": (41192, "703572fa9e8aa1616e6b2abd36b91a4718de77eadc02ae05ed2c8f304d058afc"),
    "vbaudio_cable64_win10.cat": (12993, "5d24c17858b49ad83bb856c66c24c5c2aecdb89cbaae2f8179c15d351124fa9f"),
    "vbaudio_cable64_win10.sys": (144632, "7ebcbbe7004d185f7b29613cd27fdc2dd71c1712224b767a74d2f66bdc33a7ef"),
    "vbaudio_cable64_win7.cat": (8876, "800b541f06bba3925ba058e7cc7ca837cfd4d845e073309eb2a9d36a2626403a"),
    "vbaudio_cable64_win7.sys": (41192, "c7f3be383c81ab9aa642479f95872e40e19a4cfd72d4c8d7de80abc11b713e21"),
    "vbaudio_cable64arm_win10.sys": (152824, "85c217af826c2e1d478b52afc7c2248889c8478030d44e8134bd4c23b8915216"),
    "VBCABLE_ControlPanel.exe": (930848, "057d0965a633924acbb6bf6f74f3920e7abc65920f56976bb1d8d1e9fb8c43a1"),
    "VBCABLE_Setup_x64.exe": (937728, "734c35dfa6d98f48782a451633ceb471166ec70d60482fd89a1123d0ee3c4f41"),
    "VBCABLE_Setup.exe": (914176, "01ffc86b623ff3c75a883aa900c0215a89482988e1c8e55988fc0a9fb513dbed"),
    "vbMmeCable_2003.inf": (4586, "64b67f80535d92a1a8625b4c9b9f7302ed959cb375947ca993b8cbaf205d3569"),
    "vbMmeCable_vista.inf": (4142, "50761a7e817b3a5e96a4eb8e3d31fbc249b0601343dcb732dd3cbe0b0a70f232"),
    "vbMmeCable_win7.inf": (4138, "5664f33116c1021f4280cfde1c571554fbb70b5480bd58a4fd53b281cd4f515c"),
    "vbMmeCable_xp.inf": (4576, "58d9737fa732c11c8cc52839a3f61ecf2cb2a98a7dfffe423e3e591de7f56d46"),
    "vbMmeCable64_2003.inf": (4596, "73aa40eef245da221c6fc6ea3299983421c9a9051df8da7414652304f01bb835"),
    "vbMmeCable64_vista.inf": (4150, "340feb0ce66ffb7922595a763bf23d2fec07bed9e50b6cb6327e559174c515d4"),
    "vbMmeCable64_win10.inf": (11361, "cecf9181b6c85842d707330efc594824a749a1d9e01db46eba0e60e72f0a66ee"),
    "vbMmeCable64_win7.inf": (4146, "da35387ccfe813f5c553bb7e0caf4e67adbb4429e742c2bd3c2014f80e6ec516"),
}


def _receipt_text(value):
    return type(value) is str and bool(value.strip()) and '\x00' not in value


def _receipt_hex(value, length):
    return type(value) is str and re.fullmatch(r'[0-9a-fA-F]{' + str(length) + r'}', value) is not None


def _local_windows_path(value):
    require(_receipt_text(value), 'A prerequisite path is missing.')
    path = PureWindowsPath(value)
    require(path.is_absolute() and re.fullmatch(r'[A-Za-z]:', path.drive) is not None
            and '..' not in path.parts, 'A prerequisite path must be a local absolute Windows path.')
    return path


def validate_devcon_receipt(devcon, work):
    """Validate observed provenance; native Authenticode qualification is in PowerShell."""
    require(type(devcon) is dict and type(devcon.get('schema')) is int
            and devcon.get('schema') == 1 and devcon.get('selection') == 'installed_wdk_x64',
            'The audio endpoint must identify the installed WDK DevCon used.')
    observations = []
    for phase in ('source', 'copied', 'used'):
        item = devcon.get(phase)
        require(type(item) is dict and type(item.get('bytes')) is int
                and 64 <= item['bytes'] <= 16 * 1024 * 1024 and _receipt_hex(item.get('sha256'), 64)
                and item.get('machine') == 'x64'
                and type(item.get('original_filename')) is str
                and item['original_filename'].lower() == 'devcon.exe'
                and _receipt_text(item.get('file_version')) and _receipt_text(item.get('product_version')),
                'DevCon provenance has missing or invalid executable identity.')
        signature = item.get('signature')
        require(type(signature) is dict and signature.get('status') == 'Valid'
                and signature.get('signature_type') in ('Authenticode', 'Catalog')
                and signature.get('organization') == 'Microsoft Corporation'
                and _receipt_text(signature.get('subject')) and _receipt_text(signature.get('issuer'))
                and _receipt_hex(signature.get('thumbprint'), 40),
                'DevCon provenance lacks an ordinary valid Microsoft signature.')
        path = _local_windows_path(item.get('path'))
        if phase == 'source':
            suffixes = (PureWindowsPath(r'Windows Kits\10\Tools\10.0.26100.0\x64\devcon.exe'),
                        PureWindowsPath(r'Windows Kits\10\Tools\x64\devcon.exe'))
            require(any(tuple(part.lower() for part in path.parts[-len(suffix.parts):])
                        == tuple(part.lower() for part in suffix.parts) for suffix in suffixes),
                    'DevCon did not come from a bounded installed WDK candidate.')
        else:
            require(path == work / 'audio' / 'devcon-x64.exe',
                    'The copied or used DevCon is outside the owned audio directory.')
        observations.append({key: value for key, value in item.items() if key != 'path'})
    require(observations[0] == observations[1] == observations[2],
            'Installed, copied and used DevCon bytes or signature identity differ.')


def validate_scream_audio_receipt(audio, receipt):
    require(type(audio) is dict, 'A complete native audio prerequisite receipt is required.')
    expected = dict(schema=1, status='PASS', preparation='ordinary_signed_scream_4.0_driver',
                    official_source=f'https://github.com/duncanthrax/scream/tree/{SCREAM_COMMIT}',
                    source_commit=SCREAM_COMMIT, license='MS-PL', initial_state='ABSENT',
                    destination='127.0.0.1:4010', signing_policy='UNCHANGED', physical_hearing='NOT_RUN')
    require(all(type(audio.get(key)) is type(value) and audio.get(key) == value
                for key, value in expected.items()), 'The original Scream preparation contract changed.')
    require(all(_receipt_text(receipt.get(key)) and audio.get(key) == receipt[key]
                for key in ('run_id', 'run_attempt')), 'The audio endpoint belongs to another CI attempt.')
    work = _local_windows_path(audio.get('work_directory'))
    require(_local_windows_path(receipt['executable']) == work / 'portable' / 'nvda.exe',
            'NVDA and the audio endpoint must share the exact owned work directory.')
    files = audio.get('files')
    expected_files = [dict(source=f'https://raw.githubusercontent.com/duncanthrax/scream/{SCREAM_COMMIT}/{path}',
                           bytes=size, sha256=digest) for path, (size, digest) in SCREAM_PINS.items()]
    require(type(files) is list and len(files) == len(expected_files)
            and all(type(item) is dict and type(item.get('bytes')) is int for item in files)
            and sorted(files, key=lambda item: str(item.get('source'))) ==
                sorted(expected_files, key=lambda item: item['source']),
            'The original pinned Scream driver files or license differ.')
    signatures = audio.get('signatures')
    require(type(signatures) is list and len(signatures) == 2
            and all(type(item) is dict and item.get('status') == 'Valid'
                    and _receipt_text(item.get('subject')) and _receipt_hex(item.get('thumbprint'), 40)
                    for item in signatures)
            and {item.get('file') for item in signatures} == {'Scream.sys', 'scream.cat'},
            'The original Scream driver and catalog require ordinary valid signatures.')
    devices = audio.get('device_ids')
    states = audio.get('device_status')
    require(type(devices) is list and len(devices) == 1 and _receipt_text(devices[0])
            and type(states) is list and len(states) == 1 and type(states[0]) is dict
            and states[0].get('PNPDeviceID') == devices[0]
            and type(states[0].get('ConfigManagerErrorCode')) is int
            and states[0]['ConfigManagerErrorCode'] == 0,
            'The audio endpoint must identify one healthy actual native device.')
    validate_devcon_receipt(audio.get('devcon'), work)


def _validate_verifier_log(item):
    require(type(item) is dict and type(item.get('bytes')) is int
            and 0 <= item['bytes'] <= 65536 and _receipt_hex(item.get('sha256'), 64)
            and type(item.get('base64')) is str and len(item['base64']) <= 87384,
            'The actual verifier output must be bounded original bytes.')
    try:
        raw = base64.b64decode(item['base64'], validate=True)
    except (ValueError, binascii.Error) as error:
        raise AssertionError('The actual verifier output has invalid base64.') from error
    require(len(raw) == item['bytes'] and sha256(raw).hexdigest() == item['sha256'],
            'The original verifier output bytes differ from their digest.')


def validate_vbcable_audio_receipt(audio, receipt):
    """Admit only the fixed official package and actual current-host catalog results."""
    expected = dict(schema=2, status='PASS',
                    preparation='ordinary_signed_vbcable_pack46_win10_x64',
                    official_source='https://vb-audio.com/Cable/', initial_state='ABSENT',
                    capture='wasapi-loopback', signing_policy='UNCHANGED',
                    trust_store_changes='NOT_RUN', vendor_installers_executed='NOT_RUN',
                    kernel_policy=VBCABLE_KERNEL_POLICY, physical_hearing='NOT_RUN',
                    installation_started=True, held_inputs_unchanged='PASS')
    require(all(type(audio.get(key)) is type(value) and audio.get(key) == value
                for key, value in expected.items()),
            'The exact VB-CABLE preparation contract changed.')
    require(_receipt_text(audio.get('operating_system'))
            and len(audio['operating_system']) <= 256,
            'The actual kernel-policy host identity is absent.')
    require(all(_receipt_text(receipt.get(key)) and audio.get(key) == receipt[key]
                for key in ('run_id', 'run_attempt')),
            'The audio endpoint belongs to another CI attempt.')
    work = _local_windows_path(audio.get('work_directory'))
    require(_local_windows_path(receipt['executable']) == work / 'portable' / 'nvda.exe',
            'NVDA and the audio endpoint must share the exact owned work directory.')
    download = audio.get('download')
    require(type(download) is dict and type(download.get('bytes')) is int
            and download == dict(url=VBCABLE_URL, bytes=VBCABLE_BYTES, sha256=VBCABLE_SHA256),
            'The exact official VB-CABLE archive pin differs.')
    files = audio.get('files')
    expected_files = [dict(path=path, bytes=size, sha256=digest)
                      for path, (size, digest) in VBCABLE_PINS.items()]
    require(type(files) is list and len(files) == 31
            and all(type(item) is dict and type(item.get('bytes')) is int for item in files)
            and sorted(files, key=lambda item: str(item.get('path'))) ==
                sorted(expected_files, key=lambda item: item['path']),
            'The complete fixed VB-CABLE package inventory differs.')
    signatures = audio.get('signatures')
    require(type(signatures) is list and len(signatures) == 2
            and all(type(item) is dict and item.get('status') == 'Valid'
                    and item.get('signature_type') == 'Authenticode'
                    and _receipt_text(item.get('subject')) for item in signatures)
            and {item.get('path') for item in signatures} == {VBCABLE_CATALOG, VBCABLE_SYS},
            'The actual original catalog and SYS require ordinary valid signatures.')
    observed = {item['path']: item for item in signatures}
    require(observed[VBCABLE_CATALOG].get('thumbprint') ==
                '6022340C9F4CB00307DF8DB036D392ADAC766212'
            and observed[VBCABLE_CATALOG]['subject'].startswith(
                'CN=Microsoft Windows Hardware Compatibility Publisher,')
            and observed[VBCABLE_SYS].get('thumbprint') ==
                '762B6D6B2958E709F24C8DEA080150E2D4FB5889',
            'The exact original catalog or driver publisher changed.')
    tool = audio.get('signtool')
    require(type(tool) is dict and type(tool.get('bytes')) is int
            and tool['bytes'] == VBCABLE_SIGNTOOL_BYTES
            and tool.get('sha256') == VBCABLE_SIGNTOOL_SHA256,
            'The native kernel verifier differs from the qualified installed SDK.')
    tool_path = _local_windows_path(tool.get('path'))
    suffix = PureWindowsPath(r'Windows Kits\10\bin\10.0.26100.0\x64\signtool.exe')
    require(tuple(part.lower() for part in tool_path.parts[-len(suffix.parts):]) ==
            tuple(part.lower() for part in suffix.parts),
            'The exact installed SDK verifier path differs.')
    signature = tool.get('signature')
    require(type(signature) is dict and signature.get('status') == 'Valid'
            and signature.get('signature_type') == 'Authenticode'
            and _receipt_text(signature.get('subject'))
            and re.search(r'(^|,\s*)O=Microsoft Corporation(,|$)', signature['subject'])
            and _receipt_hex(signature.get('thumbprint'), 40),
            'The actual SDK verifier lacks ordinary valid Microsoft trust.')
    checks = audio.get('kernel_verifications')
    require(type(checks) is list and len(checks) == 2
            and all(type(item) is dict for item in checks)
            and {item.get('member') for item in checks} == {VBCABLE_INF, VBCABLE_SYS},
            'Both exact catalog-member kernel checks are required.')
    package = work / 'audio' / 'package'
    for check in checks:
        result = check.get('result')
        require(check.get('catalog') == VBCABLE_CATALOG and type(result) is dict
                and result.get('executable') == str(tool_path)
                and type(result.get('exit_code')) is int and result['exit_code'] == 0
                and result.get('argv') == ['verify', '/kp', '/v', '/c',
                    str(package / VBCABLE_CATALOG), str(package / check['member'])],
                'The actual matching-catalog kernel command or successful exit differs.')
        for stream in ('stdout', 'stderr'):
            _validate_verifier_log(result.get(stream))
    devices = audio.get('device_ids')
    states = audio.get('device_status')
    require(type(devices) is list and len(devices) == 1 and _receipt_text(devices[0])
            and type(states) is list and len(states) == 1 and type(states[0]) is dict
            and states[0].get('PNPDeviceID') == devices[0]
            and type(states[0].get('ConfigManagerErrorCode')) is int
            and states[0]['ConfigManagerErrorCode'] == 0
            and states[0].get('Service') == 'VBAudioVACMME'
            and type(states[0].get('HardwareID')) is list
            and 'VBAudioVACWDM' in states[0]['HardwareID'],
            'The endpoint must identify one healthy actual VB-CABLE native device.')
    installed = audio.get('installed_driver')
    require(type(installed) is dict and installed.get('service') == 'VBAudioVACMME'
            and installed.get('state') == 'Running'
            and installed.get('hardware_id') == 'VBAudioVACWDM'
            and installed.get('version') == '3.5.2.0'
            and type(installed.get('bytes')) is int
            and (installed['bytes'], installed.get('sha256')) == VBCABLE_PINS[VBCABLE_SYS]
            and type(installed.get('inf_name')) is str
            and re.fullmatch(r'oem[0-9]+\.inf', installed['inf_name']) is not None,
            'The running native service is not bound to the exact original driver.')
    system_root = _local_windows_path(installed.get('system_root'))
    installed_path = _local_windows_path(installed.get('path'))
    require(installed_path.is_relative_to(system_root / 'System32' / 'DriverStore' / 'FileRepository')
            and installed_path.name == VBCABLE_SYS,
            'The native audio service is outside its normal DriverStore package.')
    validate_devcon_receipt(audio.get('devcon'), work)
    require(selected_render_endpoint(receipt) is not None,
            'The VB-CABLE variant requires a real observed WASAPI render endpoint.')


def validate_audio_receipt(audio, receipt):
    require(type(audio) is dict, 'A complete native audio prerequisite receipt is required.')
    if type(audio.get('schema')) is int and audio['schema'] == 2:
        return validate_vbcable_audio_receipt(audio, receipt)
    return validate_scream_audio_receipt(audio, receipt)


def validate_vbcable_files(audio, runner_temp, program_files_x86, system_root):
    """Re-read the admitted archive, full inventory, verifier and running driver."""
    work = Path(audio['work_directory']).resolve(strict=True)
    require(work.is_relative_to(runner_temp), 'Audio prerequisites are outside RUNNER_TEMP.')
    expected = [(work / 'audio' / 'VBCABLE_Driver_Pack46.zip', VBCABLE_BYTES, VBCABLE_SHA256)]
    expected.extend((work / 'audio' / 'package' / name, size, digest)
                    for name, (size, digest) in VBCABLE_PINS.items())
    tool = Path(audio['signtool']['path']).resolve(strict=True)
    require(tool == Path(program_files_x86).resolve(strict=True) /
            'Windows Kits/10/bin/10.0.26100.0/x64/signtool.exe',
            'The recorded verifier is not the actual installed SDK on this runner.')
    expected.append((tool, VBCABLE_SIGNTOOL_BYTES, VBCABLE_SIGNTOOL_SHA256))
    installed = audio['installed_driver']
    actual_root = Path(system_root).resolve(strict=True)
    driver = Path(installed['path']).resolve(strict=True)
    require(Path(installed['system_root']).resolve(strict=True) == actual_root
            and driver.is_relative_to(actual_root / 'System32/DriverStore/FileRepository')
            and driver.name == VBCABLE_SYS,
            'The running driver is outside the actual system DriverStore.')
    expected.append((driver, *VBCABLE_PINS[VBCABLE_SYS]))
    for path, size, digest in expected:
        require(path.is_file() and not path.is_symlink() and path.stat().st_size == size,
                'An admitted native audio prerequisite is absent or changed.')
        with path.open('rb', buffering=0) as stream:
            value, remaining = sha256(), size
            while remaining:
                block = stream.read(min(65536, remaining))
                require(bool(block), 'An admitted native audio prerequisite was truncated.')
                remaining -= len(block)
                value.update(block)
            require(not stream.read(1) and value.hexdigest() == digest,
                    'An admitted native audio prerequisite changed after preparation.')


def validate_devcon_files(receipt, runner_temp, program_files_x86):
    """Recheck the actual copied bytes before starting native acceptance."""
    audio = receipt['audio_endpoint']
    used = audio['devcon']['used']
    path = Path(used['path']).resolve(strict=True)
    work = Path(audio['work_directory']).resolve(strict=True)
    require(work.is_relative_to(runner_temp) and path == work / 'audio' / 'devcon-x64.exe'
            and path.is_file() and path.stat().st_size == used['bytes']
            and sha256(path.read_bytes()).hexdigest() == used['sha256'],
            'The owned DevCon executable changed after preparation.')
    root = PureWindowsPath(program_files_x86) / 'Windows Kits' / '10' / 'Tools'
    require(PureWindowsPath(audio['devcon']['source']['path']) in
            (root / '10.0.26100.0' / 'x64' / 'devcon.exe', root / 'x64' / 'devcon.exe'),
            'The recorded DevCon source is not an installed WDK candidate on this runner.')


def validate_distribution_preparation(receipt):
    """Admit only the reviewed data-only copy of the exact official payload."""
    proof = receipt.get('portable_preparation')
    require(type(proof) is dict, 'A complete data-only NVDA preparation receipt is required.')
    expected = dict(schema=1, status='PREPARED', preparation='pinned_distribution_portable_copy',
                    version=VERSION, installer_sha256=ASSET_SHA256, installer_bytes=ASSET_BYTES,
                    owned_family='SETTLED', temporary_stage='REMOVED', nvda_started=False,
                    runtime_acceptance='NOT_RUN', **PORTABLE_COPY_PIN)
    require(set(proof) == set(expected) | {'source_commit', 'extractor', 'executable',
                                         'receipt_sha256', 'receipt_bytes'},
            'The data-only NVDA preparation evidence is incomplete or has unknown fields.')
    require(all(type(proof.get(key)) is type(value) and proof.get(key) == value
                for key, value in expected.items()),
            'The portable copy differs from the exact reviewed NVDA distribution or cleanup contract.')
    require(type(receipt.get('source_commit')) is str
            and re.fullmatch(r'[0-9a-f]{40}', receipt['source_commit']) is not None
            and proof.get('source_commit') == receipt['source_commit'],
            'The portable-copy preparation belongs to another source.')
    require(proof.get('executable') == receipt.get('executable')
            and receipt.get('executable_sha256') == PORTABLE_COPY_PIN['executable_sha256'],
            'The portable executable is not the exact reviewed no-UIAccess copy.')
    require(type(proof.get('receipt_bytes')) is int and 0 < proof['receipt_bytes'] <= 4 * 1024**2
            and type(proof.get('receipt_sha256')) is str
            and re.fullmatch(r'[0-9a-f]{64}', proof['receipt_sha256']) is not None,
            'The complete portable preparation receipt identity is absent or unbounded.')
    extractor = proof.get('extractor')
    require(type(extractor) is dict and len(extractor) == 2,
            'The exact host 7-Zip executable and library identities are required.')
    paths = [_local_windows_path(value) for value in extractor]
    require({path.name.casefold() for path in paths} == {'7z.exe', '7z.dll'}
            and paths[0].parent == paths[1].parent
            and paths[0].parent.name == '7-Zip',
            'The data-only extractor is not one complete 7-Zip installation.')
    for record in extractor.values():
        require(type(record) is dict and set(record) == {'bytes', 'sha256'}
                and type(record['bytes']) is int and 0 < record['bytes'] <= 512 * 1024**2
                and type(record['sha256']) is str
                and re.fullmatch(r'[0-9a-f]{64}', record['sha256']) is not None,
                'An extractor identity is incomplete or untyped.')


def validate_distribution_files(receipt, executable, source_commit):
    """Rehash every official payload file before starting actual NVDA."""
    require(receipt.get('source_commit') == source_commit,
            'The reviewed portable copy belongs to a different source commit.')
    helper_path = CHECKOUT / 'scripts/prepare_nvda_portable.py'
    spec = importlib.util.spec_from_file_location('_resonance_reviewed_nvda_distribution', helper_path)
    require(spec is not None and spec.loader is not None, 'The reviewed portable verifier is absent.')
    helper = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(helper)
    require(Path(helper.__file__).resolve() == helper_path.resolve()
            and helper.PORTABLE_PIN == PORTABLE_COPY_PIN,
            'The portable verifier has another origin or distribution pin.')
    manifest = helper.reviewed_tree_manifest(executable.parent)
    require(helper._manifest_identity(manifest) == {key: PORTABLE_COPY_PIN[key]
            for key in ('files', 'total_bytes', 'manifest_sha256')},
            'The complete official portable payload changed before native acceptance.')
    expected_root = PureWindowsPath(os.environ['ProgramFiles']) / '7-Zip'
    require({_local_windows_path(path) for path in receipt['portable_preparation']['extractor']}
            == {expected_root / '7z.exe', expected_root / '7z.dll'},
            'The recorded archive extractor is outside the actual host ProgramFiles directory.')


def validate_runtime_receipt(receipt):
    require(type(receipt) is dict and type(receipt.get('schema')) is int and receipt.get('schema') == 1,
            'Use a pinned NVDA runtime receipt with schema 1.')
    expected = dict(version=VERSION, download_url=ASSET_URL,
                    download_bytes=ASSET_BYTES, download_sha256=ASSET_SHA256,
                    existing_nvda='ABSENT')
    require(all(type(receipt.get(key)) is type(value) and receipt.get(key) == value
                for key, value in expected.items()),
            'NVDA runtime receipt differs from the exact official release pin.')
    preparation = receipt.get('preparation')
    require(preparation in ('official_create_portable_silent', 'pinned_distribution_portable_copy'),
            'NVDA runtime receipt has an unsupported preparation route.')
    if preparation == 'pinned_distribution_portable_copy':
        validate_distribution_preparation(receipt)
    else:
        require('portable_preparation' not in receipt,
                'A data-only portable receipt cannot be relabelled as launcher preparation.')
    require(isinstance(receipt.get('executable'), str) and
            re.fullmatch(r'[0-9a-f]{64}', receipt.get('executable_sha256', '')) is not None,
            'NVDA runtime receipt must identify the extracted executable.')
    validate_audio_receipt(receipt.get('audio_endpoint'), receipt)
    selected_render_endpoint(receipt)


def render_capture_support():
    path = CHECKOUT / 'scripts/nvda_render_capture.py'
    spec = importlib.util.spec_from_file_location('owned_nvda_render_capture', path)
    require(spec is not None and spec.loader is not None, 'The source render adapter is absent.')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def selected_render_endpoint(receipt):
    return render_capture_support().receipt_endpoint(receipt)


def create_render_capture(receipt, path):
    support = render_capture_support()
    endpoint = support.receipt_endpoint(receipt)
    audio = receipt.get('audio_endpoint')
    if type(audio) is dict and audio.get('schema') == 2:
        require(endpoint is not None, 'The VB-CABLE variant cannot fall back to legacy UDP capture.')
    return (LoopbackPcmCapture(path) if endpoint is None
            else support.OwnedWasapiCapture(endpoint, path))


def parse_scream_packet(packet):
    """Parse only the fixed PCM packet format of the pinned real Scream driver."""
    require(type(packet) is bytes and len(packet) == 1157, 'Invalid Scream PCM packet size.')
    marker, bits, channels, mask_low, mask_high = packet[:5]
    multiplier = marker & 127
    require(1 <= multiplier <= 8 and bits in (16, 24, 32) and 1 <= channels <= 8,
            'Invalid Scream PCM format.')
    frame_bytes = (bits // 8) * channels
    require(1152 % frame_bytes == 0, 'Scream PCM payload is not a complete set of frames.')
    rate = (44100 if marker & 128 else 48000) * multiplier
    return (rate, bits, channels, mask_low | mask_high << 8), packet[5:]


class LoopbackPcmCapture:
    """Bounded real render output; never supplies samples or replaces a driver."""

    def __init__(self, path):
        self.path = path
        self.stop = threading.Event()
        self.sock = None
        self.thread = None
        self.error = None
        self.formats = {}
        self.packet_count = 0
        self.nonzero_packets = 0
        self.capture_format = None
        self.pcm = bytearray()

    def __enter__(self):
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.sock.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        self.sock.settimeout(.1)
        try:
            self.sock.bind(('127.0.0.1', 4010))
            self.thread = threading.Thread(target=self._receive, name='owned-loopback-pcm')
            self.thread.start()
        except BaseException:
            self.sock.close()
            raise
        return self

    def _receive(self):
        try:
            while not self.stop.is_set():
                try:
                    packet, source = self.sock.recvfrom(8192)
                except socket.timeout:
                    continue
                require(source[0] == '127.0.0.1', 'Audio arrived from outside the owned loopback endpoint.')
                fmt, data = parse_scream_packet(packet)
                self.packet_count += 1
                require(self.packet_count <= 100000, 'The bounded real PCM receiver is full.')
                self.formats[fmt] = self.formats.get(fmt, 0) + 1
                self.nonzero_packets += int(any(data))
                if self.capture_format is None and any(data):
                    self.capture_format = fmt
                if fmt == self.capture_format and len(self.pcm) + len(data) <= 2 * 1024 * 1024:
                    self.pcm.extend(data)
        except BaseException as exc:
            self.error = str(exc)

    def __exit__(self, *_):
        self.stop.set()
        if self.thread is not None:
            self.thread.join(timeout=2)
        self.sock.close()
        require(self.thread is None or not self.thread.is_alive(),
                'The owned loopback receiver did not stop.')
        if self.capture_format is not None and self.pcm:
            rate, bits, channels, _ = self.capture_format
            with wave.open(str(self.path), 'wb') as output:
                output.setnchannels(channels)
                output.setsampwidth(bits // 8)
                output.setframerate(rate)
                output.writeframes(self.pcm)

    def evidence(self):
        return dict(endpoint='127.0.0.1:4010', packet_count=self.packet_count,
                    nonzero_packets=self.nonzero_packets, captured_bytes=len(self.pcm),
                    formats=[dict(rate=f[0], bits=f[1], channels=f[2], channel_mask=f[3], packets=n)
                             for f, n in sorted(self.formats.items())],
                    wav_sha256=sha256(self.path.read_bytes()).hexdigest() if self.path.exists() else None,
                    capture_error=self.error, physical_hearing='NOT_RUN')


def read_events(path, *, complete=False):
    if not path.exists():
        return []
    require(path.stat().st_size <= MAX_TRANSCRIPT_BYTES, 'NVDA transcript exceeds its bound.')
    raw = path.read_bytes()
    require(len(raw) <= MAX_TRANSCRIPT_BYTES, 'NVDA transcript exceeds its bound.')
    if raw and not raw.endswith(b'\n'):
        require(not complete, 'NVDA transcript ends with an incomplete record.')
        raw = raw.rsplit(b'\n', 1)[0] + b'\n' if b'\n' in raw else b''
    rows = [json.loads(line) for line in raw.splitlines()]
    require(len(rows) <= 10000 and all(type(row) is dict and
            row.get('sequence') == index for index, row in enumerate(rows, start=1)),
            'NVDA transcript has missing, duplicated or unordered records.')
    return rows


def spoken(rows, after, target_pid, *, text, name=None, native_text=None):
    """Only a fresh real queued-speech record for the owned process can qualify."""
    for row in rows:
        focus = row.get('focus', {})
        parts = row.get('text')
        if (row.get('kind') != 'speech' or row.get('sequence', 0) <= after
                or row.get('target_pid') != target_pid or focus.get('process_id') != target_pid
                or type(parts) is not list or any(type(part) is not str for part in parts)
                or (name is not None and focus.get('name') != name)):
            continue
        if native_text is not None and (
                focus.get('role') != 'EDITABLETEXT' or 'READONLY' not in focus.get('states', [])
                or not native_text_matches(focus.get('text_info'), native_text)
                or (focus.get('value') is not None
                    and not native_text_matches(focus['value'], native_text))):
            continue
        if text in ' '.join(' '.join(parts).split()):
            return row
    return None


def native_text_matches(actual, expected):
    # wx and the native edit TextInfo provider use different Windows line-end
    # representations. Every other source character remains an exact match.
    return type(actual) is str and actual.replace('\r\n', '\n') == expected.replace('\r\n', '\n')


def espeak_voice(ui_language):
    # Pinned NVDA's voice IDs are the eSpeak data-file basenames. The English
    # file is gmw/en (language en-gb), not a voice named en-gb.
    require(ui_language in ('en', 'uk'), 'Unsupported acceptance voice language.')
    return ('en', 'en-gb') if ui_language == 'en' else ('uk', 'uk')


def audio_state_support():
    path = CHECKOUT / 'scripts/windows_audio_session_observer.py'
    spec = importlib.util.spec_from_file_location('owned_nvda_audio_state', path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def observe_owned_audio(endpoint_id, nvda):
    """Optional read-only diagnostics never qualify or replace actual PCM."""
    result = dict(status='DIAGNOSTIC_ERROR', endpoint_id=endpoint_id,
                  expected_process_id=getattr(nvda, 'pid', None),
                  audio_acceptance='NOT_ESTABLISHED', audio_settings_changed=False)
    try:
        if endpoint_id is None:
            return dict(result, status='NOT_RUN', reason='No explicit render endpoint is available.')
        if nvda is None or nvda.poll() is not None:
            return dict(result, status='NOT_RUN', reason='The owned NVDA process is not alive.')
        return audio_state_support().observe_audio_state(endpoint_id, nvda.pid)
    except Exception as error:
        return dict(result, error=type(error).__name__ + ': ' + str(error))


def start_audio_sampler(nvda, endpoint_id, private, report_directory, report):
    path = CHECKOUT / 'scripts/nvda_audio_sidecar.py'
    spec = importlib.util.spec_from_file_location('owned_nvda_audio_sampler', path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.start_audio_sampler(nvda, endpoint_id, private, report_directory, report)


def record_capture_boundary(report, phase):
    """Retain separate clock domains around parent work inside live capture."""
    require(phase in ('start', 'end'), 'Unknown capture diagnostic boundary.')
    window = report.setdefault('capture_window', dict(
        bounds='parent scope after capture entry and before capture exit',
        feed_clock='time.perf_counter_ns',
        monotonic_clock='separate; not compared with NVDA feed timestamps',
        render_audio_acceptance='NOT_ESTABLISHED'))
    for name, clock in (('perf_counter_ns', perf_counter_ns), ('monotonic_ns', monotonic_ns)):
        try:
            window[phase + '_' + name] = clock()
        except Exception as error:
            window[phase + '_' + name] = None
            window[phase + '_' + name + '_error'] = type(error).__name__


def validate_voice(row, ui_language):
    voice, language = espeak_voice(ui_language)
    require(row.get('voice') == voice and row.get('voice_language') == language,
            'The actual eSpeak voice does not match the explicit acceptance language.')


def validate_ready(row, *, pid, target_pid, profile, observer, output_device=None,
                   ui_language=None):
    require(row.get('kind') == 'ready' and row.get('nvda_pid') == pid
            and row.get('target_pid') == target_pid and row.get('version') == VERSION
            and row.get('synthesizer') == 'espeak',
            'The actual owned pinned NVDA with its genuine eSpeak driver did not become ready: '
            + json.dumps({key: row.get(key) for key in ('kind', 'nvda_pid', 'target_pid',
                                                       'version', 'synthesizer')}, sort_keys=True))
    require(Path(row.get('config_path', '')).resolve() == profile.resolve()
            and Path(row.get('observer_path', '')).resolve() == observer.resolve(),
            'NVDA did not use this run\'s isolated configuration and passive observer.')
    require(output_device is None or row.get('configured_output_device') == output_device,
            'The actual NVDA configuration did not retain the selected literal endpoint ID.')
    if ui_language is not None:
        validate_voice(row, ui_language)


def native_functions():
    from ctypes import wintypes
    user = ctypes.WinDLL('user32', use_last_error=True)
    user.FindWindowW.argtypes = [wintypes.LPCWSTR, wintypes.LPCWSTR]
    user.FindWindowW.restype = wintypes.HWND
    user.GetForegroundWindow.restype = wintypes.HWND
    user.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
    user.GetWindowThreadProcessId.restype = wintypes.DWORD
    user.PostMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
    user.PostMessageW.restype = wintypes.BOOL
    user.IsWindow.argtypes = [wintypes.HWND]
    user.IsWindow.restype = wintypes.BOOL
    return user


def window_pid(native, hwnd):
    from ctypes import wintypes
    pid = wintypes.DWORD()
    native.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    return pid.value



def shutdown_owned_nvda(process, native, observation):
    """Close only this verified process window; never send global NVDA quit."""
    observation.update(status='FAIL', owned_pid=process.pid, forced_termination=False)
    try:
        require(process.poll() is None, 'The owned NVDA stopped before controlled shutdown.')
        # wxWindowClassNR is NVDA's compatibility message window. Ordinary
        # EVT_CLOSE must reach the actual wxPython MainFrame.
        hwnd = native.FindWindowW('wxWindowNR', 'NVDA')
        require(hwnd and window_pid(native, hwnd) == process.pid,
                'Refusing to send quit to an NVDA window not owned by this probe.')
        observation['window_handle'] = int(hwnd)
        # NVDA's MainFrame EVT_CLOSE uses core.triggerNVDAExit when the
        # isolated profile has askToExit=False, requesting core shutdown
        # while the wx event loop is still active.
        require(native.PostMessageW(hwnd, 0x0010, 0, 0), 'Could not close the owned NVDA window.')
        observation['request'] = 'WM_CLOSE to owned PID window'
        process.wait(timeout=15)
        observation['exit_code'] = process.returncode
        require(process.returncode == 0, 'Owned NVDA did not shut down successfully.')
        observation['status'] = 'PASS'
    finally:
        if process.poll() is None:
            observation['forced_termination'] = True
            process.terminate()
            process.wait(timeout=10)
            observation['exit_code'] = process.returncode


@contextmanager
def isolated_product_locations(private):
    """Keep this process and its child product/NVDA profiles in owned storage."""
    old = {key: os.environ.get(key) for key in ('APPDATA', 'LOCALAPPDATA')}
    try:
        for key in old:
            path = Path(private) / key.lower()
            path.mkdir()
            os.environ[key] = str(path)
        yield
    finally:
        for key, value in old.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value


def require_no_nvda(native):
    require(not native.FindWindowW('wxWindowClassNR', 'NVDA'),
            'An NVDA instance already owns this desktop. No copy will be replaced.')
    # Also detect a starting copy that has not created its native window yet.
    command = ("@(Get-CimInstance Win32_Process -Filter \"Name = 'nvda.exe' OR "
               "Name = 'nvda_noUIAccess.exe' OR Name = 'nvda_slave.exe'\").Count")
    result = subprocess.run(['powershell.exe', '-NoProfile', '-NonInteractive', '-Command', command],
                            capture_output=True, text=True, timeout=15, check=True)
    require(result.stdout.strip() == '0',
            'An NVDA process already exists. No instance or configuration will be replaced.')


def isolated_profile(private, events, *, output_device=None):
    profile = private / 'nvda-profile'
    plugin = profile / 'scratchpad/globalPlugins/resonanceAcceptanceObserver.py'
    plugin.parent.mkdir(parents=True)
    shutil.copyfile(CHECKOUT / 'scripts/nvda_acceptance_observer.py', plugin)
    shutil.copyfile(CHECKOUT / 'scripts/nvda_pcm_observer.py',
                    profile / 'scratchpad/nvda_pcm_observer.py')
    (profile / 'nvda.ini').write_text('''[general]
language = en
showWelcomeDialogAtStartup = False
saveConfigurationOnExit = False
askToExit = False
[update]
askedAllowUsageStats = True
autoCheck = False
startupNotification = False
allowUsageStats = False
[speech]
synth = espeak
[[espeak]]
rate = 100
voice = uk
[development]
enableScratchpadDir = True
[virtualBuffers]
autoSayAllOnPageLoad = False
''' + render_capture_support().profile_audio_section(output_device), encoding='utf-8')
    environment = dict(os.environ, RESONANCE_NVDA_TARGET_PID=str(os.getpid()),
                       RESONANCE_NVDA_EVENTS=str(events))
    return profile, plugin, environment



def application_identity(mode, *, checkout=CHECKOUT, require_uninstalled=False):
    """Bind source metadata honestly without requiring an application build."""
    require(mode in ('source', 'installed'), 'Unknown application qualification mode.')
    require(type(require_uninstalled) is bool, 'Use an explicit uninstalled-source requirement.')
    require(not require_uninstalled or mode == 'source',
            'Installed qualification cannot require an uninstalled application.')
    name = 'universal-research-library'
    installed = bool(list(importlib.metadata.distributions(name=name)))
    if mode == 'installed':
        require(installed, 'Installed qualification requires the actual application distribution.')
        version = importlib.metadata.version(name)
    else:
        require(not require_uninstalled or not installed,
                'Source-only NVDA qualification requires the application to remain uninstalled.')
        project = tomllib.loads((Path(checkout) / 'pyproject.toml').read_text(encoding='utf-8')).get('project')
        require(type(project) is dict and project.get('name') == name,
                'Source checkout does not identify the expected application.')
        version = project.get('version')
        require(type(version) is str and bool(version.strip()) and len(version) <= 128
                and '\x00' not in version, 'Source checkout has no explicit application version.')
    return dict(product_version=version, application_installed=installed,
                source_uninstalled_required=require_uninstalled)


def module_origins(mode, *, required_modules=None):
    require(mode in ('source', 'installed'), 'Unknown application qualification mode.')
    sources = {
        'carr_library': CHECKOUT / 'src/carr_library',
        'bootstrap': CHECKOUT / 'bootstrap',
    }
    installed = Path(sysconfig.get_paths()['purelib'])
    hashes = {}
    for name, module in tuple(sys.modules.items()):
        root_name = name.split('.', 1)[0]
        if root_name not in sources:
            continue
        source = sources[root_name].resolve()
        expected = source if mode == 'source' else (installed / root_name).resolve()
        relative = Path(*name.split('.')[1:])
        filename = getattr(module, '__file__', None)
        if filename is None:
            require(list(map(lambda p: Path(p).resolve(), module.__path__)) == [expected / relative],
                    'Namespace package belongs to another installation: ' + name)
            continue
        relative = relative / '__init__.py' if hasattr(module, '__path__') else relative.with_suffix('.py')
        origin = Path(filename).resolve(strict=True)
        require(origin == expected / relative, 'Unexpected product module origin: ' + name)
        digest = sha256(origin.read_bytes()).hexdigest()
        require(digest == sha256((source / relative).read_bytes()).hexdigest(),
                'Executed product bytes differ from the selected source: ' + name)
        hashes[name] = digest
    if required_modules is None:
        required_modules = ('bootstrap', 'carr_library.application', 'carr_library.ui.desktop_app',
                            'carr_library.ui.reading_desk', 'carr_library.ui.reading_shortcuts',
                            'carr_library.reader.reading_desk', 'carr_library.reader.reading_state')
    for name in required_modules:
        require(name in hashes, 'Required production module was not executed: ' + name)
    return hashes


class NativeReadAll:
    """Use native caret movement, then NVDA+Down, without altering source text.

    One key edge per event-loop turn also gives NVDA's asynchronous gesture
    reinjection time to finish before a modifier release. Only this object's
    attempted keys are released on error; no global keyboard state is reset.
    """
    def __init__(self, wx, simulator, foreground, actions, control, target, seek_target=False):
        self.wx, self.simulator, self.foreground = wx, simulator, foreground
        self.actions, self.control = actions, control
        self.hwnd, self.source = int(control.GetHandle()), control.GetValue()
        if target not in self.source:
            raise AssertionError("The native reader does not contain the exact source quotation.")
        self.seek_target = seek_target
        self.target_index = self.source.index(target)
        if seek_target and (self.source.count(target) != 1 or
                            (self.target_index and self.source[self.target_index - 1] != '\n')):
            raise AssertionError("Native excerpt reading requires one exact quotation at a line start.")
        self.previous_position, self.line_steps = None, 0
        self.phase = self.tick = 0
        self.pending, self.held = [], []
        self.reported = self.closed = False

    def _guard(self):
        wx, control = self.wx, self.control
        focus = wx.Window.FindFocus()
        owner = wx.GetTopLevelParent(focus) if focus is not None else None
        if (not isinstance(control, wx.TextCtrl) or control.IsEditable()
                or focus != control or int(control.GetHandle()) != self.hwnd
                or owner is None or self.foreground() != owner.GetHandle()
                or control.GetValue() != self.source):
            raise RuntimeError("Native reading lost its exact immutable control or foreground owner.")

    def _emit(self, event, key, *, cleanup=False):
        row = dict(event=event, key=key, hwnd=self.hwnd, tick=self.tick, cleanup=cleanup)
        try:
            method = self.simulator.KeyDown if event == "key_down" else self.simulator.KeyUp
            accepted = method(key)
        except BaseException as error:
            row["error"] = type(error).__name__
            self.actions.append(row)
            raise
        row["wx_accepted"] = bool(accepted)
        self.actions.append(row)
        if not accepted:
            raise RuntimeError("Windows key-edge request was rejected.")

    def close(self, *, suppress_errors=False):
        self.closed = True
        self.pending.clear()
        errors = []
        for key in reversed(self.held):
            try:
                self._emit("key_up", key, cleanup=True)
            except BaseException as error:
                errors.append(error)
        self.held.clear()
        if errors and not suppress_errors:
            raise RuntimeError("Owned native reading keys could not all be released.") from errors[0]

    def __call__(self):
        self.tick += 1
        completed = False
        try:
            if self.closed:
                raise RuntimeError("Native reading has already been closed.")
            self._guard()
            if self.reported:
                completed = True
                return True
            if not self.pending:
                wx = self.wx
                if self.phase == 2:
                    self.reported = completed = True
                    return True
                if self.phase == 1:
                    caret = self.control.GetInsertionPoint()
                    if self.previous_position is None and caret != 0:
                        raise AssertionError("Native Ctrl+Home did not reach the start of the source.")
                    if self.seek_target:
                        # wx GetRange uses actual native positions and returns
                        # the same exact text form as GetValue. This handles
                        # Windows CRLF/UTF-16 offsets and visual wrapping without
                        # guessing offsets or changing the native selection.
                        prefix = self.control.GetRange(0, caret)
                        if type(prefix) is not str or not self.source.startswith(prefix):
                            raise AssertionError("Native caret prefix differs from the original source.")
                        position = len(prefix)
                        if (position > self.target_index or
                                (self.previous_position is not None and position <= self.previous_position)):
                            raise AssertionError("Native Down did not advance toward the exact quotation.")
                        if position < self.target_index:
                            if self.line_steps >= 32:
                                raise AssertionError("Native excerpt navigation exceeded 32 lines.")
                            self.previous_position = position
                            self.line_steps += 1
                            keys = (wx.WXK_DOWN,)
                        else:
                            keys = (wx.WXK_INSERT, wx.WXK_DOWN)
                            self.phase += 1
                    else:
                        keys = (wx.WXK_INSERT, wx.WXK_DOWN)
                        self.phase += 1
                else:
                    keys = (wx.WXK_CONTROL, wx.WXK_HOME)
                    self.phase += 1
                self.pending = ([("key_down", key) for key in keys]
                                + [("key_up", key) for key in reversed(keys)])
            event, key = self.pending.pop(0)
            if event == "key_down":
                self.held.append(key)
            self._emit(event, key)
            if event == "key_up":
                self.held.remove(key)
            completed = True
            return False
        finally:
            if not completed:
                self.close(suppress_errors=True)


def exercise_reader(private, events, nvda, native, report):
    import wx
    from carr_library.application import LibraryApp
    from carr_library.reader.reading_desk import ReadingDesk
    from carr_library.reader.reading_state import ReadingState
    from carr_library.ui.desktop_app import DesktopFrame
    from carr_library.ui.reading_desk import ReadingActions, ReadingDialog

    require(wx.Platform == '__WXMSW__', 'A real Windows wx build is required.')
    gui = wx.App(False)
    loop = wx.GUIEventLoop()
    activation = wx.EventLoopActivator(loop)
    simulator = wx.UIActionSimulator()
    deadline = monotonic() + TIMEOUT
    failures, observations = [], []
    frame = reader = None
    own_pid = os.getpid()

    def healthy():
        require(nvda.poll() is None, 'The owned NVDA process stopped during the reader workflow.')
        require(monotonic() < deadline, 'Native NVDA reader acceptance exceeded its deadline.')

    def pump(predicate, seconds=10):
        end = min(deadline, monotonic() + seconds)
        while monotonic() < end:
            gui.Yield()
            healthy()
            if predicate():
                return True
            wx.MilliSleep(20)
        return False

    def checkpoint(label, after, text, name=None, native_text=None, read_action=None):
        found = None
        next_edge = 0
        def locate():
            nonlocal found, next_edge
            if read_action is not None:
                now = monotonic()
                if not read_action.reported and now < next_edge:
                    return False
                next_edge = now + .12
                if not read_action():
                    return False
            found = spoken(read_events(events), after, own_pid, text=text, name=name,
                           native_text=native_text)
            return found is not None
        completed = False
        try:
            # Native reading and observed speech share the existing ten-second
            # checkpoint, including when navigation leaves the control focused.
            require(pump(locate), 'NVDA did not queue the actual ' + label + ': ' + text)
            observations.append(dict(check=label, sequence=found['sequence'],
                                     focus=found['focus'], text=found['text']))
            report['checks'].append(label)
            completed = True
        finally:
            if read_action is not None:
                read_action.close(suppress_errors=not completed)

    def mark():
        rows = read_events(events)
        return rows[-1]['sequence'] if rows else 0

    def press(key, modifiers=wx.MOD_NONE):
        focus = wx.Window.FindFocus()
        owner = wx.GetTopLevelParent(focus) if focus is not None else None
        require(owner is not None and native.GetForegroundWindow() == owner.GetHandle()
                and window_pid(native, owner.GetHandle()) == own_pid,
                'The owned product window must hold foreground focus before any simulated key.')
        require(simulator.Char(key, modifiers), 'Windows refused the native keyboard event.')

    def at_page(ordinal):
        return not reader.busy and reader.controller.current is not None and \
            reader.controller.current.ordinal == ordinal

    # Preserve the UUID's full entropy with an injective alphabetic encoding.
    # NVDA legitimately inserts boundaries between digits and letters in hex.
    nonce = uuid4().hex.translate(str.maketrans('0123456789abcdef', 'abcdefghijklmnop'))
    first = 'First exact source ' + nonce
    second = 'Second exact source ' + nonce
    source = first + '. Україна.\f' + second + '. Slovenská citácia.'
    source_name = 'Повна сторінка або фрагмент тексту джерела'
    location_name = 'Поточне місце в джерелі та стан перевірки'
    previous_name = 'Попередня позиція джерела'
    # The native BUTTON provider exposes the visible caption with its default
    # shortcut; wx.GetName retains the separate stable command name.
    previous_native_name = 'Попередня позиція джерела (Ctrl+PageUp)'
    library = LibraryApp(private / 'library')
    workspace = library.create_workspace('Synthetic NVDA acceptance library')
    book = library.add_text(workspace, 'Synthetic screen reader source', source)
    source_path = library.assets.resolve(book['asset'])
    source_digest = sha256(source_path.read_bytes()).hexdigest()
    reading_state = ReadingState(library.root)
    try:
        before_main = mark()
        frame = DesktopFrame(library, ui_language='uk')
        gui.SetTopWindow(frame)
        frame.Show()
        frame.Raise()
        frame.choice.SetFocus()
        require(pump(lambda: frame.active is not None and frame.active[0] == workspace
                     and not frame.working), 'The actual desktop did not open its synthetic library.')
        checkpoint('Ukrainian main window announced by real NVDA', before_main, 'Резонанс')
        actions = ReadingActions(frame)
        scope = actions._scope()
        reader = ReadingDialog(frame, ReadingDesk(library, workspace, book['edition']),
                               reading_state, lambda: actions._guard(scope))
        before_reader = mark()

        def scenario():
            try:
                require(pump(lambda: at_page(1) and wx.Window.FindFocus() == reader.text),
                        'The real reader did not present its first exact source.')
                require(reader.dialog.IsModal() and not reader.text.IsEditable()
                        and reader.text.GetValue() == source.split('\f')[0],
                        'Reader must expose the actual immutable source in its real modal.')
                checkpoint('first source text announced', before_reader, first,
                           source_name, source.split('\f')[0])
                source_focus = [row for row in read_events(events) if row.get('kind') == 'focus'
                                and row.get('focus', {}).get('name') == source_name
                                and row.get('focus', {}).get('process_id') == own_pid]
                require(source_focus, 'NVDA did not receive a real source-control focus event.')
                report['checks'].append('real NVDA source-control focus provider')

                before = mark()
                press(wx.WXK_PAGEDOWN, wx.MOD_CONTROL)
                require(pump(lambda: at_page(2)), 'Actual Ctrl+PageDown did not navigate the source.')
                checkpoint('next exact source read after native navigation and reading command', before, second,
                           source_name, source.split('\f')[1],
                           NativeReadAll(wx, simulator, native.GetForegroundWindow,
                                         report.setdefault('keyboard_events', []), reader.text, second))

                before = mark()
                press(ord('L'), wx.MOD_CONTROL | wx.MOD_SHIFT)
                require(pump(lambda: not reader.busy and wx.Window.FindFocus() == reader.location),
                        'Actual Where am I shortcut did not focus the source location.')
                checkpoint('source location name announced after native shortcut', before,
                           location_name, location_name)
                location = reader.location.GetValue()
                require(any(row.get('kind') == 'focus' and row.get('sequence', 0) > before
                            and native_text_matches(row.get('focus', {}).get('text_info'), location)
                            for row in read_events(events)),
                        'NVDA location provider did not expose the real current source location.')
                report['checks'].append('exact current location exposed by NVDA provider')

                before = mark()
                press(wx.WXK_PAGEUP, wx.MOD_CONTROL)
                require(pump(lambda: at_page(1)), 'Actual Ctrl+PageUp did not restore the first source.')
                checkpoint('previous exact source read after native navigation and reading command', before, first,
                           source_name, source.split('\f')[0],
                           NativeReadAll(wx, simulator, native.GetForegroundWindow,
                                         report.setdefault('keyboard_events', []), reader.text, first))

                before = mark()
                press(wx.WXK_TAB)
                checkpoint('Tab reaches an announced native navigation button', before,
                           previous_name, previous_native_name)
                require(wx.Window.FindFocus() == reader.command_buttons['reader.previous'][0],
                        'Actual Tab did not focus the expected production navigation button.')
                before = mark()
                press(wx.WXK_TAB, wx.MOD_SHIFT)
                require(pump(lambda: wx.Window.FindFocus() == reader.text),
                        'Actual Shift+Tab did not return to exact source text.')
                checkpoint('Shift Tab returns to announced exact source', before, first,
                           source_name, source.split('\f')[0])
                press(wx.WXK_ESCAPE)
                report['checks'].append('actual Escape closes the production reader')
            except BaseException:
                failures.append(traceback.format_exc())
                reader.close()

        wx.CallLater(200, scenario)
        reader.show()
        require(not failures, '\n'.join(failures))
        require(reader.closed and frame.IsEnabled(), 'Reader Close did not release its native modal owner.')
        require(sha256(source_path.read_bytes()).hexdigest() == source_digest,
                'Keyboard reading changed authenticated source bytes.')
        require(reading_state.resume(workspace, book['edition']).index == 1,
                'Actual reader did not persist the last accepted source position.')
        report['checks'].extend(['original source bytes unchanged', 'actual page resume persisted'])
        report.update(observed_speech=observations, source_sha256=source_digest,
                      source_nonce=nonce, product_module_sha256=module_origins(report['mode']))
    finally:
        if reader is not None and not reader.closed:
            reader.close()
        if frame is not None:
            hwnd = frame.GetHandle()
            frame.Close()
            require(pump(lambda: not native.IsWindow(hwnd)), 'Actual desktop Close did not destroy its owned window.')
        del activation


def admit_owned_runtime(nvda_receipt, source_commit):
    require(sys.platform == 'win32' and os.environ.get('GITHUB_ACTIONS') == 'true'
            and os.environ.get('RUNNER_ENVIRONMENT') == 'github-hosted'
            and os.environ.get('RUNNER_OS') == 'Windows',
            'Actual NVDA acceptance is restricted to disposable GitHub-hosted Windows runners.')
    require(sys.flags.isolated and sys.dont_write_bytecode, 'Run acceptance with Python -I -B.')
    require(re.fullmatch(r'[0-9a-f]{40}', source_commit) is not None, 'Use an exact source commit.')
    actual = subprocess.check_output(['git', '--no-replace-objects', 'rev-parse', 'HEAD'],
                                     cwd=CHECKOUT, text=True, timeout=10).strip()
    require(actual == source_commit, 'The checkout differs from the admitted source commit.')
    receipt = json.loads(nvda_receipt.read_text(encoding='utf-8-sig'))
    validate_runtime_receipt(receipt)
    require(receipt.get('run_id') == os.environ.get('GITHUB_RUN_ID')
            and receipt.get('run_attempt') == os.environ.get('GITHUB_RUN_ATTEMPT'),
            'Prepare the official runtime in this exact disposable CI run and attempt.')
    executable = Path(receipt['executable']).resolve(strict=True)
    runner_temp = Path(os.environ['RUNNER_TEMP']).resolve(strict=True)
    require(executable.is_relative_to(runner_temp) and executable.name.lower() == 'nvda.exe'
            and sha256(executable.read_bytes()).hexdigest() == receipt['executable_sha256'],
            'The owned extracted NVDA executable changed or is outside RUNNER_TEMP.')
    if receipt['preparation'] == 'pinned_distribution_portable_copy':
        validate_distribution_files(receipt, executable, source_commit)
    validate_devcon_files(receipt, runner_temp, os.environ['ProgramFiles(x86)'])
    if receipt['audio_endpoint']['schema'] == 2:
        validate_vbcable_files(receipt['audio_endpoint'], runner_temp,
                              os.environ['ProgramFiles(x86)'], os.environ['SystemRoot'])
    return receipt, runner_temp, executable


def finish_owned_reader(nvda, native, events, report, report_directory, old_locations, primary=None,
                        sampler=None):
    """Retain the first failure while attempting every owned cleanup action."""
    from carr_library.audio.capture_process import stop_owned_process
    errors = []
    sampler_interrupt = None
    if sampler is not None:
        try:
            sampler.collect()
        except BaseException as error:
            errors.append(error)
            if isinstance(error, (KeyboardInterrupt, SystemExit)):
                sampler_interrupt = error
    if nvda is not None:
        try:
            endpoint = report.get('selected_render_endpoint')
            if endpoint is not None and report.get('nvda_shutdown') is None:
                report.setdefault('audio_session_diagnostics', {})['before_shutdown'] = (
                    observe_owned_audio(endpoint['endpoint_id'], nvda))
        except BaseException as error:
            errors.append(error)
        try:
            previous = report.get('nvda_shutdown')
            if previous is None:
                report['nvda_shutdown'] = {}
                shutdown_owned_nvda(nvda, native, report['nvda_shutdown'])
            else:
                # The final native route may have already retired its reader
                # while the accessibility server's dispatcher was still live.
                # An exited process alone never substitutes for that receipt.
                retirement = report.get('desktop_retirement', {})
                require(previous.get('status') == 'PASS'
                        and previous.get('owned_pid') == nvda.pid
                        and previous.get('forced_termination') is False
                        and previous.get('exit_code') == nvda.poll() == 0
                        and report.get('nvda_shutdown_dispatch') == 'native_main_loop'
                        and all(retirement.get(key) is True for key in (
                            'destroyed', 'progress_closed', 'progress_timer_stopped', 'main_loop_running'))
                        and retirement.get('exit_on_frame_delete') is False
                        and retirement.get('initiation') == 'production_close_handler'
                        and retirement.get('hwnd')
                        and not native.IsWindow(retirement['hwnd']),
                        'Prior owned NVDA shutdown lacks exact live-dispatch retirement evidence.')
            report['checks'].append('only the owned NVDA process shut down normally')
        except BaseException as error:
            errors.append(error)
        try:
            stop_owned_process(nvda)
        except BaseException as error:
            errors.append(error)
    try:
        if events.exists():
            shutil.copyfile(events, report_directory / 'nvda-events.ndjson')
    except BaseException as error:
        errors.append(error)
    finally:
        for key, value in old_locations.items():
            try:
                if value is None:
                    os.environ.pop(key, None)
                else:
                    os.environ[key] = value
            except BaseException as error:
                errors.append(error)
    if errors:
        report['cleanup_errors'] = [type(error).__name__ + ': ' + str(error) for error in errors]
        first = primary if primary is not None else errors[0]
        for error in errors:
            if error is not first:
                first.add_note('Owned reader cleanup also failed: ' + str(error))
        if sampler_interrupt is not None:
            if primary is not None:
                sampler_interrupt.add_note('The native scenario had already failed: ' + str(primary))
            raise sampler_interrupt
        if primary is None:
            raise first


def run(args, report):
    receipt, runner_temp, executable = admit_owned_runtime(args.nvda_receipt, args.source_commit)
    endpoint = selected_render_endpoint(receipt)
    output_device = endpoint['endpoint_id'] if endpoint is not None else None
    identity = application_identity(args.mode, require_uninstalled=args.require_uninstalled)
    if args.mode == 'source':
        sys.path[:0] = [str(CHECKOUT / 'src'), str(CHECKOUT)]
    importlib.import_module('bootstrap')
    from carr_library.audio.capture_process import start_owned_process
    native = native_functions()
    require_no_nvda(native)
    report['nvda_runtime'] = receipt
    report['selected_render_endpoint'] = endpoint
    report.update(identity)
    with TemporaryDirectory(prefix='resonance-nvda-reader-', dir=runner_temp) as temporary:
        private = Path(temporary)
        events = private / 'nvda-events.ndjson'
        profile, observer, environment = isolated_profile(private, events, output_device=output_device)
        profile_digest = sha256((profile / 'nvda.ini').read_bytes()).hexdigest()
        # All product preferences/cache locations also belong to this CI run.
        old_locations = {key: os.environ.get(key) for key in ('APPDATA', 'LOCALAPPDATA')}
        for key in old_locations:
            path = private / key.lower()
            path.mkdir()
            os.environ[key] = str(path)
            environment[key] = str(path)
        nvda = None
        sampler = None
        primary = None
        try:
            require_no_nvda(native)
            nvda = start_owned_process([str(executable), '--minimal', '--ease-of-access', '--no-sr-flag',
                '--config-path', str(profile), '--log-file', str(args.report.parent / 'nvda.log'),
                '--log-level', '20', '--lang', 'en'], env=environment,
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            deadline = monotonic() + 40
            ready = None
            while monotonic() < deadline and nvda.poll() is None:
                ready = next((row for row in read_events(events) if row.get('kind') == 'ready'), None)
                if ready is not None:
                    break
                sleep(.05)
            require(ready is not None, 'The actual isolated NVDA did not report startup; inspect nvda.log.')
            report['nvda_startup'] = ready
            validate_ready(ready, pid=nvda.pid, target_pid=os.getpid(), profile=profile,
                           observer=observer, output_device=output_device, ui_language='uk')
            report.setdefault('audio_session_diagnostics', {})['after_ready'] = (
                observe_owned_audio(output_device, nvda))
            report.update(nvda_pid=nvda.pid, product_pid=os.getpid(),
                          nvda_profile_sha256=profile_digest,
                          observer_sha256=sha256(observer.read_bytes()).hexdigest())
            report['checks'].append('owned official NVDA and actual eSpeak driver started in fresh profile')
            capture = create_render_capture(receipt, args.report.parent / 'synthetic-reader-output.wav')
            try:
                with capture:
                    record_capture_boundary(report, 'start')
                    try:
                        sampler = start_audio_sampler(nvda, output_device, private, args.report.parent, report)
                        exercise_reader(private, events, nvda, native, report)
                    finally:
                        record_capture_boundary(report, 'end')
            finally:
                report['loopback_render_audio'] = capture.evidence()
            require(capture.error is None and capture.packet_count >= 10
                    and capture.nonzero_packets >= 10 and capture.path.is_file(),
                    'The actual product/NVDA workflow did not produce bounded non-silent loopback PCM.')
            report['checks'].append('real non-silent loopback render PCM recorded during product reading')
        except BaseException as error:
            primary = error
            raise
        finally:
            finish_owned_reader(nvda, native, events, report, args.report.parent,
                                old_locations, primary, sampler=sampler)
        transcript = read_events(events, complete=True)
        require(transcript and transcript[-1].get('kind') == 'stopped',
                'The passive NVDA observer did not close its actual transcript.')
        require(output_device is None
                or transcript[-1].get('configured_output_device') == output_device,
                'The actual NVDA configuration changed the selected render endpoint.')
        validate_voice(transcript[-1], 'uk')
        report.update(status='PASS', automated_nvda='EXECUTED',
                      transcript_sha256=sha256(events.read_bytes()).hexdigest(),
                      transcript_records=len(transcript))


def main(argv=None):
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('--nvda-receipt', type=Path, required=True)
    parser.add_argument('--source-commit', required=True)
    parser.add_argument('--mode', choices=('source', 'installed'), required=True)
    parser.add_argument('--require-uninstalled', action='store_true',
                        help='Require source mode with no installed application distribution.')
    parser.add_argument('--report', type=Path, required=True)
    args = parser.parse_args(argv)
    args.report = args.report.resolve()
    args.report.parent.mkdir(parents=True, exist_ok=True)
    report = dict(status='FAIL', source_commit=args.source_commit, mode=args.mode, checks=[],
                  automated_nvda='NOT_RUN', manual_nvda='NOT_RUN', physical_keyboard='NOT_RUN',
                  physical_hearing='NOT_RUN', language_quality='NOT_RUN')
    try:
        run(args, report)
    except Exception:
        report['error'] = traceback.format_exc()
    args.report.write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    print(json.dumps(report, ensure_ascii=False), flush=True)
    return 0 if report['status'] == 'PASS' else 1


if __name__ == '__main__':
    raise SystemExit(main())
