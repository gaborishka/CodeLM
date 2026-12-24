"""Follow one line of the booking story through the real renderer.

Run it with the Python of the Kokoro runtime, from the repository root.
"""
from pathlib import Path
import json
import sys

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path("skills/explain/scripts").resolve()))
import evidence
import narration
from kokoro_onnx.tokenizer import Tokenizer


def state(name, *rows):
    print("@@codelm "+name, *rows, sep="\n")


# The author writes where to look and what to say, and never the code itself.
beat = dict(at="examples/bonus.py:35-39", target="event.id",
            say="Before we add any points, we record the event ID.")
state("Point", json.dumps(beat, indent=2))

quoted = evidence.Repo().fill(beat, 6)
state("Quote", quoted["code"], "", f"say {beat['say']}")

vocab = json.loads(narration.asset("tokenizer.json").read_text(encoding="utf8"))["model"]["vocab"]
sounds = Tokenizer(vocab=vocab).phonemize(beat["say"], lang="en-us")
state("Speak", "say "+beat["say"], "sounds "+sounds)

profile = narration.settings("kokoro", "am_michael", 1.2)
first = dict(say="Here's what I changed.", target="award")
track = narration.narration(dict(scenes=[dict(beats=[first, beat])]), profile)
starts, ends = track["times"][1:3]
state("Measure", "sounds "+sounds, f"starts {starts:.2f} s", f"ends   {ends:.2f} s")

state("Play", "page", "  cue 1", "  cue 2", f"    starts {starts:.2f} s", f"    points at {beat['target']}",
      f"    from {quoted['source']}", f"  audio {len(track['src'])//1024} KB")
