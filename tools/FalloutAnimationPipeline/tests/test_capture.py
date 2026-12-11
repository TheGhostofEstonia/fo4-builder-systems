import copy,json,math,sys,tempfile,unittest
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
import capture

def fixture(count=31):
 frames=[]
 for i in range(count):
  t=i/30;p=[[0,-.05,1.6] for _ in range(33)]
  for index,value in {0:[0,-.08,1.65],11:[-.22,0,1.45],12:[.22,0,1.45],23:[-.12,0,.95],24:[.12,0,.95],25:[-.12,0,.5],26:[.12,0,.5],27:[-.12,0,.08],28:[.12,0,.08],29:[-.12,-.08,.03],30:[.12,-.08,.03],31:[-.12,.15,.03],32:[.12,.15,.03],13:[-.43,0,1.2],14:[.43,0,1.2],15:[-.6,.08,1.1],16:[.6,.08,1.1],17:[-.64,.13,1.1],19:[-.62,.17,1.1],18:[.64,.13,1.1],20:[.62,.17,1.1]}.items():p[index]=value
  p[15][2]+=.16*math.sin(t*3)+(.01 if i%2 else -.01);p[17][2]=p[19][2]=p[15][2]
  frames.append({'time_s':t,'landmarks':p})
 return {'version':1,'coordinate_space':'blender_z_up','frames':frames}

class CaptureTests(unittest.TestCase):
 def test_invalid_geometry_time_confidence_and_space_rejected(self):
  p=fixture()
  for mutate in (lambda d:d.update(coordinate_space='pixels'),lambda d:d['frames'][1].update(time_s=0),lambda d:d['frames'][0]['landmarks'].__setitem__(0,[math.nan,0,0]),lambda d:d['frames'][0]['landmarks'].__setitem__(23,d['frames'][0]['landmarks'][24])):
   bad=copy.deepcopy(p);mutate(bad)
   with self.assertRaises(ValueError):capture.validate(bad)
  bad=fixture();bad['frames'][0]['landmarks'][15]={'x':0,'y':0,'z':0,'visibility':.1}
  with self.assertRaisesRegex(ValueError,'occluded'):capture.validate(bad)
 def test_resample_and_cleanup_preserve_clock_reduce_jitter(self):
  raw=capture.resample(capture.validate(fixture()),60);processed=capture.clean(raw)
  self.assertEqual(len(raw['frames']),61);self.assertEqual(raw['frames'][-1]['time_s'],1)
  a,b=capture.metrics(raw),capture.metrics(processed)
  self.assertLess(b['joint_acceleration_rms_m_s2'],a['joint_acceleration_rms_m_s2'])
  self.assertEqual(a['seconds'],b['seconds']);self.assertEqual(processed['root_motion'],'in_place')
 def test_mediapipe_coordinates_are_rotated_not_mirrored(self):
  p=fixture();p['coordinate_space']='mediapipe_world';v=p['frames'][0]['landmarks'][11][:];out=capture.validate(p)
  self.assertEqual(out['frames'][0]['landmarks'][11],[v[0],v[2],-v[1]])
 def test_missing_model_never_downloads(self):
  with tempfile.TemporaryDirectory() as d:
   p=Path(d)/'clip.mp4';p.write_bytes(b'not video')
   with self.assertRaisesRegex(ValueError,'nothing is downloaded'):capture.from_video(p,None)
 def test_real_fbx_hct_validation_and_skinned_preview(self):
  out=ROOT/'test-output/remaining-capture';out.mkdir(parents=True,exist_ok=True);source=out/'gesture.landmarks.json';source.write_text(json.dumps(fixture()),encoding='utf-8')
  result=capture.capture(source,out/'Gesture.hkx',overwrite=True,preview=True,emit=lambda _:None)
  self.assertTrue(result['quality']['valid'] if 'valid' in result['quality'] else Path(result['output']).is_file())
  self.assertTrue(Path(result['preview']).is_file());self.assertEqual(result['rig']['bone_count'],len(json.loads((ROOT/'profiles/human_third.json').read_text())['bones']))
  self.assertLess(result['after']['joint_acceleration_rms_m_s2'],result['before']['joint_acceleration_rms_m_s2'])
  self.assertFalse(result['gameplay_verified'])
if __name__=='__main__':unittest.main()
