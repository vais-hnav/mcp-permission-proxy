"""Record incoming MCP tool calls at a process boundary in the fictional lab only."""

import json
import subprocess
import sys
from pathlib import Path

from lab.experiment import POLICY


def relay(folder: Path, side: str) -> int:
    # Only the two in-memory ticket desks can be targets. No configurable commands.
    python = sys.executable
    if side == "proxy":
        child = [
            python,
            "-m",
            "proxy",
            "--policy",
            str(POLICY),
            "--",
            python,
            "-m",
            "lab.wire",
            str(folder),
            "protected",
        ]
    elif side in ("direct", "protected"):
        child = [python, "-m", "lab.tickets", "--trace", str(folder / f"{side}.events")]
    else:
        raise ValueError("Unknown observation point")

    # Pass bytes unchanged. The child's stdout goes straight back to the MCP client.
    with (folder / f"{side}.wire").open("xb", buffering=0) as frames:
        with subprocess.Popen(child, stdin=subprocess.PIPE) as process:
            with process.stdin as target:
                for line in sys.stdin.buffer:
                    if json.loads(line).get("method") == "tools/call":
                        frames.write(line)
                    target.write(line)
                    target.flush()
            return process.wait()


if __name__ == "__main__":
    sys.exit(relay(Path(sys.argv[1]), sys.argv[2]))
