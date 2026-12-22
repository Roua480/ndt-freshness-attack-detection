# Model artifacts

The model directories currently shipped here are **historical RF artifacts**, including `frozen_detector/`. The word "frozen" in that older directory does not identify the detector used in the completed 240-trial study.

The final experimental instrument is training-fitted **StandardScaler + Logistic Regression, W1, C=0.1**, with a 0.5 attack-probability threshold and class-zero ties. Its [feature order, parameters and frozen contract](../research-metadata/final-synchronization-v2/frozen-model-contract.json) are versioned. Inference validates this contract through `corrected_live_contract.py`.

Final LR model SHA-256: `fe387eada9bab853811b1c63619f3a9ec0c6680d2f6f613598b93989d373ffa8`.

The actual selected LR bundle is stored on the research VM at `/home/roua-hc/EECE499/corrected-frozen-detector-v1/model.joblib`; it is not included in this repository. Historical RF bundles cannot be substituted when reproducing final results. See the [reproduction guide](../research-metadata/combined-synchronization-240-v1/REPRODUCIBILITY.md) for input availability and source revisions.
