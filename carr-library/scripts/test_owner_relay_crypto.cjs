'use strict';
const assert = require('node:assert/strict');
const crypto = require('node:crypto');
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');
const child = require('node:child_process');
const helper = path.join(__dirname, 'decrypt_owner_packet.cjs');
const {openBox} = require(helper);
// First three unchanged public vectors from dchest/tweetnacl-js,
// e6141a20553498697e9e7d92fbc4517994caff52,
// test/data/secretbox.random.js blob30f4746d10d71f43dcf80d48f873ccbd2204257c.
const vectors = [
  [
    "givKPH4F/eDcIEUZcws1+BIWqcnx35Ul4qkA7Ilxj1c=",
    "crkCCNKADjatFscwlBoDjXw62dhwMNMp",
    "",
    "ebNFUe0iT6F8tkYMy5Cg2Q=="
  ],
  [
    "hHMQ5Z8jKNzdADMt+jxhYF5437On2tZcokdNX4h5nxI=",
    "qem0uDdL2JT2ObMjonw0UUqOfWTMg7le",
    "1Q==",
    "VJViVugBhKeaOvfSlHkTzUQ="
  ],
  [
    "3J6KRrXpxS9RkfS0eFQbBdlIpWMjonDv4ty0hPZ1/Bg=",
    "cZaDOkcRFR8dB5ixKUER8VUEKV4U/wLu",
    "bVs=",
    "8T+ZmMp6dVzECd2jwSyKq4QT"
  ]
];
const hex = x => Buffer.from(x, 'base64').toString('hex');
const directory = fs.mkdtempSync(path.join(os.tmpdir(), 'relay-crypto-contracts-'));
fs.chmodSync(directory, 0o700);
let known = 0, rejected = 0;
try {
  for (let i = 0; i < vectors.length; i++) {
    const [key, nonce, message, ciphertext] = vectors[i];
    const input = {key_hex: hex(key), nonce_hex: hex(nonce), ciphertext_hex: hex(ciphertext)};
    const expected = Buffer.from(message, 'base64');
    assert.deepEqual(Buffer.from(openBox(input)), expected);
    const output = path.join(directory, 'vector-' + i);
    const run = child.spawnSync(process.execPath, [helper, output], {
      input: JSON.stringify(input), encoding: 'utf8', timeout: 10000, maxBuffer: 4096,
      env: {PATH: process.env.PATH || '', LANG: 'C.UTF-8'}
    });
    assert.equal(run.status, 0);
    assert.equal(run.stdout, '');
    assert.equal(run.stderr, '');
    assert.deepEqual(fs.readFileSync(output), expected);
    assert.equal(fs.statSync(output).mode & 0o777, 0o600);
    known++;
    for (const field of ['key_hex', 'nonce_hex', 'ciphertext_hex']) {
      const bad = {...input};
      const changed = Buffer.from(bad[field], 'hex'); changed[0] ^= 1;
      bad[field] = changed.toString('hex');
      assert.throws(() => openBox(bad), /relay_decrypt_failed/);
      const refused = path.join(directory, 'refused-' + i + '-' + field);
      const result = child.spawnSync(process.execPath, [helper, refused], {
        input: JSON.stringify(bad), encoding: 'utf8', timeout: 10000, maxBuffer: 4096,
        env: {PATH: process.env.PATH || '', LANG: 'C.UTF-8'}
      });
      assert.equal(result.status, 1);
      assert.equal(result.stdout, '');
      assert.equal(result.stderr, 'relay_decrypt_failed\n');
      assert.equal(fs.existsSync(refused), false);
      rejected++;
    }
    const repeat = child.spawnSync(process.execPath, [helper, output], {
      input: JSON.stringify(input), encoding: 'utf8', timeout: 10000, maxBuffer: 4096
    });
    assert.equal(repeat.status, 1);
    assert.deepEqual(fs.readFileSync(output), expected);
  }
  const [key, nonce, , ciphertext] = vectors[1];
  const valid = {key_hex: hex(key), nonce_hex: hex(nonce), ciphertext_hex: hex(ciphertext)};
  for (const bad of [{...valid, key_hex: valid.key_hex.slice(2)},
                     {...valid, nonce_hex: valid.nonce_hex.toUpperCase()},
                     {...valid, ciphertext_hex: '0'},
                     {...valid, extra: 'rejected'}]) {
    assert.throws(() => openBox(bad), /relay_decrypt_failed/);
    rejected++;
  }
  assert.equal(known, 3);
  assert.equal(rejected, 13);
  console.log(JSON.stringify({status:'PASS', known_answer_vectors:known,
    tampered_or_malformed_inputs_rejected:rejected, existing_outputs_unchanged:3,
    scope:'public cryptographic and byte-IO contracts; no private session or transfer'}));
} finally { fs.rmSync(directory, {recursive:true, force:true}); }
