#!/usr/bin/env python3
"""Approved frozen 200-trial execution only. No fallback, retries or tuning.

The trial implementation below is a literal copy of the sealed pilot executor;
only main authorization, evidence paths and pilot/statistics flags differ.
Sealed pilot sources are unchanged and verified before each trial.
"""
import argparse
from collections import Counter
from datetime import datetime,timezone
import fcntl
import hashlib
import json
import os
import pwd
from pathlib import Path
import signal
import shutil
import statistics
import subprocess
import sys
import time
from sync_campaign_contract import POLICY,PLOT_SPEC,build,digest,validate
from live_rf_w6 import MODEL_SHA,SELECTION_SHA,model_path,require,contract
from controlled_live_w6 import preflight
from prospective_collect import ground_truth,audit_requests
from prospective_batch import Ledger,ResourceWatch,audit_resources
from workloads import probe_code

from sync_campaign_pilot import (ROOT,sha,load,records,write_new,verify_design,
                                 model_environment,actual_phase)

DESIGN=ROOT.parent/'sync-campaign-design-pilot-v1'
OUTPUT=ROOT.parent/'sync-campaign-main-v2'
UNIT='eece499-sync-main-v2'
ENV_FILE=Path('/run/eece499-sync-main-v2.env')
START_REVISION='c86ad6fd6570cd179e9787ce6a5237e2bab12059'
NEW_SOURCES=('sync_campaign_main.py','sync_campaign_main_audit.py')


def approved_rows(design=DESIGN):
    config,seal,_=verify_design(design)
    rows=records(design/'main-full-ledger.jsonl')
    require(len(rows)==200 and len({r['trialId'] for r in rows})==200,'Full frozen ledger required')
    return config,seal,rows


def environment_line(key,value):
    require(value and all(c not in value for c in ('\n','\r','\0')),'Missing/unsupported environment value: '+key)
    return key+'="'+value.replace('\\','\\\\').replace('"','\\"')+'"\n'


def git(*args):
    """Read local provenance as the checkout owner, including inside systemd."""
    identity={}
    env=dict(os.environ,GIT_TERMINAL_PROMPT='0',GIT_ASKPASS='',SSH_ASKPASS='')
    if os.geteuid()==0:
        uid=ROOT.stat().st_uid
        require(uid>0,'Expected a researcher-owned checkout')
        account=pwd.getpwuid(uid)
        env.update(HOME=account.pw_dir,USER=account.pw_name,LOGNAME=account.pw_name)
        identity=dict(user=uid,group=account.pw_gid,extra_groups=os.getgrouplist(account.pw_name,account.pw_gid))
    return subprocess.check_output(['git','-C',str(ROOT),*args],text=True,timeout=30,env=env,**identity).strip()


def remote_revision():
    """Read GitHub as the invoking researcher, never with root credentials."""
    env=dict(os.environ,GIT_TERMINAL_PROMPT='0',GIT_ASKPASS='',SSH_ASKPASS='')
    identity={}
    if os.geteuid()==0:
        uid=int(os.environ.get('SUDO_UID','0'))
        require(uid>0,'Launch using sudo from the research user; root Git credentials are not used')
        account=pwd.getpwuid(uid)
        env.update(HOME=account.pw_dir,USER=account.pw_name,LOGNAME=account.pw_name)
        identity=dict(user=uid,group=account.pw_gid,extra_groups=os.getgrouplist(account.pw_name,account.pw_gid))
    response=subprocess.check_output(['git','-C',str(ROOT),'ls-remote','origin',
        'refs/heads/codex/sync-campaign-design-pilot'],text=True,timeout=30,env=env,**identity)
    require(len(response.split())==2,'Unexpected remote branch response')
    return response.split()[0]


def state(events,rows):
    ids={r['trialId'] for r in rows}; starts={}; done={}; failures=[]
    for e in events:
        if e['kind']=='trial_started':
            require(e['trialId'] in ids and e['trialId'] not in starts,'Duplicate or unplanned trial start')
            starts[e['trialId']]=e
        elif e['kind']=='trial_finished':
            require(e['trialId'] in starts and e['trialId'] not in done,'Unmatched or duplicate finish')
            require(e['attemptId']==starts[e['trialId']]['attemptId'],'Attempt identity mismatch')
            done[e['trialId']]=e
            if not e['valid']:failures.append(e['trialId'])
    order=[r['trialId'] for r in rows]
    require(list(starts)==order[:len(starts)],'Execution order differs from frozen ledger')
    valid={k for k,e in done.items() if e['valid']}
    audited={e['trialId'] for e in events if e['kind']=='trial_audited'}
    require(audited<=valid,'Audit without valid trial')
    return dict(starts=starts,done=done,valid=valid,invalid=failures,incomplete=set(starts)-set(done))


def progress(output):
    rows=records(output/'main-full-ledger.jsonl'); events=Ledger(output/'execution-ledger').events
    s=state(events,rows); times=[e['wallClockSeconds'] for e in s['done'].values()]
    mean=statistics.mean(times) if times else 197.40818624766666
    remaining=len(rows)-len(s['valid']); eta=time.time()+remaining*mean
    return dict(planned=200,attempted=len(s['starts']),valid=len(s['valid']),invalid=len(s['invalid']),
        incomplete=len(s['incomplete']),remaining=remaining,currentTrials=sorted(s['incomplete']),
        meanCompletedWallSeconds=mean,estimatedRemainingHours=remaining*mean/3600,
        estimatedCompletionUTC=datetime.fromtimestamp(eta,timezone.utc).isoformat(),
        progressBasis='Execution only; independent of detection performance',
        terminalStatus=next((e['status'] for e in reversed(events) if e['kind']=='campaign_finished'),None))


def verify_execution(output):
    config,seal,rows=approved_rows(); auth=load(output/'execution-authorization.json')
    require(auth['approvedTrials']==200 and auth['plan']=='full' and auth['startingRevision']==START_REVISION,'Main authorization mismatch')
    require(auth['designSealSha256']==sha(DESIGN/'design-seal.json') and auth['ledgerSha256']==sha(DESIGN/'main-full-ledger.jsonl'),'Frozen design/ledger changed')
    require(sha(output/'main-full-ledger.jsonl')==auth['ledgerSha256'] and sha(output/'design-seal.json')==auth['designSealSha256'],'Execution snapshot changed')
    require(git('rev-parse','HEAD')==auth['executionRevision'] and not git('status','--porcelain'),'Execution checkout revision/status changed')
    require(all(sha(ROOT/k)==h for k,h in auth['executionSourceSha256'].items()),'Execution source changed')
    require(model_environment()==config['modelEnvironment'],'ML environment changed')
    require(auth['modelSha256']==MODEL_SHA==sha(model_path()),'Frozen model changed')
    events=Ledger(output/'execution-ledger').events
    require(events and events[0]['kind']=='main_authorized' and events[0]['authorizationSha256']==sha(output/'execution-authorization.json'),'Authorization record changed')
    return config,seal,rows,auth


def check_remaining_disk(output,remaining):
    pilot=list((DESIGN/'pilot-attempts').glob('*/a01'))
    sizes=[sum(p.stat().st_size for p in path.rglob('*') if p.is_file()) for path in pilot]
    require(len(sizes)==6,'Six pilot volume records required')
    projected=max(sizes)*remaining*3  # factor 3 covers longer-run diagnostics, plus frozen 2 GiB reserve
    free=shutil.disk_usage(output).free
    require(free>=projected+POLICY['resourceStops']['minimumFreeDiskBytes'],'Insufficient projected campaign space')
    return dict(freeBytes=free,maximumPilotAttemptBytes=max(sizes),projectedRemainingBytes=projected,
                volumeSafetyFactor=3,remainingTrials=remaining)


def execute(output):
    require(os.geteuid()==0,'Privileged persistent service required')
    require(os.environ.get('INVOCATION_ID'),'Execution must run under the system service manager')
    output=output.resolve(); config,seal,rows,auth=verify_execution(output)
    with (output/'.execution.lock').open('a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        ledger=Ledger(output/'execution-ledger'); s=state(ledger.events,rows)
        require(not s['invalid'] and not s['incomplete'],'Failed/incomplete attempt requires review; no automatic retry')
        require({e['trialId'] for e in ledger.events if e['kind']=='trial_audited'}==s['valid'],
                'Unaudited completed attempt requires review before resume')
        for signum in (signal.SIGTERM,signal.SIGHUP):
            signal.signal(signum,lambda *_: (_ for _ in ()).throw(KeyboardInterrupt()))
        ledger.append('campaign_session_started',executionRevision=auth['executionRevision'],
                      bootId=Path('/proc/sys/kernel/random/boot_id').read_text().strip(),remaining=200-len(s['valid']))
        status='COMPLETE'
        try:
            for row in rows:
                if row['trialId'] in s['valid']:continue
                verify_execution(output); check_remaining_disk(output,200-len(s['valid']))
                require(run_trial(output,row,'a01',ledger,config,seal),'Technical trial failure; preserved without retry')
                # Check independently before accepting the checkpoint, never based on detector outcome.
                from sync_campaign_main_audit import analyse_main_attempt
                path=output/'main-attempts'/row['trialId']/'a01'
                audit=analyse_main_attempt(path,row)
                require(not any(p.exists() for p in (path/'audit-failure.json',)),'Prior audit failure')
                write_new(path/'independent-trial-audit.json',audit,True)
                ledger.append('trial_audited',trialId=row['trialId'],attemptId='a01',
                              auditSha256=sha(path/'independent-trial-audit.json'))
                s=state(ledger.events,rows)
                p=progress(output); (output/'checkpoints').mkdir(exist_ok=True)
                write_new(output/'checkpoints'/f"{len(s['valid']):04}.json",p,True)
                print('PROGRESS',json.dumps(p),flush=True)
        except BaseException as exc:
            status='STOPPED_TECHNICAL'; ledger.append('campaign_stopped',reason=type(exc).__name__+': '+str(exc))
            print('STOPPED',type(exc).__name__,str(exc),flush=True)
        finally:
            ledger.append('campaign_finished',status=status)
            try:
                from sync_campaign_main_audit import audit_campaign
                report=audit_campaign(output)
                print('AUDIT',report['status'],json.dumps(report['counts']),flush=True)
            finally:
                if ENV_FILE.exists():ENV_FILE.unlink()
        return 0 if status=='COMPLETE' else 1


def manager_properties(unit):
    raw=subprocess.check_output(['systemctl','show',unit,'-p','MainPID','-p','ControlGroup','-p','ActiveState','-p','Result','-p','SubState'],text=True)
    return dict(line.split('=',1) for line in raw.splitlines() if '=' in line)


def persistent_probe(output):
    proof=output/'persistence-proof.json'; name=UNIT+'-proof'
    code="import json,os,time; from pathlib import Path; from sync_campaign_main import verify_execution; verify_execution(Path("+repr(str(output))+")); time.sleep(3); Path("+repr(str(proof))+ ").write_text(json.dumps(dict(pid=os.getpid(),ppid=os.getppid(),invocationId=os.environ.get('INVOCATION_ID'),cgroup=Path('/proc/self/cgroup').read_text(),executionStartupVerified=True,completedUnixNs=time.time_ns())))"
    subprocess.run(['systemd-run','--unit',name,'--property=Type=exec','--property=RemainAfterExit=yes',
                    '--property=WorkingDirectory='+str(ROOT),
                    '--property=StandardOutput=append:'+str(output/'persistence-proof.log'),
                    '--property=StandardError=append:'+str(output/'persistence-proof.log'),
                    '/usr/bin/python3','-B','-c',code],check=True)
    deadline=time.monotonic()+20
    while not proof.exists():
        require(time.monotonic()<deadline,'Detached persistence proof did not complete'); time.sleep(.2)
    p=load(proof); state=manager_properties(name)
    require(p['ppid']==1 and p['invocationId'] and p['executionStartupVerified'] and '/system.slice/'+name+'.service' in p['cgroup'] and state['Result']=='success','System-manager persistence/startup proof failed')
    write_new(output/'persistence-verification.json',dict(status='PASS',proof=p,unit=state,
        mechanism='System-manager-owned cgroup and PPID 1 after systemd-run client exited; not an SSH/session child'),True)
    subprocess.run(['systemctl','stop',name],check=True)


def launch(output):
    require(os.geteuid()==0,'Run launch from Ubuntu terminal using sudo -E')
    require(output.absolute()==OUTPUT and not output.exists(),'Fresh fixed main output directory required; existing campaign requires reviewed resume')
    config,seal,rows=approved_rows()
    require(not git('status','--porcelain'),'Clean committed checkout required')
    git('merge-base','--is-ancestor',START_REVISION,'HEAD')
    revision=git('rev-parse','HEAD')
    require(remote_revision()==revision,'GitHub and Ubuntu differ')
    require(model_environment()==config['modelEnvironment'],'ML environment changed since freeze')
    require(os.environ.get('DITTO_URL','http://localhost:8080')=='http://localhost:8080','Unexpected Ditto endpoint')
    require(os.environ.get('DITTO_SUBJECT')=='nginx:'+os.environ.get('DITTO_USERNAME',''),'Unexpected Ditto subject mapping')
    before=preflight(ROOT)
    failed=subprocess.check_output(['systemctl','--failed','--no-legend','--plain'],text=True)
    require(all(not line.strip() or line.split()[0]=='fwupd-refresh.service' for line in failed.splitlines()),'Unexpected failed system service')
    output.mkdir(exist_ok=False)
    write_new(output/'overnight-preflight.json',dict(status='PASS',resources=before,
        disk=check_remaining_disk(output,200),noncriticalFailedServices=failed,
        credentialPresence={k:bool(os.environ.get(k)) for k in ('DITTO_USERNAME','DITTO_PASSWORD','DITTO_SUBJECT')},
        credentialValuesLogged=False,hostRequirement='AC power, lid open, screen-on freeze workaround; no VMware pause/suspend/shutdown'),True)
    for name in ('main-full-ledger.jsonl','design-seal.json'):
        with (output/name).open('xb') as f:f.write((DESIGN/name).read_bytes());f.flush();os.fsync(f.fileno())
        (output/name).chmod(0o444)
    write_new(output/'execution-authorization.json',dict(schema='approved-sync-main-execution-v1',
        plan='full',approvedTrials=200,startingRevision=START_REVISION,executionRevision=revision,
        executionSourceSha256={name:sha(ROOT/name) for name in NEW_SOURCES},
        modelSha256=MODEL_SHA,designSealSha256=sha(DESIGN/'design-seal.json'),ledgerSha256=sha(DESIGN/'main-full-ledger.jsonl'),
        authorizedUnixNs=time.time_ns(),authority='Explicit user approval of the frozen full campaign',
        noAutomaticRetries=True,stopOnTechnicalFailure=True,supervision='systemd system service; Restart=no; KillMode=control-group; sleep/idle inhibitor'),True)
    Ledger(output/'execution-ledger').append('main_authorized',authorizationSha256=sha(output/'execution-authorization.json'))
    persistent_probe(output)
    start_service(output)


def resume_launch(output):
    require(os.geteuid()==0,'Privileged launch required')
    config,seal,rows,auth=verify_execution(output)
    ledger=Ledger(output/'execution-ledger'); s=state(ledger.events,rows)
    require(not s['invalid'] and not s['incomplete'] and len(s['valid'])<200,'Failed/incomplete/completed campaign cannot be automatically resumed')
    audits={e['trialId']:e for e in ledger.events if e['kind']=='trial_audited'}
    require(set(audits)==s['valid'],'Unaudited completion requires independent review')
    for trial_id in s['valid']:
        require(sha(output/'main-attempts'/trial_id/'a01'/'independent-trial-audit.json')==audits[trial_id]['auditSha256'],'Checkpoint audit changed')
    require(manager_properties(UNIT)['ActiveState'] not in ('active','activating','deactivating'),'Campaign already running')
    preflight(ROOT);check_remaining_disk(output,200-len(s['valid']))
    start_service(output)


def start_service(output):
    require(not ENV_FILE.exists(),'Existing credential environment file: stop')
    keys=('DITTO_URL','DITTO_USERNAME','DITTO_PASSWORD','DITTO_SUBJECT','EECE499_ML_PYTHON')
    fd=os.open(ENV_FILE,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
    try:
        with os.fdopen(fd,'w') as f:
            for key in keys:
                value=os.environ.get(key,'http://localhost:8080' if key=='DITTO_URL' else '')
                f.write(environment_line(key,value))
    except BaseException:
        ENV_FILE.unlink(missing_ok=True);raise
    subprocess.run(['systemd-run','--unit',UNIT,'--property=Type=exec','--property=Restart=no',
        '--property=KillMode=control-group','--property=TimeoutStopSec=45s','--property=UMask=0022',
        '--property=WorkingDirectory='+str(ROOT),'--property=EnvironmentFile='+str(ENV_FILE),
        '--property=StandardOutput=append:'+str(output/'supervisor.log'),
        '--property=StandardError=append:'+str(output/'supervisor.log'),
        '/usr/bin/systemd-inhibit','--what=sleep:idle','--mode=block','--why=EECE499 authorized isolated research campaign',
        '/usr/bin/python3','-u','-B',str(ROOT/'sync_campaign_main.py'),'--directory',str(output),'--execute'],check=True)
    properties=manager_properties(UNIT)
    require(properties['ActiveState']=='active' and int(properties['MainPID'])>0,'Persistent campaign service not active; inspect preserved records')
    print(json.dumps(dict(status='LAUNCHED',unit=UNIT,manager=properties,output=str(output),
        estimate='Approximately 11 hours; reserve 14 hours',progressCommand='python3 -B sync_campaign_main.py --directory '+str(output)+' --status'),indent=2))


def run_trial(output,row,attempt,ledger,config,seal):
    require(row in records(output/'main-full-ledger.jsonl') and row['purpose']=='main-planned-only','Unplanned main trial')
    require(attempt.isalnum() and len(attempt)<=8,'Unsafe attempt identity')
    path=output/'main-attempts'/row['trialId']/attempt;path.parent.mkdir(parents=True,exist_ok=True);path.mkdir(exist_ok=False)
    run=path/'run';run_id=row['trialId']+'-'+attempt;started=time.monotonic_ns()
    write_new(path/'attempt.json',dict(planned=row,attemptId=attempt,runId=run_id,designSealSha256=sha(output/'design-seal.json'),
        sourceRevision=git('rev-parse','HEAD'),frozenSourceRevision=config['sourceRevision'],purpose='approved-full-main-campaign'))
    ledger.append('trial_started',trialId=row['trialId'],attemptId=attempt,configurationSha256=digest(row),evidencePath=str(path),
                  designSealSha256=sha(output/'design-seal.json'),startedUnixNs=time.time_ns())
    print('START',row['trialId'],f"T={row['intervalSeconds']} d={row['delaySeconds']} loss={row['loss']} phase={row['phaseFraction']}",flush=True)
    proc=None;watch=None;truth=None;error=None;result=dict(status='FAILED',valid=False)
    env=dict(os.environ,EECE499_DETECTOR='1',PYTHONDONTWRITEBYTECODE='1')
    ml=env.get('EECE499_ML_PYTHON',str(ROOT.parent/'eece499-testbed/.venv-ml/bin/python'))
    command=['/usr/bin/python3','-B',str(ROOT/'topology.py'),'--telemetry-demo','--ditto','--duration','180',
        '--sample-interval','1','--service-window-observations',str(contract()['sourceObservationCount']),'--read-interval','1',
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
                campaignPilot=False,excludeFromMainStatistics=False))
            http=audit_requests(run,a,integration['measurementEndMonotonicNs'])
            evaluated=subprocess.run([ml,'-B',str(ROOT/'evaluate_experiment.py'),str(run),'--output',str(path/'evaluation.json')],capture_output=True,text=True,timeout=45,env=env)
            with (path/'evaluation-console.log').open('x') as f:f.write(evaluated.stdout+'\n'+evaluated.stderr)
            require(evaluated.returncode==0 and len(load(path/'evaluation.json'))==1 and not load(path/'evaluation.invalid.json'),'Evaluator excluded main trial')
            bridges=subprocess.run(['ovs-vsctl','list-br'],capture_output=True,text=True,timeout=5)
            require(bridges.returncode==0 and not {'s1','s2'}&set(bridges.stdout.split()),'Mininet cleanup incomplete')
            result=dict(status='PASS',valid=True,runId=run_id,measuredSeconds=180,evaluation=load(path/'evaluation.json')[0],
                        legitimateRequestOutcomes=http,workloadTruth=truth,cleanupBridgesAbsent=True,excludeFromMainStatistics=False)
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
        write_new(path/'trial-result.json',result)
        ledger.append('trial_finished',trialId=row['trialId'],attemptId=attempt,valid=result['valid'],
            wallClockSeconds=wall,evidencePath=str(path),resultSha256=sha(path/'trial-result.json'),reason=result.get('error'))
    print(result['status'],row['trialId'],'wall seconds',round(wall,3),'event',result.get('evaluation',{}).get('attackEvent',{}).get('outcome'),flush=True)
    return result['valid']



if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--directory',type=Path,default=OUTPUT)
    g=p.add_mutually_exclusive_group(required=True)
    for name in ('launch','resume-launch','execute','status'):g.add_argument('--'+name,action='store_true')
    a=p.parse_args()
    if a.launch:launch(a.directory)
    elif a.resume_launch:resume_launch(a.directory)
    elif a.execute:raise SystemExit(execute(a.directory))
    else:print(json.dumps(progress(a.directory),indent=2))
