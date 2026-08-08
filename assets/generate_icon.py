"""Generate application icon assets (app.ico + app.png)."""
from __future__ import annotations

import struct
import zlib
from pathlib import Path

ROOT = Path(__file__).resolve().parent
OUT_ICO = ROOT / 'app.ico'
OUT_PNG = ROOT / 'app.png'

BG_TOP = (37, 99, 235)       # #2563eb
BG_BOTTOM = (29, 78, 216)    # #1d4ed8
WHITE = (255, 255, 255, 255)
ACCENT = (191, 219, 254, 255)  # #bfdbfe


def _lerp(a: int, b: int, t: float) -> int:
    return int(a + (b - a) * t)


def _render_rgba(size: int) -> bytes:
    pixels = bytearray(size * size * 4)
    radius = size * 0.22
    cx = cy = (size - 1) / 2
    inset = size * 0.08

    for y in range(size):
        for x in range(size):
            idx = (y * size + x) * 4
            # Rounded square mask
            left = inset
            top = inset
            right = size - inset
            bottom = size - inset
            inside = True
            for px, py in (
                (left + radius, top + radius),
                (right - radius, top + radius),
                (left + radius, bottom - radius),
                (right - radius, bottom - radius),
            ):
                if (x < left or x > right or y < top or y > bottom):
                    if (x - px) ** 2 + (y - py) ** 2 > radius ** 2:
                        inside = False
                        break
            if not inside:
                pixels[idx:idx + 4] = (0, 0, 0, 0)
                continue

            t = y / max(size - 1, 1)
            r = _lerp(BG_TOP[0], BG_BOTTOM[0], t)
            g = _lerp(BG_TOP[1], BG_BOTTOM[1], t)
            b = _lerp(BG_TOP[2], BG_BOTTOM[2], t)
            pixels[idx:idx + 4] = (r, g, b, 255)

    def set_px(x: int, y: int, color: tuple[int, int, int, int]) -> None:
        if 0 <= x < size and 0 <= y < size:
            idx = (y * size + x) * 4
            if pixels[idx + 3] == 0:
                return
            pixels[idx:idx + 4] = color

    def draw_disk(px: float, py: float, pr: float, color: tuple[int, int, int, int]) -> None:
        r2 = pr * pr
        x0 = max(0, int(px - pr - 1))
        x1 = min(size - 1, int(px + pr + 1))
        y0 = max(0, int(py - pr - 1))
        y1 = min(size - 1, int(py + pr + 1))
        for y in range(y0, y1 + 1):
            for x in range(x0, x1 + 1):
                if (x - px) ** 2 + (y - py) ** 2 <= r2:
                    set_px(x, y, color)

    def draw_line(x0: float, y0: float, x1: float, y1: float, width: float, color: tuple[int, int, int, int]) -> None:
        steps = int(max(abs(x1 - x0), abs(y1 - y0), 1) * 3)
        for i in range(steps + 1):
            t = i / steps
            x = x0 + (x1 - x0) * t
            y = y0 + (y1 - y0) * t
            draw_disk(x, y, width / 2, color)

    stroke = max(2.0, size * 0.055)
    gap = size * 0.11
    card_w = size * 0.34
    card_h = size * 0.18
    start_x = cx - card_w / 2
    tops = [cy - gap - card_h, cy - card_h / 2, cy + gap]

    for top in tops:
        left = start_x
        right = start_x + card_w
        bottom = top + card_h
        draw_line(left, top, right, top, stroke, WHITE)
        draw_line(left, bottom, right, bottom, stroke, WHITE)
        draw_line(left, top, left, bottom, stroke, WHITE)
        draw_line(right, top, right, bottom, stroke, WHITE)
        dot_r = stroke * 0.55
        draw_disk(left + card_w * 0.22, top + card_h / 2, dot_r, ACCENT)
        draw_disk(left + card_w * 0.42, top + card_h / 2, dot_r, ACCENT)
        draw_disk(left + card_w * 0.62, top + card_h / 2, dot_r, ACCENT)

    return bytes(pixels)


def _png_chunk(tag: bytes, data: bytes) -> bytes:
    return struct.pack('>I', len(data)) + tag + data + struct.pack('>I', zlib.crc32(tag + data) & 0xFFFFFFFF)


def _write_png(path: Path, size: int, rgba: bytes) -> None:
    # Convert RGBA to RGB rows with filter byte 0
    raw = bytearray()
    for y in range(size):
        raw.append(0)
        row = rgba[y * size * 4:(y + 1) * size * 4]
        raw.extend(row[: size * 4])
    compressed = zlib.compress(bytes(raw), 9)
    ihdr = struct.pack('>IIBBBBB', size, size, 8, 6, 0, 0, 0)
    png = b'\x89PNG\r\n\x1a\n'
    png += _png_chunk(b'IHDR', ihdr)
    png += _png_chunk(b'IDAT', compressed)
    png += _png_chunk(b'IEND', b'')
    path.write_bytes(png)


def _write_ico(path: Path, sizes: list[int]) -> None:
    images: list[tuple[int, bytes]] = []
    for size in sizes:
        rgba = _render_rgba(size)
        # ICO stores BGRA bottom-up
        row_bytes = size * 4
        bgra = bytearray(size * row_bytes)
        for y in range(size):
            src_y = size - 1 - y
            for x in range(size):
                si = (src_y * size + x) * 4
                di = y * row_bytes + x * 4
                r, g, b, a = rgba[si], rgba[si + 1], rgba[si + 2], rgba[si + 3]
                bgra[di:di + 4] = (b, g, r, a)
        images.append((size, bytes(bgra)))

    header = struct.pack('<HHH', 0, 1, len(images))
    offset = 6 + 16 * len(images)
    entries = bytearray()
    blobs = bytearray()
    for size, data in images:
        w = 0 if size >= 256 else size
        h = 0 if size >= 256 else size
        entries.extend(struct.pack('<BBBBHHII', w, h, 0, 0, 1, 32, len(data), offset))
        blobs.extend(data)
        offset += len(data)
    path.write_bytes(header + bytes(entries) + bytes(blobs))


def main() -> None:
    _write_png(OUT_PNG, 256, _render_rgba(256))
    _write_ico(OUT_ICO, [16, 24, 32, 48, 64, 128, 256])
    print(f'Wrote {OUT_ICO}')
    print(f'Wrote {OUT_PNG}')


if __name__ == '__main__':
    main()
