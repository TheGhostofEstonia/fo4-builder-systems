"""Verify lab plugin hierarchy, object links, script binding, and staged assets."""
import json
import hashlib
from pathlib import Path
import struct
import unittest
from plugin_records import records, packed


class LabTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.output=Path(__file__).parent/'staging'
        cls.plugin=cls.output/'FAPAnimationLab.esp'
        cls.all=list(records(cls.plugin))
        cls.by_id={r.form_id:r for r in cls.all}

    def test_plugin_has_only_vanilla_master(self):
        masters=[d.rstrip(b'\0') for s,d in self.all[0].subs() if s==b'MAST']
        self.assertEqual(masters,[b'Fallout4.esm'])
        self.assertTrue(all(r.form_id>>24==1 for r in self.all[1:]))

    def test_cell_interior_hierarchy_and_coc(self):
        cell=self.by_id[0x01000800]
        self.assertEqual(cell.editor_id,'FAPAnimationLab')
        self.assertTrue(struct.unpack('<H',dict(cell.subs())[b'DATA'])[0]&1)
        marker=self.by_id[0x01000804]
        self.assertEqual(dict(marker.subs())[b'NAME'],struct.pack('<I',0x32))
        self.assertIn(('00080001',6),marker.groups)
        self.assertIn(('00080001',8),marker.groups)

    def test_actor_and_dynamic_idle_links(self):
        actor=self.by_id[0x01000803]
        self.assertEqual(dict(actor.subs())[b'NAME'],struct.pack('<I',0x01000801))
        self.assertTrue(actor.flags&0x400)
        idle=dict(self.by_id[0x01000802].subs())
        self.assertEqual(idle[b'ENAM'],b'dyn_ActivationLoop\0')
        self.assertEqual(idle[b'GNAM'],b'Actors\\Character\\Animations\\FAPLab\\FAPDemo.hkx\0')
        self.assertEqual(idle[b'ANAM'],b'\0'*8)

    def test_script_vmad_form_reference(self):
        vmad=dict(self.by_id[0x01000801].subs())[b'VMAD']
        self.assertEqual(struct.unpack_from('<HHH',vmad),(6,2,1))
        cursor=6
        length,=struct.unpack_from('<H',vmad,cursor);cursor+=2
        self.assertEqual(vmad[cursor:cursor+length],b'FAPLabNPC');cursor+=length
        self.assertEqual(vmad[cursor],0);cursor+=1
        self.assertEqual(struct.unpack_from('<H',vmad,cursor)[0],1);cursor+=2
        length,=struct.unpack_from('<H',vmad,cursor);cursor+=2
        self.assertEqual(vmad[cursor:cursor+length],b'DemoIdle');cursor+=length
        self.assertEqual(vmad[cursor:cursor+2],b'\x01\x01');cursor+=2
        self.assertEqual(struct.unpack_from('<HhI',vmad,cursor),(0,-1,0x01000802))
        self.assertEqual(cursor+8,len(vmad))

    def test_compiled_script_and_manifest(self):
        pex=self.output/'FAPLabNPC.pex'
        self.assertEqual(pex.read_bytes()[:4],bytes.fromhex('dec057fa'))
        manifest=json.loads((self.output/'manifest.json').read_text())
        self.assertEqual(manifest['records'],len(self.all)-1)
        log=(self.output/'papyrus-compile.log').read_text()
        self.assertIn('Compilation succeeded',log)

    def test_female_dancer_has_separate_idle_and_persistent_placement(self):
        npc=dict(self.by_id[0x01000805].subs())
        self.assertEqual(npc[b'FULL'],b'Dance Test Actor\0')
        self.assertTrue(struct.unpack_from('<I',npc[b'ACBS'])[0]&1)
        self.assertEqual(struct.unpack_from('<H',npc[b'ACBS'],14)[0],0)
        binding=npc[b'VMAD']
        self.assertIn(b'FAPLabDancer',binding)
        self.assertIn(b'DanceIdle',binding)
        self.assertEqual(struct.unpack_from('<HhI',binding,len(binding)-8),(0,-1,0x01000806))
        idle=dict(self.by_id[0x01000806].subs())
        self.assertEqual(idle[b'GNAM'],b'Actors\\Character\\Animations\\FAPLab\\FAPDance.hkx\0')
        self.assertEqual(idle[b'ENAM'],b'dyn_ActivationLoop\0')
        actor=self.by_id[0x01000807];fields=dict(actor.subs())
        self.assertEqual(fields[b'NAME'],struct.pack('<I',0x01000805))
        self.assertTrue(actor.flags&0x400)
        self.assertIn(('00080001',8),actor.groups)
        x,y,z,*_=struct.unpack('<6f',fields[b'DATA'])
        self.assertGreater(x,150);self.assertEqual((y,z),(100,4))
        self.assertEqual((self.output/'FAPLabDancer.pex').read_bytes()[:4],bytes.fromhex('dec057fa'))

    def test_staged_release_and_room_visibility_are_intact(self):
        # The installed ESP is user-editable and now contains FAPtraintest.
        # It is not a valid immutable baseline for the original staged lab.
        # Source-preservation tests live in tests/test_studio.py and exercise
        # staging, publication and HKX-only updates against edited source bytes.
        manifest=json.loads((self.output/'manifest.json').read_text())
        self.assertEqual(hashlib.sha256(self.plugin.read_bytes()).hexdigest(),manifest['sha256'])
        self.assertEqual(len(self.all)-1,manifest['records'])
        cell=dict(self.by_id[0x01000800].subs())
        self.assertIn(b'VISI',cell);self.assertIn(b'XPRI',cell)


if __name__=='__main__':
    unittest.main()
