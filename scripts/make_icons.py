"""Draws the Sift icon (a funnel: many lines in, one amber drop out) without any libraries.
Writes sift/web/static/icons/: icon.svg, icon-<size>.png, icon.ico (Windows), icon.icns (macOS).
Run: python scripts/make_icons.py"""
import math
import struct
import zlib
from pathlib import Path

OUT = Path(__file__).resolve().parent.parent / "sift" / "web" / "static" / "icons"
TOP, BOTTOM = (0x26, 0x33, 0x4a), (0x14, 0x1a, 0x24)   # background gradient
LINE = (0xe9, 0xeb, 0xe4)
AMBER = (0xe3, 0xa3, 0x2c)
# shapes in a 0..1 box
LINES = [(0.30, 0.66), (0.43, 0.48), (0.56, 0.30)]      # (y, width)
STROKE = 0.075
DROP = (0.5, 0.75, 0.085)                                # x, y, radius
RADIUS = 0.225                                           # corner radius


def sd_round_rect(x, y, half, r):
    qx, qy = abs(x - 0.5) - half + r, abs(y - 0.5) - half + r
    return math.hypot(max(qx, 0), max(qy, 0)) + min(max(qx, qy), 0) - r


def sd_capsule(x, y, cy, w, t):
    hx = w / 2 - t / 2
    dx = max(abs(x - 0.5) - hx, 0)
    return math.hypot(dx, y - cy) - t / 2


def cover(d, px):
    return max(0.0, min(1.0, 0.5 - d / px))


def render(size: int) -> bytes:
    px = 1.0 / size
    rows = []
    for j in range(size):
        y = (j + 0.5) / size
        bg = tuple(round(TOP[k] + (BOTTOM[k] - TOP[k]) * y) for k in range(3))
        row = bytearray([0])
        for i in range(size):
            x = (i + 0.5) / size
            a_bg = cover(sd_round_rect(x, y, 0.5, RADIUS), px)
            if a_bg <= 0:
                row += b"\0\0\0\0"
                continue
            c = list(bg)
            for cy, w in LINES:
                a = cover(sd_capsule(x, y, cy, w, STROKE), px) * 0.92
                if a:
                    c = [c[k] + (LINE[k] - c[k]) * a for k in range(3)]
            a = cover(math.hypot(x - DROP[0], y - DROP[1]) - DROP[2], px)
            if a:
                c = [c[k] + (AMBER[k] - c[k]) * a for k in range(3)]
            row += bytes([round(c[0]), round(c[1]), round(c[2]), round(255 * a_bg)])
        rows.append(bytes(row))

    def chunk(t, d):
        return struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d) & 0xFFFFFFFF)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", size, size, 8, 6, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(b"".join(rows), 9)) + chunk(b"IEND", b""))


def svg() -> str:
    s = 512
    lines = "".join(
        f'<line x1="{(0.5 - w / 2 + STROKE / 2) * s:.1f}" y1="{cy * s:.1f}" x2="{(0.5 + w / 2 - STROKE / 2) * s:.1f}" '
        f'y2="{cy * s:.1f}" stroke="#e9ebe4" stroke-opacity=".92" stroke-width="{STROKE * s:.1f}" stroke-linecap="round"/>'
        for cy, w in LINES)
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {s} {s}">'
            f'<defs><linearGradient id="g" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#26334a"/>'
            f'<stop offset="1" stop-color="#141a24"/></linearGradient></defs>'
            f'<rect width="{s}" height="{s}" rx="{RADIUS * s:.1f}" fill="url(#g)"/>{lines}'
            f'<circle cx="{DROP[0] * s:.1f}" cy="{DROP[1] * s:.1f}" r="{DROP[2] * s:.1f}" fill="#e3a32c"/></svg>\n')


def ico(pngs: dict[int, bytes]) -> bytes:
    sizes = sorted(pngs)
    head = struct.pack("<HHH", 0, 1, len(sizes))
    offset = 6 + 16 * len(sizes)
    entries, data = b"", b""
    for sz in sizes:
        p = pngs[sz]
        entries += struct.pack("<BBBBHHII", sz % 256, sz % 256, 0, 0, 1, 32, len(p), offset + len(data))
        data += p
    return head + entries + data


def icns(pngs: dict[int, bytes]) -> bytes:
    body = b""
    for kind, sz in ((b"ic07", 128), (b"ic08", 256), (b"ic09", 512)):
        body += kind + struct.pack(">I", 8 + len(pngs[sz])) + pngs[sz]
    return b"icns" + struct.pack(">I", 8 + len(body)) + body


if __name__ == "__main__":
    OUT.mkdir(parents=True, exist_ok=True)
    pngs = {sz: render(sz) for sz in (16, 32, 48, 64, 128, 256, 512)}
    for sz in (64, 256, 512):
        (OUT / f"icon-{sz}.png").write_bytes(pngs[sz])
    (OUT / "icon.svg").write_text(svg())
    (OUT / "icon.ico").write_bytes(ico({k: pngs[k] for k in (16, 32, 48, 64, 256)}))
    (OUT / "icon.icns").write_bytes(icns(pngs))
    print("written to", OUT)
