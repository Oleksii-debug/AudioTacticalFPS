"""Immutable single/multi-page evidence persistence; caller owns the transaction."""
from dataclasses import asdict
import json

from ..citations.anchors import Anchor, Identity, Locator, Metadata, digest, resolve_span
from .topic_tree import TopicTree, _bounded_text, _id
from .anchored_export import SavedEvidence
from .span_snapshot import (MAX_PAYLOAD, decode_evidence_snapshot, restore_anchors,
                            restore_evidence_snapshot,
                            seal_referenced_span, seal_span)


def _encode(anchor):
    return json.dumps(asdict(anchor), ensure_ascii=False, sort_keys=True, separators=(',', ':'))


def _decode(payload):
    data = json.loads(payload)
    data['identity'] = Identity(**data['identity'])
    data['locator'] = Locator.from_persisted(**data['locator'])
    data['metadata'] = Metadata(**data['metadata'])
    return Anchor(**data)


# Reject damaged oversized rows in SQLite before copying their fields into
# Python. SQLite length(TEXT) counts characters and stops at NUL.
_READABLE = (
    "typeof(payload)='text' AND length(CAST(payload AS BLOB)) BETWEEN 1 AND "
    + str(MAX_PAYLOAD) +
    " AND typeof(checksum)='text' AND length(CAST(checksum AS BLOB))=64"
    " AND typeof(note)='text' AND length(CAST(note AS BLOB))<=400000"
)
_READ_COLUMNS = ','.join(
    f'CASE WHEN {_READABLE} THEN {column} END'
    for column in ('payload', 'checksum', 'note')
)


def _checked_fields(payload, checksum, note):
    if payload is None or checksum is None or note is None:
        raise ValueError('invalid evidence snapshot size')
    return payload, checksum, _note(note)


def _note(value):
    if not isinstance(value, str) or len(value) > 100000 or '\x00' in value:
        raise ValueError('invalid note')
    return value


class SavedEvidenceStore:
    """Authorized workspace, caller-owned transaction and trusted attestors.

    Metadata attestation must independently authorize the historical snapshot.
    The payload checksum detects corruption, not adversarial database rewriting.
    """
    def __init__(self, db, workspace, load_page, attest_metadata):
        self.tree = TopicTree(db, workspace)
        self.db = db
        self.workspace = workspace
        if not callable(load_page) or not callable(attest_metadata):
            raise ValueError('trusted source and metadata readers required')
        self.load_page = load_page
        self.attest_metadata = attest_metadata

    def _verify(self, anchor):
        if not isinstance(anchor, Anchor) or anchor.identity.workspace != self.workspace:
            raise ValueError('cross-workspace evidence')
        if self.attest_metadata(anchor.identity, anchor.metadata) is not True:
            raise ValueError('unattested metadata')
        resolve_span((anchor,), self.load_page)

    def _reference_membership(self, topic, evidence, reference, *, check=lambda: None):
        """Authenticate the entire selected snapshot, including its own sources."""
        if reference.topic != topic or reference.evidence == evidence:
            return False
        # Visibility is the caller's authority, as for get_saved itself. An
        # explicitly opened archived notebook must retain its historical links.
        if not self.db.execute('SELECT 1 FROM research_topic WHERE workspace=? AND id=?',
                               (self.workspace, reference.topic)).fetchone():
            return False

        def guarded(reader):
            def read(*args):
                check()
                result = reader(*args)
                check()
                return result
            return read

        def key(ref):
            return ref.topic, ref.evidence, ref.checksum

        verified, active = {}, set()

        def admitted(parent, ref):
            primary = verified.get(key(ref))
            return (ref.topic == topic and ref.evidence != parent
                    and primary is not None
                    and all(anchor in primary for anchor in ref.anchors))

        # A saved answer can itself be selected as an original quotation.
        # Its primary anchor alone cannot authorize a broken secondary source.
        # Walk dependencies before their parent, without recursive calls or
        # repeated expansion of a shared dependency in this verification.
        pending = [(evidence, reference, None)]
        load_page, attest_metadata = guarded(self.load_page), guarded(self.attest_metadata)
        while pending:
            check()
            parent, ref, snapshot = pending.pop()
            if ref.topic != topic or ref.evidence == parent:
                return False
            identity = key(ref)
            if snapshot is not None:
                payload, checksum, primary = snapshot
                restore_anchors(self.workspace, payload, checksum, load_page, attest_metadata,
                    attest_reference=lambda child: admitted(ref.evidence, child))
                verified[identity] = primary
                active.remove(identity)
                continue
            if identity in verified:
                if not admitted(parent, ref):
                    return False
                continue
            if identity in active:
                return False
            row = self.db.execute('SELECT ' + _READ_COLUMNS + ' FROM research_evidence '
                'WHERE workspace=? AND topic=? AND id=?',
                (self.workspace, ref.topic, ref.evidence)).fetchone()
            check()
            if row is None:
                return False
            payload, checksum, _ = _checked_fields(*row)
            if checksum != ref.checksum:
                return False
            primary, references = decode_evidence_snapshot(payload, checksum)
            if not all(anchor in primary for anchor in ref.anchors):
                return False
            active.add(identity)
            pending.append((parent, ref, (payload, checksum, primary)))
            pending.extend((ref.evidence, child, None) for child in reversed(references))
        check()
        return True

    def save(self, topic, evidence, anchor, note='', *, references=()):
        """Save an Anchor or an ordered contiguous span using the versioned codec."""
        self.tree._visible(topic)
        _id(evidence)
        _note(note)
        anchors = (anchor,) if isinstance(anchor, Anchor) else anchor
        try:
            payload, checksum = seal_referenced_span(self.workspace, anchors, references,
                self.load_page, self.attest_metadata,
                lambda ref: self._reference_membership(topic, evidence, ref))
        except TypeError as exc:
            raise ValueError('invalid evidence span') from exc
        self.db.execute('INSERT INTO research_evidence(workspace,topic,id,payload,checksum,note) VALUES(?,?,?,?,?,?)',
                        (self.workspace, topic, evidence, payload, checksum, note))

    def edit_note(self, topic, evidence, note):
        self.tree._visible(topic)
        _id(evidence)
        if self.db.execute('UPDATE research_evidence SET note=? WHERE workspace=? AND topic=? AND id=?',
                           (_note(note), self.workspace, topic, evidence)).rowcount != 1:
            raise ValueError('unknown evidence')

    def list_saved(self, topic, *, cancelled=lambda: False):
        return tuple(self.iter_saved(topic, cancelled=cancelled))

    def get_saved(self, topic, evidence, *, cancelled=lambda: False):
        """Authenticate one exact record without loading unrelated topic evidence.

        Archive visibility belongs to the caller, as with ``list_saved``. The
        caller must hold one authorized, consistent transaction throughout.
        """
        if not callable(cancelled):
            raise ValueError('cancellation callback required')

        def check():
            if cancelled():
                raise TimeoutError('saved evidence loading cancelled or timed out')

        def guarded(reader):
            def read(*args):
                check()
                result = reader(*args)
                check()
                return result
            return read

        check()
        self.tree._ready()
        _id(topic)
        _id(evidence)
        scope = (self.workspace, topic, evidence)
        row = self.db.execute('SELECT ' + _READ_COLUMNS + ' FROM research_evidence '
            'WHERE workspace=? AND topic=? AND id=?', scope).fetchone()
        check()
        if row is None:
            raise ValueError('unknown evidence in this topic')
        payload, checksum, note = _checked_fields(*row)
        anchors, references = restore_evidence_snapshot(
            self.workspace, payload, checksum, guarded(self.load_page),
            guarded(self.attest_metadata),
            attest_reference=guarded(lambda ref: self._reference_membership(topic, evidence, ref, check=check)))
        check()
        return SavedEvidence(topic, evidence, anchors[0], _note(note),
                             anchors if len(anchors) > 1 else (), checksum, references)

    def iter_saved(self, topic, *, cancelled=lambda: False):
        """Verify records lazily, checking cancellation around each source read.

        Each yielded record is fully authenticated, including every page of a
        span. A caller returning a complete topic must exhaust this iterator;
        stopping early does not attest the remaining evidence. Cancellation is
        cooperative and cannot interrupt an already running native source read.
        """
        if not callable(cancelled):
            raise ValueError('cancellation callback required')

        def check():
            if cancelled():
                raise TimeoutError('saved evidence loading cancelled or timed out')

        def load_page(*args):
            check()
            result = self.load_page(*args)
            check()
            return result

        def attest_metadata(*args):
            check()
            result = self.attest_metadata(*args)
            check()
            return result

        check()
        self.tree._ready()
        _id(topic)
        if not self.db.execute('SELECT 1 FROM research_topic WHERE workspace=? AND id=?',
                               (self.workspace, topic)).fetchone():
            raise ValueError('unknown topic')
        cursor = self.db.execute(
                'SELECT ' + _bounded_text('id', 256) + ',' + _READ_COLUMNS +
                ' FROM research_evidence WHERE workspace=? AND topic=? ORDER BY id',
                (self.workspace, topic))
        primary = None
        try:
            for evidence, payload, checksum, note in cursor:
                check()
                evidence = _id(evidence)
                payload, checksum, note = _checked_fields(payload, checksum, note)
                anchors, references = restore_evidence_snapshot(
                    self.workspace, payload, checksum, load_page, attest_metadata,
                    attest_reference=lambda ref: self._reference_membership(topic, evidence, ref, check=check))
                check()
                yield SavedEvidence(topic, _id(evidence), anchors[0], _note(note),
                                    anchors if len(anchors) > 1 else (), checksum, references)
            check()
        except GeneratorExit:
            # Explicit early closure is not a read failure. A failed cursor
            # close must still be reported to the consumer.
            raise
        except BaseException as exc:
            primary = exc
            raise
        finally:
            try:
                cursor.close()
            except BaseException as cleanup:
                if primary is None:
                    raise
                primary.add_note('Additional saved evidence cursor cleanup failure: ' + type(cleanup).__name__)
        # A stop requested during successful cleanup must not acknowledge a
        # completed list. Explicit generator.close() does not reach this check.
        check()
