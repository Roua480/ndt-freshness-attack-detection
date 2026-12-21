"""No network experiments: exact approved V2 authorization and legacy safeguards."""
import copy,json,hashlib,unittest
from unittest.mock import patch
from revised_workload_contract import manifest,LIMITS
from collection_contract import digest,authorize_trial,validate_frozen_contract
from corrected_collection import validate_authorization,APPROVED_SHA,WINDOWS


def fixture():
    doc=manifest('prospective')
    auth=dict(schema='eece499-corrected-authorization-v2',fullCollectionAuthorized=True,
        manifestSha256=APPROVED_SHA,manifestCanonicalSha256=digest(doc),
        detectorEnabled=False,resourceStops=LIMITS,
        categoryCounts=dict.fromkeys(('normal','slow','low','medium','high'),12),
        splitCounts=dict(train=30,validation=15,test=15),candidatesSeconds=WINDOWS,
        outputName='prospective-v2-raw',order=[r['trialId'] for r in doc['trials']])
    return doc,auth


class CorrectedCollectionTests(unittest.TestCase):
    def test_approved_bytes_and_exact_order(self):
        doc,auth=fixture()
        self.assertEqual(hashlib.sha256((json.dumps(doc,indent=2,allow_nan=False)+'\n').encode()).hexdigest(),APPROVED_SHA)
        self.assertEqual(validate_frozen_contract(doc,auth),auth)
        self.assertEqual(len(auth['order']),60)

    def test_full_execution_requires_separate_authorization(self):
        doc,auth=fixture();identity=doc['trials'][0]['trialId']
        with self.assertRaises(ValueError):authorize_trial(doc,identity,execute=True)
        self.assertEqual(authorize_trial(doc,identity,execute=True,frozen_contract=auth),doc['trials'][0])

    def test_mutated_authorization_rejected(self):
        for key,value in (('fullCollectionAuthorized',False),('manifestSha256','0'*64),
            ('detectorEnabled',True),('outputName','prospective-v1-raw'),('splitCounts',dict(train=60)),
            ('resourceStops',dict(minimumFreeDiskBytes=0)),('order',[]),('candidatesSeconds',[6])):
            doc,auth=fixture();auth=copy.deepcopy(auth);auth[key]=value
            with self.assertRaises(ValueError):validate_authorization(doc,auth)

    def test_pilots_and_changed_parameters_never_authorized(self):
        doc,auth=fixture()
        with self.assertRaises(ValueError):validate_authorization(manifest('pilot'),auth)
        for key,value in (('connections',11),('seed',123),('split','test'),('durationSeconds',60)):
            bad=copy.deepcopy(doc);bad['trials'][0][key]=value
            with self.assertRaises(ValueError):validate_authorization(bad,auth)

    def test_heldout_identities_and_counts_preserved(self):
        from collections import Counter
        doc,_=fixture();rows=doc['trials']
        self.assertEqual(Counter(r['split'] for r in rows),dict(train=30,validation=15,test=15))
        self.assertEqual(len({r['trialId'] for r in rows}),60)
        for split in ('train','validation','test'):
            slow={r['connections'] for r in rows if r['category']=='slow' and r['split']==split}
            attack={r['connections'] for r in rows if r['mode']=='attack' and r['split']==split}
            self.assertEqual(slow,attack);self.assertEqual(slow,{2,6,10})

    def test_v1_authorization_unaffected(self):
        from prospective_batch import frozen_inputs,ROOT
        doc,sha,auth,order=frozen_inputs(ROOT)
        self.assertEqual(validate_frozen_contract(doc,auth),auth)
        wrong=copy.deepcopy(auth);wrong['splitCounts']={}
        with self.assertRaises(ValueError):validate_frozen_contract(doc,wrong)

    def test_v2_batch_boundary_pause_and_resume_skips_completed_trial(self):
        import tempfile,io
        from pathlib import Path
        from contextlib import ExitStack
        from prospective_batch import run_batch,Ledger,completed
        from prospective_collect import reserve_attempt,write_new
        doc,auth=fixture()
        inputs=(doc,APPROVED_SHA,auth,dict(trialIds=auth['order']))
        calls=[]
        class Watch:
            failure=None
            def __init__(self,path,*args):self.path=path
            def __enter__(self):self.path.write_text('{"fixture":true}\n');return self
            def __exit__(self,*args):pass
        with tempfile.TemporaryDirectory() as td:
            base=Path(td);code=base/'code';code.mkdir();out=base/'prospective-v2-raw'
            def execute(root,document,sha,spec,output,attempt,frozen_contract):
                calls.append(spec['trialId'])
                path=reserve_attempt(output,document,sha,spec,attempt)
                write_new(path/'unit-fixture.json',dict(testOnly=True))
                if len(calls)==1:(output/'STOP_AFTER_TRIAL').touch()
                return 0
            with ExitStack() as contexts:
                for item in [patch('prospective_batch.source_revision',return_value='fixture-commit'),
                    patch('prospective_batch.preflight',return_value={}),patch('prospective_batch.ResourceWatch',Watch),
                    patch('prospective_batch.execute_pilot',side_effect=execute),
                    patch('prospective_batch.audit_attempt',return_value={'valid':True}),
                    patch('prospective_batch.audit_resources',return_value={}),
                    patch('prospective_batch.process_conflicts',return_value=([],[])),
                    patch('prospective_batch.seal_trial'),patch('prospective_batch.audit_dataset'),
                    patch('sys.stdout',new=io.StringIO())]:
                    contexts.enter_context(item)
                self.assertEqual(run_batch(code,out,'fixture-commit',prepared_inputs=inputs),2)
                self.assertEqual(len(completed(Ledger(out/'ledger'))),1)
                (out/'STOP_AFTER_TRIAL').unlink()
                self.assertEqual(run_batch(code,out,'fixture-commit',prepared_inputs=inputs),0)
                self.assertEqual(calls,auth['order'])
                self.assertEqual(len(completed(Ledger(out/'ledger'))),60)
                calls.clear()
                self.assertEqual(run_batch(code,out,'fixture-commit',prepared_inputs=inputs),0)
                self.assertEqual(calls,[])
