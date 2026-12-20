"""Copy the exact selected model to a new live path; never overwrite/retrain."""
import argparse
import hashlib
import json
import os
from pathlib import Path
from live_rf_w6 import MODEL_SHA,SELECTION_SHA,FEATURES,UNITS,PARAMETERS,require


def install(selection):
    require(hashlib.sha256((selection/'selection.json').read_bytes()).hexdigest()==SELECTION_SHA,'Selection checksum mismatch')
    record=json.loads((selection/'selection.json').read_text())
    require(record['model_sha256']==MODEL_SHA,'Unexpected selected model')
    require(record['features']==FEATURES and record['feature_units']==UNITS and record['parameters']==PARAMETERS
            and record['nominal_window_s']==6,'Selected schema, units or parameters mismatch')
    source=Path(record['model_path']);data=source.read_bytes();require(hashlib.sha256(data).hexdigest()==MODEL_SHA,'Selected artifact mismatch')
    dest=Path(__file__).parent/'models/primary_rf_w6/model.joblib';dest.parent.mkdir(exist_ok=True)
    if dest.exists():require(hashlib.sha256(dest.read_bytes()).hexdigest()==MODEL_SHA,'Existing live artifact differs; refusing overwrite')
    else:
        with dest.open('xb') as f:f.write(data);f.flush();os.fsync(f.fileno())
        dest.chmod(0o444)
    print(json.dumps(dict(path=str(dest),modelSha256=MODEL_SHA,selectionSha256=SELECTION_SHA,historical_model_unchanged=True)))


if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--selection-directory',type=Path,required=True)
    install(p.parse_args().selection_directory)
