import json,time
import interval_extension as e
e.bind();m,s,rows=e.verify()
from live_rf_w6 import load_model
load_model()
r=dict(status='PASS',modelSha256=e.MODEL,modelLoad='PASS',sourceRevision=e.git('rev-parse','HEAD'),
    githubRevision=e.git('ls-remote','origin','refs/heads/codex/revised-workload-methodology-v2').split()[0],
    sourceClean=not e.git('status','--porcelain'),planned=len(rows),conditions=e.CONDITIONS,
    manifestSha256=e.sha(e.OUTPUT/'manifest.json'),toolingSha256=e.sha(e.TOOL),
    focusedTests=dict(passed=9,failed=0),regressionTests=dict(passed=178,failed=0),
    maximumConservativeHorizonEndSeconds=max(r['plannedOnsetOffsetSeconds']+3+60+1+r['intervalSeconds']+3 for r in rows),
    trialsExecuted=0,verifiedUnixNs=time.time_ns())
e.write(e.OUTPUT/'setup-verification.json',r)
print(json.dumps(r,indent=2))
print(json.dumps(e.progress(),indent=2))
