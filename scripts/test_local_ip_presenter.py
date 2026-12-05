import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from local_ip_presenter import render_stable
from local_ip_voice_style import instruction_for

ROOT=Path(__file__).resolve().parent.parent
class PresenterTest(unittest.TestCase):
    def test_generation_passes_immutable_inputs_and_reuses_completed_inference(self):
        with tempfile.TemporaryDirectory(dir=ROOT/'.local') as temp:
            folder=Path(temp);calls=[]
            def run(cmd,**kw):
                calls.append(cmd);work=folder/'presenter-work'
                (work/'presenter.mp4').write_bytes(b'video')
                (work/'media.json').write_text(json.dumps(dict(duration=17,reset_times=[0,8,16])))
            with patch('local_ip_presenter.stabilize',return_value={'frames':425}):
                for _ in range(2):render_stable(folder,dict(seed=43,steps=5,prompt='test'),17,run,str,lambda *a:None)
            self.assertEqual(len(calls),1)
            config=json.loads((folder/'presenter-work/input.json').read_text())
            self.assertEqual(config['audio'],str(folder/'speech.wav'))
            self.assertEqual(config['image'],str(folder/'portrait.png'))
            self.assertEqual(config['reset_seconds'],8)
            self.assertEqual(json.loads((folder/'presenter-settings.json').read_text())['reset_times'],[0,8,16])
    def test_rejects_wrong_duration_from_resumed_inference(self):
        with tempfile.TemporaryDirectory(dir=ROOT/'.local') as temp:
            folder=Path(temp);work=folder/'presenter-work';work.mkdir()
            (work/'presenter.mp4').write_bytes(b'video')
            (work/'media.json').write_text(json.dumps(dict(duration=30,reset_times=[0,8,16,24])))
            with self.assertRaises(ValueError):render_stable(folder,{},17,None,str,lambda *a:None)
    def test_voice_matches_approved_prompts(self):
        cases=[('投流，自然流就掉了？','请用略快的语速，自然地反问。'),('这话我听得太多了。','请用略快的语速，略带感慨地说。'),('先记住一句话。','请用略快的语速，认真强调重点。'),('它会放大优势。','请用略快的语速，自然地讲解。')]
        for text,instruction in cases:self.assertEqual(instruction_for(text),instruction)
        self.assertEqual(instruction_for('any','custom'),'custom')
if __name__=='__main__':unittest.main()
