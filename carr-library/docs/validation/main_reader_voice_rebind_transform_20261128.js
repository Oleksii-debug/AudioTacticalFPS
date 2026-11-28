// Pure, review-only reader materialization from exact observed voice-host collection.
// No I/O, tests, workflow launch, archive read, current main target or census write.
// The historical 76/15 and additive 27/2 parser controls remain unchanged.
(function(){
const POLICY = {
  "schema": "carr.main-reader-voice-rebind-transform-policy/1",
  "baseline_reader_commit": "3647a4f275f6d55a0d9e65c47e8b15583c0f3cbd",
  "historical_metadata_commit": "8f42cb323e6f6b8898676dce1f7491a88b98ef8a",
  "baseline_census_commit": "4442517145c6752d275f3efc319ad56c351309e3",
  "reviewed_application": {
    "commit": "07a2d947ce6bea8c845da998b7561a0c84cc6b24",
    "tree": "b80032b3b5e13da25e3269170e218f45f65693b8"
  },
  "reader_path": "carr-library/scripts/main_artifact_reader.py",
  "canonical_config_path": "carr-library/scripts/main_artifact_reader.canonical.json",
  "active_config_path": "carr-library/scripts/main_artifact_reader.json",
  "overlay_path": "carr-library/docs/validation/FINAL_MAIN_ARTIFACT_READ_PLAN_CANONICAL_20261128.json",
  "wheel_path": "carr-library/docs/validation/FINAL_MAIN_PUBLIC_WHEEL_READ_CANONICAL_20261128.json",
  "design_path": "carr-library/docs/validation/CANONICAL_MAIN_READER_DESIGN_20261128.json",
  "v3_path": "carr-library/scripts/v3_acceptance_oracles.json",
  "constant_names": [
    "CANONICAL_REVIEWED_BINDINGS",
    "CANONICAL_POPULATIONS",
    "CANONICAL_CENSUS_SHA256",
    "CANONICAL_COLLECTION_RECEIPTS"
  ],
  "masked_reader_sha256": "aceee27bc741cb761b49d44c9c086e938f9b1bc97524927e0331236438b6dad4",
  "metadata_max_bytes": 4194304,
  "baseline_files": [
    {
      "path": "carr-library/scripts/main_artifact_reader.py",
      "blob": "ab4a1dccb0b23e143598997cd28cdb072144b9ea",
      "sha256": "fb792af3ac55e88b0e41864cf73c68e04ecf518a1eac63c2a208b16551ae40cc",
      "origin_commit": "3647a4f275f6d55a0d9e65c47e8b15583c0f3cbd"
    },
    {
      "path": "carr-library/scripts/main_artifact_reader.canonical.json",
      "blob": "2e4479057f073ea1ff8457b5fa9fa692128318a1",
      "sha256": "4615cb089f7131110c545b00fa8ce9f893f7dfdc06d481b7ff13ac8967829c9e",
      "origin_commit": "8f42cb323e6f6b8898676dce1f7491a88b98ef8a"
    },
    {
      "path": "carr-library/scripts/main_artifact_reader.precanonical.json",
      "blob": "6194de9dd6c0a388d95ac0cf66458e0022b4d58b",
      "sha256": "239fd3b8eea67a3b6a8fa6057b0a091088771340ed55ef69399e918f3e75abb6",
      "origin_commit": "8f42cb323e6f6b8898676dce1f7491a88b98ef8a"
    },
    {
      "path": "carr-library/docs/validation/FINAL_MAIN_ARTIFACT_READ_PLAN_CANONICAL_20261128.json",
      "blob": "4f4b6505bc627df48f8061b4a87f082201113814",
      "sha256": "ae917e65c721afa363dcdb951b9f3ebb476fb2ae9e41526e6ee8cf0c35d8b718",
      "origin_commit": "8f42cb323e6f6b8898676dce1f7491a88b98ef8a"
    },
    {
      "path": "carr-library/docs/validation/FINAL_MAIN_PUBLIC_WHEEL_READ_CANONICAL_20261128.json",
      "blob": "f5cb714a7b743e68001b05861d7040b3ac65cd1c",
      "sha256": "6c55230b26fd522a1c4dd9f25c85ec73ec94e7053ca911a1ab10efbe6dfa00db",
      "origin_commit": "8f42cb323e6f6b8898676dce1f7491a88b98ef8a"
    },
    {
      "path": "carr-library/docs/validation/CANONICAL_MAIN_READER_DESIGN_20261128.json",
      "blob": "3cb8171817d0a1b6495d63763654a50d956b4d01",
      "sha256": "59fc73d7a72f7b4f5bcb3e30b7495ddec1e028e768a0dd715b3a69b7ddbf1d35",
      "origin_commit": "8f42cb323e6f6b8898676dce1f7491a88b98ef8a"
    },
    {
      "path": "carr-library/docs/validation/FINAL_MAIN_ARTIFACT_READ_PLAN_POST_014B_20261128.json",
      "blob": "b7331b436522c93d103560f27722f3e356338ea3",
      "sha256": "3dc33e35b53426626df1960c2faaf64565e7c7f6e67b6ea16aa54ff54c1e58b0",
      "origin_commit": "8f42cb323e6f6b8898676dce1f7491a88b98ef8a"
    },
    {
      "path": "carr-library/docs/validation/FINAL_MAIN_ARTIFACT_READ_PLAN_POST_C31_20261128.json",
      "blob": "3169b604ccb218eff67423bdb5e79d97daf04c86",
      "sha256": "ad84a68828a80f5079dd16a2b21088cd4786ef72fa40c75499aaa6386af403e2",
      "origin_commit": "8f42cb323e6f6b8898676dce1f7491a88b98ef8a"
    },
    {
      "path": "carr-library/docs/validation/FINAL_MAIN_ARTIFACT_READ_PLAN_POST_F77_20261128.json",
      "blob": "fb893a801f6f008b64136c021bb6ceee779a87f2",
      "sha256": "742ca4f1cb1c2bcd72a660370ba1c2ac10a3297d57fb588e3cbe91e335cf6ae2",
      "origin_commit": "8f42cb323e6f6b8898676dce1f7491a88b98ef8a"
    },
    {
      "path": "carr-library/docs/validation/FINAL_MAIN_PUBLIC_WHEEL_READ_POST_C31_20261128.json",
      "blob": "721e7c8485677b79fbbed23f40bc3b66046b2027",
      "sha256": "1a52cd6a017356da35f5de7f580704d05b9d7ed97c31de7372884edc09a62b53",
      "origin_commit": "8f42cb323e6f6b8898676dce1f7491a88b98ef8a"
    },
    {
      "path": "carr-library/scripts/main_artifact_reader.014b.json",
      "blob": "c7862ffc86b82dd544b0574375ae22c350cb790e",
      "sha256": "a70ca7b50d82a14cf4616fa3b73ea4d589fdb8e5eb96441d87cae226a4e97492",
      "origin_commit": "8f42cb323e6f6b8898676dce1f7491a88b98ef8a"
    },
    {
      "path": "carr-library/scripts/main_artifact_reader.c31.json",
      "blob": "85388ec1f08a4e475bc15030df24ef23588c4117",
      "sha256": "a2190e4875a54de2547836a9b58cdb5dba920c1b94c9579f06660d0dc5a5ebfb",
      "origin_commit": "8f42cb323e6f6b8898676dce1f7491a88b98ef8a"
    },
    {
      "path": "carr-library/scripts/main_artifact_reader.f77.json",
      "blob": "27ca2bc6233a6c222f4ff1cc49cde9753e4b95eb",
      "sha256": "8be43729889e67c6805eb8cdcf548e630d09052a2f4c329d8782d16f40751029",
      "origin_commit": "8f42cb323e6f6b8898676dce1f7491a88b98ef8a"
    },
    {
      "path": ".github/workflows/carr-main-reader-self-check.yml",
      "blob": "cc21d54e5fe9ce8f7aef9c3c3a41d63f45f53ab6",
      "sha256": "58d0ba8f47e3bdb6f4e9fd654dabbb0cdab4fde4e6c64086fa9f7339bc8e0356",
      "origin_commit": "8f42cb323e6f6b8898676dce1f7491a88b98ef8a"
    },
    {
      "path": ".github/workflows/carr-main-artifact-reader.yml",
      "blob": "d6979b46575c977d7fb8d79bc01970100b1a8b2a",
      "sha256": "9395baa99e66157c576a0f8e2352654e507f541e19457218187b816bab93bc83",
      "origin_commit": "8f42cb323e6f6b8898676dce1f7491a88b98ef8a"
    },
    {
      "path": "carr-library/docs/evidence/canonical-final-selected-census-20261128.json",
      "blob": "c5b731bcfefcba4ad00e93492284867fec59e9d5",
      "sha256": "bceb5b1d38e91aaeece09e5b4c5f73181c34073e66d252ecc7e420b8b84004f0",
      "origin_commit": "4442517145c6752d275f3efc319ad56c351309e3"
    },
    {
      "path": "carr-library/docs/evidence/canonical-complete-module-functions-20261128.json",
      "blob": "ed4a567ec3abfbc0ea2d18da96d4f569fa63597b",
      "sha256": "3e60a5e550edcc03430b4f1676cb0a040cd64f00dd33e4c308faf3e4d32cd76e",
      "origin_commit": "4442517145c6752d275f3efc319ad56c351309e3"
    },
    {
      "path": "carr-library/docs/evidence/canonical-complete-qualified-functions-20261128.json",
      "blob": "f5ee12da30c11784be7299e256f37e97edc39b90",
      "sha256": "63512c873fc574b8a0ad31470f08cedf552cda8c7fd3f0ac7c049a8ccd604232",
      "origin_commit": "4442517145c6752d275f3efc319ad56c351309e3"
    },
    {
      "path": "carr-library/docs/evidence/canonical-complete-collection-reconciliation-20261128.json",
      "blob": "a6fb1ff1919377da845188f93f5a25be215e97be",
      "sha256": "3f6c77d65946ba7b77ea3da19174b621b3b1c5ef9a443023d930abf5df08d5bc",
      "origin_commit": "4442517145c6752d275f3efc319ad56c351309e3"
    },
    {
      "path": "carr-library/scripts/v3_acceptance_oracles.json",
      "blob": "9c5fa99a716803ecf7925b3a2df30a3d26f7087d",
      "sha256": "cf0a82a024ce03195fbe7d70182e9419001b39ad2f70e0ad4a5d22b07192cc11",
      "origin_commit": "4442517145c6752d275f3efc319ad56c351309e3"
    }
  ],
  "materialization_paths": [
    "carr-library/scripts/main_artifact_reader.py",
    "carr-library/scripts/main_artifact_reader.canonical.json",
    "carr-library/scripts/main_artifact_reader.precanonical.json",
    "carr-library/docs/validation/FINAL_MAIN_ARTIFACT_READ_PLAN_CANONICAL_20261128.json",
    "carr-library/docs/validation/FINAL_MAIN_PUBLIC_WHEEL_READ_CANONICAL_20261128.json",
    "carr-library/docs/validation/CANONICAL_MAIN_READER_DESIGN_20261128.json",
    "carr-library/docs/validation/FINAL_MAIN_ARTIFACT_READ_PLAN_POST_014B_20261128.json",
    "carr-library/docs/validation/FINAL_MAIN_ARTIFACT_READ_PLAN_POST_C31_20261128.json",
    "carr-library/docs/validation/FINAL_MAIN_ARTIFACT_READ_PLAN_POST_F77_20261128.json",
    "carr-library/docs/validation/FINAL_MAIN_PUBLIC_WHEEL_READ_POST_C31_20261128.json",
    "carr-library/scripts/main_artifact_reader.014b.json",
    "carr-library/scripts/main_artifact_reader.c31.json",
    "carr-library/scripts/main_artifact_reader.f77.json",
    ".github/workflows/carr-main-reader-self-check.yml",
    ".github/workflows/carr-main-artifact-reader.yml",
    "carr-library/scripts/main_artifact_reader.json"
  ],
  "current_bindings": [
    {
      "path": ".github/workflows/carr-windows.yml",
      "blob": "2122f7a0d126e22bd420966968e01c3279476406",
      "sha256": "60f08a02d03651c757f16677c56c2ec13347c39173795d2e25d80c59e70a51b7"
    },
    {
      "path": "carr-library/docs/validation/FINAL_MAIN_ARTIFACT_READ_PLAN_20261127.json",
      "blob": "955081bda0d4a47d8eff6200a010943da7bd0cf2",
      "sha256": "3bc923d20fe3848c0615313dac6ff20b25062b0fa3b8f0010f11c35f7646e188"
    },
    {
      "path": "carr-library/packaging/build_windows_bundle.py",
      "blob": "b08ff89f27de3406aa1a54999fb555f0d3d6206d",
      "sha256": "54abb433e9462a361afbda02d1a630bfee211130cfc9d9c618d71808749de56e"
    },
    {
      "path": "carr-library/packaging/probe_standard_update_windows.py",
      "blob": "3ac3401e48e937c78142e8d296cb408f32df0429",
      "sha256": "103c1eff3fa1e6d18dedf0dd588c3024eaef4e79f320a1cf9d9a16c9995cb44e"
    },
    {
      "path": "carr-library/packaging/source_wheel.py",
      "blob": "bba3d0cda29b475d51347434d832af9187840547",
      "sha256": "fbac5259cba4dc89269d114482f2f0af8ae464ecac84e2505860263f64375d85"
    },
    {
      "path": "carr-library/packaging/spellcheck-sbom.json",
      "blob": "512da9a43eaf2f0c9e7ab58ffdf55cea3b82851c",
      "sha256": "013e3087790ac1e003c09c1e8195becbde5c786de37c92afcf902e845d6d2016"
    },
    {
      "path": "carr-library/packaging/spellcheck.lock",
      "blob": "bfb377fc44e6b10a0645e0ed5c414431fa687d93",
      "sha256": "48298b3334d9c85f80a7ac1432825d8f493cb6f696d658ee9697dd472106e6da"
    },
    {
      "path": "carr-library/packaging/windows-integrated-cp311.lock",
      "blob": "d2ced1652d80b33680a7247ca1afa47fd271d8f4",
      "sha256": "12d587307f4ca4ebfadc881726ee9f0710b2f58af797fdebd5d4a732cc803edd"
    },
    {
      "path": "carr-library/packaging/windows-integrated-sbom.cdx.json",
      "blob": "6b6b40dfa5689d3b9a9f2229a36adee29c0ead5a",
      "sha256": "a8e0dd50c3eeb598c6b33f00057aea9fed4749367b434796be57813eac9e6a79"
    },
    {
      "path": "carr-library/pyproject.toml",
      "blob": "fbd760b50129533fc3a42e9a0ad88d34c662c68c",
      "sha256": "c0c05f0eddb51964c9346b1eaa8457f684c1350ac5a1f5c18f314d6a5058fbc4"
    },
    {
      "path": "carr-library/scripts/assistant_interactive_acceptance_oracle.json",
      "blob": "5dd9328ec9cac5b2d00de3ea38328ddc36b87617",
      "sha256": "4f416bb58d7931a9c2d2d9042a40fea5c35867c8418cc93eed5925f5cb7fe261"
    },
    {
      "path": "carr-library/scripts/ci_check.py",
      "blob": "05c0b40b54085965ed8cae8741138a6631e1d659",
      "sha256": "5347df4870f859e33a5d0d6938d493b4e19d53613926fc302d9992026fc003cc"
    },
    {
      "path": "carr-library/scripts/ci_standard_installer.ps1",
      "blob": "f1c00bcdb02b520316d2d9832f0ce4ce61bd2905",
      "sha256": "4f3a33aee06fd2d471f710ee6ed6db57623a2db6fcd644c2c25a4a643e4304d1"
    },
    {
      "path": "carr-library/scripts/ci_standard_update.ps1",
      "blob": "0c949fa71eb4e3ebc9e542a42f7f4334347f9e5b",
      "sha256": "0fd46978c914302545533b9d6faa708475f4830b77b9112fa15f6d9ab224fa7a"
    },
    {
      "path": "carr-library/scripts/ci_watchdog.py",
      "blob": "10482b73dca31ab90796f4c2c2dcc105c20c9969",
      "sha256": "e02be6a6c3406bdf1d9d4c24673363894d03a1ee7948b3b77d6b20fcc2bfc057"
    },
    {
      "path": "carr-library/scripts/current_source_binding.json",
      "blob": "18d33e57f6a8916f62ac7cbfd93ec4ea045ce612",
      "sha256": "2a9262c87131f8a14d39bb5620b0d9a589480b28d7e2187260d1e3326441c4ae"
    },
    {
      "path": "carr-library/scripts/current_source_binding.py",
      "blob": "88f7f89a900c4f317e85e64fcc3e8ada8255d1cb",
      "sha256": "1ee4eb2f0620625a41cbb92d2e8ab9607dc1c7f8865db1cacda3aafc96806f91"
    },
    {
      "path": "carr-library/scripts/local_translation_acceptance.py",
      "blob": "a8b9da58abd0692b4c2d6cfcb93639fe63a7eee9",
      "sha256": "7c40cb00b44c1c7d9e4bb2abc09ace5eaeebef3f5c355675a0fcb5a8de3b9a96"
    },
    {
      "path": "carr-library/scripts/local_translation_oracles.json",
      "blob": "1a47e740f1e02a76bc0b92751ccf597d67adfbe7",
      "sha256": "7f593b89512bb298c145bbfc92da83e5d58272120907b4adaab586850b6a1ec8"
    },
    {
      "path": "carr-library/scripts/qualify_reader_appearance.py",
      "blob": "ddb136cfe174c4a92b381c14e1d3ce28b93fd0e9",
      "sha256": "e4a50794feea26348efccc0ef59ce1bc5cd818eff005236f005571a4d680c042"
    },
    {
      "path": "carr-library/scripts/qualify_standard_library.py",
      "blob": "47e868ebfd69cab27a395cda436a4eece1c60643",
      "sha256": "2d27dfb2266e8ddccc530066be985e61d267695f48ff32acdae8a87ed9b219a0"
    },
    {
      "path": "carr-library/scripts/r7_native_gate.py",
      "blob": "29e75a6415eb914894e9aec62b87b315ccb97f16",
      "sha256": "45fc302646b0c6c4e6fa0783fabe6fafcecf43477360da137286c81af6353a5e"
    },
    {
      "path": "carr-library/scripts/r7_native_oracles.json",
      "blob": "41ef518188776ad2624b0945f339f50a43bf44a3",
      "sha256": "0810b01b5b6952a59c634f38fce9c00997fadbbcacc6455bd8e00a7a32fee6ba"
    },
    {
      "path": "carr-library/scripts/reader_appearance_acceptance_oracle.json",
      "blob": "a63625ec4911c9258927fff5dd8f32e7efe9f665",
      "sha256": "b9fa9c2723147856c443e46471af52a66541baf549419ec997503017a7bb302f"
    },
    {
      "path": "carr-library/scripts/reader_interactive_native_gate.py",
      "blob": "7e415972d50ae4851934e60e585b739add6242e4",
      "sha256": "4d2a23ea94e0fb5c14c3ddf987eaf258cc77e8f4a6f8d913fa485f115dfdac2b"
    },
    {
      "path": "carr-library/scripts/repack_spellcheck.py",
      "blob": "bef41d77b934540e37ad64624f69279d15a3c802",
      "sha256": "e4ec44a833022e669a5e00500db61fe5b87f2d9b83d04e6b3ce7c1a129fbc59d"
    },
    {
      "path": "carr-library/scripts/standard_qualification_shell_acceptance.py",
      "blob": "ec240ce21e39f261a09bf4403179be894c548e8d",
      "sha256": "102db305ff704b743f696aad77df7b4d23ba8328dc310b710dff9b443b083d54"
    },
    {
      "path": "carr-library/scripts/translation_scope_acceptance.py",
      "blob": "60d841da5b74fde0ee8491899c12aa516b461851",
      "sha256": "a27bcea6d5570cab5764828c861c033e75e8906d397b3daed1794add82aa3f82"
    },
    {
      "path": "carr-library/scripts/translation_scope_oracles.json",
      "blob": "2f2f032e4e3b8d3263e1a7bec1e5fe731bfab9d2",
      "sha256": "d3a99994e83ccf97eb0dd7228fbfd189a8b98b2be29bafda915acb0abb10b046"
    },
    {
      "path": "carr-library/scripts/v3_acceptance_oracles.json",
      "blob": "9c5fa99a716803ecf7925b3a2df30a3d26f7087d",
      "sha256": "cf0a82a024ce03195fbe7d70182e9419001b39ad2f70e0ad4a5d22b07192cc11"
    },
    {
      "path": "carr-library/src/carr_library/reader/spellcheck_backend.json",
      "blob": "f02de9d16fd8210a644ff383543081f63fb2a2c4",
      "sha256": "6f5020e040603f8f29fc83c99c8d121b9ef80b1f855bc72904317c820809462b"
    },
    {
      "path": "carr-library/tests/loopback/test_local_planning.py",
      "blob": "052f67e286ad8fd6eef5ca3274575dd6c177e9ab",
      "sha256": "b4bacd663fc19e945db6b6f1fddff758b1993f7310e673357755ab84482dace7"
    }
  ],
  "census_paths": [
    "carr-library/docs/evidence/canonical-final-selected-census-20261128.json",
    "carr-library/docs/evidence/canonical-complete-module-functions-20261128.json",
    "carr-library/docs/evidence/canonical-complete-qualified-functions-20261128.json",
    "carr-library/docs/evidence/canonical-complete-collection-reconciliation-20261128.json"
  ],
  "source_extension": {
    "commit": "3647a4f275f6d55a0d9e65c47e8b15583c0f3cbd",
    "reader_blob": "ab4a1dccb0b23e143598997cd28cdb072144b9ea",
    "reader_sha256": "fb792af3ac55e88b0e41864cf73c68e04ecf518a1eac63c2a208b16551ae40cc",
    "proof_path": "carr-library/docs/validation/MAIN_READER_NATIVE_VOICE_EXTENSION_20261128.json",
    "proof_blob": "c4af08d3f3ca3e0d4f657c162e1ba313bb2d4ae4",
    "proof_sha256": "40fd6377b7344bcee126f9e84fda47454fc306086b045a0543f3401341a1546c",
    "controls": {
      "retained_negative": 76,
      "retained_positive": 15,
      "new_negative": 27,
      "new_positive": 2,
      "total_negative": 103,
      "total_positive": 17
    }
  },
  "voice_native": {
    "producer_path": "carr-library/scripts/voice_profiles_native.py",
    "producer_blob": "02bb6cec713221f2dc372a98310c1c0294d81954",
    "producer_sha256": "7eaca388582c82298e4b3e3e581a779cff4b19e12750e2cf9ae8bef41f63124b",
    "step_name": "Exercise installed native voice-reference consent and package controls",
    "raw_member": "voice-profiles-native.txt",
    "proof_member": "voice-profiles-native-proof.json",
    "max_raw_bytes": 4194304,
    "checks": [
      "installed exact source: carr_library.ui.voice_profiles",
      "installed exact source: carr_library.audio.voice_references",
      "canonical desktop opens",
      "voice-profile menu uses the canonical desktop",
      "native voice dialog finishes its background reference list",
      "native notebook exposes both complete workflows",
      "opening has no reference or package side effects",
      "consent and protected-input choices start unasserted",
      "native editable controls and actions have accessible names",
      "unreviewed actions remain disabled",
      "reference name receives native focus",
      "OS injects native Tab",
      "Tab reaches the speaker field",
      "package workflow action receives native focus",
      "readmission remains a separate disabled native action",
      "idle close settles the owned dialog session"
    ],
    "report": {
      "schema": "carr.voice-profiles-native/1",
      "status": "PASS",
      "check_count": 16,
      "named_editable_controls": 17,
      "named_actions": 21,
      "installed_package": true,
      "actual_native_focus": true,
      "actual_tab_key": true,
      "nvda": "NOT_RUN",
      "recording": "NOT_RUN",
      "playback": "NOT_RUN",
      "inference": "NOT_RUN",
      "cloning_quality": "NOT_QUALIFIED"
    }
  },
  "reviewed_binding_changes": [
    {
      "path": ".github/workflows/carr-windows.yml",
      "blob": "854d3a8516fec95849b98713cb1ab57331be0b30",
      "sha256": "2e64fd9c4dcf12b7e81488208cbc8e1b6518281be20c9fc748a26f67b99e74e8"
    },
    {
      "path": "carr-library/scripts/current_source_binding.json",
      "blob": "6c7ea56dd5b8728d7bd0edffe78501531d4cee62",
      "sha256": "d1d61616fc14b66169aa064ed9850a5346b6f3a85fb2b125657eb7c8adfdfaba"
    }
  ],
  "new_modules": [
    {
      "module": "tests.audio.test_voice_references",
      "path": "tests/audio/test_voice_references.py",
      "blob": "a84cdc3b82c23b0fdebf6c93a80f95c9471bd2fb",
      "functions": {
        "test_reference_preparation_copies_and_measures_actual_pcm_without_running_an_engine": 2,
        "test_reference_preparation_requires_explicit_current_closed_consent": 11,
        "test_reference_preparation_refuses_invalid_or_unbounded_pcm": 4,
        "test_reference_preparation_refuses_cancelled_or_changed_source_before_publication": 2,
        "test_existing_recording_receipt_is_verified_and_bound_by_its_actual_raw_hash": 1,
        "test_reference_remeasurement_is_read_only_and_reports_selected_criteria": 1,
        "test_missing_selected_use_denies_package_use_without_falling_back": 2,
        "test_expiry_is_inclusive_and_the_held_authorization_stops_at_the_exact_boundary": 1,
        "test_renewal_invalidates_the_old_snapshot_and_does_not_mint_runtime_admission": 1,
        "test_bound_mutation_denies_old_machine_admission_before_publishing_portable_json": 3,
        "test_failure_to_invalidate_machine_admission_prevents_portable_consent_rewrite": 1,
        "test_explicit_same_package_version_switch_updates_only_the_reviewed_host_binding": 1,
        "test_bound_revocation_is_pending_and_requires_the_exact_confirmed_owner_receipt": 2,
        "test_unbound_reference_can_revoke_and_delete_only_its_owned_copy_and_statement": 1,
        "test_failed_pcm_deletion_retains_pending_state_and_retries_without_reviving_consent": 1,
        "test_outer_lock_release_failure_preserves_the_last_durable_reference_result": 4,
        "test_binding_context_preserves_the_committed_document_if_later_owner_or_release_fails": 2,
        "test_post_publication_verification_failure_preserves_the_saved_consent_receipt": 1,
        "test_a_held_consent_refuses_concurrent_revocation_until_its_existing_use_finishes": 1,
        "test_grouped_read_authorizations_share_one_lock_but_validate_each_exact_snapshot": 1,
        "test_group_does_not_hide_corrupt_pcm_metadata_or_cancellation_as_a_denied_voice": 3,
        "test_hardlinked_retained_reference_data_is_refused": 2,
        "test_preparation_checks_existing_typed_inventory_before_another_copy": 2,
        "test_namespace_enumeration_stops_at_the_finite_limit_before_sorting": 1,
        "test_reference_child_enumeration_refuses_the_third_entry_without_full_materialization": 1,
        "test_foreign_root_identity_and_unissued_authorization_are_refused": 1,
        "test_failed_authorization_entry_cannot_be_reused_as_an_active_token": 1,
        "test_explicit_preview_uses_the_current_player_and_closes_before_releasing_owned_pcm": 4,
        "test_preview_cancel_is_observed_and_closes_the_same_player": 1,
        "test_preview_refuses_changed_private_copy_before_any_player_can_start": 1,
        "test_preview_pending_cleanup_retains_the_exact_input_and_consent_lock_until_owner_settles": 1,
        "test_recording_receipt_teardown_preserves_a_prepared_result_on_control_signal": 2,
        "test_reference_publication_receipt_requires_the_same_owned_stage_directory": 3,
        "test_authorization_teardown_preserves_the_original_signal_and_committed_binding": 2
      },
      "qualified_functions": {
        "tests.audio.test_voice_references": {
          "test_reference_preparation_copies_and_measures_actual_pcm_without_running_an_engine": 2,
          "test_reference_preparation_requires_explicit_current_closed_consent": 11,
          "test_reference_preparation_refuses_invalid_or_unbounded_pcm": 4,
          "test_reference_preparation_refuses_cancelled_or_changed_source_before_publication": 2,
          "test_existing_recording_receipt_is_verified_and_bound_by_its_actual_raw_hash": 1,
          "test_reference_remeasurement_is_read_only_and_reports_selected_criteria": 1,
          "test_missing_selected_use_denies_package_use_without_falling_back": 2,
          "test_expiry_is_inclusive_and_the_held_authorization_stops_at_the_exact_boundary": 1,
          "test_renewal_invalidates_the_old_snapshot_and_does_not_mint_runtime_admission": 1,
          "test_bound_mutation_denies_old_machine_admission_before_publishing_portable_json": 3,
          "test_failure_to_invalidate_machine_admission_prevents_portable_consent_rewrite": 1,
          "test_explicit_same_package_version_switch_updates_only_the_reviewed_host_binding": 1,
          "test_bound_revocation_is_pending_and_requires_the_exact_confirmed_owner_receipt": 2,
          "test_unbound_reference_can_revoke_and_delete_only_its_owned_copy_and_statement": 1,
          "test_failed_pcm_deletion_retains_pending_state_and_retries_without_reviving_consent": 1,
          "test_outer_lock_release_failure_preserves_the_last_durable_reference_result": 4,
          "test_binding_context_preserves_the_committed_document_if_later_owner_or_release_fails": 2,
          "test_post_publication_verification_failure_preserves_the_saved_consent_receipt": 1,
          "test_a_held_consent_refuses_concurrent_revocation_until_its_existing_use_finishes": 1,
          "test_grouped_read_authorizations_share_one_lock_but_validate_each_exact_snapshot": 1,
          "test_group_does_not_hide_corrupt_pcm_metadata_or_cancellation_as_a_denied_voice": 3,
          "test_hardlinked_retained_reference_data_is_refused": 2,
          "test_preparation_checks_existing_typed_inventory_before_another_copy": 2,
          "test_namespace_enumeration_stops_at_the_finite_limit_before_sorting": 1,
          "test_reference_child_enumeration_refuses_the_third_entry_without_full_materialization": 1,
          "test_foreign_root_identity_and_unissued_authorization_are_refused": 1,
          "test_failed_authorization_entry_cannot_be_reused_as_an_active_token": 1,
          "test_explicit_preview_uses_the_current_player_and_closes_before_releasing_owned_pcm": 4,
          "test_preview_cancel_is_observed_and_closes_the_same_player": 1,
          "test_preview_refuses_changed_private_copy_before_any_player_can_start": 1,
          "test_preview_pending_cleanup_retains_the_exact_input_and_consent_lock_until_owner_settles": 1,
          "test_recording_receipt_teardown_preserves_a_prepared_result_on_control_signal": 2,
          "test_reference_publication_receipt_requires_the_same_owned_stage_directory": 3,
          "test_authorization_teardown_preserves_the_original_signal_and_committed_binding": 2
        }
      }
    },
    {
      "module": "tests.storage.test_voice_reference_backup",
      "path": "tests/storage/test_voice_reference_backup.py",
      "blob": "60380135287cf4ef3417886db7caff443b63511a",
      "functions": {
        "test_actual_backup_restore_and_rebackup_preserve_only_passive_reference_state": 4,
        "test_old_backup_cannot_overwrite_the_same_existing_revoked_library": 1,
        "test_current_authorization_lock_refuses_snapshot_until_the_same_use_has_ended": 1,
        "test_unknown_or_damaged_reference_state_is_refused_by_complete_backup": 6,
        "test_rehashed_outer_archive_does_not_authorize_pcm_that_breaks_its_retained_reference_receipt": 1,
        "test_reference_changes_after_copy_abort_before_snapshot_publication": 1,
        "test_unreadable_reference_namespace_is_not_silently_omitted": 1,
        "test_interrupted_reference_stage_requires_explicit_review_before_backup": 1,
        "test_typed_backup_path_admits_neither_runtime_authority_nor_foreign_paths": 5
      },
      "qualified_functions": {
        "tests.storage.test_voice_reference_backup": {
          "test_actual_backup_restore_and_rebackup_preserve_only_passive_reference_state": 4,
          "test_old_backup_cannot_overwrite_the_same_existing_revoked_library": 1,
          "test_current_authorization_lock_refuses_snapshot_until_the_same_use_has_ended": 1,
          "test_unknown_or_damaged_reference_state_is_refused_by_complete_backup": 6,
          "test_rehashed_outer_archive_does_not_authorize_pcm_that_breaks_its_retained_reference_receipt": 1,
          "test_reference_changes_after_copy_abort_before_snapshot_publication": 1,
          "test_unreadable_reference_namespace_is_not_silently_omitted": 1,
          "test_interrupted_reference_stage_requires_explicit_review_before_backup": 1,
          "test_typed_backup_path_admits_neither_runtime_authority_nor_foreign_paths": 5
        }
      }
    },
    {
      "module": "tests.audio.test_voice_package_maintenance",
      "path": "tests/audio/test_voice_package_maintenance.py",
      "blob": "6fbeda92db1fd64a7dee999cbbb5622ab73faf91",
      "functions": {
        "test_inspection_verifies_selected_archive_without_minting_admission": 1,
        "test_install_disables_every_direct_route_until_explicit_complete_readmission": 1,
        "test_readmission_requires_both_exact_reviewed_identities": 2,
        "test_nonpackage_change_blocks_retry_and_manifest_proposal": 1,
        "test_failed_owner_response_retains_disabled_state_and_actual_observed_files": 1,
        "test_original_manifest_and_same_profile_survive_publication_then_registry_failure": 1,
        "test_registry_commit_before_final_admission_remains_pending_and_retryable": 1,
        "test_version_switch_reuses_exact_owner_id_and_explicit_current_consent": 1,
        "test_one_runtime_package_id_cannot_be_taken_by_another_reference": 1,
        "test_managed_voice_is_filtered_without_legacy_fallback_but_other_voice_remains": 5,
        "test_old_granted_document_replay_does_not_restore_invalidated_local_epoch": 1,
        "test_another_library_registration_and_direct_manifest_share_current_consent_guard": 1,
        "test_corrupt_consent_is_not_silently_filtered_as_a_denial": 1,
        "test_pending_native_cleanup_keeps_runtime_and_consent_scopes_owned": 1,
        "test_same_thread_nested_runtime_calls_do_not_release_the_outer_lock": 1,
        "test_revocation_completes_only_after_real_owner_deactivation_and_quiescence": 1,
        "test_incomplete_delete_keeps_retry_identity_and_cannot_complete_revocation": 1,
        "test_deleted_owner_index_response_can_be_reconciled_without_deleting_foreign_files": 1,
        "test_fabricated_or_mutated_deactivation_receipts_cannot_revoke": 1,
        "test_protected_transfer_uses_existing_authenticated_envelope_and_no_plaintext_fallback": 1,
        "test_export_cannot_modify_runtime_or_managed_reference_state": 2,
        "test_exact_source_digest_is_required_before_installation": 1,
        "test_non_holos_package_identity_cannot_be_substituted_by_shape": 1,
        "test_owner_code_pin_refuses_unreviewed_installed_implementation": 1,
        "test_worker_rejects_unknown_requests_before_importing_an_owner": 1,
        "test_exact_owner_api_install_activation_cleanup_and_export_dispatch": 1,
        "test_cancellation_precedes_runtime_state_or_owner_execution": 1,
        "test_confirmed_mutation_survives_outer_scope_cleanup_failure": 2,
        "test_published_protected_export_retains_its_receipt_after_late_verification_failure": 1,
        "test_committed_ready_state_survives_late_runtime_guard_release_failure": 1,
        "test_busy_runtime_refuses_mutation_without_disabling_or_binding": 1,
        "test_deleted_package_tombstone_prevents_legacy_fallback_even_without_machine_index": 1,
        "test_cleanup_after_interrupted_readmission_retains_prior_proposal_and_can_be_reviewed": 1,
        "test_pending_journal_cannot_substitute_another_same_directory_baseline": 1,
        "test_pending_registry_cannot_select_an_unrecorded_manifest": 1,
        "test_ready_publication_control_signal_retains_exact_committed_readmission": 2,
        "test_reused_registry_rechecks_managed_consent_without_spawning_discovery": 2
      },
      "qualified_functions": {
        "tests.audio.test_voice_package_maintenance": {
          "test_inspection_verifies_selected_archive_without_minting_admission": 1,
          "test_install_disables_every_direct_route_until_explicit_complete_readmission": 1,
          "test_readmission_requires_both_exact_reviewed_identities": 2,
          "test_nonpackage_change_blocks_retry_and_manifest_proposal": 1,
          "test_failed_owner_response_retains_disabled_state_and_actual_observed_files": 1,
          "test_original_manifest_and_same_profile_survive_publication_then_registry_failure": 1,
          "test_registry_commit_before_final_admission_remains_pending_and_retryable": 1,
          "test_version_switch_reuses_exact_owner_id_and_explicit_current_consent": 1,
          "test_one_runtime_package_id_cannot_be_taken_by_another_reference": 1,
          "test_managed_voice_is_filtered_without_legacy_fallback_but_other_voice_remains": 5,
          "test_old_granted_document_replay_does_not_restore_invalidated_local_epoch": 1,
          "test_another_library_registration_and_direct_manifest_share_current_consent_guard": 1,
          "test_corrupt_consent_is_not_silently_filtered_as_a_denial": 1,
          "test_pending_native_cleanup_keeps_runtime_and_consent_scopes_owned": 1,
          "test_same_thread_nested_runtime_calls_do_not_release_the_outer_lock": 1,
          "test_revocation_completes_only_after_real_owner_deactivation_and_quiescence": 1,
          "test_incomplete_delete_keeps_retry_identity_and_cannot_complete_revocation": 1,
          "test_deleted_owner_index_response_can_be_reconciled_without_deleting_foreign_files": 1,
          "test_fabricated_or_mutated_deactivation_receipts_cannot_revoke": 1,
          "test_protected_transfer_uses_existing_authenticated_envelope_and_no_plaintext_fallback": 1,
          "test_export_cannot_modify_runtime_or_managed_reference_state": 2,
          "test_exact_source_digest_is_required_before_installation": 1,
          "test_non_holos_package_identity_cannot_be_substituted_by_shape": 1,
          "test_owner_code_pin_refuses_unreviewed_installed_implementation": 1,
          "test_worker_rejects_unknown_requests_before_importing_an_owner": 1,
          "test_exact_owner_api_install_activation_cleanup_and_export_dispatch": 1,
          "test_cancellation_precedes_runtime_state_or_owner_execution": 1,
          "test_confirmed_mutation_survives_outer_scope_cleanup_failure": 2,
          "test_published_protected_export_retains_its_receipt_after_late_verification_failure": 1,
          "test_committed_ready_state_survives_late_runtime_guard_release_failure": 1,
          "test_busy_runtime_refuses_mutation_without_disabling_or_binding": 1,
          "test_deleted_package_tombstone_prevents_legacy_fallback_even_without_machine_index": 1,
          "test_cleanup_after_interrupted_readmission_retains_prior_proposal_and_can_be_reviewed": 1,
          "test_pending_journal_cannot_substitute_another_same_directory_baseline": 1,
          "test_pending_registry_cannot_select_an_unrecorded_manifest": 1,
          "test_ready_publication_control_signal_retains_exact_committed_readmission": 2,
          "test_reused_registry_rechecks_managed_consent_without_spawning_discovery": 2
        }
      }
    },
    {
      "module": "tests.ui.test_voice_profiles",
      "path": "tests/ui/test_voice_profiles.py",
      "blob": "45765f142c2a70329ae7fb4394a070b7653025f5",
      "functions": {
        "test_reference_change_clears_previous_consent_attestation_and_package_approvals": 1,
        "test_profile_change_drops_old_package_inventory_and_readmission_authority": 1,
        "test_missing_explicit_consent_choice_cannot_start_preparation": 4,
        "test_recording_preparation_passes_verified_id_and_current_consent_to_owned_worker": 1,
        "test_reference_preview_uses_held_service_identity_and_reports_unavailable_truthfully": 1,
        "test_reference_recheck_binds_the_saved_document_and_keeps_measurement_only_status": 1,
        "test_close_waits_for_reference_playback_and_cancellation_to_settle": 1,
        "test_library_change_before_worker_refuses_old_reference_service": 1,
        "test_install_uses_exact_inspected_source_and_reference_without_automatic_readmission": 1,
        "test_inspection_for_a_different_runtime_cannot_install": 1,
        "test_protected_install_prompts_again_and_never_puts_secret_in_status": 1,
        "test_pending_revocation_routes_to_owner_deactivation_with_current_reference_revision": 1,
        "test_readmission_is_separate_explicit_approval_of_both_exact_proposal_hashes": 2,
        "test_missing_runtime_proposal_cannot_readmit": 1,
        "test_delete_reference_needs_explicit_approval_and_does_not_delete_original_input": 1,
        "test_package_deletion_confirmation_describes_all_owner_versions": 1,
        "test_failed_mutation_does_not_report_readmission_or_delete_reference": 1,
        "test_voice_profile_menu_is_semantic_idempotent_and_never_starts_runtime_on_install": 1,
        "test_busy_application_cannot_open_another_voice_profile_worker": 1,
        "test_retained_preview_cleanup_keeps_worker_and_close_pending_until_exact_owner_confirms": 1,
        "test_committed_reference_result_updates_current_revision_with_review_warning": 2,
        "test_typed_committed_package_receipt_is_preserved_without_automatic_readmission": 1,
        "test_factual_clipping_boolean_is_not_presented_as_a_sample_count": 1,
        "test_committed_warning_pauses_actual_progress_instead_of_announcing_verified_completion": 2
      },
      "qualified_functions": {
        "tests.ui.test_voice_profiles": {
          "test_reference_change_clears_previous_consent_attestation_and_package_approvals": 1,
          "test_profile_change_drops_old_package_inventory_and_readmission_authority": 1,
          "test_missing_explicit_consent_choice_cannot_start_preparation": 4,
          "test_recording_preparation_passes_verified_id_and_current_consent_to_owned_worker": 1,
          "test_reference_preview_uses_held_service_identity_and_reports_unavailable_truthfully": 1,
          "test_reference_recheck_binds_the_saved_document_and_keeps_measurement_only_status": 1,
          "test_close_waits_for_reference_playback_and_cancellation_to_settle": 1,
          "test_library_change_before_worker_refuses_old_reference_service": 1,
          "test_install_uses_exact_inspected_source_and_reference_without_automatic_readmission": 1,
          "test_inspection_for_a_different_runtime_cannot_install": 1,
          "test_protected_install_prompts_again_and_never_puts_secret_in_status": 1,
          "test_pending_revocation_routes_to_owner_deactivation_with_current_reference_revision": 1,
          "test_readmission_is_separate_explicit_approval_of_both_exact_proposal_hashes": 2,
          "test_missing_runtime_proposal_cannot_readmit": 1,
          "test_delete_reference_needs_explicit_approval_and_does_not_delete_original_input": 1,
          "test_package_deletion_confirmation_describes_all_owner_versions": 1,
          "test_failed_mutation_does_not_report_readmission_or_delete_reference": 1,
          "test_voice_profile_menu_is_semantic_idempotent_and_never_starts_runtime_on_install": 1,
          "test_busy_application_cannot_open_another_voice_profile_worker": 1,
          "test_retained_preview_cleanup_keeps_worker_and_close_pending_until_exact_owner_confirms": 1,
          "test_committed_reference_result_updates_current_revision_with_review_warning": 2,
          "test_typed_committed_package_receipt_is_preserved_without_automatic_readmission": 1,
          "test_factual_clipping_boolean_is_not_presented_as_a_sample_count": 1,
          "test_committed_warning_pauses_actual_progress_instead_of_announcing_verified_completion": 2
        }
      }
    },
    {
      "module": "tests.e2e.test_voice_profiles_cli",
      "path": "tests/e2e/test_voice_profiles_cli.py",
      "blob": "7fa8ec5de665385caef6cc8c9270b5c316c024ff",
      "functions": {
        "test_main_entrypoint_routes_voice_profiles_with_the_existing_trust_context": 1,
        "test_reference_commands_route_current_identity_and_close_native_lifetime": 3,
        "test_prepare_requires_current_attestation_and_explicit_measurements": 2,
        "test_missing_attestation_fails_argument_parsing_before_native_or_service": 1,
        "test_renewal_carries_new_assertion_and_exact_prior_document_hash": 1,
        "test_revocation_records_explicit_reason_without_claiming_completion": 1,
        "test_existing_version_commands_accept_one_exact_listed_identity": 3,
        "test_install_requires_source_inspection_in_addition_to_package_identity": 1,
        "test_protected_install_uses_reviewed_source_hash_and_private_prompt": 1,
        "test_export_is_always_protected_and_confirms_the_private_secret": 1,
        "test_mismatched_export_secret_never_reaches_package_store": 1,
        "test_readmission_routes_both_exact_hashes_and_requires_approval_flag": 1,
        "test_failed_or_cancelled_work_closes_native_and_does_not_expose_diagnostics": 3,
        "test_committed_reference_receipt_survives_later_cleanup_failure": 1,
        "test_real_cli_reference_roundtrip_preserves_original_and_requires_completed_revocation": 1,
        "test_retained_cleanup_settles_before_cli_native_scope_closes": 1,
        "test_interruption_preserves_observed_committed_dict_or_typed_receipt": 2,
        "test_native_scope_close_failure_keeps_the_observed_mutation_receipt": 1,
        "test_complete_runtime_review_above_old_four_mib_limit_round_trips_through_cli": 1
      },
      "qualified_functions": {
        "tests.e2e.test_voice_profiles_cli": {
          "test_main_entrypoint_routes_voice_profiles_with_the_existing_trust_context": 1,
          "test_reference_commands_route_current_identity_and_close_native_lifetime": 3,
          "test_prepare_requires_current_attestation_and_explicit_measurements": 2,
          "test_missing_attestation_fails_argument_parsing_before_native_or_service": 1,
          "test_renewal_carries_new_assertion_and_exact_prior_document_hash": 1,
          "test_revocation_records_explicit_reason_without_claiming_completion": 1,
          "test_existing_version_commands_accept_one_exact_listed_identity": 3,
          "test_install_requires_source_inspection_in_addition_to_package_identity": 1,
          "test_protected_install_uses_reviewed_source_hash_and_private_prompt": 1,
          "test_export_is_always_protected_and_confirms_the_private_secret": 1,
          "test_mismatched_export_secret_never_reaches_package_store": 1,
          "test_readmission_routes_both_exact_hashes_and_requires_approval_flag": 1,
          "test_failed_or_cancelled_work_closes_native_and_does_not_expose_diagnostics": 3,
          "test_committed_reference_receipt_survives_later_cleanup_failure": 1,
          "test_real_cli_reference_roundtrip_preserves_original_and_requires_completed_revocation": 1,
          "test_retained_cleanup_settles_before_cli_native_scope_closes": 1,
          "test_interruption_preserves_observed_committed_dict_or_typed_receipt": 2,
          "test_native_scope_close_failure_keeps_the_observed_mutation_receipt": 1,
          "test_complete_runtime_review_above_old_four_mib_limit_round_trips_through_cli": 1
        }
      }
    }
  ],
  "unchanged_counter_test_changes": {
    "tests/audio/test_dordiai_discovery.py": {
      "before": "c3fcdf5cdf9e86f6e68cc1617168a7a3e1c6d95b",
      "after": "2925f39b75d2d21f4339d9f9f7b8896eb9ed5855"
    }
  },
  "collection": {
    "sources": [
      {
        "commit": "0b99f4e72b7e352757cdeaffecc49e431f0f336e",
        "tree": "1c36b54a23f07baf1db17f738a8fb70a1b97e228"
      },
      {
        "commit": "07a2d947ce6bea8c845da998b7561a0c84cc6b24",
        "tree": "b80032b3b5e13da25e3269170e218f45f65693b8"
      }
    ],
    "plan": {
      "path": "carr-library/scripts/integration_collection_plan.json",
      "blob": "fb89351723589f8932e8bce2e8f2fa6ffa8d047a",
      "sha256": "755170bc6347672ff20c79bf3d1350521e520cc4dc2aae089fcba500954347e0",
      "bytes": 61813
    },
    "selectors": [
      "tests/audio/test_voice_references.py",
      "tests/storage/test_voice_reference_backup.py",
      "tests/audio/test_voice_package_maintenance.py",
      "tests/ui/test_voice_profiles.py",
      "tests/e2e/test_voice_profiles_cli.py",
      "tests/audio/test_dordiai_discovery.py",
      "tests/audio/test_engine_profiles.py",
      "tests/ui/test_engine_settings.py",
      "tests/audio/test_engines.py",
      "tests/storage/test_library_backup.py",
      "tests/storage/test_backup_boundary.py",
      "tests/storage/test_backup_content_revalidation.py",
      "tests/storage/test_backup_recovery_and_verify.py",
      "tests/storage/test_optional_backup_roots.py",
      "tests/storage/test_recording_backup.py"
    ],
    "unchanged_dependents": [
      "tests/audio/test_engine_profiles.py",
      "tests/ui/test_engine_settings.py",
      "tests/audio/test_engines.py",
      "tests/storage/test_library_backup.py",
      "tests/storage/test_backup_boundary.py",
      "tests/storage/test_backup_content_revalidation.py",
      "tests/storage/test_backup_recovery_and_verify.py",
      "tests/storage/test_optional_backup_roots.py",
      "tests/storage/test_recording_backup.py"
    ],
    "expected_focused": {
      "modules": 15,
      "cases": 436,
      "function_keys": 246,
      "qualified_owners": 15
    },
    "body_or_native_success_required_for_collection_receipt": false,
    "test_files": 667
  },
  "prior_receipts": 6,
  "original_full_modules": 662,
  "new_full_modules": 667,
  "retained_outside_plan_probes": [
    "tests/ui/probe_advanced_query_builder.py",
    "tests/ui/probe_catalog_insights_actions.py",
    "tests/ui/probe_workspace_shell.py"
  ],
  "reviewed_workflow_commit": "2f11edbd5501980647fcb934d792938da621a98c"
};
function sha256Utf8(value){
 const text=unescape(encodeURIComponent(value)), n=text.length, padded=Math.ceil((n+9)/64)*64;
 const b=new Uint8Array(padded); for(let i=0;i<n;i++)b[i]=text.charCodeAt(i); b[n]=128;
 const high=Math.floor(n/0x20000000),low=(n*8)>>>0;
 for(let i=0;i<4;i++){b[padded-8+i]=(high>>>(24-8*i))&255;b[padded-4+i]=(low>>>(24-8*i))&255;}
 const h=[0x6a09e667,0xbb67ae85,0x3c6ef372,0xa54ff53a,0x510e527f,0x9b05688c,0x1f83d9ab,0x5be0cd19];
 const k=[0x428a2f98,0x71374491,0xb5c0fbcf,0xe9b5dba5,0x3956c25b,0x59f111f1,0x923f82a4,0xab1c5ed5,0xd807aa98,0x12835b01,0x243185be,0x550c7dc3,0x72be5d74,0x80deb1fe,0x9bdc06a7,0xc19bf174,0xe49b69c1,0xefbe4786,0x0fc19dc6,0x240ca1cc,0x2de92c6f,0x4a7484aa,0x5cb0a9dc,0x76f988da,0x983e5152,0xa831c66d,0xb00327c8,0xbf597fc7,0xc6e00bf3,0xd5a79147,0x06ca6351,0x14292967,0x27b70a85,0x2e1b2138,0x4d2c6dfc,0x53380d13,0x650a7354,0x766a0abb,0x81c2c92e,0x92722c85,0xa2bfe8a1,0xa81a664b,0xc24b8b70,0xc76c51a3,0xd192e819,0xd6990624,0xf40e3585,0x106aa070,0x19a4c116,0x1e376c08,0x2748774c,0x34b0bcb5,0x391c0cb3,0x4ed8aa4a,0x5b9cca4f,0x682e6ff3,0x748f82ee,0x78a5636f,0x84c87814,0x8cc70208,0x90befffa,0xa4506ceb,0xbef9a3f7,0xc67178f2];
 const ro=(x,n)=>(x>>>n)|(x<<(32-n)),w=new Uint32Array(64);
 for(let off=0;off<padded;off+=64){
 for(let i=0;i<16;i++){const p=off+i*4;w[i]=(b[p]<<24)|(b[p+1]<<16)|(b[p+2]<<8)|b[p+3];}
 for(let i=16;i<64;i++){const s0=ro(w[i-15],7)^ro(w[i-15],18)^(w[i-15]>>>3),s1=ro(w[i-2],17)^ro(w[i-2],19)^(w[i-2]>>>10);w[i]=(w[i-16]+s0+w[i-7]+s1)>>>0;}
 let[a,c,d,e,f,g,j,l]=h;
 for(let i=0;i<64;i++){const t1=(l+(ro(f,6)^ro(f,11)^ro(f,25))+((f&g)^((~f)&j))+k[i]+w[i])>>>0,t2=((ro(a,2)^ro(a,13)^ro(a,22))+((a&c)^(a&d)^(c&d)))>>>0;l=j;j=g;g=f;f=(e+t1)>>>0;e=d;d=c;c=a;a=(t1+t2)>>>0;}
 [a,c,d,e,f,g,j,l].forEach((v,i)=>h[i]=(h[i]+v)>>>0);
 }
 return h.map(x=>x.toString(16).padStart(8,"0")).join("");
}
function sha1Binary(raw){
 const n=raw.length,size=Math.ceil((n+9)/64)*64,b=new Uint8Array(size);
 for(let i=0;i<n;i++)b[i]=raw.charCodeAt(i);b[n]=128;
 const hi=Math.floor(n/0x20000000),lo=(n*8)>>>0;
 for(let i=0;i<4;i++){b[size-8+i]=(hi>>>(24-8*i))&255;b[size-4+i]=(lo>>>(24-8*i))&255;}
 let h=[0x67452301,0xefcdab89,0x98badcfe,0x10325476,0xc3d2e1f0];
 const rotate=(x,n)=>((x<<n)|(x>>>(32-n)))>>>0,w=new Uint32Array(80);
 for(let offset=0;offset<size;offset+=64){
  for(let i=0;i<16;i++){const j=offset+4*i;w[i]=((b[j]<<24)|(b[j+1]<<16)|(b[j+2]<<8)|b[j+3])>>>0;}
  for(let i=16;i<80;i++)w[i]=rotate(w[i-3]^w[i-8]^w[i-14]^w[i-16],1);
  let [a,c2,c,d,e]=h;
  for(let i=0;i<80;i++){const f=i<20?((c2&c)|(~c2&d)):i<40?(c2^c^d):i<60?((c2&c)|(c2&d)|(c&d)):(c2^c^d);const k=i<20?0x5a827999:i<40?0x6ed9eba1:i<60?0x8f1bbcdc:0xca62c1d6;const t=(rotate(a,5)+f+e+k+w[i])>>>0;e=d;d=c;c=rotate(c2,30);c2=a;a=t;}
  h=[(h[0]+a)>>>0,(h[1]+c2)>>>0,(h[2]+c)>>>0,(h[3]+d)>>>0,(h[4]+e)>>>0];
 }
 return h.map(x=>x.toString(16).padStart(8,"0")).join("");
}
function gitBlob(raw){const b=unescape(encodeURIComponent(raw));return sha1Binary("blob "+b.length+"\0"+b);}
function assignment(source,name){
 const marker=name+" = ";
 const expression=new RegExp("^"+name+"\\s*=","gm");
 const found=[...source.matchAll(expression)];
 if(found.length!==1)throw Error("Ambiguous original definition: "+name);
 const start=found[0].index+marker.length;
 if(source.slice(found[0].index,start)!==marker)throw Error("Unexpected assignment spacing: "+name);
 let end=start,depth=0,quoted=false,escaped=false;
 for(;end<source.length;end++){
  const c=source[end];
  if(quoted){if(escaped)escaped=false;else if(c==="\\")escaped=true;else if(c==='"')quoted=false;continue;}
  if(c==='"'){quoted=true;continue;}
  if(c==="["||c==="{")depth++;
  if(c==="]"||c==="}")depth--;
  if(c==="\n"&&depth===0)break;
  if(depth<0)throw Error("Unbalanced literal: "+name);
 }
 if(quoted||depth||end===source.length)throw Error("Incomplete literal: "+name);
 const raw=source.slice(start,end),value=JSON.parse(raw);
 return {name,start,end,raw,value};
}
function masked(source,names){
 const ranges=names.map(name=>assignment(source,name)).sort((a,b)=>b.start-a.start);
 let result=source;for(const r of ranges)result=result.slice(0,r.start)+"__REVIEWED_"+r.name+"__"+result.slice(r.end);
 return result;
}
function ensure(value,message){if(!value)throw new Error(message);}
function stable(value){if(Array.isArray(value))return value.map(stable);if(value&&typeof value==="object")return Object.fromEntries(Object.keys(value).sort().map(k=>[k,stable(value[k])]));return value;}
function canonical(value){return JSON.stringify(stable(value));}
function sameData(a,b,message){ensure(canonical(a)===canonical(b),message);}
function clone(value){return JSON.parse(JSON.stringify(value));}
function utf8Bytes(value){return unescape(encodeURIComponent(value)).length;}
function keysEqual(value,keys,message){ensure(value&&typeof value==="object"&&!Array.isArray(value),message);sameData(Object.keys(value).sort(),[...keys].sort(),message);}
function canonicalJson(raw){const value=JSON.parse(raw);ensure(JSON.stringify(value,null,2)+"\n"===raw,"Census JSON differs from the reviewed producer's exact two-space JSON+LF encoding.");return value;}
function verifyBody(raw,blob,checksum){
 ensure(typeof raw==="string"&&utf8Bytes(raw)>0&&utf8Bytes(raw)<=POLICY.metadata_max_bytes,"Missing or oversized bounded source/metadata body.");
 ensure(/^[a-f0-9]{40}$/.test(blob),"Missing Git blob.");ensure(gitBlob(raw)===blob,"Git identity differs from actual bytes.");
 if(checksum!==undefined)ensure(sha256Utf8(raw)===checksum,"Source body SHA256 differs.");
 return {blob,sha256:sha256Utf8(raw)};
}
function populationCases(population){
 ensure(population&&typeof population==="object"&&!Array.isArray(population)&&Object.keys(population).length>0,"Missing test population.");
 let total=0;
 for(const [owner,functions]of Object.entries(population)){
  ensure(owner.split(".").every(x=>/^[A-Za-z_][A-Za-z0-9_]*$/.test(x)),"Malformed qualified owner.");
  ensure(functions&&typeof functions==="object"&&!Array.isArray(functions)&&Object.keys(functions).length>0,"Missing functions.");
  for(const [name,count]of Object.entries(functions)){ensure(/^[A-Za-z_][A-Za-z0-9_]*$/.test(name)&&Number.isSafeInteger(count)&&count>0&&count<=100000,"Malformed function identity/count.");total+=count;}
 }
 ensure(total>0&&total<=200000,"Unbounded population.");return total;
}
function moduleFor(owner,modules){const candidates=modules.filter(m=>owner===m||owner.startsWith(m+".")).sort((a,b)=>b.length-a.length);ensure(candidates.length>0&&(candidates.length===1||candidates[0].length>candidates[1].length),"Unknown or ambiguous class owner.");return candidates[0];}
function normalizeQualified(qualified,modules){
 populationCases(qualified);const result={};
 for(const [owner,functions]of Object.entries(qualified)){const module=moduleFor(owner,modules);result[module]??={};for(const [name,count]of Object.entries(functions))result[module][name]=(result[module][name]||0)+count;}
 return result;
}
function selectedQualified(full,qualified,selectors,mode){
 ensure(mode==="source"||mode==="installed","Unknown population mode.");
 const modules=Object.keys(full),entries=Object.entries(qualified).map(([owner,functions])=>({owner,functions,module:moduleFor(owner,modules)})),result={},seen=new Set();let weighted=0;
 for(const selector of selectors){
  ensure(typeof selector==="string"&&selector.length<4096,"Malformed selector.");
  const [path,...nodes]=selector.split("::"),file=path.endsWith(".py"),prefix=(file?path.slice(0,-3):path).replaceAll("/",".");
  ensure(file||mode==="source","Installed directory selector.");let admitted=0;
  for(const {owner,functions,module}of entries){
   if(file?module!==prefix:!module.startsWith(prefix+"."))continue;
   for(const [name,count]of Object.entries(functions)){
    const tail=[...owner.slice(module.length).split(".").filter(Boolean),name];if(nodes.length&&canonical(nodes)!==canonical(tail))continue;
    const key=owner+"::"+name;ensure(mode!=="installed"||!seen.has(key),"Installed selector duplicates a qualified identity.");
    seen.add(key);result[owner]??={};if(result[owner][name]!==undefined)ensure(result[owner][name]===count,"Repeated source identity changed multiplicity.");
    result[owner][name]=count;weighted+=count;admitted+=count;
   }
  }
  ensure(admitted>0,"Selector admits no observed cases: "+selector);
 }
 return {qualified:result,functions:normalizeQualified(result,modules),weighted};
}
function replaceValues(source,values){
 const spans=POLICY.constant_names.map(name=>assignment(source,name)).sort((a,b)=>b.start-a.start);
 let result=source;for(const r of spans){ensure(Object.prototype.hasOwnProperty.call(values,r.name),"Missing replacement");result=result.slice(0,r.start)+JSON.stringify(values[r.name],null,4)+result.slice(r.end);}return result;
}
function inspectBaseline(base){
 keysEqual(base,POLICY.baseline_files.map(x=>x.path),"Baseline file inventory changed.");
 for(const row of POLICY.baseline_files)verifyBody(base[row.path],row.blob,row.sha256);
 const source=base[POLICY.reader_path];
 ensure(sha256Utf8(masked(source,POLICY.constant_names))===POLICY.masked_reader_sha256,"Baseline outside-four-range identity changed.");
 const values=Object.fromEntries(POLICY.constant_names.map(name=>[name,assignment(source,name).value]));
 ensure(replaceValues(source,values)===source,"Original constants do not round-trip byte-exactly.");
 return {source,values};
}
function checkHistoricalProjection(base){
 inspectBaseline(base);
 const [selected,full,qualified]=POLICY.census_paths.map(p=>canonicalJson(base[p]));
 const oracle=canonicalJson(base[POLICY.v3_path]),source=selectedQualified(full.functions,qualified.qualified_functions,selected.source_selectors,"source"),installed=selectedQualified(full.functions,qualified.qualified_functions,selected.installed_selectors,"installed");
 sameData(source.qualified,selected.qualified_functions.source,"Historical source qualified projection differs.");
 sameData(installed.qualified,selected.qualified_functions.installed,"Historical installed qualified projection differs.");
 sameData(source.functions,oracle.source,"Historical source module projection differs.");
 sameData(installed.functions,oracle.installed,"Historical installed module projection differs.");
 ensure(source.weighted===selected.source_executed_cases,"Historical source multiplicity differs.");
 return {status:"HISTORICAL_DATA_JS_CONSISTENCY_ONLY",source_unique:populationCases(source.functions),source_weighted:source.weighted,installed:populationCases(installed.functions),source_selectors:selected.source_selectors.length,installed_selectors:selected.installed_selectors.length,current_census_created:false,reader_or_application_executed:false};
}

function preserveFields(after,before,mutable,label){
 keysEqual(after,Object.keys(before),label+" fields changed.");
 const left=clone(after),right=clone(before);
 for(const name of mutable){delete left[name];delete right[name];}
 sameData(left,right,label+" retained metadata changed.");
}
function setVoiceMain(source,binding){
 const marker='VOICE_PROFILES_MAIN_BINDING = {"blob": None, "sha256": None}';
 ensure(source.split(marker).length===2,"The unbound voice workflow literal is not unique.");
 keysEqual(binding,["blob","sha256"],"The voice main binding is not closed.");
 ensure(/^[a-f0-9]{40}$/.test(binding.blob)&&/^[a-f0-9]{64}$/.test(binding.sha256),"The reviewed voice main identity is missing.");
 const replacement="VOICE_PROFILES_MAIN_BINDING = "+JSON.stringify(binding);
 const output=source.replace(marker,replacement);
 ensure(output.split(replacement).length===2&&output.replace(replacement,marker)===source,"Voice binding does not reconstruct exactly.");
 return {source:output,marker,replacement};
}
function extractActualCollection(raw,receipt){
 ensure(typeof raw==="string"&&utf8Bytes(raw)===receipt.log.bytes&&sha256Utf8(raw)===receipt.log.sha256,"The complete actual job log identity differs.");
 const schemas=new Set(["carr.integration-collection/1","carr.integration-collection-summary/1","carr.integration-collection-payload/1"]),emitted=[];
 for(const decorated of raw.split(/\r?\n/)){
  const line=decorated.replace(/^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d+)?Z /,"");
  if(!line.startsWith("{"))continue;
  let value;try{value=JSON.parse(line);}catch(_){continue;}
  if(value&&typeof value==="object"&&!Array.isArray(value)&&schemas.has(value.schema))emitted.push({line,value});
 }
 ensure(emitted.length===POLICY.collection.selectors.length+2,"The actual collection receipt is incomplete or duplicated.");
 const rows=emitted.slice(0,-2),summary=emitted.at(-2).value,descriptor=emitted.at(-1).value;
 ensure(rows.every(r=>r.value.schema==="carr.integration-collection/1")&&summary.schema==="carr.integration-collection-summary/1"&&descriptor.schema==="carr.integration-collection-payload/1","Collection receipt ordering differs.");
 const payload=emitted.slice(0,-1).map(r=>r.line).join("\n")+"\n";
 ensure(utf8Bytes(payload)<=32*1024**2&&descriptor.bytes===utf8Bytes(payload)&&descriptor.sha256===sha256Utf8(payload)&&descriptor.runtime_acceptance==="NOT_RUN","The original emitted collection bytes/digest differ.");
 sameData(descriptor,receipt.payload,"Actual payload descriptor differs from the retained receipt.");
 return {rows:rows.map(r=>r.value),summary,descriptor};
}
function rebindReader(base,actual){
 // Pure transformation of independently retrieved Git bodies and completed
 // collection evidence. It performs no I/O, runs no tests and binds no main run.
 keysEqual(actual,["schema","reviewed_source","tree_blobs","files","collections"],"Actual voice rebind fields differ.");
 ensure(actual.schema==="carr.main-reader-voice-observed-rebind-input/1","Unexpected voice rebind input schema.");
 keysEqual(actual.reviewed_source,["commit","tree"],"Reviewed source identity fields differ.");
 for(const value of Object.values(actual.reviewed_source))ensure(typeof value==="string"&&/^[a-f0-9]{40}$/.test(value),"Reviewed source requires actual Git identities.");
 ensure(actual.tree_blobs&&typeof actual.tree_blobs==="object"&&!Array.isArray(actual.tree_blobs),"Missing complete reviewed Git leaf map.");
 const original=inspectBaseline(base),baseConfig=JSON.parse(base[POLICY.canonical_config_path]),baseOverlay=JSON.parse(base[POLICY.overlay_path]),baseDesign=JSON.parse(base[POLICY.design_path]);
 const baseDocs=POLICY.census_paths.map(p=>canonicalJson(base[p])),[oldSelected,oldFull,oldQualified,oldReconciliation]=baseDocs,baseOracle=canonicalJson(base[POLICY.v3_path]);
 const expectedInputs=[...POLICY.current_bindings.map(r=>r.path),...POLICY.census_paths,POLICY.voice_native.producer_path,POLICY.collection.plan.path];
 keysEqual(actual.files,expectedInputs,"The closed source/census/producer/plan input set changed.");
 const reviewedChanges=Object.fromEntries(POLICY.reviewed_binding_changes.map(r=>[r.path,r]));
 const bindings=POLICY.current_bindings.map(prior=>{
  const hashes=verifyBody(actual.files[prior.path],actual.tree_blobs[prior.path]);
  if(prior.path!==POLICY.v3_path){
   const allowed=reviewedChanges[prior.path]||prior;
   sameData(hashes,{blob:allowed.blob,sha256:allowed.sha256},"Unreviewed reader source pin: "+prior.path);
  }
  return {path:prior.path,...hashes};
 });
 ensure(bindings.length===32&&new Set(bindings.map(r=>r.path)).size===32,"The retained 32-path binding inventory differs.");
 const native=POLICY.voice_native;
 verifyBody(actual.files[native.producer_path],native.producer_blob,native.producer_sha256);
 ensure(actual.tree_blobs[native.producer_path]===native.producer_blob,"Native producer is not in the reviewed tree.");
 const planPin=POLICY.collection.plan;
 verifyBody(actual.files[planPin.path],planPin.blob,planPin.sha256);
 ensure(actual.tree_blobs[planPin.path]===planPin.blob&&utf8Bytes(actual.files[planPin.path])===planPin.bytes,"The actual focused plan identity differs.");
 const plan=canonicalJson(actual.files[planPin.path]);
 keysEqual(plan,["schema","selectors","test_blobs"],"The focused plan shape changed.");
 ensure(plan.schema==="carr.integration-collection-plan/1","The focused plan schema differs.");
 sameData(plan.selectors,POLICY.collection.selectors.map(selector=>({selector,required:true})),"The required selector sequence changed.");
 const expectedTracked=clone(oldReconciliation.current_test_blobs);
 for(const row of POLICY.new_modules){
  ensure(!(row.path in expectedTracked)&&!(row.module in oldFull.functions),"A new module replaces old history.");
  expectedTracked[row.path]=row.blob;
 }
 for(const [path,change]of Object.entries(POLICY.unchanged_counter_test_changes)){
  ensure(expectedTracked[path]===change.before,"Historical discovery fixture binding differs.");
  expectedTracked[path]=change.after;
 }
 sameData(plan.test_blobs,expectedTracked,"Only five new files and the reviewed discovery fixture may change.");
 ensure(Object.keys(plan.test_blobs).length===POLICY.collection.test_files,"The complete tracked test inventory differs.");
 const actualTracked={};
 for(const [path,blob]of Object.entries(actual.tree_blobs)){
  if(!path.startsWith("carr-library/"))continue;
  const relative=path.slice("carr-library/".length),name=relative.split("/").at(-1);
  if((relative.startsWith("tests/")||relative==="bootstrap/semantic_compat/test_probe.py")&&name.endsWith(".py")&&(name.startsWith("test_")||name.endsWith("_test.py")))actualTracked[relative]=blob;
 }
 sameData(actualTracked,plan.test_blobs,"The full actual tree test inventory differs from the focused plan.");
 const documentPins=POLICY.census_paths.map(path=>({path,...verifyBody(actual.files[path],actual.tree_blobs[path])}));
 const docs=POLICY.census_paths.map(path=>canonicalJson(actual.files[path])),[selected,fullDocument,qualifiedDocument,reconciliation]=docs;
 const oracle=canonicalJson(actual.files[POLICY.v3_path]),full=fullDocument.functions,qualified=qualifiedDocument.qualified_functions;
 preserveFields(selected,oldSelected,["subject_source","counts","source_executed_cases","source_selectors","installed_selectors","qualified_functions","test_blobs","census_sha256","collection_receipts"],"Selected census");
 preserveFields(fullDocument,oldFull,["subject_source","functions"],"Complete leaf census");
 preserveFields(qualifiedDocument,oldQualified,["subject_source","qualified_functions"],"Complete qualified census");
 preserveFields(reconciliation,oldReconciliation,["subject_source","application_and_test_source","counts","source_executed_cases","all_collected_modules","all_collected_cases","all_collected_qualified_owners","collection_receipts","module_origins","current_test_blobs"],"Reconciliation");
 for(const doc of docs)ensure(doc.runtime_acceptance==="NOT_RUN","Collection became application acceptance.");
 const collectionSource=POLICY.collection.sources.find(row=>row.commit===selected.subject_source);
 ensure(collectionSource&&docs.every(doc=>doc.subject_source===collectionSource.commit)&&reconciliation.application_and_test_source===collectionSource.commit,"The census must name one exact reviewed collection source.");
 const expectedFull=clone(oldFull.functions),expectedQualified=clone(oldQualified.qualified_functions);
 for(const row of POLICY.new_modules){
  expectedFull[row.module]=clone(row.functions);
  for(const [owner,counter]of Object.entries(row.qualified_functions)){
   ensure(!(owner in expectedQualified),"A new qualified owner overwrites old history.");
   expectedQualified[owner]=clone(counter);
  }
 }
 sameData(full,expectedFull,"The complete old module Counters or exact five additions differ.");
 sameData(qualified,expectedQualified,"The complete old qualified Counters or exact new owners differ.");
 sameData(normalizeQualified(qualified,Object.keys(full)),full,"Complete leaf/class-qualified Counters disagree.");
 const fullCases=populationCases(full);
 ensure(Object.keys(full).length===POLICY.new_full_modules&&reconciliation.all_collected_modules===Object.keys(full).length&&reconciliation.all_collected_cases===fullCases&&reconciliation.all_collected_qualified_owners===Object.keys(qualified).length,"Complete census totals differ.");
 sameData(reconciliation.current_test_blobs,expectedTracked,"Reconciliation current test identities differ.");
 const expectedSelected=clone(oldSelected.test_blobs);
 for(const row of POLICY.new_modules)expectedSelected[row.path]=row.blob;
 for(const [path,change]of Object.entries(POLICY.unchanged_counter_test_changes)){ensure(path in expectedSelected,"Changed fixture is not selected.");expectedSelected[path]=change.after;}
 sameData(selected.test_blobs,expectedSelected,"Selected source identities changed beyond the closed extension.");
 for(const [path,blob]of Object.entries(selected.test_blobs))ensure(actual.tree_blobs["carr-library/"+path]===blob,"Selected test bytes differ from the actual tree: "+path);
 const outside=Object.keys(oldSelected.test_blobs).filter(path=>!(path in plan.test_blobs)).sort();
 sameData(outside,[...POLICY.retained_outside_plan_probes].sort(),"The three retained selected probes must remain outside the tracked pytest plan.");
 for(const path of outside)ensure(selected.test_blobs[path]===oldSelected.test_blobs[path],"An outside-plan probe changed.");
 const additions=POLICY.new_modules.map(row=>row.path);
 sameData(selected.source_selectors,[...oldSelected.source_selectors,...additions],"Source selector order/multiplicity changed.");
 sameData(selected.installed_selectors,[...oldSelected.installed_selectors,...additions],"Installed selector order/multiplicity changed.");
 const sourceProjection=selectedQualified(full,qualified,selected.source_selectors,"source"),installedProjection=selectedQualified(full,qualified,selected.installed_selectors,"installed");
 for(const [mode,projection]of Object.entries({source:sourceProjection,installed:installedProjection})){
  sameData(selected.qualified_functions[mode],projection.qualified,"Selected qualified Counter differs: "+mode);
  sameData(oracle[mode],projection.functions,"The exact V3 population differs: "+mode);
 }
 const oracleOther=clone(oracle),oldOracleOther=clone(baseOracle);
 delete oracleOther.source;delete oracleOther.installed;delete oldOracleOther.source;delete oldOracleOther.installed;
 sameData(oracleOther,oldOracleOther,"Nonpopulation V3 fields changed.");
 const counts={source_modules:Object.keys(oracle.source).length,source_cases:populationCases(oracle.source),source_selectors:selected.source_selectors.length,installed_modules:Object.keys(oracle.installed).length,installed_cases:populationCases(oracle.installed),installed_selectors:selected.installed_selectors.length};
 sameData(selected.counts,counts,"Selected totals differ.");sameData(reconciliation.counts,counts,"Reconciliation totals differ.");
 ensure(selected.source_executed_cases===sourceProjection.weighted&&reconciliation.source_executed_cases===sourceProjection.weighted,"Weighted source total differs.");
 const selectedPaths=[...new Set([...Object.keys(oracle.source),...Object.keys(oracle.installed)].map(m=>m.replaceAll(".","/")+".py"))].sort();
 sameData(Object.keys(selected.test_blobs).sort(),selectedPaths,"Selected file union differs.");
 const censusDigest=sha256Utf8(canonical({qualified_functions:selected.qualified_functions,test_blobs:selected.test_blobs}));
 ensure(selected.census_sha256===censusDigest,"The selected census digest differs.");
 sameData(selected.collection_receipts,reconciliation.collection_receipts,"Census receipt sequences differ.");
 ensure(selected.collection_receipts.length===POLICY.prior_receipts+1,"Exactly six retained and one new complete collection receipts are required.");
 sameData(selected.collection_receipts.slice(0,POLICY.prior_receipts),oldSelected.collection_receipts,"A prior observed receipt was rewritten.");
 ensure(Array.isArray(actual.collections)&&actual.collections.length===1,"One complete actual host collection is required.");
 const item=actual.collections[0],receipt=selected.collection_receipts.at(-1);
 keysEqual(item,["receipt","rows","summary","raw_log","completed_job"],"Actual host collection input fields differ.");
 sameData(item.receipt,receipt,"Actual metadata differs from the saved receipt.");
 ensure(receipt.source_commit===collectionSource.commit&&Number.isSafeInteger(receipt.run_id)&&receipt.run_id>0&&Number.isSafeInteger(receipt.job_id)&&receipt.job_id>0&&Number.isSafeInteger(receipt.run_attempt)&&receipt.run_attempt>0,"Actual collection execution identity differs.");
 ensure(["success","failure"].includes(receipt.conclusion),"An incomplete/cancelled collection job cannot be substituted.");
 const job=item.completed_job;
 ensure(job&&job.id===receipt.job_id&&job.run_id===receipt.run_id&&job.run_attempt===receipt.run_attempt&&job.head_sha===receipt.source_commit&&job.status==="completed"&&job.conclusion===receipt.conclusion&&typeof job.completed_at==="string"&&job.completed_at.length>0,"Completed-job API identity/conclusion differs.");
 for(const field of ["log","payload"])ensure(receipt[field]&&Number.isSafeInteger(receipt[field].bytes)&&receipt[field].bytes>0&&/^[a-f0-9]{64}$/.test(receipt[field].sha256),"Missing actual log/payload identity.");
 const artifacts=receipt.artifact?[receipt.artifact]:receipt.artifacts;
 ensure(Array.isArray(artifacts)&&artifacts.length>0&&new Set(artifacts.map(row=>row.id)).size===artifacts.length,"Actual uploaded artifact metadata is missing or duplicated.");
 for(const artifact of artifacts)ensure(Number.isSafeInteger(artifact.id)&&artifact.id>0&&Number.isSafeInteger(artifact.size_in_bytes)&&artifact.size_in_bytes>0&&/^sha256:[a-f0-9]{64}$/.test(artifact.digest)&&artifact.workflow_run.id===receipt.run_id&&artifact.workflow_run.head_sha===receipt.source_commit,"Actual artifact identity differs.");
 if(receipt.artifact)ensure(!Object.prototype.hasOwnProperty.call(receipt,"artifacts"),"Ambiguous artifact metadata forms.");
 else ensure(receipt.artifact===null,"The multiple-artifact metadata form is not explicit.");
 const emitted=extractActualCollection(item.raw_log,receipt);
 sameData(item.rows,emitted.rows,"Supplied parsed rows differ from complete actual raw output.");sameData(item.summary,emitted.summary,"Supplied summary differs from actual raw output.");
 sameData(item.rows.map(row=>row.selector),POLICY.collection.selectors,"Actual required collection order differs.");
 const summary=item.summary;
 ensure(summary.status==="COLLECTED_NOT_EXECUTED"&&summary.test_bodies_executed===false&&summary.runtime_acceptance==="NOT_RUN"&&summary.source_commit===receipt.source_commit&&summary.run_id===receipt.run_id&&summary.run_attempt===receipt.run_attempt&&summary.plan_sha256===planPin.sha256,"The actual summary provenance/status differs.");
 ensure(summary.required_selectors===POLICY.collection.selectors.length&&summary.all_selectors===POLICY.collection.selectors.length&&summary.test_files===POLICY.collection.test_files,"The actual summary inventory differs.");
 sameData(summary.required_failed,[],"Required collection failures remain.");
 const expectedOrigins=clone(oldReconciliation.module_origins),owners=new Set();let cases=0,functions=0;
 for(const row of item.rows){
  keysEqual(row,["schema","status","selector","required","process_exit","collection_exit","collection_failures","case_count","functions","qualified_functions","test_bodies_executed"],"Actual row shape differs.");
  ensure(row.schema==="carr.integration-collection/1"&&row.status==="COLLECTED_NOT_EXECUTED"&&row.required===true&&row.test_bodies_executed===false&&row.process_exit===0&&row.collection_exit===0,"Actual row is not successful inert collection.");
  sameData(row.collection_failures,[],"An actual collection failure was hidden.");
  const module=row.selector.slice(0,-3).replaceAll("/",".");
  sameData(row.functions,{[module]:full[module]},"Actual module Counter differs from the saved complete map.");
  const expectedRowQualified=Object.fromEntries(Object.entries(qualified).filter(([owner])=>owner===module||owner.startsWith(module+".")));
  sameData(row.qualified_functions,expectedRowQualified,"Actual qualified Counter differs from the saved complete map.");
  const n=populationCases(row.functions);ensure(row.case_count===n,"Actual row total differs.");
  cases+=n;functions+=Object.keys(full[module]).length;for(const owner of Object.keys(row.qualified_functions))owners.add(owner);
  expectedOrigins[module]={cases:n,git_blob:plan.test_blobs[row.selector],job_id:receipt.job_id,path:"carr-library/"+row.selector,run_id:receipt.run_id,source:receipt.source_commit};
 }
 const focused={modules:item.rows.length,cases,function_keys:functions,qualified_owners:owners.size};
 sameData(focused,POLICY.collection.expected_focused,"Actual focused population differs from reviewed declarations.");
 ensure(summary.required_collected_cases===cases,"Actual aggregate case total differs.");
 sameData(reconciliation.module_origins,expectedOrigins,"Old untouched origins or the fifteen actual replacements differ.");
 const values={CANONICAL_REVIEWED_BINDINGS:bindings,CANONICAL_POPULATIONS:counts,CANONICAL_CENSUS_SHA256:censusDigest,CANONICAL_COLLECTION_RECEIPTS:documentPins};
 const fourBound=replaceValues(original.source,values),main=bindings.find(r=>r.path===".github/workflows/carr-windows.yml"),voiceBinding={blob:main.blob,sha256:main.sha256},bound=setVoiceMain(fourBound,voiceBinding),reader=bound.source;
 const restoredMain=reader.replace(bound.replacement,bound.marker);
 ensure(masked(restoredMain,POLICY.constant_names)===masked(original.source,POLICY.constant_names)&&sha256Utf8(masked(restoredMain,POLICY.constant_names))===POLICY.masked_reader_sha256,"Acceptance/control/history bytes changed outside the five exact literal values.");
 ensure(replaceValues(restoredMain,original.values)===original.source,"The complete reviewed 3647 reader does not reconstruct.");
 const overlay=clone(baseOverlay);
 Object.assign(overlay,{source_bindings:bindings,expected_populations:counts,source_selectors:selected.source_selectors,installed_selectors:selected.installed_selectors,qualified_functions:selected.qualified_functions,test_blobs:selected.test_blobs,census_sha256:censusDigest,collection_receipts:documentPins});
 for(const value of Object.values(overlay.candidate))ensure(value===null,"A main candidate was prematurely bound.");
 const overlayRaw=JSON.stringify(overlay,null,2)+"\n",config=clone(baseConfig);
 config.source_blobs=Object.fromEntries(bindings.map(r=>[r.path,r.blob]));
 config.voice_profiles_native=true;
 config.canonical_binding_overlay.sha256=sha256Utf8(overlayRaw);
 config.instruction="UNREADY_EXECUTION: exact reviewed source pins, six retained collection receipts and one complete actual host collection are reconciled at "+actual.reviewed_source.commit+". The final main source/tree/run/job/attempt and artifact remain null. The new pinned main requires the separate native voice report. Do not launch an artifact read. Collection, source review and historical parser controls do not qualify application execution, external models, cloning quality or manual/NVDA acceptance.";
 for(const name of ["source_commit","source_tree","run_id","job_id","run_attempt"])ensure(config[name]===null,"Premature main target.");for(const value of Object.values(config.artifact))ensure(value===null,"Premature artifact target.");
 const configRaw=JSON.stringify(config,null,2)+"\n",design=clone(baseDesign),readerRecord=POLICY.baseline_files.find(r=>r.path===POLICY.reader_path);
 design.historical_rebind_baseline={commit:POLICY.historical_metadata_commit,parent:baseDesign.parent,prior_reader:baseDesign.prior_reader,source_context:baseDesign.source_context,scope:baseDesign.scope,exact_source_delta:baseDesign.exact_source_delta,source_review:baseDesign.source_review,limits:baseDesign.limits};
 design.parent=actual.reviewed_source.commit;design.status="OBSERVED_HOST_COLLECTION_PINNED_MAIN_EXECUTION_UNBOUND";
 design.prior_reader={commit:POLICY.baseline_reader_commit,path:POLICY.reader_path,git_blob:readerRecord.blob,sha256:readerRecord.sha256,bytes:utf8Bytes(original.source)};
 design.current_reader={path:POLICY.reader_path,sha256:sha256Utf8(reader),bytes:utf8Bytes(reader)};
 design.scope={materialized_paths:16,replaced_literal_definitions:5,application_code_changed:false,workflow_changed:false,oracles_changed:false,census_documents_written:false,refs_changed:false,reader_launched:false};
 design.source_context={reviewed_source:actual.reviewed_source.commit,reviewed_tree:actual.reviewed_source.tree,reviewed_full_workflow_component:POLICY.reviewed_workflow_commit,main_blob:main.blob,v3_blob:config.source_blobs[POLICY.v3_path],actual_main_candidate:"UNBOUND",collection_complete:true,collection_provenance_snapshots:documentPins,collection_runs:selected.collection_receipts,collection_summary:{source_commit:receipt.source_commit,run_id:receipt.run_id,job_id:receipt.job_id,run_attempt:receipt.run_attempt,conclusion:receipt.conclusion,...focused},selected_census_sha256:censusDigest,observed_population_verification:{counts,source_executed_cases:sourceProjection.weighted,full_modules:Object.keys(full).length,full_cases:fullCases,full_qualified_owners:Object.keys(qualified).length,selected_paths:Object.keys(selected.test_blobs).length,complete_normalized_counters_match:true,exact_selected_digest:censusDigest,origins_match:true,three_outside_plan_probes_retained:true},runtime_acceptance:"NOT_RUN"};
 design.closed_map.final_git_and_sha256_pins="32 EXACT SOURCE BINDINGS AT "+actual.reviewed_source.commit;design.closed_map.current_source_bindings=bindings;
 design.exact_source_delta={baseline_reader_commit:POLICY.baseline_reader_commit,baseline_reader_sha256:readerRecord.sha256,changed_json_definitions:POLICY.constant_names.map(name=>({name,before_sha256:sha256Utf8(assignment(original.source,name).raw),after_sha256:sha256Utf8(assignment(reader,name).raw)})),voice_workflow_literal:{name:"VOICE_PROFILES_MAIN_BINDING",before:{blob:null,sha256:null},after:voiceBinding},outside_original_four_value_ranges_with_voice_literal_restored_sha256:POLICY.masked_reader_sha256,complete_inverse_reconstructs_3647:true,all_acceptance_functions_control_bodies_and_historical_branches_byte_exact:true};
 design.voice_profiles_native_extension={...clone(POLICY.source_extension),producer:clone(POLICY.voice_native),main_binding:voiceBinding,activation:"Mandatory boolean true only for the exact newly pinned main; forbidden for the historical main.",accepted_native_members:[native.raw_member,native.proof_member],runtime_acceptance:"NOT_RUN",quality:"NOT_QUALIFIED",normalizer_rejects_failure_prefixed_lines:true};
 design.limits={syntax_check:"NOT_RUN",parser_controls:"NOT_RUN_FOR_REBOUND_READER",artifact_read:"NOT_RUN",application_execution:"NOT_RUN",full_v3:"NOT_QUALIFIED",historical_pass_transfer:false};
 design.source_review={reader_predecessor:POLICY.baseline_reader_commit,this_successor:"Only four original JSON literal values, the one previously null reviewed-main literal, and corresponding current JSON declarations changed. Independent review remains required before use.",retained_historical_negative_controls:76,retained_historical_positive_controls:15,added_voice_negative_controls:27,added_voice_positive_controls:2,total_negative_controls:103,total_positive_controls:17,current_binding_review:"PENDING_INDEPENDENT_REVIEW",current_actual_parser_controls:"NOT_RUN_FOR_REBOUND_READER"};
 design.materialization_required[0]="The four observed census documents already exist in the independently reviewed source tree at these exact Git/SHA256 bindings. This reader transformation neither creates nor rewrites them.";
 const designRaw=JSON.stringify(design,null,2)+"\n",outputs={};
 for(const path of POLICY.materialization_paths)if(path!==POLICY.active_config_path)outputs[path]=base[path];
 outputs[POLICY.reader_path]=reader;outputs[POLICY.canonical_config_path]=configRaw;outputs[POLICY.active_config_path]=configRaw;outputs[POLICY.overlay_path]=overlayRaw;outputs[POLICY.design_path]=designRaw;
 sameData(Object.keys(outputs).sort(),[...POLICY.materialization_paths].sort(),"Reader materialization path inventory differs.");
 const mutable=new Set([POLICY.reader_path,POLICY.canonical_config_path,POLICY.active_config_path,POLICY.overlay_path,POLICY.design_path]);
 for(const [path,raw]of Object.entries(outputs)){ensure(utf8Bytes(raw)<=POLICY.metadata_max_bytes,"An output needs a separate measured bound review.");if(!mutable.has(path))ensure(raw===base[path],"Historical/workflow/wheel bytes changed.");}
 sameData(config.bounds,baseConfig.bounds,"Archive bounds changed.");ensure(config.wheel_extension.sha256===sha256Utf8(outputs[POLICY.wheel_path]),"Wheel locator digest differs.");
 sameData(overlay.history_files,baseOverlay.history_files,"Historical declarations changed.");sameData(overlay.root_exact_additions,baseOverlay.root_exact_additions,"Historical root additions changed.");sameData(design.new_controls,baseDesign.new_controls,"Historical controls were rewritten.");
 return {files:outputs,review:{status:"PREPARED_FOR_INDEPENDENT_SOURCE_REVIEW_NOT_EXECUTED",source_context:actual.reviewed_source,source_bindings:bindings,document_bindings:documentPins,execution_receipt_count:selected.collection_receipts.length,counts,source_executed_cases:sourceProjection.weighted,census_sha256:censusDigest,collection:{source_commit:receipt.source_commit,run_id:receipt.run_id,job_id:receipt.job_id,run_attempt:receipt.run_attempt,conclusion:receipt.conclusion,...focused},outside_value_ranges_with_voice_literal_restored_sha256:POLICY.masked_reader_sha256,constant_names:[...POLICY.constant_names,"VOICE_PROFILES_MAIN_BINDING"],targets:{source_commit:null,source_tree:null,run_id:null,job_id:null,run_attempt:null,artifact:{id:null,name:null,bytes:null,sha256:null}},output_hashes:Object.fromEntries(Object.entries(outputs).map(([path,raw])=>[path,{blob:gitBlob(raw),sha256:sha256Utf8(raw),bytes:utf8Bytes(raw)}]))}};
}
return {inspectBaseline,checkHistoricalProjection,rebindReader,describe:()=>clone(POLICY)};
})()
