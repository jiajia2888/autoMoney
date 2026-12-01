import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import superdir_generate as gen


class GenerationTests(unittest.TestCase):
    def test_download_retries_are_bounded_and_manual_retry_never_uses_auth(self):
        self.job.update(state='video_ready', video_url='https://mno-01.superdir.cn:9020/video.mp4', compose_id=169921)
        gen.save(self.path, self.job)
        with patch.object(gen, 'connect') as connect, patch.object(gen, 'download', side_effect=gen.CheckError('媒体连接失败')) as download:
            for attempt in range(1, 6):
                now = attempt * 1000
                with patch.object(gen.time, 'time', return_value=now):
                    result = gen.advance(self.path)
                    self.assertEqual(result['download_attempts'], attempt)
                    self.assertEqual(result['download_retry_at'], now + 15 * 2 ** min(attempt - 1, 3))
                    gen.advance(self.path)
                    self.assertEqual(download.call_count, attempt)
            self.assertTrue(result['download_paused'])
            with patch.object(gen.time, 'time', return_value=100000):
                gen.advance(self.path)
            self.assertEqual(download.call_count, 5)
            connect.assert_not_called()
        (self.path.parent / 'retry-download').touch()
        def download_file(url, dest):
            dest.write_bytes(b'validated-mp4')
        with patch.object(gen, 'connect') as connect, patch.object(gen, 'download', side_effect=download_file), patch.object(gen, 'verify', return_value={'duration': 27.44}):
            result = gen.advance(self.path)
        self.assertEqual(result['state'], 'success')
        self.assertEqual(result['compose_id'], 169921)
        self.assertEqual(result['download_attempts'], 1)
        self.assertNotIn('error', result)
        self.assertFalse((self.path.parent / 'retry-download').exists())
        self.assertEqual((self.path.parent / 'output.mp4').read_bytes(), b'validated-mp4')
        connect.assert_not_called()

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name) / 'jobs' / '3' / 'test-job' / 'job.json'
        self.path.parent.mkdir(parents=True)
        self.job = dict(state='new', team_no='10805876', voice_id=21114, avatar_id=338662,
                        text='第一句。第二句也必须完整读出。', speed=1, order_id='fixed-order')
        gen.save(self.path,self.job)

    def test_full_text_contract_and_durable_before_write(self):
        def api(client,path,params=None,method='GET'):
            if path.endswith('team/current'): return {'item':{'id':57321,'tid':'tid'}}
            if path.endswith('model/info'):return {'item':{'team_id':57321,'status':2,'audit_status':2}}
            if path.endswith('tts_sys/info'):return dict(id=21114,code='speaker',platform_id=8,params='{}')
            self.assertEqual(json.loads(self.path.read_text())['state'],'tts_submitting')
            self.assertEqual(params['data']['text'],self.job['text'])
            tts=params['data']['tts']
            self.assertEqual(tts['text'],self.job['text'])
            self.assertEqual(tts['speed'],50)
            self.assertEqual(tts['language'],'zh')
            self.assertEqual(params['task_type'],1006)
            return {'task_no':'one-paid-task'}
        with patch.object(gen,'candidates',return_value=[]), patch.object(gen,'connect',return_value=(object(),{'team_id':57321},[])),patch.object(gen,'paged',return_value=[{'id':21114,'team_id':57321,'status':2}]),patch.object(gen,'api',side_effect=api):
            result=gen.advance(self.path)
        self.assertEqual(result['state'],'tts_waiting')
        self.assertEqual(result['tts_create']['task_no'],'one-paid-task')

    def test_uncertain_write_never_resubmits(self):
        for state in ['tts_submitting','compose_submitting','photo_submitting','video_model_submitting']:
            self.job['state']=state;gen.save(self.path,self.job)
            with patch.object(gen,'connect') as connect:
                self.assertEqual(gen.advance(self.path)['state'],state)
                connect.assert_not_called()

    def test_photo_creation_preserves_source_and_never_uses_old_avatar(self):
        from PIL import Image
        import superdir_photo
        self.job.update(image_id=25, ip_name='达总', id='a'*32, avatar_id=0)
        gen.save(self.path,self.job)
        Image.new('RGB',(100,140),'red').save(self.path.parent/'source.png')
        calls=[]
        def api(client,path,params=None,method='GET'):
            calls.append(path)
            if path.endswith('team/current'):return {'item':{'id':57321}}
            self.assertTrue(path.endswith('create_photo'))
            self.assertEqual(params['img_oid'],'selected-photo-oid')
            self.assertEqual(json.loads(self.path.read_text())['state'],'photo_submitting')
            return {'id':350691}
        class Client:
            def data(self,*args):return {'items':[{'id':159746,'name':'达总'}]}
        with patch.object(gen,'candidates',return_value=[]),patch.object(gen,'connect',return_value=(Client(),{'team_id':57321},[])),patch.object(gen,'api',side_effect=api),patch.object(superdir_photo,'upload',return_value='selected-photo-oid'):
            result=gen.advance(self.path)
        self.assertEqual(result['state'],'photo_waiting')
        self.assertEqual(result['photo_model_id'],350691)
        self.assertNotIn('/member/digital_person/model/info',calls)
        with Image.open(self.path.parent/'prepared.png') as im:
            self.assertEqual(im.size,(1080,1920))
            self.assertEqual(im.getpixel((540,960)),(255,0,0))

    def test_unsafe_media_address_is_rejected(self):
        with self.assertRaises(gen.CheckError):gen.download('http://127.0.0.1/private',self.path)

    def test_missing_photo_group_created_then_reused_by_next_job(self):
        import superdir_photo
        self.job.update(image_id=25, ip_name='徐晶说', id='a'*32, avatar_id=0)
        (self.path.parent/'source.png').write_bytes(b'image')
        groups = []; writes = []
        class Client:
            def data(self, *args): return {'items': groups}
        def api(client, path, params=None, method='GET'):
            if path.endswith('team/current'): return {'item': {'id':57321}}
            writes.append(path)
            if path.endswith('group/create'):
                self.assertEqual(params, {'name':'徐晶说'})
                groups.append({'id':42,'name':'徐晶说'})
                return {}
            self.assertEqual(params['group_id'],42)
            return {'id':350691}
        with patch.object(gen,'candidates',return_value=[]), patch.object(gen,'connect',return_value=(Client(),{'team_id':57321},[])), patch.object(gen,'api',side_effect=api), patch.object(superdir_photo,'prepare',return_value='sha'), patch.object(superdir_photo,'upload',return_value='oid'):
            for index in range(2):
                if index:
                    self.path = self.path.parent.parent / 'second-job' / 'job.json'
                    self.path.parent.mkdir()
                    self.job['id'] = 'b'*32
                    (self.path.parent/'source.png').write_bytes(b'second-image')
                gen.save(self.path,self.job)
                self.assertEqual(gen.advance(self.path)['state'],'photo_waiting')
        self.assertEqual(writes.count('/member/digital_person/group/create'),1)

    def test_team_mismatch_stops_before_group_creation(self):
        self.job.update(image_id=25, ip_name='徐晶说')
        gen.save(self.path,self.job)
        with patch.object(gen,'candidates',return_value=[]), patch.object(gen,'connect',return_value=(object(),{'team_id':57321},[])), patch.object(gen,'api',return_value={'item':{'id':999}}) as api:
            with self.assertRaisesRegex(gen.CheckError,'团队与目标不一致'):
                gen.advance(self.path)
        self.assertEqual(api.call_count,1)

    def test_compose_converts_tts_milliseconds_to_seconds_before_billing(self):
        self.job.update(state='audio_ready',tts_result={'object':{'oid':'audio-oid','duration':9456}})
        gen.save(self.path,self.job)
        def api(client,path,params=None,method='GET'):
            if path.endswith('team/current'):return {'item':{'id':57321}}
            if path.endswith('model/info'):return {'item':{'id':338662,'team_id':57321,'status':2,'audit_status':2}}
            self.assertEqual(path,'/member/digital_person/video/compose')
            self.assertEqual(params['duration'],9.456)
            self.assertEqual(json.loads(self.path.read_text())['state'],'compose_submitting')
            return {'id':123}
        with patch.object(gen,'candidates',return_value=[]),patch.object(gen,'connect',return_value=(object(),{'team_id':57321},[])),patch.object(gen,'api',side_effect=api):
            result=gen.advance(self.path)
        self.assertEqual(result['state'],'composing')
        self.assertEqual(result['compose_id'],123)

    def test_invalid_compose_duration_never_submits(self):
        for duration in [-1,True,float('nan'),float('inf'),'9456']:
            self.job.update(state='audio_ready',tts_result={'object':{'oid':'audio-oid','duration':duration}})
            gen.save(self.path,self.job)
            with patch.object(gen,'candidates',return_value=[]),patch.object(gen,'connect',return_value=(object(),{'team_id':57321},[])),patch.object(gen,'api',return_value={'item':{'id':57321}}) as api:
                with self.assertRaisesRegex(gen.CheckError,'时长无效'):
                    gen.advance(self.path)
                self.assertEqual(api.call_count,1)

    def test_success_requires_audio_and_video(self):
        import subprocess
        response=subprocess.CompletedProcess([],0,stdout=json.dumps({'streams':[{'codec_type':'video'}],'format':{'duration':'15'}}).encode())
        with patch.object(gen.subprocess,'run',return_value=response),self.assertRaises(gen.CheckError):gen.verify(self.path)

if __name__=='__main__': unittest.main()
