import unittest

from studio.recipe import FUN_IDS, actual_mix, load_library, validate_recipe
from studio.store import Invalid


def recipe(**changes):
    value = {'skeleton': 'try_fail',
             'fun': {'laugh': 45, 'tension': 25, 'achieve': 20, 'empathy': 10, 'learn': 0},
             'principles': {'value_turn': 'strong'},
             'techniques': ['cold_open', 'silence_cut']}
    value.update(changes)
    return value


class RecipeTest(unittest.TestCase):
    def setUp(self):
        self.lib = load_library()

    def test_library_matches_plan(self):
        self.assertEqual([s['id'] for s in self.lib['skeletons']], ['try_fail', 'three_act', 'kishotenketsu', 'story_circle'])
        self.assertEqual([p['id'] for p in self.lib['principles']], ['value_turn', 'but_therefore', 'setup_payoff', 'desire_choice'])
        self.assertEqual(tuple(f['id'] for f in self.lib['fun']), FUN_IDS)
        self.assertEqual([t['id'] for t in self.lib['techniques']],
                         ['cold_open', 'pattern_break', 'split_compare', 'silence_cut', 'reaction_cut'])
        self.assertEqual({p['id']: p['skeleton'] for p in self.lib['presets']},
                         {'variety': 'try_fail', 'achievement': 'three_act', 'tension': 'three_act',
                          # two moods for footage that is not a game: teaching something, everyday stories
                          'explain': 'three_act', 'everyday': 'kishotenketsu'})
        for preset in self.lib['presets']:
            self.assertEqual(sum(preset['fun'].values()), 100)
        self.assertEqual(self.lib['presets'][0]['fun'], {'laugh': 50, 'tension': 25, 'achieve': 15, 'empathy': 10, 'learn': 0})

    def test_validate_accepts_preset_and_fills_principles(self):
        value = validate_recipe(recipe(), self.lib)
        self.assertEqual(value['principles'], {'value_turn': 'strong', 'but_therefore': 'mid',
                                               'setup_payoff': 'mid', 'desire_choice': 'mid'})
        self.assertEqual(value['fun']['laugh'], 45)
        self.assertEqual(value['techniques'], ['cold_open', 'silence_cut'])
        self.assertIsNone(value['presetId'])

    def test_validate_rejects_bad_sum(self):
        with self.assertRaises(Invalid) as caught:
            validate_recipe(recipe(fun={'laugh': 44, 'tension': 25, 'achieve': 20, 'empathy': 10, 'learn': 0}), self.lib)
        self.assertIn('합이 100', str(caught.exception))

    def test_validate_rejects_unknown_ids(self):
        bad = [recipe(skeleton='hero'),
               recipe(principles={'value_turn': 'max'}),
               recipe(principles={'twist': 'mid'}),
               recipe(techniques=['jump_cut']),
               recipe(fun={'laugh': 110, 'tension': -10, 'achieve': 0, 'empathy': 0, 'learn': 0}),
               recipe(fun={'laugh': 45.5, 'tension': 24.5, 'achieve': 20, 'empathy': 10, 'learn': 0}),
               recipe(fun={'laugh': 100})]
        for value in bad:
            with self.assertRaises(Invalid, msg=value):
                validate_recipe(value, self.lib)

    def test_actual_mix_by_duration(self):
        scenes = [{'mainFun': 'laugh', 'duration': 30}, {'mainFun': 'tension', 'duration': 10}, {'duration': 5}]
        self.assertEqual(actual_mix(scenes), {'laugh': 75, 'tension': 25, 'achieve': 0, 'empathy': 0, 'learn': 0})
        self.assertEqual(actual_mix([{'duration': 5}]), dict.fromkeys(FUN_IDS, 0))
        thirds = actual_mix([{'mainFun': f, 'duration': 1} for f in ('laugh', 'tension', 'achieve')])
        self.assertEqual(sum(thirds.values()), 100)


if __name__ == '__main__':
    unittest.main()
