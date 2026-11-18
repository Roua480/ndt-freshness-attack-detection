import hashlib
import json
import math
import sys
from pathlib import Path

import joblib
import pandas as pd

root = Path(__file__).resolve().parent
path = root / "models/frozen_detector/model.joblib"

expected = (
    "b78a8b7cd6a2a935f0caf47198733857"
    "dc10fc5a5abdb4a65f80732fe217bc16"
)

actual = hashlib.sha256(path.read_bytes()).hexdigest()

if actual != expected:
    raise RuntimeError("Frozen model checksum mismatch")

saved = joblib.load(path)
model = saved["model"]
features = saved["features"]

if len(features) != 5 or model.n_features_in_ != 5:
    raise RuntimeError("Unexpected model inputs")

attack_index = list(model.classes_).index(1)

print(json.dumps({
    "ready": True,
    "modelSha256": actual,
    "features": features
}), flush=True)

for line in sys.stdin:
    try:
        values = json.loads(line)

        inputs = [float(values[f]) for f in features]

        if not all(math.isfinite(x) and x >= 0 for x in inputs):
            raise ValueError("Invalid detector input")

        X = pd.DataFrame([inputs], columns=features)

        prediction = int(model.predict(X)[0])
        score = float(model.predict_proba(X)[0][attack_index])

        result = {
            "prediction": prediction,
            "attackScore": score
        }

    except Exception as exc:
        result = {"error": str(exc)}

    print(json.dumps(result, allow_nan=False), flush=True)
