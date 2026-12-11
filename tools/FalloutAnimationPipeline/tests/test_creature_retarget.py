"""Retarget semantics and actual Havok round-trip preservation."""
from pathlib import Path
import copy
import math
import tempfile
import unittest
from unittest.mock import patch

from creature_retarget import compatible_prefix, retarget_clip, retarget_samples
from root_motion import read_root_motion, replace_reference_samples
from validate_hkx import load_reader


def rig():
    return dict(bones=['Root', 'Head'], parents=[-1, 0], reference_pose=[
        dict(translation=[0.,0.,0.],rotation=[0.,0.,0.,1.],scale=[1.,1.,1.]),
        dict(translation=[0.,10.,0.],rotation=[0.,0.,0.,1.],scale=[1.,1.,1.])])


class CreatureRetargetTests(unittest.TestCase):
    def animation(self):
        r=load_reader()
        return r.AnimationData(duration=1.,num_frames=3,num_tracks=2,frame_duration=.5,
            bone_names=['Root','Head'],track_to_bone_indices=[0,1],original_skeleton_name='Root',
            tracks=[r.TrackData(translations=[[0.,0.,0.]]*3,rotations=[[0.,0.,0.,1.]]*3,scales=[[1.,1.,1.]]*3),
                    r.TrackData(translations=[[0.,10.,0.],[0.,11.,0.],[0.,10.,0.]],rotations=[[0.,0.,0.,1.]]*3,scales=[[1.,1.,1.]]*3)],
            annotations=[r.Annotation(time=.5,text='HitFrame')])

    def test_rest_delta_new_bones_and_rotation_basis(self):
        source=rig();target=copy.deepcopy(source)
        target['reference_pose'][1].update(translation=[0.,20.,1.],rotation=[0.,0.,math.sqrt(.5),math.sqrt(.5)])
        target['bones'].append('Tail');target['parents'].append(0);target['reference_pose'].append(copy.deepcopy(source['reference_pose'][1]))
        actual=retarget_samples(self.animation(),source,target)
        self.assertEqual(actual.track_to_bone_indices,[0,1,2])
        self.assertEqual(actual.tracks[1].translations[0],[0.,20.,1.])
        self.assertAlmostEqual(actual.tracks[1].translations[1][0],-1.)
        self.assertEqual(actual.tracks[2].translations,[[0.,10.,0.]]*3)
        self.assertEqual(actual.annotations[0].text,'HitFrame')

    def test_reordered_or_reparented_semantics_refused(self):
        source=rig();target=copy.deepcopy(source);target['bones'].reverse()
        with self.assertRaisesRegex(ValueError,'semantic'):compatible_prefix(source,target)
        target=copy.deepcopy(source);target['parents'][1]=-1
        with self.assertRaises(ValueError):compatible_prefix(source,target)

    def test_invalid_pose_and_binding_refused(self):
        source=rig();target=copy.deepcopy(source);target['reference_pose'][1]['translation'][0]=math.inf
        with self.assertRaises(ValueError):compatible_prefix(source,target)
        animation=self.animation();animation.track_to_bone_indices=[0,0]
        with self.assertRaisesRegex(ValueError,'binding'):retarget_samples(animation,source,source)

    def test_real_binary_preserves_curved_root_motion_and_hit_event(self):
        reader=load_reader();source=rig();target=copy.deepcopy(source);target['reference_pose'][1]['translation'][1]=25.
        with tempfile.TemporaryDirectory() as temporary:
            a,b=Path(temporary)/'a.hkx',Path(temporary)/'b.hkx'
            reader.write_fo4_animation(str(a),self.animation())
            rows=[[0.,0.,0.,0.],[5.,3.,0.,.3],[2.,9.,0.,.8]]
            replace_reference_samples(a,rows)
            proof=retarget_clip(a,b,source,target)
            self.assertTrue(proof['valid'])
            for actual,wanted in zip(read_root_motion(b)['samples'],rows):
                for x,y in zip(actual,wanted):self.assertAlmostEqual(x,y,places=5)
            actual=reader.load_fo4_animation(str(b))
            self.assertEqual(actual.annotations[0].text,'HitFrame')
            self.assertAlmostEqual(actual.tracks[1].translations[0][1],25.,places=4)

    def test_bad_motion_edit_preserves_file(self):
        with tempfile.TemporaryDirectory() as temporary:
            path=Path(temporary)/'a.hkx';load_reader().write_fo4_animation(str(path),self.animation());before=path.read_bytes()
            with self.assertRaises(ValueError):replace_reference_samples(path,[[0.,0.,0.,0.]])
            self.assertEqual(path.read_bytes(),before)

    def test_studio_event_cancellation_precedes_retained_write(self):
        from threading import Event
        from creature_retarget import retarget_retained
        stop=Event();stop.set()
        with tempfile.TemporaryDirectory() as temporary:
            actor=Path(temporary)/'actor';actor.mkdir()
            with patch('creature_retarget.donor_profile',return_value=rig()), patch('creature.actor_files',return_value={'animations/idle.hkx':None}):
                with self.assertRaises(InterruptedError):
                    retarget_retained(dict(donor='molerat',folder=str(actor),results=[]),rig(),stop=stop)
            self.assertEqual(list(actor.iterdir()),[])


if __name__=='__main__':unittest.main()
