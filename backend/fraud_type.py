"""Serve the exported TF-IDF and multinomial logistic regression model."""

from collections import Counter
from functools import lru_cache
import json
from math import exp, log, sqrt
from pathlib import Path
import re

MODEL_DIR = Path(__file__).resolve().parent / "models"
WORD = re.compile(r"[a-z0-9]{2,}")
NON_LATIN = re.compile(r"[\u0900-\u097f\u0c00-\u0c7f]")


def features(text):
    words = WORD.findall(text.lower())
    return [*words, *(f"{first} {second}" for first, second in zip(words, words[1:]))]


def model_probabilities(model, text):
    counts = Counter(features(text))
    values = {
        token: (1 + log(count)) * model["terms"][token][0]
        for token, count in counts.items() if token in model["terms"]
    }
    if not values:
        return None
    norm = sqrt(sum(value * value for value in values.values()))
    logits = model["intercept"].copy()
    for token, value in values.items():
        for index, weight in enumerate(model["terms"][token][1:]):
            logits[index] += weight * value / norm
    maximum = max(logits)
    weights = [exp(logit - maximum) for logit in logits]
    total = sum(weights)
    return [weight / total for weight in weights]


def select_type(model, probabilities, minimum, margin):
    if not probabilities:
        return None
    best, second = sorted(range(len(probabilities)), key=probabilities.__getitem__, reverse=True)[:2]
    if probabilities[best] >= minimum and probabilities[best] - probabilities[second] >= margin:
        return model["labels"][best]
    return None


@lru_cache(maxsize=1)
def load_model():
    model = json.loads((MODEL_DIR / "fraud_type.json").read_text(encoding="utf-8"))
    benchmark = json.loads((MODEL_DIR / "fraud_type_metrics.json").read_text(encoding="utf-8"))
    return model, benchmark


def suggest_type(description):
    model, benchmark = load_model()
    if NON_LATIN.search(description):
        return {"fraud_type": None, "reason": "language", "benchmark": benchmark}
    probabilities = model_probabilities(model, description)
    suggestion = select_type(model, probabilities, **model["threshold"])
    return {"fraud_type": suggestion, "reason": "suggested" if suggestion else "unclear", "benchmark": benchmark}
