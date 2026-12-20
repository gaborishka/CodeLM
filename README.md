# CodeLM

Open [demo.html](demo.html) and press Play. Follow the cursor from a duplicate booking reward to the fix and the test that verifies it. The example uses a small SQLite ledger. [The product brief](idea.md) describes the broader idea and the proposed reviewer study.

Click the stage or press Space to pause. Use the arrow keys to move between spoken lines, or drag the timeline to inspect a specific moment. Hover over the code while paused to bring the entire snippet into focus. Hover over the revision in the upper right to see the test result.

The walkthrough is in English throughout. The browser uses a local English voice when available, with a preference for US English. Captions remain visible with sound off. No audio file is embedded. The displayed duration is an estimate because speaking rates vary.

## Use it in your own project

- **Claude Code** — Copy `.claude/skills/explain` to the same path in your project. Try `/explain main` after completing a task.
- **Codex** — Copy `.agents/skills/explain` to the same path in your project. Try `$explain Walk me through the changes since main. What happens if an event arrives twice?`
- **ChatGPT** — Invoke `@explain` with an accessible PR or attach a diff. The portable skill is in `gpt/explain`.

## Build a walkthrough

Use Python 3.9 or later. The renderer uses the standard library and refuses to overwrite an existing file.

```sh
python3 .agents/skills/explain/scripts/render.py examples/bonus.json review.html
```

Each scene has a sequence of beats. Each beat pairs a spoken line with an exact target for the cursor. See SKILL.md for the JSON format. Choose short, verifiable excerpts and write the explanation in English. The HTML contains code and narration. Check the cited revision, snippets and test claims before sharing through an approved channel.

## Verify the example

The example writes both records using the same SQLite connection and transaction. The retry test injects an exception before adding the points. A machine crash and distributed transactions are outside its scope.

```sh
python3 -B examples/test_bonus.py -v
python3 examples/story.py
python3 .agents/skills/explain/scripts/render.py examples/bonus.json rebuilt.html
cmp rebuilt.html demo.html
```

To run the browser checks, install the Playwright Python package, run `python -m playwright install chromium`, then run `python smoke.py`. The test executes test.cjs inside the player at desktop and phone widths. Keep the renderer and player identical in all three skill copies.
