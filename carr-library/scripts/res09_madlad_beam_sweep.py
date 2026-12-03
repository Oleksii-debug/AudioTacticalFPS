"""Offline diagnostic: vary only MADLAD beam width on frozen failed/control inputs.

This is not a provider, production parameter change, or linguistic acceptance.
The existing diagnostic owns tokenization, segmentation, EOS and output limits.
"""
import argparse
import hashlib
import json
from pathlib import Path
from time import monotonic
from zipfile import ZipFile

ARCHIVE_SHA256 = 'ea96d3c0febc1fa9c2b3482512f31f2861ed02e88355aba2a41ef97fb832d815'
BEAMS = (2, 1, 4, 8)
# Q023 is excluded: the product already protects this identifier before inference.
CASES = {'en-uk': ('Q002', 'Q027', 'Q032', 'Q003', 'Q018'),
         'uk-en': ('Q001', 'Q011', 'Q012', 'Q018', 'Q002', 'Q003')}


def digest(value):
    return hashlib.sha256(value.encode('utf-8')).hexdigest()


def archive_digest(path):
    with Path(path).open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def frozen_cases(archive):
    if archive_digest(archive) != ARCHIVE_SHA256:
        raise ValueError('Unexpected historical evidence archive')
    cases = []
    with ZipFile(archive) as z:
        for direction, ids in CASES.items():
            name = 'probe/quality-review-' + direction + '.json'
            if z.namelist().count(name) != 1:
                raise ValueError('Missing or duplicated evidence member')
            review = json.loads(z.read(name))
            if review['direction'] != direction:
                raise ValueError('Evidence direction mismatch')
            rows = review['cases']
            for case_id in ids:
                found = [row for row in rows if row['id'] == case_id]
                if len(found) != 1:
                    raise ValueError('Missing or duplicated case')
                row = found[0]
                if digest(row['source']) != row['source_sha256']:
                    raise ValueError('Evidence text hash mismatch')
                # Q032 uses separate source paragraphs in the production probe.
                parts = row['source'].split('\n\n') if case_id == 'Q032' else [row['source']]
                for i, part in enumerate(parts, 1):
                    cases.append(dict(id=direction + '/' + case_id + '/' + str(i),
                                      source=direction[:2], target=direction[3:], text=part))
        name = 'probe/en-uk/structured-translation.json'
        if z.namelist().count(name) != 1:
            raise ValueError('Missing or duplicated structured evidence member')
        document = json.loads(z.read(name))
        sections = [section['text'] for doc in document['documents'] for section in doc['sections']]
        quoted = '"The castle has a lock," she said. The term is resonance. The door was not locked.'
        term = 'The sample contains 17 observations. Kyiv is named in the source; the technical term resonance must remain consistent.'
        if sections.count(quoted) != 1 or not any(len(s) > 4000 and s.startswith(term + ' ') for s in sections):
            raise ValueError('Expected historical long/quoted fixture missing')
        # The quoted input is exact. The short long-document extract is a
        # diagnostic context probe, not the original 4498-character wire request.
        cases.extend([dict(id='en-uk/quote', source='en', target='uk', text=quoted),
                      dict(id='en-uk/long-extract', source='en', target='uk', text=term)])
    return cases


class BeamOverride:
    def __init__(self, translator, beam):
        if beam not in BEAMS:
            raise ValueError('Unsupported diagnostic beam')
        self.translator, self.beam = translator, beam

    def translate_batch(self, *args, **kwargs):
        if kwargs.get('beam_size') != 2:
            raise ValueError('Baseline diagnostic beam contract changed')
        return self.translator.translate_batch(*args, **dict(kwargs, beam_size=self.beam))


def sweep(cases, sp, translator, infer):
    rows = []
    for case in cases:
        for beam in BEAMS:
            start = monotonic()
            row = dict(case, source_sha256=digest(case['text']), beam=beam)
            try:
                output, n_in, n_out = infer(sp, BeamOverride(translator, beam), case['text'],
                                              case['source'], case['target'])
                row.update(status='EXECUTED', output=output, output_sha256=digest(output),
                           input_tokens=n_in, output_tokens=n_out)
            except (ValueError, RuntimeError, UnicodeError) as exc:
                row.update(status='REJECTED', error_type=type(exc).__name__)
            row['seconds'] = round(monotonic() - start, 3)
            rows.append(row)
    return rows


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--archive', type=Path, required=True)
    parser.add_argument('--model', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args(argv)
    if args.output.exists():
        raise FileExistsError(args.output)
    cases = frozen_cases(args.archive)
    import ctranslate2
    import sentencepiece
    from res09_madlad_diagnostic import infer
    sp = sentencepiece.SentencePieceProcessor(model_file=str(args.model / 'spiece.model'))
    translator = ctranslate2.Translator(str(args.model), device='cpu', compute_type='int8',
                                       intra_threads=4, inter_threads=1)
    rows = sweep(cases, sp, translator, infer)
    report = dict(schema='res09-madlad-beam-sweep/1', archive_sha256=ARCHIVE_SHA256,
                  beams=BEAMS, cases=len(cases), linguistic_review='NOT_RUN',
                  production_parameter_changed=False, rows=rows)
    with args.output.open('x', encoding='utf-8') as out:
        json.dump(report, out, ensure_ascii=False, indent=2, allow_nan=False)
        out.write('\n')
    return int(any(row['beam'] == 2 and row['status'] != 'EXECUTED' for row in rows))


if __name__ == '__main__':
    raise SystemExit(main())
