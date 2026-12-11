# -*- coding: utf-8 -*-
"""Match geoBoundaries ADM2 polygons (English names) to Persian county names. Dev tool; output: county_match.json"""
import json, re, collections, difflib, sys
from shapely.geometry import shape, Point
from scipy.optimize import linear_sum_assignment
import numpy as np
from provinces import PROVINCES
import extract as X
norm = X.norm

adm1 = json.load(open("iran_provinces.geojson", encoding="utf-8"))
by_geo = {p["geo"]: p["id"] for p in PROVINCES}
prov_geoms = collections.defaultdict(list)
for f in adm1["features"]:
    prov_geoms[by_geo[f["properties"]["shapeName"]]].append(shape(f["geometry"]))
adm2 = json.load(open("iran_counties.geojson", encoding="utf-8"))["features"]

def province_of(geom):
    pt = geom.representative_point()
    for pid, gs in prov_geoms.items():
        if any(g.contains(pt) for g in gs):
            return pid
    best = min(((g.distance(pt), pid) for pid, gs in prov_geoms.items() for g in gs))
    return best[1]

a = json.load(open("/tmp/dl/a/package/dist/iran.json", encoding="utf-8"))
key = lambda n: norm(n).replace(" ", "")
pid_of = {key(p["fa"]): p["id"] for p in PROVINCES}; pid_of[key("چهار محال و بختیاری")] = "chaharmahal"
fa_counties = collections.defaultdict(set)
for x in a:
    fa_counties[pid_of[key(x["province_name"])]].add(norm(x["county_name"]).strip())

# --- consonant skeletons -------------------------------------------------------------
FA = {"ب": "b", "پ": "p", "ت": "t", "ط": "t", "ث": "s", "س": "s", "ص": "s", "ج": "j", "چ": "C", "ح": "h", "ه": "h",
      "خ": "x", "د": "d", "ذ": "z", "ز": "z", "ض": "z", "ظ": "z", "ر": "r", "ژ": "Z", "ش": "S", "غ": "q", "ق": "q",
      "ف": "f", "ک": "k", "گ": "g", "ل": "l", "م": "m", "ن": "n", "و": "v"}
def fa_skel(s):
    s = re.sub(r"^(?:شهرستان|بخش)\s+", "", s)
    out = "".join(FA.get(c, "") for c in s)
    return re.sub(r"(.)\1+", r"\1", out)
def en_skel(s):
    s = s.lower()
    s = re.sub(r"\b(?:county|shahrestan)\b", " ", s)
    s = re.sub(r"[^a-z]", "", s)
    for a_, b_ in (("kh", "x"), ("sh", "S"), ("ch", "C"), ("gh", "q"), ("zh", "Z"), ("ph", "f"), ("ck", "k"), ("c", "k"), ("w", "v"), ("x", "x")):
        s = s.replace(a_, b_)
    s = re.sub(r"[aeiouy]", "", s)
    s = s.replace("e", "")
    s = s.translate(str.maketrans({"q": "q", "g": "g"}))
    s = s.replace("z", "z")
    return re.sub(r"(.)\1+", r"\1", s)

def sim(e, f):
    A, B = en_skel(e), fa_skel(f)
    if not A or not B:
        return 0
    return difflib.SequenceMatcher(None, A, B).ratio()

OVERRIDES = json.load(open("county_overrides.json", encoding="utf-8")) if __import__("os").path.exists("county_overrides.json") else {}
polys = collections.defaultdict(list)
res = {}
for i, f in enumerate(adm2):
    g = shape(f["geometry"])
    en = f["properties"]["shapeName"]
    if en in OVERRIDES:
        res[i] = {"province": OVERRIDES[en].get("province") or province_of(g), "en": en, "fa": OVERRIDES[en]["fa"], "score": 1.0}
        continue
    polys[province_of(g)].append((i, en))
report = []
for pid, items in polys.items():
    fas = sorted(fa_counties[pid])
    M = np.array([[sim(en, fa) for fa in fas] for _, en in items]) if fas else np.zeros((len(items), 0))
    r, c = linear_sum_assignment(-M) if fas else ([], [])
    got = {}
    for ri, ci in zip(r, c):
        got[ri] = (fas[ci], M[ri, ci])
    for k, (i, en) in enumerate(items):
        fa, sc = got.get(k, (None, 0))
        res[i] = {"province": pid, "en": en, "fa": fa if sc >= 0.6 else None, "score": round(float(sc), 2), "guess": fa}
        if sc < 0.8:
            report.append((pid, en, fa, round(float(sc), 2)))
    unused = set(fas) - {v["fa"] for v in res.values() if v["province"] == pid}
    if unused:
        report.append((pid, "UNUSED-FA", sorted(unused), None))
json.dump(res, open("county_match.json", "w", encoding="utf-8"), ensure_ascii=False, indent=0)
print(len(res), "polygons;", sum(1 for v in res.values() if v["fa"]), "matched at >=0.6;", sum(1 for v in res.values() if v["score"] >= 0.8), "at >=0.8")
for r_ in report: print(r_)
