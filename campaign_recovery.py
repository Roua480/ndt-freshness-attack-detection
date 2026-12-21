"""One explicitly authorized technical replacement; immutable design and evidence preserved."""
import json,os
from pathlib import Path
TARGET='synclr-final-v2-D5-slow-r01'
TARGETS=(TARGET,'synclr-final-v2-L10-low-r01','synclr-final-v2-L30-high-r03')
ALLOWED_CHANGES={'final_sync_campaign.py','campaign_recovery.py','tests/test_campaign_recovery.py'}

def require(ok,message):
    if not ok:raise ValueError(message)
def load(p):return json.loads(p.read_text())
def sha(p):
    import hashlib
    return hashlib.sha256(p.read_bytes()).hexdigest()
def git(root,*args):
    from revised_workload_contract import git_as_owner
    return git_as_owner(root,*args)

def recovery_state(events,rows):
    """Project only authorized failed attempts out of the resumable state, never the ledger."""
    from sync_campaign_main import state
    ignored=set();replacements={}
    for index,e in enumerate(events):
        if e['kind']!='replacement_authorized':continue
        tid=e['trialId'];old=e['failedAttemptId'];new=e['replacementAttemptId']
        require(tid in TARGETS and old=='a01' and new=='a02' and tid not in replacements,'Unsupported/duplicate replacement authorization')
        earlier=events[:index]
        starts=[x for x in earlier if x['kind']=='trial_started' and x['trialId']==tid]
        finishes=[x for x in earlier if x['kind']=='trial_finished' and x['trialId']==tid]
        require(len(starts)==len(finishes)==1 and starts[0]['attemptId']==old and finishes[0]['attemptId']==old and
                finishes[0]['valid'] is False and finishes[0]['resultSha256']==e['failedResultSha256'],'Replacement must reference exactly one failed original')
        require(not any(x['kind']=='trial_audited' and x['trialId']==tid for x in earlier),'Never replace an audited valid trial')
        ignored.add((tid,old));replacements[tid]=new
    projected=[];unresolved=False
    for e in events:
        if e['kind'] in ('trial_started','trial_finished','trial_audited'):
            key=(e['trialId'],e['attemptId'])
            if key in ignored:continue
            if e['trialId'] in replacements:require(e['attemptId']==replacements[e['trialId']],'Unapproved replacement attempt')
            if e['kind']=='trial_started':require(not unresolved,'Cannot advance past an unresolved technical failure')
            if e['kind']=='trial_finished' and not e['valid']:unresolved=True
        projected.append(e)
    s=state(projected,rows)
    s.update(replacements=replacements,totalAttempts=sum(e['kind']=='trial_started' for e in events),
             attemptedTrials=len({e['trialId'] for e in events if e['kind']=='trial_started'}),
             historicalInvalidAttempts=sum(e['kind']=='trial_finished' and not e['valid'] for e in events))
    return s

def verify_revision(root,output,manifest):
    revision=git(root,'rev-parse','HEAD');require(not git(root,'status','--porcelain'),'Execution checkout is dirty')
    if revision==manifest['sourceRevision']:
        require(all(sha(root/n)==h for n,h in manifest['sourceSha256'].items()),'Original execution source changed');return
    candidates=[p for p in output.glob('recovery-amendment-*.json') if load(p)['executionRevision']==revision]
    require(len(candidates)==1,'Exactly one sealed amendment for current source required')
    p=candidates[0];a=load(p)
    require(not p.stat().st_mode&0o222,'Recovery amendment must be read-only')
    require(a['executionRevision']==revision and a['originalRevision']==manifest['sourceRevision'],'Unreviewed execution revision')
    require(a['manifestSha256']==sha(output/'manifest.json') and a['ledgerSha256']==sha(output/'main-full-ledger.jsonl'),'Frozen design changed')
    require(a['compatibilitySha256']==sha(output/a.get('compatibilityFile','recovery-compatibility-a01.json')),'Prior compatibility evidence changed')
    require(all(sha(root/n)==h for n,h in a['executionSourceSha256'].items()),'Amended source changed')
    require(all(sha(root/n)==h for n,h in manifest['sourceSha256'].items() if n!='final_sync_campaign.py'),'Experimental pipeline changed')
    require(a['replacementTrialId'] in TARGETS,'Unsupported target')
    require(a['failedResultSha256']==sha(output/'main-attempts'/a['replacementTrialId']/'a01'/'trial-result.json'),'Failed evidence changed')
    require(a['experimentalSemanticsChanged'] is False,'Unsupported recovery')

def prepare(root,output,expected_rows):
    m=load(output/'manifest.json');seal=load(output/'design-seal.json')
    require(m['trials']==expected_rows and sha(output/'manifest.json')==seal['manifestSha256'] and
        sha(output/'main-full-ledger.jsonl')==seal['ledgerSha256'],'Design must remain unchanged')
    require(not git(root,'status','--porcelain'),'Commit recovery tooling first')
    revision=git(root,'rev-parse','HEAD');git(root,'merge-base','--is-ancestor',m['sourceRevision'],revision)
    require(git(root,'ls-remote','origin','refs/heads/codex/revised-workload-methodology-v2').split()[0]==revision,'GitHub/Ubuntu mismatch')
    changed=set(git(root,'diff','--name-only',m['sourceRevision'],revision).splitlines())
    require(changed<=ALLOWED_CHANGES,'Changes exceed recovery-only scope')
    require(all(sha(root/n)==h for n,h in m['sourceSha256'].items() if n!='final_sync_campaign.py'),'Experimental implementation changed')
    index=len(list(output.glob('recovery-amendment-*.json')))+1
    require(index in (1,2,3),'No further replacements authorized')
    target=TARGETS[index-1];expected=(9,42,128)[index-1];compatfile='recovery-compatibility-a03-verified.json' if index==3 else f'recovery-compatibility-a{index:02}.json'
    compat=load(output/compatfile)
    require(compat['status']=='PASS' and compat['validTrialsReplayed']==expected and not compat['experimentalSemanticsChanged'],'Prior audits must pass')
    for e in compat['checks']:
        require(sha(output/'main-attempts'/e['trialId']/e['attemptId']/'independent-trial-audit.json')==e['auditSha256'],'Prior trial audit changed')
    from prospective_batch import Ledger
    events=Ledger(output/'execution-ledger').events;s=recovery_state(events,m['trials'])
    require(s['invalid']==[target] and not s['incomplete'] and len(s['valid'])==expected,'Unexpected campaign state')
    failed=output/'main-attempts'/target/'a01'/'trial-result.json'
    require(load(failed)['error']==('ValueError: Integration stopped before timing/source initialization' if index==3 else 'ValueError: Integration process returned failure'),'Unexpected failure')
    sources=set(m['sourceSha256'])|{'campaign_recovery.py'}
    from sync_campaign_pilot import write_new
    write_new(output/f'recovery-amendment-{index:02}.json',dict(schema='approved-technical-replacement-v1',
        originalRevision=m['sourceRevision'],executionRevision=revision,executionSourceSha256={n:sha(root/n) for n in sorted(sources)},
        manifestSha256=sha(output/'manifest.json'),ledgerSha256=sha(output/'main-full-ledger.jsonl'),
        compatibilityFile=compatfile,compatibilitySha256=sha(output/compatfile),failedResultSha256=sha(failed),
        replacementTrialId=target,failedAttemptId='a01',replacementAttemptId='a02',experimentalSemanticsChanged=False,
        authority='Explicit user authorization to transparently replace the technical failure and resume',
        reason='Technical timeout; second failure coincided with 28.5-second monitoring gap and reported screen-off. User confirms screen/sleep prevention applied. Preserve a01 invalid; unchanged timeout/validation policy' if index==2 else 'Startup Thing-creation PUT timeout before measurement; preserve a01 invalid; unchanged request timeout and experiment' if index==3 else 'Actual Ditto GET timeouts; preserve a01 invalid'),True)
    verify_revision(root,output,m);print('RECOVERY SEALED',revision,flush=True)

def authorize(output,ledger,manifest):
    for p in sorted(output.glob('recovery-amendment-*.json')):
        a=load(p);h=sha(p);target=a['replacementTrialId']
        previous=[e for e in ledger.events if e['kind']=='replacement_authorized' and e['trialId']==target]
        if previous:
            require(len(previous)==1 and previous[0]['amendmentSha256']==h,'Replacement authorization changed');continue
        ledger.append('execution_amendment_applied',amendmentSha256=h,executionRevision=a['executionRevision'],manifestSha256=a['manifestSha256'])
        ledger.append('replacement_authorized',trialId=target,failedAttemptId='a01',replacementAttemptId='a02',
            failedResultSha256=a['failedResultSha256'],amendmentSha256=h,reason=a['reason'],authority=a['authority'])
