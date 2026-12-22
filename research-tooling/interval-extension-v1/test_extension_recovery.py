import unittest
from extension_recovery_contract import recovery_state,TARGET,REASON
class RecoveryTests(unittest.TestCase):
    def events(self):
        return [dict(kind='trial_started',trialId=TARGET,attemptId='a01'),dict(kind='trial_finished',trialId=TARGET,attemptId='a01',valid=True,resultSha256='hash'),dict(kind='trial_audit_failed',trialId=TARGET,attemptId='a01',reason=REASON,originalResultSha256='hash'),dict(kind='replacement_authorized',trialId=TARGET,failedAttemptId='a01',replacementAttemptId='a02',failedResultSha256='hash')]
    def rows(self):return [dict(trialId=TARGET)]
    def test_authorized_replacement_and_evidence_preserved(self):
        e=self.events();s=recovery_state(e,self.rows());self.assertEqual(s['replacements'],{TARGET:'a02'});self.assertEqual(s['historicalInvalidAttempts'],1);self.assertTrue(e[1]['valid']);self.assertEqual(len(e),4)
    def test_a02_completion(self):
        e=self.events()+[dict(kind='trial_started',trialId=TARGET,attemptId='a02'),dict(kind='trial_finished',trialId=TARGET,attemptId='a02',valid=True,resultSha256='new')]
        self.assertEqual(recovery_state(e,self.rows())['valid'],{TARGET})
    def test_audited_original_cannot_be_replaced(self):
        e=self.events();e.insert(2,dict(kind='trial_audited',trialId=TARGET,attemptId='a01'))
        with self.assertRaises(ValueError):recovery_state(e,self.rows())
    def test_unrelated_replacement_rejected(self):
        e=self.events();e[-1]['trialId']='other'
        with self.assertRaises(ValueError):recovery_state(e,self.rows())
    def test_tampered_result_reference_rejected(self):
        e=self.events();e[2]['originalResultSha256']='wrong'
        with self.assertRaises(ValueError):recovery_state(e,self.rows())
    def test_wrong_reason_rejected(self):
        e=self.events();e[2]['reason']='missed detection'
        with self.assertRaises(ValueError):recovery_state(e,self.rows())
if __name__=='__main__':unittest.main(verbosity=2)
