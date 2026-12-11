# -*- coding: utf-8 -*-
"""
The small trained classifier: "does this post announce a school closure / online classes?"
(model B from test_tfidf_v2.py: character n-grams + whole words + a few hand-made features).

It is only the FIRST filter. extract.py then decides province, day, grade level, and
closed-vs-in-person, so this model never has to understand all of that.

  train(texts, labels)        -> fitted model
  save(model, path) / load(path)
  predict(model, texts)       -> probability of "yes" per text
"""
import re

import joblib
import numpy as np
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import FeatureUnion, make_pipeline
from sklearn.preprocessing import FunctionTransformer

PERSIAN = "ء-ۿ"
SCHOOL_WORDS = ("مدرس", "مدارس", "دانش آموز", "کودکستان", "مهد")

# Short unsourced claims whose labels were applied inconsistently; left out of training.
AMBIGUOUS_IDS = {34536, 34572, 34610, 34637, 34857, 34568, 34642}


def prep(t):
    t = t.replace("ي", "ی").replace("ك", "ک").replace("‌", " ")
    t = re.sub(r"[۰-۹٠-٩0-9]+", "0", t)
    t = re.sub(r"https?://\S+", " url ", t)
    t = re.sub(r"غیر\s*حضوری", "غیرحضوری", t)
    return " ".join(t.split())


def hand_features(texts):
    rows = []
    for t in texts:
        online = "غیرحضوری" in t or "مجازی" in t
        in_person = re.search(rf"(?<![{PERSIAN}])حضوری", t) is not None
        open_word = "دایر" in t
        uni_only = "دانشگاه" in t and not any(w in t for w in SCHOOL_WORDS)
        question = "؟" in t or "?" in t
        rows.append([online, in_person, open_word, uni_only, question])
    return np.array(rows, dtype=float)


def _build():
    feats = FeatureUnion([
        ("char", TfidfVectorizer(analyzer="char_wb", ngram_range=(2, 5), sublinear_tf=True, min_df=2)),
        ("word", TfidfVectorizer(analyzer="word", token_pattern=rf"[{PERSIAN}]+",
                                 ngram_range=(1, 2), sublinear_tf=True, min_df=2)),
        ("hand", FunctionTransformer(hand_features)),
    ])
    return make_pipeline(feats, LogisticRegression(C=10, class_weight="balanced", max_iter=3000))


def train(texts, labels):
    """labels: 1 = closure announcement, 0 = anything else"""
    model = _build()
    model.fit([prep(t) for t in texts], np.asarray(labels))
    return model


def predict(model, texts):
    return model.predict_proba([prep(t) for t in texts])[:, 1]


def save(model, path):
    joblib.dump(model, path)


def load(path):
    return joblib.load(path)
