from pathlib import Path
import sys
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'reference' / 'pynifly-29.1.0'))
import io_scene_nifly.nif.collision as collision
original = collision.CollisionHandler.export_collision_object
def debug(self, target, coll):
    print('DEBUG COLLISION', target.name, coll.name, dict(coll.items()),
          'already written', bool(self.objs_written.find_blend(coll)))
    result = original(self, target, coll)
    pair = self.objs_written.find_blend(target)
    print('DEBUG AFTER', pair.nifnode.id, pair.nifnode.blockname,
          pair.nifnode.properties.collisionID,
          pair.nifnode.collision_object)
    return result
collision.CollisionHandler.export_collision_object = debug
exec(compile((ROOT / 'tests' / 'blender_smoke.py').read_text(),
             str(ROOT / 'tests' / 'blender_smoke.py'), 'exec'))
