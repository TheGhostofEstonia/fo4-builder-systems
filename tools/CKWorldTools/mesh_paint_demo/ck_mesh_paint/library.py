"""A persistent texture-folder shortcut for the existing layer image slots."""
import json
import hashlib
import struct
import subprocess
import tempfile
from pathlib import Path

import bpy
from bpy.props import EnumProperty, IntProperty, StringProperty
from bpy_extras.io_utils import ImportHelper

CONFIG = Path(__file__).resolve().parents[1] / 'library-settings.json'
CHANNELS = [('COLOR', 'Color', ''), ('ROUGHNESS', 'Roughness', ''),
            ('HEIGHT', 'Height', ''), ('NORMAL', 'Normal', '')]
FIELDS = {'COLOR': 'image', 'ROUGHNESS': 'roughness_image', 'HEIGHT': 'height_image', 'NORMAL': 'normal_image'}


def default_folder():
    if CONFIG.is_file():
        return str(json.loads(CONFIG.read_text(encoding='utf-8-sig'))['folder'])
    return ''


def save_folder(folder):
    path = Path(bpy.path.abspath(folder)).resolve()
    if not path.is_dir():
        raise ValueError('Choose an existing library folder')
    temp = CONFIG.with_suffix('.json.tmp')
    temp.write_text(json.dumps({'folder': str(path)}, indent=2), encoding='utf-8')
    temp.replace(CONFIG)
    return str(path)


def texture_metadata(folder, path):
    manifest = Path(folder) / 'unreal-export.json'
    if not manifest.is_file():
        return {}
    data = json.loads(manifest.read_text(encoding='utf-8-sig'))
    for item in data.get('textures', []):
        if (Path(folder) / item['file']).resolve() == path:
            return item
    return {}


def image_path(path, folder):
    """Keep source DDS lossless; decode formats Blender cannot read faithfully."""
    path = Path(path).resolve()
    if path.suffix.lower() != '.dds':
        return path
    with path.open('rb') as stream:
        header = stream.read(148)
    if len(header) < 128 or header[:4] != b'DDS ':
        raise ValueError('Invalid DDS header')
    dxgi = struct.unpack_from('<I', header, 128)[0] if header[84:88] == b'DX10' and len(header) == 148 else None
    # Blender rejects R8/RGBA16 DDS and truncates R16 DDS to 8 bits. TIFF retains 16 bits.
    if dxgi not in (11, 56, 61):
        return path
    texconv = CONFIG.parents[2] / 'Elric/texconv.exe'
    if not texconv.is_file():
        raise ValueError('This DDS encoding needs the existing Tools/Elric/texconv.exe')
    stat = path.stat()
    key = hashlib.sha256((str(path) + ':' + str(stat.st_size) + ':' + str(stat.st_mtime_ns)).encode()).hexdigest()[:24]
    cache = Path(folder).resolve() / '.blender-cache' / key
    cache.mkdir(parents=True, exist_ok=True)
    high_precision = dxgi in (11, 56)
    suffix = '.tif' if high_precision else '.dds'
    target = cache / (path.stem + suffix)
    if not target.is_file():
        with tempfile.TemporaryDirectory(prefix='decode-', dir=cache) as temporary:
            command = [str(texconv), '-nologo', '-f', 'R16G16B16A16_UNORM' if high_precision else 'B8G8R8A8_UNORM',
                       '-m', '1', '-ft', 'TIF' if high_precision else 'DDS', '-o', temporary, str(path)]
            result = subprocess.run(command, capture_output=True, text=True,
                                    creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
            if result.returncode:
                raise ValueError('DDS decoding failed: ' + result.stderr + result.stdout)
            files = [p for p in Path(temporary).iterdir() if p.suffix.lower() == suffix]
            if len(files) != 1:
                raise ValueError('DDS decoder did not produce one image')
            files[0].replace(target)
    return target


def load_texture(obj, layer_index, filepath, channel, folder):
    from . import build_material, require_idle
    require_idle()
    if not obj or not obj.ckmp.ready or not 0 <= layer_index < len(obj.ckmp.layers):
        raise ValueError('Select a prepared paint layer')
    if obj.ckmp.base_materials and layer_index == 0:
        raise ValueError('Add or select a material above Original surface')
    if channel not in FIELDS:
        raise ValueError('Unknown texture channel')
    path = Path(bpy.path.abspath(str(filepath))).resolve()
    if not path.is_file():
        raise ValueError('Texture file is missing')
    metadata = texture_metadata(folder, path)
    if metadata.get('class', 'Texture2D') != 'Texture2D':
        raise ValueError('Use a 2D texture for painting; cubemaps are environment textures')
    if channel == 'NORMAL' and not obj.ckmp.source_uv:
        raise ValueError('Normal maps require source UVs; use a height map with box projection instead')
    layer = obj.ckmp.layers[layer_index]
    field = FIELDS[channel]
    saved = {name: tuple(getattr(layer, name)) if name == 'color' else getattr(layer, name)
             for name in (field, 'mapping', 'normal_directx', 'color', 'roughness')}
    # Separate image data prevents a data-channel color-space change affecting a source material.
    image = bpy.data.images.load(str(image_path(path, folder)), check_existing=False)
    try:
        image.colorspace_settings.name = 'sRGB' if channel == 'COLOR' and metadata.get('srgb', True) else 'Non-Color'
        # Image loading is lazy; querying dimensions forces decoding before has_data.
        if min(image.size) == 0 or not image.has_data:
            raise ValueError('Blender cannot decode this texture')
        image['ckmp_source_texture'] = str(path)
        setattr(layer, field, image)
        if channel == 'COLOR':
            layer.color = (1, 1, 1, 1)
        elif channel == 'ROUGHNESS':
            layer.roughness = 1
        elif channel == 'NORMAL':
            layer.mapping = 'UV'
            layer.normal_directx = not metadata.get('flip_green_channel', False)
        build_material(obj)
    except Exception:
        for name, value in saved.items():
            setattr(layer, name, value)
        bpy.data.images.remove(image)
        raise
    return image


class CKMP_OT_library_folder(bpy.types.Operator):
    bl_idname = 'ckmp.library_folder'
    bl_label = 'Set Texture Library Folder'
    directory: StringProperty(subtype='DIR_PATH')
    filter_folder: bpy.props.BoolProperty(default=True, options={'HIDDEN'})

    def invoke(self, context, event):
        self.directory = context.scene.ckmp_library_folder
        context.window_manager.fileselect_add(self)
        return {'RUNNING_MODAL'}

    def execute(self, context):
        try:
            context.scene.ckmp_library_folder = save_folder(self.directory)
            self.report({'INFO'}, 'Texture library: ' + context.scene.ckmp_library_folder)
            return {'FINISHED'}
        except Exception as error:
            self.report({'ERROR'}, str(error))
            return {'CANCELLED'}


class CKMP_OT_library_texture(bpy.types.Operator, ImportHelper):
    bl_idname = 'ckmp.library_texture'
    bl_label = 'Load Library Texture'
    bl_options = {'REGISTER', 'UNDO'}
    filename_ext = '.dds'
    filter_glob: StringProperty(default='*.dds;*.png;*.tga;*.exr;*.tif;*.tiff', options={'HIDDEN'})
    channel: EnumProperty(items=CHANNELS, default='COLOR')
    target_name: StringProperty(options={'HIDDEN'})
    layer_index: IntProperty(options={'HIDDEN'})

    def invoke(self, context, event):
        from . import require_idle
        try:
            require_idle()
            folder = Path(bpy.path.abspath(context.scene.ckmp_library_folder))
            if not context.scene.ckmp_library_folder or not folder.is_dir():
                raise ValueError('Set a valid texture library folder first')
            self.target_name = context.object.name
            self.layer_index = context.object.ckmp.layer
            self.filepath = str(folder) + '/'
            context.window_manager.fileselect_add(self)
            return {'RUNNING_MODAL'}
        except Exception as error:
            self.report({'ERROR'}, str(error))
            return {'CANCELLED'}

    def execute(self, context):
        try:
            obj = bpy.data.objects.get(self.target_name) if self.target_name else context.object
            if obj is None:
                raise ValueError('The selected paint object was removed or renamed; select it again')
            index = self.layer_index if self.target_name else obj.ckmp.layer
            load_texture(obj, index, self.filepath, self.channel, context.scene.ckmp_library_folder)
            self.report({'INFO'}, 'Loaded ' + Path(self.filepath).name)
            return {'FINISHED'}
        except Exception as error:
            self.report({'ERROR'}, str(error))
            return {'CANCELLED'}


def draw(layout, context, ready):
    box = layout.box()
    box.label(text='Texture library')
    box.label(text=context.scene.ckmp_library_folder or 'No folder selected')
    box.operator('ckmp.library_folder', icon='FILE_FOLDER')
    if ready:
        row = box.row(align=True)
        for channel, label, _ in CHANNELS:
            row.operator('ckmp.library_texture', text=label).channel = channel


CLASSES = (CKMP_OT_library_folder, CKMP_OT_library_texture)
