# CodeLM

**Your agent wrote the code. Let it walk you through it.**

CodeLM is a skill for Claude Code, Codex and other coding agents. It turns a pull request, or a whole codebase, into a one-minute narrated screen share. Pause it and click any picture to see the code behind it. Send it as one HTML file or as an MP4.

[![Why one payment gave points twice](examples/double-credit/preview.png)](examples/double-credit/film.mp4)

This one explains a bug fix. Watch [the video](examples/double-credit/film.mp4), or download [demo.html](demo.html) and open it in a browser to click into the code. [How CodeLM works](examples/how-it-works/page.html) is a longer page about a whole system.

## Install

**Claude Code**

```sh
claude plugin marketplace add gaborishka/CodeLM
claude plugin install codelm@codelm
```

**Codex**

```sh
codex plugin marketplace add gaborishka/CodeLM
codex plugin add codelm@codelm
```

**Other agents that read skills**

```sh
npx skills add gaborishka/CodeLM --skill explain
```

You can also copy `skills/explain` into the skills folder of your project. For apps that take an uploaded skill, run `python3 pack.py` and upload `dist/explain.zip`.

You need Python 3.9 or newer and Git. The first recorded narration sets up a local voice, which needs Python 3.10–3.13 and a download of about 330 MB.

## Use

Ask in your own words, or call the skill: `/codelm:explain` in Claude Code (`/explain` when you copied the folder) and `$explain` in Codex.

| You want to | Say |
| --- | --- |
| Review a change | “Walk me through my changes since main.” |
| Understand a project | “How does an order get from the form to the database here?” |
| Share an overview | “Make a video of that.” |
| Return after a month | “Is the walkthrough of the importer still current?” |

The page opens beside the chat and stays linked to it. The agent sees which scene you are on, so “why this?” is enough. When playback ends, the page asks about up to three points that the agent is least sure of. You answer with a click. Someone without the chat copies the answers into the pull request.

**What it can show.** Jobs moving between queues and workers, two threads racing, a message through a system, a tree before and after, bars, growth lines, a number that counts, code that turns into new code, and screenshots. The agent names what is where at each moment, and the player makes the motion, so every page keeps one style.

**What it costs.** Every page and video shows how many tokens it took: what the agent wrote and what it read for this walkthrough, counted from the log of Claude Code or Codex on your computer. The first versions of the two examples took 54k and 92k tokens, of which 14k and 28k were written. Small edits that followed are not in these numbers. The voice, the page and the video use none.

The chat around the work is not in the total, because it depends on your setup and not on the walkthrough. It still counts toward your usage: with many connected tools it can be larger than the work itself. The plugin for Claude Code therefore makes the page in a small context of its own.

**Controls.** Space pauses. Arrow keys move between lines. A click on the picture goes inside it, and Escape comes back. The speed button switches between 1×, 1.25× and 1.5×.

## Why you can check it

- **The agent points and the renderer quotes.** A story contains file names and line numbers. CodeLM copies the lines and stops if the file, the lines or the highlighted word do not exist.
- **Values come from a run.** To show behavior, the agent runs a small script that calls your code and prints what is where after each step. CodeLM records the output and refuses it once a quoted file changes. A picture that the agent drew by hand says so on screen.
- **Gaps are visible.** The page says what it leaves out, how many changed files it does not show, and which questions are open. The video ends with the same list.

“Captured from a run” means that a command printed this value. The agent wrote that command, so its full text is one click away. A walkthrough helps you review. It does not replace the review.

## Privacy

Everything runs on your computer: quoting, the default voice, the page and the video. The page contains no trackers and cannot connect to the network. CodeLM never uploads anything. The one exception is the ElevenLabs voice, which sends the spoken text when you choose it.

Pages and videos contain excerpts of your code, so share them like code. CodeLM refuses files that Git ignores and stops at text that looks like a key. That is a safety net and not a full scan.

## Commands

The agent runs these for you. In this repository, `python3 codelm.py` is the same as `python3 skills/explain/scripts/render.py`.

```sh
python3 codelm.py check story.json                  # find mistakes, list every claim beside its proof
python3 codelm.py story.json page.html              # make a page
python3 codelm.py capture run.json -- COMMAND       # record the states that a probe prints
python3 codelm.py film page.html film.mp4           # 1920x1080, H.264, with captions
python3 codelm.py film page.html film.mp4 --scenes 1-2 --replace
python3 codelm.py film page.html sheet.png          # one picture of every line and the closing card
python3 codelm.py library                           # saved pages, and which excerpts changed
```

Video export uses your installed Chrome, Chromium or Edge and FFmpeg. It was tested on macOS. It should also work on Linux, and does not work on Windows yet. Set `CHROME_BIN` to choose a browser. GitHub accepts videos up to 10 MB on free plans.

## Voice

```sh
python3 codelm.py configure
python3 codelm.py configure --provider kokoro --voice Michael --speed 1.2
python3 codelm.py --list-voices
```

| Provider | Voice | Sound |
| --- | --- | --- |
| `kokoro` (default) | Michael or another English Kokoro voice, made on your computer | Inside the page and the video |
| `system` | An English voice of the viewer’s browser | Page only. The video is silent. |
| `elevenlabs` | A voice ID from your account | Inside the page and the video |

Settings and the model live in `~/.config/codelm`, or in `CODELM_HOME`. The [Kokoro-82M model](https://huggingface.co/onnx-community/Kokoro-82M-v1.0-ONNX) is checked against a pinned SHA-256 digest and works offline after setup. ElevenLabs reads its key from `ELEVENLABS_API_KEY`, can cost credits, and is never chosen automatically.

## Development

```sh
python3 test.py
```

This runs all tests at once. The browser tests use an installed Chrome and are skipped without one. `skills/explain` is the only copy of the skill, and the folders for Claude Code and Codex link to it. The worked examples are in [examples](examples). [idea.md](idea.md) explains why this exists and how to test whether it helps.

## License

[MIT](LICENSE)
