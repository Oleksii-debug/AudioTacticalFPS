"""Present an approved OpenVoice profile as a local speech-registry voice."""
from contextlib import ExitStack
from hashlib import sha256
from pathlib import Path
import os
import re

from .engines import (EngineUnavailable, Voice, _apply_pcm16_gain, _cancelled,
                      _invoke, _number, _output, _wave_info)
from ..native_file_metadata import stream_change_time
from ..progress import without_progress_observers
from .jobs import (_json_bytes, _replacement_identity, atomic_json, checked_directory,
                   file_identity, publish_noreplace, regular_file, sha256_file, verified_reader)
from .kx47_voice_profile import (
    MAX_PROFILE_BYTES, _CONVERTERS, _ENCODER, _check_profile, _copy_input, _retained_stage, _stopped,
    create_voice_profile, openvoice_transfer_identity, transfer_voice_profile,
)
from .model_manifest import LocalModelManifest, digest_file, local_path
from .models import digest, text
from .openvoice_npz import check_embedding


ENGINE = 'kx47-openvoice'
_PROFILE = 'profile.npz'
_SHA = re.compile('[0-9a-f]{64}')
_LANGUAGE = re.compile('[a-z]{2,3}(?:-[a-z0-9]{2,8})*')
_MAX_LANGUAGES = 1024


def _never_cancelled():
    """The known-pure default needs no preliminary runtime rehash."""
    return False


def _locale(value):
    locale = (value.casefold().replace('_', '-')
              if type(value) is str and len(value) <= 36 and value.isascii() else '')
    if not _LANGUAGE.fullmatch(locale):
        raise ValueError('Choose an explicit known language for the carrier voice.')
    return locale


def is_base_carrier(engine):
    """Match the base-only registry available to a reopened OpenVoice profile."""
    from .kx47_omnivoice import OmniVoiceEngine
    from .voice_profiles import ManagedVoiceEngine
    return not isinstance(engine, (NamedOpenVoiceEngine, OmniVoiceEngine, ManagedVoiceEngine))


def _carrier(registry, identity, language, cancelled):
    _stopped(cancelled)
    engine = registry._engine(identity)
    _stopped(cancelled)
    if not is_base_carrier(engine):
        raise EngineUnavailable('Choose a base speech voice as the OpenVoice carrier.')
    review = getattr(engine, 'review_voice', None)
    paired = _invoke(review, identity, cancelled=cancelled) if callable(review) else None
    _stopped(cancelled)
    if paired is None:
        voice = next((row for row in _invoke(engine.voices, cancelled=cancelled)
                      if row.id == identity and row.available), None)
    else:
        voice, fingerprint = paired
    supported = []
    if voice is not None and voice.available and voice.id == identity:
        for value in voice.languages:
            try:
                supported.append(_locale(value))
            except ValueError:
                continue
    if not any(language == item or language.startswith(item + '-') or item.startswith(language + '-')
               for item in supported):
        raise EngineUnavailable('The selected carrier voice and language are unavailable.')
    _stopped(cancelled)
    if paired is None:
        fingerprint = registry.cache_identity(identity, cancelled=cancelled)
    _stopped(cancelled)
    return voice, digest(fingerprint)


def profile_parameters(manifest, *, cancelled=lambda: False):
    _stopped(cancelled)
    settings = manifest.settings
    common = {'toolkit_root', 'owner_authorized', 'runtime'}
    single = {'carrier_voice', 'language', 'carrier_sha256'}
    if (manifest.engine != ENGINE or set(dict(manifest.files)) != {_PROFILE}
            or set(settings) not in (common | single, common | {'carriers'})
            or settings['owner_authorized'] is not True
            or type(settings['toolkit_root']) is not str or not Path(settings['toolkit_root']).is_absolute()):
        raise ValueError('Choose a voice profile prepared and authorized for local OpenVoice use.')
    toolkit = checked_directory(local_path(settings['toolkit_root']))
    if 'carriers' in settings:
        raw_carriers = settings['carriers']
        if type(raw_carriers) is not dict or not 2 <= len(raw_carriers) <= _MAX_LANGUAGES:
            raise ValueError(f'Choose two to {_MAX_LANGUAGES} explicit carrier languages for this shared voice.')
    else:
        raw_carriers = {_locale(settings['language']): {'voice': settings['carrier_voice'],
                                                       'sha256': settings['carrier_sha256']}}
    carriers = {}
    for raw_language, row in raw_carriers.items():
        _stopped(cancelled)
        language = _locale(raw_language)
        if (language in carriers or type(row) is not dict or set(row) != {'voice', 'sha256'}
                or type(row['sha256']) is not str or not _SHA.fullmatch(row['sha256'])):
            raise ValueError('The OpenVoice profile has an ambiguous or invalid language carrier.')
        carriers[language] = text(row['voice'], 'carrier voice ID', maximum=512), row['sha256']
    runtime = settings['runtime']
    if (type(runtime) is not dict
            or set(runtime) != {'weights', 'offline_optimized', 'script_sha256', 'interpreter_sha256'}
            or type(runtime['offline_optimized']) is not bool or type(runtime['weights']) is not dict):
        raise ValueError('The OpenVoice profile has no exact runtime identity.')
    weights = runtime['weights']
    matches = set(weights) - {_ENCODER}
    if (len(matches) != 1 or _ENCODER not in weights or not matches <= set(_CONVERTERS)
            or any(type(value) is not str or not _SHA.fullmatch(value)
                   for value in (*weights.values(), runtime['script_sha256'], runtime['interpreter_sha256']))):
        raise ValueError('The OpenVoice profile has invalid model or helper digests.')
    if digest({'embedding': dict(manifest.files)[_PROFILE], 'settings': settings}) != manifest.revision:
        raise ValueError('The OpenVoice profile parameters differ from their saved revision.')
    _stopped(cancelled)
    embedding = manifest.asset(_PROFILE)
    _stopped(cancelled)
    _check_profile(embedding)
    _stopped(cancelled)
    check_embedding(embedding, dict(manifest.files)[_PROFILE], cancelled=cancelled)
    return toolkit, carriers, embedding


def prepare_named_voice(embedding, toolkit, destination, *, name, registry, authorized,
                        carrier=None, language=None, carriers=None, recordings=None,
                        cancelled=lambda: False, progress=None, return_manifest_sha=False):
    """Publish a private profile suitable for the existing local engine manager."""
    from .media_conversion import _cancellation_queries
    _, content_cancelled = _cancellation_queries(cancelled, None)
    if type(return_manifest_sha) is not bool:
        raise ValueError('Choose an explicit manifest receipt mode.')
    if authorized is not True:
        raise PermissionError('Confirm that you are authorized to use this voice profile.')
    if cancelled():
        raise InterruptedError('OpenVoice profile preparation cancelled.')
    name = text(name, 'local profile name', maximum=128).strip()
    if carriers is None:
        carriers = {_locale(language): carrier}
    elif carrier is not None or language is not None:
        raise ValueError('Choose one set of language carriers.')
    if type(carriers) is not dict or not 1 <= len(carriers) <= _MAX_LANGUAGES:
        raise ValueError(f'Choose one to {_MAX_LANGUAGES} explicit carrier languages.')
    if (embedding is None) == (recordings is None):
        raise ValueError('Choose either a KX-47 OpenVoice profile or same-speaker WAV references.')
    if embedding is not None:
        embedding = local_path(embedding)
        if embedding.suffix.casefold() != '.npz':
            raise ValueError('Choose an existing KX-47 OpenVoice NPZ profile.')
    toolkit = checked_directory(local_path(toolkit))
    destination = local_path(destination, must_exist=False)
    parent = checked_directory(destination.parent).stat()
    if destination.exists():
        raise FileExistsError('Choose a new folder for this voice profile and revision.')
    reviewed = {}
    for requested_language, carrier_id in carriers.items():
        if cancelled():
            raise InterruptedError('OpenVoice profile preparation cancelled.')
        locale = _locale(requested_language)
        if locale in reviewed:
            raise ValueError('Choose one carrier for each distinct language.')
        carrier_id = text(carrier_id, 'carrier voice ID', maximum=512)
        _, checksum = _carrier(registry, carrier_id, locale, cancelled)
        reviewed[locale] = {'voice': carrier_id, 'sha256': checksum}
    runtime = openvoice_transfer_identity(toolkit, cancelled=cancelled)
    with _retained_stage(prefix='.kx47-named-voice-', directory=destination.parent) as folder:
        pending = Path(folder) / 'profile'
        pending.mkdir()
        if embedding is None:
            encoder_runtime = {**runtime, 'weights': {_ENCODER: runtime['weights'][_ENCODER]}}
            result = create_voice_profile(toolkit, recordings, pending / _PROFILE, cancelled=cancelled,
                                          progress=progress, expected_runtime=encoder_runtime)
            checksum = result['sha256']
        else:
            _, checksum = _copy_input(embedding, pending / _PROFILE, maximum=MAX_PROFILE_BYTES, cancelled=cancelled)
            _check_profile(pending / _PROFILE)
        check_embedding(pending / _PROFILE, checksum, cancelled=cancelled)
        settings = dict(toolkit_root=str(toolkit), owner_authorized=True, runtime=runtime)
        if len(reviewed) == 1:
            locale, row = next(iter(reviewed.items()))
            settings.update(carrier_voice=row['voice'], carrier_sha256=row['sha256'], language=locale)
        else:
            settings['carriers'] = reviewed
        manifest = dict(schema_version=1, engine=ENGINE, model_id=name,
            revision=digest({'embedding': checksum, 'settings': settings}),
            license='Owner authorized local voice profile; runtime and carrier terms apply',
            license_accepted=True, trusted_weights=True, personal_noncommercial=True,
            files={_PROFILE: checksum}, settings=settings)
        manifest_sha = sha256(_json_bytes(manifest)).hexdigest()
        atomic_json(pending / 'manifest.json', manifest)
        # The encoder/copy and manifest write can take time. Do not publish a
        # profile whose reviewed carriers or shared runtime changed meanwhile.
        for locale, row in reviewed.items():
            if cancelled():
                raise InterruptedError('OpenVoice profile preparation cancelled.')
            _, actual = _carrier(registry, row['voice'], locale, cancelled)
            if actual != row['sha256']:
                raise EngineUnavailable('The carrier voice changed during profile preparation.')
        if openvoice_transfer_identity(toolkit, cancelled=cancelled) != runtime:
            raise EngineUnavailable('The OpenVoice runtime changed during profile preparation.')
        if digest_file(pending / _PROFILE, cancelled=cancelled, max_bytes=MAX_PROFILE_BYTES) != checksum:
            raise EngineUnavailable('The private OpenVoice embedding changed during profile preparation.')
        # Direct callers must receive the reviewed manifest too, not only
        # callers that subsequently register its intended SHA. Re-admit the
        # complete private stage after carrier/runtime review has settled.
        prepared = LocalModelManifest.load(pending / 'manifest.json', engine=ENGINE,
                                           expected_sha256=manifest_sha)
        prepared.verify(require_complete=True, require_unlinked=True,
                        max_asset_bytes=MAX_PROFILE_BYTES, cancelled=cancelled)
        stage_identity = _replacement_identity(checked_directory(pending).lstat())

        def publication_cancelled():
            # The shared publisher probes cancellation before admission and
            # again immediately before commit. User callbacks can change
            # files, including in-place changes invisible to directory stat.
            # Re-admit the bounded private manifest and embedding after each
            # such callback, without invoking it again inside verification.
            _stopped(cancelled)
            with without_progress_observers():
                # The callback may also replace a model or runtime component.
                # Hash before the final carrier and private-stage checks.
                if openvoice_transfer_identity(toolkit, cancelled=content_cancelled) != runtime:
                    raise EngineUnavailable('The OpenVoice runtime changed during profile preparation.')
                # A carrier can be removed or revised by that same callback.
                # Do not reenter it inside this final authority review.
                for locale, row in reviewed.items():
                    _, actual = _carrier(registry, row['voice'], locale, content_cancelled)
                    if actual != row['sha256']:
                        raise EngineUnavailable('The carrier voice changed during profile preparation.')
                prepared.verify(require_complete=True, require_unlinked=True,
                                max_asset_bytes=MAX_PROFILE_BYTES, cancelled=content_cancelled)
                _stopped(content_cancelled)
            return False

        publish_noreplace(pending, destination, cancelled=publication_cancelled,
                          expected_stage_identity=stage_identity,
                          expected_parent_identity=(parent.st_dev, parent.st_ino))
    path = destination / 'manifest.json'
    return (path, manifest_sha) if return_manifest_sha else path


class NamedOpenVoiceEngine:
    def __init__(self, store, profile, carriers):
        self.store, self.profile_id, self.carriers = store, profile.id, carriers
        self.id = 'local-' + profile.id
        self.voice_id = self.id + ':voice'

    def _selected(self, voice, cancelled):
        _stopped(cancelled)
        if voice != self.voice_id:
            raise ValueError('Choose the named voice in this registered OpenVoice profile.')
        reviewed = self.store.admit(self.profile_id, engine=ENGINE, cancelled=cancelled).manifest
        toolkit, carriers, embedding = profile_parameters(reviewed, cancelled=cancelled)
        return reviewed, toolkit, carriers, embedding

    def _verified_carrier(self, selected, language, cancelled):
        carrier, expected_sha = selected
        voice, actual_sha = _carrier(self.carriers, carrier, language, cancelled)
        if actual_sha != expected_sha:
            raise EngineUnavailable('The carrier voice changed. Prepare and review a new voice profile revision.')
        return voice

    def _verify_runtime(self, manifest, toolkit, cancelled):
        actual = openvoice_transfer_identity(toolkit, cancelled=cancelled)
        _stopped(cancelled)
        if actual != manifest.settings['runtime']:
            raise EngineUnavailable('The OpenVoice model changed. Prepare and review a new voice profile revision.')

    def _current_registration(self, manifest):
        """Check the current local authority without reopening large model weights."""
        try:
            profile = self.store.snapshot().profile(self.profile_id)
        except ValueError as exc:
            raise EngineUnavailable('The local voice registration changed during use.') from exc
        if (not profile.enabled or profile.engine != ENGINE
                or profile.manifest_sha256 != manifest.manifest_sha256):
            raise EngineUnavailable('The local voice registration changed during use.')
        return profile

    def _final_profile_authority(self, manifest, voice, *, cancelled=lambda: False):
        """Re-admit the bounded manifest/embedding after external observers settle."""
        self._current_registration(manifest)
        current, _, _, _ = self._selected(voice, cancelled)
        if current.manifest_sha256 != manifest.manifest_sha256:
            raise EngineUnavailable('The local voice registration changed during use.')
        profile = self._current_registration(manifest)
        _stopped(cancelled)
        return profile

    def voices(self, *, cancelled=_never_cancelled):
        from .media_conversion import _cancellation_queries
        _, content_cancelled = _cancellation_queries(cancelled, None)
        if cancelled is _never_cancelled:
            content_cancelled = cancelled
        manifest, toolkit, carriers, _ = self._selected(self.voice_id, cancelled)
        controls = set.intersection(*(set(self._verified_carrier(row, locale, cancelled).controls)
                                      for locale, row in carriers.items()))
        # The first review reports progress and remains cancellable. Do not
        # reenter synchronous progress observers between the runtime review
        # and final carrier/profile admission: they can invalidate a reviewed
        # model or carrier before we advertise its metadata. Keep Stop probes.
        # Legacy callbacks may mutate a reviewed asset even while polling Stop.
        # Preserve their initial cancellable review, then re-admit with only a
        # pure query. A direct Event.is_set needs just the single final pass.
        if content_cancelled is not cancelled:
            self._verify_runtime(manifest, toolkit, cancelled)
        with without_progress_observers():
            self._verify_runtime(manifest, toolkit, content_cancelled)
            controls = set.intersection(*(set(self._verified_carrier(row, locale, content_cancelled).controls)
                                          for locale, row in carriers.items()))
            profile = self._final_profile_authority(manifest, self.voice_id, cancelled=content_cancelled)
        return (Voice(self.voice_id, profile.name, tuple(carriers), self.id, controls=tuple(sorted(controls)),
                      license=manifest.license, revision=manifest.revision),)

    def cache_identity(self, voice, *, cancelled=_never_cancelled):
        from .media_conversion import _cancellation_queries
        _, content_cancelled = _cancellation_queries(cancelled, None)
        if cancelled is _never_cancelled:
            content_cancelled = cancelled
        manifest, toolkit, carriers, _ = self._selected(voice, cancelled)
        for locale, row in carriers.items():
            self._verified_carrier(row, locale, cancelled)
        # Cache admission has the same final authority boundary as voices().
        # An observer must not revise the model after its digest was reviewed.
        # Legacy callbacks may mutate a reviewed asset even while polling Stop.
        # Preserve their initial cancellable review, then re-admit with only a
        # pure query. A direct Event.is_set needs just the single final pass.
        if content_cancelled is not cancelled:
            self._verify_runtime(manifest, toolkit, cancelled)
        with without_progress_observers():
            self._verify_runtime(manifest, toolkit, content_cancelled)
            for locale, row in carriers.items():
                self._verified_carrier(row, locale, content_cancelled)
            self._final_profile_authority(manifest, voice, cancelled=content_cancelled)
        return {**manifest.cache_identity(), 'local_profile_id': self.profile_id,
                'adapter': 'kx47-registered-voice-8'}

    def synthesize(self, text, output, *, voice, language='en', cancelled=lambda: False, **settings):
        from .media_conversion import _cancellation_queries
        _, content_cancelled = _cancellation_queries(cancelled, None)
        _cancelled(cancelled)
        manifest, toolkit, carriers, embedding = self._selected(voice, cancelled)
        requested = _locale(language)
        root = requested.split('-')[0]
        if requested in carriers:
            selected_language = requested
        elif root in carriers:
            selected_language = root
        else:
            same_family = tuple(locale for locale in carriers if requested == root and locale.split('-')[0] == root)
            if len(same_family) != 1:
                raise EngineUnavailable('Choose an explicit language reviewed for this OpenVoice voice.')
            selected_language = same_family[0]
        carrier = self._verified_carrier(carriers[selected_language], selected_language, cancelled)
        volume = _number(settings.pop('volume', 1), 0, 1, 'Speech volume')
        self._verify_runtime(manifest, toolkit, cancelled)
        _cancelled(cancelled)
        output = _output(output)
        parent = checked_directory(output.parent).stat()
        with _retained_stage(prefix='.kx47-voice-', directory=output.parent) as folder:
            carrier_audio, ready = (Path(folder) / name for name in ('carrier.wav', 'voice.wav'))
            self.carriers.synthesize(text, carrier_audio, voice=carrier.id, language=selected_language,
                                     cancelled=cancelled, volume=1, **settings)
            transfer_receipt = transfer_voice_profile(toolkit, carrier_audio, embedding, ready, cancelled=cancelled,
                expected_runtime=manifest.settings['runtime'], expected_profile_sha256=dict(manifest.files)[_PROFILE])
            # Keep the admitted transfer and gain output under the same reader
            # fence used by OmniVoice until registration/runtime checks settle.
            with ExitStack() as guard:
                raw_stat = regular_file(ready)
                output_reader = guard.enter_context(verified_reader(ready, expected_identity=file_identity(raw_stat)))
                output_change_time = stream_change_time(output_reader)
                info = _wave_info(ready, cancelled=cancelled)
                if info['channels'] != 1:
                    raise ValueError('Unexpected OpenVoice output geometry.')
                output_identity = _replacement_identity(raw_stat)
                # Bind the named adapter's first admission to the exact PCM
                # already reviewed and published by the direct transfer.
                raw_digest = sha256_file(ready, cancelled=lambda: _cancelled(cancelled),
                                         expected_identity=output_identity[:5])
                if not isinstance(transfer_receipt, dict) or raw_digest != transfer_receipt.get('sha256'):
                    raise ValueError('OpenVoice transfer output differs from its reviewed digest.')
                if volume < 1:
                    adjusted = ready.with_name('gain.wav')
                    _apply_pcm16_gain(ready, adjusted, volume, cancelled)
                    adjusted_stat = regular_file(adjusted)
                    output_reader = guard.enter_context(verified_reader(adjusted, expected_identity=file_identity(adjusted_stat)))
                    output_change_time = stream_change_time(output_reader)
                    if _wave_info(adjusted, cancelled=cancelled) != info:
                        raise ValueError('OpenVoice gain changed output geometry.')
                    ready = adjusted
                    output_identity = _replacement_identity(adjusted_stat)
                output_digest = sha256_file(ready, cancelled=lambda: _cancelled(cancelled),
                                            expected_identity=output_identity[:5])
                current, _, _, _ = self._selected(voice, cancelled)
                if current.manifest_sha256 != manifest.manifest_sha256:
                    raise EngineUnavailable('The local voice registration changed during synthesis.')
                self._verified_carrier(carriers[selected_language], selected_language, cancelled)
                if openvoice_transfer_identity(toolkit, cancelled=cancelled) != manifest.settings['runtime']:
                    raise EngineUnavailable('The OpenVoice model changed during synthesis.')
            # Windows publication requires the readers closed for writable flush.
            # Bind bytes as well as native ChangeTime across that interval.
            _cancelled(cancelled)
            if not os.path.samestat(parent, checked_directory(output.parent).stat()):
                raise ValueError('The selected voice output directory changed during synthesis.')
            def publication_cancelled():
                # Stop callbacks can also disable or replace the registered
                # voice after the last full runtime review. Recheck the
                # registration after each callback, including at commit.
                _cancelled(cancelled)
                with without_progress_observers():
                    # Check the model identity after the external callback and
                    # before the final carrier and registration checks.
                    self._verify_runtime(manifest, toolkit, content_cancelled)
                    # Re-admit the selected carrier after the external callback,
                    # then check the named registration after carrier review.
                    self._verified_carrier(carriers[selected_language], selected_language, content_cancelled)
                    if _replacement_identity(regular_file(ready)) != output_identity:
                        raise ValueError('Publication stage changed before admission.')
                    with verified_reader(ready, expected_identity=output_identity[:5]) as stream:
                        if stream_change_time(stream) != output_change_time:
                            raise ValueError('OpenVoice output changed after validation.')
                        if sha256_file(ready, expected_identity=output_identity[:5],
                                       cancelled=content_cancelled) != output_digest:
                            raise ValueError('OpenVoice output digest changed after validation.')
                    self._final_profile_authority(manifest, voice, cancelled=content_cancelled)
                    _stopped(content_cancelled)
                return False

            publish_noreplace(ready, output, cancelled=publication_cancelled,
                              expected_stage_identity=output_identity,
                              expected_parent_identity=(parent.st_dev, parent.st_ino))
        return output
