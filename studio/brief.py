"""Document-backed style proposals. Nothing is applied before explicit selection."""
import copy
import hashlib

from .store import Invalid, now, uid, validate_style

CATEGORIES = {'tone', 'caption', 'avoid', 'composition', 'cut'}
SETTINGS = {'fontSize', 'captionColor', 'captionPosition', 'stroke'}
NOTES = {'tone': 'referenceNotes', 'avoid': 'referenceNotes', 'caption': 'captionNotes',
         'composition': 'compositionNotes', 'cut': 'cutNotes'}


def document_snapshot(name, text):
    if not isinstance(name, str) or not name.strip() or len(name) > 200:
        raise Invalid('문서 이름을 확인해 주세요.')
    if not isinstance(text, str) or not text.strip() or len(text) > 20000 or '\x00' in text:
        raise Invalid('기획 문서는 텍스트 1~20,000자로 입력해 주세요.')
    return {'id': uid(), 'name': name, 'text': text,
            'sha256': hashlib.sha256(text.encode('utf-8')).hexdigest(),
            'createdAt': now(), 'candidates': [], 'approved': []}


def validated_candidates(document, result):
    rows = result.get('candidates') if isinstance(result, dict) else None
    if not isinstance(rows, list) or len(rows) > 5:
        raise Invalid('스타일 후보 형식이 올바르지 않습니다. 다시 요청해 주세요.')
    cleaned = []
    for row in rows:
        if not isinstance(row, dict) or row.get('category') not in CATEGORIES:
            raise Invalid('스타일 후보의 종류를 확인해 주세요.')
        rule, quote, settings = row.get('rule'), row.get('quote', ''), row.get('settings', {})
        if not isinstance(rule, str) or not rule.strip() or len(rule) > 600:
            raise Invalid('스타일 기준은 1~600자로 작성해 주세요.')
        if not isinstance(quote, str) or len(quote) > 2000 or not isinstance(settings, dict):
            raise Invalid('스타일 후보의 근거를 확인해 주세요.')
        values = {k: v for k, v in settings.items() if k in SETTINGS}
        validate_style(values)
        verified = bool(quote.strip()) and quote in document['text']
        cleaned.append({'id': uid(), 'category': row['category'], 'rule': rule.strip(),
                        'quote': quote if verified else '', 'evidence': 'document' if verified else 'inferred',
                        'settings': values, 'status': 'pending'})
    return cleaned


def apply_candidates(style, candidates, selections):
    if not isinstance(selections, list) or len(selections) > 5:
        raise Invalid('적용할 스타일을 선택해 주세요.')
    indexed = {row['id']: row for row in candidates}
    updated, approved, seen, notes = copy.deepcopy(style), [], set(), {}
    for item in selections:
        if not isinstance(item, dict) or item.get('id') not in indexed or item['id'] in seen:
            raise Invalid('스타일 후보가 바뀌었습니다. 최신 후보를 확인해 주세요.')
        seen.add(item['id'])
        row = copy.deepcopy(indexed[item['id']])
        rule = item.get('rule', row['rule'])
        if not isinstance(rule, str) or not rule.strip() or len(rule) > 600:
            raise Invalid('스타일 기준은 1~600자로 작성해 주세요.')
        row.update(rule=rule.strip(), status='approved', approvedAt=now())
        updated.update(row['settings'])
        notes.setdefault(NOTES[row['category']], []).append(row['rule'])
        approved.append(row)
    for field, values in notes.items():
        updated[field] = '\n'.join(values)
    return {'style': validate_style(updated), 'approved': approved}


def reapply_candidates(current, base, previous, candidates, selections):
    """Remove only unchanged effects of the previous approval; retain manual edits."""
    starting = copy.deepcopy(current)
    old = apply_candidates(base, previous, [{'id': row['id'], 'rule': row['rule']} for row in previous])['style']
    touched = set()
    for row in previous:
        touched.update(row['settings'])
        touched.add(NOTES[row['category']])
    for key in touched:
        if starting.get(key) == old.get(key):
            if key in base:
                starting[key] = copy.deepcopy(base[key])
            else:
                starting.pop(key, None)
    return apply_candidates(starting, candidates, selections)
