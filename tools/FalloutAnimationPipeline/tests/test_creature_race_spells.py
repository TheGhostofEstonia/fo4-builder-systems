"""Race abilities are independent from per-Actor effects; omission retains data."""
from pathlib import Path
import struct
import sys
import unittest

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from creature_record_data import apply_settings,describe_settings,normalize_settings
from game_test.plugin_records import Record,sub,zstr,packed,records


def make(signature,fields):
    return Record(signature,0x1000800,0,b''.join(sub(s,v) for s,v in fields))


class RaceAbilityTests(unittest.TestCase):
    def setUp(self):
        self.race=make(b'RACE',[(b'EDID',zstr('RatRace')),(b'SPCT',struct.pack('<I',2)),
            (b'SPLO',struct.pack('<I',0x3495f)),(b'SPLO',struct.pack('<I',0x1ccda3)),
            (b'WNAM',struct.pack('<I',0x1d813)),(b'DATA',b'opaque-race')])
        self.npc=make(b'NPC_',[(b'EDID',zstr('RatActor')),(b'SPCT',struct.pack('<I',1)),
            (b'SPLO',struct.pack('<I',0x3495f)),(b'FULL',zstr('Rat'))])
        self.lookup={fid:make(b'SPEL',[]) for fid in (0x3495f,0x1ccda3)}

    def test_empty_race_abilities_do_not_clear_actor_spells(self):
        rp,np,attachments=apply_settings(self.race,self.npc,{'race_spells':[]},self.lookup)
        r=Record(b'RACE',self.race.form_id,0,rp)
        self.assertEqual(np,self.npc.payload)
        self.assertEqual(dict(r.subs())[b'SPCT'],bytes(4))
        self.assertNotIn(b'SPLO',dict(r.subs()))
        self.assertEqual([(s,v) for s,v in r.subs() if s not in (b'SPCT',b'SPLO')],
                         [(s,v) for s,v in self.race.subs() if s not in (b'SPCT',b'SPLO')])
        self.assertEqual(attachments[0]['record'],'RACE')
        actual=describe_settings(r,self.npc)
        self.assertEqual(actual['race_spells'],[])
        self.assertEqual(actual['spells'],['0003495F'])

    def test_replacement_omission_and_count_readback(self):
        unchanged=apply_settings(self.race,self.npc,{},self.lookup)
        self.assertEqual(unchanged[:2],(self.race.payload,self.npc.payload))
        rp,np,_=apply_settings(self.race,self.npc,{'race_spells':['001CCDA3'],'spells':[]},self.lookup)
        r=Record(b'RACE',self.race.form_id,0,rp)
        n=Record(b'NPC_',self.npc.form_id,0,np)
        self.assertEqual(dict(r.subs())[b'SPCT'],struct.pack('<I',1))
        self.assertEqual(describe_settings(r,n)['race_spells'],['001CCDA3'])
        self.assertEqual(describe_settings(r,n)['spells'],[])
        self.assertLess([s for s,v in r.subs()].index(b'SPCT'),[s for s,v in r.subs()].index(b'WNAM'))

    def test_type_duplicate_and_boundaries_rejected(self):
        for value in (None,{},True,[True],['01000800'],[0x3495f,0x3495f],[0x1d810],[0x3495f]*513):
            with self.subTest(value=value),self.assertRaises(ValueError):
                normalize_settings({'race_spells':value},self.lookup)

    def test_attack_spell_clears_poison_without_changing_attack_metadata(self):
        import tempfile
        first=bytes(range(8))+struct.pack('<I',0x3495f)+bytes(range(12,44))
        second=bytes(range(44))
        race=make(b'RACE',[(b'EDID',zstr('PoisonRat')),(b'ATKD',first),(b'ATKE',zstr('meleeStart_1')),
            (b'ATKD',second),(b'ATKE',zstr('meleeStart_2')),(b'DATA',b'opaque')])
        rp,np,attachments=apply_settings(race,self.npc,{'attack_spell':None},self.lookup)
        self.assertEqual(np,self.npc.payload)
        with tempfile.TemporaryDirectory() as directory:
            path=Path(directory)/'attack.esp';path.write_bytes(packed(Record(b'RACE',race.form_id,0,rp)))
            changed=next(records(path))
        old=race.subs();new=changed.subs()
        self.assertEqual(len(old),len(new))
        for (sig,a),(other,b) in zip(old,new):
            self.assertEqual(sig,other)
            if sig==b'ATKD':
                self.assertEqual(b[8:12],bytes(4));self.assertEqual((a[:8],a[12:]),(b[:8],b[12:]))
            else:self.assertEqual(a,b)
        self.assertEqual(attachments[0]['record'],'RACE')
        self.assertIsNone(describe_settings(changed,self.npc)['attack_spell'])
        self.assertEqual(apply_settings(race,self.npc,{},self.lookup)[0],race.payload)

    def test_attack_spell_requires_a_typed_spell_and_known_layout(self):
        for value in (0,True,'01000800',[],0x1d810):
            with self.subTest(value=value),self.assertRaises(ValueError):
                normalize_settings({'attack_spell':value},self.lookup)
        race=make(b'RACE',[(b'ATKD',bytes(44)),(b'ATKE',zstr('meleeStart_1'))])
        rp,_,_=apply_settings(race,self.npc,{'attack_spell':'0003495F'},self.lookup)
        self.assertEqual(struct.unpack_from('<I',dict(Record(b'RACE',1,0,rp).subs())[b'ATKD'],8)[0],0x3495f)
        for fields in ([],[(b'ATKD',bytes(43))],[(b'ATKD',bytes(44)),(b'ATKD',bytes(45))]):
            with self.assertRaisesRegex(ValueError,'44-byte'):
                apply_settings(make(b'RACE',fields),self.npc,{'attack_spell':None},self.lookup)


if __name__=='__main__':unittest.main()
