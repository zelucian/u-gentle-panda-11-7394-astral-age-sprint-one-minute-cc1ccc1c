"""Astral Age entrypoint: hand in the 8-still sheet of video.mp4.

Copies keyframes.jpg (the sheet made from video.mp4 with the exact
commands in the competition kit) to /output/entry.png and prints that
path. Standard library only; creates the output directory if needed
and fails loudly instead of handing in a stale file.
"""

import os
import shutil
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.join(HERE, "keyframes.jpg")

if not os.path.isfile(SRC):
    print(f"error: {SRC} not found — run generate_video.py first",
          file=sys.stderr)
    raise SystemExit(1)

out_dir = os.environ.get("MAKEFUN_OUTPUT_DIR", "/output")
os.makedirs(out_dir, exist_ok=True)
out = os.path.join(out_dir, "entry.png")
shutil.copyfile(SRC, out)
print(out)
