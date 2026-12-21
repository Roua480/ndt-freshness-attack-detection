"""Execute only the 15 frozen corrected-workload pilots; no final collection."""
import argparse
from contextlib import redirect_stdout
import hashlib
import json
import os
from pathlib import Path
import threading
import time
from collection_contract import load_manifest,require
from collection_audit import audit_attempt,tree_hashes
from prospective_collect import execute_pilot,write_new,read_json
from prospective_batch import Ledger,ResourceWatch,preflight,audit_resources
from revised_workload_contract import manifest,LIMITS,git_as_owner

ROOT=Path(__file__).resolve().parent
OUTPUT=ROOT.parent/'revised-workload-methodology-v2'


class ServerWatch:
    """Read existing /proc server CPU/RSS/threads; no server modification."""
    def __init__(self,path):
        self.path=path;self.stop=threading.Event();self.failure=None
    def __enter__(self):
        def watch():
            try:
                with self.path.open('x') as log:
                    while not self.stop.is_set():
                        for p in Path('/proc').iterdir():
                            if not p.name.isdigit():continue
                            try:
                                args=(p/'cmdline').read_bytes().split(b'\0')
                                if not any(x.endswith(b'/instrumented_http_server.py') for x in args):continue
                                stat=(p/'stat').read_text().split(') ',1)[1].split()
                                log.write(json.dumps(dict(monotonicNs=time.monotonic_ns(),pid=int(p.name),
                                    userTicks=int(stat[11]),systemTicks=int(stat[12]),threads=int(stat[17]),
                                    rssBytes=int(stat[21])*os.sysconf('SC_PAGE_SIZE'),
                                    ticksPerSecond=os.sysconf('SC_CLK_TCK')))+'\n');log.flush()
                            except (OSError,ValueError,IndexError):continue
                        self.stop.wait(1)
            except BaseException as exc:self.failure=repr(exc)
        self.thread=threading.Thread(target=watch,daemon=True);self.thread.start();return self
    def __exit__(self,*unused):
        self.stop.set();self.thread.join(5);require(not self.thread.is_alive(),'Server resource watcher did not stop')


def prepare(output):
    require(output==OUTPUT and not output.exists(),'Fresh corrected-methodology output required')
    require(not git_as_owner(ROOT,'status','--porcelain'),'Commit tooling before preparation')
    output.mkdir()
    for purpose in ('pilot','prospective'):
        write_new(output/(purpose+'-manifest.json'),manifest(purpose))
    paths=('workloads.py','collection_contract.py','prospective_collect.py','revised_workload_contract.py',
           'revised_workload_pilots.py','revised_workload_analysis.py','topology.py','integration.py','http_telemetry.py')
    write_new(output/'pilot-seal.json',dict(schema='revised-workload-pilot-seal-v2',
        sourceRevision=git_as_owner(ROOT,'rev-parse','HEAD'),frozenUnixNs=time.time_ns(),
        files={name:hashlib.sha256((ROOT/name).read_bytes()).hexdigest() for name in paths},
        manifests={p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in output.glob('*-manifest.json')},
        trials=15,detectorEnabled=False,fullCollectionAuthorized=False,resourceLimits=LIMITS))
    for p in output.iterdir():p.chmod(0o444)
    print('FROZEN',output,'15 pilots; full collection locked')


def prepare_amendment(output):
    """Re-audit preserved normal data; never rerun it or rewrite old records."""
    require(output==OUTPUT and not git_as_owner(ROOT,'status','--porcelain'),'Fixed output and clean committed source required')
    events=Ledger(output/'pilot-execution-ledger').events
    first=manifest('pilot')['trials'][0]
    require(len(events)==2 and events[0]['kind']=='trial_started' and
            events[1]['kind']=='trial_finished' and events[1]['valid'] is False and
            events[1]['trialId']==first['trialId'] and
            events[1]['reason']=='ValueError: Unexpected delivery outcome','Unexpected history; no automatic continuation')
    seal=read_json(output/'pilot-seal.json');path=output/'pilot'/first['trialId']/'a01'
    audit=audit_attempt(path,first,seal['sourceRevision'],hashlib.sha256((output/'pilot-manifest.json').read_bytes()).hexdigest())
    audit['wallSeconds']=(events[1]['monotonicNs']-events[0]['monotonicNs'])/1e9
    write_new(output/'normal-audit-supplement-a01.json',audit)
    amendment=dict(schema='pilot-audit-amendment-a01',reason='Accept explained scheduling statuses with exact source/queue partitions',
        sourceRevision=git_as_owner(ROOT,'rev-parse','HEAD'),
        originalSealSha256=hashlib.sha256((output/'pilot-seal.json').read_bytes()).hexdigest(),
        files={name:hashlib.sha256((ROOT/name).read_bytes()).hexdigest() for name in set(seal['files'])|{'collection_audit.py'}},
        manifests=seal['manifests'],normalEvidenceSha256=tree_hashes(path),
        normalSupplementSha256=hashlib.sha256((output/'normal-audit-supplement-a01.json').read_bytes()).hexdigest(),
        experimentalSettingsUnchanged=True,remainingPilots=14,automaticExecution=False)
    write_new(output/'pilot-amendment-a01.json',amendment)
    (output/'pilot-amendment-a01.json').chmod(0o444)
    print('Normal evidence supplemental audit PASS; no rerun; 14 pilots await reviewed continuation')


def execute(output,reviewed=False):
    require(output==OUTPUT and os.geteuid()==0,'Use approved fixed pilot output and sudo -E')
    original=read_json(output/'pilot-seal.json')
    seal=read_json(output/'pilot-amendment-a01.json') if reviewed else original
    require(seal['sourceRevision']==git_as_owner(ROOT,'rev-parse','HEAD') and not git_as_owner(ROOT,'status','--porcelain'),'Source changed since freeze')
    for name,h in seal['files'].items():require(hashlib.sha256((ROOT/name).read_bytes()).hexdigest()==h,'Source hash changed: '+name)
    for name,h in seal['manifests'].items():require(hashlib.sha256((output/name).read_bytes()).hexdigest()==h,'Manifest changed')
    document,sha=load_manifest(output/'pilot-manifest.json')
    require(document==manifest('pilot'),'Only the predefined pilots may execute')
    ledger=Ledger(output/'pilot-execution-ledger')
    if reviewed:
        first=document['trials'][0]
        require(len(ledger.events)==2 and ledger.events[1].get('reason')=='ValueError: Unexpected delivery outcome' and
                ledger.events[1]['trialId']==first['trialId'],'Reviewed continuation history changed')
        require(hashlib.sha256((output/'pilot-seal.json').read_bytes()).hexdigest()==seal['originalSealSha256'],'Original seal changed')
        path=output/'pilot'/first['trialId']/'a01'
        require(tree_hashes(path)==seal['normalEvidenceSha256'],'Original normal evidence changed')
        supplement=output/'normal-audit-supplement-a01.json'
        require(hashlib.sha256(supplement.read_bytes()).hexdigest()==seal['normalSupplementSha256'],'Normal supplemental audit changed')
    else:require(not ledger.events,'Prior execution exists: do not retry without review')
    before=preflight(output,dict(resourceStops=LIMITS))
    write_new(output/('continuation-preflight-a01.json' if reviewed else 'execution-preflight.json'),before)
    if reviewed:
        ledger.append('trial_reaudit_passed',trialId=first['trialId'],attemptId='a01',valid=True,
            evidencePath=str(path),wallSeconds=read_json(supplement)['wallSeconds'],
            evidenceSha256=seal['normalEvidenceSha256'],amendmentSha256=hashlib.sha256((output/'pilot-amendment-a01.json').read_bytes()).hexdigest(),
            originalFailurePreserved=True,sourceRevision=original['sourceRevision'])
    revision=seal['sourceRevision'];(output/'monitoring').mkdir(exist_ok=reviewed)
    started=time.monotonic_ns()
    for spec in document['trials'][1:] if reviewed else document['trials']:
        tid=spec['trialId'];path=output/'pilot'/tid/'a01'
        ledger.append('trial_started',trialId=tid,attemptId='a01',evidencePath=str(path),sourceRevision=revision)
        print('START',tid,spec['connections'],spec['holdSeconds'],flush=True)
        try:
            preflight(output,dict(resourceStops=LIMITS))
            with ResourceWatch(output/'monitoring'/(tid+'-vm.jsonl'),output,LIMITS) as resources, \
                 ServerWatch(output/'monitoring'/(tid+'-server.jsonl')) as server, \
                 (output/'monitoring'/(tid+'-runner.log')).open('x') as log,redirect_stdout(log):
                code=execute_pilot(ROOT,document,sha,spec,output,'a01')
            require(code==0 and resources.failure is None,'Collection/resource failure')
            require(server.failure is None,'Server resource watcher failed')
            integrity=audit_attempt(path,spec,revision,sha)
            integrity['vmResources']=audit_resources(output/'monitoring'/(tid+'-vm.jsonl'),LIMITS)
            integrity['wallSeconds']=(time.monotonic_ns()-ledger.events[-1]['monotonicNs'])/1e9
            write_new(path/'independent-pilot-audit.json',integrity)
            ledger.append('trial_finished',trialId=tid,attemptId='a01',valid=True,
                          evidencePath=str(path),wallSeconds=integrity['wallSeconds'],evidenceSha256=tree_hashes(path))
            print('PASS',tid,round(integrity['wallSeconds'],2),'seconds',flush=True)
        except BaseException as exc:
            ledger.append('trial_finished',trialId=tid,attemptId='a01',valid=False,
                          evidencePath=str(path),reason=type(exc).__name__+': '+str(exc))
            print('STOP',tid,type(exc).__name__,str(exc),flush=True);return 1
    write_new(output/'pilot-execution-summary.json',dict(status='PASS',trials=15,wallSeconds=(time.monotonic_ns()-started)/1e9,
        fullCollectionExecuted=False,modelInferenceExecuted=False))
    print('All 15 pilot runners completed. Independent comparative audit still required.',flush=True)
    return 0


if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--directory',type=Path,default=OUTPUT)
    g=p.add_mutually_exclusive_group(required=True);g.add_argument('--prepare',action='store_true');g.add_argument('--execute',action='store_true')
    g.add_argument('--prepare-audit-amendment',action='store_true');g.add_argument('--continue-reviewed',action='store_true')
    args=p.parse_args()
    if args.prepare:prepare(args.directory)
    elif args.prepare_audit_amendment:prepare_amendment(args.directory)
    else:raise SystemExit(execute(args.directory,args.continue_reviewed))
