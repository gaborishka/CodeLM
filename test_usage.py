"""Token counts come from the agent's own log, and only from the turns that worked on the story."""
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

    def test_only_turns_about_the_story_count(self):
        write(self.log, [
            asked(1, "Fix the bug"), said(2, "a", 1000, 1000, 1000, command="pytest"),
            asked(3, "Explain it"), said(4, "b", 10, 200, 3000, file_path="skills/explain/SKILL.md"),
            said(5, "c", 30, 400, 5000, file_path=str(self.story)), said(5, "c", 50, 400, 5000, command="render"),
            asked(7, "Thanks. Now something else"), said(8, "d", 9000, 9000, 9000, command="ls")])
        write(self.log.with_suffix("")/"subagents/agent-1.jsonl", [asked(5, "Read this"), said(6, "h", 7, 70, 0, command="cat app.py")])
        write(self.log.with_suffix("")/"subagents/agent-2.jsonl", [asked(8, "Other"), said(9, "i", 5000, 5000, 0, command="cat app.py")])
        self.assertEqual(usage.spent(self.story, env=self.env), dict(written=67, read=670, again=8000))

    def test_a_helper_that_made_the_story_counts_alone(self):
        write(self.log, [asked(1, "Start a helper"), said(2, "a", 1000, 1000, 1000, prompt=f"Write {self.story}")])
        write(self.log.with_suffix("")/"subagents/workflows/w/agent-1.jsonl", [
            asked(3, "Go"), said(4, "b", 5, 50, 0, file_path=str(self.story)), said(5, "c", 5, 50, 500, command=f"render.py {self.story}")])
        self.assertEqual(usage.spent(self.story, env=self.env), dict(written=10, read=100, again=500))

    def test_codex(self):
        def count(n, total, out, fresh, kept):
            return dict(timestamp=when(n), payload=dict(type="token_count", info=dict(total_token_usage=dict(total_tokens=total), last_token_usage=dict(
                output_tokens=out, input_tokens=fresh+kept, cached_input_tokens=kept))))
        write(self.home/f"codex/sessions/2030/01/01/rollout-x-{SID}.jsonl", [
            dict(timestamp=when(1), payload=dict(type="task_started")), count(2, 1, 900, 900, 900),
            dict(timestamp=when(3), payload=dict(type="task_started")),
            dict(timestamp=when(4), payload=dict(type="function_call", arguments=f"render.py {self.story}")), count(5, 2, 20, 300, 40), count(5, 2, 20, 300, 40)])
        self.assertEqual(usage.spent(self.story, env=dict(CODEX_HOME=str(self.home/"codex"), CODEX_THREAD_ID=SID)), dict(written=20, read=300, again=40))

    def test_no_log_is_not_zero(self):
        self.assertIsNone(usage.spent(self.story, env={}))
        self.assertIsNone(usage.spent(self.story, env=self.env))
        write(self.log, [asked(1, "Hello"), said(2, "a", 1, 1, 1, command="ls")])
        self.assertIsNone(usage.spent(self.story, env=self.env))
        self.assertEqual(usage.words(None), "tokens not measured")

    def test_a_chat_that_worked_beside_its_helper_counts_too(self):
        write(self.log, [asked(1, "Explain"), said(2, "a", 100, 1000, 0, prompt=f"Write {self.story}"), said(3, "b", 100, 1000, 0, command=f"render.py {self.story}")])
        write(self.log.with_suffix("")/"subagents/agent-1.jsonl", [asked(2, "Go"), *[said(3, f"h{n}", 1, 10, 0, file_path=str(self.story)) for n in range(5)]])
        self.assertEqual(usage.spent(self.story, env=self.env), dict(written=205, read=2050, again=0))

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
