"""Generate an equivalent synthetic old-library fixture with the old runtime.

Run against the original wheel from product run 49192216388 (application
9a237c43a2d30731df4d60496290525a967b627d), not the proposed fixes.
UUIDs and timestamps are new; this does not recreate the original archive hash.
"""
from hashlib import sha256
from pathlib import Path
from tempfile import mkdtemp
import json
import os
import shutil

from carr_library.application import LibraryApp
from carr_library.audio.book_audio import BookAudioService
from carr_library.audio.book_batch import BookBatchService, select_books
from carr_library.audio.book_plan import SplitOptions, capture_plan
from carr_library.audio.models import Effect, Role
from fixtures_book import ToneEngine


def main():
    root = Path(__file__).resolve().parent / 'retained-old'
    root.mkdir(exist_ok=False)
    ffmpeg = Path(os.environ.get('CARR_FFMPEG') or shutil.which('ffmpeg') or '/missing-ffmpeg')
    if not ffmpeg.is_file():
        raise RuntimeError('The selected local FFmpeg runtime is required.')
    app = LibraryApp(root / 'library')
    workspace = app.create_workspace('Books')
    first = app.add_text(workspace, 'Книжка ü', '[music ../secret]\nFirst. Second!\n\nОстанній абзац.',
                         authors=('Автор',), language='uk')
    app.add_text(workspace, 'Second', 'Second book.', authors=('Other',), language='en')
    plan = capture_plan(app, workspace, first['edition'], options=SplitOptions(),
                        role=Role('Narrator', voice='fixture:uk', language='uk', pan=-.2, rate=1,
                                  effects=(Effect('highpass', (('frequency', 100),)),)), sample_rate=8000)
    engine = ToneEngine()
    books = BookAudioService(app, workspace, engine=engine, ffmpeg=ffmpeg)
    batches = BookBatchService(books)
    batch = select_books((plan,))
    output = root / 'confirmed-exports'
    output.mkdir()
    reviewed = batches.review(batch, (output,), plans=(plan,))
    ready = batches.prepare(batch, (output,), plans=(plan,), approval=reviewed.fingerprint)
    prior, = books.run(plan.id, output, approval=ready.books[0].fingerprint)
    assert prior['status'] == 'complete' and engine.calls
    old_export = Path(prior['destination'])
    # Model an already abandoned scratch stage in the synthetic old fixture.
    # Do not mutate the accepted external export or its managed PCM.
    retry = root / 'retry-reviewed-export'
    retry.mkdir()
    stage = Path(mkdtemp(prefix='.book-export-', dir=retry))
    shutil.copyfile(old_export / 'chapter-000001.wav', stage / 'chapter-000001.wav')
    books.close()
    inventory = {p.relative_to(root).as_posix(): sha256(p.read_bytes()).hexdigest()
                 for p in sorted(root.rglob('*')) if p.is_file()}
    print(json.dumps({'files': len(inventory), 'inventory_sha256': sha256(json.dumps(inventory, sort_keys=True).encode()).hexdigest(),
                      'plan_id': plan.id, 'master_sha256': sha256((old_export/'master.wav').read_bytes()).hexdigest()}, sort_keys=True))


if __name__ == '__main__':
    main()
