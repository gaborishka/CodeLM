"""Token counts come from the agent's own log, and only from what the work on the story added to it."""
from pathlib import Path
from unittest import TestCase, main
import json
import tempfile

import codelm
import usage

SID = "11111111-2222-3333-4444-555555555555"


def when(n):
    return f"2030-01-01T00:00:{n:02d}.000Z"


def said(n, name, out, fresh, again, **call):
    content = [dict(type="tool_use", name="Agent" if "prompt" in call else "Bash", input=call)] if call else [dict(type="text", text="Fine")]
    return dict(type="assistant", timestamp=when(n), message=dict(id=name, content=content, usage=dict(
        output_tokens=out, input_tokens=fresh, cache_creation_input_tokens=0, cache_read_input_tokens=again)))


def asked(n, text):
    return dict(type="user", timestamp=when(n), message=dict(content=text))


def write(path, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(map(json.dumps, rows))+"\n{\"cut off", encoding="utf8")


class UsageTests(TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name)
        self.story = self.home/"work/refund/story.json"
        self.env = dict(CLAUDE_CONFIG_DIR=str(self.home/"claude"), CLAUDE_CODE_SESSION_ID=SID)
        self.log = self.home/f"claude/projects/x/{SID}.jsonl"

    def test_only_new_text_in_turns_about_the_story_counts(self):
        write(self.log, [
            asked(1, "Fix the bug"), said(2, "a", 1000, 1000, 1000, command="pytest"),
            asked(3, "Explain it"), said(4, "b", 10, 200, 3000, file_path="skills/explain/SKILL.md"),       # 3200 were in the chat before.
            said(5, "c", 30, 410, 3200, file_path=str(self.story)), said(5, "c", 50, 410, 3200, command="render"),
            asked(7, "Thanks. Now something else"), said(8, "d", 9000, 9000, 9000, command="ls")])
        write(self.log.with_suffix("")/"subagents/agent-1.jsonl", [asked(5, "Read this"), said(5, "h", 7, 70, 0, command="cat app.py"), said(5, "h2", 3, 30, 77)])
        write(self.log.with_suffix("")/"subagents/agent-2.jsonl", [asked(8, "Other"), said(9, "i", 5000, 5000, 0, command="cat app.py")])
        # The helper starts with 70 tokens of instructions and then reads 30.
        self.assertEqual(usage.spent(self.story, env=self.env), dict(written=70, read=430, chat=280, again=6277))

    def test_the_length_of_the_chat_does_not_change_the_count(self):
        """The same work in a new chat, in a long one, and in one whose cache ran out."""
        for before, lost in ((100, False), (300000, False), (300000, True)):
            def step(n, name, out, total, fresh, **call):
                return said(n, name, out, total if lost else fresh, 0 if lost else total-fresh, **call)
            write(self.log, [asked(1, "Explain"), step(2, "a", 10, before, 5, file_path="skills/explain/SKILL.md"),
                             step(3, "b", 20, before+510, 510, file_path=str(self.story)), step(4, "c", 30, before+530+70, 90, command=f"render.py {self.story}")])
            found = usage.spent(self.story, env=self.env)
            self.assertEqual((found["written"], found["read"]), (60, 570), (before, lost))

    def test_other_work_in_the_same_turn_stays_out(self):
        write(self.log, [
            asked(1, "Explain it, then fix the build"), said(2, "a", 1, 100, 0, file_path="skills/explain/SKILL.md"), said(3, "b", 1, 10, 101, command=f"render.py {self.story}"),
            said(4, "c", 5000, 5000, 111, command="make"), asked(5, "Fix the bug, then change the page"), said(6, "d", 7000, 7000, 0, command="pytest"),
            said(7, "e", 2, 10, 14000, file_path=str(self.story)), said(8, "f", 3, 5, 14012, command="render")])
        found = usage.spent(self.story, env=self.env)
        self.assertEqual((found["written"], found["read"]), (7, 15), found)

    def test_a_finished_background_command_continues_the_turn(self):
        write(self.log, [asked(1, "Explain"), said(2, "a", 1, 100, 0, file_path="skills/explain/SKILL.md"), asked(3, "<task-notification>done"),
                         said(4, "b", 1, 200, 101, file_path="app.py"), said(5, "c", 1, 50, 302, file_path=str(self.story))])
        self.assertEqual(usage.spent(self.story, env=self.env)["read"], 250)

    def test_an_error_message_is_not_a_new_start(self):
        write(self.log, [asked(1, "Explain"), said(2, "a", 1, 9000, 0, file_path=str(self.story)), said(3, "x", 0, 0, 0), said(4, "b", 1, 40, 9001, command="render")])
        self.assertEqual(usage.spent(self.story, env=self.env)["read"], 40)

    def test_a_helper_that_made_the_story_counts_alone(self):
        write(self.log, [asked(1, "Start a helper"), said(2, "a", 1000, 1000, 1000, prompt=f"Write {self.story}")])
        write(self.log.with_suffix("")/"subagents/workflows/w/agent-1.jsonl", [
            asked(3, "Go"), said(4, "r", 5, 900, 0, command="cat app.py"), said(5, "b", 5, 50, 905, file_path=str(self.story)), said(6, "c", 5, 60, 960, command=f"render.py {self.story}")])
        self.assertEqual(usage.spent(self.story, env=self.env), dict(written=15, read=110, chat=900, again=1865))

    def test_a_command_that_names_the_folder_is_not_work(self):
        """The chat asked for a page at a place and handed it over. What the chat loads later is not part of the page."""
        write(self.log, [asked(1, f"<command-name>/codelm:explain</command-name> Put it in {self.story.parent}/"), said(2, "a", 100, 50000, 0, prompt=f"Write {self.story}"), said(7, "z", 200, 46000, 50100)])
        write(self.log.with_suffix("")/"subagents/agent-1.jsonl", [asked(3, "Go"), said(4, "b", 5, 900, 0, file_path=str(self.story)), said(5, "c", 5, 60, 905, command="render")])
        self.assertEqual(usage.spent(self.story, env=self.env), dict(written=10, read=60, chat=900, again=905))

    def test_codex(self):
        def count(n, total, out, fresh, kept):
            return dict(timestamp=when(n), payload=dict(type="token_count", info=dict(total_token_usage=dict(total_tokens=total), last_token_usage=dict(
                output_tokens=out, input_tokens=fresh+kept, cached_input_tokens=kept))))
        write(self.home/f"codex/sessions/2030/01/01/rollout-x-{SID}.jsonl", [
            dict(timestamp=when(1), payload=dict(type="task_started")), count(2, 1, 900, 900, 900),
            dict(timestamp=when(3), payload=dict(type="task_started")),
            dict(timestamp=when(4), payload=dict(type="function_call", arguments=f"render.py {self.story}")), count(5, 2, 20, 300, 40), count(5, 2, 20, 300, 40), count(6, 3, 1, 60, 360)])
        self.assertEqual(usage.spent(self.story, env=dict(CODEX_HOME=str(self.home/"codex"), CODEX_THREAD_ID=SID)), dict(written=21, read=60, chat=300, again=400))

    def test_no_log_is_not_zero(self):
        self.assertIsNone(usage.spent(self.story, env={}))
        self.assertIsNone(usage.spent(self.story, env=self.env))
        write(self.log, [asked(1, "Hello"), said(2, "a", 1, 1, 1, command="ls")])
        self.assertIsNone(usage.spent(self.story, env=self.env))
        self.assertEqual(usage.words(None), "tokens not measured")
        self.assertEqual(usage.words(dict(written=1000, read=4000, chat=9000, again=0)), "5k tokens")
        self.assertEqual(usage.words(dict(written=1000, read=4000, again=0)), "5k tokens with the chat")      # A page from before chat was kept apart.

    def test_a_chat_that_worked_beside_its_helper_counts_too(self):
        write(self.log, [asked(1, "Explain"), said(2, "a", 100, 1000, 0, prompt=f"Write {self.story}"), said(3, "b", 100, 1000, 0, command=f"render.py {self.story}")])
        write(self.log.with_suffix("")/"subagents/agent-1.jsonl", [asked(2, "Go"), *[said(3, f"h{n}", 1, 10, 11*n, file_path=str(self.story)) for n in range(5)]])
        self.assertEqual(usage.spent(self.story, env=self.env), dict(written=105, read=40, chat=1010, again=110))

    def test_only_this_story_is_named(self):
        names = usage.called(self.story)
        for text, own in ((f"cat {self.story}", True), ("render.py work/refund/story.json", True), ("cd work/refund && ls", True), (f"{self.story.parent.resolve()}.", True),
                          ("work/refund-v2/story.json", False), ("my-work/refund/x", False), ("work/refund.old", False)):
            self.assertEqual(bool(names.search(text)), own, text)
        self.assertTrue(usage.called(self.story, self.story.parent.resolve()).search("render.py story.json"))
        shared = usage.called(Path(tempfile.gettempdir())/"story.json")
        self.assertFalse(shared.search(f"ls {Path(tempfile.gettempdir()).resolve()}/other"))
        self.assertTrue(shared.search(f"render.py {Path(tempfile.gettempdir()).resolve()}/story.json"))

    def test_words(self):
        for n, text in ((950, "950"), (1500, "2k"), (999499, "999k"), (999500, "1.0M"), (12345678, "12.3M")):
            self.assertEqual(usage.short(n), text)


if __name__ == "__main__":
    main()
