"""Deterministic guided commands; no claims of general-language understanding."""
import json
import re
from .models import Plan, Scope, Step, text


HELP = '''Enter one command per line (English or Ukrainian), or a versioned JSON plan.
Create library "History" / Створи бібліотеку "Історія"
Import "C:/Books/source.txt" / Імпортуй "C:/Books/source.txt"
Import folder "C:/Books" / Імпортуй папку "C:/Books"
Search "railway transport" / Знайди "залізничний транспорт"
Search returns one bounded source page. If next_cursor is present, more sources remain,
even for an empty page. Use a reviewed JSON library.search step with that value as cursor
and the same query, mode, filters and selected library to continue. Only complete=true
means the search is exhausted; thematic/semantic relevance is local to each source window.
List books / Покажи книги
List libraries / Покажи бібліотеки
Extract "EDITION_ID" as "reading.txt" / Експортуй текст "EDITION_ID" як "reading.txt"
Backup "backup-name" / Резервна копія "backup-name"
Plan narration: [literal text] / Підготуй озвучку: [дослівний текст]
Produce audio: [literal text] / Озвуч: [дослівний текст]
Plan narration prepares an editable Studio result after explicit Run, without rendering.
No language model is required; choose voice and language in Studio.
Additional typed JSON tools: reader.page (edition/revision/page), evidence.search (query),
document.convert (path/new .txt name), voice.list, audio.plan, audio.effects (isolated script
proposal), player.inspect (scoped PCM metadata only; never starts an audio device).
audio.transcribe requires path, a new directory name, runtime_manifest, its exact
runtime_manifest_sha256 and all 17 explicit settings from the local transcription dialog.
It uses the existing supplied-worker job, retained originals and verified export receipt.
Audio prose is literal narration. After the command colon, spaces/tabs and one initial ordinary line ending
are command separators; remaining text, including trailing whitespace and form-feeds, is preserved.
Only an explicit JSON audio.plan or audio.produce step with input_kind="script"
or a typed script object interprets role/music/pause directions.
Paths must be inside your selected input/output folders. No delete, shell or remote tools are available.'''


def preview(value, scope):
    if not isinstance(scope, Scope):
        raise TypeError('A caller-selected assistant scope is required.')
    text(value, 'assistant instruction', maximum=4 * 1024 * 1024)
    if value.lstrip().startswith('{'):
        # Reuse the strict decoder used for saved assistant state. Edited
        # model proposals must not acquire a different meaning through
        # duplicate keys or non-finite numbers on the manual review path.
        from .validation import decode_state_json
        try:
            document = decode_state_json(value)
        except ValueError as exc:
            raise ValueError('The assistant instruction is not an unambiguous JSON plan.') from exc
        raw_steps = document.get('steps') if type(document) is dict else None
        if type(raw_steps) is list and len(raw_steps) > scope.max_steps:
            raise ValueError('The plan exceeds the selected step budget.')
        return Plan.from_dict(document, scope=scope)
    steps = []
    lines = value.splitlines(keepends=True)
    index = 0
    while index < len(lines):
        raw_line = lines[index]
        line = raw_line.strip()
        index += 1
        if not line:
            continue
        if len(steps) >= scope.max_steps:
            raise ValueError('The plan exceeds the selected step budget.')
        # The quoted payload is data. In particular, it is never re-parsed as commands.
        patterns = (
            (r'(?:create\s+(?:a\s+)?library|створи\s+бібліотеку)\s+"([^"]+)"\.?', 'library.create', 'name'),
            (r'(?:import\s+folder|імпортуй\s+папку)\s+"([^"]+)"\.?', 'library.import_folder', 'path'),
            (r'(?:import|імпортуй)\s+"([^"]+)"\.?', 'library.import', 'path'),
            (r'(?:search(?:\s+for)?|знайди|пошук)\s+"([^"]+)"\.?', 'library.search', 'query'),
            (r'(?:backup|резервна\s+копія)\s+"([^"]+)"\.?', 'library.backup', 'name'),
        )
        matched = False
        for pattern, tool, key in patterns:
            match = re.fullmatch(pattern, line, re.IGNORECASE)
            if match:
                steps.append(Step(tool, {key: match.group(1)}))
                matched = True
                break
        if matched:
            continue
        if re.fullmatch(r'(?:list\s+(?:all\s+)?libraries|покажи\s+бібліотеки)\.?', line, re.IGNORECASE):
            steps.append(Step('library.list'))
            continue
        if re.fullmatch(r'(?:list\s+books|покажи\s+книги)\.?', line, re.IGNORECASE):
            steps.append(Step('library.catalog'))
            continue
        match = re.fullmatch(r'(?:extract|експортуй\s+текст)\s+"([^"]+)"\s+(?:as|як)\s+"([^"]+)"\.?', line, re.IGNORECASE)
        if match:
            steps.append(Step('library.extract', {'edition': match.group(1), 'name': match.group(2)}))
            continue
        # Match only the command prefix. Literal narration retains its internal
        # separators (including form-feed source boundaries) and whitespace.
        payload_line = raw_line.lstrip()
        match = re.match(r'(?:(?P<editable>plan\s+narration|підготуй\s+озвучку)|produce\s+audio|озвуч|створи\s+аудіо)\s*:', payload_line, re.IGNORECASE)
        if match:
            script = (payload_line[match.end():] + ''.join(lines[index:])).lstrip(' \t')
            # A command on its own line consumes one ordinary line ending.
            # Further whitespace and form-feeds belong to the narration.
            if script.startswith('\r\n'):
                script = script[2:]
            elif script.startswith(('\r', '\n')):
                script = script[1:]
            text(script, 'audio script', maximum=4 * 1024 * 1024)
            if match.group('editable') is not None:
                steps.append(Step('audio.plan', {'text': script, 'input_kind': 'narration'}))
            else:
                steps.append(Step('audio.produce', {'text': script}))
            break
        raise ValueError(f'Command {index} is ambiguous or unsupported. Use the guided command examples; nothing has run.')
    summary = '\n'.join(f'{i + 1}. {s.tool}: ' + json.dumps(s.arguments, ensure_ascii=False)
                        for i, s in enumerate(steps))
    return Plan(scope, tuple(steps), summary[:16384])
