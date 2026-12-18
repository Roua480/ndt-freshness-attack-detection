import io
import subprocess
import sys
import unittest
from unittest.mock import Mock, patch
from detector_client import detector_session, DetectorError


class DetectorSessionTests(unittest.TestCase):
    def test_timeout_kills_session_and_rejects_late_response(self):
        proc = Mock(stdin=io.StringIO(), stdout=io.StringIO('{"ready":true}\n{"prediction":1,"attackScore":1}\n'))
        proc.stdin.close = Mock()
        with patch('detector_client.subprocess.Popen', return_value=proc), patch(
                'detector_client.select.select', side_effect=[([proc.stdout], [], []), ([], [], [])]) as select:
            with detector_session(True) as predict:
                with self.assertRaisesRegex(DetectorError, 'timeout'): predict({'x':1})
                proc.kill.assert_called_once()
                proc.wait.assert_called()
                with self.assertRaisesRegex(DetectorError, 'invalidated'): predict({'x':2})
                self.assertEqual(proc.stdin.getvalue(), '{"x": 1}\n')
                self.assertEqual(select.call_count, 2)

    def test_disabled_does_not_start_model(self):
        with patch('detector_client.subprocess.Popen') as popen:
            with detector_session(False) as predict: self.assertIsNone(predict)
            popen.assert_not_called()

    def test_initialization_failure(self):
        proc = Mock(stdin=io.StringIO(), stdout=io.StringIO('{"ready":false}\n'))
        with patch('detector_client.subprocess.Popen', return_value=proc), patch(
                'detector_client.select.select', return_value=([proc.stdout], [], [])):
            with self.assertRaisesRegex(RuntimeError, 'initialization failed'):
                with detector_session(True): self.fail('Must not yield failed detector')
            proc.wait.assert_called()

    def test_initialization_failure_kills_real_nonexiting_child(self):
        self.check_real_child('{"ready":false}', False)

    def test_inference_timeout_kills_real_nonexiting_child(self):
        self.check_real_child('{"ready":true}', True)

    def check_real_child(self, ready, inference):
        child = subprocess.Popen([sys.executable, '-u', '-c',
            'import time; print('+repr(ready)+', flush=True); time.sleep(60)'],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
        try:
            with patch('detector_client.subprocess.Popen', return_value=child), patch(
                    'detector_client.select.select', side_effect=[([child.stdout], [], []), ([], [], [])]):
                with self.assertRaisesRegex(RuntimeError, 'timeout' if inference else 'initialization failed'):
                    with detector_session(True) as predict:
                        if inference: predict({'x':1})
            self.assertIsNotNone(child.poll())
            self.assertTrue(child.stdin.closed)
            self.assertTrue(child.stdout.closed)
        finally:
            if child.poll() is None:
                child.kill()
                child.wait(timeout=3)

    def test_initialization_timeout_escalates_and_tolerates_broken_pipe(self):
        proc = Mock()
        proc.stdin.close.side_effect = BrokenPipeError()
        proc.wait.side_effect = [subprocess.TimeoutExpired('worker',3), 0]
        with patch('detector_client.subprocess.Popen', return_value=proc), patch(
                'detector_client.select.select', return_value=([], [], [])):
            with self.assertRaisesRegex(DetectorError, 'response timeout'):
                with detector_session(True): self.fail('Should not initialize')
        self.assertEqual(proc.kill.call_count, 2)
        self.assertEqual(proc.wait.call_args_list, [unittest.mock.call(timeout=3)]*2)
        proc.stdout.close.assert_called_once()

    def test_unreapable_child_fails_with_bounded_waits(self):
        proc = Mock()
        proc.wait.side_effect = subprocess.TimeoutExpired('worker',3)
        with patch('detector_client.subprocess.Popen', return_value=proc), patch(
                'detector_client.select.select', return_value=([], [], [])):
            with self.assertRaisesRegex(DetectorError, 'did not stop after kill'):
                with detector_session(True): self.fail('Should not initialize')
        self.assertEqual(proc.wait.call_count, 2)
        proc.stdout.close.assert_called_once()

