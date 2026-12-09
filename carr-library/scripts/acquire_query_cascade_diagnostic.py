"""Acquire only the two exact public model revisions for an isolated CI diagnostic.

Run before the native outbound firewall is installed, in its own interpreter.
No application import, inference, installation or model approval occurs here.
Inference runs in a fresh offline process after independent local verification.
"""
import argparse
import ast
from hashlib import file_digest, sha1, sha256
import importlib.metadata
import json
from pathlib import Path
import runpy
import shutil


def descriptor():
    tree = ast.parse((Path(__file__).parent / 'evaluate_retrieval_cascade.py').read_text(encoding='utf-8'))
    values = [ast.literal_eval(node.value) for node in tree.body if isinstance(node, ast.Assign)
              and any(isinstance(target, ast.Name) and target.id == 'RERANKER' for target in node.targets)]
    if len(values) != 1:
        raise ValueError('Expected the single pinned diagnostic model descriptor.')
    return values[0]


def digest(path):
    with path.open('rb') as stream:
        return file_digest(stream, 'sha256').hexdigest()


def acquire(directory):
    if importlib.metadata.version('huggingface-hub') != '1.16.1':
        raise ValueError('Acquisition requires the pinned Hugging Face client.')
    from huggingface_hub import HfApi, hf_hub_download

    directory = Path(directory).absolute()
    directory.mkdir(parents=True, exist_ok=False)
    cache = directory / 'download-cache'
    helper = runpy.run_path(str(Path(__file__).resolve().parents[1] / 'packaging/model_bundle.py'))
    minilm = directory / 'minilm'
    minilm.mkdir()
    for name in sorted(helper['FILES']):
        source = hf_hub_download(helper['REPO'], name, revision=helper['REVISION'], cache_dir=cache, token=False)
        shutil.copyfile(source, minilm / name)
    minilm_proof = helper['seal'](minilm)
    with (directory / 'minilm-manifest.json').open('x', encoding='utf-8') as stream:
        json.dump(minilm_proof, stream, sort_keys=True)

    model = descriptor()
    api = HfApi(endpoint='https://huggingface.co', token=False)
    info = api.model_info(model['repo'], revision=model['revision'], files_metadata=True, token=False)
    if info.sha != model['revision'] or info.gated:
        raise ValueError('Diagnostic model revision or public access differs.')
    upstream = {item.rfilename: item for item in info.siblings}
    target = directory / 'bge'
    target.mkdir()
    (target / 'onnx').mkdir()
    evidence = {}
    for name, expected in model['hashes'].items():
        item = upstream[name]
        source = hf_hub_download(model['repo'], name, revision=model['revision'], cache_dir=cache, token=False)
        local = target / name
        shutil.copyfile(source, local)
        size = local.stat().st_size
        actual = digest(local)
        if size != item.size or actual != expected:
            raise ValueError('Pinned diagnostic asset size or SHA256 mismatch: ' + name)
        if item.lfs:
            published = item.lfs.sha256
            kind = 'LFS_SHA256'
            if actual != published:
                raise ValueError('Publisher LFS SHA256 mismatch: ' + name)
        else:
            published = item.blob_id
            kind = 'GIT_BLOB_SHA1'
            checksum = sha1(('blob ' + str(size) + '\0').encode('ascii'))
            with local.open('rb') as stream:
                while block := stream.read(1024 * 1024):
                    checksum.update(block)
            if checksum.hexdigest() != published:
                raise ValueError('Publisher Git blob identity mismatch: ' + name)
        evidence[name] = {'size': size, 'sha256': actual, 'publisher_digest': published,
                          'publisher_digest_kind': kind}

    card = Path(hf_hub_download(model['base_repo'], 'README.md', revision=model['base_revision'],
                                cache_dir=cache, token=False))
    if (digest(card) != model['base_model_card_sha256']
            or 'license: apache-2.0' not in card.read_text(encoding='utf-8').lower()):
        raise ValueError('Base model license declaration or model-card identity differs.')
    proof = {'schema': 'carr-query-cascade-acquisition/1', 'status': 'PINNED_AND_PUBLISHER_VERIFIED',
             'minilm': minilm_proof, 'reranker': model, 'reranker_files': evidence,
             'base_model_card_sha256': model['base_model_card_sha256'],
             'license_declaration': 'Apache-2.0', 'inference': 'NOT_RUN',
             'production_activation': False,
             'acquisition_script_sha256': sha256(Path(__file__).read_bytes()).hexdigest()}
    # These are disposable duplicates of the now independently verified regular
    # model files, never application data. Keep the final model directories only.
    shutil.rmtree(cache)
    return proof


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--directory', required=True, type=Path)
    args = parser.parse_args()
    print(json.dumps(acquire(args.directory), sort_keys=True, allow_nan=False))


if __name__ == '__main__':
    main()
