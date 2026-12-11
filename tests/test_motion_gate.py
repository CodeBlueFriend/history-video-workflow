import hashlib,json,tempfile,unittest
from pathlib import Path
from history_workflow.motion_gate import require_motion_gate

class MotionGateTests(unittest.TestCase):
 def test_rejects_missing_stale_jitter_and_tampered_samples(self):
  with tempfile.TemporaryDirectory()as d:
   root=Path(d);p=root/'gate.json'
   with self.assertRaises(ValueError):require_motion_gate(p,'key',root)
   rows=[]
   for i in range(4):
    for phase in ['start','middle','end']:
     name=f'IMG{i:03}';clip=root/f'{name}_preflight_{phase}.mp4';clip.write_bytes(b'sample')
     rows.append(dict(scene=name,phase=phase,frames=90,minimum_tracked_points=100,p95_residual_px=.01,p95_jitter_px=.02,pass_=True,clip_sha256=hashlib.sha256(b'sample').hexdigest()))
     rows[-1]['pass']=rows[-1].pop('pass_')
   data={'pass':True,'fingerprint':'key','samples':rows};p.write_text(json.dumps(data))
   self.assertTrue(require_motion_gate(p,'key',root)['pass'])
   with self.assertRaises(ValueError):require_motion_gate(p,'new-inputs',root)
   rows[0]['p95_jitter_px']=1.1;p.write_text(json.dumps(data))
   with self.assertRaises(ValueError):require_motion_gate(p,'key',root)
   rows[0]['p95_jitter_px']=.02;p.write_text(json.dumps(data));clip.write_bytes(b'changed')
   with self.assertRaises(ValueError):require_motion_gate(p,'key',root)
