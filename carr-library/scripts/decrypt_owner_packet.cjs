'use strict';
// The unmodified upstream TweetNaCl source and license remain in owner_relay_vendor.
const fs = require('node:fs');
const path = require('node:path');
const crypto = require('node:crypto');
const NACLSHA = '6bcd37a3b20dce913f82d4b23e4e2b661058b4b953df8a3f8c45d56ac4f72447';
const MAX_PLAIN = 384 * 1024;
const MAX_INPUT = 900000;
function requireValue(value) { if (!value) throw new Error('relay_decrypt_failed'); }
function source() {
  const file = path.join(__dirname, 'owner_relay_vendor', 'nacl-fast.js');
  requireValue(crypto.createHash('sha256').update(fs.readFileSync(file)).digest('hex') === NACLSHA);
  return require(file);
}
function hex(value, bytes) {
  requireValue(typeof value === 'string' && value.length === bytes * 2 && /^[0-9a-f]+$/.test(value));
  return new Uint8Array(Buffer.from(value, 'hex'));
}
function openBox(input) {
  requireValue(input && typeof input === 'object' && !Array.isArray(input)
    && Object.keys(input).sort().join(',') === 'ciphertext_hex,key_hex,nonce_hex');
  requireValue(typeof input.ciphertext_hex === 'string'
    && input.ciphertext_hex.length >= 32
    && input.ciphertext_hex.length <= (MAX_PLAIN + 16) * 2
    && input.ciphertext_hex.length % 2 === 0 && /^[0-9a-f]+$/.test(input.ciphertext_hex));
  const key = hex(input.key_hex, 32), nonce = hex(input.nonce_hex, 24);
  try {
    const plain = source().secretbox.open(
      new Uint8Array(Buffer.from(input.ciphertext_hex, 'hex')), nonce, key);
    requireValue(plain !== null && plain.length <= MAX_PLAIN);
    return plain;
  } finally { key.fill(0); nonce.fill(0); }
}
function readInput() {
  const chunks = []; let total = 0;
  while (true) {
    const buffer = Buffer.alloc(Math.min(65536, MAX_INPUT - total + 1));
    const count = fs.readSync(0, buffer, 0, buffer.length, null);
    if (count === 0) break;
    total += count; requireValue(total <= MAX_INPUT);
    chunks.push(buffer.subarray(0, count));
  }
  requireValue(total > 0);
  return JSON.parse(Buffer.concat(chunks).toString('utf8'));
}
function main() {
  requireValue(process.argv.length === 3);
  const output = process.argv[2];
  requireValue(path.isAbsolute(output) && path.resolve(output) === output);
  const directory = path.dirname(output), info = fs.lstatSync(directory);
  requireValue(info.isDirectory() && !info.isSymbolicLink() && (info.mode & 0o077) === 0);
  const plain = openBox(readInput()); let descriptor;
  try {
    descriptor = fs.openSync(output, 'wx', 0o600);
    fs.writeFileSync(descriptor, plain);
    fs.fsyncSync(descriptor);
  } finally {
    plain.fill(0);
    if (descriptor !== undefined) fs.closeSync(descriptor);
  }
}
module.exports = {openBox};
if (require.main === module) {
  try { main(); }
  catch (_) { process.stderr.write('relay_decrypt_failed\n'); process.exitCode = 1; }
}
