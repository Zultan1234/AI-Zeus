"""V027 map: drawn from the running game once per terrain, then cached (sites/map_<world>.png + .json).

Heights come row by row (AIZ27_fnc_terrainRow, ~400 rows), roads square by square (AIZ27_fnc_roadsCell, 1 km squares).
Rendered with a light hypsometric palette, soft hill shading, pale blue sea and white roads - towns, tasks and people are
drawn live by the dashboard on top (crisp at every zoom)."""
from __future__ import annotations

import json
import math
import threading
import time
from pathlib import Path

import numpy as np

from zeus5.dsl import sqf_value as sqv
from zeus5.runtime import cprint

PX = 2048


class MapMaker:
    def __init__(self, ctx, root: Path, n: int = 400):
        self.ctx, self.root, self.n = ctx, Path(root), n
        self.world, self.size = None, None
        self.progress = {"stage": "waiting for the game", "done": 0, "total": 0}
        self.ready = False
        self._busy = threading.Lock()

    def paths(self):
        d = self.root / "sites"
        return d / f"map_{self.world}.png", d / f"map_{self.world}.json"

    def meta(self) -> dict:
        if not self.world:
            return {"ready": False, "progress": self.progress}
        png, js = self.paths()
        if js.exists() and png.exists():
            m = json.loads(js.read_text(encoding="utf-8"))
            m["ready"] = True
            return m
        return {"ready": False, "world": self.world, "size": self.size, "progress": self.progress}

    def ensure(self):
        """Background: learn the terrain, then draw it if it is not cached yet."""
        if not self._busy.acquire(blocking=False):
            return
        try:
            q = self.ctx["tools"]._q
            w = q("call AIZ27_fnc_world", timeout=8)
            if not (isinstance(w, list) and len(w) >= 2):
                return
            self.world, self.size = str(w[0]), float(w[1])
            png, js = self.paths()
            if png.exists() and js.exists():
                self.ready = True
                self.progress = {"stage": "ready", "done": 1, "total": 1}
                return
            cprint("system", f"V027 dashboard: drawing the {self.world} map from the game (once, ~2-4 min)...")
            h = self.heights(q)
            roads = self.roads(q)
            self.render(h, roads, png, js)
            self.ready = True
            self.progress = {"stage": "ready", "done": 1, "total": 1}
            cprint("system", f"V027 dashboard: map of {self.world} ready ({png.name})")
        except Exception as e:                             # noqa: BLE001
            self.progress = dict(self.progress, error=str(e)[:200])
            cprint("warn", f"V027 map: {e}")
        finally:
            self._busy.release()

    def heights(self, q) -> np.ndarray:
        n, step = self.n, self.size / self.n
        H = np.zeros((n, n), np.float32)
        self.progress = {"stage": "heights", "done": 0, "total": n}
        for r in range(n):
            y = r * step + step / 2
            for _ in range(3):
                s = q(f"[{y:.1f}, {step:.3f}, {n}] call AIZ27_fnc_terrainRow", timeout=15)
                if isinstance(s, str) and s.count(",") == n - 1:
                    H[r] = np.array([float(v) for v in s.split(",")], np.float32)
                    break
                time.sleep(0.3)
            self.progress["done"] = r + 1
        return H

    def roads(self, q) -> list:
        cell = 1024.0
        k = int(math.ceil(self.size / cell))
        out = []
        self.progress = {"stage": "roads", "done": 0, "total": k * k}
        for i in range(k):
            for j in range(k):
                s = q(f"[{i * cell}, {j * cell}, {cell}] call AIZ27_fnc_roadsCell", timeout=15)
                if isinstance(s, str) and s:
                    for seg in s.split(";"):
                        p = seg.split()
                        if len(p) == 5:
                            out.append([int(float(p[0])), int(float(p[1])), int(float(p[2])), int(float(p[3])), int(p[4])])
                self.progress["done"] = i * k + j + 1
        return out

    def render(self, H: np.ndarray, roads: list, png: Path, js: Path):
        img = render_image(H, roads, self.size)
        png.parent.mkdir(parents=True, exist_ok=True)
        img.save(png, optimize=True)
        js.write_text(json.dumps({"world": self.world, "size": self.size, "px": PX, "n": int(H.shape[0]), "roads": len(roads),
                                  "made": time.strftime("%Y-%m-%d %H:%M")}), encoding="utf-8")


def render_image(H: np.ndarray, roads: list, size: float, px: int = PX):
    from PIL import Image, ImageDraw, ImageFilter  # noqa: PLC0415
    n = H.shape[0]
    big = np.array(Image.fromarray(H.astype(np.float32), mode="F").resize((px, px), Image.BICUBIC))
    big = big[::-1]                                        # row 0 = north
    # hill shade (sun from the north-west)
    cell = size / px
    gy, gx = np.gradient(big, cell)
    slope = np.arctan(np.hypot(gx, gy) * 1.6)
    aspect = np.arctan2(-gx, gy)
    az, alt = math.radians(315), math.radians(45)
    shade = np.sin(alt) * np.cos(slope) + np.cos(alt) * np.sin(slope) * np.cos(az - aspect)
    shade = np.clip(shade, 0, 1)
    # colours: light, calm
    land_stops = [(0, (233, 238, 221)), (60, (226, 234, 208)), (150, (232, 230, 205)), (300, (236, 226, 204)),
                  (450, (229, 216, 196)), (700, (236, 232, 228))]
    rgb = np.zeros((px, px, 3), np.float32)
    hs = [s[0] for s in land_stops]
    for c in range(3):
        rgb[..., c] = np.interp(big, hs, [s[1][c] for s in land_stops])
    rgb *= (0.78 + 0.28 * shade)[..., None]
    water = big <= 0
    depth = np.clip(-big / 60.0, 0, 1)
    sea = np.stack([214 - 40 * depth, 233 - 28 * depth, 244 - 12 * depth], -1)
    rgb[water] = sea[water]
    # coast line
    edge = water ^ np.roll(water, 1, 0) | water ^ np.roll(water, 1, 1)
    rgb[edge] = (150, 182, 205)
    img = Image.fromarray(np.clip(rgb, 0, 255).astype(np.uint8), "RGB").filter(ImageFilter.SMOOTH)
    d = ImageDraw.Draw(img)
    k = px / size

    def xy(x, y):
        return (x * k, px - y * k)
    for kind, width, col in ((3, 2, (176, 160, 128)), (2, 4, (170, 170, 166)), (1, 6, (176, 150, 96))):
        for x1, y1, x2, y2, t in roads:
            if t == kind and math.dist((x1, y1), (x2, y2)) < 400:
                d.line([xy(x1, y1), xy(x2, y2)], fill=col, width=width)
    for kind, width, col in ((2, 2, (255, 255, 255)), (1, 4, (255, 226, 150))):
        for x1, y1, x2, y2, t in roads:
            if t == kind and math.dist((x1, y1), (x2, y2)) < 400:
                d.line([xy(x1, y1), xy(x2, y2)], fill=col, width=width)
    return img


def start(ctx, root) -> MapMaker:
    mm = MapMaker(ctx, root)
    ctx["mapmaker"] = mm

    def loop():
        while not mm.ready:
            try:
                st = ctx.get("state")
                if st is not None and st.ready():
                    mm.ensure()
            except Exception as e:                         # noqa: BLE001
                cprint("warn", f"V027 map loop: {e}")
            time.sleep(10)
    threading.Thread(target=loop, daemon=True, name="v027-map").start()
    return mm


_ = sqv
