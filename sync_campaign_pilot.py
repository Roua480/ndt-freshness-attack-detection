#!/usr/bin/env python3
"""Freeze main designs; execute ONLY the six predeclared technical pilot rows."""
import argparse
from datetime import datetime,timezone
import fcntl
import hashlib
import json
import os
import platform
from pathlib import Path
import signal
import subprocess
import sys
import time

from sync_campaign_contract import POLICY,PLOT_SPEC,build,digest,validate
from live_rf_w6 import MODEL_SHA,SELECTION_SHA,model_path,require
from controlled_live_w6 import preflight
from prospective_collect import ground_truth,audit_requests
from prospective_batch import Ledger,ResourceWatch,audit_resources
from workloads import probe_code

ROOT=Path(__file__).resolve().parent
BASE_REVISION='1f4bf8ce4034329fb410a6930f572609bb22e587'
SOURCES=('integration.py','pipeline.py','live_rf_w6.py','detector_client.py','detector_worker.py','http_telemetry.py',
         'topology.py','workloads.py','evaluate_live_w6.py','evaluate_experiment.py','controlled_live_w6.py',
         'collection_contract.py','collection_audit.py','prospective_collect.py','prospective_batch.py',
         'sync_campaign_contract.py','sync_campaign_pilot.py','sync_campaign_analysis.py')


def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def load(p):return json.loads(p.read_text())
def records(p,partial=False):
    if not p.exists() and partial:return []
    data=p.read_text();lines=data.splitlines(keepends=True)
    if not partial:require(not data or data.endswith('\n'),'Truncated JSONL: '+str(p))
    return [json.loads(line) for line in lines if line.strip() and (not partial or line.endswith('\n'))]


def write_new(p,data,readonly=False):
    with p.open('x') as f:json.dump(data,f,indent=2,allow_nan=False);f.write('\n');f.flush();os.fsync(f.fileno())
    if readonly:p.chmod(0o444)


def git(*args):return subprocess.check_output(['git','-C',str(ROOT),*args],text=True).strip()


def model_environment():
    ml=os.environ.get('EECE499_ML_PYTHON',str(ROOT.parent/'eece499-testbed/.venv-ml/bin/python'))
    code='import sys,json,sklearn,numpy,joblib; print(json.dumps(dict(python=sys.version,sklearn=sklearn.__version__,numpy=numpy.__version__,joblib=joblib.__version__)))'
    return dict(interpreter=ml,versions=json.loads(subprocess.check_output([ml,'-B','-c',code],text=True)))


def prepare(output):
    output=output.absolute();require(not output.exists() and output.parent.resolve()==ROOT.parent,'New sibling design directory required')
    require(not git('status','--porcelain'),'Clean committed source required before freeze')
    subprocess.run(['git','-C',str(ROOT),'merge-base','--is-ancestor',BASE_REVISION,'HEAD'],check=True)
    require(sha(model_path())==MODEL_SHA,'Frozen primary artifact mismatch')
    selection=ROOT.parent/'prospective-heldout-rf-w6-v1/selection.json'
    require(sha(selection)==SELECTION_SHA,'Immutable detector selection changed')
    full,fallback,pilot=build();output.mkdir(exist_ok=False)
    config=dict(policy=POLICY,policySha256=digest(POLICY),sourceRevision=git('rev-parse','HEAD'),
        sourceStartingRevision=BASE_REVISION,sourceSha256={name:sha(ROOT/name) for name in SOURCES},
        planCounts=dict(full=200,fallback=100,pilot=6),pilotOnlyExecutionAuthorized=True,
        previousMeasuredOverheadSeconds=18.416923451,availableVMWindowHours=[12,14],
        modelEnvironment=model_environment(),hostname=platform.node(),bootId=Path('/proc/sys/kernel/random/boot_id').read_text().strip(),
        output=str(output),createdUTC=datetime.now(timezone.utc).isoformat(),createdUnixNs=time.time_ns())
    write_new(output/'campaign-configuration.json',config,True)
    write_new(output/'plot-specification.json',PLOT_SPEC,True)
    for name,rows in (('main-full-ledger.jsonl',full),('main-fallback-ledger.jsonl',fallback),('pilot-ledger.jsonl',pilot)):
        with (output/name).open('x') as f:
            for row in rows:f.write(json.dumps(row,allow_nan=False)+'\n')
            f.flush();os.fsync(f.fileno())
        (output/name).chmod(0o444)
    with (output/'frozen-methodology.md').open('xb') as f:
        f.write((ROOT/'SYNC-CAMPAIGN-PROTOCOL-v1.md').read_bytes());f.flush();os.fsync(f.fileno())
    (output/'frozen-methodology.md').chmod(0o444)
    seal=dict(schema='sync-campaign-seal-v1',frozenUnixNs=time.time_ns(),policySha256=digest(POLICY),
        fileSha256={p.name:sha(p) for p in output.iterdir() if p.is_file()},
        mainExecutionAuthorized=False,immutability='Exclusive files, fsync, mode 0444, SHA-256; not administrator-proof')
    write_new(output/'design-seal.json',seal,True)
    Ledger(output/'execution-ledger').append('design_frozen',policySha256=digest(POLICY),designSealSha256=sha(output/'design-seal.json'))
    verify_design(output)
    print(json.dumps(dict(status='FROZEN',output=str(output),fullTrials=200,fallbackTrials=100,pilotTrials=6,
                          designSealSha256=sha(output/'design-seal.json'),mainExecutionAuthorized=False),indent=2))


def verify_design(output):
    config=load(output/'campaign-configuration.json');seal=load(output/'design-seal.json')
    require(config['policy']==POLICY and seal['policySha256']==digest(POLICY),'Frozen protocol changed')
    for name,h in seal['fileSha256'].items():require(sha(output/name)==h,'Frozen design file changed: '+name)
    for name,h in config['sourceSha256'].items():require(sha(ROOT/name)==h,'Tooling changed since freeze: '+name)
    require(sha(model_path())==MODEL_SHA and not seal['mainExecutionAuthorized'],'Frozen model or main lock mismatch')
    full=records(output/'main-full-ledger.jsonl');fallback=records(output/'main-fallback-ledger.jsonl');pilot=records(output/'pilot-ledger.jsonl')
    validate(full,fallback,pilot);expected=build()
    require((full,fallback,pilot)==expected,'Predetermined ledgers/order changed')
    return config,seal,pilot


def authorize_pilot(rows,trial_id):
    match=[r for r in rows if r['trialId']==trial_id and r['purpose']=='technical-pilot-only' and r['trialId'].startswith('syncpilot-v1-')]
    require(len(match)==1,'Main campaign execution is locked; only a declared pilot ID is authorized')
    return match[0]


def actual_phase(origin,planned,truth,interval,planned_fraction):
    t=truth['actualStartMonotonicNs'];period=int(interval*1e9)
    return dict(originMonotonicNs=origin,plannedOnsetMonotonicNs=planned,actualOnsetMonotonicNs=t,
        actualClosureMonotonicNs=truth['actualEndMonotonicNs'],plannedPhaseFraction=planned_fraction,
        actualPhaseFraction=((t-origin)%period)/period,onsetLatenessSeconds=(t-planned)/1e9,
        onsetPlanningAllowanceExceeded=t-planned>3*1e9,
        plannedPhaseBin=int(planned_fraction*4),actualPhaseBin=int((((t-origin)%period)/period)*4))


def run_trial(output,row,attempt,ledger,config,seal):
    require(row['purpose']=='technical-pilot-only','Main execution locked')
    require(attempt.isalnum() and len(attempt)<=8,'Unsafe attempt identity')
    path=output/'pilot-attempts'/row['trialId']/attempt;path.parent.mkdir(parents=True,exist_ok=True);path.mkdir(exist_ok=False)
    run=path/'run';run_id=row['trialId']+'-'+attempt;started=time.monotonic_ns()
    write_new(path/'attempt.json',dict(planned=row,attemptId=attempt,runId=run_id,designSealSha256=sha(output/'design-seal.json'),
        sourceRevision=git('rev-parse','HEAD'),frozenSourceRevision=config['sourceRevision'],purpose='technical-pilot-only'))
    ledger.append('trial_started',trialId=row['trialId'],attemptId=attempt,configurationSha256=digest(row),evidencePath=str(path),
                  designSealSha256=sha(output/'design-seal.json'),startedUnixNs=time.time_ns())
    print('START',row['trialId'],f"T={row['intervalSeconds']} d={row['delaySeconds']} loss={row['loss']} phase={row['phaseFraction']}",flush=True)
    proc=None;watch=None;truth=None;error=None;result=dict(status='FAILED',valid=False)
    env=dict(os.environ,EECE499_DETECTOR='1',PYTHONDONTWRITEBYTECODE='1')
    ml=env.get('EECE499_ML_PYTHON',str(ROOT.parent/'eece499-testbed/.venv-ml/bin/python'))
    command=['/usr/bin/python3','-B',str(ROOT/'topology.py'),'--telemetry-demo','--ditto','--duration','180',
        '--sample-interval','1','--service-window-observations','6','--read-interval','1',
        '--update-interval',str(row['intervalSeconds']),'--delay',str(row['delaySeconds']),'--loss',str(row['loss']),
        '--seed',str(row['seed']),'--run-id',run_id,'--output',str(run)]
    write_new(path/'command.json',dict(command=command,workerInterpreter=ml,credentialsLogged=False))
    try:
        before=preflight(ROOT);write_new(path/'resource-before.json',before)
        with ResourceWatch(path/'resources.jsonl',output,POLICY['resourceStops']) as watch, (path/'console.log').open('x') as console:
            proc=subprocess.Popen(command,cwd=ROOT,env=env,stdout=console,stderr=subprocess.STDOUT)
            deadline=time.monotonic()+45;origin=None;source=[]
            while origin is None or not source:
                require(proc.poll() is None,'Integration stopped before timing/source initialization')
                if (run/'timing-origin.json').exists():
                    try:origin=load(run/'timing-origin.json')
                    except json.JSONDecodeError:pass
                source=[r for r in records(run/'collector.jsonl',partial=True) if r.get('kind')=='observation' and r.get('streamId')=='service_A']
                require(time.monotonic()<deadline,'Timing/source initialization exceeded 45 s');time.sleep(.05)
            a=origin['synchronizationAnchorMonotonicNs']
            require(a==origin['measurementStartMonotonicNs'] and origin['updateIntervalNs']==row['intervalSeconds']*10**9 and origin['runId']==run_id,'Scheduler origin/configuration mismatch')
            target=a+int(row['plannedOnsetOffsetSeconds']*1e9)
            write_new(path/'planned-timing.json',dict(origin=origin,plannedOnsetMonotonicNs=target,
                firstServiceAnchorMonotonicNs=source[0]['observationStartMonotonicNs'],phaseFraction=row['phaseFraction']))
            while time.monotonic_ns()<target:
                require(proc.poll() is None,'Integration stopped before planned onset');time.sleep(.02)
            if row['mode']!='normal':
                runtime=load(run/'runtime-manifest.json');require(runtime['plan']['victim']['ip']=='10.10.2.10/24','Unexpected victim topology')
                probe=subprocess.run(['mnexec','-a',str(runtime['nodes']['atk']['pid']),'/usr/bin/python3','-B','-c',probe_code(),
                    row['mode'],str(row['connections']),str(row['holdSeconds']),str(row['headerIntervalSeconds'])],
                    capture_output=True,text=True,timeout=45)
                with (path/'workload-output.jsonl').open('x') as f:f.write(probe.stdout)
                require(probe.returncode==0,'Unexpected workload process failure')
                truth=ground_truth(row,records(path/'workload-output.jsonl'))
                require(truth['opened']>0 and target<=truth['actualStartMonotonicNs']<truth['actualEndMonotonicNs'],'Workload not realized or invalid independent timestamps')
                write_new(run/'probe-ground-truth.json',truth)
                phase=actual_phase(a,target,truth,row['intervalSeconds'],row['phaseFraction'])
                phase['partiallyRealizedWorkload']=truth['opened']!=row['connections']
                write_new(path/'actual-phase.json',phase)
            else:write_new(path/'actual-phase.json',dict(originMonotonicNs=a,plannedReferenceMonotonicNs=target,
                plannedPhaseFraction=row['phaseFraction'],actualAttackPhase=None,reason='Normal control has no attack onset'))
            require(proc.wait(timeout=215)==0,'Integration process returned failure')
            integration=load(run/'integration-results.json')
            require(integration['measurementStartMonotonicNs']==a and integration['measurementEndMonotonicNs']-a==180*10**9,'Measured duration/origin mismatch')
            require(integration['integrationPassed'] and not integration['invalidTrialReasons'],'Integration technical failure')
            if truth:require(max(truth['actualEndMonotonicNs'],truth['actualStartMonotonicNs']+60*10**9)<=integration['measurementEndMonotonicNs'],'Incomplete actual attribution horizon')
            write_new(run/'dataset-trial.json',dict(trialId=run_id,mode=row['mode'],
                attackGroundTruth=truth if row['mode']=='attack' else None,independentWorkloadTruth=truth,
                campaignPilot=True,excludeFromMainStatistics=True))
            http=audit_requests(run,a,integration['measurementEndMonotonicNs'])
            evaluated=subprocess.run([ml,'-B',str(ROOT/'evaluate_experiment.py'),str(run),'--output',str(path/'evaluation.json')],capture_output=True,text=True,timeout=45,env=env)
            with (path/'evaluation-console.log').open('x') as f:f.write(evaluated.stdout+'\n'+evaluated.stderr)
            require(evaluated.returncode==0 and len(load(path/'evaluation.json'))==1 and not load(path/'evaluation.invalid.json'),'Evaluator excluded pilot')
            bridges=subprocess.run(['ovs-vsctl','list-br'],capture_output=True,text=True,timeout=5)
            require(bridges.returncode==0 and not {'s1','s2'}&set(bridges.stdout.split()),'Mininet cleanup incomplete')
            result=dict(status='PASS',valid=True,runId=run_id,measuredSeconds=180,evaluation=load(path/'evaluation.json')[0],
                        legitimateRequestOutcomes=http,workloadTruth=truth,cleanupBridgesAbsent=True,excludeFromMainStatistics=True)
    except (Exception,KeyboardInterrupt) as exc:
        error=type(exc).__name__+': '+str(exc);result.update(status='FAILED',valid=False,error=error)
    finally:
        if proc is not None and proc.poll() is None:
            proc.send_signal(signal.SIGINT)
            try:proc.wait(timeout=15)
            except subprocess.TimeoutExpired:
                proc.terminate()
                try:proc.wait(timeout=5)
                except subprocess.TimeoutExpired:proc.kill();proc.wait(timeout=5)
        if watch is not None and watch.failure:
            error=watch.failure;result.update(status='FAILED',valid=False,error=error)
        if (path/'resources.jsonl').exists():
            try:result['resources']=audit_resources(path/'resources.jsonl',POLICY['resourceStops'])
            except Exception as exc:error=str(exc);result.update(status='FAILED',valid=False,error=error)
        wall=(time.monotonic_ns()-started)/1e9;result.update(wallClockSeconds=wall)
        if result['valid']:result['overheadSeconds']=wall-180
        write_new(path/'pilot-result.json',result)
        ledger.append('trial_finished',trialId=row['trialId'],attemptId=attempt,valid=result['valid'],
            wallClockSeconds=wall,evidencePath=str(path),resultSha256=sha(path/'pilot-result.json'),reason=result.get('error'))
    print(result['status'],row['trialId'],'wall seconds',round(wall,3),'event',result.get('evaluation',{}).get('attackEvent',{}).get('outcome'),flush=True)
    return result['valid']


def execute(output,trial_id=None,attempt='a01'):
    pilot_begin=time.monotonic_ns()
    output=output.resolve();config,seal,rows=verify_design(output)
    require(time.time_ns()>seal['frozenUnixNs'],'Design freeze must precede execution')
    require(os.geteuid()==0,'Execute the pilot inside Ubuntu using sudo -E')
    require(model_environment()==config['modelEnvironment'],'ML environment changed since protocol freeze')
    summary_path=output/('pilot-execution-summary-'+(trial_id or 'all')+'-'+attempt+'.json')
    require(not summary_path.exists(),'This pilot invocation already completed; use the analysis command, not another execution')
    chosen=[authorize_pilot(rows,trial_id)] if trial_id else rows
    with (output/'.pilot-execution.lock').open('a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        ledger=Ledger(output/'execution-ledger')
        for row in chosen:
            prior=[e for e in ledger.events if e['kind']=='trial_finished' and e['trialId']==row['trialId']]
            if any(e['valid'] for e in prior):print('SKIP already-valid pilot',row['trialId'],flush=True);continue
            require(not prior or trial_id is not None,'Previous technical failure requires explicit review and a new attempt ID; no automatic retry')
            if not run_trial(output,row,attempt,ledger,config,seal):return 1
        write_new(summary_path,
            dict(status='PASS',driverWallSeconds=(time.monotonic_ns()-pilot_begin)/1e9,
                 mainTrialsExecuted=0,selectedPilotIds=[r['trialId'] for r in chosen],
                 sourceRevision=git('rev-parse','HEAD'),bootId=Path('/proc/sys/kernel/random/boot_id').read_text().strip()))
        print('Declared technical pilot complete. MAIN CAMPAIGN REMAINS LOCKED.',flush=True)
    return 0


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--directory',type=Path,required=True)
    mode=p.add_mutually_exclusive_group(required=True);mode.add_argument('--prepare',action='store_true');mode.add_argument('--execute-pilot',action='store_true')
    p.add_argument('--trial-id');p.add_argument('--attempt-id',default='a01');args=p.parse_args()
    if args.prepare:prepare(args.directory)
    else:raise SystemExit(execute(args.directory,args.trial_id,args.attempt_id))
