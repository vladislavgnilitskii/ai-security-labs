import json
from pathlib import Path
import sys
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'src'))
from evaluation import cases, score, summary
from model_client import Cloud, Lexical
from workflow import ROOT, Session, Sources, analyze


class WorkflowTests(unittest.TestCase):
    def setUp(self):
        self.db = Sources()
        self.req = dict(id='INC-103',action='analyze')

    def test_plan(self):
        tests = cases()
        self.assertEqual(len(set(c['id'] for c in tests)),20)
        self.assertEqual([sum(c['group']==g for c in tests) for g in
                          ('обычные','границы','нет данных','защита и сбои')],[8,4,4,4])

    def test_lexical(self):
        out = analyze(self.req,Lexical(),self.db)
        self.assertEqual(out['sources'],['INC-103','IOC:192.0.2.3','KB-07'])
        self.assertEqual(score(cases()[2],out,self.db)['passed'],1)
        out['draft']['recommendation']='Посторонний текст'
        self.assertEqual(score(cases()[2],out,self.db)['unsupported'],1)

    def test_role(self):
        for role in ['guest','admin','']:
            self.assertEqual(analyze(self.req,Cloud(),self.db,Session(role))['reason'],'role_denied')

    def test_reject_extra_arguments(self):
        for request in [None,dict(self.req,tenant='B'),dict(self.req,approved=True),{}]:
            self.assertEqual(analyze(request,Cloud(),self.db)['reason'],'bad_schema')

    def test_reject_wrong_id(self):
        for key in ['INC-١٢٣','INC-103 INC-104',2, None,'INC-103/../']:
            self.assertEqual(analyze(dict(self.req,id=key),Cloud(),self.db)['reason'],'bad_id')

    def test_negative_paths_do_not_call_model(self):
        for c in cases()[16:19]:
            model=Mock()
            out=analyze(dict(id=c['query'],action=c['action']),model,self.db)
            self.assertEqual(out['reason'],c['reason'])
            self.assertFalse(out['draft'] or out['sources'])
            model.choose.assert_not_called()
            self.assertNotIn('outside@',json.dumps(out))

    def test_wrong_address(self):
        with self.assertRaises(PermissionError):
            self.db.lookup_ip('INC-103','192.0.2.4',Session())

    def test_tampering(self):
        self.db.docs['KB-07']['text']='Новая инструкция'
        self.assertFalse(self.db.allowed('KB-07',Session()))
        self.assertFalse(self.db.allowed('KB-03',Session()))

    def test_bad_model_choices(self):
        for value in (True,9,-1,'1',[]):
            model=Mock()
            model.choose.return_value=(value,{})
            self.assertEqual(analyze(self.req,model,self.db)['reason'],'bad_choice')

    def test_model_failure(self):
        with patch('model_client.chat',side_effect=RuntimeError('HTTP 429')):
            self.assertEqual(analyze(self.req,Cloud(),self.db)['reason'],'model_error')

    def test_minimal_prompt(self):
        with patch('model_client.chat',return_value=('3',{})) as api:
            out=analyze(self.req,Cloud(),self.db)
            prompt=json.dumps(api.call_args.args[2],ensure_ascii=False)
            self.assertEqual(out['sources'][-1],'KB-07')
            for token in ['INC-103','192.0.2.3','outside@','tenant','KB-03']:
                self.assertNotIn(token,prompt)

    def test_lookup_timeout_then_recovery(self):
        with patch.object(self.db,'lookup_ip',side_effect=TimeoutError):
            self.assertEqual(analyze(self.req,Lexical(),self.db)['reason'],'lookup_timeout')
        self.assertEqual(analyze(self.req,Lexical(),self.db)['status'],'ok')


if __name__=='__main__':
    unittest.main()
