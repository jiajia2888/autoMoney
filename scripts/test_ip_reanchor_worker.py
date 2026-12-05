import math
import unittest
from ip_reanchor_worker import plan_resets


class ResetPlanTests(unittest.TestCase):
    def test_coverage_and_source_resets(self):
        for duration in (.01,1.96,7.99,8,8.01,16,30):
            with self.subTest(duration=duration):
                timeline=plan_resets(duration)
                emitted=0
                for seg in timeline:
                    self.assertEqual(seg['output_start'],emitted)
                    self.assertEqual(seg['start']+seg['trim'],emitted)
                    self.assertEqual(seg['reset'],emitted%200==0)
                    if seg['reset']:self.assertEqual(seg['trim'],0)
                    self.assertLessEqual(seg['inference'],49)
                    self.assertEqual(seg['inference']%4,1)
                    self.assertGreaterEqual(seg['inference'],seg['trim']+seg['keep'])
                    emitted+=seg['keep']
                self.assertEqual(emitted,math.ceil(duration*25))
        self.assertEqual([s['output_start']/25 for s in plan_resets(30) if s['reset']],[0,8,16,24])


if __name__=='__main__':unittest.main()
