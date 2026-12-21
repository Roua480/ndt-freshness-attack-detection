"""Predeclared bounded workload correction; old manifests remain unchanged."""
import os
import pwd
import random
import subprocess
from collections import Counter
from collection_contract import require

CATEGORIES=('normal','slow','low','medium','high')
COUNTS=(2,6,10)
PILOT_SEED=817499
LIMITS=dict(minimumFreeDiskBytes=2*2**30,minimumAvailableMemoryBytes=256*2**20,
            sustainedLowMemorySeconds=15,sampleSeconds=1)


def git_as_owner(root,*args,text=True):
    env=dict(os.environ,GIT_TERMINAL_PROMPT='0');identity={}
    if os.geteuid()==0:
        owner=pwd.getpwuid(root.stat().st_uid)
        require(owner.pw_uid>0,'Expected researcher-owned checkout')
        env.update(HOME=owner.pw_dir,USER=owner.pw_name,LOGNAME=owner.pw_name)
        identity=dict(user=owner.pw_uid,group=owner.pw_gid,
                      extra_groups=os.getgrouplist(owner.pw_name,owner.pw_gid))
    result=subprocess.check_output(['git','-C',str(root),*args],text=text,timeout=30,env=env,**identity)
    return result.strip() if text else result


def manifest(purpose):
    require(purpose in ('pilot','prospective'),'Unknown purpose')
    pilot=purpose=='pilot';rows=[]
    onsets=(20,27,34,41,48,55,22,37,52,24,39,54)
    for c,category in enumerate(CATEGORIES):
        for r in range(1,4 if pilot else 13):
            mode='normal' if category=='normal' else 'legitimate-slow' if category=='slow' else 'attack'
            count=None if mode=='normal' else COUNTS[(r-1)%3] if category=='slow' else dict(low=2,medium=6,high=10)[category]
            # Long slow controls span all attack ages at each shared count.
            # Train controls also vary hold, without count/age disjointness.
            hold=None if mode=='normal' else 15 if pilot else (
                (10 if r<=3 else 15) if category=='slow' else (6,10,15)[(r-1)%3])
            rows.append(dict(trialId=f'revised-{"pilot" if pilot else "prospective"}-v2-{category}-{r:02}',
                category=category,mode=mode,connections=count,
                split='pilot' if pilot else 'train' if r<=6 else 'validation' if r<=9 else 'test',
                seed=(900000 if pilot else 800000)+1000*c+10*r,
                durationSeconds=120,onsetSeconds=(27,34,41)[r-1] if pilot else onsets[r-1],
                holdSeconds=hold,headerIntervalSeconds=2,attributionHorizonSeconds=60,sampleIntervalSeconds=1))
    if pilot:
        normal=rows[0];others=rows[1:];random.Random(PILOT_SEED).shuffle(others);rows=[normal]+others
    else:random.Random(818499).shuffle(rows)
    return dict(schema='eece499-collection-v2',purpose=purpose,
        status='predeclared-pilot-only' if pilot else 'proposal-collection-locked',
        trialOrderSeed=PILOT_SEED if pilot else 818499,
        intensityMeaning='configured connection load only; impact ranking is unproven',
        detectorEnabled=False,fullCollectionAuthorized=False,trials=rows)


def validate_manifest_v2(document):
    require(document==manifest(document.get('purpose')),'Revised manifest differs from predeclared design')
    rows=document['trials'];require(len({r['trialId'] for r in rows})==len(rows),'Duplicate trial')
    require(len({r['seed']+i for r in rows for i in range(4)})==4*len(rows),'Seed overlap')
    for split in {r['split'] for r in rows}:
        slow={r['connections'] for r in rows if r['split']==split and r['category']=='slow'}
        attack={r['connections'] for r in rows if r['split']==split and r['mode']=='attack'}
        require(slow==attack==set(COUNTS),'Connection count reveals class by construction')
    require(all(r['onsetSeconds']+60<120 and (r['connections'] is None or r['connections']<=10) for r in rows),'Bounds exceeded')
    return document


def validate_delivery_accounting(observations,delivery,reported):
    """Baseline scheduling skips are not losses; reject unexplained outcomes."""
    counts=Counter(r['status'] for r in delivery)
    allowed={'queued','accepted','cancelled_at_horizon','scheduling_superseded','unscheduled_at_horizon'}
    require(dict(counts)==reported and set(counts)<=allowed,'Unexpected delivery outcome')
    for stream in {r['streamId'] for r in observations}:
        source={r['sequenceId'] for r in observations if r['streamId']==stream}
        rows=[r for r in delivery if r['streamId']==stream]
        c=Counter(r['status'] for r in rows)
        require(all(r['sequenceId'] in source for r in rows),'Uncollected delivery identity')
        require(len(source)==c['queued']+c['scheduling_superseded']+c['unscheduled_at_horizon'],'Source scheduling accounting mismatch')
        queued={r['sequenceId'] for r in rows if r['status']=='queued'}
        terminal=[r['sequenceId'] for r in rows if r['status'] in ('accepted','cancelled_at_horizon')]
        require(len(queued)==c['queued'] and len(terminal)==len(set(terminal)) and set(terminal)==queued,'Queue terminal accounting mismatch')
        skipped=[r['sequenceId'] for r in rows if r['status'] in ('scheduling_superseded','unscheduled_at_horizon')]
        require(len(skipped)==len(set(skipped)) and not queued.intersection(skipped) and queued|set(skipped)==source,'Source scheduling partition mismatch')
