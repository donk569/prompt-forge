#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""生成 PromptForge 应用图标（纯标准库，无第三方依赖）。"""
import math
import os
import struct
import zlib

SUP = 4          # 超采样倍数，用于抗锯齿
N = 256          # 输出尺寸


def lerp(a, b, t):
    return a + (b - a) * t


def in_round_rect(x, y, s, r):
    cx = min(max(x, r), s - r)
    cy = min(max(y, r), s - r)
    return (x - cx) ** 2 + (y - cy) ** 2 <= r * r


BOLT = [(0.58, 0.05), (0.23, 0.57), (0.46, 0.57),
        (0.36, 0.95), (0.77, 0.40), (0.54, 0.40)]


def bolt_polygon(s):
    pts = []
    for u, v in BOLT:
        pts.append((s * (0.22 + u * 0.56), s * (0.06 + v * 0.88)))
    return pts


def in_poly(x, y, pts):
    inside = False
    n = len(pts)
    j = n - 1
    for i in range(n):
        xi, yi = pts[i]
        xj, yj = pts[j]
        if ((yi > y) != (yj > y)) and (x < (xj - xi) * (y - yi) / (yj - yi + 1e-12) + xi):
            inside = not inside
        j = i
    return inside


def build_pixels():
    S = N * SUP
    R = S * 0.225
    c1 = (108, 140, 255)
    c2 = (162, 106, 255)
    bolt = bolt_polygon(S)

    # 先在超采样网格上算 RGBA
    hi = bytearray(S * S * 4)
    for y in range(S):
        row = y * S * 4
        for x in range(S):
            i = row + x * 4
            if not in_round_rect(x + 0.5, y + 0.5, S, R):
                continue
            t = (x + y) / (2.0 * S)
            r = int(lerp(c1[0], c2[0], t))
            g = int(lerp(c1[1], c2[1], t))
            b = int(lerp(c1[2], c2[2], t))
            if in_poly(x + 0.5, y + 0.5, bolt):
                r = g = b = 255
            hi[i] = r
            hi[i + 1] = g
            hi[i + 2] = b
            hi[i + 3] = 255

    # 降采样
    out = bytearray(N * N * 4)
    area = SUP * SUP
    for y in range(N):
        for x in range(N):
            ar = ag = ab = aa = 0
            for dy in range(SUP):
                base = ((y * SUP + dy) * S + x * SUP) * 4
                for dx in range(SUP):
                    p = base + dx * 4
                    a = hi[p + 3]
                    ar += hi[p] * a
                    ag += hi[p + 1] * a
                    ab += hi[p + 2] * a
                    aa += a
            o = (y * N + x) * 4
            if aa:
                out[o] = ar // aa
                out[o + 1] = ag // aa
                out[o + 2] = ab // aa
            out[o + 3] = aa // area
    return out


def png_bytes(rgba, size):
    raw = bytearray()
    stride = size * 4
    for y in range(size):
        raw.append(0)
        raw += rgba[y * stride:(y + 1) * stride]

    def chunk(tag, data):
        c = struct.pack(">I", len(data)) + tag + data
        return c + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)

    ihdr = struct.pack(">IIBBBBB", size, size, 8, 6, 0, 0, 0)
    return (b"\x89PNG\r\n\x1a\n"
            + chunk(b"IHDR", ihdr)
            + chunk(b"IDAT", zlib.compress(bytes(raw), 9))
            + chunk(b"IEND", b""))


def ico_bytes(png, size):
    header = struct.pack("<HHH", 0, 1, 1)
    entry = struct.pack("<BBBBHHII", 0 if size >= 256 else size,
                        0 if size >= 256 else size, 0, 0, 1, 32, len(png), 22)
    return header + entry + png


if __name__ == "__main__":
    rgba = build_pixels()
    png = png_bytes(rgba, N)
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "app.ico")
    with open(path, "wb") as f:
        f.write(ico_bytes(png, N))
    with open(path.replace(".ico", ".png"), "wb") as f:
        f.write(png)
    print("已生成:", path, len(open(path, "rb").read()), "bytes")
