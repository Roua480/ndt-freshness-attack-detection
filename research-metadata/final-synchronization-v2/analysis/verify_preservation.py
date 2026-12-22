import sys,json,time
from pathlib import Path
r=Path('/home/roua-hc/EECE499/eece499-rf-comparison');sys.path.insert(0,str(r))
import final_sync_campaign as c
c.use_revised_200();c.bind();m,seal,rows=c.verify()
o=r.parent/'final-synchronization-analysis-v2';ref=c.load(c.OUTPUT/'campaign-audit-04.json')
for name,h in ref['inputSha256'].items():assert c.sha(c.OUTPUT/name)==h,name
failed=c.load(o/'historical-invalid-attempts.json');count=0
for attempt in failed:
    for name,h in attempt['preserved_file_sha256'].items():assert c.sha(c.OUTPUT/name)==h,name;count+=1
revision=c.git('rev-parse','HEAD');remote=c.git('ls-remote','origin','refs/heads/codex/revised-workload-methodology-v2').split()[0]
assert revision==remote and not c.git('status','--porcelain')
from live_rf_w6 import load_model,contract
model=load_model()
import sklearn,numpy,pandas,scipy,joblib
c.write(o/'original-evidence-final-verification.json',dict(status='PASS',originalEvidenceUnchanged=True,
    validEvidenceFilesRehashed=len(ref['inputSha256']),preservedFailedEvidenceFilesRehashed=count,
    manifestSha256=c.sha(c.OUTPUT/'manifest.json'),designSealSha256=c.sha(c.OUTPUT/'design-seal.json'),modelSha256=c.MODEL,
    githubUbuntuMatch=True,executionRevision=revision,executionWorkingTreeClean=True,verifiedUnixNs=time.time_ns(),
    python=sys.version,versions=dict(sklearn=sklearn.__version__,numpy=numpy.__version__,pandas=pandas.__version__,scipy=scipy.__version__,joblib=joblib.__version__)))
c.write(o/'frozen-model-contract.json',dict(contract=contract(),classifier=type(model[-1]).__name__,parameters=model[-1].get_params(),
    scaler=type(model[0]).__name__,scalerParameters=model[0].get_params(),actualModelFeatureOrder=list(model.feature_names_in_),noModelFittingPerformed=True))
print('FINAL PRESERVATION PASS:',len(ref['inputSha256']),'accepted evidence files;',count,'historical failed-attempt files; GitHub/Ubuntu',revision)