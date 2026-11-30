# Boot animation frames: the shutdown dissolve played backwards. Takes the
# desktop's ASCII still (made by wallpaper-rotate) and writes frames in which
# its characters pop in, in random order, in stuttering bursts and small
# clumps, for Plymouth to play (modules/ascii-boot.nix), plus the finished
# image at screen size for the LightDM greeter. Run by ascii-boot.sh; see
# there for the arguments.
#
# The timing is pop_time() from ascii.glsl, with its R_ settings and CELL read
# from the shader itself, so edits there change both animations. In the
# dissolve a cell fades out over [pop, pop + R_FADE]; reversed in time, it
# fades in over [D - pop - R_FADE, D - pop], D being the dissolve length.
# The random order is drawn here (the shader's GPU hash can't be reproduced
# exactly), so it's the same kind of order, not the same cells.

import argparse
import os
import re
import shutil
import tempfile

import numpy as np
from PIL import Image

p = argparse.ArgumentParser()
p.add_argument("still")
p.add_argument("out")
p.add_argument("--shader", required=True)               # ascii.glsl
p.add_argument("--source")                              # image the still was made from
p.add_argument("--seconds", type=float, required=True)  # dissolve length (D)
p.add_argument("--fps", type=int, required=True)        # FPS in modules/ascii-boot.script
p.add_argument("--bg", required=True)                   # "#rrggbb" around the image
p.add_argument("--screen", required=True)               # "WxH" of the greeter image
a = p.parse_args()

# Numeric #defines from the shader (the first definition of each name)
defs = {}
with open(a.shader) as f:
    for m in re.finditer(r"^#define\s+(\w+)\s+(-?[\d.]+)\b", f.read(), re.M):
        defs.setdefault(m[1], float(m[2]))
CELL = int(defs["CELL"])
R_FADE, R_STEP, R_CLUMP = defs["R_FADE"], defs["R_STEP"], int(defs["R_CLUMP"])
R_JITTER, R_BRIGHT = defs["R_JITTER"], defs["R_BRIGHT"]

still = np.asarray(Image.open(a.still).convert("RGB"))
h, w = still.shape[:2]
ch, cw = -(-h // CELL), -(-w // CELL)
rng = np.random.default_rng()

# Brightness of each cell's centre in the source image, as the shader samples
# it; only matters when R_JITTER < 1 (brightest go first in the dissolve)
lum = np.zeros((ch, cw))
if a.source and R_JITTER < 1:
    src = np.asarray(Image.open(a.source).convert("RGB").resize((w, h))) / 255.0
    ys = np.minimum((np.arange(ch) + 0.5) * CELL, h - 1).astype(int)
    xs = np.minimum((np.arange(cw) + 0.5) * CELL, w - 1).astype(int)
    lum = src[ys][:, xs] @ np.array([0.299, 0.587, 0.114])

# pop_time(): order is half per cell, half per patch of R_CLUMP cells, blended
# with brightest-first by R_JITTER; times snap to bursts R_STEP apart, each
# burst nudged by its own random offset, so the stream stutters
noise = 0.5 * rng.random((ch, cw)) + 0.5 * np.kron(
    rng.random((-(-ch // R_CLUMP), -(-cw // R_CLUMP))), np.ones((R_CLUMP, R_CLUMP))
)[:ch, :cw]
order = (1 - R_JITTER) * (1 - np.minimum(lum / R_BRIGHT, 1)) + R_JITTER * noise
span = max(a.seconds - R_FADE, 0.0)
at = order * span
burst = np.floor(at / R_STEP)
offset = rng.random(int(burst.max()) + 1) * R_STEP * 0.8
pop = np.minimum(burst * R_STEP + offset[burst.astype(int)], span)

# Reversed: the last cell to vanish is the first to come back
start = a.seconds - R_FADE - pop

tmp = tempfile.mkdtemp(dir=a.out, prefix=".new-")
frames = int(np.ceil(a.seconds * a.fps))
for k in range(frames + 1):
    t = np.clip((k / a.fps - start) / max(R_FADE, 1e-6), 0.0, 1.0)  # linear, as in the shader
    alpha = np.repeat(np.repeat(t, CELL, 0), CELL, 1)[:h, :w, None]
    Image.fromarray((still * alpha).astype(np.uint8)).save(
        f"{tmp}/frame-{k}.png", compress_level=1
    )

bg = tuple(int(a.bg.lstrip("#")[i : i + 2], 16) for i in (0, 2, 4))
Image.new("RGB", (1, 1), bg).save(f"{tmp}/bg.png")

# Greeter background: the finished image centred on a screen-sized canvas,
# like feh --bg-center, so it lines up with the desktop and the last frame
sw, sh = map(int, a.screen.split("x"))
canvas = Image.new("RGB", (sw, sh), bg)
canvas.paste(Image.fromarray(still), ((sw - w) // 2, (sh - h) // 2))
canvas.save(f"{tmp}/greeter.png", compress_level=1)

# Swap the new set in: drop the old frames (there may have been more), then
# move each new file into place
for name in os.listdir(a.out):
    if name.startswith("frame-"):
        os.remove(f"{a.out}/{name}")
for name in os.listdir(tmp):
    os.chmod(f"{tmp}/{name}", 0o644)
    os.replace(f"{tmp}/{name}", f"{a.out}/{name}")
shutil.rmtree(tmp)
