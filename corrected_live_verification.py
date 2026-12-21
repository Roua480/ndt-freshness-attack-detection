"""Only four fixed corrected integration checks; no campaign or collection access."""
import os
from pathlib import Path
ROOT=Path(__file__).resolve().parent
SELECTION=ROOT.parent/'corrected-frozen-detector-v1'
os.environ['EECE499_CORRECTED_SELECTION']=str(SELECTION/'selection.json')
os.environ['EECE499_MODEL_PATH']=str(SELECTION/'model.joblib')
from corrected_live_contract import MODEL_SHA
from controlled_live_w6 import run,load,write
from live_rf_w6 import contract,require

def execute():
    result=load(SELECTION/'heldout-results.json')
    require(result['status']=='PASS' and result['independent_prediction_and_event_replay']=='PASS' and
            result['model_sha256']==MODEL_SHA,'Successful frozen held-out evaluation required')
    output=ROOT.parent/'corrected-live-verification-v1';output.mkdir(exist_ok=False)
    write(output/'fixed-plan.json',dict(cases=['normal','slow','attack','impaired'],contract=contract(),
        purpose='Controlled integration only; not main synchronization experiments',
        slow='Approved corrected pilot slow-02: six connections, fifteen seconds',
        attack='Approved corrected pilot medium-02: six connections, fifteen seconds',
        baseline=dict(intervalSeconds=1,delaySeconds=0,loss=0),impaired=dict(delaySeconds=2,loss=.2)))
    for case in ('normal','slow','attack','impaired'):
        print('START',case,flush=True)
        require(run(case,output,corrected=True)==0,'Technical failure; preserve records and stop without retry')
        print('PASS',case,flush=True)
    write(output/'all-four-completed.json',dict(status='PASS',cases=['normal','slow','attack','impaired']))

if __name__=='__main__':execute()
