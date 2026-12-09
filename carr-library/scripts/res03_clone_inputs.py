"""Admission for a private two-reference RES-03 qualification (no inference)."""
from pathlib import Path


ENGINE = 'kx47-omnivoice'
LANGUAGE = 'uk'


def private_paths(manifests, output, repository, local_path):
    """Use the production local-path guard before writing any private output."""
    if len(manifests) != 2:
        raise ValueError('Choose exactly two approved local clone manifests.')
    repo = Path(repository).resolve(strict=True)
    paths = tuple(local_path(path) for path in manifests)
    root = local_path(output, must_exist=False)
    if len(set(paths)) != 2 or any(not p.is_file() for p in paths):
        raise ValueError('Choose two different existing manifest files.')
    if root.exists():
        raise ValueError('Choose a new private output directory.')
    for path in (*paths, root):
        if path.is_relative_to(repo) or repo.is_relative_to(path):
            raise ValueError('Keep clone manifests and output outside the checkout.')
    for path in paths:
        if root.is_relative_to(path.parent) or path.parent.is_relative_to(root):
            raise ValueError('Keep qualification output separate from profile directories.')
    return paths, root


def admit_pair(manifests, load):
    """The existing loader and registry remain the authorities for runtime admission."""
    if len(manifests) != 2:
        raise ValueError('Exactly two clone manifests are required.')
    pair = tuple(load(path, engine=ENGINE) for path in manifests)
    references = []
    for manifest in pair:
        if (manifest.personal_noncommercial is not True
                or manifest.settings.get('owner_authorized') is not True
                or LANGUAGE not in manifest.settings.get('languages', ())):
            raise ValueError('Each profile needs consent, personal terms and Ukrainian support.')
        reference = dict(manifest.files).get('sample.wav')
        if not reference:
            raise ValueError('Missing approved reference audio identity.')
        references.append(reference)
    if len(set(references)) != 2:
        raise ValueError('Two distinct reference recordings are required.')
    inventories = tuple(manifest.verify(require_complete=True) for manifest in pair)
    return pair, inventories


def select_pair(voices, profiles):
    if len(profiles) != 2 or profiles[0].id == profiles[1].id:
        raise ValueError('Two distinct registered voice identities are required.')
    selected = []
    for profile in profiles:
        matches = [voice for voice in voices if voice.engine == 'local-' + profile.id]
        if (len(matches) != 1 or LANGUAGE not in matches[0].languages
                or 'volume' not in matches[0].controls):
            raise ValueError('Expected exactly one Ukrainian clone with volume control per profile.')
        selected.append(matches[0])
    if selected[0].id == selected[1].id:
        raise ValueError('Two distinct synthesized voice identities are required.')
    return tuple(selected)
