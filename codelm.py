"""Run the same renderer used by the bundled skills."""
from pathlib import Path
import sys

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent / ".agents/skills/explain/scripts"))
from render import main
import subprocess

if __name__ == "__main__":
    try:
        main()
    except (ValueError, OSError, RuntimeError, subprocess.CalledProcessError, EOFError) as exc:
        sys.exit(f"CodeLM: {exc}")
