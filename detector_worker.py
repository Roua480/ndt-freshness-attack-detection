import json
import math
import sys
from pathlib import Path

import pandas as pd
from live_rf_w6 import load_model,contract,validate_aggregate,FEATURES

model = load_model()
features = FEATURES

attack_index = list(model.classes_).index(1)

print(json.dumps(dict(ready=True,**contract())), flush=True)

for line in sys.stdin:
    try:
        snapshot = json.loads(line)
        validate_aggregate(snapshot)
        values = snapshot['values']

        inputs = [float(values[f]) for f in features]

        if not all(math.isfinite(x) and x >= 0 for x in inputs):
            raise ValueError("Invalid detector input")

        X = pd.DataFrame([inputs], columns=features)

        prediction = int(model.predict(X)[0])
        score = float(model.predict_proba(X)[0][attack_index])

        result = {
            "prediction": prediction,
            "attackScore": score,
            **{k:snapshot[k] for k in ('runId','streamId','sequenceId','aggregateId','sourceSequenceIds')},
            'modelSha256':contract()['modelSha256']
        }

    except Exception as exc:
        result = {"error": str(exc)}

    print(json.dumps(result, allow_nan=False), flush=True)
