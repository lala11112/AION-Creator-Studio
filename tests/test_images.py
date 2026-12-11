"""The picture model: one choice for the whole app, Nano Banana 3 until another is picked, each asked in its own words."""
import tempfile
import unittest
from pathlib import Path

from studio import images
from studio.server import Studio
from studio.store import Invalid

try:
    from ai_fixture import legacy_settings
except ImportError:  # run as tests.test_images
    from tests.ai_fixture import legacy_settings


class FakeAI:
    provider = 'codex'

    def status(self):
        return {'available': True}


class FakeMedia:
    ffmpeg = __file__
    config = {}


class FakeYouTube:
    def status(self):
        return {'connected': False}


class ImageModelTests(unittest.TestCase):
    def test_nano_banana_3_draws_until_another_is_chosen(self):
        self.assertEqual(images.DEFAULT, 'google/nano-banana-3')
        for settings in ({}, None, {'imageModel': ''}, {'imageModel': 'fal-ai/retired-model'}):
            self.assertEqual(images.chosen(settings), images.DEFAULT, settings)
        self.assertEqual(images.chosen({'imageModel': 'fal-ai/nano-banana-pro'}), 'fal-ai/nano-banana-pro')
        self.assertEqual((images.price({}), images.name({})), (.05, 'Nano Banana 3'))

    def test_the_list_starts_with_the_default_and_every_price_is_whole_cents(self):
        listed = images.listing()
        self.assertEqual(listed[0]['id'], images.DEFAULT)
        self.assertEqual([item['default'] for item in listed].count(True), 1)
        for item in listed:
            self.assertEqual(round(item['usd'], 2), item['usd'])
            self.assertTrue(item['name'] and item['maker'] and item['note'])

    def test_each_family_is_asked_in_its_own_words(self):
        for model in images.MODELS:
            for aspect in images.ASPECTS:
                payload = images.payload(model, '붉은 도리이', aspect)
                self.assertEqual(payload['prompt'], '붉은 도리이')
                family = images.MODELS[model]['family']
                if family == 'gpt':
                    size = payload['image_size']
                    self.assertEqual((size['width'] % 16, size['height'] % 16), (0, 0))
                    self.assertTrue(655_360 <= size['width'] * size['height'] <= 8_294_400)
                    width, height = (int(part) for part in aspect.split(':'))
                    self.assertAlmostEqual(size['width'] / size['height'], width / height, places=2)
                else:
                    self.assertEqual(payload['aspect_ratio'], aspect)
                    self.assertEqual(payload['resolution'], '1k' if family == 'flux' else '1K')
        with self.assertRaises(Invalid):
            images.payload('fal-ai/unknown', 'x', '1:1')
        with self.assertRaises(ValueError):
            images.payload(images.DEFAULT, 'x', '9:16')


class ImageSettingTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        legacy_settings(Path(self.temp.name) / 'data')
        self.studio = Studio(Path(self.temp.name) / 'data', ai=FakeAI(), media=FakeMedia(), youtube=FakeYouTube())
        self.addCleanup(self.studio.jobs.shutdown)

    def test_the_settings_say_which_model_draws_and_offer_the_others(self):
        shown = self.studio.public_settings()
        self.assertEqual(shown['imageModel'], images.DEFAULT)      # nothing saved: the default
        self.assertEqual([item['id'] for item in shown['imageModels']], list(images.MODELS))
        saved = self.studio.set_settings({'provider': 'codex', 'imageModel': 'openai/gpt-image-2.6/flare/text-to-image'})
        self.assertEqual(saved['imageModel'], 'openai/gpt-image-2.6/flare/text-to-image')
        reopened = Studio(Path(self.temp.name) / 'data', ai=FakeAI(), media=FakeMedia(), youtube=FakeYouTube())
        self.addCleanup(reopened.jobs.shutdown)
        self.assertEqual(reopened.public_settings()['imageModel'], 'openai/gpt-image-2.6/flare/text-to-image')
        # Saving other settings keeps the choice.
        self.assertEqual(self.studio.set_settings({'provider': 'codex', 'expertMode': True})['imageModel'],
                         'openai/gpt-image-2.6/flare/text-to-image')
        with self.assertRaises(Invalid):
            self.studio.set_settings({'provider': 'codex', 'imageModel': 'google/nano-banana'})


if __name__ == '__main__':
    unittest.main()
