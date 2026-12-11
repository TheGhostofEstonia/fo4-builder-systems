import copy,json,struct,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import quest_native as q
import quest_contacts as c
from quest_native_records import Record,TAIL,sub,records,inspect_plugin

class ContactsTests(unittest.TestCase):
    def setUp(self):
        self.b={'schema':1,'plugin':'ContactTest.esp','masters':['Fallout4.esm'],
            'quest':{'editor_id':'ContactTest','title':'Test','priority':80,'type':7,'start_game_enabled':False,'run_once':True},
            'stages':[{'index':20},{'index':100,'complete':True}], 'objectives':[{'index':20,'text':'Talk','targets':[1]}], 'aliases':[],
            'contacts':[{'editor_id':'Elise','name':'Elise','local_id':0x810,'alias':1,'appearance':1,'anchor':2,'offset':[96,0,0],'shared_response':3,'requires_stage':20,'stage':100}]}
        def rec(sig,fid,fields,flags=0,groups=()):return Record(sig,fid,flags,b''.join(sub(k,v) for k,v in fields),TAIL,groups)
        self.donor=rec(b'NPC_',1,[(b'EDID',b'Donor\0'),(b'ACBS',struct.pack('<I',1)+b'\0'*16),(b'OBND',b'\0'*12),(b'VTCK',c.u(5)),(b'RNAM',c.u(6)),(b'CNAM',c.u(7)),(b'HCLF',c.u(8))])
        self.anchor=rec(b'REFR',2,[(b'EDID',b'Anchor\0'),(b'DATA',struct.pack('<6f',-81800,87332,7695,0,0,1))],0x400,((c.u(60).hex(),1),(c.u(4).hex(),6),(c.u(4).hex(),8)))
        self.response=rec(b'INFO',3,[(b'TRDA',b'\0'*20)])
        self.voice=rec(b'VTYP',5,[(b'EDID',b'FemaleEvenToned\0')])
        self.world=rec(b'WRLD',60,[(b'EDID',b'Commonwealth\0')])
        self.cell=rec(b'CELL',4,[(b'DATA',b'\2\0')],0x400)
    def build(self,b=None):
        b=b or self.b;plan,f,a,src=q.scripts_for(b)
        with patch.object(c,'records',return_value=iter([self.donor,self.anchor,self.response,self.cell,self.voice,self.world])), patch.object(c,'voice_files',return_value={'sound/voice/fallout4.esm/femaleeventoned/00000003_0.fuz'}):raw,e=q.assembled(b,plan,f,a)
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/b['plugin'];p.write_bytes(raw);return list(records(p)),inspect_plugin(p),e
    def test_native_conversation_and_placement(self):
        rr,actual,e=self.build(); by={r.signature:r for r in rr}
        self.assertEqual(struct.unpack('<fII',dict(rr[0].subs())[b'HEDR'])[1:],(7,0x814))
        self.assertEqual(actual['aliases'][0]['fill']['form'],0x01000811)
        self.assertLess(rr.index(by[b'ACHR']),rr.index(by[b'QUST']))
        self.assertEqual(by[b'WRLD'].flags,0x4000)
        self.assertEqual(by[b'WRLD'].subs(),[(b'EDID',b'Commonwealth\0')])
        npc=dict(by[b'NPC_'].subs());self.assertEqual(struct.unpack_from('<H',npc[b'ACBS'],14)[0],1)
        self.assertTrue(struct.unpack_from('<I',npc[b'ACBS'])[0]&1);self.assertEqual(npc[b'TPLT'],c.u(1));self.assertNotIn(b'VMAD',npc)
        self.assertEqual(len(npc[b'AIDT']),24)
        info=by[b'INFO'].subs();fields=dict(info)
        self.assertEqual(fields[b'ENAM'],b'\x08\x02\0\0');self.assertEqual(fields[b'TIQS'],b'\xff\xff\x64\0')
        conditions=[v for k,v in info if k==b'CTDA'];self.assertEqual(len(conditions),2)
        self.assertEqual(struct.unpack_from('<H',conditions[0],8)[0],72)
        self.assertEqual(struct.unpack_from('<I',conditions[0],12)[0],0x01000810)
        self.assertEqual(struct.unpack_from('<H',conditions[1],8)[0],58)
        self.assertEqual(struct.unpack_from('<f',conditions[1],4)[0],20)
        self.assertEqual(by[b'INFO'].groups[-2:],((c.u(0x01000800).hex(),10),(c.u(0x01000812).hex(),7)))
        self.assertEqual(by[b'ACHR'].groups[-1],(c.u(4).hex(),8))
        self.assertEqual(struct.unpack('<6f',dict(by[b'ACHR'].subs())[b'DATA'])[:3],(-81704,87332,7695))
    def test_two_contacts_share_cell_and_have_exact_count(self):
        other=copy.deepcopy(self.b['contacts'][0]);other.update(editor_id='Other',local_id=0x820,alias=2)
        self.b['contacts'].append(other);rr,_,_=self.build()
        self.assertEqual(sum(r.signature==b'CELL' for r in rr),1)
        self.assertEqual(struct.unpack('<fII',dict(rr[0].subs())[b'HEDR'])[1],len(rr)-1)
    def test_reject_collisions_missing_stages_and_nonfinite_positions(self):
        for change in ({'local_id':0x800},{'stage':22},{'stage':True},{'offset':[float('nan'),0,0]}):
            b=copy.deepcopy(self.b);b['contacts'][0].update(change)
            with self.assertRaises(ValueError):q.scripts_for(b)
        self.b['contacts'].append(copy.deepcopy(self.b['contacts'][0]))
        with self.assertRaises(ValueError):q.scripts_for(self.b)
    def test_replacement_refuses_stale_files_and_requires_explicit_flag(self):
        rr,actual,_=self.build()
        from quest_native_records import packed,group
        from installation import digest
        # Publication validation is tested separately from native compilation.
        raw=packed(rr[0])+b''.join(group(r.signature,0,packed(r)) for r in rr[1:])
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);bundle=root/'bundle';bundle.mkdir();game=root/'game';(game/'Data').mkdir(parents=True)
            asset=bundle/self.b['plugin'];asset.write_bytes(raw)
            target=game/'Data'/self.b['plugin'];target.write_bytes(raw)
            expected=inspect_plugin(asset)
            (bundle/'blueprint.json').write_bytes(q.json_bytes(self.b))
            (bundle/'expected-native.json').write_bytes(q.json_bytes(expected))
            manifest={'schema':1,'plugin':self.b['plugin'],'quest':'ContactTest','files':{self.b['plugin']:{'source':self.b['plugin'],'sha256':digest(asset)}},'replace_installed':{self.b['plugin']:digest(target)}}
            (bundle/'manifest.json').write_bytes(q.json_bytes(manifest))
            with patch('lighting_lab.session.require_closed'), patch.object(q,'assembled',return_value=(raw,[])), patch.object(q,'check_references'), patch.object(q,'transact',return_value={'receipt':'test'}) as write:
                with self.assertRaisesRegex(ValueError,'both build and publish'):q.publish(bundle,game)
                target.write_bytes(raw+b'changed externally')
                with self.assertRaisesRegex(ValueError,'changed since build'):q.publish(bundle,game,replace_installed=True)
                write.assert_not_called()
                target.write_bytes(raw)
                self.assertTrue(q.publish(bundle,game,replace_installed=True)['ok'])
                self.assertEqual(write.call_args.args[0][target],raw)

    def test_dangling_local_alias_rejected_on_readback(self):
        rr,_,_=self.build();from quest_native_records import packed,group
        # No ACHR exists to fulfill the generated quest alias.
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'ContactTest.esp';p.write_bytes(packed(rr[0])+group(b'QUST',0,packed(next(r for r in rr if r.signature==b'QUST'))))
            with self.assertRaises(ValueError):inspect_plugin(p)

if __name__=='__main__':unittest.main()
