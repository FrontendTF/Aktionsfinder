import subprocess
import sys
from pathlib import Path


class Step:
    def __init__(self, script: Path, args= None):
        self.script = script
        self.args = args or []

def main() -> None:
    root = Path(__file__).parent
    steps = [
        Step(root / "main.py"),
        Step(root / "parsing.py"),
        Step(root / "clean-fields.py"),
        Step(root / "postprocessing.py"),
        Step(root / "fix_discounts.py"),
        Step(root / "fix_status_duplicates.py")
    ]

    for step in steps:
        cmd = [sys.executable, str(step.script), *step.args]
        subprocess.run(cmd, check=True)


if __name__ == "__main__":
    main()

