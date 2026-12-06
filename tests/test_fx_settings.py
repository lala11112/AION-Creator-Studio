import json
import tempfile
import unittest
from pathlib import Path

from studio.server import Studio
from studio.store import Invalid


class FakeAI:
    provider = 'codex'

    def status(self):
        return {'available': True}


class FakeMedia:
    pass


class FakeYouTube:
    def status(self):
        return {'connected': False}


class FxSettingsTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name) / 'data'
        self.studio = Studio(self.root, ai=FakeAI(), media=FakeMedia(), youtube=FakeYouTube())
        self.addCleanup(self.studio.jobs.shutdown)

    def stored(self):
        return json.loads((self.root / 'settings.json').read_text(encoding='utf-8'))

    def test_fx_switches_are_saved_and_typed(self):
        self.studio.set_settings({'provider': 'codex'})
        self.assertNotIn('fxSound', self.stored())
        self.assertNotIn('fxScreen', self.studio.public_settings())
        saved = self.studio.set_settings({'provider': 'codex', 'fxSound': True})
        self.assertIs(saved['fxSound'], True)
        self.assertIs(self.studio.public_settings()['fxSound'], True)
        self.assertNotIn('fxScreen', saved)
        self.assertIs(self.stored()['fxSound'], True)
        with self.assertRaises(Invalid) as caught:
            self.studio.set_settings({'fxScreen': 'yes'})
        self.assertEqual(str(caught.exception), 'AI 꾸미기 설정을 확인해 주세요.')
        with self.assertRaises(Invalid):
            self.studio.set_settings({'fxSound': 1, 'expertMode': True})
        self.assertNotIn('fxScreen', self.stored())
        self.assertIs(self.stored()['fxSound'], True)
        self.assertNotIn('expertMode', self.stored())
        self.assertNotIn('fxScreen', self.studio.settings)
        saved = self.studio.set_settings({'fxSound': False, 'fxScreen': True})
        self.assertEqual((saved['fxSound'], saved['fxScreen']), (False, True))


if __name__ == '__main__':
    unittest.main()
