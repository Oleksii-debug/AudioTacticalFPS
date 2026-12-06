"""Admit one successful owner producer's unchanged tested wheel for fresh NVDA.

No inference, application rebuilding, owner installation or archive execution.
Producer identities stay unbound until the actual final owner run is selected.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path, PureWindowsPath
import re
import runpy
import stat
import subprocess
import urllib.request
import zipfile


PROFILE = {'branch': 'resonance/owner-canonical-convergence-20261204',
 'job_id': 146030145205,
 'job_key': 'owner-install',
 'job_name': 'Windows x64 / real owner setup and transferred base',
 'repository': 'Oleksii-debug/AudioTacticalFPS',
 'run_attempt': 1,
 'run_id': 47633167320,
 'source_commit': '8d01ab3db8bfbec253ab4d293ee15433567a4798',
 'source_tree': '16ae9121c681a7391b156aaf168656ae964f57fa',
 'workflow_id': 438995974,
 'workflow_path': '.github/workflows/resonance-owner-install.yml'}
# Filled only from independent collection of the reviewed final producer source.
# Neither an execution receipt nor a successful run may define these expectations.
SOURCE_EXPECTATIONS = {'collected': 3566,
 'collection_sha256': '3ca911071a405cb2446fdc4960069df9201db040a97ca8fe27d35e36ea14c849',
 'controller_blob': '0c1759e89d8ae2ef10f4f74cc20ac2a9d51d97b0',
 'driver_blob': '31dc0af937c946d2cca84ba129e4897b1713968d',
 'locked_dependencies': 55,
 'modules': {'tests/assistant/test_local_llm.py': {'blob': '6df217bd1df49f73f5270368ebef341efece25fe',
                                                   'case_count': 124,
                                                   'nodeids_sha256': '09966f56e462da4558f0463c57e8364fe7c7a3c0def3ef6a69b76d3d7943b297'},
             'tests/assistant/test_planning_handlers.py': {'blob': 'a14ce57eaf5ec23ce5354934d5ba5130775d418a',
                                                           'case_count': 42,
                                                           'nodeids_sha256': '94b57d55f231ed29f103d97da0a85e9356e4b4682aebdb359716782d8bccdc06'},
             'tests/assistant/test_res06_final_review_admission.py': {'blob': 'e485421da80fb5229b758371add51a676a4b5268',
                                                                      'case_count': 7,
                                                                      'nodeids_sha256': 'a3c57fd4b9898d930323519665b38635b42fa6970e44a321fb2c48ff514933cc'},
             'tests/assistant/test_res06_prompt_studio_contract.py': {'blob': '5204ca9e8f68f66307df7320ef4d7a2e3d318661',
                                                                      'case_count': 222,
                                                                      'nodeids_sha256': 'fe0be82ffbd181bb4fad22e9941d3d12e1b8c7f08fc97ee2cf93d2527183fe65'},
             'tests/assistant/test_res06_proposal_authority.py': {'blob': '4d052635140cd3d6ab82ece4dbad5567a8be7b5e',
                                                                  'case_count': 19,
                                                                  'nodeids_sha256': 'd6f51954db1967a827b276890aa7050411030ebaac5c4e0a56f89422b927ea0c'},
             'tests/assistant/test_res06_proposal_review_source.py': {'blob': '2bbe0f3e55d2c1b7bc3c5ab3356c21c2fb5c89cd',
                                                                      'case_count': 33,
                                                                      'nodeids_sha256': 'ea2c5855160a22000b63a2953d16dba41f7c3f9a05515a92c2744cece6dd2d67'},
             'tests/assistant/test_res06_real_studio_production.py': {'blob': 'd5acc3204f20d79b4fdb29f814f3e3804712cbf0',
                                                                      'case_count': 16,
                                                                      'nodeids_sha256': '370f41d4e55ebbd7b492752594222c095d8cce0d041f7dd5282b86a8b4a59d2f'},
             'tests/assistant/test_res06_render_stop_contract.py': {'blob': '162a5d2b77207b9bbf24b9bedb5c6e264e65d211',
                                                                    'case_count': 8,
                                                                    'nodeids_sha256': '30447ea97f68b12c0bc1114f4773320de8ac975f09efea48cce12eb0f1e5092f'},
             'tests/assistant/test_res09_local_header_budget.py': {'blob': '6cf52c02cff4ea6e6dbb25afdbbe4e4b49cdad77',
                                                                   'case_count': 24,
                                                                   'nodeids_sha256': '281b10151248057869e0866fa48334a175f812a5ed6d6d77ffd98fc7010b148a'},
             'tests/audio/test_clip_crossfade.py': {'blob': '5f0c3ad22e59510b9b7c2f69c575d5a83ba007c3',
                                                    'case_count': 56,
                                                    'nodeids_sha256': 'b86c7a73276415c3a6c7718c0adad50c72f2e6f0b42f97917271e115651b2a3f'},
             'tests/audio/test_dordiai_native_child.py': {'blob': '8992da753b66357d1d13c902c8376476aaf7e963',
                                                          'case_count': 36,
                                                          'nodeids_sha256': 'f890f347801273bb869907750c742c1721cd444e2af6555d160b0c2883e60362'},
             'tests/audio/test_engine_boundaries.py': {'blob': '762d52231e2ff9568b6815b45ebc0125c80615e5',
                                                       'case_count': 34,
                                                       'nodeids_sha256': '0f44a5cc5272c594f0a0bf7b9701c999f20a381a9258fe7b9263d9ce6fff5ea5'},
             'tests/audio/test_engine_profiles.py': {'blob': 'b62cdd1abc44ba987aa73ac411f3a2ac24c3d986',
                                                     'case_count': 38,
                                                     'nodeids_sha256': 'f3696b1bdba9d5b382dc4924ef8bfb55052a63aa147504881fc5f70a350706e5'},
             'tests/audio/test_engine_registry_transaction.py': {'blob': '10fdae75dbee50dbab0de41c7b502c5034fe0576',
                                                                 'case_count': 12,
                                                                 'nodeids_sha256': '5c17848342d73bc344cdeddbe5dfb4fcea630394af5f122992c8d55f2bd033eb'},
             'tests/audio/test_engines.py': {'blob': '5dfa01be41e120b800f1bd2edd42f2612f056136',
                                             'case_count': 73,
                                             'nodeids_sha256': '35eb46be0effb95d9f0f425b33afe4e5db1f584271e05ade78e118d63a01b4b3'},
             'tests/audio/test_kx47_omnivoice.py': {'blob': 'ec35a1cf8cdce693da4e42387913bc42054417cd',
                                                    'case_count': 62,
                                                    'nodeids_sha256': '109f6cc6a7fbcfc7353e372cb875051c9046699f28f68716d86dc5edcb78f401'},
             'tests/audio/test_local_setup_runtime.py': {'blob': 'b2c1440e43017170de820ca88e9c14ca2bdd0dd2',
                                                         'case_count': 40,
                                                         'nodeids_sha256': 'f1e009a1fcc36af2c5ca7c76aa429f5016cc7939f1a06893410926377bee924a'},
             'tests/audio/test_model_manifest.py': {'blob': '8e950bf86c48858250fac5cdb33f70b65f12d4ed',
                                                    'case_count': 24,
                                                    'nodeids_sha256': '4331959018ea7cd38f0b221609a8b0218b6fc434f39f7ca430e750d41ac30c01'},
             'tests/audio/test_omnivoice_avx2_admission.py': {'blob': 'c0f61846f31d82098dcb4250020693252e41f622',
                                                              'case_count': 51,
                                                              'nodeids_sha256': 'aebca05402356cb9958e81fd36768c89752273bbc4285336a0ac2bc027b53cbc'},
             'tests/audio/test_omnivoice_avx2_contract.py': {'blob': '9f4803a58cb5dd79e5182c72cc4ac393a7378507',
                                                             'case_count': 70,
                                                             'nodeids_sha256': 'e13d3fd7cd1edbf1bc9b8b54dbe8644dc3701f21a0786db1e6a74cf1bbe85c08'},
             'tests/audio/test_omnivoice_avx2_handoff.py': {'blob': 'cd8c9270f8c3c200f30cb5c8800937819f6f7dd5',
                                                            'case_count': 22,
                                                            'nodeids_sha256': 'c10fe95a61b3e7cae6860a98a319f9124217c1696a0e6bbef67691209520aa3c'},
             'tests/audio/test_omnivoice_avx2_legacy_compatibility.py': {'blob': '9851179e83993aa5cb52f08d8635d6cbdf321546',
                                                                         'case_count': 11,
                                                                         'nodeids_sha256': 'b9433ff7db8c2260e2f330b828ea3378cfab4c71b3bb75e0bc047c54585e96b6'},
             'tests/audio/test_omnivoice_cpu_runtime.py': {'blob': 'ef3c65dbe812be7bfbd1ed08115866825baf0c64',
                                                           'case_count': 44,
                                                           'nodeids_sha256': 'cff33236acf75e244829acf2306581140ff7a317ccb9eb51da63911eb27b705c'},
             'tests/audio/test_omnivoice_output_signal.py': {'blob': '983cccda2efaeb84162c919b40b5b72ddeab9880',
                                                             'case_count': 91,
                                                             'nodeids_sha256': '9b65d623ce7ea6951d7acd5d8c9e909a3436878b8d895ae972c2100495be2e69'},
             'tests/audio/test_omnivoice_profile_cancel.py': {'blob': '8c877b8eef5bcda9273e8254b07b6fe53c1189d0',
                                                              'case_count': 4,
                                                              'nodeids_sha256': '03a348e0f2475b06e1c2c3124ed72a96f007fecdac811962f4ac9978e206b40a'},
             'tests/audio/test_omnivoice_runtime_inventory.py': {'blob': 'c3cb66d503046f32dc232aa1f140066fe24c3b90',
                                                                 'case_count': 35,
                                                                 'nodeids_sha256': 'e9bd8760bb4c01cf91aa1a680c1c3a6a7c894a47cb7d383d7a4f3c320ea0f851'},
             'tests/audio/test_production.py': {'blob': '4ee3689bae3e665d4f33ef35b68d94af60e4355f',
                                                'case_count': 35,
                                                'nodeids_sha256': 'b25a74cfb41f291163287b1ad40237ee9b9417a303dbef9b53621e9ad8304d2d'},
             'tests/audio/test_production_integrity.py': {'blob': '53bfda2b544824d48032c5bd2a9de524a6ac00c9',
                                                          'case_count': 10,
                                                          'nodeids_sha256': 'dad2d299aaa599ad165527ed43b071eaef4376a3f55bb906944eb394d7104378'},
             'tests/audio/test_res01_copy_enrollment.py': {'blob': '5fdbcfbcebba1b4c349e90f22df21036876b7986',
                                                           'case_count': 17,
                                                           'nodeids_sha256': '22d29911e84a9481bd988ebc57db0a54d9b2ce787c2081070f07f89fb556f297'},
             'tests/audio/test_res01_dialog_manifest_authority.py': {'blob': 'db1f5f6517f7542f2bed4dfb692e84ff53cfa4c0',
                                                                     'case_count': 135,
                                                                     'nodeids_sha256': '8a5c620a3ed99615b9b5c58ac2a6d06adfefcb06a5c0a0fd40f2bfc1695842c9'},
             'tests/audio/test_res01_named_openvoice_output_authority.py': {'blob': 'd7aeba10fbb057740e2ecb86e9417e4280e53c03',
                                                                            'case_count': 61,
                                                                            'nodeids_sha256': '7b89a99305ef279b79965f6eff786b262bb47dda1841ce53169ec485a7b9be47'},
             'tests/audio/test_res01_omnivoice_final_admission.py': {'blob': 'c3836fbbda7b32074abf171048f2c036e4de8135',
                                                                     'case_count': 31,
                                                                     'nodeids_sha256': 'df5ef4bfccc47f8bdd1b47a962ac9549ae36e25062f06a3033a6978ff51eed15'},
             'tests/audio/test_res02_engine_unavailable_status.py': {'blob': '9ea7fc8039256b5e81f0f9158711481c4e1affbe',
                                                                     'case_count': 20,
                                                                     'nodeids_sha256': '3267653abd1edce00cc2622892e665544c8bba71e9622e6d24a1b8cb03535192'},
             'tests/audio/test_res03_master_playback_preflight.py': {'blob': 'c144f3020ec853af15ffb1512fe0af7ce0e61d55',
                                                                     'case_count': 742,
                                                                     'nodeids_sha256': '24a3da8bc84e27d53bca53c12eb94a397183359707c19d53dea17b0f9d9c97c0'},
             'tests/audio/test_res03_speech_boundaries.py': {'blob': '1fe11e89f3beb70966920af809cf49d9e59e6390',
                                                             'case_count': 79,
                                                             'nodeids_sha256': '1e122bd5a3b84342dbcbd86cab1dc151d8b9102e394f218de4b1257e671f9838'},
             'tests/audio/test_res04_consolidation_receipt_bounds.py': {'blob': '0fe24637bbc164ebf6c6819fa9523f02eb3658b0',
                                                                        'case_count': 33,
                                                                        'nodeids_sha256': 'ad4d846f382020314639168d554c11c36d45c48a66c6247550d97782993140db'},
             'tests/audio/test_res04_output_inventory.py': {'blob': 'ea828c9738f1c2299bc940a1f889f728e7cf10d1',
                                                            'case_count': 51,
                                                            'nodeids_sha256': 'a40eb06614f480503941a49c0b4055f536e2fc3fb854375b0b58b7a849cf807f'},
             'tests/audio/test_res05_encoded_production.py': {'blob': 'b22021877e7c5410b50e2f7429d2758e9a30b483',
                                                              'case_count': 4,
                                                              'nodeids_sha256': 'f70390ded38eace0b1bef70cd46f1b8c5ff7ccf982f09f1f4c21c92acff28ae4'},
             'tests/audio/test_res12_audio_snapshot_reads.py': {'blob': 'b7fcbe8ff1891c8adb463414ea44c152e5f7bd7d',
                                                                'case_count': 18,
                                                                'nodeids_sha256': '736777f6fbe5f581413a8672e1e7adfe069c21b8a8a18fbdb721f2580353e4de'},
             'tests/audio/test_voice_profile_exchange.py': {'blob': '33ff32e5d9eae835dedddf6295efa34ed7245997',
                                                            'case_count': 13,
                                                            'nodeids_sha256': '1db630dbdb8d7a80d8fdc9873ce65e1f43f862e4f2f870875120f2674f2677df'},
             'tests/audio/test_voice_profiles.py': {'blob': '162e0604ede78bd5bf544db97da58b47c08c2c30',
                                                    'case_count': 26,
                                                    'nodeids_sha256': '1620b41c09f8cb8bc192ea1026e573928a1be045f6c2119ca35feda6a7b89115'},
             'tests/e2e/test_provider_transport_boundaries.py': {'blob': 'e3d25f498f1314bbea0a16dc4d0c501d6e23fbf0',
                                                                 'case_count': 12,
                                                                 'nodeids_sha256': '3d15bd15bd6ca38e2acaff31c3a19a1dcc1ec362133c5b02c33d28c20e80a887'},
             'tests/e2e/test_res06_local_llm_wait.py': {'blob': '43be96c8e71d16bde7becfad1f57418742352f16',
                                                        'case_count': 28,
                                                        'nodeids_sha256': '09e3fc4c25d966569e4125a205c8b3d7a3ffff7b0e0fb7de8ecea465337c3b27'},
             'tests/packaging/test_ci_check_spawn_origins.py': {'blob': 'e45c328a343fc69731d13b7db96f91357ad1e87a',
                                                                'case_count': 3,
                                                                'nodeids_sha256': '41d5279bc0e8dcd89ab46cf693119d5c49b6a13cb6b048a1088849413b916743'},
             'tests/packaging/test_installer_launcher_streams.py': {'blob': '05e82095598a827281839c390c4c3916d3d1715c',
                                                                    'case_count': 5,
                                                                    'nodeids_sha256': '5aad2d8ccede50bbd261362e9976ed44a094a41663932a10ff6c70e92d72fdbf'},
             'tests/packaging/test_local_model_setup.py': {'blob': '5166b1e93de16e962cb06fc63d362f5fa33dc522',
                                                           'case_count': 35,
                                                           'nodeids_sha256': '99f406b47e5a489d18bada400c12f8bdd2f61c43c2ac2f0a8a1bf582bd5818c7'},
             'tests/packaging/test_prepare_omnivoice_avx2_toolkit.py': {'blob': 'c722fa5e478320672ae6272b90715a4d14c07aaa',
                                                                        'case_count': 49,
                                                                        'nodeids_sha256': '62cc4eb81765ca9f16004d787876b2ca90b431e77dc0d9df66e94bca3673b59f'},
             'tests/reader/test_live_playback_controls.py': {'blob': '01c16bdb9cd9fa21fbe23e7a2caffd05661ac4b0',
                                                             'case_count': 6,
                                                             'nodeids_sha256': '4cf6b2976484e5e99a752bfbe8eb8bafa626e2e3827f36afa571ef5386cd977b'},
             'tests/reader/test_live_speech.py': {'blob': 'd5a4b6b0791dab1f68f71bb5a4934b4abfdac704',
                                                  'case_count': 63,
                                                  'nodeids_sha256': '4d4ff2fed94f4219321488954346a33d8a9ebeebe0a1f9ac3e2877a04cd99af5'},
             'tests/reader/test_omnivoice_avx2_lease_routing.py': {'blob': '80c8b5b2da39bddad908acdfe21992c4745bb546',
                                                                   'case_count': 6,
                                                                   'nodeids_sha256': '46e3526a9d0b8b5a558709dfe548d8129b7288db5f3db5cb74834f84fc25b9b0'},
             'tests/reader/test_res02_live_source_boundaries.py': {'blob': 'dd793e5d1b2c224c16ac9b2e76929da37c25979f',
                                                                   'case_count': 20,
                                                                   'nodeids_sha256': '1d935594e7e7ed68800b87a47635a4217d8c1b8a70e8e8569388b18405c9e868'},
             'tests/reader/test_res02_live_transport.py': {'blob': '38a54e4d393a6ac6bc22aed9748833c7c343ef28',
                                                           'case_count': 216,
                                                           'nodeids_sha256': 'bd4cae0ed18c85a93e58d8b3108c63767dbb6d7b180a7faab900198db76f8756'},
             'tests/reader/test_res02_long_language_route.py': {'blob': 'd29538d49684bf670ff2104e829b6872b1b0926c',
                                                                'case_count': 31,
                                                                'nodeids_sha256': '7c6e3cf07aa31e30bf84212440ef3c13f8db5f56f158deb2da91a723e810da72'},
             'tests/reader/test_res02_native_newlines.py': {'blob': 'a512fd042b3c7c1083719ed6572bb40cc4596635',
                                                            'case_count': 16,
                                                            'nodeids_sha256': '702d9f16469b81adbee42b023bb3ae3e79daf306926111aa4e88a3ee0916ea27'},
             'tests/reader/test_res02_speech_commit_guard.py': {'blob': 'c4c74c92227edad089dda86b81550aa8e0159d74',
                                                                'case_count': 24,
                                                                'nodeids_sha256': '5a5f2ad9203113e06898e6b52be93a03aa4b768cb9cbbdec5eee422c3c25847a'},
             'tests/reader/test_utterance_boundaries.py': {'blob': 'fdb02e33a7c6693c4745565d190aab91954550a6',
                                                           'case_count': 133,
                                                           'nodeids_sha256': 'aad2bd546d60ed2969c9c32f57d7c2e8bbe72394aa57097802ad297b999f4901'},
             'tests/storage/test_voice_profile_backup.py': {'blob': 'ee89861cc24ea33fe82bafcc9b59790f4ca2c587',
                                                            'case_count': 6,
                                                            'nodeids_sha256': '7321d9c5271019058139e9e12243a2f039d15e9d5b5b8202e36011cc7ca23e4d'},
             'tests/test_transcription_diarization.py': {'blob': 'ec73dc557fab3e43a107d0e6d0b5f80447988cf4',
                                                         'case_count': 94,
                                                         'nodeids_sha256': 'f0ffa5ec180b873aa593573d3f03e1f078005e40d29de7e05b52cb51cf96fcc0'},
             'tests/ui/test_api_connections.py': {'blob': '0b0872fd5871c0a671be2a8652d880ac3c5d6325',
                                                  'case_count': 5,
                                                  'nodeids_sha256': '785a9df68c003f3baf0caac38b56e0208c05477f4fd584acfaeee51b84627c07'},
             'tests/ui/test_api_connections_locale.py': {'blob': 'f74d4f0edb6b582f2129a0ae3c5b07778878f554',
                                                         'case_count': 18,
                                                         'nodeids_sha256': 'f68f88385550b252f0b452462249e9dde392bccbb5b459eb3b4d0bde5344b89e'},
             'tests/ui/test_audio_studio.py': {'blob': 'bea3fcf3820c2965638432f7ae2e07af03a578d0',
                                               'case_count': 47,
                                               'nodeids_sha256': '88c74ecbd449c659e48bd86637a527a22f4800c2215a23737ecb174a54cddbf3'},
             'tests/ui/test_engine_settings.py': {'blob': '04beb7660477fdb91793753e0d6a2c58cbadd78a',
                                                  'case_count': 28,
                                                  'nodeids_sha256': '26bfbbc05182914baf21e43e56631e5f2e6d4735c223ae261bcaf8e05b096cfe'},
             'tests/ui/test_managed_voice_profiles.py': {'blob': '142d0d66c15f77d8e7651ad9541861b41890bace',
                                                         'case_count': 15,
                                                         'nodeids_sha256': 'f6f5e701bee0f9da03817d211343beca30e720e20b54ff699ad6f6a02d7fda41'},
             'tests/ui/test_omnivoice_toolkit_setup.py': {'blob': '6a96fdf23fc04f9d2dbe954d2658966c89faad6a',
                                                          'case_count': 18,
                                                          'nodeids_sha256': '1e7cf05c6b8e7b3e625aeef6254a904f6423a96af0e7b836cf00a96578f51fc3'},
             'tests/ui/test_res12_save_revision.py': {'blob': '550f459c52db6d2c7ca57c8a5a2fe1d78f727ec8',
                                                      'case_count': 45,
                                                      'nodeids_sha256': '5e5a5b8acd6633eab6ed278a2bca20265e7ec95b296459fd4eaf4cb4c6ee696b'},
             'tests/ui/test_res13_engine_locale.py': {'blob': '0aae9c619f6480392db3c9acd40ab5b695fe4a66',
                                                      'case_count': 68,
                                                      'nodeids_sha256': '1942a8f04d393fb2cc30f7a2dbdba4081186cf7b9eb8383e89673b2c77997fe3'},
             'tests/ui/test_res13_engine_projection.py': {'blob': '198ace23e7f0578926ba4491a28d0fa524af5f02',
                                                          'case_count': 72,
                                                          'nodeids_sha256': '7cb03c142dc126a73d897065769cc46038f1fcf6d3f8a360284b7fd886a6b15e'},
             'tests/ui/test_res13_studio_action_locale.py': {'blob': 'f4cbd21b954769da471830d9186254c4ef5967f4',
                                                             'case_count': 23,
                                                             'nodeids_sha256': '247bab6af410823e4d6e5300ca78b20a16786d579dd42917fb70779311291312'},
             'tests/ui/test_studio_control_language.py': {'blob': '75d8462027d5a35b6efdc2909a9d1fa74e67fbe0',
                                                          'case_count': 7,
                                                          'nodeids_sha256': 'f3f085a0fded2b88bf4cb58876ebace292d12af1279ea1edeb88bd7a8c817403'}},
 'nodeids_sha256': '197ec6363bf3a1fd87ec8973af71f0ed434a4722297f9579a3044e26376c98fa',
 'paired_contracts': {'gates': {'installed': {'command_sha256': 'f21f0bda4393b0d042a89b9c7f13f7fb08b6dfb7d1c21d45189a6b5fd22f62ff',
                                              'selectors': ['tests/e2e/test_semantic_runtime.py',
                                                            'tests/e2e/test_managed_ocr_import.py',
                                                            'tests/e2e/test_epub_import.py',
                                                            'tests/reader/test_res02_long_language_route.py',
                                                            'tests/test_transcription_setup.py',
                                                            'tests/ui/test_transcription_setup.py',
                                                            'tests/ui/test_reader_localization.py',
                                                            'tests/ui/test_res13_job_control_state.py',
                                                            'tests/audio/test_engines.py',
                                                            'tests/audio/test_sapi_native_worker_admission.py',
                                                            'tests/reader/test_live_speech.py',
                                                            'tests/assistant/test_res06_concrete_sapi_voice.py',
                                                            'tests/assistant/test_resume_control_ownership.py',
                                                            'tests/assistant/test_local_assistant.py',
                                                            'tests/assistant/test_scheduling.py',
                                                            'tests/assistant/test_checkpoint_publication.py',
                                                            'tests/assistant/test_res12_owned_checkpoint.py',
                                                            'tests/assistant/test_state_validation.py',
                                                            'tests/research/test_academic_library.py',
                                                            'tests/research/test_bibtex_import.py',
                                                            'tests/research/test_academic_editions.py',
                                                            'tests/citations/test_bibliography_workbench.py',
                                                            'tests/citations/test_custom_workbench.py',
                                                            'tests/audio/test_media_verification_coherence.py',
                                                            'tests/audio/test_res12_media_graph.py',
                                                            'tests/audio/test_res12_media_recovery.py',
                                                            'tests/test_res08_portable_media_names.py',
                                                            'tests/storage/test_media_conversion_backup.py',
                                                            'tests/test_res08_read_cancellation.py',
                                                            'tests/assistant/test_res09_chunk_separators.py',
                                                            'tests/assistant/test_res09_join_consumers.py',
                                                            'tests/assistant/test_res09_runtime_probe.py',
                                                            'tests/assistant/test_res09_probe_export_binding.py',
                                                            'tests/assistant/test_res09_cli_boundaries.py',
                                                            'tests/assistant/test_res09_export_payload_integrity.py',
                                                            'tests/assistant/test_res09_export_folder_binding.py',
                                                            'tests/assistant/test_res09_structured_export_cancellation.py',
                                                            'tests/assistant/test_res09_inventory_case_boundaries.py',
                                                            'tests/assistant/test_res09_literal_reconciliation.py',
                                                            'tests/assistant/test_res09_local_detection_receipts.py',
                                                            'tests/assistant/test_res09_inline_literals.py',
                                                            'tests/assistant/test_translation_markdown_boundaries.py',
                                                            'tests/assistant/test_res09_section_receipts.py',
                                                            'tests/assistant/test_translation_local_wire.py',
                                                            'tests/assistant/test_translation.py',
                                                            'tests/assistant/test_translation_advanced.py',
                                                            'tests/assistant/test_translation_structure.py',
                                                            'tests/assistant/test_res09_structure_job_compatibility.py',
                                                            'tests/assistant/test_res09_resume_admission.py',
                                                            'tests/storage/test_translation_structure_backup.py',
                                                            'tests/ui/test_translation_locale.py',
                                                            'tests/ui/test_res15_translation_lifecycle.py',
                                                            'tests/packaging/test_incremental_backup_native_probe.py',
                                                            'tests/audio/test_res03_render_stop.py',
                                                            'tests/audio/test_res03_book_error_receipts.py',
                                                            'tests/audio/test_book_cli.py',
                                                            'tests/ui/test_book_batch_dialog.py',
                                                            'tests/audio/test_res03_batch_run.py',
                                                            'tests/audio/test_res03_batch_stop.py',
                                                            'tests/audio/test_book_batch.py',
                                                            'tests/audio/test_res03_book_admission.py',
                                                            'tests/ui/test_desktop_handlers.py',
                                                            'tests/extract/test_document_formats_text.py',
                                                            'tests/extract/test_document_formats_xml.py',
                                                            'tests/citations/test_pdf_review_attestation.py',
                                                            'tests/ui/test_res13_keyboard_refresh_guide.py',
                                                            'tests/ui/test_res13_job_status_locale.py',
                                                            'tests/packaging/test_installed_bulk_qualification.py',
                                                            'tests/audio/test_res08_matroska_extent.py',
                                                            'tests/audio/test_res08_avi_extent.py',
                                                            'tests/audio/test_sapi4_contract.py',
                                                            'tests/ui/test_sapi4_setup.py',
                                                            'tests/ui/test_engine_settings.py',
                                                            'tests/ui/test_res02_voice_status.py',
                                                            'tests/ui/test_res13_engine_locale.py',
                                                            'tests/ui/test_res13_engine_projection.py',
                                                            'tests/audio/test_engine_profiles.py',
                                                            'tests/audio/test_model_manifest.py',
                                                            'tests/ui/test_transcription_dialog.py',
                                                            'tests/audio/test_res02_engine_unavailable_status.py',
                                                            'tests/ui/test_res13_sapi4_accessible_names.py',
                                                            'tests/packaging/test_sapi4_native_abi.py',
                                                            'tests/audio/test_clip_consolidation.py',
                                                            'tests/audio/test_res04_consolidation_receipt_bounds.py',
                                                            'tests/audio/test_res01_named_openvoice_output_authority.py',
                                                            'tests/ingest/test_res12_catalog_acknowledgement.py',
                                                            'tests/ingest/test_res12_catalog_postcheck.py',
                                                            'tests/ingest/test_res12_catalog_publication_recovery.py',
                                                            'tests/ingest/test_res12_terminal_receipt.py',
                                                            'tests/storage/test_res12_storage_transaction_owners.py',
                                                            'tests/ingest/test_res12_ingest_journal_owners.py',
                                                            'tests/storage/test_res12_revision_savepoint_owners.py',
                                                            'tests/ingest/test_res12_sqlite_commit_death.py',
                                                            'tests/ingest/test_res12_catalog_commit.py',
                                                            'tests/ingest/test_res12_catalog_commit_receipt.py',
                                                            'tests/ingest/test_res12_post_commit_validation.py',
                                                            'tests/ingest/test_res12_retained_verifier_readers.py',
                                                            'tests/ingest/test_res12_catalog_publisher_receipt.py',
                                                            'tests/ingest/test_res12_catalog_commit_ack.py',
                                                            'tests/ingest/test_streamed_ingest.py',
                                                            'tests/ingest/test_terminal_replay_registration.py',
                                                            'tests/ingest/test_application_atomic_gate.py',
                                                            'tests/ingest/test_pipeline.py',
                                                            'tests/ingest/test_import_replay_identity.py',
                                                            'tests/ingest/test_large_source_profiles.py',
                                                            'tests/ingest/test_canonical_publication_binding.py',
                                                            'tests/ingest/test_res10_txt_checkpoint_source.py',
                                                            'tests/ingest/test_res10_checkpoint_canonical.py',
                                                            'tests/ingest/test_txt_replay_registration.py',
                                                            'tests/storage/test_revisions.py',
                                                            'tests/ingest/test_worker_publication_boundary.py',
                                                            'tests/ingest/test_publication_config_compatibility.py',
                                                            'tests/storage/test_res12_outer_transaction_owners.py',
                                                            'tests/assistant/test_res06_inspection_identity.py',
                                                            'tests/audio/test_res03_dialogue_playback_settlement.py',
                                                            'tests/e2e/test_google_translation_v3.py',
                                                            'tests/ui/test_res09_dialog_admission.py',
                                                            'tests/audio/test_res03_landmark_cancel.py',
                                                            'tests/reader/test_res02_reading_state_cancel.py',
                                                            'tests/test_transcription_quality.py',
                                                            'tests/test_res07_minimum_edit_trace.py',
                                                            'tests/test_transcription_subtitles.py',
                                                            'tests/test_transcription_subtitle_safety.py',
                                                            'tests/test_res07_word_review_control.py',
                                                            'tests/test_res07_unicode_word_review.py',
                                                            'tests/test_transcription_service.py',
                                                            'tests/audio/test_pcm_windows_source.py',
                                                            'tests/test_supplied_asr_v43_bridge.py',
                                                            'tests/audio/test_omnivoice_output_authority.py',
                                                            'tests/audio/test_native_stream_cleanup.py',
                                                            'tests/ui/test_res07_transcription_progress_delivery.py',
                                                            'tests/ui/test_transcription_dialog_language.py',
                                                            'tests/ui/test_res07_session_guards.py',
                                                            'scripts/qualification/res07/test_product_diarization_probe.py',
                                                            'scripts/qualification/res07/test_product_smoke_matrix.py',
                                                            'scripts/qualification/res07/test_score_observation.py',
                                                            'tests/assistant/test_canonical_backup.py',
                                                            'tests/assistant/test_dialog_lifecycle.py',
                                                            'tests/assistant/test_execution_deadline.py',
                                                            'tests/assistant/test_production_bridge.py',
                                                            'tests/assistant/test_res06_artifact_receipts.py',
                                                            'tests/assistant/test_res06_completion_marker.py',
                                                            'tests/assistant/test_res06_local_director_piper.py',
                                                            'tests/assistant/test_res06_local_path_prefix.py',
                                                            'tests/assistant/test_res06_review_voice_binding.py',
                                                            'tests/assistant/test_res06_studio_snapshot_boundary.py',
                                                            'tests/assistant/test_res06_submit_snapshot.py',
                                                            'tests/assistant/test_res06_voice_result_budget.py',
                                                            'tests/assistant/test_res06_workflow_batch_budget.py',
                                                            'tests/assistant/test_res09_autolink_literals.py',
                                                            'tests/assistant/test_res09_plain_identifiers.py',
                                                            'tests/assistant/test_res09_qwen_control_preflight.py',
                                                            'tests/assistant/test_res09_qwen_receipt_json.py',
                                                            'tests/assistant/test_scheduling_cli.py',
                                                            'tests/assistant/test_scheduling_handlers.py',
                                                            'tests/assistant/test_translation_checkpoint_validation.py',
                                                            'tests/assistant/test_typed_local_tools.py',
                                                            'tests/audio/test_book_plans.py',
                                                            'tests/audio/test_kx47_input_cancellation.py',
                                                            'tests/audio/test_kx47_voice_profile.py',
                                                            'tests/audio/test_media_conversion.py',
                                                            'tests/audio/test_music_directions.py',
                                                            'tests/audio/test_omnivoice_runtime_union.py',
                                                            'tests/audio/test_omnivoice_worker_admission.py',
                                                            'tests/audio/test_openvoice_admission_boundaries.py',
                                                            'tests/audio/test_openvoice_cancel.py',
                                                            'tests/audio/test_openvoice_direct_semantics.py',
                                                            'tests/audio/test_openvoice_npz_dispatch.py',
                                                            'tests/audio/test_openvoice_pcm_output.py',
                                                            'tests/audio/test_openvoice_reference_signal.py',
                                                            'tests/audio/test_publication.py',
                                                            'tests/audio/test_res01_ci_scope.py',
                                                            'tests/audio/test_res01_direct_stage_authority.py',
                                                            'tests/audio/test_res01_named_manifest_authority.py',
                                                            'tests/audio/test_res01_named_publication.py',
                                                            'tests/audio/test_res01_omnivoice_avx2_guard.py',
                                                            'tests/audio/test_res01_omnivoice_reference_abi.py',
                                                            'tests/audio/test_res01_portable_receipt.py',
                                                            'tests/audio/test_res01_voice_final_admission.py',
                                                            'tests/audio/test_res03_book_dispatch_stop.py',
                                                            'tests/audio/test_res03_dialogue_admission.py',
                                                            'tests/audio/test_res03_dialogue_pcm_binding.py',
                                                            'tests/audio/test_res03_dialogue_range_cancel.py',
                                                            'tests/audio/test_res03_literal_silent_publication.py',
                                                            'tests/audio/test_res03_marker_receipt_integration.py',
                                                            'tests/audio/test_res03_publication_verify_boundary.py',
                                                            'tests/audio/test_res03_retained_asset_review.py',
                                                            'tests/audio/test_res03_utf8_plan_admission.py',
                                                            'tests/audio/test_res05_musicgen_preflight.py',
                                                            'tests/audio/test_res08_device_buffers.py',
                                                            'tests/audio/test_res08_device_size_receipt.py',
                                                            'tests/audio/test_res12_chunk_recovery.py',
                                                            'tests/audio/test_res12_production_journal_failure.py',
                                                            'tests/audio/test_res12_production_stage_failure.py',
                                                            'tests/audio/test_res12_restore_tree_integrity.py',
                                                            'tests/audio/test_voiceworkshop_complete_pcm.py',
                                                            'tests/audio/test_voiceworkshop_contour_seal.py',
                                                            'tests/catalog/test_epub_metadata.py',
                                                            'tests/catalog/test_metadata_preview.py',
                                                            'tests/conversion/test_conversion.py',
                                                            'tests/conversion/test_selected_adapters.py',
                                                            'tests/e2e/test_google_translation_gateway.py',
                                                            'tests/e2e/test_provider_gateway.py',
                                                            'tests/e2e/test_provider_transport_contract.py',
                                                            'tests/e2e/test_res14_http_response_framing.py',
                                                            'tests/extract/test_ocr_orientation_cancellation.py',
                                                            'tests/extract/test_res10_eml_effective_charset.py',
                                                            'tests/extract/test_res10_native_inventory_delimiters.py',
                                                            'tests/extract/test_res10_orientation_layout.py',
                                                            'tests/extract/test_res10_pinned_staged_readback.py',
                                                            'tests/ingest/test_scan_pagination.py',
                                                            'tests/packaging/test_ci_check.py',
                                                            'tests/packaging/test_delivery_archive.py',
                                                            'tests/packaging/test_local_private_qualification.py',
                                                            'tests/packaging/test_omnivoice_cpu_setup.py',
                                                            'tests/packaging/test_owner_delivery_assembly.py',
                                                            'tests/packaging/test_res14_https_workflow_admission.py',
                                                            'tests/packaging/test_res14_staged_wheel_runtime.py',
                                                            'tests/packaging/test_source_wheel.py',
                                                            'tests/packaging/test_windows_bundle.py',
                                                            'tests/reader/test_reading_desk.py',
                                                            'tests/reader/test_reading_state.py',
                                                            'tests/security/test_controller.py',
                                                            'tests/security/test_managed_registration.py',
                                                            'tests/security/test_res12_retained_lease_maintenance.py',
                                                            'tests/security/test_res14_cached_metadata_limits.py',
                                                            'tests/security/test_res14_download_identity.py',
                                                            'tests/security/test_res14_real_tuf_roles.py',
                                                            'tests/security/test_res14_release_review_binding.py',
                                                            'tests/security/test_res14_update_commit_authority.py',
                                                            'tests/security/test_res14_update_path_identity.py',
                                                            'tests/security/test_schema_transition_health.py',
                                                            'tests/security/test_updates.py',
                                                            'tests/storage/test_incremental_backup_cli.py',
                                                            'tests/storage/test_incremental_media_cancellation.py',
                                                            'tests/storage/test_library_backup.py',
                                                            'tests/sync/test_cli.py',
                                                            'tests/sync/test_complete_state.py',
                                                            'tests/sync/test_media_cancellation.py',
                                                            'tests/sync/test_res12_portable_pending_binding.py',
                                                            'tests/sync/test_service.py',
                                                            'tests/sync/test_service_commit_boundaries.py',
                                                            'tests/test_res06_effect_handoff.py',
                                                            'tests/test_res06_studio_result_callback.py',
                                                            'tests/test_res06_studio_result_reopen.py',
                                                            'tests/test_res08_legacy_final_cancel.py',
                                                            'tests/test_res12_resource_boundaries.py',
                                                            'tests/test_res12_retained_legacy_leases.py',
                                                            'tests/test_res13_publication_dialog.py',
                                                            'tests/test_translation_cli.py',
                                                            'tests/ui/test_accessible_edit_name.py',
                                                            'tests/ui/test_audio_native_probe_policy.py',
                                                            'tests/ui/test_desktop_evidence_jobs.py',
                                                            'tests/ui/test_desktop_query_jobs.py',
                                                            'tests/ui/test_incremental_backup_dialog.py',
                                                            'tests/ui/test_keyboard_manager.py',
                                                            'tests/ui/test_library_lifecycle.py',
                                                            'tests/ui/test_literal_static_text.py',
                                                            'tests/ui/test_media_conversion.py',
                                                            'tests/ui/test_nvda_acceptance_evidence.py',
                                                            'tests/ui/test_nvda_audio_sidecar.py',
                                                            'tests/ui/test_nvda_distribution_admission.py',
                                                            'tests/ui/test_nvda_feed_integration.py',
                                                            'tests/ui/test_nvda_installed_research.py',
                                                            'tests/ui/test_nvda_owned_research.py',
                                                            'tests/ui/test_nvda_pcm_observer.py',
                                                            'tests/ui/test_nvda_portable_setup.py',
                                                            'tests/ui/test_nvda_probe_contracts.py',
                                                            'tests/ui/test_nvda_process_ownership.py',
                                                            'tests/ui/test_nvda_source_origin.py',
                                                            'tests/ui/test_nvda_wasapi_binding.py',
                                                            'tests/ui/test_portable_sync.py',
                                                            'tests/ui/test_productivity.py',
                                                            'tests/ui/test_res01_reference_review_ui.py',
                                                            'tests/ui/test_res03_recovery_ownership.py',
                                                            'tests/ui/test_res13_assistant_shell_locale.py',
                                                            'tests/ui/test_res13_cancel_feedback.py',
                                                            'tests/ui/test_res13_catalog_locale.py',
                                                            'tests/ui/test_res13_desktop_status_locale.py',
                                                            'tests/ui/test_res13_dynamic_menu_registration.py',
                                                            'tests/ui/test_res13_kx47_registration_locale.py',
                                                            'tests/ui/test_res13_literal_edit_name.py',
                                                            'tests/ui/test_save_all.py',
                                                            'tests/ui/test_save_all_current_drafts.py',
                                                            'tests/ui/test_save_all_receipt_delivery.py',
                                                            'tests/ui/test_translation_advanced.py',
                                                            'tests/ui/test_translation_dialog.py',
                                                            'tests/ui/test_translation_structure.py',
                                                            'tests/ui/test_windows_audio_session_observer.py',
                                                            'tests/ui/test_windows_render_endpoints.py',
                                                            'tests/ui/test_windows_wasapi_capture.py',
                                                            'tests/assistant/test_res06_cross_receipt.py',
                                                            'tests/reader/test_res02_desk_admission.py',
                                                            'tests/audio/test_res04_stage_output_set.py',
                                                            'tests/audio/test_res04_completed_output_set.py',
                                                            'tests/audio/test_res03_retained_stop.py',
                                                            'tests/audio/test_res03_export_control.py',
                                                            'tests/audio/test_res04_strict_completion_stop.py',
                                                            'tests/audio/test_res03_snapshot_content_authority.py',
                                                            'tests/audio/test_res03_content_stop_forwarding.py',
                                                            'tests/assistant/test_library_search_pages.py',
                                                            'tests/search/test_res11_large_catalog_complete.py',
                                                            'tests/assistant/test_res06_modal_proposal_authority.py',
                                                            'tests/assistant/test_res06_review_display_controls.py',
                                                            'tests/assistant/test_res06_strict_plan_clarification_receiver.py',
                                                            'tests/assistant/test_res06_voice_availability.py',
                                                            'tests/assistant/test_res06_voice_review_metadata.py',
                                                            'tests/audio/test_bounded_seek.py',
                                                            'tests/audio/test_clip_render.py',
                                                            'tests/audio/test_res03_export_receipt_identity.py',
                                                            'tests/audio/test_res04_implicit_clip_identity.py',
                                                            'tests/audio/test_res04_loudness_measurement.py',
                                                            'tests/audio/test_res05_acestep_weight_preflight.py',
                                                            'tests/audio/test_res05_musicgen_strict_receipt.py',
                                                            'tests/audio/test_res05_neural_checkpoint_revision.py',
                                                            'tests/audio/test_res08_adts_partial_id3.py',
                                                            'tests/audio/test_res08_repeat_arming.py',
                                                            'tests/audio/test_res12_cache_final_digest.py',
                                                            'tests/audio/test_res12_cache_native_stamps.py',
                                                            'tests/e2e/test_streamed_import_cli.py',
                                                            'tests/extract/test_runtime_identity.py',
                                                            'tests/storage/test_res12_combined_final_settlement.py',
                                                            'tests/storage/test_res12_library_digest_settlement.py',
                                                            'tests/storage/test_res12_library_final_native_stamps.py',
                                                            'tests/storage/test_res12_pending_digest_settlement.py',
                                                            'tests/storage/test_res12_pending_final_native_stamps.py',
                                                            'tests/ui/test_transcription_subtitle_editor.py',
                                                            'tests/audio/test_res12_cache_io_failure.py',
                                                            'tests/audio/test_res12_snapshot_native_stamp.py',
                                                            'tests/packaging/test_res15_check_junit.py',
                                                            'tests/packaging/test_res15_strict_lifecycle.py',
                                                            'tests/audio/test_res08_output_metadata.py',
                                                            'tests/audio/test_res08_output_metadata_real.py',
                                                            'tests/extract/test_res10_html_admission.py',
                                                            'tests/extract/test_res10_mime_admission.py',
                                                            'tests/ui/test_res13_query_locale.py',
                                                            'tests/test_res08_prepare_cancellation.py'],
                                              'step_name': 'Exercise installed native desktop and '
                                                           'real local runtime with egress blocked',
                                              'step_sha256': 'ac2fb41aa1eb4a1d04b6e37d338e1a9aca072e5869d97a958a4229ac538db51d'},
                                'source': {'command_sha256': '2cac86615aaa4d52d10cec2205dfdaee5cf0ef8cb826990f88cf429e2e7ebc5a',
                                           'selectors': ['tests/packaging/test_owner_delivery_assembly.py',
                                                         'tests/packaging/test_local_install_setup.py',
                                                         'tests/packaging/test_delivery_archive.py',
                                                         'tests/packaging/test_res14_runtime_transfer_rights.py',
                                                         'tests/packaging/test_windows_bundle.py',
                                                         'tests/packaging/test_native_launcher_bundle.py',
                                                         'tests/test_transcription_setup.py',
                                                         'tests/ui/test_transcription_setup.py',
                                                         'tests/ui/test_reader_localization.py',
                                                         'tests/ui/test_native_nvda_research_keyboard.py',
                                                         'tests/ui/test_nvda_portable_setup.py',
                                                         'tests/ui/test_res13_job_control_state.py',
                                                         'tests/packaging/test_source_wheel.py',
                                                         'tests/e2e/test_search_operation_budget.py',
                                                         'tests/audio/test_dordiai_native_child.py',
                                                         'tests/packaging/test_launcher_command_routing.py',
                                                         'tests/packaging/test_installer_command_help.py',
                                                         'tests/assistant/test_resume_control_ownership.py',
                                                         'tests/assistant/test_local_assistant.py',
                                                         'tests/assistant/test_scheduling.py',
                                                         'tests/assistant/test_checkpoint_publication.py',
                                                         'tests/assistant/test_res12_owned_checkpoint.py',
                                                         'tests/assistant/test_state_validation.py',
                                                         'tests/research/test_academic_library.py',
                                                         'tests/research/test_bibtex_import.py',
                                                         'tests/research/test_academic_editions.py',
                                                         'tests/citations/test_bibliography_workbench.py',
                                                         'tests/citations/test_custom_workbench.py',
                                                         'tests/assistant/test_res09_chunk_separators.py',
                                                         'tests/assistant/test_res09_join_consumers.py',
                                                         'tests/assistant/test_res09_runtime_probe.py',
                                                         'tests/assistant/test_res09_probe_export_binding.py',
                                                         'tests/assistant/test_res09_cli_boundaries.py',
                                                         'tests/assistant/test_res09_export_payload_integrity.py',
                                                         'tests/assistant/test_res09_export_folder_binding.py',
                                                         'tests/assistant/test_res09_structured_export_cancellation.py',
                                                         'tests/assistant/test_res09_inventory_case_boundaries.py',
                                                         'tests/assistant/test_res09_literal_reconciliation.py',
                                                         'tests/assistant/test_res09_local_detection_receipts.py',
                                                         'tests/assistant/test_res09_inline_literals.py',
                                                         'tests/assistant/test_translation_markdown_boundaries.py',
                                                         'tests/assistant/test_res09_section_receipts.py',
                                                         'tests/assistant/test_translation_local_wire.py',
                                                         'tests/assistant/test_translation.py',
                                                         'tests/assistant/test_translation_advanced.py',
                                                         'tests/assistant/test_translation_structure.py',
                                                         'tests/assistant/test_res09_structure_job_compatibility.py',
                                                         'tests/assistant/test_res09_resume_admission.py',
                                                         'tests/storage/test_translation_structure_backup.py',
                                                         'tests/ui/test_translation_locale.py',
                                                         'tests/ui/test_res15_translation_lifecycle.py',
                                                         'tests/packaging/test_incremental_backup_native_probe.py',
                                                         'tests/ui/test_desktop_handlers.py',
                                                         'tests/extract/test_document_formats_text.py',
                                                         'tests/extract/test_document_formats_xml.py',
                                                         'tests/citations/test_pdf_review_attestation.py',
                                                         'tests/ui/test_res13_keyboard_refresh_guide.py',
                                                         'tests/ui/test_res13_job_status_locale.py',
                                                         'tests/packaging/test_installed_bulk_qualification.py',
                                                         'tests/packaging/test_res14_staged_wheel_runtime.py',
                                                         'tests/ingest/test_res12_catalog_acknowledgement.py',
                                                         'tests/ingest/test_res12_catalog_postcheck.py',
                                                         'tests/ingest/test_res12_catalog_publication_recovery.py',
                                                         'tests/ingest/test_res12_terminal_receipt.py',
                                                         'tests/storage/test_res12_storage_transaction_owners.py',
                                                         'tests/ingest/test_res12_ingest_journal_owners.py',
                                                         'tests/storage/test_res12_revision_savepoint_owners.py',
                                                         'tests/ingest/test_res12_sqlite_commit_death.py',
                                                         'tests/packaging/test_ci_check.py',
                                                         'tests/packaging/test_ci_check_spawn_origins.py',
                                                         'tests/ingest/test_res12_catalog_commit.py',
                                                         'tests/ingest/test_res12_catalog_commit_receipt.py',
                                                         'tests/ingest/test_res12_post_commit_validation.py',
                                                         'tests/ingest/test_res12_retained_verifier_readers.py',
                                                         'tests/ingest/test_res12_catalog_publisher_receipt.py',
                                                         'tests/ingest/test_res12_catalog_commit_ack.py',
                                                         'tests/ingest/test_streamed_ingest.py',
                                                         'tests/ingest/test_terminal_replay_registration.py',
                                                         'tests/ingest/test_application_atomic_gate.py',
                                                         'tests/ingest/test_pipeline.py',
                                                         'tests/ingest/test_import_replay_identity.py',
                                                         'tests/ingest/test_large_source_profiles.py',
                                                         'tests/ingest/test_canonical_publication_binding.py',
                                                         'tests/ingest/test_res10_txt_checkpoint_source.py',
                                                         'tests/ingest/test_res10_checkpoint_canonical.py',
                                                         'tests/ingest/test_txt_replay_registration.py',
                                                         'tests/storage/test_revisions.py',
                                                         'tests/ingest/test_worker_publication_boundary.py',
                                                         'tests/ingest/test_publication_config_compatibility.py',
                                                         'tests/storage/test_res12_outer_transaction_owners.py',
                                                         'tests/assistant/test_res06_inspection_identity.py',
                                                         'tests/audio/test_res03_dialogue_playback_settlement.py',
                                                         'tests/e2e/test_google_translation_v3.py',
                                                         'tests/ui/test_res09_dialog_admission.py',
                                                         'tests/audio/test_res03_landmark_cancel.py',
                                                         'tests/reader/test_res02_reading_state_cancel.py',
                                                         'tests/storage/test_media_conversion_backup.py',
                                                         'tests/test_transcription_quality.py',
                                                         'tests/test_res07_minimum_edit_trace.py',
                                                         'tests/ui/test_transcription_dialog.py',
                                                         'tests/test_transcription_subtitles.py',
                                                         'tests/test_transcription_subtitle_safety.py',
                                                         'tests/test_res07_word_review_control.py',
                                                         'tests/test_res07_unicode_word_review.py',
                                                         'tests/test_transcription_service.py',
                                                         'tests/ui/test_res07_transcription_progress_delivery.py',
                                                         'tests/ui/test_transcription_dialog_language.py',
                                                         'tests/ui/test_res07_session_guards.py',
                                                         'scripts/qualification/res07/test_product_diarization_probe.py',
                                                         'scripts/qualification/res07/test_product_smoke_matrix.py',
                                                         'scripts/qualification/res07/test_score_observation.py',
                                                         'tests/assistant/test_canonical_backup.py',
                                                         'tests/assistant/test_dialog_lifecycle.py',
                                                         'tests/assistant/test_execution_deadline.py',
                                                         'tests/assistant/test_production_bridge.py',
                                                         'tests/assistant/test_res06_artifact_receipts.py',
                                                         'tests/assistant/test_res06_completion_marker.py',
                                                         'tests/assistant/test_res06_local_director_piper.py',
                                                         'tests/assistant/test_res06_local_path_prefix.py',
                                                         'tests/assistant/test_res06_review_voice_binding.py',
                                                         'tests/assistant/test_res06_studio_snapshot_boundary.py',
                                                         'tests/assistant/test_res06_submit_snapshot.py',
                                                         'tests/assistant/test_res06_voice_result_budget.py',
                                                         'tests/assistant/test_res06_workflow_batch_budget.py',
                                                         'tests/assistant/test_res09_autolink_literals.py',
                                                         'tests/assistant/test_res09_plain_identifiers.py',
                                                         'tests/assistant/test_res09_qwen_control_preflight.py',
                                                         'tests/assistant/test_res09_qwen_receipt_json.py',
                                                         'tests/assistant/test_scheduling_cli.py',
                                                         'tests/assistant/test_scheduling_handlers.py',
                                                         'tests/assistant/test_translation_checkpoint_validation.py',
                                                         'tests/assistant/test_typed_local_tools.py',
                                                         'tests/audio/test_book_plans.py',
                                                         'tests/audio/test_kx47_input_cancellation.py',
                                                         'tests/audio/test_kx47_voice_profile.py',
                                                         'tests/audio/test_media_conversion.py',
                                                         'tests/audio/test_music_directions.py',
                                                         'tests/audio/test_omnivoice_runtime_union.py',
                                                         'tests/audio/test_omnivoice_worker_admission.py',
                                                         'tests/audio/test_openvoice_admission_boundaries.py',
                                                         'tests/audio/test_openvoice_cancel.py',
                                                         'tests/audio/test_openvoice_direct_semantics.py',
                                                         'tests/audio/test_openvoice_npz_dispatch.py',
                                                         'tests/audio/test_openvoice_pcm_output.py',
                                                         'tests/audio/test_openvoice_reference_signal.py',
                                                         'tests/audio/test_publication.py',
                                                         'tests/audio/test_res01_ci_scope.py',
                                                         'tests/audio/test_res01_direct_stage_authority.py',
                                                         'tests/audio/test_res01_named_manifest_authority.py',
                                                         'tests/audio/test_res01_named_publication.py',
                                                         'tests/audio/test_res01_omnivoice_avx2_guard.py',
                                                         'tests/audio/test_res01_omnivoice_reference_abi.py',
                                                         'tests/audio/test_res01_portable_receipt.py',
                                                         'tests/audio/test_res01_voice_final_admission.py',
                                                         'tests/audio/test_res03_book_dispatch_stop.py',
                                                         'tests/audio/test_res03_dialogue_admission.py',
                                                         'tests/audio/test_res03_dialogue_pcm_binding.py',
                                                         'tests/audio/test_res03_dialogue_range_cancel.py',
                                                         'tests/audio/test_res03_literal_silent_publication.py',
                                                         'tests/audio/test_res03_marker_receipt_integration.py',
                                                         'tests/audio/test_res03_publication_verify_boundary.py',
                                                         'tests/audio/test_res03_retained_asset_review.py',
                                                         'tests/audio/test_res03_utf8_plan_admission.py',
                                                         'tests/audio/test_res05_musicgen_preflight.py',
                                                         'tests/audio/test_res08_device_buffers.py',
                                                         'tests/audio/test_res08_device_size_receipt.py',
                                                         'tests/audio/test_res12_chunk_recovery.py',
                                                         'tests/audio/test_res12_production_journal_failure.py',
                                                         'tests/audio/test_res12_production_stage_failure.py',
                                                         'tests/audio/test_res12_restore_tree_integrity.py',
                                                         'tests/audio/test_voiceworkshop_complete_pcm.py',
                                                         'tests/audio/test_voiceworkshop_contour_seal.py',
                                                         'tests/catalog/test_epub_metadata.py',
                                                         'tests/catalog/test_metadata_preview.py',
                                                         'tests/conversion/test_conversion.py',
                                                         'tests/conversion/test_selected_adapters.py',
                                                         'tests/e2e/test_google_translation_gateway.py',
                                                         'tests/e2e/test_provider_gateway.py',
                                                         'tests/e2e/test_provider_transport_contract.py',
                                                         'tests/e2e/test_res14_http_response_framing.py',
                                                         'tests/extract/test_ocr_orientation_cancellation.py',
                                                         'tests/extract/test_res10_eml_effective_charset.py',
                                                         'tests/extract/test_res10_native_inventory_delimiters.py',
                                                         'tests/extract/test_res10_orientation_layout.py',
                                                         'tests/extract/test_res10_pinned_staged_readback.py',
                                                         'tests/ingest/test_scan_pagination.py',
                                                         'tests/packaging/test_local_private_qualification.py',
                                                         'tests/packaging/test_omnivoice_cpu_setup.py',
                                                         'tests/packaging/test_res14_https_workflow_admission.py',
                                                         'tests/reader/test_reading_desk.py',
                                                         'tests/reader/test_reading_state.py',
                                                         'tests/security/test_controller.py',
                                                         'tests/security/test_managed_registration.py',
                                                         'tests/security/test_res12_retained_lease_maintenance.py',
                                                         'tests/security/test_res14_cached_metadata_limits.py',
                                                         'tests/security/test_res14_download_identity.py',
                                                         'tests/security/test_res14_real_tuf_roles.py',
                                                         'tests/security/test_res14_release_review_binding.py',
                                                         'tests/security/test_res14_update_commit_authority.py',
                                                         'tests/security/test_res14_update_path_identity.py',
                                                         'tests/security/test_schema_transition_health.py',
                                                         'tests/security/test_updates.py',
                                                         'tests/storage/test_incremental_backup_cli.py',
                                                         'tests/storage/test_incremental_media_cancellation.py',
                                                         'tests/storage/test_library_backup.py',
                                                         'tests/sync/test_cli.py',
                                                         'tests/sync/test_complete_state.py',
                                                         'tests/sync/test_media_cancellation.py',
                                                         'tests/sync/test_res12_portable_pending_binding.py',
                                                         'tests/sync/test_service.py',
                                                         'tests/sync/test_service_commit_boundaries.py',
                                                         'tests/test_res06_effect_handoff.py',
                                                         'tests/test_res06_studio_result_callback.py',
                                                         'tests/test_res06_studio_result_reopen.py',
                                                         'tests/test_res08_legacy_final_cancel.py',
                                                         'tests/test_res12_resource_boundaries.py',
                                                         'tests/test_res12_retained_legacy_leases.py',
                                                         'tests/test_res13_publication_dialog.py',
                                                         'tests/test_translation_cli.py',
                                                         'tests/ui/test_accessible_edit_name.py',
                                                         'tests/ui/test_audio_native_probe_policy.py',
                                                         'tests/ui/test_desktop_evidence_jobs.py',
                                                         'tests/ui/test_desktop_query_jobs.py',
                                                         'tests/ui/test_incremental_backup_dialog.py',
                                                         'tests/ui/test_keyboard_manager.py',
                                                         'tests/ui/test_library_lifecycle.py',
                                                         'tests/ui/test_literal_static_text.py',
                                                         'tests/ui/test_media_conversion.py',
                                                         'tests/ui/test_nvda_acceptance_evidence.py',
                                                         'tests/ui/test_nvda_audio_sidecar.py',
                                                         'tests/ui/test_nvda_distribution_admission.py',
                                                         'tests/ui/test_nvda_feed_integration.py',
                                                         'tests/ui/test_nvda_installed_research.py',
                                                         'tests/ui/test_nvda_owned_research.py',
                                                         'tests/ui/test_nvda_pcm_observer.py',
                                                         'tests/ui/test_nvda_probe_contracts.py',
                                                         'tests/ui/test_nvda_process_ownership.py',
                                                         'tests/ui/test_nvda_source_origin.py',
                                                         'tests/ui/test_nvda_wasapi_binding.py',
                                                         'tests/ui/test_portable_sync.py',
                                                         'tests/ui/test_productivity.py',
                                                         'tests/ui/test_res01_reference_review_ui.py',
                                                         'tests/ui/test_res03_recovery_ownership.py',
                                                         'tests/ui/test_res13_assistant_shell_locale.py',
                                                         'tests/ui/test_res13_cancel_feedback.py',
                                                         'tests/ui/test_res13_catalog_locale.py',
                                                         'tests/ui/test_res13_desktop_status_locale.py',
                                                         'tests/ui/test_res13_dynamic_menu_registration.py',
                                                         'tests/ui/test_res13_kx47_registration_locale.py',
                                                         'tests/ui/test_res13_literal_edit_name.py',
                                                         'tests/ui/test_save_all.py',
                                                         'tests/ui/test_save_all_current_drafts.py',
                                                         'tests/ui/test_save_all_receipt_delivery.py',
                                                         'tests/ui/test_translation_advanced.py',
                                                         'tests/ui/test_translation_dialog.py',
                                                         'tests/ui/test_translation_structure.py',
                                                         'tests/ui/test_windows_audio_session_observer.py',
                                                         'tests/ui/test_windows_render_endpoints.py',
                                                         'tests/ui/test_windows_wasapi_capture.py',
                                                         'tests/assistant/test_res06_cross_receipt.py',
                                                         'tests/reader/test_res02_desk_admission.py',
                                                         'tests/audio/test_res04_stage_output_set.py',
                                                         'tests/audio/test_res04_completed_output_set.py',
                                                         'tests/audio/test_res03_retained_stop.py',
                                                         'tests/audio/test_res03_render_stop.py',
                                                         'tests/audio/test_res03_export_control.py',
                                                         'tests/audio/test_book_batch.py',
                                                         'tests/audio/test_res04_strict_completion_stop.py',
                                                         'tests/audio/test_res03_snapshot_content_authority.py',
                                                         'tests/audio/test_res03_content_stop_forwarding.py',
                                                         'tests/assistant/test_library_search_pages.py',
                                                         'tests/search/test_res11_large_catalog_complete.py',
                                                         'tests/assistant/test_res06_modal_proposal_authority.py',
                                                         'tests/assistant/test_res06_review_display_controls.py',
                                                         'tests/assistant/test_res06_strict_plan_clarification_receiver.py',
                                                         'tests/assistant/test_res06_voice_availability.py',
                                                         'tests/assistant/test_res06_voice_review_metadata.py',
                                                         'tests/audio/test_bounded_seek.py',
                                                         'tests/audio/test_clip_render.py',
                                                         'tests/audio/test_res03_export_receipt_identity.py',
                                                         'tests/audio/test_res04_implicit_clip_identity.py',
                                                         'tests/audio/test_res04_loudness_measurement.py',
                                                         'tests/audio/test_res05_acestep_weight_preflight.py',
                                                         'tests/audio/test_res05_musicgen_strict_receipt.py',
                                                         'tests/audio/test_res05_neural_checkpoint_revision.py',
                                                         'tests/audio/test_res08_adts_partial_id3.py',
                                                         'tests/audio/test_res08_repeat_arming.py',
                                                         'tests/audio/test_res12_cache_final_digest.py',
                                                         'tests/audio/test_res12_cache_native_stamps.py',
                                                         'tests/e2e/test_streamed_import_cli.py',
                                                         'tests/storage/test_res12_combined_final_settlement.py',
                                                         'tests/storage/test_res12_library_digest_settlement.py',
                                                         'tests/storage/test_res12_library_final_native_stamps.py',
                                                         'tests/storage/test_res12_pending_digest_settlement.py',
                                                         'tests/storage/test_res12_pending_final_native_stamps.py',
                                                         'tests/ui/test_transcription_subtitle_editor.py',
                                                         'tests/audio/test_res12_cache_io_failure.py',
                                                         'tests/audio/test_res12_snapshot_native_stamp.py',
                                                         'tests/packaging/test_res15_check_junit.py',
                                                         'tests/packaging/test_res15_strict_lifecycle.py',
                                                         'tests/audio/test_res08_output_metadata.py',
                                                         'tests/audio/test_res08_output_metadata_real.py',
                                                         'tests/extract/test_res10_html_admission.py',
                                                         'tests/extract/test_res10_mime_admission.py',
                                                         'tests/ui/test_res13_query_locale.py',
                                                         'tests/test_res08_prepare_cancellation.py'],
                                           'step_name': 'Require current owner-setup and transfer '
                                                        'contracts',
                                           'step_sha256': 'b0e572537e0524c1c620f76f45861277a000b98cbaa502c5f430baa7d82627ac'}},
                      'module_blobs': {'scripts/qualification/res07/test_product_diarization_probe.py': '43bae3f5c86741a65b0e80137e3087cc33bdd60f',
                                       'scripts/qualification/res07/test_product_smoke_matrix.py': '856b3d19695d53d21953d467f4f1ec10c6a6ef30',
                                       'scripts/qualification/res07/test_score_observation.py': 'ef3ac576fe27b8d3af54f87b15aea1b51b02cb67',
                                       'tests/assistant/test_canonical_backup.py': '2ea4963733f99abd0ef03ec30ee4055f4f74112c',
                                       'tests/assistant/test_checkpoint_publication.py': '1cce95e06a0c92791de79f42dee114d8bb0a46a6',
                                       'tests/assistant/test_dialog_lifecycle.py': 'e56758fa97849e1dab329931b214dcae0bed5cb5',
                                       'tests/assistant/test_execution_deadline.py': 'f6c67db6b88bcde44ca454152f552c99b9483751',
                                       'tests/assistant/test_library_search_pages.py': 'b871f6475dc47550b78732bd2af7282cec27d9c5',
                                       'tests/assistant/test_local_assistant.py': '1472b0562c04e479c47ca60bcbe2d36454eab2bf',
                                       'tests/assistant/test_production_bridge.py': '4db06d587593525b5f516450991b3ceb6da998cf',
                                       'tests/assistant/test_res06_artifact_receipts.py': 'a4132a7e58af2899ec2b679b84a7d70828ff4d9a',
                                       'tests/assistant/test_res06_completion_marker.py': '3f87158478cf4a4b3b9946bc2de8044f3e7a426f',
                                       'tests/assistant/test_res06_cross_receipt.py': 'bbea7ea42624cbda1195f52991841d23104f0d30',
                                       'tests/assistant/test_res06_inspection_identity.py': 'd4f02cbf3b405a20e7982503b000e4af820793a3',
                                       'tests/assistant/test_res06_local_director_piper.py': 'fb5f750b5bce105b2ff23d4695aabe86b498cba1',
                                       'tests/assistant/test_res06_local_path_prefix.py': '3f7112629d6dbccad42de5994d8c05d040b261c8',
                                       'tests/assistant/test_res06_modal_proposal_authority.py': '10fbeaf7930de59f16be1f433a11c3363520bb2f',
                                       'tests/assistant/test_res06_review_display_controls.py': '01b8a60174e0d1d7e0eca282006a1cdb14a41d1f',
                                       'tests/assistant/test_res06_review_voice_binding.py': '5c733ed5dbb8ecc99be2e5fce40f2c93e85c1b4b',
                                       'tests/assistant/test_res06_strict_plan_clarification_receiver.py': 'fe74dcb1e3aa2aedd6e085c0f07e8e77df04fae4',
                                       'tests/assistant/test_res06_studio_snapshot_boundary.py': '30a7172ab1a159e614958f2750cc6cec4560c011',
                                       'tests/assistant/test_res06_submit_snapshot.py': '6e788bea0e9ecf153ec3684e02cf64e4f8096723',
                                       'tests/assistant/test_res06_voice_availability.py': '0a69b7a6483a9df45d84155c7d08f1afda2d7203',
                                       'tests/assistant/test_res06_voice_result_budget.py': 'e6cf9d2e74ec14346f19f640512550bb31da6009',
                                       'tests/assistant/test_res06_voice_review_metadata.py': 'ced9cd50acb79001e054c2afef2c988239de544c',
                                       'tests/assistant/test_res06_workflow_batch_budget.py': '04de2b80201f2dd02c8d8bc9a1dcf5dec5df1671',
                                       'tests/assistant/test_res09_autolink_literals.py': '63288f251e729155520372a1f2ce9bd92e868c9c',
                                       'tests/assistant/test_res09_chunk_separators.py': '6b52dec5aaf0f44bf6bb0d1ee03171caecd0e6a5',
                                       'tests/assistant/test_res09_cli_boundaries.py': '0def0cbec0e939739a9f7d7f6a44c8fccf0b91ca',
                                       'tests/assistant/test_res09_export_folder_binding.py': 'cde675a75fca8906284b0f0f04577ac1a384c002',
                                       'tests/assistant/test_res09_export_payload_integrity.py': '2df592a49dfd598fa93ca388c0070edd830d151e',
                                       'tests/assistant/test_res09_inline_literals.py': '8e39b24f8ad4fcd0bc54c6c55e64b746e9c253e2',
                                       'tests/assistant/test_res09_inventory_case_boundaries.py': '221124eec4547f01171da7dbc8378f9463eef6f7',
                                       'tests/assistant/test_res09_join_consumers.py': 'bfc4fbbe82ab45099b639dfe16920143672bc731',
                                       'tests/assistant/test_res09_literal_reconciliation.py': 'ab02e182b389ba9f5fab1bc69e8c9603cb6da4a8',
                                       'tests/assistant/test_res09_local_detection_receipts.py': '1a049e177c6e0d17512e4f6e4a092950a9d7b40c',
                                       'tests/assistant/test_res09_plain_identifiers.py': 'e0e19e86b1cd640488bade00d1b1dffcf01860d8',
                                       'tests/assistant/test_res09_probe_export_binding.py': '935ab7dbec82dcc5b5009aca9380f50939dfd847',
                                       'tests/assistant/test_res09_qwen_control_preflight.py': '8e4fe09de61e49606314530a480625fd1f5d158f',
                                       'tests/assistant/test_res09_qwen_receipt_json.py': 'a0271ae20a6c1a105215d880f9faee091bda90a1',
                                       'tests/assistant/test_res09_resume_admission.py': '255b04076d506844d94cc3f2d2ab6413e57a5d87',
                                       'tests/assistant/test_res09_runtime_probe.py': '2c539db98f3532d312b2d7e5fe65964919f250fa',
                                       'tests/assistant/test_res09_section_receipts.py': '6b0d966bb531cb739379b26f65cfa16b24e838c8',
                                       'tests/assistant/test_res09_structure_job_compatibility.py': '71b94c725b0d8adf35c06a2060d69f7a78c558ec',
                                       'tests/assistant/test_res09_structured_export_cancellation.py': '0fd98d0480f09263ad16f2c7613268d135216e26',
                                       'tests/assistant/test_res12_owned_checkpoint.py': '3b3994882754044a4838a5a988798d5b5eaee306',
                                       'tests/assistant/test_resume_control_ownership.py': '64a947ee15ce16d649a42391c20160636a6d7131',
                                       'tests/assistant/test_scheduling.py': '6d7988a7ec5f92964312349966f1945d83900285',
                                       'tests/assistant/test_scheduling_cli.py': '759982edb1b1d5c69fbe60aef2a02658a1d807b7',
                                       'tests/assistant/test_scheduling_handlers.py': '63c50c00590c92be8343b52231f2eface2ba738b',
                                       'tests/assistant/test_state_validation.py': '3a6c4396ad78ceb161c8d9b08498c4591e1ef869',
                                       'tests/assistant/test_translation.py': '0ede2f4a261055fc120f12506eecd0c60a1baa5d',
                                       'tests/assistant/test_translation_advanced.py': '721cfd55dfd08561f1f94efe8724a4fbdd36ff81',
                                       'tests/assistant/test_translation_checkpoint_validation.py': 'fb0b119eb677b0818a4bfcc273a02f226bfb4644',
                                       'tests/assistant/test_translation_local_wire.py': '32ce732bcbd79bce26bb4b1870ef3557be5cf74c',
                                       'tests/assistant/test_translation_markdown_boundaries.py': '9ae363d688d0eb02b8761cc7c71aaa1ced9793c4',
                                       'tests/assistant/test_translation_structure.py': '2e87ea09233dc44a28b7928bb343bb6e3c211726',
                                       'tests/assistant/test_typed_local_tools.py': 'f4e66296fd1358eb925ee10b7f49b55750206a72',
                                       'tests/audio/test_book_batch.py': '269cf65ca8a06ca2fb8f70fda8bb8e1fe94c6763',
                                       'tests/audio/test_book_plans.py': '9dd9d4b64197a7969b746552ba73a70b8a8a2680',
                                       'tests/audio/test_bounded_seek.py': '2af5f497950ad79dde33fbc4d86640a20dd5151e',
                                       'tests/audio/test_clip_render.py': '6433dfacbebf61f28295c35ff12338130ef0a67c',
                                       'tests/audio/test_kx47_input_cancellation.py': '5e1737da2090887ea49d840d4291220dd52cb15a',
                                       'tests/audio/test_kx47_voice_profile.py': 'b9d7f5455b051019d7cee29f0b1aeb1376370535',
                                       'tests/audio/test_media_conversion.py': '4293730423d58e0389ffed6b49edb6d942150adb',
                                       'tests/audio/test_music_directions.py': '990f12445220e11884f1e02700e393f496eaf45e',
                                       'tests/audio/test_omnivoice_runtime_union.py': '51b8cd46772b47737b8e2d99e1973e9db37f019c',
                                       'tests/audio/test_omnivoice_worker_admission.py': '1710280439ecad93db40338ad7e6e4cf503999c7',
                                       'tests/audio/test_openvoice_admission_boundaries.py': '9503fbacf3c8cf70813a3060c9d77003cc084c6e',
                                       'tests/audio/test_openvoice_cancel.py': '687e0bc94ad242235085d2779f496c657bfd9182',
                                       'tests/audio/test_openvoice_direct_semantics.py': 'd4770f47242689274184305371a2016ff4037e3e',
                                       'tests/audio/test_openvoice_npz_dispatch.py': '200c8e57e1e4e589a03aa1f1d88f2f7f52052953',
                                       'tests/audio/test_openvoice_pcm_output.py': 'bd1b10c5d238e1068bbe6af98857914514ee34eb',
                                       'tests/audio/test_openvoice_reference_signal.py': '2a7f6584c5c18fe42d5b9242d9d059f4c39915c3',
                                       'tests/audio/test_publication.py': '67b0f22a5784723891ffb202962106790d4da846',
                                       'tests/audio/test_res01_ci_scope.py': '412b4606f3073638bc32ff84d59c5df92aa36150',
                                       'tests/audio/test_res01_direct_stage_authority.py': '5168c89d652cf2d95c81be9f6a167585dcf4c02c',
                                       'tests/audio/test_res01_named_manifest_authority.py': 'af1d8498cc74516c0e260dc695872925981cafa8',
                                       'tests/audio/test_res01_named_publication.py': '3370479c90a969ca6babf6c5788928cf3c3552d5',
                                       'tests/audio/test_res01_omnivoice_avx2_guard.py': 'b87cb9e6a40e61100115e606569044394fc4c033',
                                       'tests/audio/test_res01_omnivoice_reference_abi.py': '9f3c9d001eada92da052565c2e120832fb946b1c',
                                       'tests/audio/test_res01_portable_receipt.py': 'cb906a53780a27b16262af5d6011a5333eef81fc',
                                       'tests/audio/test_res01_voice_final_admission.py': '8c12ccafb7309bd3995d4fe112d564199816f4d7',
                                       'tests/audio/test_res03_book_dispatch_stop.py': '0d6f269590a5ff5854a73c755357ad66c40b43cd',
                                       'tests/audio/test_res03_content_stop_forwarding.py': '775a25c6e4cf7cdd23415d8a85de54d4fdd43211',
                                       'tests/audio/test_res03_dialogue_admission.py': '6e051224bc10a0414c0d7592ea9cac6d0ed26c18',
                                       'tests/audio/test_res03_dialogue_pcm_binding.py': 'c3fe9c0d057c0fc182145da98206f91b9e4ddcd8',
                                       'tests/audio/test_res03_dialogue_playback_settlement.py': 'f3ef2b6621800f69d157e3ff58eadb64b6971f09',
                                       'tests/audio/test_res03_dialogue_range_cancel.py': '8e6d2e2e11bfe9d8eb0cb5a1fc0298f04a40ff26',
                                       'tests/audio/test_res03_export_control.py': '30bc250939986f4b1e59fccc7186d8a646d28ad5',
                                       'tests/audio/test_res03_export_receipt_identity.py': '93e996e35c1b3cad13cbe891feac9b0002a7ed7d',
                                       'tests/audio/test_res03_landmark_cancel.py': 'cffefb2a146ff9dab1d89fec155e8e851b141721',
                                       'tests/audio/test_res03_literal_silent_publication.py': '94ee3feff6b2fdd90c865fbde99e0999f4a7d00e',
                                       'tests/audio/test_res03_marker_receipt_integration.py': 'd9dda6f62ccf7bbf8130721ca58503123c780f28',
                                       'tests/audio/test_res03_publication_verify_boundary.py': '6eb1cd58e81d75f111d414017fee8413fcef2297',
                                       'tests/audio/test_res03_render_stop.py': '0592d66f0feb072695e3dd87115966abe008967f',
                                       'tests/audio/test_res03_retained_asset_review.py': 'd5e869db406f00197e40b96fa264fa0cc3323d18',
                                       'tests/audio/test_res03_retained_stop.py': '8f182d207bb885e98be11d7169cd1d1172c94ccb',
                                       'tests/audio/test_res03_snapshot_content_authority.py': 'd043d846b7aa1075d49dc8d0301065327ad8ffdc',
                                       'tests/audio/test_res03_utf8_plan_admission.py': '4908f5b482f158b8b0fd511acbc8aedfc3a37e73',
                                       'tests/audio/test_res04_completed_output_set.py': 'b6d66ee6171f079031858fba2f165d1e393bbff3',
                                       'tests/audio/test_res04_implicit_clip_identity.py': 'a9d7597a05e4bb67b212f161a41dffd090231f87',
                                       'tests/audio/test_res04_loudness_measurement.py': '829b5241812db0b9b43520e2e396255e760bcd02',
                                       'tests/audio/test_res04_stage_output_set.py': '8964d10e0bce8b6d9bdaa2a5045d8c9c27f43e9c',
                                       'tests/audio/test_res04_strict_completion_stop.py': 'ecb9ba060b9ff00b9cee1355a2c255c36896134c',
                                       'tests/audio/test_res05_acestep_weight_preflight.py': 'd14eee983a4f6ab02a09cf7d9d1a5422b732faa9',
                                       'tests/audio/test_res05_musicgen_preflight.py': '9974cab2e49e2e2052f422d8a135bc98ee176d71',
                                       'tests/audio/test_res05_musicgen_strict_receipt.py': '1abe8a6560a8850e81b7299b7442713ebbcc329a',
                                       'tests/audio/test_res05_neural_checkpoint_revision.py': '53b96fae50b98cf319f813c444133b64d29a661f',
                                       'tests/audio/test_res08_adts_partial_id3.py': '10cd08c060b0f194b623608d81f8036bc1a7dca9',
                                       'tests/audio/test_res08_device_buffers.py': 'c40255a1f61778bd7bc963f6eaae43ee845c26e9',
                                       'tests/audio/test_res08_device_size_receipt.py': '018535acfee508229d54dd8475ea8928687c0c50',
                                       'tests/audio/test_res08_output_metadata.py': '1569efc13add99322c62f168e607c2c006effbc4',
                                       'tests/audio/test_res08_output_metadata_real.py': '6edd52aac89543283110434309ba7aee157b147e',
                                       'tests/audio/test_res08_repeat_arming.py': '095ec85bcdfba2aaa76886fb434e7f3cde71c023',
                                       'tests/audio/test_res12_cache_final_digest.py': '25f5446811183f0c01039ad2d3701c3370ab023d',
                                       'tests/audio/test_res12_cache_io_failure.py': '392319ba116fcf1be9545d9d4934ca729455d1e3',
                                       'tests/audio/test_res12_cache_native_stamps.py': 'ee681455c71f28fb2ea166f77e22e94a6a314ba3',
                                       'tests/audio/test_res12_chunk_recovery.py': 'e9d4f312f99cbfab044c496f41661efc36167229',
                                       'tests/audio/test_res12_production_journal_failure.py': '96e45c511b939d95616ce11defd1e62fbcd66172',
                                       'tests/audio/test_res12_production_stage_failure.py': '4022446bd0fe58ba9c37964a3b5b37a087b40a8f',
                                       'tests/audio/test_res12_restore_tree_integrity.py': '145d3e52202b3463a997578dff5dcd9651ab6550',
                                       'tests/audio/test_res12_snapshot_native_stamp.py': 'bd7c262f6229c9afb136e1f773bd5dd8b7236132',
                                       'tests/audio/test_voiceworkshop_complete_pcm.py': '5f9a38ac916843bdc85a87d23a942a065398f07e',
                                       'tests/audio/test_voiceworkshop_contour_seal.py': '1476c19637a05d5ea74b1912e1c8588b018bdca1',
                                       'tests/catalog/test_epub_metadata.py': '7f00e2fe0e438affc20fa2eb7fc99df1b40483e4',
                                       'tests/catalog/test_metadata_preview.py': 'df4715fb0246577d36071f3eaa1459a5a88cb382',
                                       'tests/citations/test_bibliography_workbench.py': 'd116a9e5f88ce148512eb4c11d1b15548f24d895',
                                       'tests/citations/test_custom_workbench.py': 'c3a27192ff83ada6775268ba9f63220516fb8e4c',
                                       'tests/citations/test_pdf_review_attestation.py': '921cdab8dc3c966b0d3364d55a3e6829b1745a17',
                                       'tests/conversion/test_conversion.py': '30d35112379ecd3c816457add39fda0f7cd5b9af',
                                       'tests/conversion/test_selected_adapters.py': '9cabef7faf58d7d41568d8122b3011f6408bb1ed',
                                       'tests/e2e/test_google_translation_gateway.py': '0e7d19254039f8160928ee7842462b3108c2df2d',
                                       'tests/e2e/test_google_translation_v3.py': '0054db3c75db8ffb7d03ff612be5ec541f1907b3',
                                       'tests/e2e/test_provider_gateway.py': 'fa97e9d11f051c20ebea0b0c8fab3145f77ec31d',
                                       'tests/e2e/test_provider_transport_contract.py': 'a17e7b8f9a150584c858967d3bf0c9ab85121772',
                                       'tests/e2e/test_res14_http_response_framing.py': 'cac46d941383e5c429445e5a3fe2c071ea695299',
                                       'tests/e2e/test_streamed_import_cli.py': '76285a5374021bed1c9cc5783c6198eac90427b8',
                                       'tests/extract/test_document_formats_text.py': '9996293df2432b1cc81eb3bc29de668e5830caa4',
                                       'tests/extract/test_document_formats_xml.py': '2469066e07e3d435a0d25f298b91c4f3885e5f86',
                                       'tests/extract/test_ocr_orientation_cancellation.py': '69716e54f5d52fc9c93e4279d9b2a71b390d7891',
                                       'tests/extract/test_res10_eml_effective_charset.py': '18e14cdd03a7805313cf68983ac2caf3045b88f9',
                                       'tests/extract/test_res10_html_admission.py': '43b589496b0f44f1413c460a71309f712f1f34ba',
                                       'tests/extract/test_res10_mime_admission.py': 'f0b8e1ba42d1ac6cae65133fa3eb425d088b017a',
                                       'tests/extract/test_res10_native_inventory_delimiters.py': 'e7174ee830070fb4725ac15b8039cb958e557448',
                                       'tests/extract/test_res10_orientation_layout.py': 'c94d523f499cdc5009002ff05d4419959b2e57d6',
                                       'tests/extract/test_res10_pinned_staged_readback.py': 'e4f2c49ce21983a0ce4b225de3e038cba17a500c',
                                       'tests/ingest/test_application_atomic_gate.py': '477093d586ec83f6bddee09530b139d1d77d6d26',
                                       'tests/ingest/test_canonical_publication_binding.py': '1dcafa4393aefafbab6ea4d03ddb93990fc74c9f',
                                       'tests/ingest/test_import_replay_identity.py': '8550b9b6eb793770a53f3ad1c69703a1e701d81a',
                                       'tests/ingest/test_large_source_profiles.py': '6c757e83a84f059834db82864621ca67d75ed661',
                                       'tests/ingest/test_pipeline.py': '11e68408f08dd08ad3cc961487354040155b10f5',
                                       'tests/ingest/test_publication_config_compatibility.py': 'bbbc17c5f609165251caebcbde8fc74a19c057a3',
                                       'tests/ingest/test_res10_checkpoint_canonical.py': '919bd1ab52700c879915890f99d97a054759eb0f',
                                       'tests/ingest/test_res10_txt_checkpoint_source.py': 'a27917f5433fe73d00266155499d05471d0526ca',
                                       'tests/ingest/test_res12_catalog_acknowledgement.py': '1feec202898f8cd4055cd893be4b9b93ec84f81a',
                                       'tests/ingest/test_res12_catalog_commit.py': '728c45187bee3acbaa076eb262ff6c62ec845ca4',
                                       'tests/ingest/test_res12_catalog_commit_ack.py': '34afcec113f398061bc3b39d4f7adda4bc83879e',
                                       'tests/ingest/test_res12_catalog_commit_receipt.py': '643c5c96336574ee3c25f158cec16fa0012d0c28',
                                       'tests/ingest/test_res12_catalog_postcheck.py': '754cdd7df8257011eed545e9337fe31f46627333',
                                       'tests/ingest/test_res12_catalog_publication_recovery.py': 'd3902838e96a3adca164559c49e4e529179db3be',
                                       'tests/ingest/test_res12_catalog_publisher_receipt.py': '597f9835710c54902cf31c0da0c4222f43c96212',
                                       'tests/ingest/test_res12_ingest_journal_owners.py': 'aee9c67639398c476b6f5806086e6e8295edf492',
                                       'tests/ingest/test_res12_post_commit_validation.py': '3b4b848a2b361a24f19e6c753735a9bec47d1d49',
                                       'tests/ingest/test_res12_retained_verifier_readers.py': '9d9d1472e1070eadcc31e4621bc4f0d4b091a43c',
                                       'tests/ingest/test_res12_sqlite_commit_death.py': '3d617b8230a9823cfcfb799ea14e50c0c5ae71d1',
                                       'tests/ingest/test_res12_terminal_receipt.py': '2a9990a41bb907ebc52731534fe9ef2bbbac1a60',
                                       'tests/ingest/test_scan_pagination.py': 'd24e2b6c24d4677a7df10a37ca8c6619e19766b2',
                                       'tests/ingest/test_streamed_ingest.py': '71e557fcb0af80349363b28fe3bf8527cb87eedd',
                                       'tests/ingest/test_terminal_replay_registration.py': 'da7668f0a839721cf59a5fd7e8842d1bee8b38dd',
                                       'tests/ingest/test_txt_replay_registration.py': '2b14a34e22510debb8c564bfe9e28db0fdab661b',
                                       'tests/ingest/test_worker_publication_boundary.py': 'd25115fc38941535341d2c255e1729b671408d52',
                                       'tests/packaging/test_ci_check.py': '20f883b524dbdf9b3bcdede34c84f897a4723780',
                                       'tests/packaging/test_delivery_archive.py': 'bb23b8bc022a79865c8f739b7dcb2c60d4874fb4',
                                       'tests/packaging/test_incremental_backup_native_probe.py': '3ab576fee10994cf300591bf1835e31709403012',
                                       'tests/packaging/test_installed_bulk_qualification.py': 'd8f6ac7eff5204aa4f0d5365e80c78a2715486f1',
                                       'tests/packaging/test_local_private_qualification.py': 'b0b7ea94cd0563eb85f5756834429d20cc65a94c',
                                       'tests/packaging/test_omnivoice_cpu_setup.py': '31ab554d7b2e73fa2cb822c274887766a5e1e1ef',
                                       'tests/packaging/test_owner_delivery_assembly.py': 'fce025e9d20931fcfaf4b025ece4ebfb8b7147be',
                                       'tests/packaging/test_res14_https_workflow_admission.py': 'f36570b8ec491e3bfc06911fa8aa5e434a558f93',
                                       'tests/packaging/test_res14_staged_wheel_runtime.py': '09e96759f7dc82e2c3843d00eea4ef71def4a9ba',
                                       'tests/packaging/test_res15_check_junit.py': '87f371cbf1bc0de14bc831969126204962f84160',
                                       'tests/packaging/test_res15_strict_lifecycle.py': '5dee552dac1e266b32a8e8f3550823ef9ff046eb',
                                       'tests/packaging/test_source_wheel.py': '92940ae7e158f95db2cb8792186061ee9c0eef65',
                                       'tests/packaging/test_windows_bundle.py': 'a1c535b103e2da66653287ef47ec44a4be56a55f',
                                       'tests/reader/test_reading_desk.py': '86159885ad5b24b5b94e02b0296f94de339a271f',
                                       'tests/reader/test_reading_state.py': '21a233670e6d4152b526b0564e84aa61e3e686ac',
                                       'tests/reader/test_res02_desk_admission.py': '2956f5f7c1b71c33ca6dd6e77c4bc824f3a2ec01',
                                       'tests/reader/test_res02_reading_state_cancel.py': '9bb4d112b14d5026dfbfb1f719b1d31ade26c333',
                                       'tests/research/test_academic_editions.py': '8c9001c6e53c928165c10bd3c709ead5b96bebfe',
                                       'tests/research/test_academic_library.py': '01500e4be240445346bc53eed588e0312305d1c9',
                                       'tests/research/test_bibtex_import.py': 'e5f6214cc1c7fbf90f7cf7bf947e330b9e350c86',
                                       'tests/search/test_res11_large_catalog_complete.py': '67202b28501d74fb2a50b74c08eb27948c11146b',
                                       'tests/security/test_controller.py': '752c5ef6b1aeb654bbe3cc8c9b874be99f97f8af',
                                       'tests/security/test_managed_registration.py': 'ab9531437ea8eccdcbd1135c299ed3963a4b1594',
                                       'tests/security/test_res12_retained_lease_maintenance.py': '48b13686b7a685a2a9a5001f8d9b2422ae5145b1',
                                       'tests/security/test_res14_cached_metadata_limits.py': '88e376c3665e050c1a9308e164de052bd8ec46f0',
                                       'tests/security/test_res14_download_identity.py': '16a5d7abd258658f2ab5c4531f1b6d9030a69af3',
                                       'tests/security/test_res14_real_tuf_roles.py': '23deecc34557c9760cc0fa4a4d33ac73cf23513b',
                                       'tests/security/test_res14_release_review_binding.py': '6ecc456a8de20888d2ab37285c14932c0726a773',
                                       'tests/security/test_res14_update_commit_authority.py': 'bc3f2c86e806e53bfe09a2b8e9a3073c225c239b',
                                       'tests/security/test_res14_update_path_identity.py': '8fcc2470bd23fe0c0e841f5ec029c0eb3b8b222f',
                                       'tests/security/test_schema_transition_health.py': '92f1f2af68ee980bca9907238af8cc439dee1704',
                                       'tests/security/test_updates.py': '208c52a6a98647850c2dcb839f74c9cf3123262b',
                                       'tests/storage/test_incremental_backup_cli.py': '57c9453f8480395037177de7f35f036cbd131dad',
                                       'tests/storage/test_incremental_media_cancellation.py': '026f619a578791f3a02b402443e19b170d01189d',
                                       'tests/storage/test_library_backup.py': 'e24e6b50ff4e31010970ccc212d19933ef33d8a1',
                                       'tests/storage/test_media_conversion_backup.py': '0eb3bf4044284910867299b35845764f5c0e83ef',
                                       'tests/storage/test_res12_combined_final_settlement.py': '297c6a30dfb7e76a1dba0298e7315562bc4f2eb0',
                                       'tests/storage/test_res12_library_digest_settlement.py': 'd301da3bb47ebe9f30cdb514b37432167301ece3',
                                       'tests/storage/test_res12_library_final_native_stamps.py': '9d825e6dd7449da4bbeb23f5034eb75ba2e32046',
                                       'tests/storage/test_res12_outer_transaction_owners.py': '8c58a764d4deb0fd6d651cff1b25a6c499993b00',
                                       'tests/storage/test_res12_pending_digest_settlement.py': 'cd0fc8b5c78b606675a1815cdf79dfb398821533',
                                       'tests/storage/test_res12_pending_final_native_stamps.py': '851d6e21684b1456c0866103c9f038af79db1628',
                                       'tests/storage/test_res12_revision_savepoint_owners.py': '4a8dd9abe01e083404627d192e036fc5445fd2c4',
                                       'tests/storage/test_res12_storage_transaction_owners.py': '0767ad1f7e93b64c754213c2cc95b774d743d3ef',
                                       'tests/storage/test_revisions.py': 'fb852dfba3f52e998e25d5f3c7b3dabcbe0e95a9',
                                       'tests/storage/test_translation_structure_backup.py': 'ee122f3ca2d2c27e494dc7f77a698948f1cbbaed',
                                       'tests/sync/test_cli.py': '4ff0b925fc9bce4847f600275eadb8ae395447b8',
                                       'tests/sync/test_complete_state.py': 'a6f94130ad676f0fbe169ebd97de6ec69514eb5c',
                                       'tests/sync/test_media_cancellation.py': 'e2636cdf4df85e73f7b2c35950a23e7411d8b495',
                                       'tests/sync/test_res12_portable_pending_binding.py': '992aa21c455274e703101792758c874d0da991dc',
                                       'tests/sync/test_service.py': 'b6be8d2d8c90f5d466271223a2483b2fcf9f096e',
                                       'tests/sync/test_service_commit_boundaries.py': '31cb87d17269334fc6ad0e3f0d6f82da0db50551',
                                       'tests/test_res06_effect_handoff.py': '8721148965ae00900d6a78d7892ddbf1e11a6cf7',
                                       'tests/test_res06_studio_result_callback.py': 'c63e6630e6fd404a4a5c76846da1765a55900dfb',
                                       'tests/test_res06_studio_result_reopen.py': '1e7250bed42f4461446f6f5ce80cc2e52334af6a',
                                       'tests/test_res07_minimum_edit_trace.py': '19def5f0d19daec883c811bdb720bef964df4039',
                                       'tests/test_res07_unicode_word_review.py': '8a3f54d114e91a980a281d91e77aa5e601f8d1d6',
                                       'tests/test_res07_word_review_control.py': 'e1e14ed36db5d2e0cbf7b02d494ae3f5549f16a2',
                                       'tests/test_res08_legacy_final_cancel.py': 'c32ec375e764dde0662c6399059ee79d0d64ee1a',
                                       'tests/test_res08_prepare_cancellation.py': '90f9980dc7b1ff891cd0c1ce11478c7cff144fdb',
                                       'tests/test_res12_resource_boundaries.py': '31bd9a61e2429c3e065f553b715d2f2cd1b6730a',
                                       'tests/test_res12_retained_legacy_leases.py': 'a44bbda23ee14ea8ff364c6599e6dbb1cdbb0802',
                                       'tests/test_res13_publication_dialog.py': '00ccb5c6d80223c1648ddf2d85f90cd345a3b7c8',
                                       'tests/test_transcription_quality.py': '9bcd4c9965d7e8b6fd1926a82e5b907f392860b2',
                                       'tests/test_transcription_service.py': '345d1b342b1407d9b0d2f2d893f4dbd842cdbad4',
                                       'tests/test_transcription_setup.py': 'f9017730eb02160eb9af60caa796c3845aa4508a',
                                       'tests/test_transcription_subtitle_safety.py': '4a04bc40ddaf3b6f6684fc9181663d1e1b2f72da',
                                       'tests/test_transcription_subtitles.py': '1a8b854b7e6a85cfcdecfa1194baf2ee84fd40b0',
                                       'tests/test_translation_cli.py': '2edcd5308348700274c1c4954fcde1dc89253fe5',
                                       'tests/ui/test_accessible_edit_name.py': 'e87adf5bbeb2384975fe6f92bfadc0368f2d5b3f',
                                       'tests/ui/test_audio_native_probe_policy.py': '89ca9491a6840032d665c97f984d145ee89939f2',
                                       'tests/ui/test_desktop_evidence_jobs.py': 'fe3bafaee53541b92ca365679f152d94737b926b',
                                       'tests/ui/test_desktop_handlers.py': 'b9375d0257659c60ea8a8fd6b380ebd9db83eef6',
                                       'tests/ui/test_desktop_query_jobs.py': 'b7078fa87f2a2e73aa086c40b0ebcd33c6f68314',
                                       'tests/ui/test_incremental_backup_dialog.py': 'de3dfa3c55d642b0798cda2abb85b26f2359ddb1',
                                       'tests/ui/test_keyboard_manager.py': '03f23b7d35fc86ced0d1a362c935ea479e18b0fb',
                                       'tests/ui/test_library_lifecycle.py': '3ef5e41dfbf2091236de31925b50fbfa6de19836',
                                       'tests/ui/test_literal_static_text.py': '9777869e192942327b76668edf48f59d37cc884e',
                                       'tests/ui/test_media_conversion.py': '1b2fc0aaa27bd0842fb4e070dbd183919b5aeded',
                                       'tests/ui/test_nvda_acceptance_evidence.py': '1f6e9491947533f5621e043d4a69f633fc7ab050',
                                       'tests/ui/test_nvda_audio_sidecar.py': '713d6c194a8d0a4cc17991b6de6f4d698865f797',
                                       'tests/ui/test_nvda_distribution_admission.py': '4965f91b3e9e41968134154f55913007392c720e',
                                       'tests/ui/test_nvda_feed_integration.py': '14ca67b3e64cdd1a9688c80f556de0e35eef9d71',
                                       'tests/ui/test_nvda_installed_research.py': '87d46cc50730392715e05859e6f2c8209bdafe01',
                                       'tests/ui/test_nvda_owned_research.py': 'e5b124f7ae21e4c8868bc1d8f24754f247dd474b',
                                       'tests/ui/test_nvda_pcm_observer.py': '5a2fa3eb1ab7632bdb20e4c888819a2d291e7e7d',
                                       'tests/ui/test_nvda_portable_setup.py': 'e5b9c85624dec31b417778760912ae47cc3cb5e6',
                                       'tests/ui/test_nvda_probe_contracts.py': 'a762837b02b2344aca781e8f7886b15b2209ecf9',
                                       'tests/ui/test_nvda_process_ownership.py': '17f0645d7d96d6c1d97b4d4c3de188b1e39a59d7',
                                       'tests/ui/test_nvda_source_origin.py': '7bc4052a347e257028a8596bb8a6e01ac5f21053',
                                       'tests/ui/test_nvda_wasapi_binding.py': 'ffd744824d39961e14ad31e89e992655443e7610',
                                       'tests/ui/test_portable_sync.py': '5faf1454435fe84dde41c0bc72c07c82303fe682',
                                       'tests/ui/test_productivity.py': '836d338f29ea4d9c45e31b38903a8df271bfa800',
                                       'tests/ui/test_reader_localization.py': 'cff03bfa19eecd75783ae18c5b045e895eed836a',
                                       'tests/ui/test_res01_reference_review_ui.py': '78856b37663c4b755e8cd5cabb1689d17b431319',
                                       'tests/ui/test_res03_recovery_ownership.py': '1bf99f9e34acec3a41272b3e79ae4bc856c27ee2',
                                       'tests/ui/test_res07_session_guards.py': 'fbe36f129c8ad6932f7565bf4ace15f21e3473a5',
                                       'tests/ui/test_res07_transcription_progress_delivery.py': '3b1082c5f42280f4f7c719c36ef1e418873cb922',
                                       'tests/ui/test_res09_dialog_admission.py': 'bbb4ecc03c8f29229c9a1568a19055c1f4fdb5eb',
                                       'tests/ui/test_res13_assistant_shell_locale.py': '90d7e04e6da353ce0eb532cacabe9ddd16bf5774',
                                       'tests/ui/test_res13_cancel_feedback.py': 'b79b5d245c882e9b5ee8ad8a37a4d8f6d64a6d33',
                                       'tests/ui/test_res13_catalog_locale.py': '4d25b2191a39d51a83a25360a790134a4e4c0a05',
                                       'tests/ui/test_res13_desktop_status_locale.py': '73f4748d1e88c2801f18a1b175bb64d4814bdd80',
                                       'tests/ui/test_res13_dynamic_menu_registration.py': 'f737fb2eceff517a28b2a711e47d8e4c635aa83d',
                                       'tests/ui/test_res13_job_control_state.py': '12ec76c69317c97279f9b3593f7848ad7ead5f09',
                                       'tests/ui/test_res13_job_status_locale.py': '826155f82ebe28c0acc5195f102b110996492229',
                                       'tests/ui/test_res13_keyboard_refresh_guide.py': '8ab410c99d9cd0167a5cb8b19cf716cb2edabd7c',
                                       'tests/ui/test_res13_kx47_registration_locale.py': '1be49940f50d807044c11149e2255ce5740fe197',
                                       'tests/ui/test_res13_literal_edit_name.py': '63b8f56c46ef00a4b3f546661db8a9f00c374c69',
                                       'tests/ui/test_res13_query_locale.py': '3fe543e884bc48852e77ec44e2160a76f6aed5b0',
                                       'tests/ui/test_res15_translation_lifecycle.py': 'c10839a6d5229c3b1858368d2b4127259ce0fa22',
                                       'tests/ui/test_save_all.py': '3888e65e924761f2cd61fb44978b9cf1310903e0',
                                       'tests/ui/test_save_all_current_drafts.py': 'c3ca05388704e699ec04ad44475fe108237e9df1',
                                       'tests/ui/test_save_all_receipt_delivery.py': '019c7da7f90483fe6e5d6b7a0f4913488a9b83ea',
                                       'tests/ui/test_transcription_dialog.py': '3d64ec72136d3adc39cc36034904dba0dfd97ffa',
                                       'tests/ui/test_transcription_dialog_language.py': '94b3f180ae5ca86f5f573e0e53cf54ba4d4dae23',
                                       'tests/ui/test_transcription_setup.py': '62f7b093160529e4d52fdf8d2d2f5d1d8c972d9f',
                                       'tests/ui/test_transcription_subtitle_editor.py': '54828818cbb6756408ee51cc850ae74da96691ad',
                                       'tests/ui/test_translation_advanced.py': 'ef11cec7bcdcbf04818e4114698262e0f9d3d39b',
                                       'tests/ui/test_translation_dialog.py': '41d422a2ebeaf1f6a371e7fed0066b55c052bce5',
                                       'tests/ui/test_translation_locale.py': '6badfa37aa6e053360eac1eb7c21a3b26a867224',
                                       'tests/ui/test_translation_structure.py': '99db40de22880e540316b1b5c6fadffb75b22b32',
                                       'tests/ui/test_windows_audio_session_observer.py': '453879a8a678385bc41e74311a3b3063844f9433',
                                       'tests/ui/test_windows_render_endpoints.py': '827bf385ba96574728b07911a289fb6886dd503c',
                                       'tests/ui/test_windows_wasapi_capture.py': 'b003cdd0e2dd8795d8d07545b6f5f0eb19058fa1'},
                      'workflow_blob': 'd9445dcf6c439ce90bad5a0642c6c704fb2589b2'},
 'production_files': 566,
 'production_python_files': 491,
 'runtime_python_files': 489,
 'source_commit': '8d01ab3db8bfbec253ab4d293ee15433567a4798',
 'source_tree': '16ae9121c681a7391b156aaf168656ae964f57fa',
 'subsets': {'final_regression': {'case_count': 142,
                                  'modules': ['tests/audio/test_res01_named_openvoice_output_authority.py',
                                              'tests/ui/test_res12_save_revision.py',
                                              'tests/audio/test_res04_consolidation_receipt_bounds.py',
                                              'tests/packaging/test_ci_check_spawn_origins.py'],
                                  'nodeids_sha256': '24848f3176ea4a5c79f9f3c0550552c74eea2ebe03a9136c76d83a45198c0ef3'},
             'retained_audio': {'case_count': 1006,
                                'modules': ['tests/audio/test_clip_crossfade.py',
                                            'tests/audio/test_omnivoice_output_signal.py',
                                            'tests/audio/test_res01_copy_enrollment.py',
                                            'tests/audio/test_res01_omnivoice_final_admission.py',
                                            'tests/audio/test_res03_master_playback_preflight.py',
                                            'tests/audio/test_res04_output_inventory.py',
                                            'tests/audio/test_res12_audio_snapshot_reads.py'],
                                'nodeids_sha256': '334ce5196a4a63c14fa190b88d6e9eb67298ee1dcf679902c7f727b136862667'}},
 'wheel_payload_files': 561}
CONTROLLER_PATH = '.github/scripts/run_canonical_focused_cohort.py'
DRIVER_PATH = 'carr-library/scripts/ci_check.py'
RETAINED_MODULES = tuple(json.loads('["tests/assistant/test_res06_real_studio_production.py","tests/assistant/test_res06_render_stop_contract.py","tests/audio/test_clip_crossfade.py","tests/audio/test_dordiai_native_child.py","tests/audio/test_engine_boundaries.py","tests/audio/test_engine_profiles.py","tests/audio/test_engine_registry_transaction.py","tests/audio/test_engines.py","tests/audio/test_kx47_omnivoice.py","tests/audio/test_local_setup_runtime.py","tests/audio/test_model_manifest.py","tests/audio/test_omnivoice_avx2_admission.py","tests/audio/test_omnivoice_avx2_contract.py","tests/audio/test_omnivoice_avx2_handoff.py","tests/audio/test_omnivoice_avx2_legacy_compatibility.py","tests/audio/test_omnivoice_cpu_runtime.py","tests/audio/test_omnivoice_output_signal.py","tests/audio/test_omnivoice_profile_cancel.py","tests/audio/test_omnivoice_runtime_inventory.py","tests/audio/test_production_integrity.py","tests/audio/test_production.py","tests/audio/test_res01_copy_enrollment.py","tests/audio/test_res01_dialog_manifest_authority.py","tests/audio/test_res01_omnivoice_final_admission.py","tests/audio/test_res02_engine_unavailable_status.py","tests/audio/test_res03_master_playback_preflight.py","tests/audio/test_res03_speech_boundaries.py","tests/audio/test_res04_output_inventory.py","tests/audio/test_res05_encoded_production.py","tests/audio/test_res12_audio_snapshot_reads.py","tests/audio/test_voice_profile_exchange.py","tests/audio/test_voice_profiles.py","tests/packaging/test_installer_launcher_streams.py","tests/packaging/test_prepare_omnivoice_avx2_toolkit.py","tests/reader/test_live_playback_controls.py","tests/reader/test_live_speech.py","tests/reader/test_omnivoice_avx2_lease_routing.py","tests/reader/test_res02_live_source_boundaries.py","tests/reader/test_res02_live_transport.py","tests/reader/test_res02_long_language_route.py","tests/reader/test_res02_native_newlines.py","tests/reader/test_res02_speech_commit_guard.py","tests/reader/test_utterance_boundaries.py","tests/storage/test_voice_profile_backup.py","tests/ui/test_api_connections_locale.py","tests/ui/test_api_connections.py","tests/ui/test_audio_studio.py","tests/ui/test_engine_settings.py","tests/ui/test_managed_voice_profiles.py","tests/ui/test_omnivoice_toolkit_setup.py","tests/ui/test_res13_engine_locale.py","tests/ui/test_res13_engine_projection.py","tests/ui/test_res13_studio_action_locale.py","tests/ui/test_studio_control_language.py","tests/packaging/test_local_model_setup.py","tests/test_transcription_diarization.py","tests/e2e/test_res06_local_llm_wait.py","tests/e2e/test_provider_transport_boundaries.py","tests/assistant/test_res06_prompt_studio_contract.py","tests/assistant/test_local_llm.py","tests/assistant/test_planning_handlers.py","tests/assistant/test_res06_proposal_review_source.py","tests/assistant/test_res06_final_review_admission.py","tests/assistant/test_res06_proposal_authority.py","tests/assistant/test_res09_local_header_budget.py","tests/audio/test_res01_named_openvoice_output_authority.py","tests/ui/test_res12_save_revision.py","tests/audio/test_res04_consolidation_receipt_bounds.py","tests/packaging/test_ci_check_spawn_origins.py"]'))
MANDATORY_CONTRACT_MODULES = (
    'tests/ui/test_media_conversion.py',
    'tests/storage/test_incremental_media_cancellation.py',
    'tests/storage/test_incremental_backup_cli.py',
    'tests/ui/test_incremental_backup_dialog.py',
)
EXACT_SCRIPT_CONTRACT_MODULES = (
    'scripts/qualification/res07/test_product_diarization_probe.py',
    'scripts/qualification/res07/test_product_smoke_matrix.py',
    'scripts/qualification/res07/test_score_observation.py',
)
EXACT_POSIX_SKIPS = json.loads('{"tests/audio/test_res12_audio_snapshot_reads.py::test_substituted_special_file_cannot_block[fifo-json]":"POSIX FIFO/symlink race","tests/audio/test_res12_audio_snapshot_reads.py::test_substituted_special_file_cannot_block[fifo-payload]":"POSIX FIFO/symlink race","tests/audio/test_res12_audio_snapshot_reads.py::test_substituted_special_file_cannot_block[fifo-snapshot]":"POSIX FIFO/symlink race","tests/audio/test_res12_audio_snapshot_reads.py::test_substituted_special_file_cannot_block[symlink-json]":"POSIX FIFO/symlink race","tests/audio/test_res12_audio_snapshot_reads.py::test_substituted_special_file_cannot_block[symlink-payload]":"POSIX FIFO/symlink race","tests/audio/test_res12_audio_snapshot_reads.py::test_substituted_special_file_cannot_block[symlink-snapshot]":"POSIX FIFO/symlink race"}')
SUBSETS = {
    'retained_audio': ('SEVEN_MODULES', 'RETAINED_AUDIO_NODE_SHA256'),
    'final_regression': ('FINAL_REGRESSION_MODULES', 'FINAL_REGRESSION_NODE_SHA256'),
}

WHEEL = 'tested-application-wheel/universal_research_library-0.2.0.dev3-py3-none-any.whl'
MIB = 1024 * 1024
SELECTED = {
    WHEEL: 64 * MIB,
    'source-wheel-proof.json': MIB,
    'tested-application-wheel.json': MIB,
    'application-source.json': MIB,
    'assembly.json': MIB,
    'transfer-base-manifest.json': 8 * MIB,
    'installed-bundle-manifest.json': 8 * MIB,
    'local-install-receipt.json': 8 * MIB,
    'focused-source-cohort.json': 8 * MIB,
    'focused-installed-cohort.json': 8 * MIB,
    'actual-owner-cmd/receipt.json': MIB,
}
REFERENCES = {
    'wheel': WHEEL,
    'source_wheel_proof': 'source-wheel-proof.json',
    'application_source': 'application-source.json',
    'base_manifest': 'transfer-base-manifest.json',
    'installed_manifest': 'installed-bundle-manifest.json',
    'assembly_receipt': 'assembly.json',
    'local_install_receipt': 'local-install-receipt.json',
    'focused_source_receipt': 'focused-source-cohort.json',
    'focused_installed_receipt': 'focused-installed-cohort.json',
    'owner_command_receipt': 'actual-owner-cmd/receipt.json',
}


def require(value, message):
    if not value:
        raise ValueError(message)


def decoded(raw):
    def pairs(items):
        result = {}
        for key, value in items:
            require(key not in result, 'Duplicate JSON key.')
            result[key] = value
        return result

    def nonfinite(_value):
        raise ValueError('Non-finite JSON number.')

    result = json.loads(raw, object_pairs_hook=pairs, parse_constant=nonfinite)
    require(type(result) is dict, 'An object receipt is required.')
    return result


def binding(profile=None):
    selected = dict(PROFILE if profile is None else profile)
    for key in ('source_commit', 'source_tree'):
        require(type(selected.get(key)) is str
                and re.fullmatch('[0-9a-f]{40}', selected[key]), 'Producer source is unbound.')
    for key in ('run_id', 'run_attempt', 'workflow_id', 'job_id'):
        require(type(selected.get(key)) is int and selected[key] > 0, 'Producer run/job is unbound.')
    for key in ('repository', 'workflow_path', 'branch', 'job_key', 'job_name'):
        require(selected.get(key) == PROFILE[key], 'Unexpected owner producer route.')
    source_expectations(selected)
    return selected


def stamp(info):
    return (info.st_dev, info.st_ino, info.st_mode, info.st_nlink,
            info.st_size, info.st_mtime_ns, info.st_ctime_ns)


def read(path, limit):
    path = Path(path)
    before = path.lstat()
    require(stat.S_ISREG(before.st_mode) and before.st_nlink == 1
            and not getattr(before, 'st_file_attributes', 0) & 0x400,
            'An independent regular input is required.')
    require(0 < before.st_size <= limit, 'Input exceeds its finite byte limit.')
    with path.open('rb', buffering=0) as stream:
        require(stamp(os.fstat(stream.fileno())) == stamp(before), 'Input changed before read.')
        raw = stream.read(limit + 1)
        require(len(raw) == before.st_size, 'Input size changed.')
        stream.seek(0)
        require(stream.read(limit + 1) == raw, 'Input bytes changed during read.')
        require(stamp(os.fstat(stream.fileno())) == stamp(before), 'Held input changed.')
        require(stamp(path.lstat()) == stamp(before), 'Named input changed.')
    return raw


def identity(raw):
    return {'bytes': len(raw), 'sha256': hashlib.sha256(raw).hexdigest()}


def write_raw(path, raw):
    with Path(path).open('xb', buffering=0) as stream:
        require(stream.write(raw) == len(raw), 'Incomplete receipt write.')
        stream.flush()
        os.fsync(stream.fileno())
    require(read(path, max(len(raw), 1)) == raw, 'Receipt readback differs.')


def write_new(path, value):
    write_raw(path, (json.dumps(value, sort_keys=True, indent=2) + '\n').encode('utf-8'))


def admit_run(run, jobs, selected):
    p = binding(selected)
    require(type(run.get('id')) is int and run['id'] == p['run_id']
            and run.get('workflow_id') == p['workflow_id']
            and run.get('head_sha') == p['source_commit']
            and run.get('head_branch') == p['branch']
            and run.get('path') == p['workflow_path']
            and run.get('event') == 'push'
            and type(run.get('run_attempt')) is int and run['run_attempt'] == p['run_attempt']
            and run.get('status') == 'completed' and run.get('conclusion') == 'success',
            'The exact owner producer run has not succeeded.')
    require(jobs.get('total_count') == 1 and type(jobs.get('jobs')) is list
            and len(jobs['jobs']) == 1, 'The exact single owner job is required.')
    job = jobs['jobs'][0]
    require(type(job.get('id')) is int and job['id'] == p['job_id']
            and job.get('run_id') == p['run_id'] and job.get('head_sha') == p['source_commit']
            and job.get('name') == p['job_name']
            and job.get('status') == 'completed' and job.get('conclusion') == 'success',
            'The final exact owner job has not succeeded.')
    require(type(job.get('steps')) is list and bool(job['steps'])
            and type(job.get('runner_id')) is int and job['runner_id'] > 0,
            'The owner job lacks actual runner execution.')
    admit_contract_steps(job, p)
    return {'run_id': p['run_id'], 'run_attempt': p['run_attempt'],
            'workflow_id': p['workflow_id'], 'job_id': p['job_id'],
            'job_name': p['job_name'], 'status': 'SUCCESS'}


def admit_artifact(listing, selected):
    p = binding(selected)
    require(type(listing.get('total_count')) is int and 0 < listing['total_count'] <= 100
            and type(listing.get('artifacts')) is list
            and len(listing['artifacts']) == listing['total_count'], 'Incomplete artifact listing.')
    name = 'Resonance-owner-install-evidence-' + p['source_commit']
    matches = [row for row in listing['artifacts'] if row.get('name') == name]
    require(len(matches) == 1, 'One exact original owner evidence artifact is required.')
    row = matches[0]
    require(type(row.get('id')) is int and row['id'] > 0 and row.get('expired') is False
            and type(row.get('size_in_bytes')) is int and 0 < row['size_in_bytes'] <= 512 * MIB
            and type(row.get('digest')) is str and re.fullmatch('sha256:[0-9a-f]{64}', row['digest'])
            and row.get('workflow_run', {}).get('id') == p['run_id']
            and row['workflow_run'].get('head_sha') == p['source_commit'],
            'The original owner artifact identity is invalid.')
    return {key: row[key] for key in ('id', 'name', 'size_in_bytes', 'digest')}


def api_admission(output):
    p = binding()  # Unknown identities fail before token access or networking.
    require(os.environ.get('GITHUB_REPOSITORY') == p['repository'], 'Unexpected repository.')
    token = os.environ['ACTIONS_READ_TOKEN']
    require(bool(token), 'A read-only Actions token is required.')

    class NoRedirect(urllib.request.HTTPRedirectHandler):
        def redirect_request(self, *args, **kwargs):
            return None

    client = urllib.request.build_opener(NoRedirect())
    def get(relative):
        request = urllib.request.Request('https://api.github.com/repos/' + p['repository'] + relative,
            headers={'Authorization': 'Bearer ' + token, 'Accept': 'application/vnd.github+json',
                     'X-GitHub-Api-Version': '2022-11-28'})
        with client.open(request, timeout=30) as response:
            require(response.status == 200, 'Actions metadata was not returned.')
            raw = response.read(2 * MIB + 1)
        require(len(raw) <= 2 * MIB, 'Actions metadata exceeds its bound.')
        return raw, decoded(raw)

    prefix = '/actions/runs/' + str(p['run_id'])
    run_raw, run = get(prefix)
    jobs_raw, jobs = get(prefix + '/attempts/' + str(p['run_attempt']) + '/jobs?per_page=100')
    owner = admit_run(run, jobs, p)
    artifact_raw, listing = get(prefix + '/artifacts?per_page=100')
    artifact = admit_artifact(listing, p)
    originals = {}
    for name, raw in [('owner-producer-run.json', run_raw), ('owner-producer-attempt-jobs.json', jobs_raw),
                      ('owner-producer-artifacts.json', artifact_raw)]:
        write_raw(output.parent / name, raw)
        originals[name] = identity(raw)
    record = {'schema': 1, 'status': 'EXACT_SUCCESSFUL_OWNER_PRODUCER', 'binding': p,
              'owner_job': owner, 'artifact': artifact,
              'original_api_metadata': originals}
    write_new(output, record)
    with open(os.environ['GITHUB_OUTPUT'], 'a', encoding='utf-8') as stream:
        stream.write('artifact_id=' + str(artifact['id']) + '\n')
    return record


def extract_inputs(download, destination, admission, selected=None):
    p = binding(selected)
    require(admission.get('status') == 'EXACT_SUCCESSFUL_OWNER_PRODUCER'
            and admission.get('binding') == p, 'Artifact admission is not for this producer.')
    require(admission.get('owner_job') == {
        'run_id': p['run_id'], 'run_attempt': p['run_attempt'], 'workflow_id': p['workflow_id'],
        'job_id': p['job_id'], 'job_name': p['job_name'], 'status': 'SUCCESS'},
        'Exact successful owner job admission is absent.')
    artifact = admission['artifact']
    require(artifact.get('name') == 'Resonance-owner-install-evidence-' + p['source_commit']
            and type(artifact.get('id')) is int and artifact['id'] > 0
            and type(artifact.get('size_in_bytes')) is int and artifact['size_in_bytes'] > 0
            and type(artifact.get('digest')) is str and re.fullmatch('sha256:[0-9a-f]{64}', artifact['digest']),
            'Saved original owner artifact identity differs.')
    entries = list(download.iterdir())
    require(len(entries) == 1, 'One original downloaded artifact file is required.')
    incoming = entries[0]
    before = incoming.lstat()
    require(stat.S_ISREG(before.st_mode) and before.st_nlink == 1
            and not getattr(before, 'st_file_attributes', 0) & 0x400, 'Invalid artifact file.')
    require(before.st_size == artifact['size_in_bytes'] <= 512 * MIB, 'Artifact byte count differs.')
    require(not destination.exists(), 'A new owned evidence directory is required.')
    retained = {}
    with incoming.open('rb', buffering=0) as stream:
        require(stamp(os.fstat(stream.fileno())) == stamp(before), 'Artifact identity changed.')
        checksum = hashlib.file_digest(stream, 'sha256').hexdigest()
        require('sha256:' + checksum == artifact['digest'], 'Artifact digest differs before ZIP parsing.')
        end = zipfile._EndRecData(stream)
        require(end is not None and end[zipfile._ECD_SIZE] <= 32 * MIB
                and end[zipfile._ECD_ENTRIES_TOTAL] <= 50000
                and end[zipfile._ECD_ENTRIES_THIS_DISK] == end[zipfile._ECD_ENTRIES_TOTAL]
                and end[zipfile._ECD_DISK_NUMBER] == end[zipfile._ECD_DISK_START] == 0
                and 0 <= end[zipfile._ECD_OFFSET] <= end[zipfile._ECD_OFFSET] + end[zipfile._ECD_SIZE] <= before.st_size,
                'ZIP central directory exceeds the existing finite contract.')
        stream.seek(0)
        with zipfile.ZipFile(stream) as archive:
            infos = archive.infolist()
            require(len(infos) == end[zipfile._ECD_ENTRIES_TOTAL]
                    and sum(info.file_size for info in infos) <= 2 * 1024 * MIB,
                    'ZIP entry count or total unpacked size exceeds its bound.')
            chosen = {}
            for info in infos:
                require(len(info.filename) <= 1024, 'ZIP member name exceeds its bound.')
                if info.filename not in SELECTED:
                    continue
                require(info.filename not in chosen and info.orig_filename == info.filename
                        and not info.is_dir() and stat.S_IFMT(info.external_attr >> 16) in (0, stat.S_IFREG)
                        and not info.external_attr & (stat.FILE_ATTRIBUTE_DIRECTORY | stat.FILE_ATTRIBUTE_REPARSE_POINT)
                        and not info.flag_bits & (1 | 0x40 | 0x2000)
                        and info.compress_type in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED)
                        and 0 < info.file_size <= SELECTED[info.filename], 'Invalid selected ZIP member.')
                chosen[info.filename] = info
            require(set(chosen) == set(SELECTED), 'Every literal owner proof input is required once.')
            destination.mkdir()
            for relative, limit in SELECTED.items():
                path = destination / relative
                path.parent.mkdir(parents=True, exist_ok=True)
                count, digest = 0, hashlib.sha256()
                with archive.open(chosen[relative]) as source, path.open('xb', buffering=0) as output:
                    while block := source.read(MIB):
                        count += len(block)
                        require(count <= limit and count <= chosen[relative].file_size, 'ZIP member grew.')
                        require(output.write(block) == len(block), 'Incomplete selected member write.')
                        digest.update(block)
                    output.flush()
                    os.fsync(output.fileno())
                require(count == chosen[relative].file_size, 'Selected member byte count differs.')
                retained[relative] = identity(read(path, limit))
                require(retained[relative] == {'bytes': count, 'sha256': digest.hexdigest()}, 'Selected bytes changed.')
        stream.seek(0)
        require(hashlib.file_digest(stream, 'sha256').hexdigest() == checksum
                and stamp(os.fstat(stream.fileno())) == stamp(before)
                and stamp(incoming.lstat()) == stamp(before), 'Original artifact changed during extraction.')
    for relative, expected in retained.items():
        require(identity(read(destination / relative, SELECTED[relative])) == expected,
                'Earlier retained input changed during later copy/flush.')
    return {'schema': 1, 'status': 'OWNER_WHEEL_INPUTS_RETAINED', 'binding': p, 'artifact': artifact,
            'selected_inputs': retained, 'archive_entries': len(infos),
            'archive_declared_unpacked_bytes': sum(info.file_size for info in infos),
            'application_execution': 'NOT_RUN', 'execution_profile': 'fresh_venv_exact_tested_owner_wheel',
            'owner_installed_I_execution': 'NOT_RUN'}


def nodes_digest(nodes):
    require(len(nodes) == len(set(nodes)), 'Duplicate primary case identity.')
    return hashlib.sha256(json.dumps(sorted(nodes), ensure_ascii=True,
        separators=(',', ':')).encode('ascii')).hexdigest()


def contract_module_path(name):
    return type(name) is str and (
        re.fullmatch(r'tests/(?:[A-Za-z0-9_]+/)*test_[A-Za-z0-9_]+\.py', name) is not None
        or name in EXACT_SCRIPT_CONTRACT_MODULES)


def source_expectations(selected):
    expected = SOURCE_EXPECTATIONS
    require(type(expected) is dict, 'Reviewed source expectations are unbound.')
    require(expected.get('source_commit') == selected['source_commit']
            and expected.get('source_tree') == selected['source_tree'],
            'Source expectations belong to another producer.')
    for key in ('controller_blob', 'driver_blob'):
        require(type(expected.get(key)) is str and re.fullmatch('[0-9a-f]{40}', expected[key]),
                'Source authority blob is unbound.')
    for key in ('collection_sha256', 'nodeids_sha256'):
        require(type(expected.get(key)) is str and re.fullmatch('[0-9a-f]{64}', expected[key]),
                'Independent source collection fingerprint is unbound.')
    for key in ('collected', 'production_files', 'production_python_files',
                'runtime_python_files', 'wheel_payload_files', 'locked_dependencies'):
        require(type(expected.get(key)) is int and expected[key] > 0,
                'Source inventory count is unbound.')
    modules = expected.get('modules')
    require(type(modules) is dict and set(RETAINED_MODULES) <= set(modules),
            'An original whole focused source module is absent.')
    for name, row in modules.items():
        require(type(name) is str and re.fullmatch(r'tests/(?:[A-Za-z0-9_]+/)*test_[A-Za-z0-9_]+\.py', name)
                and type(row) is dict and set(row) == {'blob', 'case_count', 'nodeids_sha256'},
                'A complete source module identity is required.')
        require(type(row['blob']) is str and re.fullmatch('[0-9a-f]{40}', row['blob'])
                and type(row['case_count']) is int and row['case_count'] > 0
                and type(row['nodeids_sha256']) is str and re.fullmatch('[0-9a-f]{64}', row['nodeids_sha256']),
                'Source module expectation is unbound.')
    require(sum(row['case_count'] for row in modules.values()) == expected['collected']
            and expected['collected'] > len(EXACT_POSIX_SKIPS), 'Source collection total differs.')
    subsets = expected.get('subsets')
    require(type(subsets) is dict and set(subsets) == set(SUBSETS), 'Source subset expectations are absent.')
    for row in subsets.values():
        require(type(row) is dict and set(row) == {'modules', 'case_count', 'nodeids_sha256'}
                and type(row['modules']) is list and bool(row['modules'])
                and len(row['modules']) == len(set(row['modules']))
                and set(row['modules']) <= set(modules), 'Invalid source subset inventory.')
        require(type(row['case_count']) is int
                and row['case_count'] == sum(modules[name]['case_count'] for name in row['modules'])
                and type(row['nodeids_sha256']) is str and re.fullmatch('[0-9a-f]{64}', row['nodeids_sha256']),
                'Invalid source subset fingerprint.')
    paired = expected.get('paired_contracts')
    require(type(paired) is dict and set(paired) == {'workflow_blob', 'module_blobs', 'gates'}
            and type(paired['workflow_blob']) is str
            and re.fullmatch('[0-9a-f]{40}', paired['workflow_blob']),
            'Paired owner contract expectations are unbound.')
    contract_modules = paired['module_blobs']
    require(type(contract_modules) is dict and set(MANDATORY_CONTRACT_MODULES) <= set(contract_modules),
            'A mandatory paired whole module is absent.')
    for name, digest in contract_modules.items():
        require(contract_module_path(name)
                and type(digest) is str and re.fullmatch('[0-9a-f]{40}', digest),
                'Paired module source identity is unbound.')
    gates = paired['gates']
    require(type(gates) is dict and set(gates) == {'source', 'installed'},
            'Both owner whole-module contract gates are required.')
    for gate in gates.values():
        require(type(gate) is dict and set(gate) == {'step_name', 'step_sha256', 'command_sha256', 'selectors'}
                and type(gate['step_name']) is str and 0 < len(gate['step_name']) <= 256
                and '\n' not in gate['step_name'] and '\r' not in gate['step_name'],
                'Owner contract step identity is unbound.')
        require(all(type(gate[key]) is str and re.fullmatch('[0-9a-f]{64}', gate[key])
                    for key in ('step_sha256', 'command_sha256')), 'Owner contract digest is unbound.')
        selectors = gate['selectors']
        require(type(selectors) is list and bool(selectors)
                and all(contract_module_path(name)
                        for name in selectors)
                and len(selectors) == len(set(selectors)) and set(contract_modules) <= set(selectors),
                'Paired whole-module selector coverage differs.')
    require(gates['source']['step_name'] != gates['installed']['step_name'],
            'Source and installed contract gates must be separate steps.')
    return expected


def owner_contract_step(workflow, name):
    text = workflow.decode('utf-8')
    header = '      - name: ' + name + '\n'
    require(text.count(header) == 1, 'Required owner workflow step is missing or duplicated.')
    start = text.index(header)
    end = text.find('\n      - ', start + len(header))
    require(end >= 0, 'Required owner contract step boundary is absent.')
    block = text[start:end]
    require(block.count('        run: |\n') == 1
            and not re.search(r'^        (?:if|continue-on-error):', block, re.M),
            'Owner contract step is conditional or permits ignored errors.')
    return block.encode('utf-8')


def owner_contract_command(step, mode):
    require(mode in ('source', 'installed'), 'Unknown owner contract mode.')
    suffix = " 2>&1 | Tee-Object 'owner-install-results/" + mode + "-contracts.txt'"
    lines = [line.strip() for line in step.decode('utf-8').splitlines()
             if 'scripts/ci_check.py ' in line and line.strip().endswith(suffix)]
    require(len(lines) == 1, 'One exact original whole-module invocation is required.')
    command = lines[0]
    prefix = ('python -B scripts/ci_check.py ' if mode == 'source' else
              '& $installed -I -B -X utf8 scripts/ci_check.py --installed --jobs 2 ')
    require(command.startswith(prefix), 'Owner source/installed invocation mode differs.')
    selectors = command[len(prefix):-len(suffix)].split()
    if mode == 'source' and len(selectors) >= 2 and selectors[0] == '--jobs':
        require(selectors[1] in ('1', '2', '3', '4'), 'Invalid source job count.')
        selectors = selectors[2:]
    require(selectors and len(selectors) == len(set(selectors))
            and all(contract_module_path(name)
                    for name in selectors), 'Contract invocation does not select complete whole modules.')
    return selectors, hashlib.sha256(command.encode('utf-8')).hexdigest()


def admit_contract_steps(job, selected):
    gates = source_expectations(selected)['paired_contracts']['gates']
    steps = job.get('steps')
    require(type(steps) is list and all(type(step) is dict for step in steps),
            'Original owner step metadata is absent.')
    for gate in gates.values():
        matches = [step for step in steps if step.get('name') == gate['step_name']]
        require(len(matches) == 1 and matches[0].get('status') == 'completed'
                and matches[0].get('conclusion') == 'success',
                'A required owner contract step was missing, duplicated, skipped or unsuccessful.')


def expectations_digest(expected):
    return hashlib.sha256(json.dumps(expected, ensure_ascii=True, sort_keys=True,
        separators=(',', ':')).encode('ascii')).hexdigest()


def verify_source_expectations(project):
    selected = binding()
    expected = source_expectations(selected)
    root = project.parent
    def git(*args):
        return subprocess.check_output(['git', '--no-replace-objects', '-C', str(root), *args], text=True).strip()
    require(git('rev-parse', 'HEAD') == selected['source_commit']
            and git('rev-parse', 'HEAD^{tree}') == selected['source_tree']
            and not git('status', '--porcelain', '--untracked-files=no'), 'Final source checkout differs.')
    def source_file(relative, wanted=None):
        raw = read(root / relative, 2 * MIB)
        digest = hashlib.sha1(b'blob ' + str(len(raw)).encode() + b'\0' + raw).hexdigest()
        require(digest == git('rev-parse', 'HEAD:' + relative)
                and (wanted is None or digest == wanted), 'Reviewed source bytes differ: ' + relative)
        return raw
    controller_raw = source_file(CONTROLLER_PATH, expected['controller_blob'])
    source_file(DRIVER_PATH, expected['driver_blob'])
    control = {'__name__': '_reviewed_owner_cohort', '__file__': str(root / CONTROLLER_PATH)}
    exec(compile(controller_raw, str(root / CONTROLLER_PATH), 'exec'), control)
    require(control['MODULES'] == {name: row['blob'] for name, row in expected['modules'].items()}
            and control['EXPECTED_COHORT_CASES'] == expected['collected']
            and control['EXPECTED_PRODUCTION_FILES'] == expected['production_files']
            and control['EXPECTED_PRODUCTION_PYTHON_FILES'] == expected['production_python_files']
            and control['EXPECTED_INSTALLED_PYTHON_FILES'] == expected['runtime_python_files']
            and control['EXPECTED_SKIPS'] == EXACT_POSIX_SKIPS, 'Frozen expectations differ from final source controls.')
    require(set(control['KNOWN_COUNTS']) <= set(expected['modules'])
            and all(expected['modules'][name]['case_count'] == count
                    for name, count in control['KNOWN_COUNTS'].items()), 'Known source module count differs.')
    for key, (module_key, digest_key) in SUBSETS.items():
        row = expected['subsets'][key]
        require(row['modules'] == list(control[module_key]) and row['nodeids_sha256'] == control[digest_key],
                'Source-owned subset expectation differs.')
    for name, row in expected['modules'].items():
        source_file('carr-library/' + name, row['blob'])
    lock = source_file('carr-library/packaging/windows-semantic-cp311.lock').decode('utf-8')
    require(len(re.findall(r'^([A-Za-z0-9_.-]+)==([^\s]+)', lock, re.M)) == expected['locked_dependencies'],
            'Final source dependency count differs.')
    paired = expected['paired_contracts']
    workflow = source_file(selected['workflow_path'], paired['workflow_blob'])
    for name, digest in paired['module_blobs'].items():
        source_file('carr-library/' + name, digest)
    for mode, gate in paired['gates'].items():
        step = owner_contract_step(workflow, gate['step_name'])
        require(hashlib.sha256(step).hexdigest() == gate['step_sha256'],
                'Reviewed owner contract step bytes differ.')
        selectors, command_sha256 = owner_contract_command(step, mode)
        require(selectors == gate['selectors'] and command_sha256 == gate['command_sha256'],
                'Reviewed owner contract invocation differs.')
    source_file(selected['workflow_path'], paired['workflow_blob'])
    source_file(CONTROLLER_PATH, expected['controller_blob'])
    require(not git('status', '--porcelain', '--untracked-files=no'), 'Source changed during expectation admission.')
    return expected


def admit_cohort(cohort, mode, selected):
    expected = source_expectations(selected)
    modules = expected['modules']
    require(cohort.get('status') == 'PASS' and cohort.get('mode') == mode
            and cohort.get('producer_commit') == selected['source_commit']
            and cohort.get('producer_tree') == selected['source_tree']
            and cohort.get('collected') == expected['collected']
            and cohort.get('passed') == expected['collected'] - len(EXACT_POSIX_SKIPS)
            and cohort.get('skipped') == len(EXACT_POSIX_SKIPS)
            and cohort.get('unchanged_production_files') == expected['production_files']
            and cohort.get('unchanged_production_python_files') == expected['production_python_files']
            and cohort.get('errors') == []
            and all(type(cohort.get(key)) is int for key in ('collected', 'passed', 'skipped',
                'unchanged_production_files', 'unchanged_production_python_files')),
            'Exact source/installed whole focused cohort did not pass.')
    require(cohort.get('module_blobs') == {name: row['blob'] for name, row in modules.items()},
            'Cohort module map differs from reviewed source.')
    records = cohort.get('records')
    require(type(records) is list and len(records) == len(modules)
            and all(type(row) is dict and type(row.get('module')) is str for row in records)
            and {row['module'] for row in records} == set(modules), 'Whole source module coverage differs.')
    all_cases, by_module = [], {}
    for row in records:
        name = row['module']; wanted = modules[name]
        require(row.get('blob') == wanted['blob'] and row.get('status') == 'PASS'
                and type(row.get('pytest_exit')) is int and row['pytest_exit'] == 0
                and row.get('errors') == [] and row.get('failed') == row.get('case_errors') == 0
                and all(type(row.get(key)) is int for key in ('collected', 'passed', 'skipped', 'failed', 'case_errors')),
                'Whole source module did not pass with its exact blob.')
        cases = row.get('cases')
        require(type(cases) is list and len(cases) == wanted['case_count']
                and all(type(case) is dict and type(case.get('nodeid')) is str
                        and case['nodeid'].startswith(name + '::') for case in cases),
                'Primary source case inventory differs.')
        require(nodes_digest([case['nodeid'] for case in cases]) == wanted['nodeids_sha256'],
                'Primary source case fingerprint differs.')
        skips = {node: reason for node, reason in EXACT_POSIX_SKIPS.items() if node.startswith(name + '::')}
        observed = {}
        for case in cases:
            if case['nodeid'] in skips:
                skip = case.get('skip')
                require(case.get('outcome') == 'SKIPPED' and type(skip) is dict
                        and skip.get('type') == 'pytest.skip' and skip.get('message') == skips[case['nodeid']],
                        'Exact source POSIX skip differs.')
                observed[case['nodeid']] = skips[case['nodeid']]
            else:
                require(case.get('outcome') == 'PASSED' and case.get('skip') is None,
                        'A required source case did not pass.')
        require(observed == skips and row.get('collected') == wanted['case_count']
                and row.get('skipped') == len(skips) and row.get('passed') == wanted['case_count'] - len(skips),
                'Source module outcome totals differ.')
        by_module[name] = cases; all_cases.extend(cases)
    require(len(all_cases) == expected['collected']
            and nodes_digest([case['nodeid'] for case in all_cases]) == expected['nodeids_sha256'],
            'Complete source primary case inventory differs.')
    for key, row in expected['subsets'].items():
        nodes = [case['nodeid'] for name in row['modules'] for case in by_module[name]]
        require(len(nodes) == row['case_count'] and nodes_digest(nodes) == row['nodeids_sha256']
                and cohort.get(key + '_cases') == row['case_count']
                and cohort.get(key + '_node_sha256') == row['nodeids_sha256'],
                'Source-owned subset receipt differs.')
    return {case['nodeid']: case for case in all_cases}


def admit_owner_inputs(incoming, expected_proof, selected=None):
    p = binding(selected)
    expected = source_expectations(p)
    raw = {name: read(incoming / name, limit) for name, limit in SELECTED.items()}
    rows = {name: decoded(data) for name, data in raw.items() if name != WHEEL}
    tested = rows['tested-application-wheel.json']
    require(tested.get('schema') == 'resonance.owner-tested-wheel/1' and tested.get('status') == 'PASS'
            and tested.get('source_commit') == p['source_commit'] and tested.get('source_tree') == p['source_tree']
            and type(tested.get('source_run_id')) is int and tested['source_run_id'] == p['run_id']
            and type(tested.get('source_run_attempt')) is int and tested['source_run_attempt'] == p['run_attempt']
            and tested.get('source_job') == p['job_key'] and tested.get('source_job_name') == p['job_name']
            and tested.get('source_workflow') == p['workflow_path']
            and tested.get('scope') == 'ORIGINAL_WHEEL_FROM_UNCHANGED_TRANSFER_B_AND_ACTUAL_OWNER_INSTALLED_I'
            and tested.get('consumer_admission') == 'REQUIRES_FINAL_SUCCESS_OF_THIS_EXACT_OWNER_RUN_AND_JOB'
            and tested.get('wheel_rebuilt_for_retention') is False
            and tested.get('transferred_supplemental_runtime') is False and tested.get('transferred_ffmpeg') is False
            and tested.get('payload_files') == expected['wheel_payload_files'] and tested.get('required_runtime_files') == expected['runtime_python_files'],
            'Tested wheel receipt belongs to a different owner job.')
    for key, name in REFERENCES.items():
        require(tested.get(key) == {'relative_path': name, **identity(raw[name])}, 'Retained input hash differs: ' + key)
    proof = expected_proof
    require(proof.get('source_commit') == p['source_commit'] and proof.get('source_tree') == p['source_tree']
            and proof.get('payload_files') == expected['wheel_payload_files'] and proof.get('required_runtime_files') == expected['runtime_python_files']
            and proof.get('wheel_sha256') == identity(raw[WHEEL])['sha256'], 'Wheel is not the exact reviewed source payload.')
    require(rows['source-wheel-proof.json'] == dict(status='PASS', **proof)
            and rows['application-source.json'] == proof, 'Original source-wheel proof differs.')
    base, installed = rows['transfer-base-manifest.json'], rows['installed-bundle-manifest.json']
    bsha, isha = (identity(raw[name])['sha256'] for name in ('transfer-base-manifest.json', 'installed-bundle-manifest.json'))
    require(tested.get('base_manifest_sha256') == bsha and tested.get('installed_manifest_sha256') == isha,
            'Original B/I manifest identity differs.')
    for manifest in (base, installed):
        require(type(manifest.get('schema')) is int and manifest['schema'] == 1
                and manifest.get('source_commit') == p['source_commit'] and manifest.get('source_tree') == p['source_tree']
                and all(manifest.get(key) is True for key in ('bundled_python', 'bundled_model', 'bundled_ocr', 'bundled_launcher'))
                and not manifest.get('bundled_audio_runtime', False), 'Invalid exact owner manifest.')
    require(base.get('bundled_native_runtime', False) is False and installed.get('bundled_native_runtime') is True,
            'B/I native supplement roles differ.')
    require(not any(name.startswith(('native-runtime/', 'audio-runtime/')) for name in base['files']), 'Transfer base contains a local supplement.')
    added = set(installed['files']) - set(base['files'])
    require(added and all(name.startswith('native-runtime/') for name in added)
            and all(installed['files'].get(name) == digest for name, digest in base['files'].items())
            and installed == dict(base, bundled_native_runtime=True, files=installed['files']),
            'Installed I changes the original transfer base beyond its declared native supplement.')
    require(base['files'].get('wheelhouse/' + Path(WHEEL).name) == proof['wheel_sha256']
            and base['files'].get('application-source.json') == identity(raw['application-source.json'])['sha256'],
            'Retained wheel/source proof is not sealed in B and I.')
    assembly, local = rows['assembly.json'], rows['local-install-receipt.json']
    require(assembly.get('schema') == 1 and assembly.get('status') == 'ASSEMBLED_NOT_QUALIFIED'
            and assembly.get('source_commit') == p['source_commit'] and assembly.get('manifest_sha256') == bsha
            and assembly.get('installation_route') == 'owner-local' and assembly.get('setup_entrypoint') == 'SetupOnThisPC.cmd'
            and assembly.get('local_native_runtime') == assembly.get('local_audio_runtime') == 'NOT_TRANSFERRED',
            'Original owner assembly receipt differs.')
    require(local.get('schema') == 1 and local.get('status') == local.get('installation') == local.get('audio') == 'PASS'
            and local.get('process_cleanup') == 'CONFIRMED' and 'error' not in local
            and local.get('source_commit') == p['source_commit'] and local.get('source_tree') == p['source_tree']
            and local.get('source_manifest_sha256') == bsha and local.get('installed_manifest_sha256') == isha
            and local.get('wheel_sha256') == proof['wheel_sha256'] and local.get('source_bundle') == assembly.get('bundle'),
            'Actual owner installation receipt differs.')
    bundle = PureWindowsPath(local['bundle'])
    require(bundle.is_absolute() and '..' not in bundle.parts
            and PureWindowsPath(local['installed_python']) == bundle / '.venv/Scripts/python.exe',
            'Owner installed interpreter identity differs.')
    steps = local['steps']
    require(type(steps) is list and [row['name'] for row in steps] == [
        'helper-venv', 'helper-pip', 'helper-wheel-install', 'native-prepare', 'native-attach', 'offline-install', 'local-audio']
        and all(row.get('status') == 'PASS' and type(row.get('exit_code')) is int and row['exit_code'] == 0 for row in steps),
        'Every actual owner setup stage must have passed.')
    cohorts = [rows['focused-source-cohort.json'], rows['focused-installed-cohort.json']]
    owners = []
    for mode, cohort in zip(('source', 'installed'), cohorts):
        admit_cohort(cohort, mode, p)
        owner = cohort['owner_before'];owners.append(owner)
        require(owner == cohort['owner_after'] and owner.get('scope') == 'ORIGINAL_TRANSFER_B_TO_ACTUAL_OWNER_INSTALLED_I'
                and owner.get('source_commit') == p['source_commit'] and owner.get('source_tree') == p['source_tree']
                and owner.get('base_manifest') == identity(raw['transfer-base-manifest.json'])
                and owner.get('installed_manifest') == identity(raw['installed-bundle-manifest.json'])
                and owner.get('assembly_receipt_sha256') == identity(raw['assembly.json'])['sha256']
                and owner.get('setup_receipt_sha256') == identity(raw['local-install-receipt.json'])['sha256']
                and owner.get('application_wheel') == {'path': 'wheelhouse/' + Path(WHEEL).name, 'sha256': proof['wheel_sha256']}
                and owner.get('bundle') == local['bundle'], 'Focused B/I evidence identity differs.')
    require(owners[0] == owners[1] and cohorts[0]['module_blobs'] == cohorts[1]['module_blobs']
            and cohorts[1].get('exact_source_installed_case_identity') is True
            and cohorts[1].get('installed_package_and_original_complete_seal') == 'UNCHANGED'
            and cohorts[1]['installed_identity']['declared_python_files'] == expected['runtime_python_files'],
            'Installed owner cohort has no exact source parity and unchanged seal.')
    source_cases = [case for row in cohorts[0]['records'] for case in row['cases']]
    installed_cases = [case for row in cohorts[1]['records'] for case in row['cases']]
    left = {row['nodeid']: row for row in source_cases}
    right = {row['nodeid']: row for row in installed_cases}
    require(len(left) == len(right) == len(source_cases) == len(installed_cases) == expected['collected']
            and left == right and sum(row['outcome'] == 'PASSED' for row in source_cases) == expected['collected'] - len(EXACT_POSIX_SKIPS)
            and sum(row['outcome'] == 'SKIPPED' for row in source_cases) == len(EXACT_POSIX_SKIPS),
            'Retained source and installed case identities/outcomes differ.')
    command = rows['actual-owner-cmd/receipt.json']
    require(command.get('schema') == 'resonance.owner-command/1' and command.get('status') == 'PASS'
            and command.get('source_commit') == p['source_commit'] and command.get('source_tree') == p['source_tree']
            and command.get('entrypoint') == 'SetupOnThisPC.cmd' and command.get('process_type') == 'JobProcess'
            and type(command.get('exit_code')) is int and command['exit_code'] == 0
            and command.get('process_cleanup') == 'CONFIRMED' and command.get('transfer_base_unchanged') is True
            and command.get('base_manifest_sha256') == bsha and command.get('installed_manifest_sha256') == isha
            and command.get('local_install_receipt_sha256') == identity(raw['local-install-receipt.json'])['sha256']
            and command.get('errors') == [], 'Original owner command did not pass for these exact B/I bytes.')
    for name, data in raw.items():
        require(read(incoming / name, SELECTED[name]) == data, 'Owner input changed after provenance admission.')
    return {'schema': 1, 'status': 'EXACT_OWNER_TESTED_WHEEL_ADMITTED', 'binding': p,
            'source_expectations_sha256': expectations_digest(expected),
            'application_wheel': proof, 'base_manifest_sha256': bsha, 'installed_manifest_sha256': isha,
            'retained_inputs': {name: identity(data) for name, data in raw.items()},
            'owner_job_evidence': 'ORIGINAL_B_TO_ACTUAL_I_RECEIPTS',
            'execution_profile': 'fresh_venv_exact_tested_owner_wheel', 'owner_installed_I_execution': 'NOT_RUN',
            'application_rebuild': 'NOT_RUN', 'native_nvda': 'NOT_RUN', 'manual_nvda': 'NOT_RUN'}


def verify_owner_wheel(incoming, project):
    p = binding()
    verify_source_expectations(project)
    verifier = runpy.run_path(str(project / 'packaging/source_wheel.py'))
    proof = verifier['verify_application_wheel'](incoming / WHEEL, project.parent, p['source_commit'])
    return admit_owner_inputs(incoming, proof, p)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('operation', choices=('api', 'extract'))
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--admission', type=Path)
    parser.add_argument('--download', type=Path)
    parser.add_argument('--destination', type=Path)
    args = parser.parse_args()
    if args.operation == 'api':
        result = api_admission(args.output)
    else:
        binding()
        require(args.admission and args.download and args.destination, 'Extraction paths are required.')
        result = extract_inputs(args.download, args.destination, decoded(read(args.admission, 2 * MIB)))
        write_new(args.output, result)
    print(json.dumps(result, sort_keys=True))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
