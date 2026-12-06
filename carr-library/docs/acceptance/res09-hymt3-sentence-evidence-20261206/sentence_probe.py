"""Experimental Hy-MT3 byte partition only; not a production checkpoint migration.

Historical function from d6678390... translation_state.py (blob 66cd0e123...).
The text() validation is represented by a strict local preflight. Existing
approved jobs must keep their historical boundaries; this is a new-job probe.
"""
import argparse
import json
from pathlib import Path
import re
from audit_hymt3 import load_archive

LIMIT = 512
MAX_SOURCE = 2_000_000
# Conservative preference only. This is not a full sentence tokenizer.
END = re.compile(r'[.!?…][»”’"\')\]]*(?=\s)')
ABBREVIATION = re.compile(r'(?:\b(?:Mr|Mrs|Ms|Dr|Prof|St|No|vs|etc|e\.g|i\.e|т\.д|т\.п|ім|вул|проф|р|м|рис|табл|ст)|\b[^\W\d_])\.$', re.IGNORECASE)


def sentence_end(value, start, end):
    # Prefer the last sentence boundary in the same half-window used by the
    # historical whitespace fallback. A following space must be present in
    # the original, even if it is exactly beyond the byte cap.
    candidates = []
    sample = value[start:min(len(value), end+1)]
    for match in END.finditer(sample):
        boundary = start + match.end()
        if boundary > end or boundary < start+(end-start)//2:
            continue
        prefix = sample[:match.end()].rstrip("»”’\"')]")
        if prefix.endswith('.') and ABBREVIATION.search(prefix):
            continue
        candidates.append(boundary)
    return candidates[-1] if candidates else None


def split(value, prefer_sentence=False):
    if not isinstance(value, str) or not value or len(value) > MAX_SOURCE:
        raise ValueError('Choose bounded nonempty translation text.')
    parts, start = [], 0
    while start < len(value):
        end, size = start, 0
        whitespace = value[start].isspace()
        while end < len(value):
            if whitespace and not value[end].isspace():
                break
            width = len(value[end].encode('utf-8'))
            if size + width > LIMIT:
                break
            size += width
            end += 1
        if not whitespace:
            if end < len(value):
                boundary = sentence_end(value, start, end) if prefer_sentence else None
                if boundary is None:
                    boundary = max((index for index in range(start + (end - start) // 2, end)
                                    if value[index].isspace()), default=-1)
                if boundary > start:
                    end = boundary
            while end > start and value[end - 1].isspace():
                end -= 1
        parts.append(value[start:end])
        start = end
    assert ''.join(parts) == value
    assert all(0 < len(p.encode('utf-8')) <= LIMIT for p in parts)
    return tuple(parts)


def run(files):
    results = {}
    for direction in ('en-uk','uk-en'):
        base = 'qualify/ordinary-application/'+direction+'/'
        long_text = json.loads(files[base+'structured-translation.json'])['documents'][1]['sections'][0]['text']
        old, new = (split(long_text, prefer_sentence=p) for p in (False, True))
        real = []
        for i in range(1,46):
            request = json.loads(files[f'qualify/diagnostics/application-{i:03d}.request.json'])
            if request['source'] == direction[:2]:
                real.append(request['q'])
        # Three small independent sections precede the long paragraph.
        assert [p for p in old if p.strip()] == real[3:], 'historical input mismatch'
        def measure(parts):
            requests = [p for p in parts if p.strip()]
            return {'requests':len(requests),'mid_sentence_seams':sum(not p.rstrip().endswith(('.', '!', '?', '…')) for p in requests[:-1]),'max_request_bytes':max(len(p.encode('utf-8')) for p in requests),'parts':len(parts)}
        results[direction] = {'historical':measure(old),'experimental':measure(new),'historical_request_identity':True,'new_requests': [p for p in new if p.strip()]}
    return results


if __name__ == '__main__':
    parser=argparse.ArgumentParser(); parser.add_argument('archive'); parser.add_argument('--json',required=True); a=parser.parse_args()
    result=run(load_archive(a.archive))
    Path(a.json).write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    for d,v in result.items(): print(d,v['historical'],v['experimental'])
