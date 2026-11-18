#!/usr/bin/env python3
"""Train and evaluate the EECE499 finalv2 Random Forest."""

import json
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
from sklearn.ensemble import RandomForestClassifier
from sklearn.metrics import (
    confusion_matrix, precision_score, recall_score, f1_score
)

ROOT = Path(__file__).resolve().parent
OUT = ROOT / "models" / "rf_finalv2_6features"
OUT.mkdir(parents=True, exist_ok=True)

FEATURES = [
    "active_http_connections",
    "incomplete_http_requests",
    "max_incomplete_age_seconds",
    "accepted_connections_per_window",
    "completed_requests_per_window",
    "header_lines_received_per_window",
]

# Splits were assigned before dataset collection.
def load_split(numbers):
    parts = []
    for kind in ("normal", "slow", "attack"):
        for number in numbers:
            name = f"finalv2-{kind}-{number:02d}"
            path = ROOT / "runs" / f"dataset-{name}" / "labeled-service-A.csv"
            if not path.exists():
                raise FileNotFoundError(path)
            data = pd.read_csv(path)
            expected_mode = {
                "normal": "normal",
                "slow": "legitimate-slow",
                "attack": "attack",
            }[kind]
            if not (data["trial_id"] == name).all():
                raise ValueError(f"Incorrect trial ID: {name}")
            if not (data["mode"] == expected_mode).all():
                raise ValueError(f"Incorrect mode: {name}")
            parts.append(data)
    return pd.concat(parts, ignore_index=True)

train = load_split(range(1, 7))
validation = load_split(range(7, 9))
test = load_split(range(9, 11))

def prepare(df):
    X = df[FEATURES].apply(pd.to_numeric, errors="raise")
    if not np.isfinite(X.to_numpy()).all():
        raise ValueError("Invalid numeric feature values")
    y = df["label"].astype(int)
    if not set(y.unique()).issubset({0, 1}):
        raise ValueError("Unexpected class label")
    return X, y

X_train, y_train = prepare(train)
X_val, y_val = prepare(validation)
X_test, y_test = prepare(test)

def metrics(y, predictions):
    tn, fp, fn, tp = confusion_matrix(
        y, predictions, labels=[0, 1]
    ).ravel()
    return {
        "TN": int(tn),
        "FP": int(fp),
        "FN": int(fn),
        "TP": int(tp),
        "precision": float(precision_score(
            y, predictions, zero_division=0
        )),
        "recall": float(recall_score(
            y, predictions, zero_division=0
        )),
        "f1": float(f1_score(
            y, predictions, zero_division=0
        )),
        "false_positive_rate": float(
            fp / (fp + tn) if fp + tn else 0
        ),
    }

candidates = [
    {"n_estimators": 200, "max_depth": 4, "min_samples_leaf": 2},
    {"n_estimators": 200, "max_depth": 6, "min_samples_leaf": 3},
    {"n_estimators": 200, "max_depth": None, "min_samples_leaf": 5},
]

print("EECE499 FINALV2 RANDOM FOREST")
print("Training:", len(train), "windows")
print("Validation:", len(validation), "windows")
print("Testing:", len(test), "windows")

best = None
best_score = -1

for i, params in enumerate(candidates, start=1):
    model = RandomForestClassifier(
        **params,
        class_weight="balanced",
        random_state=499,
        n_jobs=-1
    )
    model.fit(X_train, y_train)
    prediction = model.predict(X_val)
    result = metrics(y_val, prediction)

    print(f"\nCandidate {i}: {params}")
    print("Validation:", result)

    # Model selection uses validation only, never test.
    if result["f1"] > best_score:
        best_score = result["f1"]
        best = (i, params, model)

candidate_id, params, model = best
print(f"\nSELECTED CANDIDATE: {candidate_id}")

report = {
    "selected_candidate": candidate_id,
    "hyperparameters": params,
    "features": FEATURES,
    "splits": {},
}

for name, df, X, y in [
    ("train", train, X_train, y_train),
    ("validation", validation, X_val, y_val),
    ("test", test, X_test, y_test),
]:
    pred = model.predict(X)
    result = metrics(y, pred)
    report["splits"][name] = result

    print(f"\n{name.upper()}")
    print("Windows:", len(df))
    print(result)

    output = df.copy()
    output["prediction"] = pred
    output["correct"] = output["label"] == pred
    output.to_csv(OUT / f"{name}_predictions.csv", index=False)

    print("Per-trial performance:")
    for trial_id, group in output.groupby("trial_id"):
        m = metrics(group["label"], group["prediction"])
        print(
            f"  {trial_id}: "
            f"TP={m['TP']} FN={m['FN']} "
            f"FP={m['FP']} TN={m['TN']}"
        )

print("\nFeature importances:")
for feature, importance in zip(FEATURES, model.feature_importances_):
    print(f"  {feature}: {importance:.3f}")

# Save both estimator and feature order for future inference.
joblib.dump(
    {"model": model, "features": FEATURES},
    OUT / "model.joblib"
)

(OUT / "metrics.json").write_text(
    json.dumps(report, indent=2) + "\n"
)

print("\nSaved model and evaluation to:", OUT)
print("Test results must not be used for further model selection.")
