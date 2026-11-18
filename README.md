# Impact of Network Digital Twin Synchronization Freshness on IoT Attack Detection

EECE 499 Undergraduate Research Project

## Research Objective

This research investigates how Network Digital Twin (NDT)
synchronization freshness affects the accuracy and timeliness
of attack detection in an emulated IoT network.

## System Architecture

The testbed consists of:

- Four emulated IoT devices
- One attacker node
- Two switches and a Linux gateway
- An instrumented HTTP server
- A telemetry collector
- A synchronization controller
- A centralized Digital Twin using Eclipse Ditto
- A Random Forest attack detector

Data flow:

Mininet Network -> Telemetry Collector ->
Synchronization Controller -> Eclipse Ditto ->
Random Forest Detector

The synchronization controller supports configurable update
intervals, delivery delays, and update loss.

The detector performs inference using measurements retrieved
from the Digital Twin rather than directly from the collector.

## Dataset

The datasets were generated experimentally within the
isolated Mininet testbed.

Three traffic scenarios are considered:

- Normal HTTP traffic
- Legitimate slow HTTP requests
- Slowloris attack traffic

| Dataset | Trials | Observations | Features |
| --- | ---: | ---: | ---: |
| Final V1 | 30 | 1760 | 5 |
| Final V2 | 30 | 1760 | 6 |

Training, validation, and testing are separated by trial.

V3 pilot experiments investigate additional telemetry features
and their limitations.

## Detection Model

The selected detector is a Random Forest classifier trained
on the V2 dataset using five features:

- Active HTTP connections
- Incomplete HTTP requests
- Maximum incomplete request age
- Accepted connections per observation window
- Completed requests per observation window

The frozen model is available in:

models/frozen_detector/model.joblib

The model checksum is recorded in:

models/frozen_detector/model.sha256

## Offline Detector Evaluation

Results on the held-out V2 test set:

| Metric | Result |
| --- | ---: |
| Recall | 100% |
| Precision | 57.58% |
| F1-score | 73.08% |
| False-positive rate | 4.20% |

These results apply to the controlled testbed scenarios.

## Preliminary End-to-End Validation

The detector was successfully integrated with Eclipse Ditto.

A preliminary baseline experiment produced:

- First detection delay: 3.267 seconds
- Mean observation age at decision time: 2.256 seconds
- Maximum observation age at decision time: 2.660 seconds

These results represent one preliminary trial, not the
final experimental evaluation.

## Repository Structure

- topology.py: Mininet network implementation
- integration.py: End-to-end system integration
- pipeline.py: Synchronization and Ditto communication
- http_telemetry.py: HTTP feature extraction
- instrumented_http_server.py: HTTP server instrumentation
- detector_worker.py: Random Forest inference
- detector_client.py: Detector communication
- dataset_trial.py: Experimental dataset generation
- train_v2_5features.py: Selected model training
- dataset_manifests/: Dataset collection metadata
- models/: Trained models and evaluation results
- runs/: Selected datasets and experimental records
- tests/: Implementation tests

The current implementation uses V3 telemetry.
Historical V1 and V2 datasets are retained at their
original paths for model-training reproducibility.

## Environment

- Ubuntu Linux
- Python
- Mininet
- Open vSwitch
- Eclipse Ditto
- Scikit-learn

ML dependency versions are recorded in requirements-ml.txt.

All experiments are intended for the isolated testbed.
Credentials and local virtual environments are excluded
from the repository.

## Limitations

The detector may misclassify legitimate slow HTTP requests
as malicious activity.

The generated Slowloris traffic did not demonstrate measurable
service degradation under the tested server configuration.

The study focuses on attack detection rather than mitigation.

## Current Status

- Network implementation: completed
- Digital Twin integration: completed
- Dataset generation: completed
- Detector training and freezing: completed
- End-to-end validation: completed
- Main synchronization experiments: pending
- Final results analysis: pending

Research in progress.
