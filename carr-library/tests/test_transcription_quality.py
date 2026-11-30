from carr_library.transcription_quality import review_recognized_words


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
