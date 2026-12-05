import unittest
from local_ip_animation import split_text, validate_plan, local_scene


class SemanticPlanTests(unittest.TestCase):
    def test_source_order_and_coverage(self):
        text='先看入口。再看渠道！最后看数据？'
        parts=split_text(text)
        self.assertEqual(''.join(parts),text)
        plan={'scenes':[local_scene(t,i) for i,t in enumerate(parts)]}
        validate_plan(plan,len(parts))
        plan['scenes'].reverse()
        with self.assertRaises(ValueError):validate_plan(plan,len(parts))

    def test_unknown_animation_rejected(self):
        scene=local_scene('不同渠道要分开分析。',0)
        self.assertEqual(scene['animation_id'],'channels')
        scene['animation_id']='arbitrary_code'
        with self.assertRaises(ValueError):validate_plan({'scenes':[scene]},1)


if __name__=='__main__':unittest.main()
