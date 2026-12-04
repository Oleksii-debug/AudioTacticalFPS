"""Exact dedicated TranslateGemma12B Q6 text translation protocol.

This separate recipe uses the immutable community GGUF's observed template and
token metadata. Every admitted source fragment is inserted verbatim and each
prepared request has one greedy completion. No output repair or replay occurs.
"""
from collections import namedtuple
import hashlib
import json
import math
from pathlib import Path
import re
import struct

ENGINE = 'translategemma-llama-cpu'
PROTOCOL = 'translategemma-12b-translation/1'
REVISION = 'translategemma-12b-q6_k-41d7c8a-translation-v1'
HOST, PORT, NATIVE_PORT = '127.0.0.1', 18091, 18092
CONTEXT_TOKENS, INPUT_TOKENS, OUTPUT_TOKENS = 4096, 2047, 2048
MAX_TEXT_CHARS, MAX_RESPONSE_BYTES = 1000, 2 * 1024 * 1024
MODEL = {
    'repository': 'mradermacher/translategemma-12b-it-GGUF',
    'revision': '41d7c8aa650b26791225ad9d0597e674e680da96',
    'file': 'translategemma-12b-it.Q6_K.gguf',
    'bytes': 9660827392,
    'sha256': 'c30995b3c145e6ef3b3a6fda63749186d83d9c8f16725ff1403c904b5e0ead8c',
}
NATIVE = {
    'archive': 'llama-b12774-bin-win-cpu-x64.zip',
    'archive_bytes': 25288075,
    'archive_sha256': '44b70b20f3374eec3d16a002beceefef33cc3565678caeb3eea5f6cacba61836',
    'commit': '171527522610996f5f0acf12334e185156ca8f44',
    'executable': 'native/llama-server.exe',
    'repository': 'ggml-org/llama.cpp',
    'tag': 'b12774',
}
# Complete exact template from actual metadata run47375315001, also byte-exact
# with the pinned native upstream template d571968f9770221512d29627697012202451983c.

CHAT_TEMPLATE = "{%- set languages = {\n    \"aa\": \"Afar\",\n    \"aa-DJ\": \"Afar\",\n    \"aa-ER\": \"Afar\",\n    \"ab\": \"Abkhazian\",\n    \"af\": \"Afrikaans\",\n    \"af-NA\": \"Afrikaans\",\n    \"ak\": \"Akan\",\n    \"am\": \"Amharic\",\n    \"an\": \"Aragonese\",\n    \"ar\": \"Arabic\",\n    \"ar-AE\": \"Arabic\",\n    \"ar-BH\": \"Arabic\",\n    \"ar-DJ\": \"Arabic\",\n    \"ar-DZ\": \"Arabic\",\n    \"ar-EG\": \"Arabic\",\n    \"ar-EH\": \"Arabic\",\n    \"ar-ER\": \"Arabic\",\n    \"ar-IL\": \"Arabic\",\n    \"ar-IQ\": \"Arabic\",\n    \"ar-JO\": \"Arabic\",\n    \"ar-KM\": \"Arabic\",\n    \"ar-KW\": \"Arabic\",\n    \"ar-LB\": \"Arabic\",\n    \"ar-LY\": \"Arabic\",\n    \"ar-MA\": \"Arabic\",\n    \"ar-MR\": \"Arabic\",\n    \"ar-OM\": \"Arabic\",\n    \"ar-PS\": \"Arabic\",\n    \"ar-QA\": \"Arabic\",\n    \"ar-SA\": \"Arabic\",\n    \"ar-SD\": \"Arabic\",\n    \"ar-SO\": \"Arabic\",\n    \"ar-SS\": \"Arabic\",\n    \"ar-SY\": \"Arabic\",\n    \"ar-TD\": \"Arabic\",\n    \"ar-TN\": \"Arabic\",\n    \"ar-YE\": \"Arabic\",\n    \"as\": \"Assamese\",\n    \"az\": \"Azerbaijani\",\n    \"az-Arab\": \"Azerbaijani\",\n    \"az-Arab-IQ\": \"Azerbaijani\",\n    \"az-Arab-TR\": \"Azerbaijani\",\n    \"az-Cyrl\": \"Azerbaijani\",\n    \"az-Latn\": \"Azerbaijani\",\n    \"ba\": \"Bashkir\",\n    \"be\": \"Belarusian\",\n    \"be-tarask\": \"Belarusian\",\n    \"bg\": \"Bulgarian\",\n    \"bg-BG\": \"Bulgarian\",\n    \"bm\": \"Bambara\",\n    \"bm-Nkoo\": \"Bambara\",\n    \"bn\": \"Bengali\",\n    \"bn-IN\": \"Bengali\",\n    \"bo\": \"Tibetan\",\n    \"bo-IN\": \"Tibetan\",\n    \"br\": \"Breton\",\n    \"bs\": \"Bosnian\",\n    \"bs-Cyrl\": \"Bosnian\",\n    \"bs-Latn\": \"Bosnian\",\n    \"ca\": \"Catalan\",\n    \"ca-AD\": \"Catalan\",\n    \"ca-ES\": \"Catalan\",\n    \"ca-FR\": \"Catalan\",\n    \"ca-IT\": \"Catalan\",\n    \"ce\": \"Chechen\",\n    \"co\": \"Corsican\",\n    \"cs\": \"Czech\",\n    \"cs-CZ\": \"Czech\",\n    \"cv\": \"Chuvash\",\n    \"cy\": \"Welsh\",\n    \"da\": \"Danish\",\n    \"da-DK\": \"Danish\",\n    \"da-GL\": \"Danish\",\n    \"de\": \"German\",\n    \"de-AT\": \"German\",\n    \"de-BE\": \"German\",\n    \"de-CH\": \"German\",\n    \"de-DE\": \"German\",\n    \"de-IT\": \"German\",\n    \"de-LI\": \"German\",\n    \"de-LU\": \"German\",\n    \"dv\": \"Divehi\",\n    \"dz\": \"Dzongkha\",\n    \"ee\": \"Ewe\",\n    \"ee-TG\": \"Ewe\",\n    \"el\": \"Greek\",\n    \"el-CY\": \"Greek\",\n    \"el-GR\": \"Greek\",\n    \"el-polyton\": \"Greek\",\n    \"en\": \"English\",\n    \"en-AE\": \"English\",\n    \"en-AG\": \"English\",\n    \"en-AI\": \"English\",\n    \"en-AS\": \"English\",\n    \"en-AT\": \"English\",\n    \"en-AU\": \"English\",\n    \"en-BB\": \"English\",\n    \"en-BE\": \"English\",\n    \"en-BI\": \"English\",\n    \"en-BM\": \"English\",\n    \"en-BS\": \"English\",\n    \"en-BW\": \"English\",\n    \"en-BZ\": \"English\",\n    \"en-CA\": \"English\",\n    \"en-CC\": \"English\",\n    \"en-CH\": \"English\",\n    \"en-CK\": \"English\",\n    \"en-CM\": \"English\",\n    \"en-CX\": \"English\",\n    \"en-CY\": \"English\",\n    \"en-CZ\": \"English\",\n    \"en-DE\": \"English\",\n    \"en-DG\": \"English\",\n    \"en-DK\": \"English\",\n    \"en-DM\": \"English\",\n    \"en-ER\": \"English\",\n    \"en-ES\": \"English\",\n    \"en-FI\": \"English\",\n    \"en-FJ\": \"English\",\n    \"en-FK\": \"English\",\n    \"en-FM\": \"English\",\n    \"en-FR\": \"English\",\n    \"en-GB\": \"English\",\n    \"en-GD\": \"English\",\n    \"en-GG\": \"English\",\n    \"en-GH\": \"English\",\n    \"en-GI\": \"English\",\n    \"en-GM\": \"English\",\n    \"en-GS\": \"English\",\n    \"en-GU\": \"English\",\n    \"en-GY\": \"English\",\n    \"en-HK\": \"English\",\n    \"en-HU\": \"English\",\n    \"en-ID\": \"English\",\n    \"en-IE\": \"English\",\n    \"en-IL\": \"English\",\n    \"en-IM\": \"English\",\n    \"en-IN\": \"English\",\n    \"en-IO\": \"English\",\n    \"en-IT\": \"English\",\n    \"en-JE\": \"English\",\n    \"en-JM\": \"English\",\n    \"en-KE\": \"English\",\n    \"en-KI\": \"English\",\n    \"en-KN\": \"English\",\n    \"en-KY\": \"English\",\n    \"en-LC\": \"English\",\n    \"en-LR\": \"English\",\n    \"en-LS\": \"English\",\n    \"en-MG\": \"English\",\n    \"en-MH\": \"English\",\n    \"en-MO\": \"English\",\n    \"en-MP\": \"English\",\n    \"en-MS\": \"English\",\n    \"en-MT\": \"English\",\n    \"en-MU\": \"English\",\n    \"en-MV\": \"English\",\n    \"en-MW\": \"English\",\n    \"en-MY\": \"English\",\n    \"en-NA\": \"English\",\n    \"en-NF\": \"English\",\n    \"en-NG\": \"English\",\n    \"en-NL\": \"English\",\n    \"en-NO\": \"English\",\n    \"en-NR\": \"English\",\n    \"en-NU\": \"English\",\n    \"en-NZ\": \"English\",\n    \"en-PG\": \"English\",\n    \"en-PH\": \"English\",\n    \"en-PK\": \"English\",\n    \"en-PL\": \"English\",\n    \"en-PN\": \"English\",\n    \"en-PR\": \"English\",\n    \"en-PT\": \"English\",\n    \"en-PW\": \"English\",\n    \"en-RO\": \"English\",\n    \"en-RW\": \"English\",\n    \"en-SB\": \"English\",\n    \"en-SC\": \"English\",\n    \"en-SD\": \"English\",\n    \"en-SE\": \"English\",\n    \"en-SG\": \"English\",\n    \"en-SH\": \"English\",\n    \"en-SI\": \"English\",\n    \"en-SK\": \"English\",\n    \"en-SL\": \"English\",\n    \"en-SS\": \"English\",\n    \"en-SX\": \"English\",\n    \"en-SZ\": \"English\",\n    \"en-TC\": \"English\",\n    \"en-TK\": \"English\",\n    \"en-TO\": \"English\",\n    \"en-TT\": \"English\",\n    \"en-TV\": \"English\",\n    \"en-TZ\": \"English\",\n    \"en-UG\": \"English\",\n    \"en-UM\": \"English\",\n    \"en-VC\": \"English\",\n    \"en-VG\": \"English\",\n    \"en-VI\": \"English\",\n    \"en-VU\": \"English\",\n    \"en-WS\": \"English\",\n    \"en-ZA\": \"English\",\n    \"en-ZM\": \"English\",\n    \"en-ZW\": \"English\",\n    \"eo\": \"Esperanto\",\n    \"es\": \"Spanish\",\n    \"es-AR\": \"Spanish\",\n    \"es-BO\": \"Spanish\",\n    \"es-BR\": \"Spanish\",\n    \"es-BZ\": \"Spanish\",\n    \"es-CL\": \"Spanish\",\n    \"es-CO\": \"Spanish\",\n    \"es-CR\": \"Spanish\",\n    \"es-CU\": \"Spanish\",\n    \"es-DO\": \"Spanish\",\n    \"es-EA\": \"Spanish\",\n    \"es-EC\": \"Spanish\",\n    \"es-ES\": \"Spanish\",\n    \"es-GQ\": \"Spanish\",\n    \"es-GT\": \"Spanish\",\n    \"es-HN\": \"Spanish\",\n    \"es-IC\": \"Spanish\",\n    \"es-MX\": \"Spanish\",\n    \"es-NI\": \"Spanish\",\n    \"es-PA\": \"Spanish\",\n    \"es-PE\": \"Spanish\",\n    \"es-PH\": \"Spanish\",\n    \"es-PR\": \"Spanish\",\n    \"es-PY\": \"Spanish\",\n    \"es-SV\": \"Spanish\",\n    \"es-US\": \"Spanish\",\n    \"es-UY\": \"Spanish\",\n    \"es-VE\": \"Spanish\",\n    \"et\": \"Estonian\",\n    \"et-EE\": \"Estonian\",\n    \"eu\": \"Basque\",\n    \"fa\": \"Persian\",\n    \"fa-AF\": \"Persian\",\n    \"fa-IR\": \"Persian\",\n    \"ff\": \"Fulah\",\n    \"ff-Adlm\": \"Fulah\",\n    \"ff-Adlm-BF\": \"Fulah\",\n    \"ff-Adlm-CM\": \"Fulah\",\n    \"ff-Adlm-GH\": \"Fulah\",\n    \"ff-Adlm-GM\": \"Fulah\",\n    \"ff-Adlm-GW\": \"Fulah\",\n    \"ff-Adlm-LR\": \"Fulah\",\n    \"ff-Adlm-MR\": \"Fulah\",\n    \"ff-Adlm-NE\": \"Fulah\",\n    \"ff-Adlm-NG\": \"Fulah\",\n    \"ff-Adlm-SL\": \"Fulah\",\n    \"ff-Adlm-SN\": \"Fulah\",\n    \"ff-Latn\": \"Fulah\",\n    \"ff-Latn-BF\": \"Fulah\",\n    \"ff-Latn-CM\": \"Fulah\",\n    \"ff-Latn-GH\": \"Fulah\",\n    \"ff-Latn-GM\": \"Fulah\",\n    \"ff-Latn-GN\": \"Fulah\",\n    \"ff-Latn-GW\": \"Fulah\",\n    \"ff-Latn-LR\": \"Fulah\",\n    \"ff-Latn-MR\": \"Fulah\",\n    \"ff-Latn-NE\": \"Fulah\",\n    \"ff-Latn-NG\": \"Fulah\",\n    \"ff-Latn-SL\": \"Fulah\",\n    \"fi\": \"Finnish\",\n    \"fi-FI\": \"Finnish\",\n    \"fil-PH\": \"Filipino\",\n    \"fo\": \"Faroese\",\n    \"fo-DK\": \"Faroese\",\n    \"fr\": \"French\",\n    \"fr-BE\": \"French\",\n    \"fr-BF\": \"French\",\n    \"fr-BI\": \"French\",\n    \"fr-BJ\": \"French\",\n    \"fr-BL\": \"French\",\n    \"fr-CA\": \"French\",\n    \"fr-CD\": \"French\",\n    \"fr-CF\": \"French\",\n    \"fr-CG\": \"French\",\n    \"fr-CH\": \"French\",\n    \"fr-CI\": \"French\",\n    \"fr-CM\": \"French\",\n    \"fr-DJ\": \"French\",\n    \"fr-DZ\": \"French\",\n    \"fr-FR\": \"French\",\n    \"fr-GA\": \"French\",\n    \"fr-GF\": \"French\",\n    \"fr-GN\": \"French\",\n    \"fr-GP\": \"French\",\n    \"fr-GQ\": \"French\",\n    \"fr-HT\": \"French\",\n    \"fr-KM\": \"French\",\n    \"fr-LU\": \"French\",\n    \"fr-MA\": \"French\",\n    \"fr-MC\": \"French\",\n    \"fr-MF\": \"French\",\n    \"fr-MG\": \"French\",\n    \"fr-ML\": \"French\",\n    \"fr-MQ\": \"French\",\n    \"fr-MR\": \"French\",\n    \"fr-MU\": \"French\",\n    \"fr-NC\": \"French\",\n    \"fr-NE\": \"French\",\n    \"fr-PF\": \"French\",\n    \"fr-PM\": \"French\",\n    \"fr-RE\": \"French\",\n    \"fr-RW\": \"French\",\n    \"fr-SC\": \"French\",\n    \"fr-SN\": \"French\",\n    \"fr-SY\": \"French\",\n    \"fr-TD\": \"French\",\n    \"fr-TG\": \"French\",\n    \"fr-TN\": \"French\",\n    \"fr-VU\": \"French\",\n    \"fr-WF\": \"French\",\n    \"fr-YT\": \"French\",\n    \"fy\": \"Western Frisian\",\n    \"ga\": \"Irish\",\n    \"ga-GB\": \"Irish\",\n    \"gd\": \"Scottish Gaelic\",\n    \"gl\": \"Galician\",\n    \"gn\": \"Guarani\",\n    \"gu\": \"Gujarati\",\n    \"gu-IN\": \"Gujarati\",\n    \"gv\": \"Manx\",\n    \"ha\": \"Hausa\",\n    \"ha-Arab\": \"Hausa\",\n    \"ha-Arab-SD\": \"Hausa\",\n    \"ha-GH\": \"Hausa\",\n    \"ha-NE\": \"Hausa\",\n    \"he\": \"Hebrew\",\n    \"he-IL\": \"Hebrew\",\n    \"hi\": \"Hindi\",\n    \"hi-IN\": \"Hindi\",\n    \"hi-Latn\": \"Hindi\",\n    \"hr\": \"Croatian\",\n    \"hr-BA\": \"Croatian\",\n    \"hr-HR\": \"Croatian\",\n    \"ht\": \"Haitian\",\n    \"hu\": \"Hungarian\",\n    \"hu-HU\": \"Hungarian\",\n    \"hy\": \"Armenian\",\n    \"ia\": \"Interlingua\",\n    \"id\": \"Indonesian\",\n    \"id-ID\": \"Indonesian\",\n    \"ie\": \"Interlingue\",\n    \"ig\": \"Igbo\",\n    \"ii\": \"Sichuan Yi\",\n    \"ik\": \"Inupiaq\",\n    \"io\": \"Ido\",\n    \"is\": \"Icelandic\",\n    \"it\": \"Italian\",\n    \"it-CH\": \"Italian\",\n    \"it-IT\": \"Italian\",\n    \"it-SM\": \"Italian\",\n    \"it-VA\": \"Italian\",\n    \"iu\": \"Inuktitut\",\n    \"iu-Latn\": \"Inuktitut\",\n    \"ja\": \"Japanese\",\n    \"ja-JP\": \"Japanese\",\n    \"jv\": \"Javanese\",\n    \"ka\": \"Georgian\",\n    \"ki\": \"Kikuyu\",\n    \"kk\": \"Kazakh\",\n    \"kk-Arab\": \"Kazakh\",\n    \"kk-Cyrl\": \"Kazakh\",\n    \"kk-KZ\": \"Kazakh\",\n    \"kl\": \"Kalaallisut\",\n    \"km\": \"Central Khmer\",\n    \"kn\": \"Kannada\",\n    \"kn-IN\": \"Kannada\",\n    \"ko\": \"Korean\",\n    \"ko-CN\": \"Korean\",\n    \"ko-KP\": \"Korean\",\n    \"ko-KR\": \"Korean\",\n    \"ks\": \"Kashmiri\",\n    \"ks-Arab\": \"Kashmiri\",\n    \"ks-Deva\": \"Kashmiri\",\n    \"ku\": \"Kurdish\",\n    \"kw\": \"Cornish\",\n    \"ky\": \"Kyrgyz\",\n    \"la\": \"Latin\",\n    \"lb\": \"Luxembourgish\",\n    \"lg\": \"Ganda\",\n    \"ln\": \"Lingala\",\n    \"ln-AO\": \"Lingala\",\n    \"ln-CF\": \"Lingala\",\n    \"ln-CG\": \"Lingala\",\n    \"lo\": \"Lao\",\n    \"lt\": \"Lithuanian\",\n    \"lt-LT\": \"Lithuanian\",\n    \"lu\": \"Luba-Katanga\",\n    \"lv\": \"Latvian\",\n    \"lv-LV\": \"Latvian\",\n    \"mg\": \"Malagasy\",\n    \"mi\": \"Maori\",\n    \"mk\": \"Macedonian\",\n    \"ml\": \"Malayalam\",\n    \"ml-IN\": \"Malayalam\",\n    \"mn\": \"Mongolian\",\n    \"mn-Mong\": \"Mongolian\",\n    \"mn-Mong-MN\": \"Mongolian\",\n    \"mr\": \"Marathi\",\n    \"mr-IN\": \"Marathi\",\n    \"ms\": \"Malay\",\n    \"ms-Arab\": \"Malay\",\n    \"ms-Arab-BN\": \"Malay\",\n    \"ms-BN\": \"Malay\",\n    \"ms-ID\": \"Malay\",\n    \"ms-SG\": \"Malay\",\n    \"mt\": \"Maltese\",\n    \"my\": \"Burmese\",\n    \"nb\": \"Norwegian Bokmål\",\n    \"nb-SJ\": \"Norwegian Bokmål\",\n    \"nd\": \"North Ndebele\",\n    \"ne\": \"Nepali\",\n    \"ne-IN\": \"Nepali\",\n    \"nl\": \"Dutch\",\n    \"nl-AW\": \"Dutch\",\n    \"nl-BE\": \"Dutch\",\n    \"nl-BQ\": \"Dutch\",\n    \"nl-CW\": \"Dutch\",\n    \"nl-NL\": \"Dutch\",\n    \"nl-SR\": \"Dutch\",\n    \"nl-SX\": \"Dutch\",\n    \"nn\": \"Norwegian Nynorsk\",\n    \"no\": \"Norwegian\",\n    \"no-NO\": \"Norwegian\",\n    \"nr\": \"South Ndebele\",\n    \"nv\": \"Navajo\",\n    \"ny\": \"Chichewa\",\n    \"oc\": \"Occitan\",\n    \"oc-ES\": \"Occitan\",\n    \"om\": \"Oromo\",\n    \"om-KE\": \"Oromo\",\n    \"or\": \"Oriya\",\n    \"os\": \"Ossetian\",\n    \"os-RU\": \"Ossetian\",\n    \"pa\": \"Punjabi\",\n    \"pa-IN\": \"Punjabi\",\n    \"pa-Arab\": \"Punjabi\",\n    \"pa-Guru\": \"Punjabi\",\n    \"pl\": \"Polish\",\n    \"pl-PL\": \"Polish\",\n    \"ps\": \"Pashto\",\n    \"ps-PK\": \"Pashto\",\n    \"pt\": \"Portuguese\",\n    \"pt-AO\": \"Portuguese\",\n    \"pt-BR\": \"Portuguese\",\n    \"pt-CH\": \"Portuguese\",\n    \"pt-CV\": \"Portuguese\",\n    \"pt-GQ\": \"Portuguese\",\n    \"pt-GW\": \"Portuguese\",\n    \"pt-LU\": \"Portuguese\",\n    \"pt-MO\": \"Portuguese\",\n    \"pt-MZ\": \"Portuguese\",\n    \"pt-PT\": \"Portuguese\",\n    \"pt-ST\": \"Portuguese\",\n    \"pt-TL\": \"Portuguese\",\n    \"qu\": \"Quechua\",\n    \"qu-BO\": \"Quechua\",\n    \"qu-EC\": \"Quechua\",\n    \"rm\": \"Romansh\",\n    \"rn\": \"Rundi\",\n    \"ro\": \"Romanian\",\n    \"ro-MD\": \"Romanian\",\n    \"ro-RO\": \"Romanian\",\n    \"ru\": \"Russian\",\n    \"ru-BY\": \"Russian\",\n    \"ru-KG\": \"Russian\",\n    \"ru-KZ\": \"Russian\",\n    \"ru-MD\": \"Russian\",\n    \"ru-RU\": \"Russian\",\n    \"ru-UA\": \"Russian\",\n    \"rw\": \"Kinyarwanda\",\n    \"sa\": \"Sanskrit\",\n    \"sc\": \"Sardinian\",\n    \"sd\": \"Sindhi\",\n    \"sd-Arab\": \"Sindhi\",\n    \"sd-Deva\": \"Sindhi\",\n    \"se\": \"Northern Sami\",\n    \"se-FI\": \"Northern Sami\",\n    \"se-SE\": \"Northern Sami\",\n    \"sg\": \"Sango\",\n    \"si\": \"Sinhala\",\n    \"sk\": \"Slovak\",\n    \"sk-SK\": \"Slovak\",\n    \"sl\": \"Slovenian\",\n    \"sl-SI\": \"Slovenian\",\n    \"sn\": \"Shona\",\n    \"so\": \"Somali\",\n    \"so-DJ\": \"Somali\",\n    \"so-ET\": \"Somali\",\n    \"so-KE\": \"Somali\",\n    \"sq\": \"Albanian\",\n    \"sq-MK\": \"Albanian\",\n    \"sq-XK\": \"Albanian\",\n    \"sr\": \"Serbian\",\n    \"sr-RS\": \"Serbian\",\n    \"sr-Cyrl\": \"Serbian\",\n    \"sr-Cyrl-BA\": \"Serbian\",\n    \"sr-Cyrl-ME\": \"Serbian\",\n    \"sr-Cyrl-XK\": \"Serbian\",\n    \"sr-Latn\": \"Serbian\",\n    \"sr-Latn-BA\": \"Serbian\",\n    \"sr-Latn-ME\": \"Serbian\",\n    \"sr-Latn-XK\": \"Serbian\",\n    \"ss\": \"Swati\",\n    \"ss-SZ\": \"Swati\",\n    \"st\": \"Southern Sotho\",\n    \"st-LS\": \"Southern Sotho\",\n    \"su\": \"Sundanese\",\n    \"su-Latn\": \"Sundanese\",\n    \"sv\": \"Swedish\",\n    \"sv-AX\": \"Swedish\",\n    \"sv-FI\": \"Swedish\",\n    \"sv-SE\": \"Swedish\",\n    \"sw\": \"Swahili\",\n    \"sw-CD\": \"Swahili\",\n    \"sw-KE\": \"Swahili\",\n    \"sw-TZ\": \"Swahili\",\n    \"sw-UG\": \"Swahili\",\n    \"ta\": \"Tamil\",\n    \"ta-IN\": \"Tamil\",\n    \"ta-LK\": \"Tamil\",\n    \"ta-MY\": \"Tamil\",\n    \"ta-SG\": \"Tamil\",\n    \"te\": \"Telugu\",\n    \"te-IN\": \"Telugu\",\n    \"tg\": \"Tajik\",\n    \"th\": \"Thai\",\n    \"th-TH\": \"Thai\",\n    \"ti\": \"Tigrinya\",\n    \"ti-ER\": \"Tigrinya\",\n    \"tk\": \"Turkmen\",\n    \"tl\": \"Tagalog\",\n    \"tn\": \"Tswana\",\n    \"tn-BW\": \"Tswana\",\n    \"to\": \"Tonga\",\n    \"tr\": \"Turkish\",\n    \"tr-CY\": \"Turkish\",\n    \"tr-TR\": \"Turkish\",\n    \"ts\": \"Tsonga\",\n    \"tt\": \"Tatar\",\n    \"ug\": \"Uyghur\",\n    \"uk\": \"Ukrainian\",\n    \"uk-UA\": \"Ukrainian\",\n    \"ur\": \"Urdu\",\n    \"ur-IN\": \"Urdu\",\n    \"ur-PK\": \"Urdu\",\n    \"uz\": \"Uzbek\",\n    \"uz-Arab\": \"Uzbek\",\n    \"uz-Cyrl\": \"Uzbek\",\n    \"uz-Latn\": \"Uzbek\",\n    \"ve\": \"Venda\",\n    \"vi\": \"Vietnamese\",\n    \"vi-VN\": \"Vietnamese\",\n    \"vo\": \"Volapük\",\n    \"wa\": \"Walloon\",\n    \"wo\": \"Wolof\",\n    \"xh\": \"Xhosa\",\n    \"yi\": \"Yiddish\",\n    \"yo\": \"Yoruba\",\n    \"yo-BJ\": \"Yoruba\",\n    \"za\": \"Zhuang\",\n    \"zh\": \"Chinese\",\n    \"zh-CH\": \"Chinese\",\n    \"zh-TW\": \"Chinese\",\n    \"zh-Hans\": \"Chinese\",\n    \"zh-Hans-HK\": \"Chinese\",\n    \"zh-Hans-MO\": \"Chinese\",\n    \"zh-Hans-MY\": \"Chinese\",\n    \"zh-Hans-SG\": \"Chinese\",\n    \"zh-Hant\": \"Chinese\",\n    \"zh-Hant-HK\": \"Chinese\",\n    \"zh-Hant-MO\": \"Chinese\",\n    \"zh-Hant-MY\": \"Chinese\",\n    \"zh-Latn\": \"Chinese\",\n    \"zu\": \"Zulu\",\n    \"zu-ZA\": \"Zulu\",\n}\n-%}\n{{ bos_token }}\n{%- if (messages[0]['role'] != 'user') -%}\n    {{ raise_exception(\"Conversations must start with a user prompt.\") }}\n{%- endif -%}\n{%- for message in messages -%}\n    {%- if (message['role'] == 'user') != (loop.index0 % 2 == 0) -%}\n        {{ raise_exception(\"Conversation roles must alternate user/assistant/user/assistant/...\") }}\n    {%- endif -%}\n    {%- if (message['role'] == 'assistant') -%}\n        {%- if message['content'] is none or message['content'] is not string -%}\n            {{ raise_exception(\"Assistant role must provide content as a string\") }}\n        {%- endif -%}\n        {{ '<start_of_turn>model\\n'}}\n        {{ message[\"content\"] | trim }}\n    {%- elif (message['role'] == 'user') -%}\n        {%- if message['content'] is none or message['content'] is not iterable or message['content'] | length != 1 -%}\n            {{ raise_exception(\n                \"User role must provide `content` as an iterable with exactly one item. That item must be a \" +\n                \"`mapping(type:'text' | 'image', source_lang_code:string, target_lang_code:string, \" +\n                \"text:string | none, image:string | none)`.\"\n            ) }}\n        {%- endif -%}\n        {%- set content = message[\"content\"][0] -%}\n        {%- set source_lang_code = content[\"source_lang_code\"] | replace(\"_\", \"-\")  -%}\n        {%- set source_lang = languages[source_lang_code] -%}\n        {%- set target_lang_code = content[\"target_lang_code\"] | replace(\"_\", \"-\") -%}\n        {%- set target_lang = languages[target_lang_code] -%}\n        {{ '<start_of_turn>user\\nYou are a professional ' + source_lang + ' (' + source_lang_code + ') to ' +\n           target_lang + ' (' + target_lang_code + ') translator. Your goal is to accurately convey the meaning and '\n           'nuances of the original ' + source_lang + ' text while adhering to ' + target_lang + ' grammar, '\n           'vocabulary, and cultural sensitivities.\\n'\n        }}\n        {%- if content[\"type\"] == 'text' -%}\n            {{\n                'Produce only the ' + target_lang + ' translation, without any additional explanations or ' +\n                'commentary. Please translate the following ' + source_lang + ' text into ' + target_lang + ':\\n\\n\\n' +\n                content[\"text\"] | trim\n            }}\n        {%- elif content[\"type\"] == 'image' -%}\n            {{\n                'Please translate the ' + source_lang + ' text in the provided image into ' + target_lang + '. ' +\n                'Produce only the ' + target_lang + ' translation, without any additional explanations, ' +\n                'alternatives or commentary. Focus only on the text, do not output where the text is located, ' +\n                'surrounding objects or any other explanation about the picture. Ignore symbols, pictogram, and ' +\n                'arrows!\\n\\n\\n<start_of_image>'\n            }}\n        {%- else -%}\n            {{ raise_exception(\"User role `content` can contain either `text` or `image` data.\") }}\n        {%- endif -%}\n    {%- else -%}\n        {{ raise_exception(\"Conversations must only contain user or assistant roles.\") }}\n    {%- endif -%}\n    {{ '<end_of_turn>\\n' }}\n{%- endfor -%}\n{%- if add_generation_prompt -%}\n    {{'<start_of_turn>model\\n'}}\n{%- endif -%}\n"
# Exact pinned Jinja lexer strips one terminal newline. Source contains no CR.
API_CHAT_TEMPLATE = CHAT_TEMPLATE[:-1]
CHAT_TEMPLATE_SHA256 = '5e85514635b80a62b64c9982810bfdfbdd482be9a59ed12c25ded2bf3aabddaf'
HEADER_METADATA_SHA256 = 'fb9e4f2e8676c1368fef5dce2750203bd5b6d91878bd7119f9ca5ffd5678defd'
METADATA_REPORT_BLOB = 'ad82355f5e66fcea0fec39334239cade183f43b0'
COMPLETE_METADATA_BLOB = '50db698ee325d58cad26bc1af7155ffab8e613ac'
TOKEN_TYPE_ARRAY_SHA256 = '4294685c4522f4aefd95826c16af2eaf6e4ae1a4b697d965524149e1a342945b'
CATALOG = [
    {'code': 'en', 'name': 'English', 'targets': ['uk']},
    {'code': 'uk', 'name': 'Ukrainian', 'targets': ['en']},
]
LANGUAGES = {'en': 'English', 'uk': 'Ukrainian'}
BOS, EOS, EOT, VOCAB, EMBEDDING = 2, 1, 106, 262208, 3840
CONTROL_IDS = {
    "<bos>": 2,
    "<end_of_image>": 256000,
    "<end_of_turn>": 106,
    "<eos>": 1,
    "<start_of_image>": 255999,
    "<start_of_turn>": 105
}
CONTROL_TEXT = ''.join(CONTROL_IDS)
# Full retained token/type arrays establish these text-ineligible ranges:
# all control/unknown/unused IDs, multimodal marker5, image boundaries,
# soft-image control262144 and padding262145..262207. No token is suppressed
# during generation by this check; an ineligible returned sequence is refused.
CONTROL_SET = frozenset(range(107)) | frozenset(range(255999, VOCAB))
EOG_SET = frozenset((EOS, EOT))
MODEL_SUPPRESSED_TOKEN_IDS = ()
PREFIX = '<bos><start_of_turn>user\n'
API_RENDERED_PREFIX = '<start_of_turn>user\n'
MODEL_PREFIX = '<start_of_turn>model\n'
SUFFIX = '<end_of_turn>\n' + MODEL_PREFIX
Frame = namedtuple('Frame', 'prefix suffix model_prefix')
Prepared = namedtuple('Prepared', 'text source target tokens')
SAMPLERS = ['penalties', 'temperature', 'top_k', 'top_p']

# Explicit dedicated greedy recipe, consistent with the publisher's
# do_sample=False usage. It overrides GGUF top_k64/top_p0.95; it does not
# mislabel them as these values. Seed42 is fixed but unused by greedy selection.
RECIPE = {
    'seed': 42, 'temperature': 0.0, 'top_p': 1.0, 'top_k': 1,
    'repeat_penalty': 1.0, 'repeat_last_n': CONTEXT_TOKENS,
    'min_p': 0.0, 'typical_p': 1.0, 'top_n_sigma': -1.0,
    'dynatemp_range': 0.0, 'dynatemp_exponent': 1.0,
    'presence_penalty': 0.0, 'frequency_penalty': 0.0,
    'dry_multiplier': 0.0, 'xtc_probability': 0.0,
    'mirostat': 0, 'adaptive_target': -1.0,
    'n_predict': OUTPUT_TOKENS, 'n_keep': 0, 'n_discard': 0,
    'n_probs': 0, 'min_keep': 0,
    'stream': False, 'ignore_eos': False, 'backend_sampling': False,
    'grammar': '', 'logit_bias': [], 'stop': [],
    'samplers': SAMPLERS,
}


class ProtocolError(ValueError):
    """A fixed dedicated protocol was not fulfilled; contains no response text."""


def _unique(pairs):
    value = {}
    for key, item in pairs:
        if key in value:
            raise ProtocolError('Duplicate native protocol field.')
        value[key] = item
    return value

def decode(raw, maximum=MAX_RESPONSE_BYTES):
    if type(raw) is not bytes or not 0 < len(raw) <= maximum:
        raise ProtocolError('Native JSON exceeds its byte allowance.')
    try:
        return json.loads(raw.decode('utf-8', errors='strict'),
            object_pairs_hook=_unique,
            parse_constant=lambda value: (_ for _ in ()).throw(
                ProtocolError('Non-finite native JSON.')))
    except (UnicodeError, json.JSONDecodeError, RecursionError) as error:
        raise ProtocolError('Invalid native JSON.') from None

def encoded(value):
    try:
        return json.dumps(value, ensure_ascii=False, sort_keys=True,
                          separators=(',', ':'), allow_nan=False).encode('utf-8')
    except (TypeError, ValueError, UnicodeError, RecursionError):
        raise ProtocolError('Invalid protocol value.') from None

def _token(value):
    return type(value) is int and 0 <= value < VOCAB

def token_pieces(value, expected):
    if type(value) is not dict or set(value) != {'tokens'} or type(value['tokens']) is not list:
        raise ProtocolError('Invalid native tokenization shape.')
    if not 0 < len(value['tokens']) <= CONTEXT_TOKENS:
        raise ProtocolError('Native tokenization exceeds its allowance.')
    pieces, tokens = bytearray(), []
    for row in value['tokens']:
        if type(row) is not dict or set(row) != {'id', 'piece'} or not _token(row['id']):
            raise ProtocolError('Invalid native token identity.')
        piece = row['piece']
        if type(piece) is str:
            try:
                raw = piece.encode('utf-8', errors='strict')
            except UnicodeError:
                raise ProtocolError('Invalid native token bytes.') from None
        elif (type(piece) is list and 0 < len(piece) <= 4 * MAX_TEXT_CHARS + 4096
              and all(type(item) is int and 0 <= item <= 255 for item in piece)):
            raw = bytes(piece)
        else:
            raise ProtocolError('Invalid native token piece.')
        if len(pieces) + len(raw) > 4 * MAX_TEXT_CHARS + 4096:
            raise ProtocolError('Native token pieces exceed their allowance.')
        pieces.extend(raw)
        tokens.append(row['id'])
    if bytes(pieces) != expected.encode('utf-8'):
        raise ProtocolError('Native tokenizer changed source bytes.')
    return tokens

def control_tokens(value):
    tokens = token_pieces(value, CONTROL_TEXT)
    if (tokens != list(CONTROL_IDS.values())
            or [row['piece'] for row in value['tokens']] != list(CONTROL_IDS)):
        raise ProtocolError('Native control token identities or framing changed.')

def _same_number(actual, expected):
    if type(expected) is int:
        return type(actual) is int and actual == expected
    if type(expected) is float:
        native = struct.unpack('<f', struct.pack('<f', expected))[0]
        return type(actual) in (int, float) and math.isfinite(actual) and actual == native
    return type(actual) is type(expected) and actual == expected

def sampling_receipt(value):
    if type(value) is not dict:
        raise ProtocolError('Native generation settings are missing.')
    for key, expected in RECIPE.items():
        if key not in value or not _same_number(value[key], expected):
            raise ProtocolError('Native generation recipe differs from the admitted recipe.')
    if value.get('max_tokens') != OUTPUT_TOKENS or type(value.get('max_tokens')) is not int:
        raise ProtocolError('Native output allowance changed.')
    if value.get('lora') != [] or value.get('generation_prompt') != '':
        raise ProtocolError('Native generation contains an unrequested override.')

def source_request(value):
    if (type(value) is not dict or set(value) != {'q', 'source', 'target'}
            or type(value.get('source')) is not str
            or type(value.get('target')) is not str
            or (value['source'], value['target']) not in (('en', 'uk'), ('uk', 'en'))):
        raise ProtocolError('Choose the exact English/Ukrainian direction.')
    text = value['q']
    if (type(text) is not str or not text.strip() or len(text) > MAX_TEXT_CHARS
            or any(ord(char) < 32 and char not in '\t\r\n' for char in text)):
        raise ProtocolError('Choose a bounded, nonempty translation fragment.')
    try:
        text.encode('utf-8', errors='strict')
    except UnicodeError:
        raise ProtocolError('Invalid source Unicode.') from None
    if text != text.strip():
        raise ProtocolError('This dedicated template requires source fragments without outer whitespace.')
    return text, value['source'], value['target']

def user_prompt(text, source, target):
    source_request({'q': text, 'source': source, 'target': target})
    # Exact text-only instruction from the observed dedicated template.
    # The complete source is inserted verbatim. This recipe never trims it.
    source_name, target_name = LANGUAGES[source], LANGUAGES[target]
    return (
        'You are a professional ' + source_name + ' (' + source + ') to '
        + target_name + ' (' + target + ') translator. Your goal is to accurately convey '
        'the meaning and nuances of the original ' + source_name
        + ' text while adhering to ' + target_name
        + ' grammar, vocabulary, and cultural sensitivities.\n'
        'Produce only the ' + target_name
        + ' translation, without any additional explanations or commentary. Please translate '
        'the following ' + source_name + ' text into ' + target_name + ':\n\n\n' + text)


def rendered_prompt(text, source, target):
    return PREFIX + user_prompt(text, source, target) + SUFFIX


def checked_frame(frame):
    if type(frame) is not Frame or any(type(part) is not tuple or not part
            or not all(_token(token) for token in part) for part in frame):
        raise ProtocolError('Invalid immutable dedicated translation frame.')
    turn = CONTROL_IDS['<start_of_turn>']
    if (len(frame.prefix) + len(frame.suffix) > 256
            or frame.prefix[:2] != (BOS, turn)
            or [token for token in frame.prefix if token in CONTROL_SET] != [BOS, turn]
            or frame.suffix[0] != EOT
            or [token for token in frame.suffix if token in CONTROL_SET] != [EOT, turn]):
        raise ProtocolError('Dedicated native frame control placement changed.')
    index = frame.suffix.index(turn)
    if frame.model_prefix != frame.suffix[index:] or len(frame.model_prefix) < 3:
        raise ProtocolError('Dedicated native model prefix changed.')
    return frame


def admitted_frame(prefix, suffix):
    start = tuple(token_pieces(prefix, PREFIX))
    end = tuple(token_pieces(suffix, SUFFIX))
    try:
        index = end.index(CONTROL_IDS['<start_of_turn>'])
    except ValueError:
        raise ProtocolError('Dedicated native role token is missing.') from None
    return checked_frame(Frame(start, end, end[index:]))


def framed_tokens(value, content, frame):
    checked_frame(frame)
    tokens = token_pieces(value, content)
    if any(token in CONTROL_SET for token in tokens):
        raise ProtocolError('Source text was interpreted as a control token.')
    result = [*frame.prefix, *tokens, *frame.suffix]
    if len(result) > INPUT_TOKENS or len(result) + OUTPUT_TOKENS >= CONTEXT_TOKENS:
        raise ProtocolError('Complete source and output do not fit the declared context.')
    return result


def completion_request(tokens, *, frame):
    checked_frame(frame)
    if (type(tokens) is not list or not 2 < len(tokens) <= INPUT_TOKENS
            or len(tokens) + OUTPUT_TOKENS >= CONTEXT_TOKENS
            or not all(_token(token) for token in tokens)
            or tuple(tokens[:len(frame.prefix)]) != frame.prefix
            or tuple(tokens[-len(frame.suffix):]) != frame.suffix):
        raise ProtocolError('Invalid complete dedicated prompt tokens.')
    body = json.loads(encoded(RECIPE))
    body.update(prompt=list(tokens), model=REVISION, id_slot=0,
                n_cmpl=1, cache_prompt=False, n_cache_reuse=0,
                return_tokens=True, t_max_predict_ms=0, lora=[])
    return body


def completion_result(value, *, text, source, target, prompt_tokens):
    if type(value) is not dict:
        raise ProtocolError('Native completion must contain one result.')
    if (value.get('stop') is not True or value.get('truncated') is not False
            or value.get('stop_type') != 'eos' or value.get('stopping_word') != ''
            or value.get('model') != REVISION
            or type(value.get('index')) is not int or value['index'] != 0
            or type(value.get('id_slot')) is not int or value['id_slot'] != 0
            or value.get('prompt') != rendered_prompt(text, source, target)):
        raise ProtocolError('Native completion changed its complete source or stop identity.')
    if (type(value.get('tokens_evaluated')) is not int
            or value['tokens_evaluated'] != len(prompt_tokens)):
        raise ProtocolError('Native completion did not evaluate the complete source.')
    tokens, predicted = value.get('tokens'), value.get('tokens_predicted')
    if (type(tokens) is not list or not 1 < len(tokens) <= OUTPUT_TOKENS
            or not all(_token(token) for token in tokens)
            or tokens[-1] not in EOG_SET
            or any(token in EOG_SET for token in tokens[:-1])
            or any(token in MODEL_SUPPRESSED_TOKEN_IDS for token in tokens)
            or type(predicted) is not int or predicted != len(tokens)
            or len(prompt_tokens) + predicted > CONTEXT_TOKENS):
        raise ProtocolError('Native completion did not finish with one real EOS or turn-end token.')
    content = value.get('content')
    if (type(content) is not str or not content.strip() or '\x00' in content
            or len(content) > 200000):
        raise ProtocolError('Native translation is empty or exceeds its allowance.')
    try:
        content.encode('utf-8', errors='strict')
    except UnicodeError:
        raise ProtocolError('Invalid translated Unicode.') from None
    sampling_receipt(value.get('generation_settings'))
    return content, list(tokens[:-1])


def translation_text(content, tokens, frame):
    checked_frame(frame)
    if not tokens or not content.strip() or any(token in CONTROL_SET for token in tokens):
        raise ProtocolError('Dedicated translation contains empty content or native control tokens.')
    # No wording, labels, whitespace, or generated prefix is removed or repaired.
    return content


def native_admission(props, models, model_path):
    if type(props) is not dict or type(models) is not dict:
        raise ProtocolError('Native identity is missing.')
    build = props.get('build_info')
    match = re.fullmatch(r'b12774-([0-9a-f]{7,40})', build) if type(build) is str else None
    if match is None or not NATIVE['commit'].startswith(match.group(1)):
        raise ProtocolError('The native build identity changed.')
    settings = props.get('default_generation_settings')
    if (props.get('chat_template') != API_CHAT_TEMPLATE
            or props.get('bos_token') != '<bos>' or props.get('eos_token') != '<eos>'
            or props.get('model_alias') != REVISION
            or type(props.get('total_slots')) is not int or props['total_slots'] != 1
            or type(settings) is not dict
            or type(settings.get('n_ctx')) is not int or settings['n_ctx'] != CONTEXT_TOKENS
            or props.get('modalities') != {'vision': False, 'video': False, 'audio': False}
            or any(props.get(key) is not False for key in
                   ('endpoint_props', 'endpoint_slots', 'endpoint_metrics',
                    'ui', 'cors_proxy_enabled', 'is_sleeping'))):
        raise ProtocolError('Dedicated native context, template or endpoint settings changed.')
    try:
        actual = Path(props['model_path']).resolve(strict=True)
        expected = Path(model_path).resolve(strict=True)
    except (KeyError, TypeError, OSError, RuntimeError):
        raise ProtocolError('Native model path is unavailable.') from None
    if actual != expected:
        raise ProtocolError('Native model path differs from the held model.')
    data = models.get('data')
    if models.get('object') != 'list' or type(data) is not list or len(data) != 1:
        raise ProtocolError('Native model catalogue changed.')
    row = data[0]
    if (type(row) is not dict or row.get('id') != REVISION
            or row.get('object') != 'model' or row.get('owned_by') != 'llamacpp'
            or row.get('architecture') != {'input_modalities': ['text'], 'output_modalities': ['text']}):
        raise ProtocolError('Native model identity changed.')
    meta = row.get('meta')
    if type(meta) is not dict:
        raise ProtocolError('Native architecture metadata is missing.')
    for key, expected in {'n_ctx': CONTEXT_TOKENS, 'n_vocab': VOCAB, 'n_embd': EMBEDDING}.items():
        if type(meta.get(key)) is not int or meta[key] != expected:
            raise ProtocolError('Native architecture dimensions changed.')
    return {'build_info': build, 'model': REVISION, 'context_tokens': CONTEXT_TOKENS,
            'template_sha256': CHAT_TEMPLATE_SHA256, 'native_api_weight_attestation': False,
            'model_suppressed_token_ids': list(MODEL_SUPPRESSED_TOKEN_IDS),
            'template_metadata_sha256': HEADER_METADATA_SHA256}


def admit(call, model_path):
    identity = native_admission(call('GET', '/props', None),
                                call('GET', '/v1/models', None), model_path)
    controls = call('POST', '/tokenize', {
        'content': CONTROL_TEXT, 'add_special': False,
        'parse_special': True, 'with_pieces': True})
    control_tokens(controls)
    prefix = call('POST', '/tokenize', {
        'content': PREFIX, 'add_special': False,
        'parse_special': True, 'with_pieces': True})
    suffix = call('POST', '/tokenize', {
        'content': SUFFIX, 'add_special': False,
        'parse_special': True, 'with_pieces': True})
    frame = admitted_frame(prefix, suffix)
    fixed = 'Dedicated template admission.\n" exact source \\n bytes "'
    for source, target in (('en', 'uk'), ('uk', 'en')):
        # This pinned native parser takes both codes from extra_context; it
        # rebuilds user content items, so fields on content alone are insufficient.
        rendered = call('POST', '/apply-template', {
            'messages': [{'role': 'user', 'content': fixed}],
            'chat_template_kwargs': {'source_lang_code': source, 'target_lang_code': target},
            'add_generation_prompt': True})
        expected = API_RENDERED_PREFIX + user_prompt(fixed, source, target) + SUFFIX
        if type(rendered) is not dict or rendered != {'prompt': expected}:
            raise ProtocolError('Dedicated template did not preserve its exact source or direction.')
    identity.update(control_token_ids=dict(CONTROL_IDS),
                    prefix_token_ids=list(frame.prefix), suffix_token_ids=list(frame.suffix),
                    dedicated_directions_admitted=['en-uk', 'uk-en'])
    return frame, identity


def prepare(call, value, *, frame, cancelled=lambda: False):
    text, source, target = source_request(value)
    if cancelled():
        raise InterruptedError('Translation cancelled before native tokenization.')
    content = user_prompt(text, source, target)
    preflight = call('POST', '/tokenize', {
        'content': content, 'add_special': False, 'parse_special': False,
        'with_pieces': True})
    tokens = framed_tokens(preflight, content, frame)
    if cancelled():
        raise InterruptedError('Translation cancelled after native tokenization.')
    return Prepared(text, source, target, tuple(tokens))


def translate_prepared(call, prepared, *, frame, cancelled=lambda: False):
    if type(prepared) is not Prepared or type(prepared.tokens) is not tuple:
        raise ProtocolError('The exact preflight request is required.')
    text, source, target = source_request(
        {'q': prepared.text, 'source': prepared.source, 'target': prepared.target})
    tokens = list(prepared.tokens)
    body = completion_request(tokens, frame=frame)
    if cancelled():
        raise InterruptedError('Translation cancelled before inference.')
    value = call('POST', '/completion', body)
    result, output_tokens = completion_result(value, text=text, source=source,
                                               target=target, prompt_tokens=tokens)
    if cancelled():
        raise InterruptedError('Translation cancelled after inference.')
    decoded = call('POST', '/detokenize', {'tokens': output_tokens})
    if type(decoded) is not dict or decoded != {'content': result}:
        raise ProtocolError('Native output token bytes differ from the translation.')
    if cancelled():
        raise InterruptedError('Translation cancelled before result retention.')
    return translation_text(result, output_tokens, frame)


def translate(call, value, *, frame, cancelled=lambda: False):
    prepared = prepare(call, value, frame=frame, cancelled=cancelled)
    return translate_prepared(call, prepared, frame=frame, cancelled=cancelled)
