#!/usr/bin/env python3
"""Frozen prospective raw collection only; no model development or aggregation."""
import argparse
from collections import Counter
from contextlib import redirect_stdout
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import random
import shutil
import signal
import subprocess
import sys
import threading
import time

from collection_contract import digest, load_manifest, require, validate_frozen_contract
from collection_audit import audit_attempt, tree_hashes
from pipeline import DittoClient
from prospective_collect import execute_pilot, read_json, write_new

ROOT=Path(__file__).resolve().parent


def frozen_inputs(root):
    manifest,sha=load_manifest(root/'manifests/prospective-v1.json')
    contract=read_json(root/'manifests/prospective-frozen-contract-v1.json')
    validate_frozen_contract(manifest,contract)
    require(sha==contract['manifestSha256'], 'Manifest byte hash changed')
    order=read_json(root/'manifests/prospective-order-v1.json')
    expected=[x['trialId'] for x in manifest['trials']]
    random.Random(contract['orderSeed']).shuffle(expected)
    require(order==dict(schema='eece499-collection-order-v1',seed=contract['orderSeed'],
                       manifestSha256=sha,trialIds=expected), 'Predetermined order changed')
    return manifest,sha,contract,order


def source_revision(root, expected):
    from revised_workload_contract import git_as_owner
    commit=git_as_owner(root,'rev-parse','HEAD')
    status=git_as_owner(root,'status','--short')
    require(commit==expected and not status, 'Unexpected source revision or dirty checkout')
    return commit


class Ledger:
    """Exclusive, fsynced, read-only event files; never rewrite an earlier event."""
    def __init__(self, directory):
        self.path=directory
        directory.mkdir(exist_ok=True)
        self.events=[]
        previous=None
        for index,path in enumerate(sorted(directory.glob('*.json')),1):
            require(path.name==f'{index:06}.json', 'Missing ledger event')
            envelope=read_json(path)
            payload=envelope['event']
            require(payload['previousSha256']==previous and digest(payload)==envelope['sha256'],
                    'Ledger integrity violation')
            self.events.append(payload)
            previous=envelope['sha256']
        self.previous=previous

    def append(self, kind, **fields):
        payload=dict(kind=kind,utc=datetime.now(timezone.utc).isoformat(),monotonicNs=time.monotonic_ns(),
                     previousSha256=self.previous,**fields)
        sha=digest(payload)
        path=self.path/f'{len(self.events)+1:06}.json'
        with path.open('x',encoding='utf-8') as handle:
            handle.write(json.dumps(dict(event=payload,sha256=sha),indent=2,allow_nan=False)+'\n')
            handle.flush();os.fsync(handle.fileno())
        path.chmod(0o444)
        descriptor=os.open(self.path,os.O_RDONLY)
        try: os.fsync(descriptor)
        finally: os.close(descriptor)
        self.events.append(payload);self.previous=sha


def resource_sample(output):
    mem={x.split(':')[0]:int(x.split()[1])*1024 for x in Path('/proc/meminfo').read_text().splitlines()}
    vm=dict(x.split() for x in Path('/proc/vmstat').read_text().splitlines())
    cpu=list(map(int,Path('/proc/stat').read_text().splitlines()[0].split()[1:]))
    return dict(monotonicNs=time.monotonic_ns(),utc=datetime.now(timezone.utc).isoformat(),
                availableMemoryBytes=mem['MemAvailable'],swapUsedBytes=mem['SwapTotal']-mem['SwapFree'],
                freeDiskBytes=shutil.disk_usage(output).free,loadAverage=list(os.getloadavg()),
                oomKills=int(vm.get('oom_kill',0)),swapInPages=int(vm.get('pswpin',0)),
                swapOutPages=int(vm.get('pswpout',0)),cpuTicks=cpu,
                cpuTotalTicks=sum(cpu[:8]),cpuIdleTicks=cpu[3]+cpu[4])


def process_conflicts():
    names={'topology.py','experiment_trial.py','dataset_trial.py','prospective_collect.py','mnexec','streamlit'}
    found=[]
    for path in Path('/proc').iterdir():
        if not path.name.isdigit():continue
        try:
            args=(path/'cmdline').read_bytes().split(b'\0')
            matches=sorted(names & {Path(x.decode(errors='replace')).name for x in args if x})
            if matches:found.append(dict(pid=int(path.name),names=matches))
        except OSError:pass
    links=json.loads(subprocess.check_output(['ip','-j','link','show'],text=True))
    stale=[x['ifname'] for x in links if x['ifname'] in ('s1','s2') or
           x['ifname'].startswith(('iot','gw-eth','victim','atk-','s1-','s2-'))]
    return found,stale


def preflight(output,contract):
    require(os.geteuid()==0,'Run in the research VM using sudo -E')
    require(all(os.environ.get(x) for x in ('DITTO_USERNAME','DITTO_PASSWORD','DITTO_SUBJECT')),
            'Required Ditto environment missing; no credentials are logged')
    require(os.environ['DITTO_SUBJECT']=='nginx:'+os.environ['DITTO_USERNAME'], 'Unexpected Nginx subject mapping')
    found,stale=process_conflicts()
    require(not found and not stale,'Conflicting processes or stale Mininet links: '+json.dumps(dict(processes=found,links=stale)))
    sample=resource_sample(output if output.exists() else output.parent)
    require(sample['freeDiskBytes']>=contract['resourceStops']['minimumFreeDiskBytes'],'Insufficient free disk')
    require(sample['availableMemoryBytes']>=contract['resourceStops']['minimumAvailableMemoryBytes'],
            'Insufficient available memory')
    require(shutil.which('mnexec') is not None,'mnexec missing')
    # Read-only authentication/endpoint check against the preserved normal pilot.
    client=DittoClient.from_environment()
    snapshot,_=client.read_snapshot('eece499:pilot-v1-normal-01-a01-service_A')
    require(snapshot.get('runId')=='pilot-v1-normal-01-a01','Ditto reference epoch mismatch')
    return dict(resources=sample,dittoAuthenticatedRead=True,conflicts=[],staleLinks=[])


class ResourceWatch:
    def __init__(self,path,output,limits):
        self.path,self.output,self.limits=path,output,limits
        self.stop=threading.Event();self.failure=None;self.thread=None

    def __enter__(self):
        def watch():
            try:
                guard=ResourceGuard(self.limits)
                with self.path.open('x',encoding='utf-8') as log:
                    while not self.stop.is_set():
                        sample=resource_sample(self.output)
                        log.write(json.dumps(sample)+'\n');log.flush()
                        guard.check(sample)
                        self.stop.wait(self.limits['sampleSeconds'])
                    final=resource_sample(self.output)
                    log.write(json.dumps(final)+'\n');log.flush()
                    guard.check(final)
            except Exception as exc:
                self.failure=type(exc).__name__+': '+str(exc)
                os.kill(os.getpid(),signal.SIGINT)
        self.thread=threading.Thread(target=watch,name='collection-resource-watch',daemon=True)
        self.thread.start();return self

    def __exit__(self,*args):
        self.stop.set();self.thread.join(timeout=10)
        require(not self.thread.is_alive(),'Resource monitor did not stop')


class ResourceGuard:
    def __init__(self,limits):self.limits=limits;self.initial_oom=None;self.low_since=None

    def check(self,sample):
        self.initial_oom=sample['oomKills'] if self.initial_oom is None else self.initial_oom
        now=sample['monotonicNs']/1e9
        self.low_since=(now if self.low_since is None else self.low_since) if sample['availableMemoryBytes']<self.limits['minimumAvailableMemoryBytes'] else None
        require(sample['freeDiskBytes']>=self.limits['minimumFreeDiskBytes'],'Free disk below frozen stop limit')
        require(sample['oomKills']==self.initial_oom,'VM OOM-kill counter changed')
        require(self.low_since is None or now-self.low_since<self.limits['sustainedLowMemorySeconds'],
                'Sustained low available memory')


def audit_resources(path,limits):
    samples=[json.loads(x) for x in path.read_text().splitlines()]
    require(len(samples)>=2,'Resource monitoring incomplete')
    guard=ResourceGuard(limits)
    for i,sample in enumerate(samples):
        if i:require(samples[i-1]['monotonicNs']<sample['monotonicNs'],'Resource clock mismatch')
        guard.check(sample)
    ticks=samples[-1]['cpuTotalTicks']-samples[0]['cpuTotalTicks']
    idle=samples[-1]['cpuIdleTicks']-samples[0]['cpuIdleTicks']
    require(ticks>0 and 0<=idle<=ticks,'Invalid CPU counters')
    return dict(samples=len(samples),minimumAvailableMemoryBytes=min(x['availableMemoryBytes'] for x in samples),
                minimumFreeDiskBytes=min(x['freeDiskBytes'] for x in samples),
                maximumSwapUsedBytes=max(x['swapUsedBytes'] for x in samples),
                cpuActivePercent=100*(ticks-idle)/ticks,
                swapInPages=samples[-1]['swapInPages']-samples[0]['swapInPages'],
                swapOutPages=samples[-1]['swapOutPages']-samples[0]['swapOutPages'])


def seal_trial(path,split):
    if split=='test':
        path.chmod(0o700)
        require(path.stat().st_uid==0, 'Held-out trial must be root-owned')


def completed(ledger):
    result={}
    for event in ledger.events:
        if event['kind']=='attempt_finished' and event['valid']:
            require(event['trialId'] not in result,'Duplicate valid trial')
            result[event['trialId']]=event
    return result


def verify_evidence(output,event):
    for name,sha in event['evidenceSha256'].items():
        path=output/name
        require(path.is_file() and hashlib.sha256(path.read_bytes()).hexdigest()==sha,
                'Previously completed evidence changed: '+name)


def record_finish(output,ledger,spec,attempt,plan,rc,elapsed,resource_failure=None,recovered=False):
    trial_root=output/'prospective'/spec['trialId']
    path=trial_root/attempt
    error=None;summary=None
    try:
        require(rc==0,'Collection runner returned nonzero')
        require(not resource_failure,str(resource_failure))
        summary=audit_attempt(path,spec,plan['sourceRevision'],plan['manifestSha256'])
        summary['resources']=audit_resources(trial_root/f'{attempt}.resources.jsonl',plan['frozenContract']['resourceStops'])
        found,stale=process_conflicts()
        require(not found and not stale,'Cleanup left experiment processes/links')
    except Exception as exc:
        error=type(exc).__name__+': '+str(exc)
    audit_path=output/'audits'/f'{spec["trialId"]}-{attempt}.json'
    audit=dict(valid=error is None,error=error,integrity=summary,
               elapsedSeconds=elapsed,resourceFailure=resource_failure,recovered=recovered)
    if audit_path.exists():
        previous=read_json(audit_path)
        require(all(previous[k]==audit[k] for k in ('valid','error','integrity','elapsedSeconds','resourceFailure')),
                'Existing audit differs during recovery')
    else:write_new(audit_path,audit)
    audit_path.chmod(0o444)
    evidence={str((path/name).relative_to(output)):sha for name,sha in tree_hashes(path).items()} if path.exists() else {}
    for extra in (audit_path,trial_root/f'{attempt}.resources.jsonl',trial_root/f'{attempt}.runner.log',
                  trial_root/f'{attempt}.execution.json'):
        if extra.exists():evidence[str(extra.relative_to(output))]=hashlib.sha256(extra.read_bytes()).hexdigest()
    ledger.append('attempt_finished',trialId=spec['trialId'],attemptId=attempt,split=spec['split'],category=spec['category'],
                  valid=error is None,error=error,elapsedSeconds=elapsed,evidencePath=str(path),
                  auditPath=str(audit_path),evidenceSha256=evidence,recovered=recovered)
    if path.exists():
        for item in path.rglob('*'):
            if item.is_file():item.chmod(0o444)
    return error is None


def run_batch(root,output,expected_commit,retry_trial=None,retry_reason=None,prepared_inputs=None):
    import fcntl
    manifest,sha,contract,order=frozen_inputs(root) if prepared_inputs is None else prepared_inputs
    if prepared_inputs is not None:
        require(manifest['schema']=='eece499-collection-v2','Only corrected V2 inputs may override the V1 batch')
        validate_frozen_contract(manifest,contract)
        require(sha==contract['manifestSha256'] and order['trialIds']==[r['trialId'] for r in manifest['trials']],
                'Approved V2 manifest/order mismatch')
    commit=source_revision(root,expected_commit)
    expected_name='prospective-v1-raw' if prepared_inputs is None else 'prospective-v2-raw'
    require(output.parent==root.parent and output.name==expected_name,'Use isolated sibling output '+expected_name)
    require(not output.is_symlink(),'Output may not be a symlink')
    preflight(output,contract)
    output.mkdir(exist_ok=True)
    with (output/'.collection.lock').open('a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        plan=dict(schema='eece499-prospective-plan-v1' if prepared_inputs is None else 'eece499-prospective-plan-v2',
                  sourceRevision=commit,manifestSha256=sha,
                  frozenContract=contract,order=order,manifest=manifest,sourcePath=str(root))
        plan_path=output/'plan.json'
        try:
            write_new(plan_path,plan);plan_path.chmod(0o444)
        except FileExistsError:require(read_json(plan_path)==plan,'Frozen execution plan changed')
        (output/'audits').mkdir(exist_ok=True)
        ledger=Ledger(output/'ledger')
        specs={x['trialId']:x for x in manifest['trials']}
        prospective=output/'prospective'
        if prospective.exists():
            require(all(x.is_dir() and x.name in specs for x in prospective.iterdir()),
                    'Unplanned prospective identity or file')
        # Reconcile an interruption without ever re-executing a completed valid attempt.
        starts={(e['trialId'],e['attemptId']):e for e in ledger.events if e['kind']=='attempt_started'}
        ends={(e['trialId'],e['attemptId']) for e in ledger.events if e['kind']=='attempt_finished'}
        for (identity,attempt),event in starts.items():
            if (identity,attempt) in ends:continue
            path=output/'prospective'/identity/attempt
            receipt=path.parent/f'{attempt}.execution.json'
            execution=read_json(receipt) if receipt.exists() else dict(returncode=1,elapsedSeconds=None,
                    resourceFailure='Interrupted batch has no completion receipt; explicit review required')
            record_finish(output,ledger,specs[identity],attempt,plan,execution['returncode'],
                          execution['elapsedSeconds'],resource_failure=execution['resourceFailure'],recovered=True)
        done=completed(ledger)
        for event in done.values():verify_evidence(output,event)
        failed=[e for e in ledger.events if e['kind']=='attempt_finished' and not e['valid'] and e['trialId'] not in done]
        if failed:
            require(retry_trial==failed[-1]['trialId'] and bool(retry_reason),
                    'Stopped attempt requires explicit --retry-trial and --retry-reason; no automatic retry')
            ledger.append('retry_authorized',trialId=retry_trial,reason=retry_reason)
        elif retry_trial:
            require(False,'No failed trial to retry')
        ledger.append('batch_resumed',sourceRevision=commit,alreadyValid=len(done),preflight=preflight(output,contract))
        for identity in order['trialIds']:
            if identity in done:continue
            spec=specs[identity]
            source_revision(root,commit)
            check=preflight(output,contract)
            trial_root=output/'prospective'/identity
            trial_root.mkdir(parents=True,exist_ok=True)
            seal_trial(trial_root,spec['split'])
            previous=[e for e in ledger.events if e['kind']=='attempt_started' and e['trialId']==identity]
            attempt=f'a{len(previous)+1:02}'
            require(not (trial_root/attempt).exists(),'Unledgered attempt exists; explicit integrity review required')
            begin=time.monotonic()
            ledger.append('attempt_started',trialId=identity,attemptId=attempt,split=spec['split'],
                          category=spec['category'],preflight=check,resourceCompletionRequired=True)
            rc=1;failure=None
            try:
                with (trial_root/f'{attempt}.runner.log').open('x') as console, redirect_stdout(console):
                    with ResourceWatch(trial_root/f'{attempt}.resources.jsonl',output,contract['resourceStops']) as watch:
                        rc=execute_pilot(root,manifest,sha,spec,output,attempt,frozen_contract=contract)
                    failure=watch.failure
            except (Exception,KeyboardInterrupt) as exc:
                failure=type(exc).__name__+': '+str(exc)
            elapsed=time.monotonic()-begin
            receipt=trial_root/f'{attempt}.execution.json'
            write_new(receipt,dict(returncode=rc,elapsedSeconds=elapsed,resourceFailure=failure))
            receipt.chmod(0o444)
            valid=record_finish(output,ledger,spec,attempt,plan,rc,elapsed,failure)
            print(json.dumps(dict(trialId=identity,attemptId=attempt,valid=valid,
                                  completed=len(completed(ledger)),total=60)),flush=True)
            if not valid:return 1
            if prepared_inputs is not None and (output/'STOP_AFTER_TRIAL').exists():
                ledger.append('batch_paused',validTrials=len(completed(ledger)),reason='Requested completed-trial boundary stop')
                return 2
        require(len(completed(ledger))==60,'Incomplete collection')
        ledger.append('batch_complete',validTrials=60)
        audit_dataset(output)
        return 0


def audit_dataset(output):
    plan=read_json(output/'plan.json')
    validate_frozen_contract(plan['manifest'],plan['frozenContract'])
    ledger=Ledger(output/'ledger');done=completed(ledger)
    require(set(done)==set(plan['order']['trialIds']),'Dataset not complete')
    specs={x['trialId']:x for x in plan['manifest']['trials']}
    require({p.name for p in (output/'prospective').iterdir()}==set(specs),'Unexpected dataset trial directory')
    recorded={(e['trialId'],e['attemptId']) for e in ledger.events if e['kind']=='attempt_started'}
    for trial in (output/'prospective').iterdir():
        require(all((trial.name,p.name) in recorded for p in trial.iterdir() if p.is_dir()),
                'Unledgered attempt directory')
    for identity,event in done.items():
        verify_evidence(output,event)
        spec=specs[identity]
        path=Path(event['evidencePath'])
        audit_attempt(path,spec,plan['sourceRevision'],plan['manifestSha256'])
        if spec['split']=='test':
            require(path.parent.stat().st_uid==0 and path.parent.stat().st_mode&0o777==0o700,'Test seal changed')
    categories=dict(Counter(specs[x]['category'] for x in done))
    splits=dict(Counter(specs[x]['split'] for x in done))
    require(categories==plan['frozenContract']['categoryCounts'] and splits==plan['frozenContract']['splitCounts'],
            'Category/split imbalance')
    report=dict(complete=True,validTrials=60,categoryCounts=categories,splitCounts=splits,
                sourceRevision=plan['sourceRevision'],manifestSha256=plan['manifestSha256'],
                ledgerHeadSha256=ledger.previous,candidateWindowsSeconds=plan['frozenContract']['candidatesSeconds'],
                heldOutPolicy='Integrity audit only; no classifier evaluation or window reconstruction')
    path=output/f'dataset-audit-{time.time_ns()}.json'
    write_new(path,report);path.chmod(0o444)
    print(json.dumps(dict(reportPath=str(path),**report),indent=2))
    return report


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output',type=Path,required=True)
    parser.add_argument('--expected-commit',required=True)
    group=parser.add_mutually_exclusive_group()
    group.add_argument('--execute',action='store_true')
    group.add_argument('--audit',action='store_true')
    group.add_argument('--preflight',action='store_true')
    parser.add_argument('--retry-trial');parser.add_argument('--retry-reason')
    args=parser.parse_args(argv)
    try:
        manifest,sha,contract,order=frozen_inputs(ROOT)
        source_revision(ROOT,args.expected_commit)
        if args.execute:return run_batch(ROOT,args.output.absolute(),args.expected_commit,args.retry_trial,args.retry_reason)
        if args.audit:audit_dataset(args.output);return 0
        if args.preflight:print(json.dumps(preflight(args.output,contract),indent=2));return 0
        print(json.dumps(dict(executed=False,manifestSha256=sha,trialCount=len(manifest['trials']),
                              splitCounts=contract['splitCounts'],order=order,candidates=contract['candidatesSeconds']),indent=2))
        return 0
    except (Exception,KeyboardInterrupt) as exc:
        print('STOPPED:',type(exc).__name__,str(exc),file=sys.stderr);return 1


if __name__=='__main__':raise SystemExit(main())
