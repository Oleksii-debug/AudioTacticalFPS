from carr_library.transcription_quality import review_recognized_text, review_recognized_words


def test_comparison_ignores_ukrainian_stress_and_preserves_slovak_diacritics():
    assert review_recognized_words("П’ять слів в Украї́ні!", "п'ять слів в Україні.")['matches']
    report = review_recognized_words('Slovenská knižnica.', 'Slovenska knižnica.')
    assert not report['matches']
    assert report['differences'] == (dict(kind='replace', expected_position=1,
                                        expected='Slovenská', recognized='Slovenska'),)


def test_omitted_and_inserted_words_are_visible_and_empty_audio_can_be_reviewed():
    report = review_recognized_words('We checked each word carefully.', 'We checked word very carefully.')
    assert report['differences'] == (
        dict(kind='delete', expected_position=3, expected='each', recognized=''),
        dict(kind='insert', expected_position=5, expected='', recognized='very'),
    )
    empty = review_recognized_words('One word.', '')
    assert empty['reference_words'] == 2 and empty['recognized_words'] == 0
    assert empty['differences'][0]['kind'] == 'delete'


import pytest
from itertools import product


@pytest.mark.parametrize('expected,recognized,counts', [
    ('Привіт world', 'привіт WORLD!', (0, 0, 0)),
    ('one two three', 'one four three', (1, 0, 0)),
    ('one two three', 'one three', (0, 1, 0)),
    ('one three', 'one two three', (0, 0, 1)),
    ('one two', '', (0, 2, 0)),
    ('one', 'one two three', (0, 0, 2)),
    ('a b c', 'b c a', (0, 1, 1)),
    ('a b', 'b a', (2, 0, 0)),
    ('П’ять слів в Украї́ні!', "п'ять слів в Україні.", (0, 0, 0)),
    ('Slovenská knižnica', 'Slovenska knižnica', (1, 0, 0)),
    ('a b a b', 'b a b a', (0, 1, 1)),
])
def test_minimum_word_error_counts(expected, recognized, counts):
    report = review_recognized_words(expected, recognized)
    assert (report['substitutions'], report['deletions'], report['insertions']) == counts
    assert report['word_errors'] == sum(counts)
    assert report['word_error_rate'] == sum(counts) / report['reference_words']
    assert report['recognized_words'] == report['reference_words'] - counts[1] + counts[2]


def test_word_error_rate_matches_independent_full_matrix():
    sequences = [tuple(words) for n in range(5) for words in product('ab', repeat=n)]
    for reference in sequences[1:]:
        for transcript in sequences:
            matrix = [list(range(len(transcript) + 1))]
            for i, word in enumerate(reference, 1):
                row = [i]
                for j, other in enumerate(transcript, 1):
                    row.append(min(matrix[-1][j] + 1, row[-1] + 1,
                                   matrix[-1][j - 1] + (word != other)))
                matrix.append(row)
            report = review_recognized_words(' '.join(reference), ' '.join(transcript))
            assert report['word_errors'] == matrix[-1][-1]
            assert report['recognized_words'] == (report['reference_words']
                - report['deletions'] + report['insertions'])


@pytest.mark.parametrize('expected,recognized', [('', 'word'), ('!!!', ''),
    ('word ' * 2001, 'word'), ('word', 'word ' * 2001), ('a' * 24001, 'a')])
def test_word_error_rate_retains_input_guards(expected, recognized):
    with pytest.raises(ValueError):
        review_recognized_words(expected, recognized)


@pytest.mark.parametrize('expected,recognized,reference_count,position,missing', [
    ('今日は晴れです。', '今日 は晴れす', 7, 6, 'で'),
    ('今天很好。', '今天好', 4, 3, '很'),
    ('A1 ภาษาไทย', 'a1 ภาษาไย', 9, 8, 'ท'),
    ('㐀𠀀。', '㐀', 2, 2, '𠀀'),
])
def test_unsegmented_text_reports_exact_character_omissions(expected, recognized, reference_count, position, missing):
    report = review_recognized_text(expected, recognized)
    assert report['reference_characters'] == reference_count
    assert report['character_error_rate'] == 1 / reference_count
    assert report['deletions'] == 1 and not report['matches']
    assert report['differences'] == ({'kind': 'delete', 'expected_position': position,
                                      'expected': missing, 'recognized': ''},)


def test_character_review_preserves_attached_marks_and_ignores_editorial_boundaries():
    assert review_recognized_text('か\u3099 です。', 'がです')['matches']
    report = review_recognized_text('ก่า', 'กา')
    assert report['substitutions'] == 1
    assert report['differences'][0]['expected'] == 'ก่'
    assert review_recognized_text('甲 。\u0301乙', '甲乙')['matches']


def test_character_review_remains_bounded_and_word_review_is_unchanged():
    expected, recognized = 'Украї́на now.', 'Україна then.'
    assert review_recognized_text(expected, recognized) == review_recognized_words(expected, recognized)
    with pytest.raises(ValueError, match='2,000 characters'):
        review_recognized_text('京' * 2001, '京')
    with pytest.raises(InterruptedError):
        review_recognized_text('ไทย', 'ทัย', cancelled=lambda: True)


from carr_library import transcription_quality as q

@pytest.mark.parametrize('expected,recognized,counts,denominator', [
    ('Привіт world', 'привіт WORLD!', (0,0,0), 11),
    ('Привіт world', 'Привіт word', (0,1,0), 11),
    ('cat', 'cut', (1,0,0), 3),
    ('cat', 'cart', (0,0,1), 3),
    ('Привіт', '', (0,6,0), 6),
    ('П’ять слів в Украї́ні!', "п'ять слів в Україні.", (0,0,0), 16),
    ('Slovenská', 'Slovenska', (1,0,0), 9),
    ('か\u3099 です。', 'がです', (0,0,0), 3),
    ('ก่า', 'กา', (1,0,0), 2),
])
def test_explicit_character_metric(expected, recognized, counts, denominator):
    report = q.review_recognized_characters(expected, recognized)
    assert report['reference_characters'] == denominator
    assert (report['substitutions'], report['deletions'], report['insertions']) == counts
    assert report['character_errors'] == sum(counts)
    assert report['character_error_rate'] == sum(counts)/denominator
    assert report['recognized_characters'] == denominator - counts[1] + counts[2]
    assert report['matches'] == (sum(counts) == 0)

@pytest.mark.parametrize('recognized,count',[('',0),('!!!',0),('Hello',5),('Привіт world!',11)])
def test_known_silence(recognized,count):
    result=q.review_recognized_characters('',recognized,allow_empty_reference=True)
    assert result['reference_characters']==0
    assert result['character_error_rate'] is None
    assert result['character_errors']==result['insertions']==count
    assert result['deletions']==result['substitutions']==0
    assert result['matches']==(count==0)

@pytest.mark.parametrize('expected,flag',[('',False),('!!!',True),(' ',True),('',1),('\u0301',True)])
def test_empty_or_invalid_reference(expected,flag):
    with pytest.raises(ValueError):
        q.review_recognized_characters(expected,'hello',allow_empty_reference=flag)

@pytest.mark.parametrize('expected,recognized',[('a'*2001,'a'),('a','a'*2001),('a'*24001,'a'),('\ud800','a'),('a',None)])
def test_bounds(expected,recognized):
    with pytest.raises(ValueError): q.review_recognized_characters(expected,recognized)

@pytest.mark.parametrize('stop',[1,2,3,4,5,6,7,8,9,10])
def test_cancellation(stop):
    calls=[]
    def cancelled():
        calls.append(1)
        return len(calls)>=stop
    with pytest.raises(InterruptedError):
        q.review_recognized_characters('abcdefghi','axcyefghi',cancelled=cancelled)
    assert len(calls)==stop

def test_independent_minimum_distance_oracle():
    sequences=[''.join(s) for n in range(5) for s in product('ab',repeat=n)]
    for first in sequences:
        for second in sequences:
            matrix=[list(range(len(second)+1))]
            for i,a in enumerate(first,1):
                row=[i]
                for j,b in enumerate(second,1):
                    row.append(min(row[-1]+1,matrix[-1][j]+1,matrix[-1][j-1]+(a!=b)))
                matrix.append(row)
            result=q.review_recognized_characters(first,second,allow_empty_reference=True)
            assert result['character_errors']==matrix[-1][-1]
            assert result['character_errors']==sum(result[k] for k in ('substitutions','deletions','insertions'))
            assert len(second)==len(first)-result['deletions']+result['insertions']

def test_automatic_dispatch_unchanged():
    assert q.review_recognized_text('Привіт world','Привіт word') == q.review_recognized_words('Привіт world','Привіт word')
    assert q.review_recognized_text('今日は晴れです。','今日は晴れす') == q.review_recognized_characters('今日は晴れです。','今日は晴れす')


@pytest.mark.parametrize('expected', ['Привіт world', '日本語の文章'])
@pytest.mark.parametrize('phase', ['reference', 'recognized'])
def test_automatic_metric_stops_between_normalization_and_script_selection(
        monkeypatch, expected, phase):
    from carr_library import transcription_quality as quality

    normalized = quality._normalized
    pattern = quality._UNSEGMENTED_SCRIPT
    calls, classifications = [], []
    stopped = False
    recognized = '\ud800' if phase == 'reference' else expected

    def normalize(value):
        nonlocal stopped
        calls.append(value)
        result = normalized(value)
        if len(calls) == (1 if phase == 'reference' else 2):
            stopped = True
        return result

    class ScriptBoundary:
        def fullmatch(self, value):
            classifications.append(value)
            return pattern.fullmatch(value)

    with monkeypatch.context() as scoped:
        scoped.setattr(quality, '_normalized', normalize)
        scoped.setattr(quality, '_UNSEGMENTED_SCRIPT', ScriptBoundary())
        with pytest.raises(InterruptedError):
            review_recognized_text(expected, recognized, cancelled=lambda: stopped)
        assert calls == ([expected] if phase == 'reference' else [expected, recognized])
        assert classifications == []

    assert review_recognized_text(expected, expected)['matches']
    with pytest.raises(ValueError):
        review_recognized_text(expected, '\ud800')


@pytest.mark.parametrize('expected,recognized,key,count', [
    ('Привіт world', 'Привіт', 'word_errors', 1),
    ('日本語の文章', '日本の文章', 'character_errors', 1),
])
def test_automatic_metric_preserves_word_and_character_counts(expected, recognized, key, count):
    assert review_recognized_text(expected, recognized)[key] == count


@pytest.mark.parametrize('phase', ['reference', 'recognized'])
def test_word_tokenization_stops_after_normalization_before_limit(monkeypatch, phase):
    oversized = 'a ' * 2001
    first, second = (oversized, 'a') if phase == 'reference' else ('a', oversized)
    normalize = q._normalized
    stopped = False
    def observed(value):
        nonlocal stopped
        result = normalize(value)
        if value == oversized:
            stopped = True
        return result
    with monkeypatch.context() as scoped:
        scoped.setattr(q, '_normalized', observed)
        with pytest.raises(InterruptedError):
            q.review_recognized_words(first, second, cancelled=lambda: stopped)
    with pytest.raises(ValueError, match='2,000 words'):
        q.review_recognized_words(first, second)
    assert q.review_recognized_words('a', 'a')['matches']


def test_word_tokenization_stops_inside_one_long_word(monkeypatch):
    original = q._LETTER
    seen = []
    class ObservedLetter:
        def match(self, text, pos):
            seen.append(pos)
            return original.match(text, pos)
    with monkeypatch.context() as scoped:
        scoped.setattr(q, '_LETTER', ObservedLetter())
        with pytest.raises(InterruptedError):
            q.review_recognized_words('a' * 4096, 'a', cancelled=lambda: len(seen) >= 16)
    assert 16 <= len(seen) <= 272
    assert q.review_recognized_words('a' * 4096, 'a' * 4096)['matches']


def test_word_tokenization_stop_at_limit_precedes_budget_error(monkeypatch):
    original = q._NUMBER
    stopped = False
    class ObservedNumber:
        def match(self, text, pos):
            nonlocal stopped
            if pos == 4000:
                stopped = True
            return original.match(text, pos)
    with monkeypatch.context() as scoped:
        scoped.setattr(q, '_NUMBER', ObservedNumber())
        with pytest.raises(InterruptedError):
            q.review_recognized_words('a ' * 2001, 'a', cancelled=lambda: stopped)
    with pytest.raises(ValueError, match='2,000 words'):
        q.review_recognized_words('a ' * 2001, 'a')
    assert q.review_recognized_words('a b', 'a c')['word_errors'] == 1


def test_character_tokenization_stop_at_limit_precedes_budget_error(monkeypatch):
    original = q.unicodedata.category
    stopped = False
    def observed(char):
        nonlocal stopped
        if char == 'Z':
            stopped = True
        return original(char)
    with monkeypatch.context() as scoped:
        scoped.setattr(q.unicodedata, 'category', observed)
        with pytest.raises(InterruptedError):
            q.review_recognized_characters('a' * 2000 + 'Z', 'a', cancelled=lambda: stopped)
    with pytest.raises(ValueError, match='2,000 characters'):
        q.review_recognized_characters('a' * 2000 + 'Z', 'a')
    assert q.review_recognized_characters('abc', 'axc')['character_errors'] == 1


def test_character_tokenization_stops_inside_attached_marks(monkeypatch):
    original = q.unicodedata.category
    seen = []
    def observed(char):
        seen.append(char)
        return original(char)
    text = 'a' + '\u0334' * 4096
    with monkeypatch.context() as scoped:
        scoped.setattr(q.unicodedata, 'category', observed)
        with pytest.raises(InterruptedError):
            q.review_recognized_characters(text, 'a', cancelled=lambda: len(seen) >= 16)
    assert 16 <= len(seen) <= 272
    assert q.review_recognized_characters(text, text)['matches']
