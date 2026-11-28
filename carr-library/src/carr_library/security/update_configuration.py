"""Explicit owner-supplied update source review; no default endpoint or authority."""
from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path

from ..delivery_contract import IntegrationContext
from ._files import TrustError, component, directory, json_value, read_bytes
from .controller import TrustController
from .https import HTTPSRepository, HTTPSRepositoryClient
from .updates import LocalRepositoryClient, UpdatePolicy, relative_path


@dataclass(frozen=True)
class UpdateConfiguration:
    policy: UpdatePolicy
    repository: object
    cache: Path
    target: str
    source_sha256: str
    description: str

    def controller(self):
        """Called only after explicit review, in the existing desktop job."""
        client = (HTTPSRepositoryClient(self.cache, self.policy, self.repository)
                  if type(self.repository) is HTTPSRepository else
                  LocalRepositoryClient(self.cache, self.policy))
        context = IntegrationContext(self.policy.product, str(self.policy.current_build),
                                     self.policy.channel)
        return TrustController(updates=client, target=self.target, context=context)


def _path(value, parent):
    if type(value) is not str or not value or len(value) > 4096:
        raise TrustError('Choose a bounded local configuration path.')
    selected = Path(value)
    if not selected.is_absolute():
        selected = parent / selected
    directory(selected.parent)
    component(selected.name)
    return selected.absolute()


def _pinned(value, parent, maximum):
    if type(value) is not dict or set(value) != {'path', 'sha256'}:
        raise TrustError('Supply the exact local trust document and its independent digest.')
    raw = read_bytes(_path(value['path'], parent), maximum)
    if type(value['sha256']) is not str or sha256(raw).hexdigest() != value['sha256']:
        raise TrustError('The trust document differs from its independently reviewed digest.')
    return raw


def read_configuration(path):
    """Read bounded local bytes only; no cache, client or network is opened."""
    path = Path(path).absolute()
    raw = read_bytes(path, 16 * 1024)
    value = json_value(raw, maximum=16 * 1024)
    if (type(value) is not dict or set(value) != {
            'schema', 'product', 'channel', 'current_build', 'target',
            'bootstrap', 'cache', 'source'}
            or value['schema'] != 'carr-update-source/1'):
        raise TrustError('Use the exact versioned owner update source configuration.')
    parent = directory(path.parent)
    bootstrap = _pinned(value['bootstrap'], parent, 512000)
    policy = UpdatePolicy(value['product'], value['channel'], bootstrap,
                          value['bootstrap']['sha256'], value['current_build'])
    relative_path(value['target'])
    cache = _path(value['cache'], parent)
    source = value['source']
    if type(source) is not dict:
        raise TrustError('Choose an explicit local or HTTPS update source.')
    if source.get('kind') == 'local' and set(source) == {'kind', 'path'}:
        repository = directory(_path(source['path'], parent))
        if cache.is_relative_to(repository) or repository.is_relative_to(cache):
            raise TrustError('The update cache and local repository must be separate.')
        origin = 'Local signed repository: ' + str(repository)
    elif source.get('kind') == 'https' and set(source) == {
            'kind', 'url', 'timeout_seconds', 'ca'}:
        ca = None if source['ca'] is None else _pinned(source['ca'], parent, 128 * 1024)
        digest = None if source['ca'] is None else source['ca']['sha256']
        repository = HTTPSRepository(source['url'], source['timeout_seconds'], ca, digest)
        origin = ('HTTPS signed repository: ' + repository.url
                  + '\nTLS trust: ' + (digest or 'Operating-system trust store')
                  + f'\nTotal network deadline: {repository.timeout_seconds:g} seconds')
    else:
        raise TrustError('Unknown source fields or transport; no endpoint was contacted.')
    digest = sha256(raw).hexdigest()
    description = '\n'.join((
        'Review the update settings supplied by the application owner.',
        'Accept only when the publisher root identity was obtained independently.',
        f'Product: {policy.product}', f'Channel: {policy.channel}',
        f'Installed build floor: {policy.current_build}', f'Target: {value["target"]}',
        origin, f'Publisher root SHA256: {policy.bootstrap_sha256}',
        f'Local transfer cache: {cache}', f'Configuration SHA256: {digest}',
        '', 'Continue checks signed metadata for this source. A download requires its own review.',
        'This choice does not change licensing, enable automatic checks or install a package.'))
    return UpdateConfiguration(policy, repository, cache, value['target'], digest, description)
