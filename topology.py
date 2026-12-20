#!/usr/bin/env python3
"""One-subset Mininet baseline. --plan works without Linux or Mininet."""
import argparse
import json
import os
from pathlib import Path
import platform
import shutil
import subprocess
import sys
import tempfile
import time


def make_plan(iot_count=4):
    if not 1 <= iot_count <= 32:
        raise ValueError('IoT host count must be between 1 and 32.')
    clients = [dict(name=f'iot{i}', role='iot_device', subset='A',
                    ip=f'10.10.1.{10+i}/24', default_route='10.10.1.1')
               for i in range(1, iot_count+1)]
    clients.append(dict(name='atk', role='attacker_reserved', subset='A',
                        ip='10.10.1.200/24', default_route='10.10.1.1'))
    victim = dict(name='victim', role='application_server', subset='A',
                  ip='10.10.2.10/24', default_route='10.10.2.1')
    gateway = dict(name='gw', role='router', subset='A', interfaces=[
        dict(name='gw-eth0', ip='10.10.1.1/24'),
        dict(name='gw-eth1', ip='10.10.2.1/24')])
    switches = [dict(name='s1', role='access_switch'),
                dict(name='s2', role='server_segment_switch')]
    links = [dict(a=x['name'], b='s1') for x in clients]
    links += [dict(a='gw', a_interface='gw-eth0', b='s1'),
              dict(a='gw', a_interface='gw-eth1', b='s2'),
              dict(a='victim', b='s2')]
    return dict(schema_version=1, subset='A', clients=clients, victim=victim,
                gateway=gateway, switches=switches, links=links,
                observation_point='gw-eth0: one access-side observation per packet',
                external_connectivity='none configured; no NAT or external uplink',
                service_placement=dict(fog='Linux host process reading gw namespace',
                                       twin='existing VM-side Ditto service; new integration run pending',
                                       detector='planned host-side Python service'),
                detector_ready=False,
                pending=['MLP feature schema', 'training scaler', 'label mapping',
                         'validated MLP-compatible feature extraction',
                         'actual VMware integration verification', 'attack scenario approval'])


def preflight():
    errors = []
    if platform.system() != 'Linux':
        return ['Mininet needs the selected Linux experiment host. Use --plan on this computer.']
    if os.geteuid() != 0:
        errors.append('Run the topology using sudo on the dedicated Linux experiment host.')
    for executable in ('mnexec', 'ovs-vsctl', 'ip', 'ping', 'python3'):
        if shutil.which(executable) is None:
            errors.append(f'Missing executable: {executable}')
    try:
        import mininet.net  # noqa: F401
    except ImportError:
        errors.append('Mininet is not installed for this Python interpreter.')
    if not errors:
        try:
            check = subprocess.run(['ovs-vsctl', 'show'], capture_output=True,
                                   text=True, timeout=5)
            if check.returncode:
                errors.append('Open vSwitch is not reachable: '+check.stderr.strip())
        except subprocess.TimeoutExpired:
            errors.append('Open vSwitch status check timed out.')
    return errors


def smoke_test(net, plan, directory):
    """Check real routed ICMP and benign HTTP; do not generate an attack."""
    victim = net['victim']
    results = dict(kind='network_baseline_only', attack_generated=False,
                   detector_executed=False, connectivity={}, http={})
    for entry in plan['clients']:
        host = net[entry['name']]
        loss = net.ping(hosts=[host, victim], timeout='1')
        if loss:
            loss = net.ping(hosts=[host, victim], timeout='1')
        results['connectivity'][entry['name']] = dict(loss_percent=loss)
    # Serve a dedicated temporary directory, not the project or the user's files.
    with tempfile.TemporaryDirectory(prefix='eece499-http-') as temp:
        Path(temp, 'index.html').write_text('eece499-baseline-ok', encoding='utf-8')
        server_log = (directory/'victim-http.log').open('w', encoding='utf-8')
        process = None
        try:
            process = victim.popen(['python3', '-m', 'http.server', '8000',
                                    '--bind', '10.10.2.10', '--directory', temp],
                                   stdout=server_log, stderr=subprocess.STDOUT)
            # These requests verify both forward routing and response delivery.
            client_code = (
                "import urllib.request; "
                "r=urllib.request.urlopen('http://10.10.2.10:8000/', timeout=2); "
                "body=r.read().decode(); print(body); "
                "assert body == 'eece499-baseline-ok'"
            )
            for entry in plan['clients']:
                if entry['role'] != 'iot_device':
                    continue
                outcome = None
                for attempt in range(5):
                    child = net[entry['name']].popen(
                        ['python3', '-c', client_code], stdout=subprocess.PIPE,
                        stderr=subprocess.PIPE)
                    try:
                        stdout, stderr = child.communicate(timeout=4)
                    except subprocess.TimeoutExpired:
                        child.kill(); stdout, stderr = child.communicate()
                    outcome = dict(returncode=child.returncode,
                                   stdout=stdout.decode(errors='replace').strip(),
                                   stderr=stderr.decode(errors='replace').strip())
                    if outcome['returncode'] == 0:
                        break
                    time.sleep(.2)
                results['http'][entry['name']] = outcome
        finally:
            if process is not None:
                process.terminate()
                try:
                    process.wait(timeout=3)
                except subprocess.TimeoutExpired:
                    process.kill(); process.wait()
            server_log.close()
    results['passed'] = (
        all(x['loss_percent'] == 0 for x in results['connectivity'].values())
        and len(results['http']) == sum(x['role'] == 'iot_device' for x in plan['clients'])
        and all(x['returncode'] == 0 for x in results['http'].values()))
    results['gateway_interfaces'] = net['gw'].cmd('ip -j address show')
    (directory/'smoke-results.json').write_text(json.dumps(results, indent=2), encoding='utf-8')
    return results['passed']


def run(plan, directory, smoke=False, demo=None):
    from mininet.net import Mininet
    from mininet.node import Node, OVSBridge
    from mininet.cli import CLI
    from mininet.log import setLogLevel

    class LinuxRouter(Node):
        def config(self, **params):
            super().config(**params)
            self.cmd('sysctl -w net.ipv4.ip_forward=1')

        def terminate(self):
            # This changes only the router's own network namespace.
            self.cmd('sysctl -w net.ipv4.ip_forward=0')
            super().terminate()

    setLogLevel('info')
    net = Mininet(controller=None, switch=OVSBridge, build=False)
    try:
        access, server = [net.addSwitch(x['name']) for x in plan['switches']]
        gw = net.addHost('gw', cls=LinuxRouter, ip='10.10.1.1/24')
        net.addLink(gw, access, intfName1='gw-eth0', params1={'ip': '10.10.1.1/24'})
        net.addLink(gw, server, intfName1='gw-eth1', params1={'ip': '10.10.2.1/24'})
        for entry in plan['clients']:
            host = net.addHost(entry['name'], ip=entry['ip'],
                               defaultRoute='via '+entry['default_route'])
            net.addLink(host, access)
        target = plan['victim']
        victim = net.addHost('victim', ip=target['ip'],
                            defaultRoute='via '+target['default_route'])
        net.addLink(victim, server)
        net.build(); net.start()
        runtime = dict(plan=plan, monotonic_start_ns=time.monotonic_ns(),
                       runtime_started=True, nodes={})
        for node in net.hosts:
            runtime['nodes'][node.name] = dict(pid=node.pid,
                                              interfaces=node.cmd('ip -j address show'),
                                              routes=node.cmd('ip -j route show'))
        (directory/'runtime-manifest.json').write_text(json.dumps(runtime, indent=2), encoding='utf-8')
        if smoke:
            return 0 if smoke_test(net, plan, directory) else 1
        if demo is not None:
            from integration import run_demo
            return run_demo(net, plan, directory, demo)
        print('\nNetwork ready. Example: iot1 ping -c 2 10.10.2.10')
        print('Gateway observation point: gw-eth0. No attack or model is started.')
        CLI(net)
        return 0
    finally:
        net.stop()


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--iot-hosts', type=int, default=4)
    parser.add_argument('--plan', action='store_true', help='Print the plan without starting Mininet.')
    parser.add_argument('--check-env', action='store_true', help='Check prerequisites without creating a network.')
    parser.add_argument('--smoke', action='store_true', help='Run routed ping and benign HTTP checks, then stop.')
    parser.add_argument('--telemetry-demo', action='store_true', help='Collect real interface measurements during bounded benign traffic.')
    parser.add_argument('--ditto', action='store_true', help='Publish diagnostic observations to your real Ditto API.')
    parser.add_argument('--duration', type=float, default=30)
    parser.add_argument('--sample-interval', type=float, default=1)
    parser.add_argument('--update-interval', type=float, default=1)
    parser.add_argument('--read-interval', type=float, default=1)
    parser.add_argument('--service-window-observations',type=int,choices=(1,6),default=None,
                        help='Service grouping; enabled primary detector always requires six one-second sources.')
    parser.add_argument('--delay', type=float, default=0)
    parser.add_argument('--loss', type=float, default=0)
    parser.add_argument('--seed', type=int, default=42)
    parser.add_argument('--run-id')
    parser.add_argument('--output', type=Path, help='New directory for one runtime run; must not already exist.')
    args = parser.parse_args(argv)
    import math
    numbers = (args.duration, args.sample_interval, args.update_interval,
               args.read_interval, args.delay, args.loss)
    if not all(math.isfinite(x) for x in numbers):
        parser.error('Timing and probability settings must be finite.')
    if not (1 <= args.duration <= 300 and args.sample_interval >= .2
            and args.update_interval > 0 and args.read_interval > 0
            and args.delay >= 0 and 0 <= args.loss <= 1):
        parser.error('Use duration 1-300 s, collection >= 0.2 s, positive intervals, nonnegative delay, loss 0-1.')
    if args.ditto and not args.telemetry_demo:
        parser.error('--ditto requires --telemetry-demo.')
    if args.smoke and args.telemetry_demo:
        parser.error('Run the smoke check and telemetry demo separately.')
    try:
        plan = make_plan(args.iot_hosts)
    except ValueError as exc:
        parser.error(str(exc))
    if args.plan:
        print(json.dumps(plan, indent=2)); return 0
    errors = preflight()
    if errors:
        print('\n'.join(errors), file=sys.stderr); return 2
    if args.check_env:
        print('Linux, privilege, Mininet, and Open vSwitch prerequisites passed.'); return 0
    directory = args.output or Path('runs')/time.strftime('%Y%m%d-%H%M%S')
    directory.mkdir(parents=True, exist_ok=False)
    demo = None
    if args.telemetry_demo:
        demo = dict(duration=args.duration, sample_interval=args.sample_interval,
                    update_interval=args.update_interval, read_interval=args.read_interval,
                    delay=args.delay, loss=args.loss, seed=args.seed,
                    run_id=args.run_id, ditto=args.ditto)
        if args.service_window_observations is not None:
            demo['service_window_observations']=args.service_window_observations
    try:
        return run(plan, directory.resolve(), args.smoke, demo)
    except (RuntimeError, ValueError) as exc:
        print(str(exc), file=sys.stderr)
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
