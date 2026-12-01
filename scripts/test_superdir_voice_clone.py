import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import superdir_voice_clone as clone


class VoiceCloneTest(unittest.TestCase):
    def state(self, root):
        path = Path(root) / 'job.json'
        path.write_text(json.dumps({
            'id': 'a' * 32, 'ip_id': 3, 'name': '测试音色', 'team_no': '10805876',
            'state': 'queued', 'created_at': '2026-11-16T00:00:00Z',
            'updated_at': '2026-11-16T00:00:00Z'}), encoding='utf-8')
        return path

    def test_run_uploads_once_submits_once_and_waits_for_verified_voice(self):
        with tempfile.TemporaryDirectory() as root:
            state = self.state(root)
            source = Path(root) / 'source.media'
            source.write_bytes(b'sample')
            calls = []

            def api(_client, path, params=None, method='GET'):
                calls.append((method, path))
                if path.endswith('/create'):
                    return {'id': 456}
                if path.endswith('/get'):
                    return {'item': {'id': 456, 'team_id': 57321, 'status': 2}}
                raise AssertionError(path)

            with patch.object(clone, 'prepare', return_value={'training_seconds': 15}), \
                 patch.object(clone, 'candidates', return_value=['token']), \
                 patch.object(clone, 'connect', return_value=(object(), {'team_id': 57321}, [])), \
                 patch.object(clone, 'upload', return_value='oid-1') as upload, \
                 patch.object(clone, 'api', side_effect=api):
                result = clone.run(source, state, '10805876', '测试音色', 'a' * 32, sleep=lambda _: None)

            self.assertEqual(result['state'], 'success')
            self.assertEqual(result['remote_id'], 456)
            self.assertEqual(upload.call_count, 1)
            self.assertEqual(calls.count(('POST', '/member/digital_person/voice_cloning/create')), 1)

    def test_unknown_submission_is_not_retried(self):
        with tempfile.TemporaryDirectory() as root:
            state = self.state(root)
            source = Path(root) / 'source.media'
            source.write_bytes(b'sample')
            with patch.object(clone, 'prepare', return_value={}), \
                 patch.object(clone, 'candidates', return_value=['token']), \
                 patch.object(clone, 'connect', return_value=(object(), {'team_id': 57321}, [])), \
                 patch.object(clone, 'upload', return_value='oid-1'), \
                 patch.object(clone, 'api', side_effect=clone.CheckError('写请求可能已受理')):
                with self.assertRaises(clone.CheckError):
                    clone.run(source, state, '10805876', '测试音色', 'a' * 32, sleep=lambda _: None)
            saved = json.loads(state.read_text(encoding='utf-8'))
            self.assertEqual(saved['state'], 'submitting')

    def test_training_timeout_is_terminal_and_keeps_remote_id(self):
        with tempfile.TemporaryDirectory() as root:
            state = self.state(root)
            source = Path(root) / 'source.media'
            source.write_bytes(b'sample')

            def api(_client, path, params=None, method='GET'):
                if path.endswith('/create'):
                    return {'id': 456}
                if path.endswith('/get'):
                    return {'item': {'id': 456, 'team_id': 57321, 'status': 1}}
                raise AssertionError(path)

            with patch.object(clone, 'prepare', return_value={}), \
                 patch.object(clone, 'candidates', return_value=['token']), \
                 patch.object(clone, 'connect', return_value=(object(), {'team_id': 57321}, [])), \
                 patch.object(clone, 'upload', return_value='oid-1'), \
                 patch.object(clone, 'api', side_effect=api):
                result = clone.run(source, state, '10805876', '测试音色', 'a' * 32, sleep=lambda _: None)

            self.assertEqual(result['state'], 'unknown')
            self.assertEqual(result['remote_id'], 456)
            self.assertIn('不会重复提交', result['error'])
            self.assertEqual(state.stat().st_mode & 0o777, 0o600)

    def test_poll_failure_after_create_is_unknown_not_failed(self):
        with tempfile.TemporaryDirectory() as root:
            state = self.state(root)
            source = Path(root) / 'source.media'
            source.write_bytes(b'sample')

            def api(_client, path, params=None, method='GET'):
                if path.endswith('/create'):
                    return {'id': 456}
                if path.endswith('/get'):
                    raise clone.CheckError('transient provider detail must not persist')
                raise AssertionError(path)

            args = ['superdir_voice_clone.py', '--source', str(source), '--state', str(state),
                    '--team-no', '10805876', '--name', '测试音色', '--job-id', 'a' * 32]
            with patch('sys.argv', args), \
                 patch.object(clone, 'prepare', return_value={}), \
                 patch.object(clone, 'candidates', return_value=['token']), \
                 patch.object(clone, 'connect', return_value=(object(), {'team_id': 57321}, [])), \
                 patch.object(clone, 'upload', return_value='oid-1'), \
                 patch.object(clone, 'api', side_effect=api):
                self.assertEqual(clone.main(), 1)

            saved = json.loads(state.read_text(encoding='utf-8'))
            self.assertEqual(saved['state'], 'unknown')
            self.assertEqual(saved['remote_id'], 456)
            self.assertNotIn('provider detail', saved['error'])


if __name__ == '__main__':
    unittest.main()
