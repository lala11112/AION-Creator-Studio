import json
import tempfile
import threading
import unittest
from pathlib import Path

from studio.store import ProjectStore, Invalid, Conflict
from studio.planning import PlanningStore, build_packet, parse_reply
from studio.fonts import font_catalog, font_file, validate_font
from studio.server import Studio


class PlanningTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.store = ProjectStore(Path(self.tmp.name))
        self.p = self.store.create('기획', 'script')
        self.chat = PlanningStore(self.store)

    def test_exact_packet_and_explicit_size_error(self):
        packet = build_packet('제목을 같이 정하자', '원문 그대로', [])
        self.assertIn('원문 그대로', packet)
        self.assertLessEqual(len(packet), 6000)
        with self.assertRaises(Invalid):
            build_packet('a', '가' * 6000, [])

    def test_reply_validates_without_inventing_draft(self):
        self.assertEqual(parse_reply('일단 목표를 정해요')['draft'], '')
        result = parse_reply('```json\n{"reply":"제안입니다","draft":"# 기획\\n원문"}\n```')
        self.assertEqual(result['draft'], '# 기획\n원문')
        with self.assertRaises(Invalid):
            parse_reply('{"reply":4,"draft":[]}')

    def test_chat_persists_and_recovers_interrupted_turn(self):
        message = self.chat.begin(self.p['id'], 'codex', '기획하자', '', None)
        self.assertEqual(message['status'], 'pending')
        recovered = PlanningStore(self.store)
        messages = recovered.read(self.p['id'])['messages']
        self.assertEqual(messages[0]['text'], '기획하자')
        self.assertEqual(messages[1]['status'], 'interrupted')

    def test_one_pending_turn_and_invalid_provider(self):
        with self.assertRaises(Invalid):
            self.chat.begin(self.p['id'], 'api', 'hello', '', None)
        self.chat.begin(self.p['id'], 'claude', 'hello', '', None)
        with self.assertRaises(Conflict):
            self.chat.begin(self.p['id'], 'codex', 'second', '', None)

    def test_finished_turn_keeps_document_unchanged(self):
        before = self.store.get(self.p['id'])
        message = self.chat.begin(self.p['id'], 'codex', 'hello', '', None)
        self.chat.finish(self.p['id'], message['id'], {'reply':'답변','draft':'# 초안'}, {'model':'test'})
        self.assertEqual(self.store.get(self.p['id']), before)
        self.assertEqual(self.chat.read(self.p['id'])['messages'][-1]['draft'], '# 초안')

    def test_only_successful_proposal_can_apply(self):
        message = self.chat.begin(self.p['id'], 'gemini', 'hello', '', None)
        with self.assertRaises(Invalid):
            self.chat.proposal(self.p['id'], message['id'])
        self.chat.fail(self.p['id'], message['id'], '취소됨', cancelled=True)
        self.assertEqual(self.chat.read(self.p['id'])['messages'][-1]['status'], 'cancelled')

    def test_apply_preserves_original_and_rejects_stale_document(self):
        app = Studio(Path(self.tmp.name))
        self.addCleanup(app.jobs.shutdown)
        original = app.import_brief(self.p['id'], {'name':'원본.md','text':'사용자 원문'})
        message = app.planning.begin(self.p['id'], 'codex','정리해줘','packet',original['brief']['id'])
        app.planning.finish(self.p['id'], message['id'], {'reply':'초안','draft':'제안 원문'}, {})
        changed = app.apply_planning(self.p['id'], {'messageId':message['id'],'text':'사용자가 수정한 초안'})
        self.assertEqual(changed['brief']['text'], '사용자가 수정한 초안')
        self.assertEqual(changed['briefHistory'][-1]['text'], '사용자 원문')
        with self.assertRaises(Conflict):
            app.apply_planning(self.p['id'], {'messageId':message['id'],'text':'덮어쓰기 시도'})

    def test_ui_font_is_validated_without_modifying_project_font(self):
        app = Studio(Path(self.tmp.name))
        self.addCleanup(app.jobs.shutdown)
        before = app.store.get(self.p['id'])
        app.set_settings({'uiFontFamily':'Pretendard','chatProvider':'claude'})
        self.assertEqual(app.store.get(self.p['id']), before)
        with self.assertRaises(Invalid):
            app.set_settings({'uiFontFamily':'some unavailable font'})

    def test_edited_proposals_survive_switching_and_archive(self):
        first = self.chat.begin(self.p['id'], 'codex', 'first', 'packet', None)
        self.chat.finish(self.p['id'], first['id'], {'reply':'답변','draft':'원래 초안1'}, {})
        second = self.chat.begin(self.p['id'], 'codex', 'second', 'packet', None)
        self.chat.finish(self.p['id'], second['id'], {'reply':'답변','draft':'원래 초안2'}, {})
        self.chat.scratch(self.p['id'], {'text':'','selected':first['id'],'draft':'내가 수정한 첫 초안'})
        self.chat.scratch(self.p['id'], {'text':'','selected':second['id'],'draft':'내가 수정한 둘째 초안'})
        messages = self.chat.read(self.p['id'])['messages']
        self.assertEqual(messages[1].get('editedDraft'), '내가 수정한 첫 초안')
        archived = self.chat.archive(self.p['id'])['archives'][-1]['messages']
        self.assertEqual(archived[1].get('editedDraft'), '내가 수정한 첫 초안')
        self.assertEqual(archived[3].get('editedDraft'), '내가 수정한 둘째 초안')
        self.assertEqual(archived[1]['draft'], '원래 초안1')


class FontTests(unittest.TestCase):
    def test_bundled_font_is_available_and_resolved(self):
        self.assertIn('Pretendard', [f['family'] for f in font_catalog()])
        self.assertTrue(font_file('Pretendard').is_file())
        self.assertEqual(validate_font('Pretendard'), 'Pretendard')

    def test_caption_font_injection_and_unknown_font_rejected(self):
        for value in ['Fake Font Unknown 333', 'Pretendard\nDialogue: bad', '../secret', 'a,b']:
            with self.assertRaises(Invalid):
                validate_font(value)

if __name__ == '__main__':
    unittest.main()
