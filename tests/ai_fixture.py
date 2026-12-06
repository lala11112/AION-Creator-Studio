"""Test helpers for the AI choice: an earlier user's settings, and a fake AI that starts no process."""
import copy
import json
from pathlib import Path


def legacy_settings(root):
    """Settings of a user from before the AI choice (a file without 'ai'): text by Codex, the game by Claude Code.
    Written before Studio is made, so a test keeps the behaviour it checked before."""
    root = Path(root)
    root.mkdir(parents=True, exist_ok=True)
    (root / 'settings.json').write_text(json.dumps({'provider': 'codex'}), encoding='utf-8')


def ready(ai):
    return {'status': 'ready', 'message': '', 'checkedAt': None, 'apiMode': False, 'models': [], 'efforts': [],
            'freeModel': ai == 'claude'}


class FakeAI:
    """ai_router.FAKE: records every call and answers with the given text (or raises the given error)."""

    def __init__(self, answer=None, error=None, statuses=None):
        self.answer, self.error, self.statuses = answer, error, statuses or {}
        self.calls, self.prompts, self.received, self.checks = [], [], [], []

    def text(self, ai, part, prompt, *, model, effort, output, progress, cancel):
        self.calls.append((ai, part))
        self.prompts.append(prompt)
        self.received.append({'ai': ai, 'part': part, 'model': model, 'effort': effort, 'output': output})
        if self.error:
            raise self.error
        answer = self.answer(prompt) if callable(self.answer) else self.answer
        return copy.deepcopy(answer)

    def check(self, ai):
        self.checks.append(ai)
        return {**ready(ai), 'status': self.statuses.get(ai, 'ready')}
