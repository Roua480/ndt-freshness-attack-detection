import json,time
from datetime import datetime
import interval_extension as old
from extension_recovery_contract import TARGET,REASON,TOOLING
old.bind();m,seal,rows=old.verify()
from prospective_batch import Ledger
from sync_campaign_main_audit import analyse_main_attempt
events=Ledger(old.OUTPUT/'execution-ledger').events
audits=[e for e in events if e['kind']=='trial_audited'];assert len(audits)==1
first=audits[0];p=old.OUTPUT/'main-attempts'/first['trialId']/first['attemptId']/'independent-trial-audit.json'
assert old.sha(p)==first['auditSha256'];assert analyse_main_attempt(p.parent,next(r for r in rows if r['trialId']==first['trialId']))==old.load(p)
failed=old.OUTPUT/'main-attempts'/TARGET/'a01';assert not (failed/'independent-trial-audit.json').exists()
try:analyse_main_attempt(failed,next(r for r in rows if r['trialId']==TARGET))
except ValueError as exc:assert str(exc)==REASON
else:raise AssertionError('Expected frozen interruption audit rejection')
i=old.load(failed/'run/integration-results.json');resources=[json.loads(x) for x in (failed/'resources.jsonl').read_text().splitlines()];gaps=[]
for a,b in zip(resources,resources[1:]):
    mono=(b['monotonicNs']-a['monotonicNs'])/1e9;wall=(datetime.fromisoformat(b['utc'])-datetime.fromisoformat(a['utc'])).total_seconds()
    if not (0<=mono<=30 and 0<=wall<=30 and abs(mono-wall)<=5):gaps.append(dict(beforeUTC=a['utc'],afterUTC=b['utc'],monotonicSeconds=mono,wallSeconds=wall,beforeMeasurement=b['monotonicNs']<i['measurementStartMonotonicNs']))
assert len(gaps)==2 and all(g['beforeMeasurement'] for g in gaps)
assert not any(e['kind']=='replacement_authorized' for e in events)
assert len([e for e in events if e['kind']=='trial_started'])==2
preserved={f.relative_to(old.OUTPUT).as_posix():old.sha(f) for f in (old.OUTPUT/'main-attempts').rglob('*') if f.is_file()}
old.write(old.OUTPUT/'recovery-amendment-01.json',dict(schema='extension-resource-audit-recovery-v1',experimentalSemanticsChanged=False,
    manifestSha256=old.sha(old.OUTPUT/'manifest.json'),ledgerSha256=old.sha(old.OUTPUT/'main-full-ledger.jsonl'),
    recoveryToolingSha256={n:old.sha(TOOLING/n) for n in ('interval_extension_recovery.py','extension_recovery_contract.py')},
    preservedEvidenceSha256=preserved,originalResultSha256=old.sha(failed/'trial-result.json'),replacementTrialId=TARGET,
    failedAttemptId='a01',replacementAttemptId='a02',reason=REASON,clockDiscontinuities=gaps,
    priorAuditsReplayed=1,sourceRevision=m['sourceRevision'],frozenUnixNs=time.time_ns(),
    acceptancePolicy='Unchanged: reject whole attempts with resource-clock discontinuities, including startup; missed detection is not a rejection criterion',
    authority='User: fix the problem; preserve original failed attempt, one authorized fresh replacement, no automatic retries'))
print('RECOVERY_SEALED; prior audit replay PASS; all existing attempt bytes hashed and preserved')
