"""Generate grouped synthetic data, fit a TF-IDF classifier, and evaluate held-out cases."""

import csv
import json
from pathlib import Path
import sys

import numpy as np
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import accuracy_score, classification_report, confusion_matrix, f1_score

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
from fraud_type import features, model_probabilities, select_type

FRAMINGS = ("", "Here is what happened. ", "I am looking for help. ", "I noticed it when I checked my records. ")


def write_dataset():
    source = ROOT / "datasets" / "fraud-type-scenarios.tsv"
    output = ROOT / "datasets" / "fraud-type-synthetic.csv"
    rows = []
    groups = set()
    texts = set()
    for line in source.read_text(encoding="utf-8").splitlines():
        split, label, name, description = line.split("\t")
        group = f"{label}-{name}"
        assert group not in groups, group
        groups.add(group)
        for index, framing in enumerate(FRAMINGS, 1):
            narrative = framing + description
            assert narrative.lower() not in texts, group
            texts.add(narrative.lower())
            rows.append({"id": f"{group}-{index}", "scenario_group": group, "split": split,
                         "fraud_type": label, "language": "en", "description": narrative})
    with output.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=rows[0])
        writer.writeheader()
        writer.writerows(rows)
    return rows


def evaluate_suggestions(rows, predictions):
    known = [(row["fraud_type"], prediction) for row, prediction in zip(rows, predictions) if row["fraud_type"] != "unknown"]
    suggested = [(expected, predicted) for expected, predicted in known if predicted is not None]
    ambiguous = [prediction for row, prediction in zip(rows, predictions) if row["fraud_type"] == "unknown"]
    correct = sum(expected == predicted for expected, predicted in suggested)
    return {
        "known_suggested": len(suggested), "known_total": len(known),
        "correct_suggestions": correct, "known_suggestion_accuracy": (correct / len(suggested)) if suggested else None,
        "unknown_abstained": sum(predicted is None for predicted in ambiguous), "unknown_total": len(ambiguous),
    }


def choose_threshold(model, validation, probabilities):
    best = None
    for minimum in (.40, .45, .50, .55, .60, .65, .70):
        for margin in (.10, .15, .20, .25, .30):
            predictions = [select_type(model, row, minimum, margin) for row in probabilities]
            scores = evaluate_suggestions(validation, predictions)
            correct = scores["correct_suggestions"]
            wrong = scores["known_suggested"] - correct
            unclear = scores["unknown_total"] - scores["unknown_abstained"]
            score = (correct - 3 * wrong - 2 * unclear, -wrong, -unclear, correct, minimum + margin)
            if best is None or score > best[0]:
                best = score, {"minimum": minimum, "margin": margin}
    return best[1]


def write_json(name, data):
    destination = ROOT / "backend" / "models"
    destination.mkdir(exist_ok=True)
    (destination / name).write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def main():
    rows = write_dataset()
    train, validation, test = ([row for row in rows if row["split"] == split] for split in ("train", "validation", "test"))
    assert all(row["fraud_type"] != "unknown" for row in train)
    vectorizer = TfidfVectorizer(analyzer=features, sublinear_tf=True)
    X = vectorizer.fit_transform([row["description"] for row in train])
    classifier = LogisticRegression(C=12, max_iter=1000, random_state=31)
    classifier.fit(X, [row["fraud_type"] for row in train])
    model = {
        "labels": classifier.classes_.tolist(), "intercept": classifier.intercept_.tolist(),
        "terms": {
            token: [float(vectorizer.idf_[index]), *classifier.coef_[:, index].tolist()]
            for token, index in sorted(vectorizer.vocabulary_.items())
        },
    }
    def probabilities_for(dataset):
        output = [model_probabilities(model, row["description"]) for row in dataset]
        transformed = vectorizer.transform([row["description"] for row in dataset])
        sklearn_output = classifier.predict_proba(transformed)
        for actual, expected in zip(output, sklearn_output):
            if actual is not None:
                np.testing.assert_allclose(actual, expected, rtol=1e-10, atol=1e-10)
        return output

    model["threshold"] = choose_threshold(model, validation, probabilities_for(validation))
    test_probabilities = probabilities_for(test)
    known = [row for row in test if row["fraud_type"] != "unknown"]
    expected = [row["fraud_type"] for row in known]
    top = classifier.predict(vectorizer.transform([row["description"] for row in known]))
    predictions = [select_type(model, row, **model["threshold"]) for row in test_probabilities]
    scores = {
        "model": "TF-IDF + Logistic Regression",
        "training_records": len(train), "validation_records": len(validation), "test_records": len(test),
        "total_records": len(rows), "distinct_scenarios": len({row["scenario_group"] for row in rows}),
        "known_test_records": len(known), "correct_top1": int(sum(top == expected)),
        "accuracy": accuracy_score(expected, top), "macro_f1": f1_score(expected, top, average="macro"),
        "labels": model["labels"], "per_class": classification_report(expected, top, output_dict=True),
        "confusion_matrix": confusion_matrix(expected, top, labels=model["labels"]).tolist(),
        "suggestions": evaluate_suggestions(test, predictions), "threshold": model["threshold"],
    }
    write_json("fraud_type.json", model)
    write_json("fraud_type_metrics.json", scores)
    print(json.dumps(scores, indent=2))


if __name__ == "__main__":
    main()
