"""Frozen live RF contract and label-free, six-source-observation aggregation."""
import copy
import hashlib
import json
import math
import os
from pathlib import Path

MODEL_SHA='5581d323b33c6a5fe6bc10cc012496118a1d412c31037dee8a5b1a41d8b71d01'
SELECTION_SHA='ff008f74b7acae746f9da7dac06bdac9a15c029bb691843b317b4e3c808b0e1c'
FEATURES=['active_http_connections','incomplete_http_requests','max_incomplete_age_seconds',
          'accepted_connections_per_window','completed_requests_per_window']
UNITS=['connections','requests','seconds','count/actual window','count/actual window']
COUNTERS=dict(accepted_connections_per_window='accepted_connections_total',completed_requests_per_window='completed_requests_total')
SCHEMA='http-rf-w6-v1'
PARAMETERS=dict(n_estimators=200,max_depth=4,min_samples_leaf=2,class_weight='balanced',random_state=499)
WIDTH=6
CORRECTED=None
if os.environ.get('EECE499_CORRECTED_SELECTION'):
    from corrected_live_contract import read_contract,SELECTION_SHA,MODEL_SHA
    CORRECTED=read_contract(os.environ['EECE499_CORRECTED_SELECTION'],FEATURES,UNITS)
    WIDTH=CORRECTED['nominal_window_s'];SCHEMA='http-corrected-lr-w1-v1'


def require(ok,message):
    if not ok:raise ValueError(message)


def contract():
    return dict(modelSha256=MODEL_SHA,selectionSha256=SELECTION_SHA,schemaId=SCHEMA,
                nominalWindowSeconds=WIDTH,sourceObservationCount=WIDTH,featureNames=FEATURES,featureUnits=UNITS,
                threshold=0.5,thresholdTieClass=0,aggregation=f'{WIDTH} consecutive nominal-one-second source observations; actual durations retained')


def model_path():
    return Path(os.environ.get('EECE499_MODEL_PATH',CORRECTED['model_path'] if CORRECTED else Path(__file__).parent/'models/primary_rf_w6/model.joblib'))


def load_model():
    import joblib
    path=model_path()
    if CORRECTED:
        from corrected_live_contract import load_selected
        return load_selected(CORRECTED,FEATURES,path)
    require(hashlib.sha256(path.read_bytes()).hexdigest()==MODEL_SHA,'Selected RF W6 checksum mismatch')
    bundle=joblib.load(path);model=bundle['model']
    require(bundle['features']==FEATURES and bundle['window_seconds']==6,'RF feature/window schema mismatch')
    require(list(model.feature_names_in_)==FEATURES and list(model.classes_)==[0,1],'RF feature order/classes mismatch')
    require(all(model.get_params()[k]==v for k,v in PARAMETERS.items()),'RF parameters mismatch')
    return model


def validate_aggregate(s):
    require(s.get('initialized') is True and s.get('streamId')=='service_A','Not an initialized service aggregate')
    for key in ('schemaId','nominalWindowSeconds','sourceObservationCount','featureNames','featureUnits'):
        require(s.get(key)==contract()[key],'Aggregate contract mismatch: '+key)
    seq=s.get('sequenceId');ids=s.get('sourceSequenceIds')
    require(type(seq) is int and seq>=0 and ids==list(range(seq*WIDTH,seq*WIDTH+WIDTH)),'Invalid aggregate/constituent identities')
    require(s.get('aggregateId')==f"{s['runId']}:service_A:w{WIDTH}:{seq}",'Invalid aggregate identity')
    a,b=s['observationStartMonotonicNs'],s['observationEndMonotonicNs']
    require(type(a) is int and type(b) is int and a<b<=s['featureReadyMonotonicNs'],'Invalid aggregate timing')
    require(s['windowDurationNs']==b-a,'Aggregate duration mismatch')
    values=s['values'];require(set(values)==set(FEATURES),'Unexpected feature names')
    require(all(type(values[f]) in (int,float) and math.isfinite(values[f]) and values[f]>=0 for f in FEATURES),'Invalid aggregate feature')
    require(all(type(values[f]) is int for f in COUNTERS),'Aggregate counts must remain integer counts')


class ServiceAggregator:
    def __init__(self,run_id):
        self.run_id=run_id;self.pending=[];self.previous=None;self.next_source=0;self.next_aggregate=0;self.failed=False

    def offer(self,source):
        require(not self.failed,'Aggregation already invalidated')
        try:return self._offer(source)
        except Exception:
            self.failed=True;raise

    def _offer(self,s):
        require(s.get('runId')==self.run_id and s.get('streamId')=='service_A' and s.get('initialized') is True,'Aggregate source run/stream mismatch')
        require(type(s['sequenceId']) is int and s['sequenceId']==self.next_source,'Missing/duplicate source sequence')
        a,b=s['observationStartMonotonicNs'],s['observationEndMonotonicNs']
        require(type(a) is int and type(b) is int and a<b<=s['featureReadyMonotonicNs'],'Invalid source boundaries')
        require(s['windowDurationNs']==b-a and a<=s['counterReadStartMonotonicNs']<=s['counterReadEndMonotonicNs']==b,'Source read mismatch')
        require(s['sourceStatusStartMonotonicNs']<=s['sourceStatusEndMonotonicNs']<=b,'Source status mismatch')
        require(all(type(s['values'].get(f)) in (int,float) and math.isfinite(s['values'][f]) and s['values'][f]>=0 for f in FEATURES),'Invalid source values')
        if self.previous:
            require(a==self.previous['observationEndMonotonicNs'] and s['sourceStatusStartMonotonicNs']==self.previous['sourceStatusEndMonotonicNs'],'Noncontiguous source timestamps')
        for feature,counter in COUNTERS.items():
            before,after=s['cumulativeCountersStart'][counter],s['cumulativeCountersEnd'][counter]
            require(type(before) is int and type(after) is int and 0<=before<=after and s['values'][feature]==after-before,'Counter reset/delta mismatch')
            if self.previous:require(before==self.previous['cumulativeCountersEnd'][counter],'Counter boundary discontinuity')
        self.pending.append(copy.deepcopy(s));self.previous=copy.deepcopy(s);self.next_source+=1
        if len(self.pending)<WIDTH:return None
        first,last=self.pending[0],self.pending[-1];seq=self.next_aggregate
        values={f:last['values'][f] for f in FEATURES[:3]}
        for feature,counter in COUNTERS.items():
            values[feature]=sum(x['values'][feature] for x in self.pending)
            require(values[feature]==last['cumulativeCountersEnd'][counter]-first['cumulativeCountersStart'][counter],'Aggregate cumulative mismatch')
        out=dict(runId=self.run_id,streamId='service_A',sequenceId=seq,aggregateId=f'{self.run_id}:service_A:w{WIDTH}:{seq}',
            initialized=True,schemaId=SCHEMA,nominalWindowSeconds=WIDTH,sourceObservationCount=WIDTH,featureNames=FEATURES,featureUnits=UNITS,
            sourceSequenceIds=[x['sequenceId'] for x in self.pending],
            observationStartMonotonicNs=first['observationStartMonotonicNs'],observationEndMonotonicNs=last['observationEndMonotonicNs'],
            windowDurationNs=last['observationEndMonotonicNs']-first['observationStartMonotonicNs'],
            featureReadyMonotonicNs=max(x['featureReadyMonotonicNs'] for x in self.pending),
            sourceStatusStartMonotonicNs=first['sourceStatusStartMonotonicNs'],sourceStatusEndMonotonicNs=last['sourceStatusEndMonotonicNs'],
            cumulativeCountersStart=first['cumulativeCountersStart'],cumulativeCountersEnd=last['cumulativeCountersEnd'],
            values=values,modelInputValidated=True)
        validate_aggregate(out);self.pending=[];self.next_aggregate+=1
        return out

    def tail(self):
        return dict(kind='incomplete_aggregate_not_published',runId=self.run_id,streamId='service_A',
                    sourceSequenceIds=[s['sequenceId'] for s in self.pending],sourceObservationCount=len(self.pending))
