import json
import statistics
from pathlib import Path
from collections import Counter

def records(path):
    return [
        json.loads(line)
        for line in path.read_text().splitlines()
        if line.strip()
    ]

for name in ("baseline", "interval", "delay", "loss"):
    root = Path(f"runs/dataset-syncval-{name}-03")

    manifest = json.loads(
        (root / "integration-manifest.json").read_text()
    )
    results = json.loads(
        (root / "integration-results.json").read_text()
    )
    truth = json.loads(
        (root / "probe-ground-truth.json").read_text()
    )

    delivery = records(root / "delivery.jsonl")
    reads = records(root / "twin-reads.jsonl")
    collector = records(root / "collector.jsonl")

    service = [
        r for r in delivery
        if r.get("streamId") == "service_A"
    ]

    accepted = [
        r for r in service
        if r.get("status") == "accepted"
    ]

    service_reads = [
        r for r in reads
        if r.get("streamId") == "service_A"
    ]

    decisions = [
        r for r in service_reads
        if r.get("kind") == "twin_model_decision"
    ]

    observations = {
        r["sequenceId"]: r
        for r in collector
        if r.get("streamId") == "service_A"
        and r.get("kind") == "observation"
    }

    ages = [
        r["decisionObservationAgeNs"]/1e9
        for r in decisions
    ]

    delays = [
        r["realizedSelectionToReleaseNs"]/1e9
        for r in accepted
    ]

    opportunities = sorted({
        r["scheduledOpportunityMonotonicNs"]
        for r in service
        if "scheduledOpportunityMonotonicNs" in r
    })

    gaps = [
        (b-a)/1e9
        for a,b in zip(opportunities, opportunities[1:])
    ]

    errors = Counter()
    accepted_ids = {r["sequenceId"] for r in accepted}

    for r in decisions:
        source = observations.get(r["sequenceId"])

        if r["runId"] != manifest["runId"]:
            errors["run_mismatch"] += 1

        if r["sequenceId"] not in accepted_ids:
            errors["no_confirmed_update"] += 1

        if source is None:
            errors["missing_source"] += 1
            continue

        if source["values"] != r["values"]:
            errors["value_mismatch"] += 1

        expected_age = (
            r["decisionEndMonotonicNs"]
            - source["observationEndMonotonicNs"]
        )

        if expected_age != r["decisionObservationAgeNs"]:
            errors["age_mismatch"] += 1

        if expected_age < 0:
            errors["negative_age"] += 1

    print("\n====", name.upper(), "====")
    print("Run ID:", manifest["runId"])

    for k in ("update_interval", "delay", "loss", "seed"):
        print(k, ":", manifest["config"].get(k))

    print("Integration passed:", results["integrationPassed"])
    print("Collected service observations:", len(observations))
    print("Service delivery:", dict(Counter(
        r["status"] for r in service
    )))

    print("Accepted service updates:", len(accepted))
    print("Live detector decisions:", len(decisions))
    print("Read outcomes:", dict(Counter(
        r.get("kind") for r in service_reads
    )))

    print("Detector status:", dict(Counter(
        r.get("detectorStatus") for r in service_reads
    )))

    print("Predictions:", dict(Counter(
        r["prediction"] for r in decisions
    )))

    print("Consistency errors:", dict(errors))

    if gaps:
        print("Scheduled gaps (s):", sorted(set(
            round(x, 3) for x in gaps
        )))

    if delays:
        print("Mean selection-to-release delay:",
              round(statistics.mean(delays), 3))
        print("Minimum selection-to-release delay:",
              round(min(delays), 3))

    if ages:
        print("Mean decision age:",
              round(statistics.mean(ages), 3))
        print("Maximum decision age:",
              round(max(ages), 3))

    print("Actual attack duration (s):", round(
        (truth["actualEndMonotonicNs"]
         - truth["actualStartMonotonicNs"])/1e9, 3
    ))

    print("Accepted service JSON payload bytes:",
          sum(r.get("jsonPayloadBytes", 0)
              for r in accepted))

    print("Parent process CPU time (s):",
          round(results["parentProcessCpuNs"]/1e9, 3))

    print("Collection errors:", results["collectionErrors"])
    print("Worker errors:", results["workerErrors"])
