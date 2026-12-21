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


def execute(output):
    require(output==OUTPUT and os.geteuid()==0,'Use approved fixed pilot output and sudo -E')
    seal=read_json(output/'pilot-seal.json')
    require(seal['sourceRevision']==git_as_owner(ROOT,'rev-parse','HEAD') and not git_as_owner(ROOT,'status','--porcelain'),'Source changed since freeze')
    for name,h in seal['files'].items():require(hashlib.sha256((ROOT/name).read_bytes()).hexdigest()==h,'Source hash changed: '+name)
    for name,h in seal['manifests'].items():require(hashlib.sha256((output/name).read_bytes()).hexdigest()==h,'Manifest changed')
    document,sha=load_manifest(output/'pilot-manifest.json')
    require(document==manifest('pilot'),'Only the predefined pilots may execute')
    ledger=Ledger(output/'pilot-execution-ledger')
    require(not ledger.events,'Prior execution exists: do not retry without review')
    before=preflight(output,dict(resourceStops=LIMITS));write_new(output/'execution-preflight.json',before)
    revision=seal['sourceRevision'];(output/'monitoring').mkdir()
    started=time.monotonic_ns()
    for spec in document['trials']:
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
    args=p.parse_args()
    if args.prepare:prepare(args.directory)
    else:raise SystemExit(execute(args.directory))
