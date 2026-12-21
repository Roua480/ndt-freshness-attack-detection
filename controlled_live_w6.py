#!/usr/bin/env python3
"""One explicitly selected approved workload verification; never a campaign runner."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import signal
import subprocess
import sys
import time
from live_rf_w6 import contract,model_path,MODEL_SHA,require
from prospective_collect import ground_truth,audit_requests
from workloads import probe_code

CASES={'normal':'pilot-v1-normal-01','slow':'pilot-v1-slow-02','attack':'pilot-v1-medium-06','impaired':'pilot-v1-medium-06'}


def load(p):return json.loads(p.read_text())
def write(p,data):
    with p.open('x') as f:json.dump(data,f,indent=2);f.flush();os.fsync(f.fileno())


def resource_state():
    mem={line.split(':')[0]:line.split(':')[1].strip() for line in Path('/proc/meminfo').read_text().splitlines()}
    return dict(loadavg=Path('/proc/loadavg').read_text().strip(),MemAvailable=mem['MemAvailable'],SwapFree=mem['SwapFree'],
                freeDiskBytes=shutil.disk_usage(Path.home()).free)


def conflicting_pid(processes,excluded):
    for line in processes.splitlines():
        parts=line.split(None,1)
        if len(parts)<2 or not parts[0].isdigit() or int(parts[0]) in excluded:continue
        if any(Path(a).name in ('topology.py','dataset_trial.py','prospective_collect.py','prospective_batch.py','instrumented_http_server.py','detector_worker.py') for a in parts[1].split()):
            return int(parts[0])
    return None


def preflight(root):
    require(os.geteuid()==0,'Run inside Ubuntu with sudo -E; no raw permissions changes are needed')
    require(all(os.environ.get(k) for k in ('DITTO_USERNAME','DITTO_PASSWORD','DITTO_SUBJECT')),'Ditto environment incomplete; credentials are never logged')
    require(hashlib.sha256(model_path().read_bytes()).hexdigest()==MODEL_SHA,'Primary model not installed or mismatched')
    require(shutil.which('vmstat') and shutil.which('mnexec'),'Required existing utilities unavailable')
    require(shutil.disk_usage(root).free>2*2**30,'Less than 2 GiB free disk: stop')
    require(int(next(x for x in Path('/proc/meminfo').read_text().splitlines() if x.startswith('MemAvailable:')).split()[1])>256*1024,'Less than 256 MiB available memory: stop')
    processes=subprocess.check_output(['ps','-eo','pid,args'],text=True)
    conflict=conflicting_pid(processes,{os.getpid(),os.getppid()})
    require(conflict is None,'Conflicting experiment/server/detector process: PID '+str(conflict))
    bridges=subprocess.run(['ovs-vsctl','list-br'],capture_output=True,text=True,timeout=5)
    require(bridges.returncode==0 and not {'s1','s2'}&set(bridges.stdout.split()),'Conflicting Mininet bridges or OVS unavailable')
    from pipeline import DittoClient
    api=DittoClient.from_environment()
    code,_,_=api.request('GET','things/eece499%3Alive-w6-preflight-no-such-resource')
    require(code in (200,404),'Ditto authentication/API preflight failed')
    return resource_state()


def run(case,output,corrected=False):
    started=time.monotonic_ns();root=Path(__file__).resolve().parent;before=preflight(root)
    spec=next(x for x in load(root/'manifests/pilot-v1.json')['trials'] if x['trialId']==CASES[case])
    if corrected:
        from revised_workload_contract import manifest
        category='normal' if case=='normal' else 'slow' if case=='slow' else 'medium'
        identity=f'revised-pilot-v2-{category}-'+('01' if case=='normal' else '02')
        spec=next(x for x in manifest('pilot')['trials'] if x['trialId']==identity)
        require(spec['connections']==(None if case=='normal' else 6) and spec['holdSeconds']==(None if case=='normal' else 15),'Corrected pilot bounds changed')
    require(spec['durationSeconds']==120 and (corrected or spec['onsetSeconds']==20) and spec['headerIntervalSeconds']==2,'Approved pilot contract changed')
    expected={'normal':(None,None),'slow':(4,15),'attack':(6,15),'impaired':(6,15)}
    require(corrected or (spec['connections'],spec['holdSeconds'])==expected[case],'Workload settings differ from approved pilot')
    output=output.absolute();output.mkdir(parents=True,exist_ok=True)
    path=output/case;path.mkdir(exist_ok=False);run_dir=path/'run';run_id=f'live-{"corrected-v1" if corrected else "w6-v1"}-{case}-a01'
    delay,loss=(2,.2) if case=='impaired' else (0,0)
    command=['/usr/bin/python3','-B',str(root/'topology.py'),'--telemetry-demo','--ditto','--duration','120',
        '--sample-interval','1','--service-window-observations',str(contract()['sourceObservationCount']),'--update-interval',str(contract()['sourceObservationCount']),'--read-interval','1',
        '--delay',str(delay),'--loss',str(loss),'--seed',str(spec['seed']),'--run-id',run_id,'--output',str(run_dir)]
    write(path/'verification-plan.json',dict(case=case,approvedPilot=spec,command=command,contract=contract(),resourceBefore=before,
        sourceRevision=subprocess.check_output(['git','-C',str(root),'rev-parse','HEAD'],text=True).strip(),
        impairmentScope='DeliverySchedule application telemetry only; no topology/link configuration changes'))
    proc=monitor=None;truth=None;outcome=dict(status='FAILED');error=None
    env=dict(os.environ,EECE499_DETECTOR='1',PYTHONDONTWRITEBYTECODE='1')
    ml=env.get('EECE499_ML_PYTHON',str(root.parent/'eece499-testbed/.venv-ml/bin/python'))
    try:
        with (path/'console.log').open('x') as console,(path/'vmstat.log').open('x') as resource:
            monitor=subprocess.Popen(['vmstat','-w','1'],stdout=resource,stderr=subprocess.STDOUT)
            proc=subprocess.Popen(command,cwd=root,env=env,stdout=console,stderr=subprocess.STDOUT)
            deadline=time.monotonic()+45;source=[]
            while not source:
                require(proc.poll() is None,'Integration stopped before first service observation')
                if (run_dir/'collector.jsonl').exists():
                    lines=(run_dir/'collector.jsonl').read_text().splitlines(keepends=True)
                    source=[r for r in (json.loads(line) for line in lines if line.endswith('\n')) if r.get('kind')=='observation' and r.get('streamId')=='service_A']
                require(time.monotonic()<deadline,'Source startup exceeded 45 s');time.sleep(.1)
            anchor=source[0]['observationStartMonotonicNs'];target=anchor+spec['onsetSeconds']*10**9
            while time.monotonic_ns()<target:
                require(proc.poll() is None,'Integration stopped before workload');time.sleep(.02)
            if case!='normal':
                runtime=load(run_dir/'runtime-manifest.json')
                require(runtime['plan']['victim']['ip']=='10.10.2.10/24','Unexpected authorized victim')
                q=subprocess.run(['mnexec','-a',str(runtime['nodes']['atk']['pid']),'/usr/bin/python3','-B','-c',probe_code(),
                    spec['mode'],str(spec['connections']),str(spec['holdSeconds']),str(spec['headerIntervalSeconds'])],capture_output=True,text=True,timeout=45)
                with (path/'workload-output.jsonl').open('x') as f:f.write(q.stdout)
                require(q.returncode==0,'Workload process failed; preserve evidence and stop')
                truth=ground_truth(spec,[json.loads(x) for x in q.stdout.splitlines() if x.strip()])
                require(truth['opened']==spec['connections'] and truth['closed']==truth['opened'],'Requested workload was not realized')
                require(truth['actualStartMonotonicNs']<truth['actualEndMonotonicNs'],'Invalid independent workload timestamps')
                write(run_dir/'probe-ground-truth.json',truth)
            rc=proc.wait(timeout=155);require(rc==0,'Integration process failed: '+str(rc))
            result=load(run_dir/'integration-results.json')
            require(result['integrationPassed'] and not result['invalidTrialReasons'],'Integration invalid; preserve and stop')
            if truth:require(max(truth['actualEndMonotonicNs'],truth['actualStartMonotonicNs']+60*10**9)<=result['measurementEndMonotonicNs'],'Incomplete workload attribution horizon')
            write(run_dir/'dataset-trial.json',dict(trialId=run_id,mode=spec['mode'],attackGroundTruth=truth if spec['mode']=='attack' else None,
                independentWorkloadTruth=truth,verificationOnly=True,notProspectiveDataset=True))
            outcomes=audit_requests(run_dir,result['measurementStartMonotonicNs'],result['measurementEndMonotonicNs'])
            evaluated=subprocess.run([ml,'-B',str(root/'evaluate_experiment.py'),str(run_dir),'--output',str(path/'evaluation.json')],
                                     capture_output=True,text=True,timeout=30,env=env)
            with (path/'evaluation-console.log').open('x') as f:f.write(evaluated.stdout+'\n'+evaluated.stderr)
            require(evaluated.returncode==0 and len(load(path/'evaluation.json'))==1 and not load(path/'evaluation.invalid.json'),'Evaluator excluded trial')
            checks=subprocess.run(['ovs-vsctl','list-br'],capture_output=True,text=True,timeout=5)
            require(not {'s1','s2'}&set(checks.stdout.split()),'Mininet bridges remain after cleanup')
            outcome=dict(status='PASS',runPath=str(run_dir),measurementSeconds=(result['measurementEndMonotonicNs']-result['measurementStartMonotonicNs'])/1e9,
                         legitimateRequestOutcomes=outcomes,groundTruth=truth,evaluation=load(path/'evaluation.json')[0],
                         cleanupBridgesAbsent=True,firstServiceAnchorMonotonicNs=anchor)
    except Exception as exc:error=type(exc).__name__+': '+str(exc);outcome['error']=error
    finally:
        if proc is not None and proc.poll() is None:
            proc.send_signal(signal.SIGINT)
            try:proc.wait(timeout=15)
            except subprocess.TimeoutExpired:
                proc.terminate()
                try:proc.wait(timeout=5)
                except subprocess.TimeoutExpired:proc.kill();proc.wait(timeout=5)
        if monitor is not None:
            monitor.terminate();monitor.wait(timeout=5)
        elapsed=(time.monotonic_ns()-started)/1e9
        outcome.update(wallClockSeconds=elapsed,resourceAfter=resource_state())
        if 'measurementSeconds' in outcome:outcome['orchestrationAndCleanupOverheadSeconds']=elapsed-outcome['measurementSeconds']
        write(path/'verification-result.json',outcome)
    print(json.dumps(outcome,indent=2))
    return 1 if error else 0


if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--case',choices=CASES,required=True);p.add_argument('--output-root',type=Path,required=True)
    a=p.parse_args();raise SystemExit(run(a.case,a.output_root))
