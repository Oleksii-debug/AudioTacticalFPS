// Read immutable e719 original output only. No model, product import, network, retry, source edit or activation.
// The log's original INVALID and this separate arithmetic FAIL remain different records.
function utf8Bytes(s){const out=[];for(const c of s){const n=c.codePointAt(0);if(n<128)out.push(n);else if(n<2048)out.push(192|(n>>>6),128|(n&63));else if(n>=0xd800&&n<=0xdfff)throw Error("surrogate");else if(n<65536)out.push(224|(n>>>12),128|((n>>>6)&63),128|(n&63));else out.push(240|(n>>>18),128|((n>>>12)&63),128|((n>>>6)&63),128|(n&63));}return out;}
function sha256String(s){const b=utf8Bytes(s),n=b.length*8;b.push(128);while(b.length%64!==56)b.push(0);for(const v of [Math.floor(n/4294967296),n>>>0])for(let i=3;i>=0;i--)b.push((v>>>(8*i))&255);const K=[0x428a2f98,0x71374491,0xb5c0fbcf,0xe9b5dba5,0x3956c25b,0x59f111f1,0x923f82a4,0xab1c5ed5,0xd807aa98,0x12835b01,0x243185be,0x550c7dc3,0x72be5d74,0x80deb1fe,0x9bdc06a7,0xc19bf174,0xe49b69c1,0xefbe4786,0x0fc19dc6,0x240ca1cc,0x2de92c6f,0x4a7484aa,0x5cb0a9dc,0x76f988da,0x983e5152,0xa831c66d,0xb00327c8,0xbf597fc7,0xc6e00bf3,0xd5a79147,0x06ca6351,0x14292967,0x27b70a85,0x2e1b2138,0x4d2c6dfc,0x53380d13,0x650a7354,0x766a0abb,0x81c2c92e,0x92722c85,0xa2bfe8a1,0xa81a664b,0xc24b8b70,0xc76c51a3,0xd192e819,0xd6990624,0xf40e3585,0x106aa070,0x19a4c116,0x1e376c08,0x2748774c,0x34b0bcb5,0x391c0cb3,0x4ed8aa4a,0x5b9cca4f,0x682e6ff3,0x748f82ee,0x78a5636f,0x84c87814,0x8cc70208,0x90befffa,0xa4506ceb,0xbef9a3f7,0xc67178f2];const H=[0x6a09e667,0xbb67ae85,0x3c6ef372,0xa54ff53a,0x510e527f,0x9b05688c,0x1f83d9ab,0x5be0cd19],R=(x,n)=>(x>>>n)|(x<<(32-n));for(let o=0;o<b.length;o+=64){const W=Array(64);for(let i=0;i<16;i++)W[i]=((b[o+i*4]<<24)|(b[o+i*4+1]<<16)|(b[o+i*4+2]<<8)|b[o+i*4+3])>>>0;for(let i=16;i<64;i++){const x=W[i-15],y=W[i-2];W[i]=(W[i-16]+(R(x,7)^R(x,18)^(x>>>3))+W[i-7]+(R(y,17)^R(y,19)^(y>>>10)))>>>0;}let[a,c,d,e,f,g,h,j]=H;for(let i=0;i<64;i++){const t=(j+(R(f,6)^R(f,11)^R(f,25))+((f&g)^(~f&h))+K[i]+W[i])>>>0;const u=((R(a,2)^R(a,13)^R(a,22))+((a&c)^(a&d)^(c&d)))>>>0;j=h;h=g;g=f;f=(e+t)>>>0;e=d;d=c;c=a;a=(t+u)>>>0;}const a2=[a,c,d,e,f,g,h,j];for(let i=0;i<8;i++)H[i]=(H[i]+a2[i])>>>0;}return H.map(x=>x.toString(16).padStart(8,"0")).join("");}
const EXPECTED_FILES = {
  "tests/search/fixtures/res11_threshold_calibration_uk_en_sk.json": {
    "sha256": "3c509f5fd0d5d877807eea942dbe8bc8527828d33e37e518f5bee6e5883cf683",
    "git_blob": "598e51aa8d067ccb369bcff47b013488164e8ba0"
  },
  "tests/search/fixtures/res11_retrieval_gold_v1.json": {
    "sha256": "fcec3da96b0c744a10ca81f49f6737b077a4e1567e405037330e5a64c9389217",
    "git_blob": "ef70d164f2b337b475fd1ef3299ad998b8e7b927"
  },
  "tests/search/fixtures/res11_uk_morphology_revision_holdout_20261205.json": {
    "sha256": "6a0ebb188f5c11d2ba3d2ac68c13e98b9792c53f907168e8b0dd20f5d89f32e6",
    "git_blob": "6151443c5e0d642c22d319d55a33efc3d66842be"
  },
  "tests/search/fixtures/retrieval_edition_unseen_topic_uk_en_sk.json": {
    "sha256": "6c00f0189df8bf0365fcfb952b573461800510d72a54b236bef1bf5f95994101",
    "git_blob": "8e2c4e3ba947ece2c7ce93af4e589b9b48d0f6dd"
  },
  "tests/search/fixtures/retrieval_edition_unseen_answer_uk_en_sk.json": {
    "sha256": "41ff5e28c7684e63d18f1238da0a32b2a7431b0619366837f9cbfed37f0e0ebc",
    "git_blob": "3f012c0ecec7586fead2efae7e1e58bb15841770"
  },
  "tests/search/fixtures/plan6_independent_topic_20261209.json": {
    "sha256": "23ad07831f5db4cd17e1e61bea7548aa93864174122053339c92b7adc8325134",
    "git_blob": "1d2944f4cbe09bf6f3a52c63564d61ce5ecdf47d"
  },
  "tests/search/fixtures/plan6_independent_selected_20261209.json": {
    "sha256": "80f4534634c4cfe9bb11865f8a581fb71f03941922b8d1e6829868efbdcf6450",
    "git_blob": "6e82dd183780573629052d8e1707002e3f35c612"
  },
  "tests/search/fixtures/plan6_independent_selection_20261209.json": {
    "sha256": "7c390c44df46301322098299fc6de29597ea7e25bc014c315486d0aab2715657",
    "git_blob": "a703d89d8adb9f3cd76993023775a711820722ea"
  },
  "tests/search/fixtures/plan6_independent_v2_topic.json": {
    "sha256": "bffd5d9c573506df5c22ca71244c4434d62d488825858d62b3d1a91cded2ef88",
    "git_blob": "45fdad7e3ceacf706ba2b51bd8f67dec3eeef817"
  },
  "tests/search/fixtures/plan6_independent_v2_selected.json": {
    "sha256": "8ce2824118617ff9ee18927deb636887b3a14467c3d959154e8d4c084c2d6182",
    "git_blob": "d3ec0d8f820d44adbe5aaad7817945070b60714b"
  },
  "tests/search/fixtures/plan6_independent_v2_selected_selections.json": {
    "sha256": "e284a54677b8c26ce4b99d775d7cc59b740521353e8bfa44034252bb3d47ca24",
    "git_blob": "9f393e67bfe7e298691119d2b519d7da691d2e2e"
  },
  "tests/search/fixtures/plan6_regression_v3_topic_format2.json": {
    "sha256": "76e2d02780f64704d1bf6bb8ce8cc58dfcd3e5b73b62bfe67eb312bb7fa4b9d3",
    "git_blob": "9955485be629b6c562caa1b064bf1ee54652c9a3"
  },
  "tests/search/fixtures/plan6_regression_v3_selected_format2.json": {
    "sha256": "b47bcccab2657a9b12c453fe9c3c67176c9e95381628a59ec3fbe5efabf0b752",
    "git_blob": "bbc3e4f008b8152d9ff6caca3992d9117b359a47"
  },
  "tests/search/fixtures/plan6_regression_v3_selected_selections_format2.json": {
    "sha256": "562eff41ef92a20664e5c04db581cd52b88886d2906d31341c04ad23b41e8749",
    "git_blob": "1f56d032b7524e339af4ca59cf5d6b131f4e9bca"
  },
  "tests/search/fixtures/plan6_independent_v4_topic.json": {
    "sha256": "893327d7521bbabc671b42aac2c1a2e96b4b712561a426e3f864e4b11b15406f",
    "git_blob": "9582263784f248f6d283e3bfdb772f94d7cf6843"
  },
  "tests/search/fixtures/plan6_independent_v4_selected.json": {
    "sha256": "0db1ec95bb0aad0a69cf522ddb456bfd51e2710ecebe80bff4d867c445caac0e",
    "git_blob": "9e754697169dd0cf586b9436e4a088fddf9ce4ea"
  },
  "tests/search/fixtures/plan6_independent_v4_selected_selections.json": {
    "sha256": "0bf3acdc93da7b04c7ee8d51f29210eeb62d0a75d3baf05f45145877bcf5ee47",
    "git_blob": "5744e69a8ce0d8f575a608c75b65c6f2eb45094d"
  },
  "tests/search/fixtures/plan6_acceptance_policy_v1.json": {
    "sha256": "09aea2fd80e0b92ba57e8af4f9a698e22bbce0bc4683de2db7d3f31082282d62",
    "git_blob": "5ccd4e28b003815687cc2e4af8212770e7e5761b"
  },
  "tests/search/fixtures/res11_qualified_3606_reference.json": {
    "sha256": "444468db431c8654cf95dbf482860ead676c89bc883426f6c725c94954af9ece",
    "git_blob": "86cdbc4405908be70080d37b787f5d5457e4b129"
  },
  "scripts/evaluate_retrieval.py": {
    "sha256": "9732a0c35c157bb2e77008054f8afa4db63a1d7b28d9099e1867d9f4b422bc89",
    "git_blob": "e12e330215403bb79fbc65e6e48aa4fe45833591"
  },
  "scripts/qualify_p5_regressions.py": {
    "sha256": "a3aeab55fa3e78d41c8888d184e66b7110ae08e0512aa6f8177c2022a5cd737b",
    "git_blob": "a53405fee4dc2b135f2c130c4b83eabece0cbd44"
  },
  "scripts/qualify_independent_retrieval.py": {
    "sha256": "23474acbb0a2c19d83d9acb87b3707c32b012cf2d40cb47dba54962d7e91c14a",
    "git_blob": "dce04b47f0b69c5e176a83419ae94c49ce445964"
  },
  "scripts/qualify_legacy_retrieval.py": {
    "sha256": "962fcda0c8724fac484770041421b21529efe419fe1bf41fb7bfccebc7a64491",
    "git_blob": "c950fe081e25b32402f3dbd7125e12e1bfd85f03"
  },
  "scripts/verify_retrieval_receipt.py": {
    "sha256": "cd5f3c600c241f61a102dfb39485e2e4abd82bd3e5811e971ac1cb5bff7fe301",
    "git_blob": "f9d1d6d850e2f5223eeed475673130f736faf824"
  },
  "scripts/retrieval_quality_contract.py": {
    "sha256": "f693c4dffdbc80643c48587f3af0c6f6342fcb43dd2dc8a3c75382f09e42caac",
    "git_blob": "5987b0fc1aa25e68345cd93e41fe91cc87a968b6"
  },
  "scripts/project_retrieval_intents.py": {
    "sha256": "3dcee52b88c77c0eca283d14597307c415ae02deeb0bbbb302cee8cbff4e065e",
    "git_blob": "96ed6e33806279de2d644922ede1ff0e1551d6e0"
  },
  "src/carr_library/application.py": {
    "sha256": "a8856d86d23d7f3aa8724bd0c49dab1b0450210147a4a5465456e11c91e6dd85",
    "git_blob": "0e9fcef77a6a2bb0ea85d3cb498c972e43a82a83"
  },
  "src/carr_library/search/thematic.py": {
    "sha256": "f9be7fae7161540eadb758c6eb3d49a27a3cc68a069b0a22929720eedab72423",
    "git_blob": "5d2323b0c887ccee54ae66b714564e6811d995f8"
  },
  "src/carr_library/search/ranking.py": {
    "sha256": "de72e575d02a974bebe8dea1b5598168306f0f4c9b33e96b044383758e13d5d2",
    "git_blob": "4e7bef46cdaf4939b6e8c281adacacb2059ad91b"
  },
  "src/carr_library/semantic.py": {
    "sha256": "c155b4107ff9ffbc2801c93217eda7da15a37bb7987cbded39413175152b2342",
    "git_blob": "953354a9da5caf8611094cac4c1483848bc0502a"
  },
  "src/carr_library/semantic_cache.py": {
    "sha256": "79939044d8d8c35fb127ad89eb077f789918d348c9a6104e16a1540334e38e86",
    "git_blob": "a10a632631c0066bbc44950a78318b1be97cb06f"
  },
  "src/carr_library/search/semantic_windows.py": {
    "sha256": "ff2fb7f08f8d05bafd71e11c59397b9d0c189fe7f23be92a99950c1eaa41c263",
    "git_blob": "25d000429bfa141ac2d0444922ccefcc108d5050"
  },
  "src/carr_library/search/semantic_prominence.py": {
    "sha256": "074376f45a1d064f6692410cf88d5ae6b2e7dd5e352946f95061ce01b701f642",
    "git_blob": "ba6d11cf2216a959c1dac6ba6f05f620a11b76ce"
  },
  "src/carr_library/search/semantic_numeric.py": {
    "sha256": "6b1cbf0889ff067b8c5f0197c48904ea74c43be96a75d28117dee2587f90dd12",
    "git_blob": "44adc3f7512d33cdf7a408cd3a6b8273b7fde529"
  },
  "src/carr_library/search/semantic_coverage.py": {
    "sha256": "c0b7f9e99aed4721a94d45c86f8500a6510e787d1dfe58919cd8477ceddebdcb",
    "git_blob": "5cbdde97ada0fadd5c0c64fa7c5cac9a07283529"
  },
  "src/carr_library/search/question_terms.py": {
    "sha256": "5689d1f4bc3509ae63f60256f0afaddf5e3ce07f73585d3a33f24eec5dd4f840",
    "git_blob": "ce1d9fdb60f15faf745807782d129d0d18941e9b"
  },
  "src/carr_library/semantic_p5_runtime.py": {
    "sha256": "37bd53dd3360b5aaa6110b3c761fe0b413ec75082108873a8383ba2ecb8435d6",
    "git_blob": "4069150702f9632088385486ceb23b4d21c51098"
  },
  "src/carr_library/semantic_p5.py": {
    "sha256": "73b64dd4f14a6be9058541cf616a8f851dad7c4ac0af0fdc2e3b5cbfc2eb339b",
    "git_blob": "c8621aea63b098669ab2f38d15d0f1ba6c92d3c5"
  },
  "src/carr_library/semantic_p5_registry.py": {
    "sha256": "4b2a2aa45c1a0c141af67c1e8ec649742d2666aea415222c24efc3229315f3ec",
    "git_blob": "ee65a17e250bafb7ef39700c89f22a5d6aba3526"
  },
  "src/carr_library/semantic_p4.py": {
    "sha256": "3d131ad9d85298ab824c966a16f60e2d8184718e56ba933dbad80b31b98a63b8",
    "git_blob": "d0c12243fece4d6545fad6208912632177fd78d7"
  },
  "src/carr_library/search/semantic_atomic_coverage.py": {
    "sha256": "2d760a1a678f13e12f98bfeb63a7e9c0f04a21ef233e65ea7c5efc74c52317fb",
    "git_blob": "e698fd34214158bb3e2f26d39177ed73aa40ae13"
  }
};
const EXPECTED_RUNTIME_PROFILE = {
  "requested_provider": "CPUExecutionProvider",
  "gpu_qualification": "NOT_RUN",
  "threads": 2,
  "minimum_similarity": 0.25,
  "diagnostic_threshold_override": false,
  "diagnostic_numeric_evidence": false,
  "diagnostic_numeric_cutoff": null,
  "minimum_prominence": null,
  "minimum_query_similarity": 0.435,
  "diagnostic_query_similarity_override": false,
  "admission_policy_catalog": {
    "catalog": {
      "identity": "fbbc5b9f13e6dce47f8f4f17e5c29c7e91f06c9317d4bfb0160da0f871ea2aca",
      "profile": {
        "schema": "carr-semantic-admission-profile/3",
        "scope": "catalog",
        "minimum_similarity": 0.25,
        "minimum_query_similarity": 0.435,
        "minimum_concept_coverage": null,
        "selection_sha256": "0bf7d019e2f429a5fcfb6d2648113adb317dbb62d3cdcfdf1a42ffb1895a21ae",
        "protocol_sha256": "577c9a71f4147994bae08dbc6d7cf037b5ad0984b8679c4f308ebffa9e6cde8b",
        "admission_generation": "p5-joint-mmarco-minilm",
        "minimum_pair_score": -5.862664699554443,
        "minimum_pair_score_hex": "-0x1.7735e60000000p+2",
        "whole_query_model_identity": "5d1d26d946cfc8068133cdc0239b7f47cc31e346bc400ddcb48a494adb7880d8",
        "pair_model_identity": "7f6b158a51e1e7de0087ecd6f929c8376aeaf6bb4d1025517e93f0016f2bd6b9",
        "joint_pair_protocol": {
          "schema": "carr-semantic-joint-runtime/1",
          "model_manifest_sha256": "7f6b158a51e1e7de0087ecd6f929c8376aeaf6bb4d1025517e93f0016f2bd6b9",
          "score": "publisher single LABEL_0 raw ranking logit; identity activation",
          "pair_order": [
            "complete original query",
            "one complete exact source window"
          ],
          "template": "<s> query </s></s> window </s>",
          "truncation": "FORBIDDEN; reject an over-budget complete pair before inference",
          "padding": "NONE; native batch is exactly one pair",
          "maximum_pair_tokens_including_specials": 512,
          "maximum_pairs_per_admission": 4,
          "native_batch": 1,
          "native_execution": "CPUExecutionProvider; sequential; intra_threads=2; inter_threads=1",
          "runtime_versions": {
            "onnxruntime": "1.32.0",
            "tokenizers": "0.23.3",
            "numpy": "2.3.5"
          },
          "pair_score_cache": "NONE; existing whole-query embedding cache remains separate",
          "admission": "one complete query/window logit at or above the frozen inclusive cutoff",
          "anchors": "same first4 whole-query-eligible windows, preserving original order",
          "atomic_and_context_coverage_used": false,
          "development_protocol_sha256": "577c9a71f4147994bae08dbc6d7cf037b5ad0984b8679c4f308ebffa9e6cde8b"
        },
        "features_sha256": "1bccebdca32d41e923de8ad0aa059bb16273085d190619f15e10a621447f96c5",
        "parent_profile_identity": "0dbf2eb756ca068fd28bafc04c3156535b9fdd8d28a61c6e9af163b01565f8a9"
      }
    },
    "selected_edition": {
      "identity": "664571e3fe625fa32393f07b5c1f1f04fb933053c8adc97be7c1628200adf243",
      "profile": {
        "schema": "carr-semantic-admission-profile/3",
        "scope": "selected_edition",
        "minimum_similarity": 0.25,
        "minimum_query_similarity": 0.25,
        "minimum_concept_coverage": null,
        "selection_sha256": "0bf7d019e2f429a5fcfb6d2648113adb317dbb62d3cdcfdf1a42ffb1895a21ae",
        "protocol_sha256": "577c9a71f4147994bae08dbc6d7cf037b5ad0984b8679c4f308ebffa9e6cde8b",
        "admission_generation": "p5-joint-mmarco-minilm",
        "minimum_pair_score": -5.862664699554443,
        "minimum_pair_score_hex": "-0x1.7735e60000000p+2",
        "whole_query_model_identity": "5d1d26d946cfc8068133cdc0239b7f47cc31e346bc400ddcb48a494adb7880d8",
        "pair_model_identity": "7f6b158a51e1e7de0087ecd6f929c8376aeaf6bb4d1025517e93f0016f2bd6b9",
        "joint_pair_protocol": {
          "schema": "carr-semantic-joint-runtime/1",
          "model_manifest_sha256": "7f6b158a51e1e7de0087ecd6f929c8376aeaf6bb4d1025517e93f0016f2bd6b9",
          "score": "publisher single LABEL_0 raw ranking logit; identity activation",
          "pair_order": [
            "complete original query",
            "one complete exact source window"
          ],
          "template": "<s> query </s></s> window </s>",
          "truncation": "FORBIDDEN; reject an over-budget complete pair before inference",
          "padding": "NONE; native batch is exactly one pair",
          "maximum_pair_tokens_including_specials": 512,
          "maximum_pairs_per_admission": 4,
          "native_batch": 1,
          "native_execution": "CPUExecutionProvider; sequential; intra_threads=2; inter_threads=1",
          "runtime_versions": {
            "onnxruntime": "1.32.0",
            "tokenizers": "0.23.3",
            "numpy": "2.3.5"
          },
          "pair_score_cache": "NONE; existing whole-query embedding cache remains separate",
          "admission": "one complete query/window logit at or above the frozen inclusive cutoff",
          "anchors": "same first4 whole-query-eligible windows, preserving original order",
          "atomic_and_context_coverage_used": false,
          "development_protocol_sha256": "577c9a71f4147994bae08dbc6d7cf037b5ad0984b8679c4f308ebffa9e6cde8b"
        },
        "features_sha256": "1bccebdca32d41e923de8ad0aa059bb16273085d190619f15e10a621447f96c5",
        "parent_profile_identity": "29dc82fea3fdf9e59bc657e30adf0b4cb235d2c2f4822a6a91145f6a0d94253b"
      }
    }
  },
  "admission_generation": "p5",
  "minimum_pair_score": -5.862664699554443,
  "minimum_pair_score_hex": "-0x1.7735e60000000p+2",
  "joint_pair_protocol": {
    "schema": "carr-semantic-joint-runtime/1",
    "model_manifest_sha256": "7f6b158a51e1e7de0087ecd6f929c8376aeaf6bb4d1025517e93f0016f2bd6b9",
    "score": "publisher single LABEL_0 raw ranking logit; identity activation",
    "pair_order": [
      "complete original query",
      "one complete exact source window"
    ],
    "template": "<s> query </s></s> window </s>",
    "truncation": "FORBIDDEN; reject an over-budget complete pair before inference",
    "padding": "NONE; native batch is exactly one pair",
    "maximum_pair_tokens_including_specials": 512,
    "maximum_pairs_per_admission": 4,
    "native_batch": 1,
    "native_execution": "CPUExecutionProvider; sequential; intra_threads=2; inter_threads=1",
    "runtime_versions": {
      "onnxruntime": "1.32.0",
      "tokenizers": "0.23.3",
      "numpy": "2.3.5"
    },
    "pair_score_cache": "NONE; existing whole-query embedding cache remains separate",
    "admission": "one complete query/window logit at or above the frozen inclusive cutoff",
    "anchors": "same first4 whole-query-eligible windows, preserving original order",
    "atomic_and_context_coverage_used": false,
    "development_protocol_sha256": "577c9a71f4147994bae08dbc6d7cf037b5ad0984b8679c4f308ebffa9e6cde8b"
  }
};

const SOURCE = 'e719f0881823f39e42c2c3159e0aa59564d800ad';
const TREE = 'a851128f9732d2c7931eb29df08e485c4ca45429';
const RUN = 48435583429, JOB = 148775485436;
const LOG_SHA256 = 'aabe659675267095fce1f62134d73c7ae10c5554a689b5854983df11b8656c49';
const MINI_ID = '5d1d26d946cfc8068133cdc0239b7f47cc31e346bc400ddcb48a494adb7880d8';
const PAIR_ID = '7f6b158a51e1e7de0087ecd6f929c8376aeaf6bb4d1025517e93f0016f2bd6b9';
function strictJSON(raw) {
  if (typeof raw !== 'string' || utf8Bytes(raw).length > 8*1024*1024) throw Error('JSON byte bound');
  let i=0;
  const ws=()=>{while(i<raw.length && /[ \n\r\t]/.test(raw[i]))i++;};
  function string() {const start=i++;while(i<raw.length){if(raw[i]==='\\'){i+=2;continue;}if(raw[i++]==='"')return JSON.parse(raw.slice(start,i));}throw Error('Unterminated JSON string');}
  function value(depth=0) {
    if(depth>96)throw Error('JSON nesting bound');ws();const c=raw[i];
    if(c==='"')return string();
    if(c==='{'){i++;const out=Object.create(null),keys=new Set();ws();if(raw[i]==='}'){i++;return out;}while(true){ws();if(raw[i]!=='"')throw Error('Object key');const k=string();if(keys.has(k))throw Error('Duplicate JSON key: '+k);keys.add(k);ws();if(raw[i++]!==':')throw Error('Object colon');out[k]=value(depth+1);ws();const d=raw[i++];if(d==='}')return out;if(d!==',')throw Error('Object separator');}}
    if(c==='['){i++;const out=[];ws();if(raw[i]===']'){i++;return out;}while(true){if(out.length>100000)throw Error('Array bound');out.push(value(depth+1));ws();const d=raw[i++];if(d===']')return out;if(d!==',')throw Error('Array separator');}}
    for(const [s,v]of[['true',true],['false',false],['null',null]])if(raw.startsWith(s,i)){i+=s.length;return v;}
    const m=raw.slice(i).match(/^-?(?:0|[1-9]\d*)(?:\.\d+)?(?:[eE][+-]?\d+)?/);if(!m)throw Error('JSON scalar');i+=m[0].length;const n=Number(m[0]);if(!Number.isFinite(n))throw Error('Nonfinite JSON');return n;
  }
  const result=value();ws();if(i!==raw.length)throw Error('Trailing JSON');return result;
}
function canonical(value) {
  if(Array.isArray(value))return '['+value.map(canonical).join(',')+']';
  if(value && typeof value==='object')return '{'+Object.keys(value).sort().map(k=>JSON.stringify(k)+':'+canonical(value[k])).join(',')+'}';
  return JSON.stringify(value);
}
function same(a,b) {return canonical(a)===canonical(b);}
function mean(values){return values.length?values.reduce((a,b)=>a+b,0)/values.length:null;}
function legacyScore(order,relevant,k) {
  const ranks=[...new Set(order)].slice(0,k), expected=new Set(relevant);
  if(!expected.size)return {recall:null,mrr:null,precision:null,ndcg:null,false_positive:!!ranks.length};
  const good=ranks.filter(x=>expected.has(x));let dcg=0,idcg=0;
  ranks.forEach((x,i)=>{if(expected.has(x))dcg+=1/Math.log2(i+2);});
  for(let i=1;i<=Math.min(k,expected.size);i++)idcg+=1/Math.log2(i+1);
  const first=ranks.findIndex(x=>expected.has(x));
  return {recall:good.length/expected.size,mrr:first<0?0:1/(first+1),precision:good.length/k,ndcg:dcg/idcg,false_positive:null};
}
function legacyAggregate(rows) {
  const p=rows.filter(x=>x.recall!==null),n=rows.filter(x=>x.false_positive!==null);
  const times=rows.map(x=>x.milliseconds).sort((a,b)=>a-b),half=Math.floor(times.length/2);
  return {positive_queries:p.length,negative_queries:n.length,
    recall:mean(p.map(x=>x.recall)),mrr:mean(p.map(x=>x.mrr)),precision:mean(p.map(x=>x.precision)),ndcg:mean(p.map(x=>x.ndcg)),
    negative_false_positive_rate:mean(n.map(x=>Number(x.false_positive))),p50_ms:times.length%2?times[half]:(times[half-1]+times[half])/2,p95_ms:times[Math.ceil(.95*times.length)-1]};
}
function workMetrics(order,relevant,works,k) {
  const raw=order.slice(0,k),all=[...new Set(order)],display=[...new Set(raw)],relevantSet=new Set(relevant);
  const relevantWorks=new Set(relevant.map(x=>works[x])),displayWorks=new Set(display.map(x=>works[x]));
  const hit=display.filter(x=>relevantSet.has(x)).length,allhit=all.filter(x=>relevantSet.has(x)).length;
  const wh=[...displayWorks].filter(x=>relevantWorks.has(x)).length,first=raw.findIndex(x=>relevantWorks.has(works[x]));
  return {displayed_row_count:raw.length,displayed_edition_count:display.length,relevant_edition_count:relevant.length,displayed_relevant_editions:hit,
    returned_edition_count:all.length,returned_relevant_editions:allhit,displayed_work_count:displayWorks.size,relevant_work_count:relevantWorks.size,displayed_relevant_works:wh,
    edition_precision_ceiling_at_k:relevant.length?Math.min(k,relevant.length)/k:null,returned_hit_precision_at_k:display.length?hit/display.length:relevant.length?0:null,
    returned_hit_precision_all:all.length?allhit/all.length:relevant.length?0:null,returned_work_precision_at_k:displayWorks.size?wh/displayWorks.size:relevant.length?0:null,
    work_recall_at_k:relevantWorks.size?wh/relevantWorks.size:null,work_mrr_at_k:relevantWorks.size?(first<0?0:1/(first+1)):null,
    first_row_relevant_work:!!raw.length&&relevantWorks.has(works[raw[0]]),negative_with_any_results:relevant.length?null:!!all.length};
}
function workAggregate(rows) {
  const p=rows.filter(x=>x.relevant_edition_count),n=rows.filter(x=>!x.relevant_edition_count),sum=(rs,k)=>rs.reduce((s,x)=>s+x[k],0);
  const returned=sum(rows,'displayed_edition_count'),relevant=sum(rows,'displayed_relevant_editions'),positiveReturned=sum(p,'displayed_edition_count'),allReturned=sum(rows,'returned_edition_count'),allRelevant=sum(rows,'returned_relevant_editions'),negativeHits=sum(n,'negative_with_any_results');
  return {queries:rows.length,positive_queries:p.length,negative_queries:n.length,displayed_edition_count:returned,displayed_relevant_editions:relevant,returned_edition_count:allReturned,returned_relevant_editions:allRelevant,negative_queries_with_results:negativeHits,
    work_recall_at_k:mean(p.map(x=>x.work_recall_at_k)),work_mrr_at_k:mean(p.map(x=>x.work_mrr_at_k)),positive_first_row_relevant_work_rate:mean(p.map(x=>Number(x.first_row_relevant_work))),
    edition_precision_ceiling_at_k:mean(p.map(x=>x.edition_precision_ceiling_at_k)),returned_hit_precision_at_k:returned?relevant/returned:p.length?0:null,
    positive_returned_hit_precision_at_k:positiveReturned?relevant/positiveReturned:p.length?0:null,returned_hit_precision_all:allReturned?allRelevant/allReturned:p.length?0:null,
    negative_false_positive_rate:n.length?negativeHits/n.length:null};
}
function auditOriginals(rawLog, inputs) {
  let checks=0,caseRows=0;const req=(ok,msg)=>{checks++;if(!ok)throw Error(msg);};
  const eq=(a,b,msg)=>req(same(a,b),msg);
  const metric=(a,b,msg)=>{req(typeof a===typeof b,msg+' type');if(typeof b==='number')req(Number.isFinite(a)&&Math.abs(a-b)<=1e-12*Math.max(1,Math.abs(a),Math.abs(b)),msg);else eq(a,b,msg);};
  const metrics=(a,b,msg)=>{eq(Object.keys(a).sort(),Object.keys(b).sort(),msg+' keys');for(const k of Object.keys(b))metric(a[k],b[k],msg+'/'+k);};
  req(sha256String(rawLog)===LOG_SHA256,'Original decoded log differs');
  req(inputs.schema==='res11-p5-e719-independent-original-inputs/1'&&inputs.source_commit===SOURCE&&inputs.source_tree===TREE&&inputs.run_id===RUN&&inputs.run_attempt===1&&inputs.model_job_id===JOB,'Input identity');
  eq(Object.keys(inputs.files).sort(),Object.keys(EXPECTED_FILES).sort(),'Frozen file set');
  for(const[p,pin]of Object.entries(EXPECTED_FILES)){const f=inputs.files[p];req(typeof f.raw==='string'&&sha256String(f.raw)===pin.sha256&&f.git_blob===pin.git_blob,'Frozen file '+p);}
  const run=strictJSON(inputs.run_json),jobs=strictJSON(inputs.jobs_json).jobs,arts=strictJSON(inputs.artifacts_json).artifacts;
  req(run.id===RUN&&run.run_attempt===1&&run.head_sha===SOURCE&&run.event==='push'&&run.conclusion==='failure','Actual run');
  req(jobs.length===3&&jobs.some(j=>j.id===JOB&&j.conclusion==='failure')&&jobs.filter(j=>j.name.startsWith('source (')&&j.conclusion==='success').length===2,'Actual jobs');
  const job=jobs.find(j=>j.id===JOB);const required=['Replay all 384 selected P5 decisions once through ordinary LibraryApp search','Evaluate the frozen concept candidate on the separate calibration corpus','Evaluate both explicit rankings on all unchanged gold and holdout axes','Evaluate all four exposed topic and selected-edition cohorts','Verify native outbound rules remained active through actual evaluation','Restore only owned native firewall state'];
  for(const name of required)req(job.steps.some(s=>s.name===name&&s.conclusion==='success'),'Actual step '+name);
  req(job.steps.some(s=>s.name==='Assess all 19 primary reports and 13 frozen quality scopes without any model replay'&&s.conclusion==='failure'),'Original assessor failed');
  req(arts.length===3,'Original artifact count');
  const expectedArtifacts={16350372197:[313910,'e24f1449100266ca6db861321450509c32ea6e1c721708d363cf75c4f27f91c6'],16349966382:[71411,'6662e950f40fdc02b0adaa079065472f5f6a99fa9071c25a0e030152cba5e9f6'],16348543987:[70339,'5be284eca15e6d880de007a8bee6401b8b03cbe47eb353fa73b5a4a5041c92e9']};
  for(const a of arts){const e=expectedArtifacts[a.id];req(e&&a.size_in_bytes===e[0]&&a.digest==='sha256:'+e[1]&&a.workflow_run.id===RUN&&a.workflow_run.head_sha===SOURCE,'Original artifact identity');}
  const parsed=[];const lines=rawLog.split(/\r?\n/).map(l=>l.replace(/^\uFEFF?\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d\.\d+Z /,'').replace(/^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d\.\d+Z /,''));
  // Primary evaluator receipts and the original assessor summary are complete single-line JSON.
  // Other stdout includes multiline native diagnostics; those stay in the untouched log.
  for(let i=0;i<lines.length;i++)if(lines[i].startsWith('{"')&&lines[i].endsWith('}')){const o=strictJSON(lines[i]);parsed.push({line:i+1,raw:lines[i],obj:o});}
  const records=parsed.filter(x=>x.obj.schema==='carr-retrieval-evaluation/1');req(records.length===19,'All nineteen original reports');
  const invalid=parsed.filter(x=>x.obj.schema==='res11-p5-regression-qualification/1');
  req(invalid.length===1&&invalid[0].obj.status==='INVALID'&&invalid[0].obj.error.message==='Legacy receipt is not the frozen ordinary product profile.','Original INVALID summary');
  const read=n=>inputs.files['tests/search/fixtures/'+n].raw;
  const dual=strictJSON(read('res11_uk_morphology_revision_holdout_20261205.json'));
  const project=axis=>JSON.stringify({schema:'carr-retrieval-gold/1',documents:dual.documents,queries:dual.queries.map(q=>({language:q.language,text:q.text,relevant:q[axis]}))},null,2)+'\n';
  const raws={'calibration':read('res11_threshold_calibration_uk_en_sk.json'),'gold':read('res11_retrieval_gold_v1.json'),'holdout-topic':project('topic'),'holdout-answer':project('answer'),'frozen-topic':read('retrieval_edition_unseen_topic_uk_en_sk.json'),'frozen-answer':read('retrieval_edition_unseen_answer_uk_en_sk.json')};
  const bases=['plan6_independent_topic_20261209.json','plan6_independent_v2_topic.json','plan6_regression_v3_topic_format2.json','plan6_independent_v4_topic.json'];
  const selected=['plan6_independent_selected_20261209.json','plan6_independent_v2_selected.json','plan6_regression_v3_selected_format2.json','plan6_independent_v4_selected.json'];
  const sidecars=['plan6_independent_selection_20261209.json','plan6_independent_v2_selected_selections.json','plan6_regression_v3_selected_selections_format2.json','plan6_independent_v4_selected_selections.json'];
  const sides={};for(let i=0;i<4;i++){raws['v'+(i+1)+'-topic']=read(bases[i]);raws['v'+(i+1)+'-selected']=read(selected[i]);sides['v'+(i+1)+'-selected']=read(sidecars[i]);}
  const keys=[['calibration','diverse'],...['diverse','relevance'].flatMap(r=>['gold','holdout-topic','holdout-answer','frozen-topic','frozen-answer'].map(a=>[a,r])),...Array.from({length:4},(_,i)=>['topic','selected'].map(s=>['v'+(i+1)+'-'+s,'diverse'])).flat()];
  const baseline=records[0].obj;const expectedIdentity=['model','model_identity','harness_sha256','module_sha256','versions','runtime_profile','executed_modes','candidate_class','model_after_verified','pair_model','pair_model_identity','pair_model_after_verified','pair_graph_contract','model_resource_paths','passive_rank_measurement'];
  req(baseline.model_identity===MINI_ID&&baseline.pair_model_identity===PAIR_ID&&baseline.model_after_verified===true&&baseline.pair_model_after_verified===true,'Sealed resource identities');
  req(sha256String(canonical(baseline.pair_model))===PAIR_ID,'Pair manifest digest');
  req(sha256String(canonical([baseline.model,'fastembed/0.9.1','minilm-128-unit-f64-v1']))===MINI_ID,'MiniLM manifest digest');
  eq(baseline.versions,{fastembed:'0.9.1',onnxruntime:'1.32.0',tokenizers:'0.23.3',numpy:'2.3.5'},'Runtime versions');
  eq(baseline.runtime_profile,EXPECTED_RUNTIME_PROFILE,'Frozen P5 runtime profile');
  eq(baseline.passive_rank_measurement,{mechanism:'existing-patch.object-wraps-rank',purpose:'call-count-and-explicit-edition-intent-only',rank_calls_per_semantic_case:1,score_observers:0,behavior_replacement:false,included_in_search_timing:true},'Passive rank identity');
  for(const [name,digest]of Object.entries(baseline.module_sha256))req(EXPECTED_FILES['src/'+name.replaceAll('.','/')+'.py'].sha256===digest,'Actual module '+name);
  req(baseline.harness_sha256===EXPECTED_FILES['scripts/evaluate_retrieval.py'].sha256,'Actual harness');
  for(const [scope,c]of Object.entries(baseline.runtime_profile.admission_policy_catalog))req(c.identity===sha256String(canonical(c.profile))&&c.profile.scope===scope,'Profile digest '+scope);
  const outcomes={},bindings=[];
  records.forEach((record,index)=>{
    const [axis,ranking]=keys[index],report=record.obj,raw=raws[axis],fixture=strictJSON(raw),side=sides[axis]?strictJSON(sides[axis]):null;
    req(report.fixture_sha256===sha256String(raw)&&report.ranking===ranking,'Report mapping '+axis+'/'+ranking);
    req(report.k===5&&report.documents===fixture.documents.length&&report.fixture_schema===fixture.schema&&report.ranking_evidence==='FIXTURE_DOCUMENT_ORDINALS_V1','Report shape '+axis);
    for(const key of expectedIdentity)eq(report[key],baseline[key],'Execution identity '+axis+'/'+key);
    req(report.semantic_status==='EXECUTED'&&report.python_socket_policy==='BLOCKED'&&report.candidate_class==='carr_library.semantic_p5_runtime.P5OfflineSemanticRanker','Actual P5 route');
    const ids=fixture.documents.map(x=>x.id),works=Object.fromEntries(fixture.documents.map(x=>[x.id,x.work||x.id])),groups=[...new Set(ids.map(id=>works[id]))];
    eq(report.document_work_ordinals,ids.map(id=>groups.indexOf(works[id])+1),'Work grouping');req(report.fixture_work_count===groups.length,'Work count');
    const choices=side?side.selected_editions:null;
    if(side){req(side.fixture_sha256===sha256String(raw)&&choices.length===fixture.queries.length,'Selections');req(report.selection_sha256===sha256String(sides[axis]),'Selection hash');eq(report.selected_edition_ordinals,choices.map(id=>id===null?null:ids.indexOf(id)+1),'Selection ordinals');}
    else req(!('selection_sha256'in report)&&!('selected_edition_ordinals'in report),'Unexpected selection');
    const scopeResult={modes:{},legacy:{},orders:{}},evidence={};
    for(const mode of ['thematic','semantic']){
      const modeReport=report.modes[mode];req(modeReport.cases.length===fixture.queries.length,'Case count');
      const oldRows=[],newRows=[],orders=[];
      fixture.queries.forEach((q,i)=>{
        const c=modeReport.cases[i],order=c.returned_document_ordinals;
        req(c.ordinal===i+1&&c.language===q.language.toLowerCase(),'Case identity');req(Array.isArray(order)&&order.length<=100&&order.every(n=>Number.isInteger(n)&&n>=1&&n<=ids.length),'Case ranks');
        req(c.source_verified_hits===order.length&&Number.isFinite(c.milliseconds)&&c.milliseconds>=0,'Case evidence/timing');
        const selectedId=choices?choices[i]:null;
        if(selectedId!==null)req(order.every(n=>ids[n-1]===selectedId),'Selected scope');
        if(mode==='semantic'){const scope=selectedId===null?'catalog':'selected_edition';eq(c.admission_policy,{...baseline.runtime_profile.admission_policy_catalog[scope],selected_edition_ordinal:selectedId===null?null:ids.indexOf(selectedId)+1},'Case admission');}
        else req(!('admission_policy'in c),'Unexpected thematic admission');
        const mapped=order.map(n=>ids[n-1]),scores=legacyScore(mapped,q.relevant,5);
        for(const [k,v]of Object.entries(scores))metric(c[k],v,'Case metric '+axis+'/'+mode+'/'+(i+1)+'/'+k);
        oldRows.push({language:c.language,milliseconds:c.milliseconds,source_verified_hits:order.length,...scores});
        newRows.push({ordinal:i+1,language:c.language,selected_edition:selectedId,...workMetrics(mapped,q.relevant,works,5)});
        orders.push(order);caseRows++;
      });
      const overall=legacyAggregate(oldRows),languages=[...new Set(fixture.queries.map(q=>q.language.toLowerCase()))].sort();
      metrics(modeReport.overall,overall,'Overall '+axis+'/'+mode);
      eq(Object.keys(modeReport.by_language).sort(),languages,'Metric languages');
      const byLanguage={};for(const l of languages){byLanguage[l]=legacyAggregate(oldRows.filter(x=>x.language===l));metrics(modeReport.by_language[l],byLanguage[l],'Language '+axis+'/'+mode+'/'+l);}
      const workByLanguage=Object.fromEntries(languages.map(l=>[l,workAggregate(newRows.filter(x=>x.language===l))]));
      scopeResult.modes[mode]={overall:workAggregate(newRows),by_language:workByLanguage,selected_edition:{status:choices?'SCOPE_MATCH':'NOT_EXERCISED',scope_violations:0,metrics:workAggregate(newRows.filter(x=>x.selected_edition!==null))},cases:newRows};
      scopeResult.legacy[mode]={overall,by_language:byLanguage};scopeResult.orders[mode]=orders;
      const total=oldRows.reduce((a,c)=>a+c.source_verified_hits,0);evidence[mode]={status:total?'PASS':'NOT_EXERCISED',verified_hits:total,cases_with_hits:oldRows.filter(x=>x.source_verified_hits>0).length};
    }
    eq(report.source_evidence,evidence,'Source summaries');
    const executed=Object.values(evidence).every(x=>x.status==='PASS')?'PASS':'NOT_EXERCISED';req(report.executed_source_checks===executed&&report.source_checks===executed,'Source status');
    outcomes[axis+'/'+ranking]=scopeResult;
    bindings.push({axis,ranking,log_line:record.line,logged_json_sha256:sha256String(record.raw),fixture_sha256:report.fixture_sha256,report_artifact_file_bytes:'NOT_REVERIFIED_FROM_LOG',case_count:fixture.queries.length});
  });
  const paired={};for(const ranking of ['diverse','relevance'])for(const axis of ['holdout','frozen']){const a=outcomes[axis+'-topic/'+ranking],b=outcomes[axis+'-answer/'+ranking];for(const mode of ['thematic','semantic'])eq(a.orders[mode],b.orders[mode],'Label-axis rank identity');paired[axis+'/'+ranking]='MATCH';}
  const policy=strictJSON(read('plan6_acceptance_policy_v1.json')),reference=strictJSON(read('res11_qualified_3606_reference.json'));
  const calibration=outcomes['calibration/diverse'].legacy.semantic;const calibrationFailures=[];
  if(calibration.overall.positive_queries!==12||calibration.overall.negative_queries!==12)calibrationFailures.push('counts');
  for(const [scope,v]of Object.entries({overall:calibration.overall,...calibration.by_language}))if(v.recall!==1||v.mrr!==1)calibrationFailures.push(scope+' recall/MRR');
  if(calibration.overall.negative_false_positive_rate>3/12+1e-12)calibrationFailures.push('FPR');
  const legacyFailures=[],legacyScopes={};let pooledNeg=0,pooledHits=0;
  for(const axis of ['gold','holdout-topic','holdout-answer','frozen-topic','frozen-answer']){
    const current=outcomes[axis+'/diverse'].legacy.semantic,previous=reference.axes[axis];legacyScopes[axis]=current;
    for(const [lang,row]of Object.entries({overall:current.overall,...current.by_language})){
      const prev=lang==='overall'?previous.overall:previous.by_language[lang];req(row.positive_queries===prev.positive_queries&&row.negative_queries===prev.negative_queries,'Legacy counts');
      if(['gold','holdout-topic','frozen-topic'].includes(axis))for(const k of ['recall','mrr'])if(prev[k]-row[k]>reference.limits.maximum_recall_mrr_loss+1e-12)legacyFailures.push({axis,language:lang,metric:k,loss:prev[k]-row[k]});
    }
    if(['gold','holdout-topic','frozen-topic'].includes(axis)){const row=current.overall;pooledNeg+=row.negative_queries;pooledHits+=Math.round(row.negative_false_positive_rate*row.negative_queries);if(row.negative_false_positive_rate>reference.limits.maximum_individual_topic_fpr+1e-12)legacyFailures.push({axis,metric:'negative_false_positive_rate',actual:row.negative_false_positive_rate});}
  }
  if(pooledHits/pooledNeg>reference.limits.maximum_pooled_topic_fpr+1e-12)legacyFailures.push({axis:'pooled-topic',metric:'negative_false_positive_rate',actual:pooledHits/pooledNeg});
  const failures=[],cohorts={},limits=policy.independent_cohort;
  const bound=(scope,name,actual,threshold,minimum=true)=>{req(Number.isFinite(actual),'Bound metric');if(minimum?actual+1e-12<threshold:actual>threshold+1e-12)failures.push({scope,metric:name,actual,[minimum?'minimum':'maximum']:threshold});};
  for(let v=1;v<=4;v++){
    const topic=outcomes['v'+v+'-topic/diverse'],selected=outcomes['v'+v+'-selected/diverse'],tm=topic.modes.semantic,sm=selected.modes.semantic;
    for(const [metricName,policyName]of [['work_recall_at_k','work_recall_at_5_minimum'],['work_mrr_at_k','work_mrr_at_5_minimum'],['positive_first_row_relevant_work_rate','precision_at_1_minimum']]){
      bound('v'+v+'/topic/overall',metricName,tm.overall[metricName],limits[policyName]);
      for(const[lang,row]of Object.entries(tm.by_language))bound('v'+v+'/topic/'+lang,metricName,row[metricName],limits['per_language_'+policyName]);
    }
    bound('v'+v+'/topic/overall','negative_false_positive_rate',tm.overall.negative_false_positive_rate,limits.negative_false_positive_rate_maximum,false);
    const positives=sm.cases.filter(x=>x.relevant_edition_count);req(positives.length===24&&positives.every(x=>x.relevant_edition_count===1&&x.selected_edition!==null),'Selected positives');
    const selectedRecall=mean(positives.map(x=>x.displayed_relevant_editions));bound('v'+v+'/selected/positive','selected_edition_recall_at_5',selectedRecall,limits.selected_edition_recall_at_5_minimum);
    bound('v'+v+'/selected','wrong_workspace_or_edition_results',sm.selected_edition.scope_violations,limits.wrong_workspace_or_edition_results_maximum,false);
    bound('v'+v+'/selected/overall','negative_false_positive_rate',sm.overall.negative_false_positive_rate,limits.negative_false_positive_rate_maximum,false);
    for(const[scope,o]of[['topic',topic],['selected',selected]]){const index=keys.findIndex(k=>k[0]==='v'+v+'-'+scope&&k[1]==='diverse'),rows=records[index].obj.modes.semantic.cases;const returned=rows.reduce((n,x)=>n+x.returned_document_ordinals.length,0),verified=rows.reduce((n,x)=>n+x.source_verified_hits,0);req(returned>0,'Source exercised');bound('v'+v+'/'+scope,'source_identity_and_exact_quote_success_rate',verified/returned,limits.source_identity_and_exact_quote_success_rate);bound('v'+v+'/'+scope,'p95_search_milliseconds',o.legacy.semantic.overall.p95_ms,limits.p95_search_milliseconds_maximum,false);}
    cohorts['v'+v]={topic:{overall:tm.overall,by_language:tm.by_language,latency:topic.legacy.semantic.overall.p95_ms},selected:{overall:sm.overall,selected_positive_queries:positives.length,selected_edition_recall_at_5:selectedRecall,latency:selected.legacy.semantic.overall.p95_ms}};
  }
  if(calibrationFailures.length)failures.push({scope:'calibration',metric:'frozen_calibration_gate',actual:'FAIL'});
  if(legacyFailures.length)failures.push({scope:'legacy',metric:'legacy_topic_gate',actual:'FAIL'});
  return {schema:'res11-p5-e719-independent-log-arithmetic/1',status:failures.length?'FAIL':'ARITHMETIC_PASS_EXECUTION_REVIEW_PENDING',source_commit:SOURCE,source_tree:TREE,run_id:RUN,run_attempt:1,model_job_id:JOB,
    original_qualifier_summary:invalid[0].obj,original_qualifier_full_artifact:'PRESERVED_IN_ORIGINAL_ZIP_NOT_RECREATED_FROM_SUMMARY',primary_reports:19,quality_scopes:13,case_mode_rows:caseRows,checks,mismatches:0,
    original_decoded_log_sha256:LOG_SHA256,frozen_source_bindings:EXPECTED_FILES,report_bindings:bindings,paired_rankings:paired,calibration:{status:calibrationFailures.length?'FAIL':'PASS',failures:calibrationFailures,...calibration},
    legacy:{status:legacyFailures.length?'FAIL':'PASS',failures:legacyFailures,pooled_topic_negative_queries:pooledNeg,pooled_topic_negative_queries_with_results:pooledHits,pooled_topic_fpr:pooledHits/pooledNeg,all_axes:legacyScopes},
    exposed_regressions:cohorts,decision:{failures},model_calls:0,fresh_cohorts:0,production_activation:false,d12_b_acceptance:'NOT_DECIDED',whole_plan_acceptance:'NOT_DECIDED',
    limitations:['This is a separate original-log arithmetic assessor, not the original CI qualifier.','Original JSON payloads are read from the exact decoded model job log; archive file bytes, CRC, firewall JSON and replay JSON are not reverified here.','API steps confirm which original execution steps succeeded; they do not replace their raw artifact receipts.','Source module bytes, both resource identities and report metadata are checked without loading a model or importing product code.','Fixing the legacy/P5 binder incompatibility cannot turn these four frozen FPR failures into PASS.']};
}

if (typeof module !== 'undefined') {
  module.exports = {auditOriginals, strictJSON, legacyScore, legacyAggregate, workMetrics, workAggregate};
  if (require.main === module) {
    const fs = require('node:fs');
    const a = process.argv.slice(2);
    if (a.length !== 6 || a[0] !== '--log' || a[2] !== '--inputs' || a[4] !== '--output') {
      throw Error('Usage: node audit_e719_original_log.cjs --log original-model-job.log --inputs original-reader-inputs.json --output new-review.json');
    }
    const read = p => {const b=fs.readFileSync(p);if(!b.length||b.length>4*1024*1024)throw Error('Input file byte bound');return b.toString('utf8');};
    const result = auditOriginals(read(a[1]), strictJSON(read(a[3])));
    fs.writeFileSync(a[5], JSON.stringify(result,null,2)+'\n', {encoding:'utf8',flag:'wx'});
    console.log(JSON.stringify({status:result.status,original_qualifier_status:result.original_qualifier_summary.status,primary_reports:result.primary_reports,quality_scopes:result.quality_scopes,case_mode_rows:result.case_mode_rows,checks:result.checks,failures:result.decision.failures,model_calls:0}));
    process.exitCode = result.status === 'FAIL' ? 2 : 0;
  }
}
