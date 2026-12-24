"""Validation of the code behind a scene and the closing checks."""
from copy import deepcopy
from pathlib import Path
from unittest import TestCase, main
import json

import codelm
import render

ROOT = Path(__file__).parent


class StoryTests(TestCase):
    def setUp(self):
        self.story = json.loads((ROOT/'examples/bonus.json').read_text(encoding='utf8'))

    def rejected(self, change):
        story = deepcopy(self.story)
        change(story)
        with self.assertRaises(ValueError):
            render.validate(story)

    def test_example_is_valid(self):
        render.validate(self.story)

    def test_checks_are_explicit(self):
        self.rejected(lambda s: s.pop('checks'))
        self.rejected(lambda s: s['checks'].append(s['checks'][0]))
        self.rejected(lambda s: s['checks'][0].update(kind='fine'))
        self.rejected(lambda s: s['checks'][0].update(target='missing'))
        self.rejected(lambda s: s['checks'][0].update(url='javascript:alert(1)'))
        render.validate(dict(self.story, checks=[]))

    def test_behavior_scenes(self):
        end = dict(label='File', name='a.mp4', tag='A')
        link = dict(title='Match?', link=dict(left=end, right=end, swap='B', result='broken', note='No match'),
                    beats=[dict(target='swap', say='Changed.'), dict(target='link', say='Broken.')])
        funnel = dict(title='Left', funnel=[dict(count=9, label='all'), dict(count=2, label='left')],
                      beats=[dict(target='2', say='Two remain.')])
        render.validate(dict(self.story, scenes=[link, funnel]))
        for scene, change in [
            (link, lambda s: s['link'].update(result='fine')),
            (link, lambda s: s['link'].pop('swap')),
            (link, lambda s: s['beats'].pop()),
            (link, lambda s: s.update(code='x', source='y')),
            (funnel, lambda s: s['funnel'][1].update(count=9)),
            (funnel, lambda s: s['beats'][0].update(target='3')),
        ]:
            broken = deepcopy(scene)
            change(broken)
            self.rejected(lambda s: s.update(scenes=[broken]))

    def test_problems_name_every_scene(self):
        story = deepcopy(self.story)
        story['scenes'][0].pop('title')
        story['scenes'][1]['detail']['panes'][0]['from'] = 'nowhere'
        with self.assertRaises(ValueError) as caught:
            render.validate(story)
        self.assertIn('Scene 1: ', str(caught.exception))
        self.assertIn("Scene 2: Set from", str(caught.exception))

    def test_details_need_code(self):
        self.rejected(lambda s: s['scenes'][1]['detail'].update(panes=[]))
        self.rejected(lambda s: s['scenes'][1]['detail']['panes'][0].pop('source'))

    def test_excerpts_match_the_files(self):
        items = self.story['checks'] + [p for s in self.story['scenes']
                                       for p in s.get('detail', {}).get('panes', [])]
        for item in items:
            name, lines = item['source'].split('  ·  ')
            span = [int(x) for x in lines.split('–')]
            first, last = span[0], span[-1]
            source = (ROOT/'examples'/name).read_text(encoding='utf8').splitlines()
            self.assertEqual(item['code'], '\n'.join(source[first-1:last]))


if __name__ == '__main__':
    main()
