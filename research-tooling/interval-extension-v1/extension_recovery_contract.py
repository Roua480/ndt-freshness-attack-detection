"""Narrow recovery for a frozen resource-clock audit rejection. No experimental changes."""
import hashlib,json
from pathlib import Path
ROOT=Path('/home/roua-hc/EECE499/eece499-rf-comparison')
OUTPUT=ROOT.parent/'sync-interval-extension-v1'
TOOLING=ROOT.parent/'interval-extension-tooling-v1'
TARGET='synclr-interval-ext-v1-I10-low-r01'
TARGETS=(TARGET,)
REASON='Execution interruption or wall/monotonic clock jump; stop and preserve evidence'
def require(ok,message):
    if not ok:raise ValueError(message)
def load(p):return json.loads(p.read_text())
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def verify_amendment():
    a=load(OUTPUT/'recovery-amendment-01.json')
    require(a['experimentalSemanticsChanged'] is False,'Experimental changes forbidden')
    require(sha(OUTPUT/'manifest.json')==a['manifestSha256'] and sha(OUTPUT/'main-full-ledger.jsonl')==a['ledgerSha256'],'Frozen design changed')
    require(all(sha(TOOLING/n)==h for n,h in a['recoveryToolingSha256'].items()),'Recovery tooling changed')
    require(all(sha(OUTPUT/n)==h for n,h in a['preservedEvidenceSha256'].items()),'Preserved attempt evidence changed')
    return a
def recovery_state(events,rows):
    """Project only authorized failed attempts out of the resumable state, never the ledger."""
    from sync_campaign_main import state
    events=[dict(e) for e in events]
    failures=[e for e in events if e['kind']=='trial_audit_failed']
    for failure in failures:
        require(failure['trialId']==TARGET and failure['attemptId']=='a01' and failure['reason']==REASON,'Unexpected audit failure')
        matches=[e for e in events if e['kind']=='trial_finished' and e['trialId']==TARGET and e['attemptId']=='a01']
        require(len(matches)==1 and matches[0]['resultSha256']==failure['originalResultSha256'],'Original result identity changed')
        require(not any(e['kind']=='trial_audited' and e['trialId']==TARGET and e['attemptId']=='a01' for e in events),'Audited trial cannot be invalidated')
        matches[0]['valid']=False  # Projection only; original ledger and result remain untouched.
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

def authorize(output,ledger,manifest):
    require(output==OUTPUT,'Wrong campaign')
    a=verify_amendment();h=sha(OUTPUT/'recovery-amendment-01.json')
    prior=[e for e in ledger.events if e['kind']=='replacement_authorized']
    if prior:
        require(len(prior)==1 and prior[0]['amendmentSha256']==h,'Unexpected replacement authorization');return
    require(not any(e['kind']=='trial_audit_failed' for e in ledger.events),'Partial authorization requires review')
    failed=OUTPUT/'main-attempts'/TARGET/'a01'/'trial-result.json'
    require(sha(failed)==a['originalResultSha256'],'Original result changed')
    ledger.append('trial_audit_failed',trialId=TARGET,attemptId='a01',reason=REASON,originalResultSha256=sha(failed),amendmentSha256=h)
    ledger.append('replacement_authorized',trialId=TARGET,failedAttemptId='a01',replacementAttemptId='a02',failedResultSha256=sha(failed),amendmentSha256=h,
        reason=REASON,authority='User instructed fix and resume; original whole-attempt interruption rule retained')
    s=recovery_state(ledger.events,manifest['trials'])
    require(not s['invalid'] and not s['incomplete'] and len(s['valid'])==1,'Unexpected recovery state')
