"""Finite PE32+ byte fixtures; no PE image is loaded or executed."""
import copy
import hashlib
import json
import tempfile
from types import SimpleNamespace
from unittest.mock import patch
import zipfile
import importlib.util
from pathlib import Path
import struct
import unittest

SOURCE = Path(__file__).resolve().parents[2] / 'scripts/qualification/gemma4/inspect_native_pe.py'
SPEC = importlib.util.spec_from_file_location('_hymt_native_pe_data', SOURCE)
assert SPEC is not None and SPEC.loader is not None
pe = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(pe)

PE_OFFSET, OPTIONAL, SECTION = 0x80, 0x98, 0x188


def put(raw, offset, fmt, *values):
    struct.pack_into('<' + fmt, raw, offset, *values)


def at(rva):
    return rva - 0x1000 + 0x200


def fixture():
    raw = bytearray(0x2200)
    raw[:2] = b'MZ'
    put(raw, 0x3c, 'I', PE_OFFSET)
    raw[PE_OFFSET:PE_OFFSET + 4] = b'PE\0\0'
    put(raw, PE_OFFSET + 4, 'HHIIIHH', 0x8664, 1, 0, 0, 0, 240, 0x2022)
    put(raw, OPTIONAL, 'H', 0x20b)
    put(raw, OPTIONAL + 24, 'Q', 0x180000000)
    put(raw, OPTIONAL + 60, 'I', 0x200)
    put(raw, OPTIONAL + 108, 'I', 16)
    raw[SECTION:SECTION + 8] = b'.rdata\0\0'
    put(raw, SECTION + 8, 'IIII', 0x2000, 0x1000, 0x2000, 0x200)
    put(raw, OPTIONAL + 112 + 8, 'II', 0x1100, 40)
    put(raw, at(0x1100), 'IIIII', 0x1280, 0, 0, 0x1200, 0x1280)
    raw[at(0x1200):at(0x1200) + 17] = b'VCRUNTIME140.dll\0'
    put(raw, at(0x1280), 'QQQ', 0x1300, (1 << 63) | 7, 0)
    put(raw, at(0x1300), 'H', 0)
    raw[at(0x1302):at(0x1302) + 7] = b'memcpy\0'
    put(raw, OPTIONAL + 112 + 13 * 8, 'II', 0x1400, 64)
    put(raw, at(0x1400), 'IIIIIIII', 1, 0x1500, 0, 0x1580, 0x1580, 0, 0, 0)
    raw[at(0x1500):at(0x1500) + 13] = b'MSVCP140.dll\0'
    put(raw, at(0x1580), 'QQ', 0x1600, 0)
    raw[at(0x1600):at(0x1600) + 2] = b'\0\0'
    raw[at(0x1602):at(0x1602) + 8] = b'?locale\0'
    put(raw, OPTIONAL + 112, 'II', 0x1700, 0x200)
    put(raw, at(0x1700), 'IIHHIIIIIII', 0, 0, 0, 0, 0x17b0, 1, 2, 1,
        0x1740, 0x1750, 0x1760)
    put(raw, at(0x1740), 'II', 0x1a00, 0x17e0)
    put(raw, at(0x1750), 'I', 0x17c0)
    put(raw, at(0x1760), 'H', 0)
    raw[at(0x17b0):at(0x17b0) + 12] = b'fixture.dll\0'
    raw[at(0x17c0):at(0x17c0) + 4] = b'foo\0'
    raw[at(0x17e0):at(0x17e0) + 18] = b'KERNEL32.Sleep\0\0\0\0'
    return raw


class NativePEContracts(unittest.TestCase):
    def test_real_rva_mapping_named_ordinal_and_delay_imports(self):
        value = pe.PE(bytes(fixture())).report()
        self.assertEqual(value['imports'], [{
            'dll': 'VCRUNTIME140.dll', 'names': ['memcpy'], 'ordinals': [7]}])
        self.assertEqual(value['delay_imports'], [{
            'dll': 'MSVCP140.dll', 'names': ['?locale'], 'ordinals': []}])
        self.assertEqual(value['machine'], 0x8664)
        self.assertEqual(value['format'], 'PE32+')
        self.assertEqual(value['execution'], 'NOT_RUN')

    def test_export_names_ordinals_and_forwarders_are_preserved(self):
        value = pe.PE(bytes(fixture())).exports()
        self.assertEqual(value, [
            {'ordinal': 1, 'names': ['foo'], 'forwarder': None},
            {'ordinal': 2, 'names': [], 'forwarder': 'KERNEL32.Sleep'}])

    def test_images_without_any_directory_are_valid_data(self):
        raw = fixture()
        put(raw, OPTIONAL + 108, 'I', 0)
        value = pe.PE(bytes(raw)).report()
        self.assertEqual((value['imports'], value['delay_imports'], value['exports']), ([], [], []))

    def test_missing_lookup_table_uses_the_original_iat_only(self):
        raw = fixture()
        put(raw, at(0x1100), 'I', 0)
        self.assertEqual(pe.PE(bytes(raw)).imports()[0]['names'], ['memcpy'])

    def test_machine_magic_optional_header_and_section_bounds_refuse(self):
        cases = [(PE_OFFSET + 4, 'H', 0x14c), (OPTIONAL, 'H', 0x10b),
                 (PE_OFFSET + 20, 'H', 111), (OPTIONAL + 108, 'I', 17),
                 (OPTIONAL + 60, 'I', 0x100), (SECTION + 20, 'I', 0x2100),
                 (PE_OFFSET + 6, 'H', 97)]
        for offset, fmt, value in cases:
            raw = fixture()
            put(raw, offset, fmt, value)
            with self.subTest(offset=offset, value=value), self.assertRaises(ValueError):
                pe.PE(bytes(raw))
        raw = fixture()
        put(raw, 0x3c, 'I', len(raw))
        with self.assertRaises(ValueError):
            pe.PE(bytes(raw))

    def test_virtual_zero_fill_and_truncated_thunks_are_not_file_bytes(self):
        raw = fixture()
        put(raw, SECTION + 8, 'I', 0x3000)
        put(raw, at(0x1100), 'I', 0x3100)
        with self.assertRaises(ValueError):
            pe.PE(bytes(raw)).imports()
        raw = fixture()
        put(raw, at(0x1100), 'I', 0x2ff8)
        put(raw, at(0x2ff8), 'Q', (1 << 63) | 7)
        with self.assertRaises(ValueError):
            pe.PE(bytes(raw)).imports()

    def test_import_and_delay_descriptors_require_complete_null_terminators(self):
        for index, length in ((1, 20), (13, 32)):
            raw = fixture()
            put(raw, OPTIONAL + 112 + index * 8 + 4, 'I', length)
            with self.subTest(index=index), self.assertRaises(ValueError):
                pe.PE(bytes(raw)).imports(delayed=index == 13)
        raw = fixture()
        put(raw, at(0x1400), 'I', 0)
        with self.assertRaisesRegex(ValueError, 'RVA-based'):
            pe.PE(bytes(raw)).imports(delayed=True)

    def test_dll_paths_nonascii_and_unterminated_symbols_refuse(self):
        raw = fixture()
        raw[at(0x1200)] = ord('/')
        with self.assertRaises(ValueError):
            pe.PE(bytes(raw)).imports()
        raw = fixture()
        raw[at(0x1302)] = 255
        with self.assertRaises(ValueError):
            pe.PE(bytes(raw)).imports()
        raw = fixture()
        put(raw, at(0x1280), 'Q', 0x2ff8)
        raw[at(0x2ffa):] = b'x' * 6
        with self.assertRaises(ValueError):
            pe.PE(bytes(raw)).imports()

    def test_ordinal_high_bits_and_incomplete_directory_refuse(self):
        raw = fixture()
        put(raw, at(0x1288), 'Q', (1 << 63) | (1 << 17) | 7)
        with self.assertRaises(ValueError):
            pe.PE(bytes(raw)).imports()
        raw = fixture()
        put(raw, OPTIONAL + 112 + 8, 'II', 0x1100, 0)
        with self.assertRaises(ValueError):
            pe.PE(bytes(raw)).imports()

    def test_overlapping_sections_cannot_alias_an_import_rva(self):
        raw = fixture()
        put(raw, PE_OFFSET + 6, 'H', 2)
        raw[SECTION + 40:SECTION + 80] = raw[SECTION:SECTION + 40]
        with self.assertRaisesRegex(ValueError, 'Overlapping'):
            pe.PE(bytes(raw))

    def test_invalid_export_ordinal_and_out_of_bound_forwarder_refuse(self):
        raw = fixture()
        put(raw, at(0x1760), 'H', 2)
        with self.assertRaises(ValueError):
            pe.PE(bytes(raw)).exports()
        raw = fixture()
        put(raw, at(0x1744), 'I', 0x18ff)
        raw[at(0x18ff)] = ord('A')
        with self.assertRaises(ValueError):
            pe.PE(bytes(raw)).exports()
        raw = fixture()
        put(raw, at(0x1700) + 20, 'I', pe.MAX_SYMBOLS + 1)
        with self.assertRaises(ValueError):
            pe.PE(bytes(raw)).exports()

    def test_complete_dependency_union_keeps_casefold_and_both_import_kinds(self):
        image = pe.PE(bytes(fixture())).report()
        other = copy.deepcopy(image)
        other['imports'][0]['dll'] = 'vcruntime140.DLL'
        other['imports'][0]['names'] = ['memmove']
        result = pe.requirement_map({'a.exe': image, 'b.dll': other})
        self.assertEqual(result['vcruntime140.dll'], {
            'names': ['memcpy', 'memmove'], 'ordinals': [7],
            'importers': ['a.exe', 'b.dll'], 'kinds': ['imports']})
        self.assertEqual(result['msvcp140.dll']['kinds'], ['delay_imports'])


    def test_string_refusal_preserves_exact_empty_and_overbound_data_without_admission(self):
        for size in (0, 1100):
            raw = fixture()
            put(raw, at(0x1750), 'I', 0x1900)
            content = b'A' * size
            raw[at(0x1900):at(0x1900) + size + 1] = content + b'\0'
            with self.subTest(size=size), self.assertRaises(pe.PEStringError) as caught:
                pe.PE(bytes(raw)).string(0x1900)
            context = caught.exception.context
            self.assertEqual(context['maximum'], 1024)
            self.assertEqual(context['observed_terminator_distance'], size)
            self.assertEqual(context['observation_bytes'], size)
            self.assertEqual(context['observation_sha256'], hashlib.sha256(content).hexdigest())
            self.assertEqual(context['observed_ascii'].encode('ascii'), content)
            self.assertTrue(context['observation_complete'])

    def test_full_archive_partial_report_retains_imports_and_never_claims_complete(self):
        good, bad = bytes(fixture()), fixture()
        bad[at(0x17c0)] = 0
        bad = bytes(bad)
        files = {'good.dll': good, 'bad.dll': bad}
        inventory = {'files': {name: {'bytes': len(raw),
            'sha256': hashlib.sha256(raw).hexdigest()} for name, raw in files.items()}}
        expected = hashlib.sha256(pe.canonical(inventory)).hexdigest()
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / 'finite.zip'
            with zipfile.ZipFile(path, 'w') as archive:
                for name, raw in files.items():
                    archive.writestr(name, raw)
            helper = SimpleNamespace(inspect_native=lambda _: inventory)
            with patch.object(pe, 'EXPECTED_INVENTORY_SHA256', expected):
                report = pe.inspect_archive(path, helper)
        self.assertFalse(report['inspection_complete'])
        self.assertEqual(report['native_execution'], 'NOT_RUN')
        self.assertEqual(set(report['images']), {'good.dll', 'bad.dll'})
        self.assertIsNone(report['images']['bad.dll']['exports'])
        self.assertEqual(report['images']['bad.dll']['imports'], report['images']['good.dll']['imports'])
        self.assertEqual(len(report['bounded_string_refusals']), 1)
        refusal = report['bounded_string_refusals'][0]
        self.assertEqual((refusal['member'], refusal['part'], refusal['observed_terminator_distance']),
                         ('bad.dll', 'exports', 0))
        self.assertEqual(report['required_dlls']['vcruntime140.dll']['importers'],
                         ['bad.dll', 'good.dll'])


    def test_exact_four_observed_msvc_export_names_are_preserved(self):
        # Exact bounded original bytes from run47305132254; no PE image executes.
        observed = [
            [
                "llama-bench-impl.dll",
                "??$transform@V?$_Vector_iterator@V?$_Vector_val@U?$_Simple_types@V?$basic_string@DU?$char_traits@D@std@@V?$allocator@D@2@@std@@@std@@@std@@@std@@V12@V?$insert_iterator@V?$map@V?$basic_string@DU?$char_traits@D@std@@V?$allocator@D@2@@std@@V12@U?$less@V?$basic_string@DU?$char_traits@D@std@@V?$allocator@D@2@@std@@@2@V?$allocator@U?$pair@$$CBV?$basic_string@DU?$char_traits@D@std@@V?$allocator@D@2@@std@@V12@@std@@@2@@std@@@2@P6A?AU?$pair@V?$basic_string@DU?$char_traits@D@std@@V?$allocator@D@2@@std@@V12@@2@AEBV?$basic_string@DU?$char_traits@D@std@@V?$allocator@D@2@@2@0@Z@std@@YA?AV?$insert_iterator@V?$map@V?$basic_string@DU?$char_traits@D@std@@V?$allocator@D@2@@std@@V12@U?$less@V?$basic_string@DU?$char_traits@D@std@@V?$allocator@D@2@@std@@@2@V?$allocator@U?$pair@$$CBV?$basic_string@DU?$char_traits@D@std@@V?$allocator@D@2@@std@@V12@@std@@@2@@std@@@0@V?$_Vector_iterator@V?$_Vector_val@U?$_Simple_types@V?$basic_string@DU?$char_traits@D@std@@V?$allocator@D@2@@std@@@std@@@std@@@0@00V10@P6A?AU?$pair@V?$basic_string@DU?$char_traits@D@std@@V?$allocator@D@2@@std@@V12@@0@AEBV?$basic_string@DU?$char_traits@D@std@@V?$allocator@D@2@@0@2@Z@Z",
                "d0ea953bcfbc1081f22c44d5a3135362493ebab4549b2991b24d4c9ff71f5d2f"
            ],
            [
                "llama-common.dll",
                "??$?0V?$move_iterator@V?$_Vector_iterator@V?$_Vector_val@U?$_Simple_types@U?$pair@V?$basic_string@DU?$char_traits@D@std@@V?$allocator@D@2@@std@@V?$basic_json@Uordered_map@json_abi_v3_12_0@nlohmann@@Vvector@std@@V?$basic_string@DU?$char_traits@D@std@@V?$allocator@D@2@@5@_N_J_KNVallocator@5@Uadl_serializer@23@V?$vector@EV?$allocator@E@std@@@5@X@json_abi_v3_12_0@nlohmann@@@std@@@std@@@std@@@std@@@std@@@?$ordered_map@V?$basic_string@DU?$char_traits@D@std@@V?$allocator@D@2@@std@@V?$basic_json@Uordered_map@json_abi_v3_12_0@nlohmann@@Vvector@std@@V?$basic_string@DU?$char_traits@D@std@@V?$allocator@D@2@@5@_N_J_KNVallocator@5@Uadl_serializer@23@V?$vector@EV?$allocator@E@std@@@5@X@json_abi_v3_12_0@nlohmann@@U?$less@X@2@V?$allocator@U?$pair@$$CBV?$basic_string@DU?$char_traits@D@std@@V?$allocator@D@2@@std@@V?$basic_json@Uordered_map@json_abi_v3_12_0@nlohmann@@Vvector@std@@V?$basic_string@DU?$char_traits@D@std@@V?$allocator@D@2@@5@_N_J_KNVallocator@5@Uadl_serializer@23@V?$vector@EV?$allocator@E@std@@@5@X@json_abi_v3_12_0@nlohmann@@@std@@@2@@json_abi_v3_12_0@nlohmann@@QEAA@V?$move_iterator@V?$_Vector_iterator@V?$_Vector_val@U?$_Simple_types@U?$pair@V?$basic_string@DU?$char_traits@D@std@@V?$allocator@D@2@@std@@V?$basic_json@Uordered_map@json_abi_v3_12_0@nlohmann@@Vvector@std@@V?$basic_string@DU?$char_traits@D@std@@V?$allocator@D@2@@5@_N_J_KNVallocator@5@Uadl_serializer@23@V?$vector@EV?$allocator@E@std@@@5@X@json_abi_v3_12_0@nlohmann@@@std@@@std@@@std@@@std@@@std@@0AEBV?$allocator@U?$pair@$$CBV?$basic_string@DU?$char_traits@D@std@@V?$allocator@D@2@@std@@V?$basic_json@Uordered_map@json_abi_v3_12_0@nlohmann@@Vvector@std@@V?$basic_string@DU?$char_traits@D@std@@V?$allocator@D@2@@5@_N_J_KNVallocator@5@Uadl_serializer@23@V?$vector@EV?$allocator@E@std@@@5@X@json_abi_v3_12_0@nlohmann@@@std@@@4@@Z",
                "f6fc2d612717244b8d7f63f9f256a69c346e0530b196eddf1a38e50e66b99bca"
            ],
            [
                "llama-completion-impl.dll",
                "??$_Visit@V<lambda_1>@?0??_Destroy@?$_Variant_base@Ucommon_peg_epsilon_parser@@Ucommon_peg_start_parser@@Ucommon_peg_end_parser@@Ucommon_peg_literal_parser@@Ucommon_peg_token_parser@@Ucommon_peg_token_not_parser@@Ucommon_peg_sequence_parser@@Ucommon_peg_choice_parser@@Ucommon_peg_repetition_parser@@Ucommon_peg_and_parser@@Ucommon_peg_not_parser@@Ucommon_peg_any_parser@@Ucommon_peg_space_parser@@Ucommon_peg_chars_parser@@Ucommon_peg_string_parser@@Ucommon_peg_until_parser@@Ucommon_peg_schema_parser@@Ucommon_peg_rule_parser@@Ucommon_peg_ref_parser@@Ucommon_peg_atomic_parser@@Ucommon_peg_tag_parser@@Ucommon_peg_gbnf_parser@@@std@@QEAAXXZ@AEAV?$_Variant_storage_@$0A@Ucommon_peg_epsilon_parser@@Ucommon_peg_start_parser@@Ucommon_peg_end_parser@@Ucommon_peg_literal_parser@@Ucommon_peg_token_parser@@Ucommon_peg_token_not_parser@@Ucommon_peg_sequence_parser@@Ucommon_peg_choice_parser@@Ucommon_peg_repetition_parser@@Ucommon_peg_and_parser@@Ucommon_peg_not_parser@@Ucommon_peg_any_parser@@Ucommon_peg_space_parser@@Ucommon_peg_chars_parser@@Ucommon_peg_string_parser@@Ucommon_peg_until_parser@@Ucommon_peg_schema_parser@@Ucommon_peg_rule_parser@@Ucommon_peg_ref_parser@@Ucommon_peg_atomic_parser@@Ucommon_peg_tag_parser@@Ucommon_peg_gbnf_parser@@@4@@?$_Variant_raw_visit1@$02@std@@SAX_K$$QEAV<lambda_1>@?0??_Destroy@?$_Variant_base@Ucommon_peg_epsilon_parser@@Ucommon_peg_start_parser@@Ucommon_peg_end_parser@@Ucommon_peg_literal_parser@@Ucommon_peg_token_parser@@Ucommon_peg_token_not_parser@@Ucommon_peg_sequence_parser@@Ucommon_peg_choice_parser@@Ucommon_peg_repetition_parser@@Ucommon_peg_and_parser@@Ucommon_peg_not_parser@@Ucommon_peg_any_parser@@Ucommon_peg_space_parser@@Ucommon_peg_chars_parser@@Ucommon_peg_string_parser@@Ucommon_peg_until_parser@@Ucommon_peg_schema_parser@@Ucommon_peg_rule_parser@@Ucommon_peg_ref_parser@@Ucommon_peg_atomic_parser@@Ucommon_peg_tag_parser@@Ucommon_peg_gbnf_parser@@@1@QEAAXXZ@AEAV?$_Variant_storage_@$0A@Ucommon_peg_epsilon_parser@@Ucommon_peg_start_parser@@Ucommon_peg_end_parser@@Ucommon_peg_literal_parser@@Ucommon_peg_token_parser@@Ucommon_peg_token_not_parser@@Ucommon_peg_sequence_parser@@Ucommon_peg_choice_parser@@Ucommon_peg_repetition_parser@@Ucommon_peg_and_parser@@Ucommon_peg_not_parser@@Ucommon_peg_any_parser@@Ucommon_peg_space_parser@@Ucommon_peg_chars_parser@@Ucommon_peg_string_parser@@Ucommon_peg_until_parser@@Ucommon_peg_schema_parser@@Ucommon_peg_rule_parser@@Ucommon_peg_ref_parser@@Ucommon_peg_atomic_parser@@Ucommon_peg_tag_parser@@Ucommon_peg_gbnf_parser@@@1@@Z",
                "f6cbe49e6a28584edf67376b6d378fba175a679f5b122a7c1b82637fec57d385"
            ],
            [
                "llama-server-impl.dll",
                "??$_Eqrange@V?$basic_string@DU?$char_traits@D@std@@V?$allocator@D@2@@std@@@?$_Tree@V?$_Tmap_traits@V?$basic_string@DU?$char_traits@D@std@@V?$allocator@D@2@@std@@V?$map@V?$basic_string@DU?$char_traits@D@std@@V?$allocator@D@2@@std@@_KU?$less@V?$basic_string@DU?$char_traits@D@std@@V?$allocator@D@2@@std@@@2@V?$allocator@U?$pair@$$CBV?$basic_string@DU?$char_traits@D@std@@V?$allocator@D@2@@std@@_K@std@@@2@@2@U?$less@V?$basic_string@DU?$char_traits@D@std@@V?$allocator@D@2@@std@@@2@V?$allocator@U?$pair@$$CBV?$basic_string@DU?$char_traits@D@std@@V?$allocator@D@2@@std@@V?$map@V?$basic_string@DU?$char_traits@D@std@@V?$allocator@D@2@@std@@_KU?$less@V?$basic_string@DU?$char_traits@D@std@@V?$allocator@D@2@@std@@@2@V?$allocator@U?$pair@$$CBV?$basic_string@DU?$char_traits@D@std@@V?$allocator@D@2@@std@@_K@std@@@2@@2@@std@@@2@$0A@@std@@@std@@IEBA?AU?$pair@PEAU?$_Tree_node@U?$pair@$$CBV?$basic_string@DU?$char_traits@D@std@@V?$allocator@D@2@@std@@V?$map@V?$basic_string@DU?$char_traits@D@std@@V?$allocator@D@2@@std@@_KU?$less@V?$basic_string@DU?$char_traits@D@std@@V?$allocator@D@2@@std@@@2@V?$allocator@U?$pair@$$CBV?$basic_string@DU?$char_traits@D@std@@V?$allocator@D@2@@std@@_K@std@@@2@@2@@std@@PEAX@std@@PEAU12@@1@AEBV?$basic_string@DU?$char_traits@D@std@@V?$allocator@D@2@@1@@Z",
                "caa08c7500107cef75369dc1911671a72a21d266b78dd670bf169cb8c605fa88"
            ]
        ]
        for member, name, digest in observed:
            content = name.encode('ascii')
            self.assertEqual(hashlib.sha256(content).hexdigest(), digest)
            self.assertGreater(len(content), 1024)
            raw = fixture()
            put(raw, at(0x1750), 'I', 0x1900)
            raw[at(0x1900):at(0x1900) + len(content) + 1] = content + b'\0'
            with self.subTest(member=member):
                report = pe.PE(bytes(raw)).report()
            self.assertEqual(report['exports'][0],
                {'ordinal': 1, 'names': [name], 'forwarder': None})
            self.assertEqual(report['exports'][1],
                {'ordinal': 2, 'names': [], 'forwarder': 'KERNEL32.Sleep'})
            self.assertEqual(report['imports'][0]['names'], ['memcpy'])
            self.assertEqual(report['delay_imports'][0]['names'], ['?locale'])

    def test_export_name_bound_is_inclusive_and_one_byte_more_refuses(self):
        self.assertEqual(pe.MAX_EXPORT_NAME, 4096)
        for length in (4096, 4097):
            raw = fixture()
            put(raw, at(0x1750), 'I', 0x1900)
            content = b'A' * length
            raw[at(0x1900):at(0x1900) + length + 1] = content + b'\0'
            if length == 4096:
                self.assertEqual(pe.PE(bytes(raw)).exports()[0]['names'], ['A' * length])
            else:
                with self.assertRaises(pe.PEStringError) as caught:
                    pe.PE(bytes(raw)).exports()
                self.assertEqual(caught.exception.context['maximum'], 4096)
                self.assertEqual(caught.exception.context['observed_terminator_distance'], 4097)

    def test_default_import_and_forwarder_string_bounds_remain_1024(self):
        content = b'A' * 1025
        raw = fixture()
        raw[at(0x1900):at(0x1900) + len(content) + 1] = content + b'\0'
        put(raw, at(0x1280), 'Q', 0x18fe)
        for call in (lambda image: image.string(0x1900), lambda image: image.imports()):
            with self.assertRaises(pe.PEStringError) as caught:
                call(pe.PE(bytes(raw)))
            self.assertEqual(caught.exception.context['maximum'], 1024)
        raw = fixture()
        put(raw, OPTIONAL + 112, 'II', 0x1700, 0x1000)
        put(raw, at(0x1740), 'II', 0x2f00, 0x1a00)
        forwarder = b'KERNEL32.' + b'A' * (1025 - len(b'KERNEL32.'))
        raw[at(0x1a00):at(0x1a00) + len(forwarder) + 1] = forwarder + b'\0'
        with self.assertRaises(pe.PEStringError) as caught:
            pe.PE(bytes(raw)).exports()
        self.assertEqual(caught.exception.context['maximum'], 1024)

    def test_long_export_admission_still_refuses_nonascii_controls_and_unbacked_termination(self):
        for content in (b'', b'valid' + bytes([255]), b'valid\nname'):
            raw = fixture()
            put(raw, at(0x1750), 'I', 0x1900)
            raw[at(0x1900):at(0x1900) + len(content) + 1] = content + b'\0'
            with self.subTest(content=content), self.assertRaises(ValueError):
                pe.PE(bytes(raw)).exports()
        raw = fixture()
        put(raw, SECTION + 8, 'I', 0x3000)
        put(raw, at(0x1750), 'I', 0x2ff0)
        raw[at(0x2ff0):] = b'A' * 16
        with self.assertRaises(pe.PEStringError) as caught:
            pe.PE(bytes(raw)).exports()
        self.assertEqual(caught.exception.context['file_backed_remaining'], 16)
        self.assertFalse(caught.exception.context['observation_complete'])



if __name__ == '__main__':
    unittest.main()
