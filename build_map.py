# -*- coding: utf-8 -*-
"""Turns iran_provinces.geojson (geoBoundaries, CC-BY) into map_data.js (simplified SVG paths). Run once."""
import json, math, os
from provinces import PROVINCES

HERE = os.path.dirname(os.path.abspath(__file__))
TOL = 0.012  # degrees


def rdp(pts, tol):
    if len(pts) < 3:
        return pts
    (x1, y1), (x2, y2) = pts[0], pts[-1]
    dx, dy = x2 - x1, y2 - y1
    n = math.hypot(dx, dy) or 1e-12
    best, idx = 0, 0
    for i in range(1, len(pts) - 1):
        d = abs(dy * pts[i][0] - dx * pts[i][1] + x2 * y1 - y2 * x1) / n
        if d > best:
            best, idx = d, i
    if best > tol:
        return rdp(pts[:idx + 1], tol)[:-1] + rdp(pts[idx:], tol)
    return [pts[0], pts[-1]]


g = json.load(open(os.path.join(HERE, "iran_provinces.geojson"), encoding="utf-8"))
by_geo = {p["geo"]: p["id"] for p in PROVINCES}
polys = {}
for f in g["features"]:
    pid = by_geo[f["properties"]["shapeName"]]
    geom = f["geometry"]
    ps = geom["coordinates"] if geom["type"] == "MultiPolygon" else [geom["coordinates"]]
    polys.setdefault(pid, []).extend(ps)
assert len(polys) == 31, len(polys)

lons = [x for ps in polys.values() for p in ps for x, _ in p[0]]
lats = [y for ps in polys.values() for p in ps for _, y in p[0]]
k = math.cos(math.radians((min(lats) + max(lats)) / 2))
X0, Y1 = min(lons), max(lats)
S = 100  # px per degree
proj = lambda x, y: ((x - X0) * k * S, (Y1 - y) * S)
W, H = (max(lons) - X0) * k * S, (Y1 - min(lats)) * S

out, labels = {}, {}
for pid, ps in polys.items():
    d, best = [], (0, None)
    for p in ps:
        for ring in p[:1]:
            pts = [tuple(c[:2]) for c in ring]
            m = len(pts) // 2
            r = rdp(pts[:m + 1], TOL)[:-1] + rdp(pts[m:], TOL)
            if len(r) < 4:
                continue
            pr = [proj(x, y) for x, y in r]
            d.append("M" + "L".join(f"{x:.1f},{y:.1f}" for x, y in pr) + "Z")
            xs, ys = [a for a, _ in pr], [b for _, b in pr]
            area = (max(xs) - min(xs)) * (max(ys) - min(ys))
            if area > best[0]:
                best = (area, ((min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2))
    out[pid] = "".join(d)
    labels[pid] = [round(best[1][0], 1), round(best[1][1], 1)]

meta = {p["id"]: {"fa": p["fa"], "en": p["en"]} for p in PROVINCES}
js = "window.MAP = " + json.dumps({"w": round(W), "h": round(H), "paths": out, "labels": labels, "names": meta},
                                   ensure_ascii=False) + ";\n"
open(os.path.join(HERE, "map_data.js"), "w", encoding="utf-8").write(js)
print(f"map_data.js: {len(js)//1024} KB, {W:.0f}x{H:.0f}")
