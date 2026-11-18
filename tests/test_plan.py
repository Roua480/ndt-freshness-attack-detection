"""Validate routing/address and observation-point invariants without Mininet."""
import ipaddress
import unittest
from topology import make_plan


class PlanTests(unittest.TestCase):
    def test_endpoints_have_unique_addresses_and_on_link_gateways(self):
        plan = make_plan()
        addresses = [ipaddress.ip_interface(x['ip'])
                     for x in plan['clients']+[plan['victim']]]
        addresses += [ipaddress.ip_interface(x['ip'])
                      for x in plan['gateway']['interfaces']]
        self.assertEqual(len(addresses), len(set(x.ip for x in addresses)))
        for node in plan['clients']+[plan['victim']]:
            self.assertIn(ipaddress.ip_address(node['default_route']),
                          ipaddress.ip_interface(node['ip']).network)

    def test_gateway_is_required_for_every_client_to_victim_path(self):
        plan = make_plan()
        for remove_gateway in (False, True):
            graph = {}
            for edge in plan['links']:
                if remove_gateway and 'gw' in (edge['a'], edge['b']):
                    continue
                graph.setdefault(edge['a'], set()).add(edge['b'])
                graph.setdefault(edge['b'], set()).add(edge['a'])
            for node in plan['clients']:
                visited, pending = set(), [node['name']]
                while pending:
                    current = pending.pop()
                    if current in visited:
                        continue
                    visited.add(current)
                    pending.extend(graph.get(current, set())-visited)
                self.assertEqual('victim' in visited, not remove_gateway)

    def test_invalid_host_counts_fail(self):
        for count in (-1, 0, 33):
            with self.assertRaises(ValueError):
                make_plan(count)


if __name__ == '__main__':
    unittest.main()
