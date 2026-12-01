import hashlib
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import superdir_video as video
from superdir_generate import save
from superdir_auth_check import CheckError


class VideoTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name)/'production'
        self.path=self.root/'jobs'/'1'/('a'*32)/'job.json';self.path.parent.mkdir(parents=True)
        source=self.path.parent/'source-video.mp4';source.write_bytes(b'immutable-video')
        self.job=dict(id='a'*32,ip_id=1,ip_name='达总',state='new',source_video_sha=hashlib.sha256(source.read_bytes()).hexdigest())
        self.team={'team_id':57321}
        class Client:
            def data(self,*args):return {'items':[{'id':42,'name':'达总'}]}
        self.client=Client()

    def test_one_training_model_reused_across_copies(self):
        calls=[]
        def api(client,path,params=None,method='GET'):
            calls.append(path)
            if path.endswith('create_fast'):
                self.assertEqual(params['training_video_oid'],'video-oid')
                self.assertEqual(json.loads(self.path.read_text())['state'],'video_model_submitting')
                return {'id':123}
            return {'item':dict(id=123,type=2,team_id=57321,status=2,audit_status=2)}
        with patch.object(video,'prepare',return_value={'looped':True}),patch.object(video,'upload',return_value='video-oid') as upload:
            one=video.advance(self.path,self.job,self.client,self.team,api,save)
            self.assertEqual(one['avatar_id'],123)
            second=dict(self.job,state='new',id='b'*32)
            two=video.advance(self.path,second,self.client,self.team,api,save)
            self.assertEqual(two['state'],'video_model_ready')
            self.assertEqual(upload.call_count,1)
        self.assertEqual(calls.count('/member/digital_person/model/create_fast'),1)

    def test_unknown_training_blocks_all_duplicate_submissions(self):
        def api(*args,**kwargs):raise CheckError('network result unknown')
        with patch.object(video,'prepare',return_value={}),patch.object(video,'upload',return_value='oid'):
            with self.assertRaises(CheckError):video.advance(self.path,self.job,self.client,self.team,api,save)
        another=dict(self.job,state='new')
        with patch.object(video,'upload') as upload,patch.object(video,'prepare') as prepare:
            result=video.advance(self.path,another,self.client,self.team,api,save)
            self.assertEqual(result['state'],'video_model_submitting');upload.assert_not_called();prepare.assert_not_called()

    def test_current_fast_model_type_three_is_ready_and_reused(self):
        calls=[]
        def api(client,path,params=None,method='GET'):
            calls.append(path)
            if path.endswith('create_fast'):return {'id':353194}
            return {'item':dict(id=353194,type=3,team_id=57321,status=2,audit_status=2)}
        with patch.object(video,'prepare',return_value={}),patch.object(video,'upload',return_value='oid'):
            result=video.advance(self.path,self.job,self.client,self.team,api,save)
            self.assertEqual(result['state'],'video_model_ready')
            self.assertEqual(result['avatar_id'],353194)
            video.advance(self.path,dict(self.job,state='new'),self.client,self.team,api,save)
        self.assertEqual(calls.count('/member/digital_person/model/create_fast'),1)

    def test_accepted_submission_survives_poll_failure(self):
        def api(client,path,params=None,method='GET'):
            if path.endswith('create_fast'):return {'id':353194}
            raise CheckError('query temporarily failed')
        with patch.object(video,'prepare',return_value={}),patch.object(video,'upload',return_value='oid'):
            with self.assertRaises(CheckError):video.advance(self.path,self.job,self.client,self.team,api,save)
        self.assertEqual(json.loads(self.path.read_text())['state'],'video_model_waiting')

    def test_photo_and_unrelated_model_ids_are_rejected(self):
        for model_id,model_type in [(123,5),(999,3)]:
            with self.subTest(model_id=model_id,model_type=model_type):
                def api(client,path,params=None,method='GET'):
                    if path.endswith('create_fast'):return {'id':123}
                    return {'item':dict(id=model_id,type=model_type,team_id=57321,status=2,audit_status=2)}
                with patch.object(video,'prepare',return_value={}),patch.object(video,'upload',return_value='oid'):
                    with self.assertRaises(CheckError):video.advance(self.path,self.job,self.client,self.team,api,save)

    def test_snapshot_tampering_rejected_before_upload(self):
        (self.path.parent/'source-video.mp4').write_bytes(b'changed')
        with patch.object(video,'upload') as upload:
            with self.assertRaises(CheckError):video.advance(self.path,self.job,self.client,self.team,None,save)
            upload.assert_not_called()

    def test_wrong_team_model_rejected(self):
        def api(client,path,params=None,method='GET'):
            if path.endswith('create_fast'):return {'id':123}
            return {'item':dict(id=123,type=2,team_id=999,status=2,audit_status=2)}
        with patch.object(video,'prepare',return_value={}),patch.object(video,'upload',return_value='oid'):
            with self.assertRaises(CheckError):video.advance(self.path,self.job,self.client,self.team,api,save)

if __name__=='__main__':unittest.main()
