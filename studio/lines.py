"""One spoken line at a time: change its text, take it out, or put one in (design 8.7).

A scene's script stays the only place its lines live. An edit rewrites the touched line and the [speaker]
headers that follow from it; every other character is left as written. Voices are kept by key (scene, speaker,
text, which repeat of that text), so when an edit shifts "which repeat" for other lines their records move with
them, and a record pushed out of its key goes to the key that became free. That is what lets an undo, which the
screen sends as the opposite edit, give every take back.
"""
from .production import SPEAKER
from .store import Invalid, now
from .voice import line_key, voice_lines

OPS = ('change', 'remove', 'insert')
MAX_TEXT = 500      # the screen stops at 200; an undo of an older, longer line must still be accepted
VOICE_BUSY = '목소리를 만드는 중에는 대사를 고칠 수 없어요. 끝난 뒤에 다시 해 주세요.'
BUSY = {'voice-tts': VOICE_BUSY, 'voice-tts-fetch': VOICE_BUSY,
        'episode-draft': '줄거리를 받는 중에는 대사를 고칠 수 없어요. 끝난 뒤에 다시 해 주세요.'}
GONE = '그 사이에 대본이 바뀌었어요. 다시 열어 주세요.'


class _Unchanged(Exception):
    """The new text is the text already there: nothing is written."""


def _text(value):
    text = value.strip() if isinstance(value, str) else ''
    if not text:
        raise Invalid('대사를 써 주세요. 줄을 없애려면 "이 줄 빼기"를 눌러 주세요.')
    if len(text) > MAX_TEXT or len(text.splitlines()) != 1:
        raise Invalid(f'대사는 한 줄로, {MAX_TEXT}자까지 쓸 수 있어요.')
    if SPEAKER.match(text):
        raise Invalid('[이름] 꼴은 말하는 사람 표시예요. 대사로는 쓸 수 없어요.')
    return text


def _speaker(value):
    """Only the shape of a name is checked: an undo may bring back a speaker no line names any more."""
    name = value.strip() if isinstance(value, str) else ''
    if not name or '[' in name or len(name.splitlines()) != 1 or not SPEAKER.match(f'[{name}]'):
        raise Invalid('말하는 사람 이름을 확인해 주세요.')
    return name


def _parse(script):
    """Raw lines as [text, line ending], the [speaker] headers as (raw index, name) and the spoken lines.
    Reads like voice.split_lines: a line belongs to the last [speaker] above it."""
    raws, headers, spoken, speaker = [], [], [], None
    for index, whole in enumerate((script or '').splitlines(keepends=True)):
        body = whole.splitlines()[0]
        raws.append([body, whole[len(body):]])
        match = SPEAKER.match(body.strip())
        if match:
            speaker = match.group(1).strip()
            headers.append((index, speaker))
        elif body.strip() and speaker:
            spoken.append({'raw': index, 'header': headers[-1][0], 'speaker': speaker, 'text': body.strip()})
    return raws, headers, spoken


def _keys(scene_id, spoken):
    seen, keys = {}, []
    for line in spoken:
        pair = (line['speaker'], line['text'])
        seen[pair] = seen.get(pair, -1) + 1
        keys.append(line_key(scene_id, *pair, seen[pair]))
    return keys


def _join(raws, was):
    """Every line keeps its own ending, a new line takes the script's, and the script ends as it did before."""
    if not raws:
        return ''
    usual = next((ending for _, ending in was if ending), '\n')
    last = was[-1][1] if was else ''
    return ''.join(body + (ending or usual) for body, ending in raws[:-1]) + raws[-1][0] + last


def _rekey(voices, moves):
    """Records follow their lines to the new keys; what sat on a taken key goes to the key that became free."""
    old = {key: voices.get(key) for key in set(moves) | set(moves.values())}

    def put(key, record):
        if record is None:
            voices.pop(key, None)
        else:
            voices[key] = record
    for free in set(moves) - set(moves.values()):
        taken = free
        while taken in moves:
            taken = moves[taken]
        put(free, old[taken])
    for source, target in moves.items():
        put(target, old[source])


def _remove(raws, headers, spoken, at):
    line = spoken[at]
    drop = {line['raw']}
    if not any(other['header'] == line['header'] for other in spoken if other is not line):
        drop.add(line['header'])                                   # a speaker with no lines left loses its header
        above = [name for index, name in headers if index < line['header']]
        below = [(index, name) for index, name in headers if index > line['header']]
        if above and below and above[-1] == below[0][1]:
            drop.add(below[0][0])                                  # ...and the header below no longer changes the speaker
    return [raw for index, raw in enumerate(raws) if index not in drop]


def _insert(raws, spoken, at, speaker, text):
    """at: the spoken line to put the new one under (None: before the scene's first line). Returns its place."""
    new = [text, '']
    if not spoken:
        raws.extend([[f'[{speaker}]', ''], new])
        return 0
    if at is None:
        first = spoken[0]
        if first['speaker'] == speaker:
            raws.insert(first['raw'], new)
        else:
            raws[first['header']:first['header']] = [[f'[{speaker}]', ''], new]
        return 0
    line = spoken[at]
    below = next((index for index in range(line['raw'] + 1, len(raws)) if raws[index][0].strip()), None)
    header = SPEAKER.match(raws[below][0].strip()) if below is not None else None
    if line['speaker'] == speaker:
        raws.insert(line['raw'] + 1, new)
    elif header and header.group(1).strip() == speaker:
        raws.insert(below + 1, new)                                # the next block is already this speaker's
    else:
        added = [[f'[{speaker}]', ''], new]
        if below is not None and not header:
            added.append([f'[{line["speaker"]}]', ''])             # the lines below still belong to the speaker above
        raws[line['raw'] + 1:line['raw'] + 1] = added
    return at + 1


def _apply(project, op, data, speaker, text):
    """Edits one scene's script in place and returns the key of the changed or new line (None for a removal)."""
    scenes = [scene for scene in project.get('scenes') or [] if op != 'insert' or scene.get('id') == data.get('sceneId')]
    target, after = (data.get('after'), True) if op == 'insert' else (data.get('key'), False)
    for scene in scenes:
        was, headers, spoken = _parse(scene.get('script'))
        keys = _keys(scene['id'], spoken)
        if target in keys or (after and target is None):
            break
    else:
        raise Invalid(GONE)
    at = keys.index(target) if target is not None else None
    raws = [list(raw) for raw in was]
    if op == 'change':
        if spoken[at]['text'] == text:
            raise _Unchanged
        raws[spoken[at]['raw']][0] = text
        place, same = at, {i: i for i in range(len(spoken)) if i != at}
    elif op == 'remove':
        if len(spoken) == 1:
            raise Invalid('장면에 대사가 한 줄은 있어야 해요.')
        raws = _remove(raws, headers, spoken, at)
        place, same = None, {i: i - (i > at) for i in range(len(spoken)) if i != at}
    else:
        place = _insert(raws, spoken, at, speaker, text)
        same = {i: i + (i >= place) for i in range(len(spoken))}
    script = _join(raws, was)
    now_spoken = _parse(script)[2]
    # The lines that were not touched must read exactly as before; otherwise nothing is written.
    if len(now_spoken) != len(same) + (op != 'remove') or any(
            (spoken[i]['speaker'], spoken[i]['text']) != (now_spoken[j]['speaker'], now_spoken[j]['text']) for i, j in same.items()):
        raise Invalid('이 장면의 대본은 여기서 고칠 수 없어요. "자세히 고치기"에서 고쳐 주세요.')
    scene['script'] = script
    now_keys = _keys(scene['id'], now_spoken)
    moves = {keys[i]: now_keys[j] for i, j in same.items() if keys[i] != now_keys[j]}
    voices = (project.get('voice') or {}).get('lines')
    if moves and voices:
        _rekey(voices, moves)
    project.setdefault('episode', {})['linesEditedAt'] = now()     # a new outline would replace this edit: ask first
    return None if place is None else now_keys[place]


class LineService:
    def __init__(self, studio):
        self.studio = studio

    def edit(self, project_id, data):
        if not isinstance(data, dict) or data.get('op') not in OPS:
            raise Invalid('할 수 없는 일이에요.')
        op = data['op']
        text = _text(data.get('text')) if op != 'remove' else None
        speaker = _speaker(data.get('speaker')) if op == 'insert' else None
        for job in self.studio.jobs.active_in_project(project_id):
            if job['kind'] in BUSY:
                raise Invalid(BUSY[job['kind']])
        done = {}
        try:
            # Not store.save: an edited line keeps the episode confirmed (design 8.7).
            project = self.studio.store.mutate(project_id, lambda value: done.update(key=_apply(value, op, data, speaker, text)))
        except _Unchanged:
            project, done = self.studio.store.get(project_id), {'key': data['key']}
        # The lines come back as the engine keys them, so the screen never works out a key itself.
        return {'project': project, 'key': done['key'], 'lines': voice_lines(project, self.studio.creator_of(project))}
