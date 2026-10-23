import copy
import hashlib
import importlib
import importlib.util
import unittest
import tempfile
import threading
import time
from pathlib import Path

from studio.store import DEFAULT_STYLE, Invalid


class BriefRulesTest(unittest.TestCase):
    def module(self):
        self.assertIsNotNone(importlib.util.find_spec('studio.brief'), 'Document style feature is not implemented')
        return importlib.import_module('studio.brief')

    def test_document_keeps_exact_text_and_hash(self):
        text = '  자막은 짧게.\n원문을 바꾸지 마세요.\n'
        document = self.module().document_snapshot('채널.md', text)
        self.assertEqual(document['text'], text)
        self.assertEqual(document['sha256'], hashlib.sha256(text.encode('utf-8')).hexdigest())

    def test_empty_or_oversized_document_is_rejected(self):
        for text in ('  ', '가' * 20001):
            with self.assertRaises(Invalid):
                self.module().document_snapshot('기획.md', text)

    def test_missing_quote_is_not_claimed_as_document_evidence(self):
        module = self.module()
        doc = module.document_snapshot('기획.md', '이번에는 기둥을 배치한다.')
        rows = module.validated_candidates(doc, {'candidates': [{'category': 'caption', 'rule': '짧은 자막', 'quote': '자막은 짧게', 'settings': {}}]})
        self.assertEqual(rows[0]['evidence'], 'inferred')
        self.assertEqual(rows[0]['quote'], '')
        self.assertEqual(rows[0]['status'], 'pending')

    def test_only_confirmed_selection_changes_style_and_original_is_preserved(self):
        module = self.module()
        doc = module.document_snapshot('기획.md', '자막은 노란색. 말투는 존댓말.')
        candidates = module.validated_candidates(doc, {'candidates': [
            {'category': 'caption', 'rule': '노란 자막', 'quote': '자막은 노란색.', 'settings': {'captionColor': '#ffd35a'}},
            {'category': 'tone', 'rule': '존댓말', 'quote': '말투는 존댓말.', 'settings': {}}]})
        before = copy.deepcopy(candidates)
        result = module.apply_candidates(DEFAULT_STYLE, candidates, [{'id': candidates[0]['id'], 'rule': '노란 자막 유지'}])
        self.assertEqual(result['style']['captionColor'], '#ffd35a')
        self.assertNotIn('존댓말', result['style'].get('referenceNotes', ''))
        self.assertEqual(result['approved'][0]['rule'], '노란 자막 유지')
        self.assertEqual(candidates, before)
        self.assertEqual(DEFAULT_STYLE['captionColor'], '#ffffff')

    def test_unselected_rules_never_apply_and_unknown_selection_rejected(self):
        module = self.module()
        result = module.apply_candidates(DEFAULT_STYLE, [], [])
        self.assertEqual(result['style'], DEFAULT_STYLE)
        with self.assertRaises(Invalid):
            module.apply_candidates(DEFAULT_STYLE, [], [{'id': 'missing', 'rule': 'rule'}])

    def test_model_cannot_override_unrelated_engine_settings(self):
        module = self.module()
        doc = module.document_snapshot('메모.md', '자막은 아래에.')
        rows = module.validated_candidates(doc, {'candidates': [{'category': 'caption', 'rule': '아래 자막', 'quote': '자막은 아래에.', 'settings': {'captionPosition': 'bottom', 'outputWidth': 999999, 'originalVolume': 0}}]})
        self.assertEqual(rows[0]['settings'], {'captionPosition': 'bottom'})
        with self.assertRaises(Invalid):
            module.validated_candidates(doc, {'candidates': [{'category': 'caption', 'rule': '자막', 'quote': '', 'settings': {'fontSize': -1}}]})


class BriefFlowTest(unittest.TestCase):
    def setUp(self):
        from studio.server import Studio
        self.temp = tempfile.TemporaryDirectory()
        self.studio = Studio(Path(self.temp.name), ai=object(), media=object(), youtube=object())
        self.project = self.studio.store.create('검증', 'script')

    def tearDown(self):
        self.studio.jobs.shutdown()
        self.temp.cleanup()

    def test_general_project_save_cannot_rewrite_document_evidence(self):
        p = self.studio.import_brief(self.project['id'], {'name':'문서.md','text':'자막은 노란색.'})
        p['brief']['text'] = '위조된 원문'
        saved = self.studio.store.save(p['id'], p, p['revision'])
        self.assertEqual(saved['brief']['text'], '자막은 노란색.')

    def test_unchecking_previously_applied_candidate_restores_base_style(self):
        from studio.brief import validated_candidates
        p = self.studio.import_brief(self.project['id'], {'name':'문서.md','text':'자막은 노란색.'})
        rows = validated_candidates(p['brief'], {'candidates':[{'category':'caption','rule':'노란 자막','quote':'자막은 노란색.','settings':{'captionColor':'#ffcc00'}}]})
        self.studio.store.mutate(p['id'], lambda q:q['brief'].update(candidates=rows))
        applied = self.studio.approve_style(p['id'], {'documentId':p['brief']['id'],'selections':[{'id':rows[0]['id']}]})
        self.assertEqual(applied['style']['captionColor'], '#ffcc00')
        cleared = self.studio.approve_style(p['id'], {'documentId':p['brief']['id'],'selections':[]})
        self.assertEqual(cleared['style']['captionColor'], '#ffffff')
        self.assertNotIn('노란 자막', cleared['style'].get('captionNotes',''))

    def test_late_ai_result_cannot_replace_a_new_document(self):
        started, release = threading.Event(), threading.Event()
        class SlowAI:
            def extract_style(self, document, **kwargs):
                started.set()
                release.wait(5)
                return []
        self.studio.ai = SlowAI()
        p = self.studio.import_brief(self.project['id'], {'name':'첫 문서.md','text':'첫 문서 원문'})
        job = self.studio.project_job(p['id'], 'style-extract', {})
        self.assertTrue(started.wait(2))
        try:
            latest = self.studio.import_brief(p['id'], {'name':'다음 문서.md','text':'다음 문서 원문'})
        finally:
            release.set()
        for _ in range(100):
            result = self.studio.jobs.get(job['id'])
            if result['status'] not in ('queued','running'): break
            time.sleep(.01)
        self.assertEqual(result['status'], 'failed')
        self.assertEqual(self.studio.store.get(p['id'])['brief']['id'], latest['brief']['id'])

    def test_approving_unrelated_rule_preserves_direct_font_adjustment(self):
        from studio.brief import validated_candidates
        p = self.studio.import_brief(self.project['id'], {'name':'문서.md','text':'말투는 존댓말.'})
        rows = validated_candidates(p['brief'], {'candidates':[{'category':'tone','rule':'존댓말','quote':'말투는 존댓말.','settings':{}}]})
        def manual(q):
            q['brief']['candidates']=rows
            q['style']['fontSize']=64
        self.studio.store.mutate(p['id'], manual)
        saved=self.studio.approve_style(p['id'], {'documentId':p['brief']['id'],'selections':[{'id':rows[0]['id']}]})
        self.assertEqual(saved['style']['fontSize'],64)

    def test_removing_rule_preserves_later_manual_override_of_its_color(self):
        from studio.brief import validated_candidates
        p=self.studio.import_brief(self.project['id'], {'name':'문서.md','text':'자막은 노란색.'})
        rows=validated_candidates(p['brief'],{'candidates':[{'category':'caption','rule':'노란색','quote':'자막은 노란색.','settings':{'captionColor':'#ffcc00'}}]})
        self.studio.store.mutate(p['id'],lambda q:q['brief'].update(candidates=rows))
        self.studio.approve_style(p['id'],{'documentId':p['brief']['id'],'selections':[{'id':rows[0]['id']}]})
        self.studio.store.mutate(p['id'],lambda q:q['style'].update(captionColor='#88aaff'))
        saved=self.studio.approve_style(p['id'],{'documentId':p['brief']['id'],'selections':[]})
        self.assertEqual(saved['style']['captionColor'],'#88aaff')


if __name__ == '__main__':
    unittest.main()
