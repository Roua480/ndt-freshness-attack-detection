"""Explicit opt-in binding to the frozen corrected detector; no model fitting."""
import hashlib,json
from pathlib import Path

SELECTION_SHA='dc132d7e59d3dedac76c441f71c1f8e54a68b17cb42c13c66c438d7a47417c97'
MODEL_SHA='fe387eada9bab853811b1c63619f3a9ec0c6680d2f6f613598b93989d373ffa8'

def read_contract(path,features,units):
    path=Path(path)
    if hashlib.sha256(path.read_bytes()).hexdigest()!=SELECTION_SHA:raise ValueError('Corrected selection checksum mismatch')
    r=json.loads(path.read_text())
    if not (r['features']==features and r['units']==units and r['nominal_window_s']==1 and
            r['classifier']=='LogisticRegression' and r['model_sha256']==MODEL_SHA and
            r['threshold']['attack_probability']==.5 and r['threshold']['tie']=='class 0'):
        raise ValueError('Corrected selection schema mismatch')
    return r

def load_selected(record,features,path):
    import joblib
    from sklearn.pipeline import Pipeline
    from sklearn.preprocessing import StandardScaler
    from sklearn.linear_model import LogisticRegression
    path=Path(path)
    if hashlib.sha256(path.read_bytes()).hexdigest()!=MODEL_SHA:raise ValueError('Corrected model checksum mismatch')
    b=joblib.load(path);m=b['model']
    if not (b['features']==features and b['window_s']==1 and isinstance(m,Pipeline) and
            isinstance(m[0],StandardScaler) and isinstance(m[-1],LogisticRegression) and
            list(m.feature_names_in_)==features and list(m.classes_)==[0,1] and
            m[-1].get_params()==record['parameters'] and b['fit_provenance']['fit_split']=='train'):
        raise ValueError('Corrected model/preprocessing mismatch')
    return m
