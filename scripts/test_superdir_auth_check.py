import io
import json
import unittest

import superdir_auth_check as check


class Response(io.BytesIO):
    status = 200


class SuperdirAuthTest(unittest.TestCase):
    def client(self, payload):
        def opener(req, timeout):
            self.assertEqual(req.method, 'GET')
            self.assertTrue(req.full_url.startswith('https://api.superdir.cn/'))
            return Response(json.dumps(payload).encode())
        return check.Client('test-only-token', opener=opener)

    def test_http_200_is_not_auth_success(self):
        for code in (4011, 4012, 4017):
            with self.subTest(code=code), self.assertRaises(check.CheckError):
                self.client({'code': code, 'message': 'not authenticated'}).data('/member/team/list')

    def test_missing_or_wrong_type_business_code_is_rejected(self):
        for body in ({'data': []}, {'code': '0'}, {'code': False}):
            with self.subTest(body=body), self.assertRaises(check.CheckError):
                self.client(body).data('/member/team/list')

    def test_expired_candidates_and_foreign_team_never_bind(self):
        payloads = {
            'stale': {'code': 4017},
            'wrong-team': {'code': 0, 'data': {'items': [{'id': 2, 'team_no': 999}]}},
            'current': {'code': 0, 'data': {'items': [{'id': 1, 'team_no': 123}]}},
        }
        client, team, rejected = check.connect(list(payloads), '123', factory=lambda token: self.client(payloads[token]))
        self.assertEqual(team['id'], 1)
        self.assertEqual(len(rejected), 2)
        with self.assertRaises(check.CheckError):
            check.connect(['stale', 'wrong-team'], '123', factory=lambda token: self.client(payloads[token]))

    def test_unknown_errors_are_not_treated_as_stale_login(self):
        with self.assertRaisesRegex(check.CheckError, '业务失败'):
            check.connect(['current'], '123', factory=lambda token: self.client({'code': 5030}))

    def test_billable_routes_are_not_allowed(self):
        for path in ('/member/digital_person/video/compose', '/member/digital_person/model/create_photo'):
            with self.assertRaisesRegex(check.CheckError, '只读'):
                self.client({'code': 0}).get(path)

    def test_repeated_pagination_is_rejected(self):
        client = self.client({'code': 0, 'data': {'items': [{'id': 1}], 'total': 5}})
        with self.assertRaisesRegex(check.CheckError, '重复'):
            check.paged(client, '/member/digital_person/model/page')

    def test_resource_team_uses_business_id_not_membership_id(self):
        team = {'id': 127072, 'team_id': 57321}
        check.verify_resource_teams(team, [{'team_id': 57321}, {'id': 9}])
        with self.assertRaises(check.CheckError):
            check.verify_resource_teams(team, [{'team_id': 127072}])
        with self.assertRaises(check.CheckError):
            check.verify_resource_teams({'id': 127072}, [])

    def test_catalog_exposes_all_verified_team_voices_not_only_ip_name_matches(self):
        team = {'team_no': 10805876, 'team_id': 57321}
        voices = [
            {'id': 1, 'name': '达总声音', 'status': 2, 'team_id': 57321},
            {'id': 2, 'name': '通用女声', 'status': 2, 'team_id': 57321},
        ]
        payload = check.catalog_payload(team, [], voices, [], '徐晶说')
        self.assertEqual([item['id'] for item in payload['voices']], [1, 2])
        self.assertEqual(payload['voice_name_matches'], [])

    def test_catalog_models_carry_type_so_video_and_photo_avatars_differ(self):
        team = {'team_no': 10805876, 'team_id': 57321}
        groups = [{'id': 9, 'name': '徐晶说', 'model_count': 2}]
        models = [{'id': 1, 'name': '直播_1', 'group_id': 9, 'type': 3, 'status': 2, 'audit_status': 2},
                  {'id': 2, 'name': '照片', 'group_id': 9, 'type': 5, 'status': 2, 'audit_status': 2}]
        payload = check.catalog_payload(team, groups, [], models, '徐晶说')
        self.assertEqual([(m['id'], m['type']) for m in payload['ip_models']], [(1, 3), (2, 5)])

    def test_session_header_is_never_forwarded_by_redirect(self):
        self.assertIsNone(check.NoRedirect().redirect_request(None, None, 302, 'redirect', {}, 'https://another.example/'))

    def test_arbitrary_server_message_does_not_leak(self):
        try:
            self.client({'code': 4017, 'message': 'private-test-marker'}).data('/member/team/list')
        except check.CheckError as exc:
            self.assertNotIn('private-test-marker', str(exc))
        else:
            self.fail('expected error')


if __name__ == '__main__':
    unittest.main()

class SessionOnlyTest(unittest.TestCase):
    def test_session_check_reads_only_verified_team(self):
        from unittest.mock import patch
        team={'team_no':'123','team_id':9}
        with patch.object(check, 'candidates', return_value=['private']), patch.object(check, 'connect', return_value=(None,team,[])):
            result=check.session_check('123')
        self.assertTrue(result['authenticated'])
        self.assertEqual(result['team_id'],9)
        self.assertNotIn('voices',result)
        self.assertNotIn('ip_models',result)

    def test_session_check_rejects_missing_business_team(self):
        from unittest.mock import patch
        with patch.object(check, 'candidates', return_value=['private']), patch.object(check, 'connect', return_value=(None,{'team_no':'123'},[])):
            with self.assertRaises(check.CheckError):
                check.session_check('123')

    def test_session_cli_skips_catalog_and_negative_probes(self):
        from unittest.mock import patch
        with patch('sys.argv', ['superdir_auth_check.py','--team-no','123','--session-only']), patch.object(check,'session_check',return_value={'authenticated':True,'team_no':'123','team_id':9}) as verify, patch.object(check,'Client', side_effect=AssertionError('full catalog path called')), patch('sys.stdout',new_callable=io.StringIO) as output:
            self.assertEqual(check.main(),0)
            verify.assert_called_once_with('123')
            self.assertEqual(json.loads(output.getvalue())['team_id'],9)
