# -*- coding: utf-8 -*-
"""
Trains the classifier on your labeled posts and saves it as model.joblib.

    python train_model.py                      (reads my_headlines.csv next to this file)
    python train_model.py --data other.csv --out model.joblib

Re-run it whenever you add newly labeled posts (see label_helper.py). The news wording changes
from day to day, so retraining every few days keeps the filter sharp.
"""
import argparse
import csv
import sys

import classifier


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", default="my_headlines.csv")
    ap.add_argument("--out", default="model.joblib")
    args = ap.parse_args()

    texts, labels, skipped = [], [], 0
    try:
        with open(args.data, encoding="utf-8-sig", newline="") as f:
            for r in csv.DictReader(f):
                lab = r["label"].strip().lower()
                pid = int(r["post_id"]) if (r.get("post_id") or "").isdigit() else 0
                if lab not in ("yes", "no"):
                    continue
                if pid in classifier.AMBIGUOUS_IDS:
                    skipped += 1
                    continue
                texts.append(r["text"])
                labels.append(1 if lab == "yes" else 0)
    except FileNotFoundError:
        print(f"{args.data} not found. Put it next to this script.")
        return 1

    n_yes = sum(labels)
    if n_yes < 10 or len(labels) - n_yes < 10:
        print(f"Need at least 10 examples of each class (have {n_yes} yes, {len(labels) - n_yes} no).")
        return 1
    model = classifier.train(texts, labels)
    classifier.save(model, args.out)
    print(f"Trained on {len(texts)} posts ({n_yes} yes, {len(labels) - n_yes} no; "
          f"{skipped} ambiguous skipped). Saved {args.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
