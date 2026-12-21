"""Exact approved V2 collection: existing batch engine, immutable authorization."""
import argparse
from collections import Counter
from datetime import datetime,timezone
import hashlib,json,os,signal,subprocess,sys,time,shutil,statistics
from pathlib import Path
from collection_contract import require,digest
from revised_workload_contract import manifest,validate_manifest_v2,LIMITS,git_as_owner

ROOT=Path(__file__).resolve().parent
APPROVED=ROOT.parent/'revised-workload-methodology-v2/prospective-manifest.json'
APPROVED_SHA='d5616c22a609794d121971459eb454868d19ff78e39521466742cf736a5d7113'
OUTPUT=ROOT.parent/'prospective-v2-raw'
UNIT='eece499-corrected-collection-v2'
ENV_FILE=Path('/run/eece499-corrected-collection-v2.env')
WINDOWS=[1,3,6,8,10,15,20,25]


def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def load(p):return json.loads(p.read_text())
def write(p,data):
    with p.open('x') as f:json.dump(data,f,indent=2,allow_nan=False);f.write('\n');f.flush();os.fsync(f.fileno())
    p.chmod(0o444)


def validate_authorization(document,contract):
    validate_manifest_v2(document)
    require(document['purpose']=='prospective' and document==manifest('prospective'),'Only the approved 60-trial proposal')
    require(contract['schema']=='eece499-corrected-authorization-v2' and contract['fullCollectionAuthorized'] is True,'Missing explicit V2 authorization')
    require(contract['manifestSha256']==APPROVED_SHA and contract['manifestCanonicalSha256']==digest(document),'Approved manifest hash mismatch')
    require(contract['detectorEnabled'] is False and contract['resourceStops']==LIMITS,'Detector/resource contract changed')
    require(contract['categoryCounts']==dict.fromkeys(('normal','slow','low','medium','high'),12)
        and contract['splitCounts']==dict(train=30,validation=15,test=15),'Category/split contract changed')
    require(contract['candidatesSeconds']==WINDOWS and contract['outputName']=='prospective-v2-raw','Unexpected output/window contract')
    require(contract['order']==[r['trialId'] for r in document['trials']],'Frozen manifest order changed')
    return contract


def inputs():
    require(OUTPUT.is_dir() and not OUTPUT.is_symlink(),'Prepared isolated V2 directory required')
    document=load(OUTPUT/'approved-manifest.json');auth=load(OUTPUT/'authorization.json')
    require(sha(APPROVED)==sha(OUTPUT/'approved-manifest.json')==APPROVED_SHA,'Immutable approved manifest bytes changed')
    require(sha(OUTPUT/'authorization.json')==load(OUTPUT/'authorization-seal.json')['authorizationSha256'],'Authorization changed')
    validate_authorization(document,auth)
    return document,APPROVED_SHA,auth,dict(schema='approved-v2-order',manifestSha256=APPROVED_SHA,trialIds=auth['order'])


def verify_context():
    from prospective_batch import source_revision
    data=inputs();source_revision(ROOT,data[2]['sourceRevision'])
    return data


def prepare():
    require(not OUTPUT.exists() and sha(APPROVED)==APPROVED_SHA,'Fresh V2 output and exact approved manifest required')
    revision=git_as_owner(ROOT,'rev-parse','HEAD')
    require(not git_as_owner(ROOT,'status','--porcelain'),'Commit validated source first')
    document=load(APPROVED);validate_manifest_v2(document)
    OUTPUT.mkdir(mode=0o755)
    with (OUTPUT/'approved-manifest.json').open('xb') as f:f.write(APPROVED.read_bytes());f.flush();os.fsync(f.fileno())
    (OUTPUT/'approved-manifest.json').chmod(0o444)
    auth=dict(schema='eece499-corrected-authorization-v2',fullCollectionAuthorized=True,
        authority='Explicit user authorization after revised workload scientific review',
        approvedUnixNs=time.time_ns(),manifestSha256=APPROVED_SHA,manifestCanonicalSha256=digest(document),
        sourceRevision=revision,outputName='prospective-v2-raw',detectorEnabled=False,
        categoryCounts=dict.fromkeys(('normal','slow','low','medium','high'),12),
        splitCounts=dict(train=30,validation=15,test=15),resourceStops=LIMITS,candidatesSeconds=WINDOWS,
        order=[r['trialId'] for r in document['trials']],
        heldoutPolicy='Integrity auditing only; root-owned 0700 raw test trial directories; no model development',
        intensityMeaning='Configured attack loads; service disruption is not required',
        immutableProposalPreserved=True)
    validate_authorization(document,auth);write(OUTPUT/'authorization.json',auth)
    write(OUTPUT/'authorization-seal.json',dict(authorizationSha256=sha(OUTPUT/'authorization.json'),manifestSha256=APPROVED_SHA))
    verify_context()
    print('AUTHORIZED:',OUTPUT,'60 trials; 30/15/15; detector disabled')


def status():
    from prospective_batch import Ledger,completed
    events=Ledger(OUTPUT/'ledger').events if (OUTPUT/'ledger').exists() else []
    done=completed(type('Events',(),dict(events=events))())
    starts=[e for e in events if e['kind']=='attempt_started']
    finishes={(e['trialId'],e['attemptId']) for e in events if e['kind']=='attempt_finished'}
    failures=[e for e in events if e['kind']=='attempt_finished' and not e['valid'] and e['trialId'] not in done]
    seconds=statistics.mean(e['elapsedSeconds'] for e in done.values()) if done else 138.3207610954
    return dict(planned=60,attempted=len(starts),valid=len(done),failed=len(failures),
        current=[dict(trialId=e['trialId'],attemptId=e['attemptId']) for e in starts if (e['trialId'],e['attemptId']) not in finishes],
        failures=[dict(trialId=e['trialId'],reason=e['error']) for e in failures],
        estimatedRemainingHours=(60-len(done))*seconds/3600,
        estimatedCompletionUTC=datetime.fromtimestamp(time.time()+(60-len(done))*seconds,timezone.utc).isoformat(),
        finalAudit=str(OUTPUT/'final-integrity-audit.json'),detectorEnabled=False)


def run(retry_trial=None,retry_reason=None):
    from prospective_batch import run_batch
    require(os.geteuid()==0 and os.environ.get('INVOCATION_ID'),'Run only in the supervised system service')
    data=verify_context();inhibitor=None
    for sig in (signal.SIGTERM,signal.SIGHUP):
        signal.signal(sig,lambda *_: (_ for _ in ()).throw(KeyboardInterrupt()))
    try:
        inhibitor=subprocess.Popen(['systemd-inhibit','--what=sleep:idle','--mode=block',
            '--why=Approved EECE499 corrected collection','/bin/sleep','infinity'])
        time.sleep(.3);require(inhibitor.poll() is None,'Guest sleep inhibitor failed')
        rc=run_batch(ROOT,OUTPUT,data[2]['sourceRevision'],retry_trial,retry_reason,prepared_inputs=data)
        if rc==0:independent_final_audit()
        print('COLLECTION_EXIT',rc,json.dumps(status()),flush=True)
        return 0 if rc==2 else rc
    finally:
        if inhibitor is not None and inhibitor.poll() is None:
            inhibitor.terminate()
            try:inhibitor.wait(5)
            except subprocess.TimeoutExpired:inhibitor.kill();inhibitor.wait()
        ENV_FILE.unlink(missing_ok=True)


def independent_final_audit():
    from prospective_batch import audit_dataset
    report=audit_dataset(OUTPUT)  # Independently rereads raw records/counters/labels and evidence hashes.
    parsed=Counter()
    for p in (OUTPUT/'prospective').rglob('*'):
        if not p.is_file():continue
        if p.suffix=='.json':json.loads(p.read_bytes());parsed['jsonFiles']+=1
        elif p.suffix=='.jsonl':
            data=p.read_bytes();require(not data or data.endswith(b'\n'),'Truncated JSONL: '+str(p))
            parsed['jsonlRecords']+=sum(1 for line in data.splitlines() if line.strip() and json.loads(line) is not None)
    require(report['validTrials']==60 and report['complete'],'Independent audit incomplete')
    write(OUTPUT/'final-integrity-audit.json',dict(status='PASS',**report,structuralParsing=dict(parsed),
        noClassifierEvaluation=True,noWindowReconstruction=True))


def launch(resume=False,retry_trial=None,retry_reason=None):
    from prospective_batch import preflight
    from sync_campaign_main import environment_line
    require(os.geteuid()==0,'Guest sudo/secure terminal environment required')
    data=verify_context();revision=data[2]['sourceRevision']
    require(git_as_owner(ROOT,'ls-remote','origin','refs/heads/codex/revised-workload-methodology-v2').split()[0]==revision,'GitHub/Ubuntu mismatch')
    before=preflight(OUTPUT,data[2])
    require(not (OUTPUT/'STOP_AFTER_TRIAL').exists(),'Remove only the stop flag before a reviewed resume')
    require(not (OUTPUT/'final-integrity-audit.json').exists(),'Collection already complete')
    require(resume or not (OUTPUT/'ledger').exists(),'Existing session requires --resume; completed trials will not repeat')
    require(not ENV_FILE.exists(),'Stale protected credential file requires review')
    require(shutil.disk_usage(OUTPUT).free>2*2**30+60*10*2**20,'Insufficient projected output space')
    index=len(list(OUTPUT.glob('launch-*.json')))+1
    write(OUTPUT/f'launch-{index:02}.json',dict(preflight=before,sourceRevision=revision,resume=resume,
        retryTrial=retry_trial,retryReason=retry_reason,credentialsLogged=False))
    fd=os.open(ENV_FILE,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
    with os.fdopen(fd,'w') as f:
        for k in ('DITTO_URL','DITTO_USERNAME','DITTO_PASSWORD','DITTO_SUBJECT'):
            value=os.environ.get(k,'http://localhost:8080' if k=='DITTO_URL' else '')
            f.write(environment_line(k,value))
        f.write('EECE499_DETECTOR="0"\n')
    # Proof uses the SAME root service environment and startup verification.
    proof=OUTPUT/f'persistence-proof-{index:02}.json'
    code="from corrected_collection import *; verify_context(); write(Path("+repr(str(proof))+"),dict(status='PASS',ppid=os.getppid(),invocationId=os.environ.get('INVOCATION_ID'),cgroup=Path('/proc/self/cgroup').read_text()))"
    subprocess.run(['systemd-run','--unit',UNIT+f'-proof-{index:02}','--wait','--property=Type=exec',
        '--property=WorkingDirectory='+str(ROOT),'--property=EnvironmentFile='+str(ENV_FILE),
        '/usr/bin/python3','-B','-c',code],check=True)
    p=load(proof);require(p['ppid']==1 and p['invocationId'] and '/system.slice/' in p['cgroup'],'Persistence proof failed')
    unit=UNIT if index==1 else UNIT+f'-resume-{index:02}'
    command=['/usr/bin/python3','-u','-B',str(ROOT/'corrected_collection.py'),'--run']
    if retry_trial:command+=['--retry-trial',retry_trial,'--retry-reason',retry_reason or '']
    subprocess.run(['systemd-run','--unit',unit,'--property=Type=exec','--property=Restart=no',
        '--property=KillMode=mixed','--property=TimeoutStopSec=90s','--property=UMask=0022',
        '--property=WorkingDirectory='+str(ROOT),'--property=EnvironmentFile='+str(ENV_FILE),
        '--property=StandardOutput=append:'+str(OUTPUT/'collection.log'),
        '--property=StandardError=append:'+str(OUTPUT/'collection.log'),*command],check=True)
    state=subprocess.check_output(['systemctl','show',unit,'-p','ActiveState','-p','MainPID'],text=True)
    require('ActiveState=active' in state and 'MainPID=0\n' not in state,'Service failed; inspect preserved logs')
    print(json.dumps(dict(status='LAUNCHED',unit=unit,output=str(OUTPUT),process=state,
        expectedHours=2.31,reservedHours=2.77,finalAudit=str(OUTPUT/'final-integrity-audit.json')),indent=2))


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    g=p.add_mutually_exclusive_group(required=True)
    for flag in ('prepare','launch','run','status','audit'):g.add_argument('--'+flag,action='store_true')
    p.add_argument('--resume',action='store_true');p.add_argument('--retry-trial');p.add_argument('--retry-reason')
    a=p.parse_args()
    if a.prepare:prepare()
    elif a.launch:launch(a.resume,a.retry_trial,a.retry_reason)
    elif a.run:raise SystemExit(run(a.retry_trial,a.retry_reason))
    elif a.audit:independent_final_audit()
    else:print(json.dumps(status(),indent=2))
