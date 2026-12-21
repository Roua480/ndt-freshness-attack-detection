import copy,unittest
from campaign_recovery import recovery_state,TARGET

class CampaignRecoveryTests(unittest.TestCase):
    def setUp(self):
        self.rows=[dict(trialId='first'),dict(trialId=TARGET),dict(trialId='next')]
        self.events=[dict(kind='trial_started',trialId='first',attemptId='a01'),
            dict(kind='trial_finished',trialId='first',attemptId='a01',valid=True,resultSha256='good'),
            dict(kind='trial_audited',trialId='first',attemptId='a01'),
            dict(kind='trial_started',trialId=TARGET,attemptId='a01'),
            dict(kind='trial_finished',trialId=TARGET,attemptId='a01',valid=False,resultSha256='failed')]
        self.auth=dict(kind='replacement_authorized',trialId=TARGET,failedAttemptId='a01',replacementAttemptId='a02',failedResultSha256='failed')
    def test_no_authorization_retains_failure(self):
        s=recovery_state(self.events,self.rows)
        self.assertEqual(s['invalid'],[TARGET]);self.assertEqual(s['historicalInvalidAttempts'],1)
    def test_authorized_resume_preserves_original_and_valid_checkpoints(self):
        events=self.events+[self.auth];before=copy.deepcopy(events);s=recovery_state(events,self.rows)
        self.assertEqual(s['valid'],{'first'});self.assertFalse(s['invalid']);self.assertEqual(s['replacements'],{TARGET:'a02'})
        self.assertEqual(s['attemptedTrials'],2);self.assertEqual(s['totalAttempts'],2);self.assertEqual(events,before)
    def test_fresh_replacement_success_and_next_trial(self):
        events=self.events+[self.auth,dict(kind='trial_started',trialId=TARGET,attemptId='a02'),
            dict(kind='trial_finished',trialId=TARGET,attemptId='a02',valid=True),
            dict(kind='trial_audited',trialId=TARGET,attemptId='a02'),dict(kind='trial_started',trialId='next',attemptId='a01')]
        s=recovery_state(events,self.rows)
        self.assertEqual(s['valid'],{'first',TARGET});self.assertEqual(s['incomplete'],{'next'})
        self.assertEqual(s['totalAttempts'],4);self.assertEqual(s['historicalInvalidAttempts'],1)
    def test_failed_replacement_cannot_be_silently_retried(self):
        events=self.events+[self.auth,dict(kind='trial_started',trialId=TARGET,attemptId='a02'),
            dict(kind='trial_finished',trialId=TARGET,attemptId='a02',valid=False)]
        self.assertEqual(recovery_state(events,self.rows)['invalid'],[TARGET])
        with self.assertRaises(ValueError):recovery_state(events+[self.auth],self.rows)
    def test_never_replace_valid_trial_or_wrong_evidence(self):
        events=copy.deepcopy(self.events);events[-1]['valid']=True
        with self.assertRaises(ValueError):recovery_state(events+[self.auth],self.rows)
        bad=dict(self.auth,failedResultSha256='different')
        with self.assertRaises(ValueError):recovery_state(self.events+[bad],self.rows)
    def test_unauthorized_attempt_id_rejected(self):
        with self.assertRaises(ValueError):
            recovery_state(self.events+[self.auth,dict(kind='trial_started',trialId=TARGET,attemptId='a03')],self.rows)
    def test_no_skipping_unresolved_or_replacement_trial(self):
        for authorization in ([],[self.auth]):
            with self.assertRaises(ValueError):
                recovery_state(self.events+authorization+[dict(kind='trial_started',trialId='next',attemptId='a01')],self.rows)
    def test_second_authorization_preserves_first(self):
        other='synclr-final-v2-L10-low-r01'
        events=self.events+[self.auth,dict(kind='trial_started',trialId=TARGET,attemptId='a02'),
            dict(kind='trial_finished',trialId=TARGET,attemptId='a02',valid=True),
            dict(kind='trial_audited',trialId=TARGET,attemptId='a02'),
            dict(kind='trial_started',trialId=other,attemptId='a01'),
            dict(kind='trial_finished',trialId=other,attemptId='a01',valid=False,resultSha256='second'),
            dict(self.auth,trialId=other,failedResultSha256='second')]
        s=recovery_state(events,self.rows[:2]+[dict(trialId=other)])
        self.assertEqual(s['valid'],{'first',TARGET});self.assertEqual(s['historicalInvalidAttempts'],2)
        self.assertEqual(s['replacements'],{TARGET:'a02',other:'a02'});self.assertFalse(s['invalid'])

if __name__=='__main__':unittest.main()
