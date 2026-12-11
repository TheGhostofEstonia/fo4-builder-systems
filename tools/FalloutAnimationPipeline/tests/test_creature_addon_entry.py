"""Blender entry-point contract without launching Blender, CK or the game."""
from copy import deepcopy
import importlib.util
import json
from pathlib import Path
import sys
import tempfile
from types import ModuleType,SimpleNamespace
import unittest
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
import creature_authoring
import creature_project
from game_test.plugin_records import Record,sub,zstr


def addon_module():
    bpy=ModuleType('bpy');props=ModuleType('bpy.props')
    bpy.types=SimpleNamespace(**{name:type(name,(),{}) for name in ('PropertyGroup','Operator','Panel','UIList','Action','Object')})
    for name in ('StringProperty','BoolProperty','EnumProperty','FloatProperty','PointerProperty','CollectionProperty','IntProperty'):
        setattr(props,name,lambda **kwargs:kwargs)
    bpy.props=props
    spec=importlib.util.spec_from_file_location('creature_addon_entry_fixture',ROOT/'blender_addon/fap_animation_studio/__init__.py')
    module=importlib.util.module_from_spec(spec)
    with patch.dict(sys.modules,{'bpy':bpy,'bpy.props':props}):spec.loader.exec_module(module)
    return module


class Layout:
    def __init__(self):self.properties=[];self.operators=[]
    def prop(self,settings,name,**kwargs):self.properties.append(name)
    def operator(self,name,**kwargs):self.operators.append(name);return SimpleNamespace()
    def row(self,**kwargs):return self
    def box(self,**kwargs):return self
    def label(self,**kwargs):pass
    def template_list(self,*args,**kwargs):pass


class CreatureAddonEntryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):cls.addon=addon_module()
    def setUp(self):
        self.temporary=tempfile.TemporaryDirectory();self.folder=Path(self.temporary.name)
        self.settings=SimpleNamespace(creature_id='NewAnimal',creature_name='New animal',creature_mode='NEW',creature_ai='hostile',
            creature_donor='dogmeat',creature_race='00012345',creature_npc='00012346',creature_advanced=False,status='Idle',
            creature_actions=[{'clip':'Bite','enabled':True},{'clip':'Unused','enabled':False}])
        self.lookup={int(fid,16):Record(b'AVIF',int(fid,16),0,sub('EDID',zstr(name))) for name,fid in creature_authoring.STAT_FIELDS.items()}
        self.lookup[0x106c2f]=Record(b'FACT',0x106c2f,0,sub('EDID',zstr('PlayerEnemyFaction')))
    def tearDown(self):self.temporary.cleanup()
    def create(self,path=None):
        with patch('creature_authoring._lookup',return_value=self.lookup):
            return self.addon.create_creature_project(self.settings,path or self.folder/'NewAnimal.creature.json')
    def test_new_ground_project_has_ai_physics_and_editable_animation_roles(self):
        before=deepcopy(vars(self.settings));path=self.folder/'NewAnimal.creature.json';self.create(path)
        saved=creature_project.read_project(path);recipe=json.loads((path.parent/saved['behavior']).read_text())
        self.assertEqual(saved['physics'],'physics.json');self.assertEqual(saved['donor'],creature_project.DEFAULT_DONOR)
        self.assertEqual(saved['data']['ai']['aggression'],2);self.assertEqual(saved['data']['spells'],[])
        self.assertEqual([row['role'] for row in recipe['clips']],['idle','walk'])
        for row in recipe['clips']:
            self.assertEqual(((path.parent/saved['behavior']).parent/row['source']).resolve(),(path.parent/'animations'/(row['role']+'.fbx')).resolve())
        self.assertEqual(vars(self.settings),before);self.assertFalse((path.parent/saved['physics']).exists())
    def test_reused_graph_preserves_old_donor_choices(self):
        self.settings.creature_mode='REUSE';saved=self.create()
        self.assertEqual(saved['donor'],dict(folder='dogmeat',race='00012345',npc='00012346'))
        self.assertNotIn('behavior',saved);self.assertNotIn('physics',saved)
    def test_missing_new_property_uses_legacy_creation_contract(self):
        del self.settings.creature_mode;saved=self.create()
        self.assertNotIn('behavior',saved);self.assertEqual(saved['donor']['folder'],'dogmeat')
    def test_existing_recipe_or_project_is_preserved(self):
        recipe=self.folder/'behavior/creature-behavior.json';recipe.parent.mkdir();recipe.write_text('Authored externally')
        with self.assertRaises(FileExistsError):self.create()
        self.assertEqual(recipe.read_text(),'Authored externally');self.assertFalse((self.folder/'NewAnimal.creature.json').exists())
        recipe.unlink();path=self.folder/'NewAnimal.creature.json';path.write_text('User project')
        with self.assertRaises(FileExistsError):self.create(path)
        self.assertEqual(path.read_text(),'User project');self.assertFalse(recipe.exists())
    def test_authoring_inside_live_data_is_refused_before_writing(self):
        with patch('pipeline.game_directory',return_value=self.folder):
            with self.assertRaisesRegex(ValueError,'outside live game Data'):self.create(self.folder/'Data/NewAnimal.creature.json')
        self.assertFalse((self.folder/'Data').exists())
    def test_new_creation_default_and_collapsed_advanced_formids(self):
        self.assertEqual(self.addon.FAPSettings.__annotations__['creature_mode']['default'],'NEW')
        panel=self.addon.FAPCreaturePanel();panel.layout=Layout();context=SimpleNamespace(scene=SimpleNamespace(fap_studio=self.settings))
        panel.draw(context)
        self.assertIn('creature_ai',panel.layout.properties);self.assertNotIn('creature_race',panel.layout.properties)
        self.settings.creature_mode='REUSE';panel.layout=Layout();panel.draw(context)
        self.assertNotIn('creature_race',panel.layout.properties)
        self.settings.creature_advanced=True;panel.layout=Layout();panel.draw(context)
        self.assertIn('creature_race',panel.layout.properties);self.assertIn('creature_npc',panel.layout.properties)


if __name__=='__main__':unittest.main()
