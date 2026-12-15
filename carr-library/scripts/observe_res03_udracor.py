"""Independent Ukrainian dramatic-label diagnostic; NOT literary inference or acceptance.
TEI is projected to colon-labelled plain text, with every stage direction retained.
No label repair, speaker inference, model execution or threshold changes.
"""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import xml.etree.ElementTree as ET

DATA = '2f67579dbf57dbcc0c9b6c201026dfc3a54323d4'
WORKS = (
    ('franko-sud-sviatoho-nykolaia.xml', '9babb3f8fb3200cb0bb6aba95b4b1f1e02deece8'),
    ('dmytrenko-kum-miroshnyk-abo-satana-u-bochtsi.xml', '9b6e648569fc784d069b9be23dc81ee49163afc6'),
    ('franko-budka-ch-27.xml', '67f3319f4dfc1e8908e71d1ad2fa5a22a733eefa'),
)
PARSER = 'carr-library/src/carr_library/audio/dialogue_suggestions.py'
NS = '{http://www.tei-c.org/ns/1.0}'
ROW_LIMIT = 40


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def digest(text):
    return hashlib.sha256(text.encode('utf-8')).hexdigest()


def git(root, *args):
    return subprocess.check_output(['git', '-C', str(root), *args], text=True).strip()


def tag(node):
    require(node.tag.startswith(NS), 'unexpected XML namespace')
    return node.tag[len(NS):]


def flatten(node):
    return ' '.join(''.join(node.itertext()).split())


def inline_stages(node):
    # The pinned TEI corpus embeds stage directions inside spoken paragraphs.
    # Preserve the mixed-content order; reject any other inline XML.
    for child in node:
        require(tag(child) == 'stage' and not list(child), 'unhandled inline markup: ' + tag(child))
        yield child


def spoken_part(node):
    require(tag(node) in ('p', 'l'), 'not spoken content')
    return ' '.join(''.join([node.text or '', *(child.tail or '' for child in inline_stages(node))]).split())


def leaves(node, allowed_containers, allowed_leaves):
    for child in node:
        kind = tag(child)
        if kind in allowed_leaves:
            if kind in ('p', 'l'):
                list(inline_stages(child))
            else:
                require(not list(child), 'unhandled inline markup: ' + kind)
            yield child
        elif kind in allowed_containers:
            require(not (child.text or '').strip(), 'unhandled container text')
            yield from leaves(child, allowed_containers, allowed_leaves)
        else:
            raise ValueError('unhandled XML element: ' + kind)
        require(not (child.tail or '').strip(), 'unhandled XML tail')


def nodes(xml):
    root = ET.fromstring(xml)
    body = root.find(NS + 'text/' + NS + 'body')
    require(body is not None, 'missing body')
    def walk(node):
        require(not (node.text or '').strip(), 'unhandled body text')
        for child in node:
            kind = tag(child)
            if kind == 'div':
                yield from walk(child)
            elif kind in ('sp', 'stage', 'head', 'p'):
                yield child
            else:
                raise ValueError('unhandled body element: ' + kind)
            require(not (child.tail or '').strip(), 'unhandled body tail')
    return list(walk(body))


def speech_parts(node):
    parts = list(leaves(node, {'lg'}, {'speaker', 'p', 'l', 'stage'}))
    require(not (node.text or '').strip(), 'unhandled sp text')
    require(parts and tag(parts[0]) == 'speaker' and
            sum(tag(x) == 'speaker' for x in parts) == 1, 'non-single leading visible speaker')
    label = flatten(parts[0])
    require(bool(label), 'empty visible speaker')
    return label, parts[1:]


def projection(elements):
    rows = []
    for node in elements:
        if tag(node) == 'sp':
            label, parts = speech_parts(node)
            content = ' '.join(filter(None, map(flatten, parts)))
            require(bool(content), 'empty speech row')
            rows.append(label + ': ' + content)
        else:
            # Unlabelled body paragraphs are retained verbatim (apart from the
            # existing whitespace normalization), never assigned a speaker.
            if tag(node) == 'p':
                list(inline_stages(node))
            else:
                require(not list(node), 'unhandled head/stage markup')
            rows.append(flatten(node))
    return rows


def gold(elements):
    result = []
    for i, node in enumerate(elements):
        if tag(node) != 'sp':
            continue
        label, parts = speech_parts(node)
        spoken = ' '.join(filter(None, (spoken_part(x) for x in parts if tag(x) in ('p', 'l'))))
        require(bool(spoken), 'empty gold speech')
        has_stage = any(tag(x) == 'stage' or
                        (tag(x) in ('p', 'l') and any(True for _ in inline_stages(x)))
                        for x in parts)
        result.append((i, label, spoken, has_stage))
    return result


def predict(rows, suggest):
    predictions, source_hashes = [], []
    for first in range(0, len(rows), ROW_LIMIT):
        chunk = rows[first:first + ROW_LIMIT]
        text = '\n'.join(chunk)
        source_hashes.append(digest(text))
        starts = [0]
        for row in chunk:
            starts.append(starts[-1] + len(row) + 1)
        result = suggest(text)
        require(result == suggest(text), 'nondeterministic proposal')
        prev = 0
        for turn in result.turns:
            require(0 <= turn.start < turn.end <= len(text) and turn.start >= prev,
                    'invalid or overlapping raw span')
            require(text[turn.start:turn.end] == turn.raw, 'raw text changed')
            require(1 <= turn.line <= len(chunk), 'invalid row')
            n = turn.line - 1
            complete = turn.start == starts[n] and turn.end == starts[n] + len(chunk[n])
            predictions.append((first + n, turn.suggested_role, turn.spoken, complete))
            prev = turn.end
    return predictions, source_hashes


def score(pred, expected, unlabelled_rows=()):
    lookup = {i: (label, spoken, stage) for i, label, spoken, stage in expected}
    require(len(lookup) == len(expected), 'duplicate gold rows')
    exact, detected, labels, stages = set(), set(), set(), set()
    unlabelled_rows = set(unlabelled_rows)
    require(not unlabelled_rows.intersection(lookup), 'unlabelled row in visible-label gold')
    stage_fp = unlabelled_predictions = 0
    for i, label, spoken, complete in pred:
        if i not in lookup:
            if i in unlabelled_rows:
                unlabelled_predictions += 1
            else:
                stage_fp += 1
            continue
        want_label, want_spoken, has_stage = lookup[i]
        detected.add(i)
        if complete and label == want_label:
            labels.add(i)
            if spoken == want_spoken:
                exact.add(i)
        if has_stage and spoken != want_spoken:
            stages.add(i)
    tp, p, g = len(exact), len(pred), len(expected)
    return dict(gold=g, predictions=p, tp=tp, fp=p-tp, fn=g-tp,
                detected_rows=len(detected), exact_visible_labels=len(labels),
                non_speech_predictions=stage_fp,
                unlabelled_body_rows=len(unlabelled_rows),
                unlabelled_predictions=unlabelled_predictions,
                stage_bearing_gold=sum(x[3] for x in expected),
                stage_bearing_rows_with_nonexact_prediction=len(stages),
                precision=tp/p if p else None, recall=tp/g if g else None,
                f1=2*tp/(p+g) if p+g else None)


def self_test():
    from types import SimpleNamespace as S
    xml = '''<TEI xmlns="http://www.tei-c.org/ns/1.0"><text><body><div><head>Акт</head><sp who="#a"><speaker>Анна</speaker><p>Так.</p><stage>(тихо)</stage><lg><l>Ні!</l></lg></sp><stage>Виходить.</stage><sp who="#b"><speaker>Богдан</speaker><p>Чому?</p></sp></div></body></text></TEI>'''
    elements = nodes(xml)
    rows = projection(elements)
    require(rows == ['Акт', 'Анна: Так. (тихо) Ні!', 'Виходить.', 'Богдан: Чому?'], 'projection')
    expected = gold(elements)
    require(expected == [(1, 'Анна', 'Так. Ні!', True), (3, 'Богдан', 'Чому?', False)], 'gold')
    def fake(source):
        row = rows[1]
        start = source.index(row)
        end = source.index(rows[3])
        return S(turns=(S(start=start, end=start+len(row), line=2, raw=row, suggested_role='Анна', spoken='Так. (тихо) Ні!'), S(start=end, end=end+len(rows[3]), line=4, raw=rows[3], suggested_role='Богдан', spoken='Чому?')))
    p, hashes = predict(rows, fake)
    s = score(p, expected)
    require(s['tp'] == 1 and s['fp'] == 1 and s['fn'] == 1 and s['exact_visible_labels'] == 2 and s['stage_bearing_rows_with_nonexact_prediction'] == 1 and len(hashes) == 1, 'scoring')
    require(score(p+[(2, 'Narrator', 'Виходить.', True)], expected)['non_speech_predictions'] == 1, 'negative row')
    require(score([], expected)['precision'] is None, 'empty precision')
    require(score([(3, 'Богдан', 'Чому?', False)], expected)['tp'] == 0, 'partial span')
    try:
        projection(nodes(xml.replace('<p>Так.</p>', '<p><hi>Так.</hi></p>')))
    except ValueError:
        pass
    else:
        raise ValueError('unsupported inline accepted')
    mixed = nodes(xml.replace('<p>Так.</p><stage>(тихо)</stage><lg><l>Ні!</l></lg>',
                              '<p>Так. <stage>(тихо)</stage> Ну<stage>(пауза)</stage>!</p>'
                              '<lg><l><stage>(голосно)</stage>Ні!</l></lg>'))
    require(projection(mixed)[1] == 'Анна: Так. (тихо) Ну(пауза)! (голосно)Ні!', 'mixed projection')
    require(gold(mixed)[0] == (1, 'Анна', 'Так. Ну! Ні!', True), 'mixed gold')
    only_stage = nodes(xml.replace('<p>Так.</p>', '<p><stage>(тихо)</stage></p>'))
    require(gold(only_stage)[0] == (1, 'Анна', 'Ні!', True), 'stage-only paragraph')
    try:
        projection(nodes(xml.replace('<p>Так.</p>', '<p><stage><hi>Ні.</hi></stage></p>')))
    except ValueError:
        pass
    else:
        raise ValueError('unsupported nested markup accepted')
    # A body paragraph without a speaker is neither visible-label gold nor
    # a known non-speech stage direction. Keep it in the source projection.
    unlabelled = nodes(xml.replace('</div>', '<p>Дядьку! <stage>(тихо)</stage> Ви тут?</p></div>'))
    require(projection(unlabelled) == rows + ['Дядьку! (тихо) Ви тут?'], 'unlabelled projection')
    require(gold(unlabelled) == expected, 'no invented visible label')
    u = score(p + [(4, 'Dialogue', 'Дядьку! Ви тут?', True)], expected, {4})
    require(u['tp'] == 1 and u['fp'] == 2 and u['fn'] == 1 and
            u['unlabelled_body_rows'] == 1 and u['unlabelled_predictions'] == 1 and
            u['non_speech_predictions'] == 0, 'unlabelled prediction accounting')
    try:
        projection(nodes(xml.replace('</div>', '<p><hi>Ні.</hi></p></div>')))
    except ValueError:
        pass
    else:
        raise ValueError('unsupported unlabelled inline markup accepted')
    print('14 harness checks PASS (synthetic only)')


def main():
    a = argparse.ArgumentParser(description=__doc__)
    a.add_argument('--self-test', action='store_true')
    a.add_argument('candidate', nargs='?')
    a.add_argument('sha', nargs='?')
    a.add_argument('parser_blob', nargs='?')
    a.add_argument('dataset', nargs='?')
    a.add_argument('output', nargs='?')
    args = a.parse_args()
    self_test()
    if args.self_test:
        return
    candidate, dataset = Path(args.candidate).resolve(), Path(args.dataset).resolve()
    require(git(candidate, 'rev-parse', 'HEAD') == args.sha, 'wrong candidate')
    require(git(candidate, 'rev-parse', 'HEAD:' + PARSER) == args.parser_blob and git(candidate, 'hash-object', PARSER) == args.parser_blob, 'wrong parser')
    require(not git(candidate, 'status', '--porcelain', '--', 'carr-library/src'), 'dirty candidate')
    require(git(dataset, 'rev-parse', 'HEAD') == DATA, 'wrong dataset')
    sys.path.insert(0, str(candidate / 'carr-library/src'))
    from carr_library.audio import dialogue_suggestions as parser
    require(Path(parser.__file__).resolve() == candidate / PARSER, 'wrong import')
    frozen = []
    for name, blob in WORKS:
        path = 'tei/' + name
        require(git(dataset, 'rev-parse', 'HEAD:' + path) == blob and git(dataset, 'hash-object', path) == blob, 'wrong corpus blob')
        elements = nodes((dataset / path).read_bytes())
        rows = projection(elements)
        p, source_hashes = predict(rows, parser.suggest)
        frozen.append((name, blob, elements, p, source_hashes, digest(json.dumps(p, ensure_ascii=False))))
    print('All predictions frozen:', [(x[0], x[5]) for x in frozen], flush=True)
    results = [dict(work=name, blob=blob, source_chunk_sha256=source_hashes, prediction_sha256=ph,
                    **score(p, gold(elements), {i for i, node in enumerate(elements) if tag(node) == 'p'}))
               for name, blob, elements, p, source_hashes, ph in frozen]
    require(not git(candidate, 'status', '--porcelain', '--', 'carr-library/src'), 'candidate changed')
    receipt = dict(candidate=args.sha, parser_blob=args.parser_blob, dataset=DATA,
                   status='DIAGNOSTIC_ONLY_NO_THRESHOLD_NO_CEU', row_limit=ROW_LIMIT,
                   limits='TEI colon projection; visible role labels, not inferred speakers; stages retained; whitespace collapsed; unlabelled body paragraphs retained without speaker attribution and counted separately; no blind-history claim, no literary-prose or listening acceptance',
                   results=results)
    Path(args.output).write_text(json.dumps(receipt, ensure_ascii=False, indent=2)+'\n', encoding='utf-8')
    print(json.dumps(receipt, ensure_ascii=False))


if __name__ == '__main__':
    main()
