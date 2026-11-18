#!/usr/bin/env python3
"""Measure benign HTTP responsiveness during one bounded emulated incomplete-header trial.
Run as root inside eece499-testbed. It calls the existing dataset_trial.py unchanged.
"""
import argparse, csv, json, os, pathlib, subprocess, sys, time, statistics

GET = r'''
import json, http.client, time

start = time.monotonic_ns()
result = {
    'start_ns': start,
    'success': 0,
    'latency_ms': None,
    'error': ''
}

conn = http.client.HTTPConnection(
    '10.10.2.10', 8000, timeout=2
)

try:
    conn.request('GET', '/')
    response = conn.getresponse()
    body = response.read()

    result['success'] = int(
        response.status == 200 and len(body) > 0
    )

    if not result['success']:
        result['error'] = 'HTTP status: ' + str(response.status)

except Exception as e:
    result['error'] = str(e)

finally:
    conn.close()

result['latency_ms'] = round(
    (time.monotonic_ns() - start) / 1e6, 3
)

print(json.dumps(result))
'''

def main():
 p=argparse.ArgumentParser(description=__doc__)
 p.add_argument('--trial-id',default='impact01')
 p.add_argument('--connections',type=int,default=12)
 p.add_argument('--hold',type=float,default=11)
 p.add_argument('--probe-start',type=int,default=20)
 p.add_argument('--duration',type=int,default=60)
 args=p.parse_args()
 if os.geteuid()!=0: p.error('Run with sudo -E')
 root=pathlib.Path(__file__).resolve().parent
 if not (root/'dataset_trial.py').exists(): p.error('Place beside dataset_trial.py')
 run=root/'runs'/f'dataset-{args.trial_id}'
 if run.exists(): p.error('Run already exists; choose a new --trial-id')
 cmd=[sys.executable,str(root/'dataset_trial.py'),'--mode','attack','--trial-id',args.trial_id,'--connections',str(args.connections),'--hold',str(args.hold),'--probe-start',str(args.probe_start),'--duration',str(args.duration)]
 print('Launching isolated trial and testing normal HTTP responsiveness...',flush=True)
 proc=subprocess.Popen(cmd,cwd=root,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True)
 samples=[]
 try:
  deadline=time.monotonic()+45
  while not (run/'runtime-manifest.json').exists():
   if proc.poll() is not None: raise RuntimeError('Dataset trial stopped at startup: '+proc.stdout.read()[-1600:])
   if time.monotonic()>deadline: raise RuntimeError('No runtime manifest appeared')
   time.sleep(.2)
  m=json.loads((run/'runtime-manifest.json').read_text())
  pid=m['nodes']['iot1']['pid']
  origin=m['monotonic_start_ns']
  final=origin+args.duration*1_000_000_000
  while proc.poll() is None and time.monotonic_ns()<final:
   q=subprocess.run(['mnexec','-a',str(pid),sys.executable,'-c',GET],text=True,capture_output=True,timeout=7)
   if q.returncode==0:
    sample=json.loads(q.stdout.strip())
   else:
    sample={'start_ns':time.monotonic_ns(),'success':0,'latency_ms':None,'error':q.stderr[-240:]}
   samples.append(sample)
   time.sleep(.65)
  stdout=proc.communicate(timeout=40)[0]
  print(stdout[-1400:],flush=True)
  if proc.returncode: raise RuntimeError('Trial failed; review its console log')
  truth=json.loads((run/'probe-ground-truth.json').read_text())
  a,b=truth['actualStartMonotonicNs'],truth['actualEndMonotonicNs']
  for s in samples:
   t=s['start_ns']
   s['phase']='before' if t<a else 'during' if t<=b else 'after'
  output=run/'service-impact-probes.csv'
  with output.open('w',newline='') as f:
   w=csv.DictWriter(f,fieldnames=['start_ns','phase','success','latency_ms','error'])
   w.writeheader();w.writerows(samples)
  print('\nBENIGN HTTP RESPONSE TEST (from iot1 to victim)',flush=True)
  for phase in ('before','during','after'):
   v=[x for x in samples if x['phase']==phase]
   good=[x['latency_ms'] for x in v if x['success'] and x['latency_ms'] is not None]
   print(f'{phase}: requests={len(v)} successes={len(good)} failures={len(v)-len(good)} median_ms={round(statistics.median(good),2) if good else "N/A"} max_ms={max(good) if good else "N/A"}')
  print('Results:',output)
  print('IMPORTANT: If throughput/latency is unchanged, this is an incomplete-header pattern, not demonstrated DoS.')
 finally:
  if proc.poll() is None:
   proc.terminate()
   try: proc.communicate(timeout=10)
   except subprocess.TimeoutExpired: proc.kill();proc.communicate()

if __name__=='__main__': main()
