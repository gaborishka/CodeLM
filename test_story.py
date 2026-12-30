"""Validation of the code behind a scene and the closing checks."""
from copy import deepcopy
from pathlib import Path
from unittest import TestCase, main, mock
import contextlib
import io
import json
import os
import tempfile

import codelm
import evidence
import film
import render

ROOT = Path(__file__).parent


class StoryTests(TestCase):
    def setUp(self):
        self.source = json.loads((ROOT/'test_story.json').read_text(encoding='utf8'))
        self.story = render.compile_story(self.source, ROOT, evidence.Repo(ROOT))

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
        self.assertIn("Scene 2: from of the pane", str(caught.exception))

    def compiled(self, change, repo=evidence.Repo(ROOT)):
        story = deepcopy(self.source)
        change(story)
        data = render.compile_story(story, ROOT/'examples', repo)
        render.validate(data)
        return data

    def test_one_check_shows_every_problem(self):
        def spoil(story):
            story['scenes'][1]['at'] = 'nope.py:1'
            story['scenes'][1]['detail']['panes'][0]['at'] = 'examples/bonus.py:1-99'
            story['scenes'][2]['beats'][0].pop('say')
            story['scenes'][3]['beats'][0]['target'] = 'NOPE'
            story['checks'][0]['kind'] = 'nope'
        with self.assertRaises(ValueError) as caught:
            self.compiled(spoil)
        for part in ('Scene 2: nope.py is not', 'Scene 2: Now: ', 'Scene 3: Missing text in say',
                     "Scene 4: 'NOPE' is not in examples/bonus.py:22-23", 'Check 1: Choose assumption'):
            self.assertIn(part, str(caught.exception))

    def test_misspelled_fields_are_refused(self):
        for change in (lambda s: s.update(chekcs=[]), lambda s: s['scenes'][1].update(detial={}),
                       lambda s: s['scenes'][1]['beats'][0].update(spken='x'), lambda s: s['scenes'][1]['detail'].update(wy='x'),
                       lambda s: s['scenes'][1]['detail']['panes'][0].update(form='x'), lambda s: s['checks'][0].update(link='x')):
            with self.assertRaisesRegex(ValueError, 'unknown field'):
                self.compiled(change)

    def test_wrong_types_are_explained(self):
        for value in (5, None, 'x', [], [5], {}, {'a': 5}):
            for change in (lambda s: s.update(scenes=value), lambda s: s['scenes'].append(value), lambda s: s.update(checks=[value]),
                           lambda s: s['scenes'][1].update(beats=value), lambda s: s['scenes'][1].update(detail=value),
                           lambda s: s['scenes'][1]['detail'].update(panes=value), lambda s: s['scenes'][1].update(at=value),
                           lambda s: s['scenes'].append(dict(title='F', flow=value)), lambda s: s.update(title=[value], lang=value)):
                with self.subTest(value=value), self.assertRaises(ValueError):
                    self.compiled(change)

    def test_proof_behind_one_line_is_quoted_too(self):
        def put(at):
            return lambda s: s['scenes'][1]['beats'][0].update(detail=dict(panes=[dict(label='Here', at=at)]))
        beat = self.compiled(put('examples/bonus.py:31'))['scenes'][1]['beats'][0]
        self.assertIn('db', beat['detail']['panes'][0]['code'])
        with self.assertRaisesRegex(ValueError, 'nope.py is not in this repository'):
            self.compiled(put('nope.py:999'))

    def test_the_author_says_what_a_story_without_git_is(self):
        story = dict(title='Old', revision='1', evidence='Not run', checks=[], system=True, scenes=[
            dict(title='Line', source='a.py · 1', code='x = 1', beats=[dict(target='x', say='One.')])])
        with self.assertRaisesRegex(ValueError, 'omits'):
            render.compile_story(story, ROOT, None)
        self.assertTrue(render.compile_story(dict(story, omits='The rest.'), ROOT, None)['system'])

    def test_secrets_are_refused_in_every_text(self):
        for key in ('AKIA' + 'A'*16, 'sk_live_' + 'a1'*10, 'glpat-' + 'a1'*10):
            with self.assertRaisesRegex(ValueError, 'looks like'):
                self.compiled(lambda s: s['scenes'][0]['beats'][0].update(say=f'The key is {key}.'))

    def test_a_secret_is_located_in_the_words_of_the_story(self):
        with self.assertRaisesRegex(ValueError, 'scenes 1 beats 1 say, line 1 looks like an AWS key'):
            self.compiled(lambda s: s['scenes'][0]['beats'][0].update(say='The key is AKIA' + 'A'*16))

    def test_resolved_is_not_text(self):
        def change(value):
            return lambda s: next(x for x in s['scenes'] if 'tickets' in x).update(resolved=value)
        with self.assertRaisesRegex(ValueError, 'without quotes'):
            self.compiled(change('false'))
        self.compiled(change(False))

    def test_spoken_numbers_are_understood(self):
        self.assertEqual(list(render.spelled("Nine hundred of thirty-two million rows, one of them twenty and forty.")),
                         [("nine hundred", 900), ("thirty-two million", 32000000), ("twenty", 20), ("forty", 40)])
        self.assertTrue(render.near(32000000, "rows=31,739,222"))
        self.assertFalse(render.near(900, "took 90 ms and 9000"))

    def test_only_a_codelm_page_is_written_over(self):
        with tempfile.TemporaryDirectory() as folder:
            page = Path(folder)/"page.html"
            for text in ("<p>Mine</p>", "const data=[1]", "const data={bad", 'const data={"scenes": []}'):
                page.write_text(text, encoding="utf8")
                with self.subTest(text), self.assertRaisesRegex(ValueError, "not a CodeLM page"):
                    render.page_data(page)
            clip = Path(folder)/"film.mp4"
            clip.write_bytes(b"\0\0\0\x20ftypisom")
            self.assertTrue(film.earlier(clip))
            clip.write_bytes(b"my own notes")
            self.assertFalse(film.earlier(clip))

    def test_a_page_made_again_without_a_log_says_that_its_count_is_older(self):
        with tempfile.TemporaryDirectory() as temp:
            story, page = Path(temp)/"story.json", Path(temp)/"page.html"
            story.write_text(json.dumps(dict(title="Old", lang="en-US", revision="a → b", evidence="Not run", checks=[], scenes=[
                dict(title="Line", source="a.py · 1", code="x = 1", beats=[dict(target="x", say="One.")])])), encoding="utf8")
            with mock.patch.dict(os.environ), contextlib.redirect_stdout(io.StringIO()):
                for name in ("CLAUDE_CODE_SESSION_ID", "CODEX_THREAD_ID"):
                    os.environ.pop(name, None)
                spent = dict(written=1, read=2, chat=9, again=3)
                with mock.patch.object(render.usage, "spent", return_value=spent):
                    render.main([str(story), str(page), "--provider", "system"])
                self.assertEqual(render.page_data(page)["usage"], spent)
                render.main([str(story), str(page), "--provider", "system", "--replace"])
                self.assertEqual(render.page_data(page)["usage"], dict(spent, carried=True))
                # A page from before the chat was kept apart has a number that means something else.
                page.write_text(page.read_text(encoding="utf8").replace('"chat": 9, ', "").replace('"chat":9,', ""), encoding="utf8")
                self.assertNotIn("chat", render.page_data(page)["usage"])
                render.main([str(story), str(page), "--provider", "system", "--replace"])
            self.assertIsNone(render.page_data(page)["usage"])

    def test_details_need_code(self):
        self.rejected(lambda s: s['scenes'][1]['detail'].update(panes=[]))
        self.rejected(lambda s: s['scenes'][1]['detail']['panes'][0].pop('source'))

    def test_stories_with_typed_code_still_work(self):
        story = dict(title='Old', lang='en-US', revision='a → b', evidence='Not run', checks=[], scenes=[
            dict(title='Line', source='a.py · 1', code='x = 1', beats=[dict(target='x', say='One.')])])
        data = render.compile_story(story, ROOT, None)
        render.validate(data)
        self.assertFalse(data['system'])

    def test_only_the_author_must_write_english(self):
        scene = self.story['scenes'][1]
        scene.update(code=scene['code']+'  # Готово')
        render.validate(self.story)
        self.rejected(lambda s: s['scenes'][1]['beats'][0].update(say='Готово.'))

    def test_typed_secrets_are_refused(self):
        key = 'AKIA' + 'A'*16
        with self.assertRaisesRegex(ValueError, 'looks like an AWS key') as caught:
            render.excerpt(dict(source='a.py · 1', code=f'key = "{key}"'))
        self.assertNotIn(key, str(caught.exception))


if __name__ == '__main__':
    main()
