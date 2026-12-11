# -*- coding: utf-8 -*-
"""Dev tool. Builds ALL map geometry from one source so provinces and counties always line up:
   iran_counties.geojson (geoBoundaries ADM2, CC BY 4.0) + county_match.json (match_counties.py)
   -> map_data.js (provinces = union of their counties), counties_data.js, counties.py (name lookup)."""
import json, re, collections
import shapely
from shapely.geometry import shape, Polygon, MultiPolygon
from shapely.ops import unary_union
from shapely.validation import make_valid
import extract as X
from provinces import PROVINCES
norm = X.norm
TOL = 0.012     # degrees (~1.2 km) shared-edge-preserving simplification
S = 100         # px per degree

match = json.load(open("county_match.json", encoding="utf-8"))
adm2 = json.load(open("iran_counties.geojson", encoding="utf-8"))["features"]
a = json.load(open("/tmp/dl/a/package/dist/iran.json", encoding="utf-8"))
key = lambda n: norm(n).replace(" ", "")
pid_of = {key(p["fa"]): p["id"] for p in PROVINCES}; pid_of[key("چهار محال و بختیاری")] = "chaharmahal"
slug = lambda s: re.sub(r"[^A-Za-z0-9]+", "-", s).strip("-").lower()

# ---- geometry: simplify as one coverage (shared borders stay shared), then close the lake hole
geoms = [make_valid(shape(f["geometry"])) for f in adm2]
simp = list(shapely.coverage_simplify(geoms, TOL))
simp = [g if g.geom_type in ("Polygon", "MultiPolygon") else unary_union([x for x in g.geoms if x.geom_type in ("Polygon", "MultiPolygon")]) for g in simp]
U = unary_union(simp)
holes = [Polygon(r) for p in getattr(U, "geoms", [U]) for r in p.interiors]
for h in holes:                         # e.g. Lake Urmia: give it to the county sharing the longest border
    best = max(range(len(simp)), key=lambda i: simp[i].intersection(h.buffer(1e-4)).area)
    simp[best] = unary_union([simp[best], h])
    print("filled a hole of", round(h.area, 3), "deg2 into", match[str(best)]["en"])

# the capital city is a separate polygon inside Tehran county: merge it into the county (one "Tehran" shape)
DROP = set()
for _prov, _city_en, _county_en in [("tehran", "City of Tehran", "Tehran"), ("isfahan", "Isfahan", "Isfahan County")]:
    _ci = next(i for i in range(len(adm2)) if match[str(i)]["en"] == _city_en and match[str(i)]["province"] == _prov)
    _ti = next(i for i in range(len(adm2)) if match[str(i)]["en"] == _county_en and match[str(i)]["province"] == _prov)
    simp[_ti] = unary_union([simp[_ti], simp[_ci]])
    DROP.add(_ci)

# ---- ids, names
ids = {}
for i in range(len(adm2)):
    m = match[str(i)]; cid = f'{m["province"]}:{slug(m["en"])}'
    n = 2
    while cid in ids.values():
        cid = f'{m["province"]}:{slug(m["en"])}-{n}'; n += 1
    ids[i] = cid
FA_OVERRIDE = {"City of Tehran": "شهر تهران"}      # the capital city and the rest of Tehran county are separate polygons
for i in range(len(adm2)):
    if match[str(i)]["en"] == "Abumusa":
        match[str(i)]["en"] = "Abu Musa"      # name only; the id stays
    if match[str(i)]["en"] in FA_OVERRIDE:
        match[str(i)]["fa"] = FA_OVERRIDE[match[str(i)]["en"]]

# ---- projection from the union extent
minx, miny, maxx, maxy = unary_union(simp).bounds
k = __import__("math").cos(__import__("math").radians((miny + maxy) / 2))
W, H = (maxx - minx) * k * S, (maxy - miny) * S
P = lambda x, y: ((x - minx) * k * S, (maxy - y) * S)

def path(geom):
    d = []
    for poly in getattr(geom, "geoms", [geom]):
        if poly.geom_type != "Polygon" or poly.is_empty:
            continue
        for ring in [poly.exterior] + list(poly.interiors):
            d.append("M" + "L".join("%.1f,%.1f" % P(x, y) for x, y in list(ring.coords)[:-1]) + "Z")
    return "".join(d)

by_prov = collections.defaultdict(list)
counties_js, COUNTIES = collections.defaultdict(list), {}
for i, g in enumerate(simp):
    if i in DROP:
        continue
    m = match[str(i)]
    by_prov[m["province"]].append(g)
    counties_js[m["province"]].append({"id": ids[i], "fa": m["fa"], "en": m["en"], "d": path(g)})
    COUNTIES[ids[i]] = {"province": m["province"], "fa": m["fa"], "en": m["en"]}
prov_paths, labels = {}, {}
for pid, gs in by_prov.items():
    u = unary_union(gs)
    u = unary_union([Polygon(p.exterior) for p in getattr(u, "geoms", [u])])     # no holes in a province
    prov_paths[pid] = path(u)
    big = max(getattr(u, "geoms", [u]), key=lambda p: p.area).representative_point()
    labels[pid] = [round(v, 1) for v in P(big.x, big.y)]
assert len(prov_paths) == 31, len(prov_paths)
# islands too small to see as polygons: drawn as clickable dots, linked to the county they belong to
# (name_fa, name_en, lon, lat, county id)
ISLANDS = [
    ("کیش", "Kish", 53.98, 26.54, "hormozgan:kish"),
    ("لاوان", "Lavan", 53.36, 26.80, "hormozgan:bandar-e-lengeh"),
    ("هنگام", "Hengam", 55.88, 26.64, "hormozgan:qeshm"),
    ("هرمز", "Hormuz", 56.46, 27.06, "hormozgan:hormuz"),
    ("لارک", "Larak", 56.36, 26.85, "hormozgan:hormuz"),
    ("ابوموسی", "Abu Musa", 55.03, 25.87, "hormozgan:abumusa"),
    ("سیری", "Sirri", 54.54, 25.90, "hormozgan:abumusa"),
    ("تنب بزرگ", "Greater Tunb", 55.31, 26.26, "hormozgan:abumusa"),
    ("تنب کوچک", "Lesser Tunb", 55.14, 26.24, "hormozgan:abumusa"),
    ("خارک", "Kharg", 50.31, 29.23, "bushehr:kharg"),
]
# Kish, Hormuz and Kharg are cities with their own districts (Ministry of Interior list): they get their own unit
# on the map, so a closure "in Kish" does not colour the whole Bandar-e-Lengeh county.  They follow their county
# when the county as a whole is closed.
UNITS = [("hormozgan:kish", "کیش", "Kish", "hormozgan:bandar-e-lengeh"),
         ("hormozgan:hormuz", "هرمز", "Hormuz", "hormozgan:qeshm"),
         ("bushehr:kharg", "خارک", "Kharg", "bushehr:bushehr")]
_pname = {x["id"]: x for js in counties_js.values() for x in js}
for uid, fa, en, par in UNITS:
    pid_ = uid.split(":")[0]
    counties_js[pid_].append({"id": uid, "fa": fa, "en": en, "d": "", "pf": _pname[par]["fa"], "pe": _pname[par]["en"]})
    COUNTIES[uid] = {"province": pid_, "fa": fa, "en": en, "parent": par}
_ids = {c for js in counties_js.values() for c in (x["id"] for x in js)}
from shapely.geometry import Point
from shapely import affinity
_parts = [q for g in simp for q in getattr(g, "geoms", [g]) if q.geom_type == "Polygon"]
isl, _used = [], set()
for fa, en, lon, lat, cid in ISLANDS:
    assert cid in _ids, cid
    pt = Point(lon, lat)
    j = min(range(len(_parts)), key=lambda i: _parts[i].distance(pt))
    assert _parts[j].distance(pt) < 0.01 and j not in _used, (en, _parts[j].distance(pt))
    _used.add(j)
    g = _parts[j]
    # the real outline, drawn larger than life so it can be seen and tapped (about 15 px at full-country zoom)
    x0, y0, x1, y1 = g.bounds
    f = max(1.0, min(12.0, 16.0 / (max(x1 - x0, y1 - y0) * k * S)))
    g2 = affinity.scale(g, f, f, origin=g.centroid)
    others = [q for i, q in enumerate(_parts) if i != j]
    while f > 1.0 and any(g2.distance(q) < 0.004 for q in others if q.distance(g) < 0.5):   # never grow into a neighbour (Hengam is only 2 km off Qeshm)
        f = max(1.0, f * 0.9)
        g2 = affinity.scale(g, f, f, origin=g.centroid)
    x, y = P(g.centroid.x, g.centroid.y)
    isl.append({"fa": fa, "en": en, "x": round(x, 1), "y": round(y, 1), "d": path(g2), "c": cid, "p": cid.split(":")[0]})
# the real island shapes are drawn as the island dots, so take them out of their county's own outline:
# picking or hovering a county then never drags its islands along
from shapely.geometry import MultiPolygon
_by_cid = {x["id"]: x for js in counties_js.values() for x in js}
for i, g in enumerate(simp):
    if i in DROP:
        continue
    ps = [q for q in getattr(g, "geoms", [g]) if q.geom_type == "Polygon"]
    keep = [q for q in ps if not any(q.equals(_parts[j]) for j in _used)]
    if len(keep) != len(ps):
        _by_cid[ids[i]]["d"] = path(MultiPolygon(keep)) if keep else ""
meta = {p["id"]: {"fa": p["fa"], "en": p["en"]} for p in PROVINCES}
open("map_data.js", "w", encoding="utf-8").write("window.MAP = " + json.dumps(
    {"w": round(W), "h": round(H), "paths": prov_paths, "labels": labels, "names": meta, "islands": isl}, ensure_ascii=False, separators=(",", ":")) + ";\n")
open("counties_data.js", "w", encoding="utf-8").write("window.COUNTIES = " + json.dumps(counties_js, ensure_ascii=False, separators=(",", ":")) + ";\n")

# ---- name lookup (city or county name -> county id), from the Ministry of Interior list
fa_to_cid = collections.defaultdict(dict)
for cid, c in COUNTIES.items():
    fa_to_cid[c["province"]][norm(c["fa"]).strip()] = cid
name2 = collections.defaultdict(dict)
for pid, d in fa_to_cid.items():
    name2[pid].update(d)
for x in a:
    pid = pid_of[key(x["province_name"])]
    cid = fa_to_cid[pid].get(norm(x["county_name"]).strip())
    if cid:
        name2[pid].setdefault(norm(x["city_name"]).strip(), cid)
for _n, _u in [("لارک", "hormozgan:hormuz"), ("جزیره کیش", "hormozgan:kish"), ("جزیره هرمز", "hormozgan:hormuz"), ("جزیره خارک", "bushehr:kharg")]:
    name2[_u.split(":")[0]][_n] = _u
name2["yazd"].setdefault("صدوق", fa_to_cid["yazd"].get("اشکذر"))
# "Tehran" can mean the capital city or the county around it: both light up
tc = [c for c, v in COUNTIES.items() if v["province"] == "tehran" and v["en"] in ("Tehran", "City of Tehran")]
name2["tehran"]["تهران"] = tc
body = "# -*- coding: utf-8 -*-\n\"\"\"Generated by build_counties.py. COUNTIES: id -> province/fa/en.  NAME2COUNTY: province -> {city or county name: county id (or list of ids)}.\nBorders: geoBoundaries (CC BY 4.0). Names: Iran Ministry of Interior list.\"\"\"\n"
body += "COUNTIES = " + json.dumps(COUNTIES, ensure_ascii=False, indent=0) + "\nNAME2COUNTY = " + json.dumps(name2, ensure_ascii=False, indent=0) + "\n"
open("counties.py", "w", encoding="utf-8").write(body)

# ---- search index for the page: [persian, english, province id, county id ("" for a province), kind]
sidx = [[p["fa"], p["en"], p["id"], "", "p"] for p in PROVINCES]
_cnames = set()
for cid, c in COUNTIES.items():
    _cnames.add((c["province"], norm(c["fa"]).strip()))
    if cid == "isfahan:isfahan-county":
        sidx.append([c["fa"], "Isfahan", c["province"], cid, "m"])
        continue
    if cid == "tehran:tehran":
        sidx.append(["تهران", "Tehran", "tehran", cid, "m"])    # the capital (county and city are one shape now)
        continue
    if not _by_cid[cid]["d"]:
        continue          # a county made only of islands (Abu Musa): the islands are searched one by one
    if c.get("parent") and any(x["fa"] == c["fa"] and x["c"] == cid for x in isl):
        continue          # Kish / Hormuz / Kharg are listed as islands below
    sidx.append([c["fa"], {"Abumusa": "Abu Musa"}.get(c["en"], c["en"]), c["province"], cid, "c"])
for n_, x in enumerate(isl):            # every island is searchable on its own; picking it selects only that island
    if x["en"]:
        sidx.append([x["fa"], x["en"], x["p"], x["c"], "i", n_])
for pid, d in name2.items():
    for nm, cid in d.items():
        if (pid, nm) in _cnames or nm.startswith("جزیره"):
            continue
        cid = cid[0] if isinstance(cid, list) else cid
        if cid:
            sidx.append([nm, "", pid, cid, "t"])
open("search_data.js", "w", encoding="utf-8").write("window.SEARCH = " + json.dumps(sidx, ensure_ascii=False, separators=(",", ":")) + ";\n")
print(len(sidx), "search entries")
print(len(COUNTIES), "counties;", len(open("counties_data.js", encoding="utf-8").read()) // 1024, "KB counties;", len(open("map_data.js", encoding="utf-8").read()) // 1024, "KB provinces; map", round(W), "x", round(H))