"""Build the original 16 px Village sprite sheet using only the standard library."""
import struct
import zlib
from pathlib import Path

SIZE = 16
WIDTH = 16 * SIZE
HEIGHT = 34 * SIZE
pixels = bytearray(WIDTH * HEIGHT * 4)


def rect(tile, x, y, w, h, color):
    rgba = bytes.fromhex(color + "ff")
    for row in range(y, y + h):
        start = ((tile // 16 * SIZE + row) * WIDTH + tile % 16 * SIZE + x) * 4
        pixels[start:start + w * 4] = rgba * w


# Grass with sparse blades, a four-stage blueberry bush, stall and cottage.
rect(0, 0, 0, 16, 16, "94b577")
for x, y in [(1, 9), (10, 3), (13, 14)]:
    rect(0, x, y, 2, 1, "85aa70")
    rect(0, x + 1, y - 1, 1, 1, "a3bf80")
for stage in range(4):
    tile = 1 + stage
    rect(tile, 2, 12, 12, 2, "779661")
    rect(tile, 7, 10, 2, 4, "775338")
    for x, y, w, h, shade in [
        (2, 7, 12, 5, "305d44"), (4, 4, 8, 8, "396e47"),
        (6, 3, 4, 2, "58874c"), (2, 7, 5, 3, "598c52"),
        (9, 6, 5, 4, "4a804b"), (4, 5, 3, 2, "79a359"),
    ]:
        rect(tile, x, y, w, h, shade)
    for x, y in [(4, 8), (9, 5), (11, 9), (7, 10), (6, 5), (2, 10)][:stage * 2]:
        rect(tile, x, y, 2, 2, "613552")
        rect(tile, x, y, 1, 1, "df89a4")


def stamp(tile, rows, colors):
    for y, row in enumerate(rows):
        for x, ink in enumerate(row):
            if ink != ".":
                rect(tile, x, y, 1, 1, colors[ink])


stamp(5, [
    "................", "...wwwwwwwwww...", "..rrrcccrrcccr..",
    ".rrrcccrrrcccrr.", ".RRRCCCRRRCCCRR.", ".RR.CC.RR.CC.RR.",
    "..W..........W..", "..w..........w..", "..w..bb..gg..w..", "..w.bBBbgGGg.w..",
    ".wwwwwwwwwwwwww.", ".WwwwwwwwwwwwwW.", "..WttttttttttW..", "..WTTTtTTTTtTW..",
    "..WWWWWWWWWWWW..", "................",
], dict(w="af8052", W="5b4235", r="e77f58", R="b24f40", c="ffe0a1", C="e7ba7c",
        b="865173", B="cf84a0", g="5e874d", G="9eae59", t="c6925e", T="ad7952"))
stamp(6, [
    "..........WW....", ".....RRRR.Ww....", "....RrrrrRRw....", "...RrrrRrrrR....",
    "..RrrrrrrrrrR...", ".RrrRrrrrRrrrR..", "RRRRRRRRRRRRRRR.", "..wcccccccccw...",
    "..wcWWccWWWcw...", "..wcBGccWDDcw...", "..wcGGccWDDcw...", "..wcccccWDdcw...",
    "..wwwwwwWDDww...", ".sssssssssssss..", "................", "................",
], dict(W="544235", w="98734e", R="864f3d", r="c57b51", c="f2d7a1", B="63888b",
        G="9eb8a3", D="855b3f", d="e7bc75", s="747e60"))

# Eight coats, four complexions, four hair colors and four silhouettes.
for avatar in range(512):
    tile = 16 + avatar
    coat = ["c45649", "4f88ae", "e8ad50", "755ba0", "388979", "bc6890", "7785bd", "b07849"][avatar % 8]
    skin = ["f3cb9e", "cf986c", "a47150", "805439"][(avatar // 8) % 4]
    hair = ["513e34", "ad6940", "d5ae72", "625461"][(avatar // 32) % 4]
    style = avatar // 128
    stamp(tile, [
        "................", "......hhhh......", ".....hhhhhh.....", ".....hhsssh.....",
        ".....hssses.....", "......ssss......", ".......ss.......", ".....ccffcc.....",
        "....scccfccs....", "....scccfccs....", ".....cccccc.....", "......bbbb......",
        "......b..b......", ".....ww..ww.....", "................", "................",
    ], dict(h=hair, s=skin, e="372e2f", c=coat, f="fde2a2", b="384550", w="503b32"))
    if style == 1:
        rect(tile, 4, 4, 2, 4, hair)
    elif style == 2:
        rect(tile, 5, 1, 6, 2, coat)
        rect(tile, 4, 3, 8, 1, "443f37")
    elif style == 3:
        rect(tile, 4, 0, 3, 3, hair)
        rect(tile, 4, 2, 3, 1, coat)


# Action badges. The four arrows share one rotated silhouette. Each remaining
# glyph uses a different outline so actions remain legible without color.
arrow = ["...x...", "..xxx..", ".xxxxx.", "...x...", "...x...", "...x...", "......."]
glyphs = []
for _ in range(4):
    glyphs.append((arrow, "cdeafa"))
    arrow = ["".join(row) for row in zip(*arrow[::-1])]
glyphs.extend([
    (["....xx.", "...xx..", "..x.x..", ".xx.xx.", "xxx.xxx", ".xx.xx.", "......."], "f1aac3"),  # berries
    (["...xx..", ".xx.xx.", "xxxxxxx", "xxxxx..", "xxxxxx.", ".xxxxx.", "..x.x.."], "ffba79"),  # bitten fruit
    ([".xxxx..", "..xxxx.", "...xxx.", "..xx...", ".xx....", "xx.....", "......."], "f3c38a"),  # hammer
    (["...x...", "...x...", ".x.x.x.", "..xxx..", "...x...", "x.....x", "xxxxxxx"], "bbe9ab"),  # buy into basket
    (["...x...", "..xxx..", ".x.x.x.", "...x...", "...x...", "x.....x", "xxxxxxx"], "ffd68a"),  # sell from basket
    ([".xxxxx.", "....xx.", "...xx..", "..xx...", ".xxxxx.", ".......", "......."], "d4c8ff"),  # rest
    ([".xxxxx.", "..x.x..", "...x...", "...x...", "..x.x..", ".xxxxx.", "......."], "e4e1d3"),  # wait
])
for index, (glyph, ink) in enumerate(glyphs, 528):
    rect(index, 1, 0, 14, 16, "35473f")
    rect(index, 0, 2, 16, 12, "35473f")
    for y, row in enumerate(glyph):
        for x, pixel in enumerate(row):
            if pixel == "x":
                rect(index, 1 + x * 2, 1 + y * 2, 2, 2, ink)

def chunk(name, data):
    return struct.pack(">I", len(data)) + name + data + struct.pack(">I", zlib.crc32(name + data))


scanlines = b"".join(b"\0" + pixels[y * WIDTH * 4:(y + 1) * WIDTH * 4] for y in range(HEIGHT))
png = b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", WIDTH, HEIGHT, 8, 6, 0, 0, 0))
Path(__file__).resolve().with_name("village.png").write_bytes(png + chunk(b"IDAT", zlib.compress(scanlines, 9)) + chunk(b"IEND", b""))
