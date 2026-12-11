"""Loop the native water mesh's rippling normal field independently of the clock."""
import io
from nifgen.formats.nif import classes

def animate(codec,path):
    doc=codec.from_stream(io.BytesIO(path.read_bytes()))
    for shape in [b for b in doc.blocks if type(b).__name__=='BSTriShape']:
        shader=shape.shader_property
        ctrl=classes.BSLightingShaderPropertyFloatController(doc)
        ctrl.target=shader;ctrl.flags=8;ctrl.frequency=1;ctrl.start_time=0;ctrl.stop_time=4
        ctrl.controlled_variable=22
        interp=classes.NiFloatInterpolator(doc);data=classes.NiFloatData(doc)
        interp.data=data;ctrl.interpolator=interp
        curve=data.data;curve.num_keys=2;curve.interpolation=1;curve.reset_field('keys')
        for key,(t,u) in zip(curve.keys,[(0,0),(4,-1)]):key.time=t;key.value=u
        shader.controller=ctrl
    flags=classes.BSXFlags(doc);flags.name='BSX';flags.integer_data=1
    doc.roots[0].add_extra_data(flags)
    stream=io.BytesIO();codec.to_stream(doc,stream);path.write_bytes(stream.getvalue())
