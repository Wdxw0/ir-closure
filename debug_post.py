# -*- coding: utf-8 -*-
"""Why is a post (not) used?   python debug_post.py "جزیره کیش"
Finds cached posts containing the text, shows the raw text, the classifier gate and the extracted events."""
import sys, json, os
from datetime import datetime
import extract as X
HERE = os.path.dirname(os.path.abspath(__file__))
q = sys.argv[1] if len(sys.argv) > 1 else "جزیره کیش"
cache = json.load(open(os.path.join(HERE, "posts_cache.json"), encoding="utf-8"))
model = None
mp = os.path.join(HERE, "model.joblib")
if os.path.exists(mp):
    import classifier
    model = classifier.load(mp)
for k, p in cache.items():
    if q in p["text"]:
        print("=" * 70); print(p["time"], p.get("url")); print(repr(p["text"]))
        if model is not None:
            print("gate probability:", classifier.predict(model, [p["text"]])[0], "| looks_national:", X.looks_national(p["text"]))
        ev = X.analyze_post(p["text"], datetime.strptime(p["time"], "%Y-%m-%d %H:%M"), p.get("id", 0), p.get("url", ""))
        print("events:", [(e.province, e.polarity, e.level, e.scope, e.cities, len(e.dates)) for e in ev])