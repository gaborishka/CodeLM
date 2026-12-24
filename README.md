# CodeLM

Open [demo.html](demo.html) and press Play. Michael walks through a duplicate booking reward, the fix, and the test that exercises it. The audio travels with this file. Reviewers can open it offline without installing a model or providing an API key.

Click the picture or the code to move the camera inside it: the reason, the old version and the related test. Arrow keys switch between excerpts. Click the empty space or press Escape to return and continue. When playback ends, CodeLM asks about up to three points the agent is least sure about, one at a time. Answer with a click. Anything you want to say goes in the chat with the agent.

Click outside the code or press Space to pause. Arrow keys move between lines. Drag the timeline to inspect a specific moment. The speed button next to the time switches between 1×, 1.25× and 1.5× and is remembered in the same browser. Hover over the code while paused to see the whole snippet. The revision label includes the test result on hover.

## Choose narration

Use Python 3.10–3.13 with pip and venv. Run these commands from the repository root. The interactive setup remembers one voice and speed per provider. Skip setup to use Kokoro with Michael at a brisk 1.2 speed.

```sh
python3 codelm.py configure
python3 codelm.py --show-config
python3 codelm.py --list-voices
```

| Provider | Voice selection | What the reviewer gets |
| --- | --- | --- |
| `kokoro` (default) | Michael (`am_michael`) or another English Kokoro voice | Embedded audio with measured cue times |
| `system` | `auto` or an installed English voice name | Local browser speech and captions, with estimated timing |
| `elevenlabs` | An ElevenLabs voice ID from your account | Embedded audio with measured cue times |

The choice applies to future renders. Existing HTML files keep their original audio. The configuration and model cache live in `~/.config/codelm`. Set `CODELM_HOME` to use another private directory. Skills running on separate machines have separate settings.

### Save a preference

```sh
python3 codelm.py configure --provider kokoro --voice Michael --speed 1.2
python3 codelm.py configure --provider system --voice auto
python3 codelm.py configure --provider kokoro
```

The last command restores the saved Kokoro profile. Speed ranges from 0.7 to 1.2 and defaults to 1.2. You can also ask the skill to configure a profile, for example `$explain configure --provider kokoro --voice Heart`.

### Render once

```sh
python3 codelm.py examples/bonus.json review.html
python3 codelm.py examples/bonus.json alternative.html --provider kokoro --voice Heart
python3 codelm.py examples/bonus.json browser.html --provider system
```

Choose a new output filename for every render. Flags on a render apply only to that file.

**Kokoro** runs locally through ONNX Runtime on the CPU. The first run creates an isolated Python environment, installs kokoro-onnx and imageio-ffmpeg and downloads the [Kokoro-82M ONNX model](https://huggingface.co/onnx-community/Kokoro-82M-v1.0-ONNX) (about 326 MB), tokenizer and chosen voice. The model and tokenizer are verified against pinned SHA-256 digests. Allow space for the dependencies too. A new voice needs one small download. With the runtime and assets cached, synthesis works offline. If a download fails, rerun the command or use system mode. Runtime telemetry is disabled through the ONNX API. If strict offline operation is required, disconnect after setup or enforce it in your execution environment.

**System** requires no model download. CodeLM prefers the configured English voice, then a local Premium or Enhanced voice when the browser identifies one. With no local English voice the walkthrough continues with captions. Use an exact voice name for a specific machine.

**ElevenLabs** requires an account with access to the selected voice, Multilingual v2 and 24 kHz PCM. Supply `ELEVENLABS_API_KEY` through your environment or secret manager. Keep the key out of commands, JSON and source code. Copy a voice ID from your account and substitute it for VOICE_ID below.

```sh
python3 codelm.py configure --provider elevenlabs --voice VOICE_ID
```

Configuration does not call the API. Each render with this provider sends the spoken text of every distinct line to [ElevenLabs](https://elevenlabs.io/docs/api-reference/text-to-speech/convert) and can consume credits. Review those lines for private information before use. There is no automatic switch to cloud speech or automatic retry. The renderer embeds MP3 when FFmpeg is available and otherwise uses WAV. No credentials are needed for playback.

## Use in a project

- **Claude Code** — Copy `.claude/skills/explain` into the same path in your repository. Try `/explain main` after finishing a task.
- **Codex** — Copy `.agents/skills/explain` into the same path. Try `$explain Walk me through my changes since main.`
- **ChatGPT** — Invoke `@explain` with an accessible PR or patch. The portable skill is in `gpt/explain`.

Each skill is self-contained. When only the skill is installed, substitute its `scripts/render.py` for `codelm.py` in the commands above. Each beat includes a caption in `say` and a cursor target. Optionally supply `spoken` to clarify pronunciation, such as “B forty-two” for “B42”. Each story also needs a `checks` list for the closing questions, and scenes can carry a `detail` with the code behind them. A scene shows code, paired tickets, a `link` between two things that match or break, or a `funnel` that narrows a set down. See SKILL.md for the schema. Check the revision, code, and test claims before sharing. The HTML includes captions, excerpts, and any embedded audio.

## Beside the chat

The skill opens the walkthrough next to the conversation and keeps the two linked. The agent can see which scene you are on and what you clicked, so “why this?” in the chat is enough. It can also move the page while it answers. In Claude Code, finishing the closing questions wakes the agent. Elsewhere it reads the page when you next write.

```sh
python3 .agents/skills/explain/scripts/session.py open review.html
```

The link runs on 127.0.0.1 under a private address and closes after three idle hours. A saved HTML file still works alone.

## Development

The worked example uses SQLite and simulates a failure before the points update. It does not test machine crashes or distributed transactions. Read [the product brief](idea.md) for the study proposal.

```sh
python3 -B examples/test_bonus.py -v
python3 examples/story.py
python3 -B test_voice.py -v
python3 -B test_story.py -v
python3 -B test_session.py -v
```

The voice tests mock the paid API. For browser tests, install Playwright, run `python -m playwright install chromium` and then `python smoke.py`. Set `CHROME_BIN` to use an existing Chromium executable. The browser checks use desktop and phone widths. Edit the canonical runtime under `.agents/skills/explain`, then run `python3 sync.py` to update the Claude and ChatGPT copies.
