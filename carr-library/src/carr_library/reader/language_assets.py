"""Fixed upstream inputs for the existing lexical stress and Hunspell adapters.

Imports do not acquire or execute anything. Full upstream packages and notices
are retained in the user-selected local component directory. The two wheel
sizes below are bounded budgets; their full SHA-256 values are publisher pins.
"""

DICTIONARY_SOURCE = "LibreOffice/dictionaries@79195b017e6d70151337856c59e7d13d311d6630"
STRESS_SOURCE = "lang-uk/ukrainian-word-stress@541d33edf89042913006c50968f91fd48a2b71db"
COMPONENTS = {
    "uk-dictionary": {
        "label": "Ukrainian spelling dictionary",
        "licenses": "MPL-1.1",
        "files": [
            {
                "path": "uk_UA.aff",
                "url": "https://raw.githubusercontent.com/LibreOffice/dictionaries/79195b017e6d70151337856c59e7d13d311d6630/uk_UA/uk_UA.aff",
                "bytes": 211759,
                "max_bytes": 211759,
                "sha256": "2219dd15e9802adebc45722c60943b1472640260491af38dd3e43b07e75585e6"
            },
            {
                "path": "uk_UA.dic",
                "url": "https://raw.githubusercontent.com/LibreOffice/dictionaries/79195b017e6d70151337856c59e7d13d311d6630/uk_UA/uk_UA.dic",
                "bytes": 8919324,
                "max_bytes": 8919324,
                "sha256": "2e5a9e67be63bdb089b3459addb5d71113319d13768e277bcae20f3cc1ad5a93"
            },
            {
                "path": "README_uk_UA.txt",
                "url": "https://raw.githubusercontent.com/LibreOffice/dictionaries/79195b017e6d70151337856c59e7d13d311d6630/uk_UA/README_uk_UA.txt",
                "bytes": 362,
                "max_bytes": 362,
                "sha256": "664436fee625b4a3e712483947d1711a2f467670f4c389bcf10abca2a564e1dc"
            },
            {
                "path": "MPL-1.1.txt",
                "url": "https://raw.githubusercontent.com/spdx/license-list-data/cc4fe1ac462bd3ad3c81a07234baf7d9541ee871/text/MPL-1.1.txt",
                "bytes": 23669,
                "max_bytes": 23669,
                "sha256": "6214f8b1300bb9f37b16ebc146f8f61af0187e0025042ff95c8b3030744a8795"
            }
        ]
    },
    "en-dictionary": {
        "label": "English spelling dictionary",
        "licenses": "Original SCOWL, Ispell and WordNet notices",
        "files": [
            {
                "path": "en_US.aff",
                "url": "https://raw.githubusercontent.com/LibreOffice/dictionaries/79195b017e6d70151337856c59e7d13d311d6630/en/en_US.aff",
                "bytes": 3205,
                "max_bytes": 3205,
                "sha256": "e746c882dd6f303c2c46e7452804b9201115a6942cfeb15f18f8edf774d2e24e"
            },
            {
                "path": "en_US.dic",
                "url": "https://raw.githubusercontent.com/LibreOffice/dictionaries/79195b017e6d70151337856c59e7d13d311d6630/en/en_US.dic",
                "bytes": 551762,
                "max_bytes": 551762,
                "sha256": "f0b1a234bd178bdd01875b2a392a9647f888b8fe879f79c52aae62c2759b3647"
            },
            {
                "path": "README_en_US.txt",
                "url": "https://raw.githubusercontent.com/LibreOffice/dictionaries/79195b017e6d70151337856c59e7d13d311d6630/en/README_en_US.txt",
                "bytes": 15732,
                "max_bytes": 15732,
                "sha256": "168b4c01cb841f766a72f310b065c04d09cff46376c37a81d799593ce751c371"
            }
        ]
    },
    "uk-stress": {
        "label": "Ukrainian dictionary stress",
        "licenses": "Python, MIT and original MARISA notices",
        "files": [
            {
                "path": "downloads/python-3.14.0-embeddable-amd64.zip",
                "url": "https://www.python.org/ftp/python/3.14.0/python-3.14.0-embeddable-amd64.zip",
                "bytes": 11995315,
                "sha256": "d12b48967ab48e78c5bb7d7aead048c809e5004f68c6cb50811fd3961bb0f6ed",
                "max_bytes": 11995315,
                "extract": ".venv-host/Scripts",
                "max_unpacked_bytes": 67108864
            },
            {
                "path": "downloads/ukrainian_word_stress-2.1.0-py3-none-any.whl",
                "url": "https://files.pythonhosted.org/packages/ad/b6/3b0d27ddcc452d1c98f74ac8b86fbbb2a4d0e3c591c6a210308602c4cd3f/ukrainian_word_stress-2.1.0-py3-none-any.whl",
                "max_bytes": 8388608,
                "sha256": "5292dbb52a79bc8a652fe9cc3e2e5511b0fdabe5481ab9cbe1cd0d246f90cb1f",
                "extract": ".venv-host/Lib/site-packages",
                "max_unpacked_bytes": 20971520
            },
            {
                "path": "downloads/marisa_trie-1.4.1-cp314-cp314-win_amd64.whl",
                "url": "https://files.pythonhosted.org/packages/13/7f/acb58830aed8dac2509a06ef476f6e59767eca09f08e23f3c8eaf7cfc323/marisa_trie-1.4.1-cp314-cp314-win_amd64.whl",
                "max_bytes": 262144,
                "sha256": "e2c8bc2e6ede8f0ea697b050017bb65d43542507c71b32af6e6f1e14a613f9cc",
                "extract": ".venv-host/Lib/site-packages",
                "max_unpacked_bytes": 2097152
            }
        ]
    }
}
