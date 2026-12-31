"""Draws the PD75M Control app icon: icon.ico, icon.png and icon.svg.

Run:  .venv/Scripts/python.exe assets/make_icon.py [--sheet preview.png]

The mark is a block of light blue keycaps with a space bar and one lit key.
Every size has its own layout in whole pixels, so key edges never blur.
Needs only Pillow. The same input always gives the same files.
"""
import argparse
from pathlib import Path

from PIL import Image, ImageDraw

HERE = Path(__file__).resolve().parent

PLATE = "#17181b"
CAP, CAP_SKIRT = "#a9c9e8", "#6f9ac4"
LIT, LIT_SKIRT = "#ffb524", "#d08600"

# size: (outer margin, key sizes for the 3 columns/rows, gap,
#        plate radius, cap radius, skirt (side, top, bottom))
# 16-24 px are flat, 32-40 px show only the front of the skirt, 48 px and up
# show the whole skirt. At 20 px the middle key is 1 px larger so that the
# block stays centred.
LAYOUTS = {
    16: (1, (4, 4, 4), 1, 1.5, 0, None),
    20: (1, (5, 6, 5), 1, 2, 0, None),
    24: (2, (6, 6, 6), 1, 2, 0, None),
    32: (2, (8, 8, 8), 2, 2.5, 1, (0, 0, 2)),
    40: (3, (10, 10, 10), 2, 3, 1, (0, 0, 2)),
    48: (3, (12, 12, 12), 3, 4, 1.5, (1, 0, 3)),
    64: (4, (16, 16, 16), 4, 5, 2, (2, 1, 3)),
    128: (10, (32, 32, 32), 6, 10, 4, (4, 2, 7)),
    256: (20, (64, 64, 64), 12, 20, 8, (8, 4, 14)),
}


def shapes(size):
    """Rounded rectangles as (x, y, width, height, radius, colour), back to front."""
    margin, keys, gap, plate_r, cap_r, skirt = LAYOUTS[size]
    start = [margin, margin + keys[0] + gap, margin + keys[0] + keys[1] + 2 * gap]
    span = sum(keys) + 2 * gap
    assert span + 2 * margin == size, f"{size} px layout is not centred"

    caps = [(start[c], start[r], keys[c], keys[r], (c, r) == (1, 1))
            for r in range(2) for c in range(3)]
    caps.append((margin, start[2], span, keys[2], False))  # space bar

    out = [(0, 0, size, size, plate_r, PLATE)]
    for x, y, w, h, lit in caps:
        top = LIT if lit else CAP
        if skirt is None:
            out.append((x, y, w, h, cap_r, top))
            continue
        side, back, front = skirt
        out.append((x, y, w, h, cap_r, LIT_SKIRT if lit else CAP_SKIRT))
        out.append((x + side, y + back, w - 2 * side, h - back - front,
                    cap_r * 0.75, top))
    return out


def render(size):
    k = 16  # supersampling: only the rounded corners need it
    big = Image.new("RGBA", (size * k, size * k), (0, 0, 0, 0))
    draw = ImageDraw.Draw(big)
    for x, y, w, h, r, colour in shapes(size):
        draw.rounded_rectangle((x * k, y * k, (x + w) * k - 1, (y + h) * k - 1),
                               round(r * k), fill=colour)
    # Average with premultiplied alpha so the corners get no dark or light fringe.
    return big.convert("RGBa").resize((size, size), Image.Resampling.BOX).convert("RGBA")


def svg():
    rows = [f'  <rect x="{x}" y="{y}" width="{w}" height="{h}" rx="{r:g}" fill="{c}"/>'
            for x, y, w, h, r, c in shapes(256)]
    return "\n".join(['<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 256 256">',
                      "  <title>PD75M Control</title>", *rows, "</svg>", ""])


def contact_sheet(images, path):
    """Every size at 1:1, then the small ones enlarged, on both taskbar colours."""
    zoomed = [im.resize((im.width * 6, im.height * 6), Image.Resampling.NEAREST)
              for size, im in images.items() if size <= 32]
    rows = [list(images.values()), zoomed]
    width = max(sum(im.width + 20 for im in row) for row in rows) + 20
    heights = [max(im.height for im in row) + 40 for row in rows]
    sheet = Image.new("RGB", (width, 2 * sum(heights)))
    y = 0
    for back in ("#1f1f1f", "#f3f3f3"):
        for row, height in zip(rows, heights):
            sheet.paste(back, (0, y, width, y + height))
            x = 20
            for im in row:
                sheet.paste(im, (x, y + 20), im)
                x += im.width + 20
            y += height
    sheet.save(path)


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--sheet", help="also write a preview of all sizes to this file")
    args = parser.parse_args()

    images = {size: render(size) for size in LAYOUTS}
    images[256].save(HERE / "icon.png", optimize=True)
    (HERE / "icon.svg").write_text(svg(), encoding="utf-8", newline="\n")
    images[256].save(HERE / "icon.ico", sizes=[(s, s) for s in images],
                     append_images=[im for s, im in images.items() if s != 256])

    # Read the file back: each size must be the hand-tuned one, not a downscale.
    with Image.open(HERE / "icon.ico") as ico:
        assert ico.ico.sizes() == {(s, s) for s in images}
        for s, im in images.items():
            assert ico.ico.getimage((s, s)).convert("RGBA").tobytes() == im.tobytes(), s
    print("icon.ico sizes:", ", ".join(map(str, images)))
    if args.sheet:
        contact_sheet(images, args.sheet)


if __name__ == "__main__":
    main()
