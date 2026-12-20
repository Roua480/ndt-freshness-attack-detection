"""Predetermined OFAT design; pure planning, no model fitting or network execution."""
import copy
import hashlib
import json
import math
import random
from live_rf_w6 import contract,require

CONDITIONS=[dict(conditionId='B0',intervalSeconds=6,delaySeconds=0,loss=0),
    *[dict(conditionId=f'I{t}',intervalSeconds=t,delaySeconds=0,loss=0) for t in (12,18,24)],
    *[dict(conditionId=f'D{d}',intervalSeconds=6,delaySeconds=d,loss=0) for d in (1,2,5)],
    *[dict(conditionId=f'L{int(x*100)}',intervalSeconds=6,delaySeconds=0,loss=x) for x in (.1,.2,.3)]]
WORKLOADS=dict(normal=dict(mode='normal',connections=None,holdSeconds=None),
    slow=dict(mode='legitimate-slow',connections=4,holdSeconds=15),
    low=dict(mode='attack',connections=2,holdSeconds=15),
    medium=dict(mode='attack',connections=6,holdSeconds=15),
    high=dict(mode='attack',connections=10,holdSeconds=15))
PHASES=(.125,.625,.375,.875)  # fallback uses the first two opposite phases
ORDER_SEED=4992606
PILOT_ORDER_SEED=4992607
POLICY=dict(schema='eece499-sync-campaign-v1',modelContract=contract(),
    conditions=CONDITIONS,workloads=WORKLOADS,measuredDurationSeconds=180,
    sourceIntervalSeconds=1,observerIntervalSeconds=1,horizonSeconds=60,
    headerIntervalSeconds=2,warmupMinimumSeconds=48,phaseFractions=list(PHASES),
    phaseRule='A + ceil(48/T)*T + phaseFraction*T; A is integration measurement/scheduler origin, not topology or source origin',
    actualPhaseRule='((actual first emission - A) mod T)/T; record previous/next real service selections separately',
    onsetPlanningAllowanceSeconds=3,publicationPlanningAllowanceSeconds=3,
    latePhase='Record actual phase and deviations; do not exclude an otherwise valid missed event or retime the attack',
    durationRule='15 s common approved main workload; prospective 6/10/15 s diversity remains dataset evidence, not another campaign sweep',
    seedRule='62000 + 100*categoryIndex(normal,slow,low,medium,high) + 10*repetition; four per-stream offsets remain disjoint across repetitions; matched across conditions',
    orderRule='Seeded shuffle within repetition blocks, ORDER_SEED + repetition; fallback keeps full relative order for r1/r2',
    fullRepetitions=4,fallbackRepetitions=2,mainExecutionAuthorized=False,
    pilotStatistics='Six fixed technical trials, separate IDs; excluded from all final campaign statistics',
    resourceStops=dict(minimumFreeDiskBytes=2*2**30,minimumAvailableMemoryBytes=256*2**20,
                       sustainedLowMemorySeconds=15,sampleSeconds=1),
    retryRule='Stop on unexpected technical failure; preserve immutable events; explicit new attempt only, never silently retry',
    planRecommendationRule='Use runtime only: full if 200*pilot mean wall time*1.20 fits a reserved 14 h window; otherwise assess 100-trial fallback. Never select by detector outcomes.')


def digest(v):return hashlib.sha256(json.dumps(v,sort_keys=True,separators=(',',':'),allow_nan=False).encode()).hexdigest()


def onset_offset(interval,phase):
    require(interval in (6,12,18,24) and phase in PHASES,'Unplanned interval/phase')
    return math.ceil(48/interval)*interval+phase*interval


def planned_duration_requirement(row):
    # Conservative audit/drain margin does not extend the event detection deadline.
    value=row['plannedOnsetOffsetSeconds']+3+60+6+row['intervalSeconds']+row['delaySeconds']+3
    return math.ceil(value/6)*6


def build():
    full=[]
    for repetition in range(1,5):
        block=[]
        for c in CONDITIONS:
            for index,(category,w) in enumerate(WORKLOADS.items()):
                row=dict(trialId=f'syncmain-v1-{c["conditionId"]}-{category}-r{repetition:02}',purpose='main-planned-only',
                    category=category,repetition=repetition,phaseFraction=PHASES[repetition-1],seed=62000+100*index+10*repetition,
                    measuredDurationSeconds=180,sourceIntervalSeconds=1,observerIntervalSeconds=1,horizonSeconds=60,
                    headerIntervalSeconds=2,**c,**w)
                row['plannedOnsetOffsetSeconds']=onset_offset(row['intervalSeconds'],row['phaseFraction'])
                block.append(row)
        random.Random(ORDER_SEED+repetition).shuffle(block);full.extend(block)
    for i,r in enumerate(full,1):r['fullOrder']=i
    fallback=[copy.deepcopy(r) for r in full if r['repetition']<=2]
    selected=[('B0','normal',1),('B0','slow',2),('B0','medium',1),('I24','medium',2),('D5','medium',3),('L30','medium',4)]
    pilot=[]
    for condition,category,repetition in selected:
        base=next(r for r in full if (r['conditionId'],r['category'],r['repetition'])==(condition,category,repetition))
        r=copy.deepcopy(base);r.update(templateMainTrialId=r['trialId'],trialId=r['trialId'].replace('syncmain','syncpilot'),purpose='technical-pilot-only')
        pilot.append(r)
    # A benign preflight trial first; remaining pilot order frozen once before outcomes.
    normal=pilot[0];rest=pilot[1:];random.Random(PILOT_ORDER_SEED).shuffle(rest);pilot=[normal]+rest
    for i,r in enumerate(pilot,1):r['pilotOrder']=i
    validate(full,fallback,pilot)
    return full,fallback,pilot


def validate(full,fallback,pilot):
    require((len(full),len(fallback),len(pilot))==(200,100,6),'Plan counts changed')
    full_map={r['trialId']:r for r in full}
    require(len(full_map)==200 and len({r['trialId'] for r in pilot})==6,'Duplicate identities')
    require({r['trialId'] for r in pilot}.isdisjoint(full_map),'Pilot/main contamination')
    require(all(full_map[r['trialId']]==r for r in fallback),'Fallback must preserve exact full trial assignments')
    for rows,reps in ((full,4),(fallback,2)):
        for c in CONDITIONS:
            for category in WORKLOADS:
                group=[r for r in rows if r['conditionId']==c['conditionId'] and r['category']==category]
                require(len(group)==reps and {r['repetition'] for r in group}==set(range(1,reps+1)),'Unbalanced categories/replications')
    for r in full+pilot:
        c=next(c for c in CONDITIONS if c['conditionId']==r['conditionId'])
        require(all(r[k]==v for k,v in c.items()),'Condition differs from frozen OFAT levels')
        require(not(r['delaySeconds'] and r['loss']),'Combined delay/loss prohibited')
        require(all(r[k]==v for k,v in WORKLOADS[r['category']].items()),'Workload altered')
        require(all(r[k]==v for k,v in dict(measuredDurationSeconds=180,sourceIntervalSeconds=1,
            observerIntervalSeconds=1,horizonSeconds=60,headerIntervalSeconds=2).items()),'Frozen timing altered')
        require(r['phaseFraction']==PHASES[r['repetition']-1],'Frozen phase assignment altered')
        require(r['seed']==62000+100*list(WORKLOADS).index(r['category'])+10*r['repetition'],'Matched seed assignment altered')
        require(r['plannedOnsetOffsetSeconds']==onset_offset(r['intervalSeconds'],r['phaseFraction']),'Phase rule changed')
        require(planned_duration_requirement(r)<=r['measuredDurationSeconds'],'Insufficient planned horizon/drain margin')


PLOT_SPEC=dict(unitOfIndependence='trial / matched repetition; never repeated read',
    sweeps=dict(interval=dict(conditions=['B0','I12','I18','I24'],x=[6,12,18,24]),
                delay=dict(conditions=['B0','D1','D2','D5'],x=[0,1,2,5]),
                loss=dict(conditions=['B0','L10','L20','L30'],x=[0,.1,.2,.3])),
    panels=['active / active-or-late / missed event rate with denominator and descriptive Wilson 95% interval',
            'conditional first decision-completion delay, median/IQR and detected/missed n; active/late separately',
            'per-trial read/decision age mean/p95/max, median/IQR across trials',
            'decision availability per logged read attempt, read/decision rate and gaps',
            'current-state F1/FPR per category with per-trial points, pooled confusion counts as separately labeled view',
            'eligible source-window F1/FPR and closure exclusions, not subtracted from current-state metrics',
            'completed/selected/configured-drop/accepted/unscheduled aggregates and realized loss',
            'all-six-stream accepted JSON volume and orchestration/runtime overhead',
            'background full-response HTTP outcomes and elapsed times; foreground slow status-only outcomes separately'],
    baseline='One shared B0 per category/repetition; reused in sweep plots, not counted as extra trials',
    scenarioPooling='Prefer stratified categories; any pooled precision/F1 declares equal planned 5-category mix and actual decision denominators',
    delayMissing='Null for missed events; no zero imputation',
    uncertainty='Small pragmatic repetition counts, not a power guarantee; no per-read independence assumption or monotonicity assumption')
