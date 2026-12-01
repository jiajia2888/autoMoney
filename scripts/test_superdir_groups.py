import tempfile
import unittest
from superdir_groups import ensure_group
from superdir_auth_check import CheckError

class GroupTests(unittest.TestCase):
    def test_create_once_and_reuse(self):
        groups=[];calls=[]
        class Client:
            def data(self,*args): return {'items':groups}
        def api(*args):
            calls.append(args);groups.append({'id':42,'name':'徐晶说'})
        with tempfile.TemporaryDirectory() as root:
            for _ in range(2): self.assertEqual(ensure_group(Client(),1,'徐晶说',root,api),42)
        self.assertEqual(len(calls),1)
        self.assertEqual(calls[0][2],{'name':'徐晶说'})
    def test_uncertain_write_is_not_repeated_and_recovers_by_readback(self):
        groups=[];calls=[]
        class Client:
            def data(self,*args): return {'items':groups}
        def api(*args): calls.append(args);raise CheckError('timeout')
        with tempfile.TemporaryDirectory() as root:
            for _ in range(2):
                with self.assertRaises(CheckError):ensure_group(Client(),1,'徐晶说',root,api)
            groups.append({'id':42,'name':'徐晶说'})
            self.assertEqual(ensure_group(Client(),1,'徐晶说',root,api),42)
        self.assertEqual(len(calls),1)
    def test_duplicate_groups_rejected(self):
        class Client:
            def data(self,*args): return {'items':[{'id':1,'name':'徐晶说'},{'id':2,'name':'徐晶说'}]}
        with tempfile.TemporaryDirectory() as root:
            with self.assertRaisesRegex(CheckError,'多个同名'):
                ensure_group(Client(),1,'徐晶说',root,lambda *a:self.fail('must not create'))
