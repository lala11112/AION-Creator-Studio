"""Make mascot stickers for web/public/mascot (see docs/mascot-stickers.md).

Not part of the app: run it by hand when a new pose is needed. It needs Pillow, NumPy and SciPy, which uv can
supply for one run without touching the app's environment:

  uv run --with pillow --with numpy --with scipy tools/mascot_sticker.py base  <sticker.png> <base.png>
  uv run --with pillow --with numpy --with scipy tools/mascot_sticker.py cut   <render.png> <sticker.png> [height]
  uv run --with pillow --with numpy --with scipy tools/mascot_sticker.py sheet <sheet.png> <a.png> <b.png> ...

base   puts an existing sticker on a flat green 832x1216 canvas, the starting image for image-to-image.
cut    removes the flat background of a render (and a shadow painted on it), cleans the edge, fills pockets too small
       to read, crops, and scales to `height` pixels (640 by default). It prints the size: width / height goes into
       POSES in web/src/episode/Mascot.tsx.
sheet  lays stickers out on one image to compare them.
"""
import sys
from pathlib import Path

import numpy as np
from PIL import Image
from scipy import ndimage

CANVAS = (832, 1216)
GREEN = (150, 215, 60)
HARD = 40.0  # colour distance from the background below which a pixel is surely background


def base(sticker, out):
    image = Image.open(sticker).convert('RGBA')
    scale = min((CANVAS[0] - 120) / image.width, (CANVAS[1] - 160) / image.height)
    image = image.resize((round(image.width * scale), round(image.height * scale)), Image.LANCZOS)
    canvas = Image.new('RGBA', CANVAS, (*GREEN, 255))
    canvas.alpha_composite(image, ((CANVAS[0] - image.width) // 2, (CANVAS[1] - image.height) // 2))
    canvas.convert('RGB').save(out)
    print(out)


def _hue_sat(a):
    r, g, b = a[..., 0] / 255, a[..., 1] / 255, a[..., 2] / 255
    high, low = np.maximum(np.maximum(r, g), b), np.minimum(np.minimum(r, g), b)
    span = np.where(high - low == 0, 1e-6, high - low)
    hue = np.where(high == r, ((g - b) / span) % 6, np.where(high == g, (b - r) / span + 2, (r - g) / span + 4)) * 60
    return hue, np.where(high == 0, 0, (high - low) / np.maximum(high, 1e-6))


def cut(render, out, height=640):
    a = np.asarray(Image.open(render).convert('RGB')).astype(np.float32)
    h, w = a.shape[:2]
    frame = np.concatenate([a[:10].reshape(-1, 3), a[-10:].reshape(-1, 3), a[:, :10].reshape(-1, 3), a[:, -10:].reshape(-1, 3)])
    bg = np.median(frame, axis=0)
    dist = np.linalg.norm(a - bg, axis=2)
    hard = dist < HARD
    # Only what touches the frame, or is a sizeable enclosed pocket, is background: a small bg-coloured speck inside stays.
    labels, count = ndimage.label(hard)
    border = set(np.unique(np.concatenate([labels[0], labels[-1], labels[:, 0], labels[:, -1]]))) - {0}
    sizes = ndimage.sum(hard, labels, range(1, count + 1))
    keep = np.zeros(count + 1, bool)
    for i in range(1, count + 1):
        keep[i] = i in border or sizes[i - 1] >= 60
    hard = keep[labels]
    # A drop shadow the model painted on the background is a darker shade of the same hue: it is background too,
    # but only where it is connected to the background (never a colour inside the sticker).
    hue, sat = _hue_sat(a)
    bg_hue = float(_hue_sat(bg.reshape(1, 1, 3))[0][0, 0])
    family = (np.abs((hue - bg_hue + 180) % 360 - 180) < 24) & (sat > 0.3)
    grown, _ = ndimage.label(hard | family)
    touching = np.unique(grown[hard])
    back = np.isin(grown, touching[touching > 0])
    alpha = np.ones((h, w), np.float32)
    alpha[back] = 0
    # Half-transparent edge, measured against the nearest background pixel's own colour (plain or shadowed).
    away, (iy, ix) = ndimage.distance_transform_edt(~back, return_indices=True)
    band = (~back) & (away <= 3)
    local = a[iy[band], ix[band]]
    edge_alpha = np.clip((np.linalg.norm(a[band] - local, axis=1) - 25) / (140 - 25), 0, 1)
    alpha[band] = edge_alpha
    # Remove the background's spill from that edge: P = α·C + (1-α)·B  →  C = (P - (1-α)·B) / α
    rgb = a.copy()
    safe = np.maximum(edge_alpha, 0.05)[:, None]
    rgb[band] = np.clip((a[band] - (1 - safe) * local) / safe, 0, 255)
    # Specks that belong to nothing (a stray dot of the outline) are dropped.
    solid = alpha > 0.5
    parts, m = ndimage.label(solid)
    for i, area in enumerate(ndimage.sum(solid, parts, range(1, m + 1)), 1):
        if area < 260:
            alpha[parts == i] = 0
    solid = alpha > 0.5
    # Pockets too small to read (the loop of the ahoge) are filled white, like the first stickers.
    filled = ndimage.binary_closing(solid, structure=np.ones((3, 3), bool), iterations=7)
    holes = filled & ~solid & ~ndimage.binary_dilation(~ndimage.binary_fill_holes(solid), iterations=1)
    rgb[holes] = 255
    alpha[holes] = 1
    image = Image.fromarray(np.dstack([rgb, alpha * 255]).round().astype(np.uint8), 'RGBA')
    image = image.crop(image.getchannel('A').point(lambda v: 255 if v > 8 else 0).getbbox())
    scale = height / image.height
    image = image.resize((max(1, round(image.width * scale)), height), Image.LANCZOS)
    image.save(out, optimize=True)
    clipped = bool(solid[0].any() or solid[-1].any() or solid[:, 0].any() or solid[:, -1].any())
    print(f'{Path(out).name}: {image.width}x{image.height}  width/height={image.width / image.height:.3f}'
          + ('  WARNING: the sticker touches the edge of the render' if clipped else ''))


def sheet(out, files, cell=(300, 380), columns=6, colour='#fff8f1'):
    rows = (len(files) + columns - 1) // columns
    canvas = Image.new('RGB', (cell[0] * min(columns, len(files)), cell[1] * rows), colour)
    for i, name in enumerate(files):
        image = Image.open(name).convert('RGBA')
        image.thumbnail((cell[0] - 16, cell[1] - 16))
        x = (i % columns) * cell[0] + (cell[0] - image.width) // 2
        y = (i // columns) * cell[1] + (cell[1] - image.height) // 2
        canvas.paste(image, (x, y), image)
    canvas.save(out)
    print(out)


if __name__ == '__main__':
    if len(sys.argv) < 4 or sys.argv[1] not in ('base', 'cut', 'sheet'):
        raise SystemExit(__doc__)
    command, args = sys.argv[1], sys.argv[2:]
    if command == 'base':
        base(args[0], args[1])
    elif command == 'cut':
        cut(args[0], args[1], int(args[2]) if len(args) > 2 else 640)
    else:
        sheet(args[0], args[1:])
