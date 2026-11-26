import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from studio.ai import AIError, AIService

FAKE_TEMPLATE = '''import sys, json
LOG = __LOG__
for line in sys.stdin:
    m = json.loads(line); method = m.get('method'); i = m.get('id'); p = m.get('params', {})
    if method == 'initialize': r = {'userAgent': 'codex/test'}
    elif method == 'account/read': r = {'account': {'type': 'chatgpt'}, 'requiresOpenaiAuth': False}
    elif method == 'model/list':
        open(LOG, 'a').write('model/list\\n')
        r = {'data': [
            {'id': 'gpt-6.1-sol', 'model': 'gpt-6.1-sol', 'displayName': 'GPT-6.1-Sol', 'isDefault': True, 'hidden': False},
            {'id': 'gpt-internal', 'model': 'gpt-internal', 'displayName': 'Hidden', 'isDefault': False, 'hidden': True},
            {'id': 'gpt-6-luna', 'model': 'gpt-6-luna', 'displayName': 'GPT-6 Luna', 'isDefault': False, 'hidden': False}]}
    elif method == 'thread/start':
        open(LOG, 'a').write('thread ' + str(p.get('model')) + '\\n')
        if p.get('model') == 'gpt-6-astra':
            print(json.dumps({'id': i, 'error': {'code': 400, 'message': 'model_not_found: The model does not exist or you do not have access to it.'}}), flush=True)
            continue
        r = {'thread': {'id': 't'}, 'model': p.get('model')}
    elif method == 'turn/start':
        print(json.dumps({'id': i, 'result': {'turn': {'id': 'u', 'status': 'inProgress'}}}), flush=True)
        result = {'description': 'A quiet desk', 'shotPrompt': 'Wide shot'}
        print(json.dumps({'method': 'item/completed', 'params': {'item': {'type': 'agentMessage', 'phase': 'final_answer', 'text': json.dumps(result)}}}), flush=True)
        print(json.dumps({'method': 'turn/completed', 'params': {'turn': {'id': 'u', 'status': 'completed'}}}), flush=True)
        continue
    else:
        continue
    print(json.dumps({'id': i, 'result': r}), flush=True)
'''


class CodexModelTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.log = self.root / 'calls.log'
        self.fake = self.root / 'fake_codex.py'
        self.fake.write_text(FAKE_TEMPLATE.replace('__LOG__', repr(str(self.log))), encoding='utf-8')
        self.real_popen = subprocess.Popen

    def tearDown(self):
        self.temp.cleanup()

    def service(self, **config):
        return AIService({'codexPath': sys.executable, 'timeout': 5, **config}, self.root)

    def launch(self, command, **kwargs):
        return self.real_popen([sys.executable, str(self.fake)], **kwargs)

    def calls(self):
        return self.log.read_text(encoding='utf-8').splitlines() if self.log.exists() else []

    def test_model_list_is_live_and_skips_hidden_models(self):
        with patch('studio.ai.subprocess.Popen', side_effect=self.launch):
            result = self.service(model='gpt-6-luna').list_models()
        self.assertEqual(result['defaultId'], 'gpt-6.1-sol')
        self.assertEqual([m['id'] for m in result['models']], ['gpt-6.1-sol', 'gpt-6-luna'])
        self.assertEqual(result['selected'], 'gpt-6-luna')
        self.assertEqual(result['models'][0]['label'], 'GPT-6.1-Sol')

    def test_account_default_is_resolved_to_explicit_id_at_call_time(self):
        with patch('studio.ai.subprocess.Popen', side_effect=self.launch):
            service = self.service(model='')
            text = service.structured('Return JSON for a planning test.')
        self.assertEqual(text, {'description': 'A quiet desk', 'shotPrompt': 'Wide shot'})
        self.assertIn('thread gpt-6.1-sol', self.calls())

    def test_saved_model_is_always_sent_explicitly(self):
        with patch('studio.ai.subprocess.Popen', side_effect=self.launch):
            self.service(model='gpt-6-luna').structured('Return JSON.')
        self.assertIn('thread gpt-6-luna', self.calls())
        self.assertFalse(any(c == 'thread None' for c in self.calls()))

    def test_rejected_model_is_korean_coded_and_never_auto_switched(self):
        with patch('studio.ai.subprocess.Popen', side_effect=self.launch):
            with self.assertRaises(AIError) as caught:
                self.service(model='gpt-6-astra').structured('Return JSON.')
        self.assertEqual(caught.exception.code, 'model_rejected')
        self.assertEqual(caught.exception.model, 'gpt-6-astra')
        self.assertIn('gpt-6-astra', str(caught.exception))
        self.assertIn('AI 연결에서 다른 모델을 골라 주세요', str(caught.exception))
        thread_calls = [c for c in self.calls() if c.startswith('thread ')]
        self.assertEqual(thread_calls, ['thread gpt-6-astra'])

    def test_invalid_model_string_is_refused_before_any_call(self):
        with patch('studio.ai.subprocess.Popen', side_effect=self.launch):
            with self.assertRaises(AIError) as caught:
                self.service(model='../../config').structured('Return JSON.')
        self.assertEqual(caught.exception.code, 'model_invalid')
        self.assertEqual(self.calls(), [])


if __name__ == '__main__':
    unittest.main()
