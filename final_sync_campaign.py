"""Sealed LR/W1 campaigns; --revised-200 selects the approved duration-balanced replacement."""
import argparse,fcntl,json,math,os,random,signal,subprocess,sys,time,shutil,statistics
from pathlib import Path
from collections import Counter
ROOT=Path(__file__).resolve().parent
OUTPUT=ROOT.parent/'sync-campaign-lr-w1-final-v1'
UNIT='eece499-sync-lr-w1-final-v1'
ENV=Path('/run/'+UNIT+'.env')
START='394b144db260f1ffa448c22eac59c2b18bd873c1'
MODEL='fe387eada9bab853811b1c63619f3a9ec0c6680d2f6f613598b93989d373ffa8'
TRIAL_COUNT=150
REPETITIONS=3
REVISED=False
PHASES=(1/6,.5,5/6)
SEED_BASE=730000
ORDER_SEED=4992619

def use_revised_200():
    """Explicit new campaign profile; the discontinued v1 output is never reused."""
    global OUTPUT,UNIT,ENV,START,TRIAL_COUNT,REPETITIONS,REVISED,PHASES,SEED_BASE,ORDER_SEED
    OUTPUT=ROOT.parent/'sync-campaign-lr-w1-final-v2';UNIT='eece499-sync-lr-w1-final-v2';ENV=Path('/run/'+UNIT+'.env')
    START='58ba404752e646297a863602d2bd6a6ea19ffaf4'
    TRIAL_COUNT=200;REPETITIONS=4;REVISED=True;PHASES=(.125,.625,.375,.875)
    SEED_BASE=730000;ORDER_SEED=4992619  # Retain the approved seed rules; all executions/IDs are new.
CATEGORIES=('normal','slow','low','medium','high')
CONDITIONS=[('B0',1,0,0),('I2',2,0,0),('I3',3,0,0),('I4',4,0,0),
    ('D1',1,1,0),('D2',1,2,0),('D5',1,5,0),('L10',1,0,.1),('L20',1,0,.2),('L30',1,0,.3)]
SOURCES=('final_sync_campaign.py','sync_campaign_main.py','sync_campaign_main_audit.py',
    'sync_campaign_pilot.py','sync_campaign_contract.py','sync_campaign_analysis.py','live_rf_w6.py',
    'corrected_live_contract.py','integration.py','pipeline.py','detector_client.py','detector_worker.py',
    'http_telemetry.py','topology.py','workloads.py','evaluate_experiment.py','evaluate_live_w6.py',
    'prospective_collect.py','prospective_batch.py','collection_contract.py','reconstruct_prospective_windows.py')

def require(ok,message):
    if not ok:raise ValueError(message)
def load(p):return json.loads(p.read_text())
def sha(p):
    import hashlib
    return hashlib.sha256(p.read_bytes()).hexdigest()
def write(p,obj):
    with p.open('x') as f:json.dump(obj,f,indent=2,allow_nan=False);f.write('\n');f.flush();os.fsync(f.fileno())
    p.chmod(0o444)
def git(*a):
    from revised_workload_contract import git_as_owner
    return git_as_owner(ROOT,*a)

def build():
    rows=[]
    for rep in range(1,REPETITIONS+1):
        block=[]
        for condition_index,(cid,interval,delay,loss) in enumerate(CONDITIONS):
            for i,cat in enumerate(CATEGORIES):
                mode='normal' if cat=='normal' else 'legitimate-slow' if cat=='slow' else 'attack'
                count=None if cat=='normal' else (2,6,10,6)[rep-1] if cat=='slow' else dict(low=2,medium=6,high=10)[cat]
                phase=PHASES[rep-1]
                # Opposite-phase pairs, counterbalanced across the ten conditions and attack loads.
                hold=6 if REVISED and mode=='attack' and (rep-1)//2==(condition_index+i-2)%2 else 15
                block.append(dict(trialId=f'synclr-final-v{2 if REVISED else 1}-{cid}-{cat}-r{rep:02}',purpose='main-planned-only',
                    conditionId=cid,category=cat,repetition=rep,mode=mode,connections=count,
                    holdSeconds=None if mode=='normal' else hold,headerIntervalSeconds=2,seed=SEED_BASE+100*i+10*rep,
                    phaseFraction=phase,intervalSeconds=interval,delaySeconds=delay,loss=loss,
                    measuredDurationSeconds=180,sourceIntervalSeconds=1,observerIntervalSeconds=1,horizonSeconds=60,
                    plannedOnsetOffsetSeconds=math.ceil(48/interval)*interval+phase*interval))
        random.Random(ORDER_SEED+rep).shuffle(block);rows+=block
    require(len({r['trialId'] for r in rows})==TRIAL_COUNT,'Trial identities')
    require(all(sum(r['conditionId']==c[0] and r['category']==k for r in rows)==REPETITIONS for c in CONDITIONS for k in CATEGORIES),'Cell balance')
    if REVISED:
        for c in CONDITIONS:
            for cat in ('low','medium','high'):
                cell=[r for r in rows if r['conditionId']==c[0] and r['category']==cat]
                require(Counter(r['holdSeconds'] for r in cell)=={6:2,15:2},'Attack duration balance')
                require({r['phaseFraction'] for r in cell}==set(PHASES),'Cell phase balance')
        for cat in ('low','medium','high'):
            for p in PHASES:
                require(Counter(r['holdSeconds'] for r in rows if r['category']==cat and r['phaseFraction']==p)=={6:5,15:5},'Across-condition duration/phase balance')
    require(all(r['plannedOnsetOffsetSeconds']+3+60+1+r['intervalSeconds']+r['delaySeconds']+3<=180 for r in rows),'Horizon')
    return rows

def bind():
    os.environ['EECE499_CORRECTED_SELECTION']=str(ROOT.parent/'corrected-frozen-detector-v1/selection.json')
    os.environ['EECE499_MODEL_PATH']=str(ROOT.parent/'corrected-frozen-detector-v1/model.joblib')
    os.environ.setdefault('EECE499_ML_PYTHON',str(ROOT.parent/'eece499-testbed/.venv-ml/bin/python'))
    from live_rf_w6 import contract
    require(contract()['modelSha256']==MODEL and contract()['sourceObservationCount']==1,'LR/W1 runtime binding failed')

def verify():
    bind();manifest=load(OUTPUT/'manifest.json');seal=load(OUTPUT/'design-seal.json')
    require(manifest['trials']==build() and manifest['modelSha256']==MODEL,'Manifest differs from approved plan')
    require(sha(OUTPUT/'manifest.json')==seal['manifestSha256'],'Manifest hash')
    require(sha(OUTPUT/'main-full-ledger.jsonl')==seal['ledgerSha256'],'Plan ledger hash')
    rows=[json.loads(x) for x in (OUTPUT/'main-full-ledger.jsonl').read_text().splitlines()]
    require(rows==manifest['trials'],'Plan ledger contents')
    from campaign_recovery import verify_revision
    verify_revision(ROOT,OUTPUT,manifest)
    require(sha(Path(os.environ['EECE499_MODEL_PATH']))==MODEL,'Frozen model hash')
    require(sha(Path(os.environ['EECE499_CORRECTED_SELECTION']))==manifest['selectionSha256'],'Frozen selection hash')
    return manifest,seal,rows

def prepare():
    bind();require(not OUTPUT.exists(),'Fresh output required; never overwrite an attempt')
    require(not git('status','--porcelain'),'Commit tested code first');git('merge-base','--is-ancestor',START,'HEAD')
    revision=git('rev-parse','HEAD')
    require(git('ls-remote','origin','refs/heads/codex/revised-workload-methodology-v2').split()[0]==revision,'GitHub/Ubuntu differ')
    from live_rf_w6 import contract
    rows=build();retired=None
    if REVISED:
        from prospective_batch import Ledger
        from sync_campaign_main import state
        old=ROOT.parent/'sync-campaign-lr-w1-final-v1';prior=load(old/'manifest.json')
        events=Ledger(old/'execution-ledger').events;s=state(events,prior['trials'])
        require(not s['incomplete'] and not s['invalid'] and any(e.get('status')=='PAUSED_AT_BOUNDARY' for e in events),'Prior campaign did not stop cleanly')
        audited={e['trialId'] for e in events if e['kind']=='trial_audited'}
        require(audited==s['valid'],'Prior completion not audited')
        require({r['trialId'] for r in rows}.isdisjoint(r['trialId'] for r in prior['trials']),'Old/new trial IDs overlap')
        retired=dict(path=str(old),status='DISCONTINUED_AT_COMPLETED_TRIAL_BOUNDARY',validAudited=len(audited),
            invalid=0,incomplete=0,manifestSha256=sha(old/'manifest.json'),auditSha256=sha(old/'campaign-audit-01.json'),
            excludedFromNewStatistics=True)
    OUTPUT.mkdir()
    m=dict(schema=f'approved-final-lr-w1-campaign-v{2 if REVISED else 1}',authority=f'Explicit user approval of {TRIAL_COUNT}-trial corrected campaign',
        sourceRevision=revision,sourceSha256={n:sha(ROOT/n) for n in SOURCES},modelSha256=MODEL,
        selectionSha256=contract()['selectionSha256'],contract=contract(),trials=rows,
        seedRule=f'{SEED_BASE} + 100*categoryIndex + 10*repetition; matched blocks across conditions; independent executions',
        orderSeed=ORDER_SEED,measurementSeconds=180,horizonSeconds=60,detectorEnabled=True,
        attackDurationRule='Two 6 s and two 15 s per attack-load/condition cell; opposite-phase pairs; alternate assignment by condition/load parity' if REVISED else '15 seconds',
        phaseFractions=PHASES,statisticalInputs='Only this campaign output; discontinued campaign excluded',discontinuedCampaign=retired,
        impairmentScope='Application telemetry delivery only; no Mininet application-link impairment',
        falseAlerts='Report slow controls separately for full trial and active slow session',
        noAutomaticRetries=True,frozenUnixNs=time.time_ns())
    write(OUTPUT/'manifest.json',m)
    with (OUTPUT/'main-full-ledger.jsonl').open('x') as f:
        for row in rows:f.write(json.dumps(row)+'\n')
        f.flush();os.fsync(f.fileno())
    (OUTPUT/'main-full-ledger.jsonl').chmod(0o444)
    write(OUTPUT/'design-seal.json',dict(manifestSha256=sha(OUTPUT/'manifest.json'),ledgerSha256=sha(OUTPUT/'main-full-ledger.jsonl')))
    from prospective_batch import Ledger
    Ledger(OUTPUT/'execution-ledger').append('campaign_authorized',manifestSha256=sha(OUTPUT/'manifest.json'),approvedTrials=TRIAL_COUNT)
    verify();print('SEALED',OUTPUT,flush=True)

def progress():
    from campaign_recovery import recovery_state as state
    from prospective_batch import Ledger
    rows=load(OUTPUT/'manifest.json')['trials'];events=Ledger(OUTPUT/'execution-ledger').events;s=state(events,rows)
    audited={e['trialId'] for e in events if e['kind']=='trial_audited'}
    mean=statistics.mean(e['wallClockSeconds'] for e in s['done'].values()) if s['done'] else 197.1 if REVISED else 195.32279672475
    eta=time.time()+(TRIAL_COUNT-len(audited))*mean
    from datetime import datetime,timezone
    return dict(planned=TRIAL_COUNT,attempted=s['attemptedTrials'],executionAttempts=s['totalAttempts'],
        historicalInvalidAttempts=s['historicalInvalidAttempts'],authorizedReplacements=s['replacements'],
        validAudited=len(audited),invalid=len(s['invalid']),
        incomplete=len(s['incomplete']),currentTrials=sorted(s['incomplete']),remaining=TRIAL_COUNT-len(audited),
        estimatedRemainingHours=(TRIAL_COUNT-len(audited))*mean/3600,estimatedCompletionUTC=datetime.fromtimestamp(eta,timezone.utc).isoformat(),
        terminalStatus=next((e.get('status') if e['kind']=='campaign_finished' else None for e in reversed(events) if e['kind'] in ('campaign_finished','session_started')),None))

def preflight():
    manifest,seal,rows=verify()
    from controlled_live_w6 import preflight as checked
    before=checked(ROOT)
    require(os.environ.get('DITTO_URL','http://localhost:8080')=='http://localhost:8080','Ditto URL')
    require(os.environ.get('DITTO_SUBJECT')=='nginx:'+os.environ.get('DITTO_USERNAME',''),'Subject mapping')
    for unit in ('docker','openvswitch-switch'):
        require(subprocess.run(['systemctl','is-active','--quiet',unit]).returncode==0,'Essential service inactive: '+unit)
    sizes=[sum(p.stat().st_size for p in case.rglob('*') if p.is_file()) for case in (ROOT.parent/'corrected-live-verification-v1').iterdir() if case.is_dir()]
    projected=max(sizes)*TRIAL_COUNT*3;require(shutil.disk_usage(OUTPUT).free>projected+2*2**30,'Projected disk reserve')
    subprocess.run([os.environ['EECE499_ML_PYTHON'],'-B','-c','from live_rf_w6 import load_model; load_model()'],cwd=ROOT,check=True)
    return dict(status='PASS',resources=before,projectedOutputBytes=projected,modelSha256=MODEL,
        credentialsPresent=True,credentialValuesLogged=False,hostRequirement='AC connected; VMware running; avoid screen-off freezing; do not suspend host')

def final_audit():
    manifest,seal,rows=verify()
    from prospective_batch import Ledger
    from campaign_recovery import recovery_state as state
    events=Ledger(OUTPUT/'execution-ledger').events;s=state(events,rows);results=[];hashes={}
    audits={e['trialId']:e for e in events if e['kind']=='trial_audited'}
    from sync_campaign_main_audit import analyse_main_attempt
    for row in rows:
        if row['trialId'] not in audits:continue
        p=OUTPUT/'main-attempts'/row['trialId']/audits[row['trialId']]['attemptId']/'independent-trial-audit.json'
        require(sha(p)==audits[row['trialId']]['auditSha256'],'Checkpoint audit changed')
        result=analyse_main_attempt(p.parent,row);require(result==load(p),'Independent final replay differs');results.append(result)
        for f in p.parent.rglob('*'):
            if f.is_file():hashes[f.relative_to(OUTPUT).as_posix()]=sha(f)
    write(OUTPUT/f'campaign-audit-{len(list(OUTPUT.glob("campaign-audit-*.json")))+1:02}.json',
        dict(status='PASS' if len(results)==TRIAL_COUNT and not s['invalid'] else 'INCOMPLETE_OR_FAILED',counts=progress(),
            trials=results,modelSha256=MODEL,manifestSha256=sha(OUTPUT/'manifest.json'),inputSha256=hashes,
            note='Valid misses, late detections and false positives retained; repeated decisions are not independent trials'))

def execute():
    require(os.geteuid()==0 and os.environ.get('INVOCATION_ID'),'Root system service required')
    manifest,seal,rows=verify()
    from prospective_batch import Ledger
    from sync_campaign_main import run_trial
    from campaign_recovery import recovery_state as state
    from sync_campaign_main_audit import analyse_main_attempt
    with (OUTPUT/'.execution.lock').open('a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        ledger=Ledger(OUTPUT/'execution-ledger');s=state(ledger.events,rows)
        audited={e['trialId'] for e in ledger.events if e['kind']=='trial_audited'}
        require(not s['invalid'] and not s['incomplete'] and audited==s['valid'],'Failed, incomplete or unaudited attempt requires review')
        stop=[False]
        for sig in (signal.SIGTERM,signal.SIGHUP):signal.signal(sig,lambda *_:stop.__setitem__(0,True))
        ledger.append('session_started',pid=os.getpid(),sourceRevision=git('rev-parse','HEAD'),frozenSourceRevision=manifest['sourceRevision']);status='COMPLETE'
        try:
            for row in rows:
                if row['trialId'] in audited:continue
                if stop[0] or (OUTPUT/'STOP_AFTER_TRIAL').exists():status='PAUSED_AT_BOUNDARY';break
                verify()
                attempt=s['replacements'].get(row['trialId'],'a01')
                require(run_trial(OUTPUT,row,attempt,ledger,dict(sourceRevision=manifest['sourceRevision']),seal),'Technical failure; no automatic retry')
                path=OUTPUT/'main-attempts'/row['trialId']/attempt;audit=analyse_main_attempt(path,row)
                write(path/'independent-trial-audit.json',audit)
                ledger.append('trial_audited',trialId=row['trialId'],attemptId=attempt,auditSha256=sha(path/'independent-trial-audit.json'))
                print('PROGRESS',json.dumps(progress()),flush=True)
        except BaseException as exc:
            status='STOPPED_TECHNICAL';ledger.append('campaign_stopped',reason=type(exc).__name__+': '+str(exc));print('STOPPED',repr(exc),flush=True)
        finally:
            ledger.append('campaign_finished',status=status)
            try:final_audit()
            finally:ENV.unlink(missing_ok=True)
        return 0 if status=='COMPLETE' else 1

def launch(resume=False):
    bind();before=preflight();manifest,seal,rows=verify()
    require(git('ls-remote','origin','refs/heads/codex/revised-workload-methodology-v2').split()[0]==git('rev-parse','HEAD'),'GitHub/Ubuntu differ')
    require(not (OUTPUT/'STOP_AFTER_TRIAL').exists(),'Boundary stop flag still present')
    from sync_campaign_main import environment_line,manager_properties
    from campaign_recovery import recovery_state as state,authorize
    from prospective_batch import Ledger
    ledger=Ledger(OUTPUT/'execution-ledger')
    if resume and (OUTPUT/'recovery-amendment-01.json').exists():authorize(OUTPUT,ledger,manifest)
    events=ledger.events;s=state(events,rows)
    require(resume or not s['starts'],'Existing attempts require explicit --resume')
    require(not s['invalid'] and not s['incomplete'] and len(s['valid'])<TRIAL_COUNT,'Failed/incomplete/finished campaign requires review')
    if REVISED:
        old=subprocess.run(['systemctl','show','eece499-sync-lr-w1-final-v1','-p','ActiveState'],capture_output=True,text=True).stdout.strip()
        require(old not in ('ActiveState=active','ActiveState=activating','ActiveState=deactivating'),'Discontinued campaign is still active')
    current=subprocess.run(['systemctl','show',UNIT,'-p','ActiveState'],capture_output=True,text=True).stdout.strip()
    require(current not in ('ActiveState=active','ActiveState=activating','ActiveState=deactivating'),'Campaign already active')
    audits={e['trialId']:e for e in events if e['kind']=='trial_audited'}
    require(set(audits)==s['valid'],'Unaudited completion requires review')
    for tid,event in audits.items():
        require(sha(OUTPUT/'main-attempts'/tid/event['attemptId']/'independent-trial-audit.json')==event['auditSha256'],'Checkpoint audit changed')
    active=subprocess.check_output(['systemctl','list-units','--state=active,activating,deactivating','--no-legend','--plain',UNIT+'*'],text=True)
    require(not active.strip(),'Another campaign session is active')
    require(not ENV.exists(),'Stale credential file: preserve and review')
    index=len(list(OUTPUT.glob('launch-*.json')))+1;write(OUTPUT/f'launch-{index:02}.json',before)
    launch_unit=UNIT if index==1 else UNIT+f'-resume-{index:02}'
    fd=os.open(ENV,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
    with os.fdopen(fd,'w') as f:
        for key in ('DITTO_URL','DITTO_USERNAME','DITTO_PASSWORD','DITTO_SUBJECT','EECE499_ML_PYTHON','EECE499_CORRECTED_SELECTION','EECE499_MODEL_PATH'):
            f.write(environment_line(key,os.environ.get(key,'http://localhost:8080' if key=='DITTO_URL' else '')))
    proof=OUTPUT/f'persistence-proof-{index:02}.json'
    code="from final_sync_campaign import *; "+('use_revised_200(); ' if REVISED else '')+"verify(); write(Path("+repr(str(proof))+"),dict(ppid=os.getppid(),invocationId=os.environ.get('INVOCATION_ID'),cgroup=Path('/proc/self/cgroup').read_text()))"
    subprocess.run(['systemd-run','--unit',UNIT+f'-proof-{index:02}','--wait','--property=Type=exec',
        '--property=WorkingDirectory='+str(ROOT),'--property=EnvironmentFile='+str(ENV),'/usr/bin/python3','-B','-c',code],check=True)
    p=load(proof);require(p['ppid']==1 and p['invocationId'] and '/system.slice/' in p['cgroup'],'System-manager persistence proof failed')
    subprocess.run(['systemd-run','--unit',launch_unit,'--property=Type=exec','--property=Restart=no','--property=KillMode=mixed',
        '--property=TimeoutStopSec=240s','--property=UMask=0022','--property=WorkingDirectory='+str(ROOT),
        '--property=EnvironmentFile='+str(ENV),'--property=StandardOutput=append:'+str(OUTPUT/'supervisor.log'),
        '--property=StandardError=append:'+str(OUTPUT/'supervisor.log'),
        '/usr/bin/systemd-inhibit','--what=sleep:idle','--mode=block','--why=EECE499 approved final campaign',
        '/usr/bin/python3','-u','-B',str(ROOT/'final_sync_campaign.py'),'--execute',*(['--revised-200'] if REVISED else [])],check=True)
    p=manager_properties(launch_unit);require(p['ActiveState']=='active' and int(p['MainPID'])>0,'Service startup failed')
    print(json.dumps(dict(status='LAUNCHED',unit=launch_unit,process=p,output=str(OUTPUT),progress=progress()),indent=2))

if __name__=='__main__':
    p=argparse.ArgumentParser();g=p.add_mutually_exclusive_group(required=True)
    for k in ('prepare','prepare-recovery','launch','execute','status','audit'):g.add_argument('--'+k,action='store_true')
    p.add_argument('--resume',action='store_true');p.add_argument('--revised-200',action='store_true');a=p.parse_args()
    if a.revised_200:use_revised_200()
    if a.prepare:prepare()
    elif a.prepare_recovery:
        from campaign_recovery import prepare as prepare_recovery
        prepare_recovery(ROOT,OUTPUT,build())
    elif a.launch:launch(a.resume)
    elif a.execute:raise SystemExit(execute())
    elif a.audit:bind();final_audit()
    else:print(json.dumps(progress(),indent=2))
