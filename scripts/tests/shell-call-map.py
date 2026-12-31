"""List source byte ranges of Bash calls without evaluating the scripts."""
import json
from pathlib import Path
import subprocess
import sys


def calls(node):
    if isinstance(node, dict):
        if node.get("Type") == "CallExpr" and node.get("Args"):
            yield node["Args"][0]["Pos"]["Offset"], node["Args"][-1]["End"]["Offset"]
        for item in node.values():
            yield from calls(item)
    elif isinstance(node, list):
        for item in node:
            yield from calls(item)


for filename in sys.argv[1:]:
    source = Path(filename).read_bytes()
    tree = subprocess.check_output(["shfmt", "-ln", "bash", "--to-json"], input=source)
    spans = sorted(calls(json.loads(tree)))
    if not spans:
        raise ValueError(f"No calls detected in {filename}")
    for start, end in spans:
        if not 0 <= start < end <= len(source):
            raise ValueError(f"Bad offset in {filename}")
    print("SHELL-MAP", filename, len(spans))
    for index in range(0, len(spans), 40):
        print("CALL-SPANS", " ".join(f"{a}:{b}" for a, b in spans[index:index+40]))
