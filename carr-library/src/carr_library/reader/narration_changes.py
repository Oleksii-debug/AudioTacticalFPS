"""Bounded explicit edits for canonical narration revisions.

Only supplied, source-checked edits preserve interior exact spans. This module
does not infer quotation authority, load files, or create another history store.
"""
from dataclasses import dataclass

MAX_CHANGES = 5000
MAX_CHANGE_BYTES = 8 * 1024 * 1024
MAX_TEXT_BYTES = 8 * 1024 * 1024


@dataclass(frozen=True)
class NarrationChange:
    start: int
    end: int
    before: str
    after: str

    def __post_init__(self):
        if (type(self.start) is not int or type(self.end) is not int
                or not 0 <= self.start <= self.end
                or type(self.before) is not str or type(self.after) is not str
                or self.before == self.after or len(self.before) != self.end - self.start):
            raise ValueError('Use an explicit changed range and its exact previous text.')
        for text in (self.before, self.after):
            if '\x00' in text:
                raise ValueError('Narration changes cannot contain NUL.')
            try:
                if len(text.encode('utf-8')) > MAX_TEXT_BYTES:
                    raise ValueError('A narration change exceeds the text allowance.')
            except UnicodeError as exc:
                raise ValueError('Narration changes require valid Unicode.') from exc


def checked_changes(changes):
    if (type(changes) is not tuple or not 1 <= len(changes) <= MAX_CHANGES
            or any(type(change) is not NarrationChange for change in changes)):
        raise ValueError('Choose a nonempty bounded tuple of explicit narration changes.')
    position, previous_start, total = 0, -1, 0
    for change in changes:
        if change.start < position or change.start <= previous_start:
            raise ValueError('Narration changes must be ordered and must not overlap.')
        position, previous_start = change.end, change.start
        total += len(change.before.encode('utf-8')) + len(change.after.encode('utf-8'))
        if total > MAX_CHANGE_BYTES:
            raise ValueError('Narration change metadata exceeds its byte allowance.')
    return changes


def apply_text_changes(text, changes):
    changes = checked_changes(changes)
    pieces, position = [], 0
    for change in changes:
        if change.end > len(text) or text[change.start:change.end] != change.before:
            raise ValueError('A narration change no longer matches its exact previous text.')
        pieces.extend((text[position:change.start], change.after))
        position = change.end
    pieces.append(text[position:])
    result = ''.join(pieces)
    if len(result.encode('utf-8')) > MAX_TEXT_BYTES:
        raise ValueError('The changed narration exceeds its text allowance.')
    if result == text:
        raise ValueError('The narration change sequence must change the current text.')
    return result


def conservative_change(before, after):
    """Keep only the unambiguous edges of an ordinary untracked editor change."""
    if before == after:
        return ()
    prefix = 0
    while prefix < min(len(before), len(after)) and before[prefix] == after[prefix]:
        prefix += 1
    suffix = 0
    while (suffix < min(len(before), len(after)) - prefix
           and before[-suffix - 1] == after[-suffix - 1]):
        suffix += 1
    return (NarrationChange(prefix, len(before) - suffix,
                            before[prefix:len(before) - suffix],
                            after[prefix:len(after) - suffix]),)


def change_spans(spans, changes, *, original_length, current_length):
    """Walk the current source map once, retaining every untouched interior run."""
    if not changes:
        return spans
    checked_changes(changes)
    runs = tuple((kind, begin, end, right - left)
                 for kind, begin, end, left, right in spans if right > left)
    if sum(run[3] for run in runs) != current_length:
        raise ValueError('The narration map does not cover the current reading text.')
    result, index, offset, position = [], 0, 0, 0

    def take(end):
        nonlocal index, offset, position
        selected = []
        while position < end:
            if index >= len(runs):
                raise ValueError('The narration change lies outside its current map.')
            kind, begin, finish, length = runs[index]
            count = min(end - position, length - offset)
            start = begin + offset if kind == 'unchanged' else begin
            stop = start + count if kind == 'unchanged' else finish
            selected.append((kind, start, stop, count))
            position += count
            offset += count
            if offset == length:
                index, offset = index + 1, 0
        return selected

    for change in changes:
        result.extend(take(change.start))
        replaced = take(change.end)
        begin = min((run[1] for run in replaced), default=0)
        end = max((run[2] for run in replaced), default=original_length)
        if change.after:
            result.append(('derived', begin, end, len(change.after)))
    result.extend(take(current_length))
    output, cursor = [], 0
    for kind, begin, end, count in result:
        output.append((kind, begin, end, cursor, cursor + count))
        cursor += count
    if not output and original_length:
        return (('derived', 0, original_length, 0, 0),)
    return tuple(output)
