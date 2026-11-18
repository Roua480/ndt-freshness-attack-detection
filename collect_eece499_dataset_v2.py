#!/usr/bin/env python3
"""Collect reproducible EECE499 training/validation/test Mininet HTTP trials.

Run from eece499-testbed as root via sudo -E using the working dataset_trial.py.
This orchestrator does not modify the topology, victim, telemetry or Ditto.
Each configured trial has an immutable unique ID and predetermined data split.
"""
import argparse
import csv
import json
import os
from pathlib import Path
import subprocess
import sys

FEATURES = ('active_http_connections', 'incomplete_http_requests', 'max_incomplete_age_seconds', 'accepted_connections_per_window', 'completed_requests_per_window', 'header_lines_received_per_window')

# Each row: (mode, connections, hold_seconds, probe_start_seconds)
# For normal mode, probe-specific fields are unused.
CONFIGS = {
    'normal': [
        (None,None,12),(None,None,19),(None,None,25),(None,None,31),
        (None,None,14),(None,None,23),(None,None,17),(None,None,28),
        (None,None,21),(None,None,30),
    ],
    'legitimate-slow': [
        (1,3,12),(2,6,18),(3,5,25),(4,4,30),
        (5,7,14),(6,5,23),(3,9,17),(5,4,28),
        (4,8,21),(6,6,30),
    ],
    'attack': [
        (8,10,12),(5,12,18),(10,8,25),(3,11,30),
        (6,9,14),(4,13,23),(9,7,17),(7,12,28),
        (4,10,21),(11,8,30),
    ],
}
# Preassign complete runs to each split, independent of observed labels.
SPLIT_BY_INDEX = ['train'] * 6 + ['validation'] * 2 + ['test'] * 2
MODE_SHORT = {'normal':'normal', 'legitimate-slow':'slow', 'attack':'attack'}


def build_plan():
    plan=[]
    for mode, configs in CONFIGS.items():
        for i, (count, hold, onset) in enumerate(configs):
            split=SPLIT_BY_INDEX[i]
            plan.append({'trial_id':f'finalv2-{MODE_SHORT[mode]}-{i+1:02}',
                         'mode':mode,'connections':count,'hold':hold,
                         'probe_start':onset,'split':split})
    return plan


def inspect_trial(root, item):
    run_dir=root/'runs'/('dataset-'+item['trial_id'])
    csv_path=run_dir/'labeled-service-A.csv'
    status_path=run_dir/'integration-results.json'
    if not (csv_path.exists() and status_path.exists()):
        raise RuntimeError(f'Missing dataset or integration results in {run_dir}')
    status=json.loads(status_path.read_text())
    if not status.get('integrationPassed'):
        raise RuntimeError(f'Integration did not pass: {item["trial_id"]}')
    with csv_path.open(newline='') as f:
        rd=csv.DictReader(f)
        required={'label','observation_start_ns','observation_end_ns', *FEATURES}
        if not required.issubset(rd.fieldnames or []):
            raise RuntimeError(f'Unexpected CSV schema: {item["trial_id"]}')
        rows=list(rd)
    if len(rows)<30:
        raise RuntimeError(f'Fewer than 30 observations: {item["trial_id"]}')
    labels={0:0,1:0}
    for row in rows:
        label=int(row['label'])
        if label not in labels:
            raise RuntimeError('Invalid class label')
        labels[label]+=1
        for feature in FEATURES:
            float(row[feature])
    if item['mode'] == 'attack' and not labels[1]:
        raise RuntimeError(f'No positive attack windows: {item["trial_id"]}')
    if item['mode'] != 'attack' and labels[1]:
        raise RuntimeError(f'Positive labels in benign trial: {item["trial_id"]}')
    if item['mode'] == 'legitimate-slow':
        probe=json.loads((run_dir/'probe-ground-truth.json').read_text())
        if probe.get('benignCompletedRequests') != item['connections'] or probe.get('benignFailedRequests') != 0:
            raise RuntimeError(f'Benign requests did not complete: {item["trial_id"]}')
    if item['mode'] == 'attack':
        probe=json.loads((run_dir/'probe-ground-truth.json').read_text())
        if probe.get('keepaliveWrites',0) <= 0 or probe.get('failedKeepaliveWrites',1) != 0:
            raise RuntimeError(f'Periodic attack headers failed: {item["trial_id"]}')
    return len(rows),labels


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--batch',choices=['pilot','full'],required=True,
                   help='pilot: 1 run of each mode; full: all 30 predefined runs')
    p.add_argument('--without-ditto',action='store_true',
                   help='Collect telemetry only (not advised for the full synchronized pipeline)')
    args=p.parse_args()
    root=Path(__file__).resolve().parent
    if os.geteuid()!=0:
        p.error('Run with sudo -E; Mininet needs root')
    if not (root/'topology.py').is_file() or not (root/'dataset_trial.py').is_file():
        p.error('Place this script in eece499-testbed beside topology.py and dataset_trial.py')
    if not args.without_ditto and not all(os.environ.get(k) for k in
                                      ('DITTO_USERNAME','DITTO_PASSWORD','DITTO_SUBJECT')):
        p.error('Set Ditto credentials in this terminal before running sudo -E')
    plan=build_plan()
    if args.batch=='pilot':
        plan=[next(x for x in plan if x['mode']==mode) for mode in CONFIGS]
    manifest_dir=root/'dataset_manifests'
    manifest_dir.mkdir(exist_ok=True)
    manifest_path=manifest_dir/f'finalv2-{args.batch}-manifest.json'
    # Write plan before any trials, allowing stable split assignment and audit.
    if manifest_path.exists():
        prior=json.loads(manifest_path.read_text())
        if prior['plan'] != plan:
            raise RuntimeError('Existing plan differs; do not silently modify dataset splits')
    else:
        manifest_path.write_text(json.dumps({'schema':'EECE499-finalv2',
                                               'splitMethod':'complete preassigned trials',
                                               'sampleIntervalSeconds':1,
                                               'syncIntervalSeconds':1,
                                               'plan':plan},indent=2)+'\n')
    summary=[]
    for idx,item in enumerate(plan,1):
        print(f'\n[{idx}/{len(plan)}] {item["trial_id"]} | {item["mode"]} | {item["split"]}',flush=True)
        dest=root/'runs'/('dataset-'+item['trial_id'])
        if dest.exists():
            try:
                size,labels=inspect_trial(root,item)
                print(f'Already valid: {size} rows, labels={labels}; skipping',flush=True)
            except Exception as exc:
                raise RuntimeError(f'{dest} exists but is invalid ({exc}); inspect it manually. No overwrites.') from exc
        else:
            cmd=[sys.executable,str(root/'dataset_trial.py'),'--mode',item['mode'],
                 '--trial-id',item['trial_id'],'--duration','60',
                 '--probe-start',str(item['probe_start'])]
            if item['mode']!='normal':
                cmd += ['--connections',str(item['connections']),'--hold',str(item['hold'])]
                if item['mode']=='attack':
                    cmd += ['--header-interval','2']
            if args.without_ditto:
                cmd += ['--without-ditto']
            subprocess.run(cmd,cwd=root,check=True)
            size,labels=inspect_trial(root,item)
            print(f'Validated: {size} rows, labels={labels}',flush=True)
        summary.append({**item,'rows':size,'benign_windows':labels[0],'attack_windows':labels[1]})
        out=manifest_dir/f'finalv2-{args.batch}-summary.csv'
        with out.open('w',newline='') as f:
            writer=csv.DictWriter(f,fieldnames=list(summary[0]))
            writer.writeheader()
            writer.writerows(summary)
    print('\nALL REQUESTED TRIALS COMPLETED AND VERIFIED',flush=True)
    for split in ('train','validation','test'):
        entries=[x for x in summary if x['split']==split]
        print(f'{split}: {len(entries)} trials, {sum(x["rows"] for x in entries)} windows, '
              f'{sum(x["attack_windows"] for x in entries)} attack windows')
    print('Manifest:',manifest_path)
    print('Summary:',out)

if __name__=='__main__':
    main()
