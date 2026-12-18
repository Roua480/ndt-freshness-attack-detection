import io
import unittest
from unittest.mock import Mock, patch
from detector_client import detector_session, DetectorError


class DetectorSessionTests(unittest.TestCase):
    def test_timeout_kills_session_and_rejects_late_response(self):
        proc = Mock(stdin=io.StringIO(), stdout=io.StringIO('{"ready":true}\n{"prediction":1,"attackScore":1}\n'))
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
