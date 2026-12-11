"""Versioned Fallout texture/BGSM bundles from editable Blender materials."""
import hashlib,json,os,re,shutil,tempfile
from pathlib import Path
import bpy
import numpy as np
from . import bake,core,map_controls,map_tools,fo4_material,image_io,nif_export

GAME_DATA=Path(r'D:\SteamLibrary\steamapps\common\Fallout 4\Data')
DEFAULT_NAMESPACE='000UPT'


def asset_namespace(settings):
    namespace=fo4_material.texture_path(settings.texture_folder)
    if not namespace or namespace=='TextureWorkshop':return DEFAULT_NAMESPACE
    if namespace.lower()=='000upt' or namespace.lower().startswith('000upt/'):return namespace
    return DEFAULT_NAMESPACE+'/'+namespace


def texture_directory(settings):
    return GAME_DATA/'Textures'/asset_namespace(settings)/stem(settings.asset_name)


def finish_export(final,settings,verb='Exported'):
    """Publish runtime files only; archive old authoring files after NIF delivery."""
    final=Path(final)
    root=GAME_DATA.resolve()
    if not root.is_dir():raise ValueError('Fallout Data folder is unavailable. The completed bundle is saved at '+str(final))
    namespace=asset_namespace(settings);name=stem(settings.asset_name)
    manifest=final/'manifest.json'
    report=json.loads(manifest.read_text()) if manifest.exists() else {}
    files=[(p,p.relative_to(final/'Data')) for p in (final/'Data').rglob('*')
           if p.is_file() and p.suffix.lower() in {'.dds','.bgsm','.nif'}]
    files.extend((p,Path('Textures')/namespace/name/p.name) for p in final.glob('*.dds'))
    if not files:raise ValueError('No game textures or meshes were produced: '+str(final))
    mesh_relative=Path('Meshes')/namespace/name/(name+'.nif')
    has_mesh=any(relative==mesh_relative for _,relative in files)
    if report.get('mesh_object') and not has_mesh:
        raise ValueError('The mesh bundle has no completed Fallout NIF. Bake again with the updated exporter.')
    pending=[];installed=[];retired=[];legacy=[]
    try:
        # Retire only the two authoring files previously installed by this tool.
        # Their verified backups remain in the new versioned bundle.
        if has_mesh:
            for filename in (name+'.fbx','baked_mesh.blend'):
                target=root/mesh_relative.parent/filename
                if not target.resolve().is_relative_to(root):raise ValueError('Mesh path leaves Fallout Data.')
                if target.is_file():
                    backup=final/'PreviousGameFiles'/mesh_relative.parent/filename
                    backup.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(target,backup)
                    if file_hash(target)!=file_hash(backup):raise OSError('Source backup verification failed: '+str(target))
                    legacy.append((target,backup))
        for source,relative in files:
            target=root/relative
            if not target.resolve().is_relative_to(root):raise ValueError('Export path leaves the Fallout Data folder.')
            target.parent.mkdir(parents=True,exist_ok=True)
            backup=None
            if target.exists():
                backup=final/'PreviousGameFiles'/relative;backup.parent.mkdir(parents=True,exist_ok=True)
                shutil.copy2(target,backup)
            fd,temporary=tempfile.mkstemp(prefix='.tw-',suffix=target.suffix,dir=target.parent);os.close(fd)
            temporary=Path(temporary);pending.append((temporary,target,backup))
            shutil.copy2(source,temporary)
        for temporary,target,backup in pending:
            os.replace(temporary,target);installed.append((target,backup))
        for target,backup in legacy:
            target.unlink();retired.append((target,backup))
        report['installed_files']=[str(p) for p,_ in installed]
        report['game_data_folder']=str(root)
        report['archived_authoring_files']=[{'original':str(p),'backup':str(b)} for p,b in retired]
        temporary_manifest=manifest.with_suffix('.tmp')
        temporary_manifest.write_text(json.dumps(report,indent=2),encoding='utf-8')
        os.replace(temporary_manifest,manifest)
    except (OSError,ValueError) as error:
        failures=[]
        for target,backup in reversed(retired):
            try:shutil.copy2(backup,target)
            except OSError:failures.append(str(target))
        for target,backup in reversed(installed):
            try:
                if backup:shutil.copy2(backup,target)
                else:target.unlink(missing_ok=True)
            except OSError:failures.append(str(target))
        detail='; could not restore: '+', '.join(failures) if failures else '; installed files rolled back'
        raise OSError('Game-folder export failed'+detail+'. Bundle and backups: '+str(final)) from error
    finally:
        for temporary,_,_ in pending:temporary.unlink(missing_ok=True)
    settings.last_export=str(final);settings.status=verb+' to Fallout Data / 000UPT; backup: '+str(final)
    return final


def file_hash(path):
    with Path(path).open('rb') as stream:return hashlib.file_digest(stream,'sha256').hexdigest()

def stem(value):
    result=re.sub(r'[^A-Za-z0-9_-]+','_',value).strip('_')
    if not result:raise ValueError('Enter an asset name containing letters or numbers.')
    return result

def destination(settings):
    root=Path(bpy.path.abspath(settings.output_folder))
    if not settings.output_folder or not root.is_dir():raise ValueError('Choose an existing export folder.')
    name=stem(settings.asset_name)
    index=1
    while (root/f'{name}_v{index:03d}').exists():index+=1
    return root,root/f'{name}_v{index:03d}',name

def write_maps(directory,name,maps,progress=None):
    source=directory/'Sources';source.mkdir(parents=True,exist_ok=True);jobs=[]
    for role,array in maps.items():
        if progress:progress('Writing '+role+' source',7,10)
        suffix,format,color={'diffuse':('d','BC7_UNORM_SRGB',True),'normal':('n','BC5_UNORM',False),
             'smoothspec':('s','BC5_UNORM',False),'glow':('g','BC7_UNORM_SRGB',True)}[role]
        png=source/(name+'_'+suffix+'.png');map_tools.save_png(array,png,color)
        jobs.append((png,directory,format))
    if progress:progress('Encoding '+', '.join(maps)+' DDS',7,10)
    return dict(zip(maps,map_tools.dds_many(jobs)))

def export_stack(context,s,geometry_sources=None,progress=None,install=True):
    obj=core.selected_mesh(context);image_io.texconv_path()
    nif_export.preflight()
    depsgraph=context.evaluated_depsgraph_get() if geometry_sources else None
    projection=None
    root,final,name=destination(s)
    namespace=asset_namespace(s)
    if not namespace:raise ValueError('Enter a relative mod texture folder.')
    if s.skin and (s.palette_enabled):raise ValueError('Use a separate palette or skin material profile.')
    if s.palette_enabled:raise ValueError('Full-colour stack baking cannot also encode palette indices. Use the specialist profile tool for indexed diffuse maps.')
    if s.cubemap:map_tools.validate_cube(s.cubemap)
    with tempfile.TemporaryDirectory(prefix='.tw-export-',dir=root) as temp:
        stage=Path(temp)/'bundle';stage.mkdir()
        texdir=stage/'Data'/'Textures'/namespace/name;texdir.mkdir(parents=True)
        if progress:progress('Preparing mesh and UVs',0,10)
        with bake.isolated(context,obj,s.uv_map,s.new_uv,projection_target=bool(geometry_sources)) as (scene,clone,materials,uv):
            data=bake.run(context,scene,clone,materials,int(s.resolution),uv,s.metal_policy,
                          progress=(lambda label,index,total:progress(label,index+1,10)) if progress else None)
            if geometry_sources:
                if progress:progress('Projecting high-detail normals',7,10)
                from . import geometry_bake
                normal,valid,projection=geometry_bake.project(context,scene,clone,materials,geometry_sources,
                    int(s.resolution),uv,depsgraph,getattr(s,'projection_distance',0))
                if getattr(s,'projection_keep_detail',True):normal=geometry_bake.combine_normals(normal,data['normal'])
                if np.any(normal[:,:,2][valid]<.499):
                    raise ValueError('Combined detail bends normals behind the surface. Reduce target bump strength or disable Keep target normal detail.')
                data['normal']=normal
                projection['keep_target_normal_detail']=getattr(s,'projection_keep_detail',True)
            if any(not np.isfinite(a).all() for a in data.values()):raise ValueError('Baked maps contain non-finite values. Check shader inputs.')
            alpha=data['alpha'][:,:,:1]
            for role in ('color','glow'):
                data[role][:,:,:3]=np.divide(data[role][:,:,:3],alpha,out=np.zeros_like(data[role][:,:,:3]),where=alpha>1e-6)
            if np.min(data['glow'][:,:,:3])<-.0001:raise ValueError('Negative emission cannot be exported to a glow DDS.')
            glow_peak=max(1,float(np.max(data['glow'][:,:,:3])))
            glow_present=bool(np.max(data['glow'][:,:,:3])>1e-6)
            if s.skin and glow_present:raise ValueError('Skin-tint and glow need separate game materials. Disable Skin profile or remove glow.')
            maps={'diffuse':map_tools.diffuse_alpha(data['color'],data['alpha']),
                  'normal':np.clip(data['normal'],0,1),'smoothspec':map_tools.smoothspec(data['specular'],data['roughness'])}
            if glow_present:maps['glow']=map_tools.rgba(data['glow'][:,:,:3]/glow_peak)
            files=write_maps(texdir,name,maps,progress)
            paths={k:f'{namespace}/{name}/{v.name}' for k,v in files.items()}
            paths.update(copy_special(s,texdir,namespace+'/'+name))
            bgsm=fo4_material.encode(paths,s.alpha_mode,s.alpha_threshold,s.two_sided,glow_peak*s.emittance,
                                     s.specular_multiplier,s.smoothness_multiplier,s.skin)
            matpath=stage/'Data'/'Materials'/namespace/(name+'.bgsm');matpath.parent.mkdir(parents=True,exist_ok=True);matpath.write_bytes(bgsm)
            # Save an export mesh with exactly the UV used by all maps and a simple material.
            preview_maps={};preview=None;mesh=clone.data
            try:
                if progress:progress('Writing material and export mesh',8,10)
                preview_sources={'color':files['diffuse'],'normal_dx':files['normal'],'smoothspec':files['smoothspec'],
                                 **({'emissive':files['glow']} if glow_present else {})}
                for k,v in preview_sources.items():
                    preview_maps[k]=core.read_image(v,k not in {'color','emissive'})
                preview=core.pbr_material(preview_maps,name+' baked')
                shader=next(n for n in preview.node_tree.nodes if n.type=='BSDF_PRINCIPLED')
                if glow_present:shader.inputs['Emission Strength'].default_value=glow_peak*s.emittance
                color_node=next(n for n in preview.node_tree.nodes if n.type=='TEX_IMAGE' and n.name=='Color')
                preview.node_tree.links.new(color_node.outputs['Alpha'],shader.inputs['Alpha'])
                preview['tw_bgsm']=f'{namespace}/{name}.bgsm';preview['tw_export_preview']=True
                mesh.materials.clear();mesh.materials.append(preview)
                mesh.polygons.foreach_set('material_index',np.zeros(len(mesh.polygons),np.int32))
                for layer in list(mesh.uv_layers):
                    if layer.name!=uv:mesh.uv_layers.remove(layer)
                clone.name=name+' | Baked export';mesh_object=clone.name
                map_controls.reset(clone)  # the baked maps already contain the controls
                # The bundle already holds these maps as DDS: reference them relative to the bundle instead
                # of packing a second copy into baked_mesh.blend. Maps read through a decoded cache
                # (DDS formats Blender cannot open) stay packed so the preview still loads.
                for k,im in preview_maps.items():
                    if im.packed_file and Path(bpy.path.abspath(im.filepath)).resolve()==Path(preview_sources[k]).resolve():
                        im.unpack(method='REMOVE')
                bpy.data.libraries.write(str(stage/'baked_mesh.blend'),{scene},fake_user=False,path_remap='RELATIVE')
                # Keep editable/interchange copies in the bundle, never in game Data.
                bpy.ops.export_scene.fbx(filepath=str(stage/(name+'.fbx')),use_selection=True,object_types={'MESH'},
                                         add_leaf_bones=False,bake_anim=False,path_mode='AUTO')
                if progress:progress('Writing NIF and verifying static collision',8,10)
                nifpath=stage/'Data'/'Meshes'/namespace/name/(name+'.nif')
                nif_report=nif_export.export(context,clone,nifpath,f'{namespace}/{name}.bgsm',paths,s)
            finally:
                mesh.materials.clear()
                if preview:bpy.data.materials.remove(preview)
                for im in preview_maps.values():
                    if im.users==0:bpy.data.images.remove(im)
        report={'asset':name,'uv':uv,'scope':'Evaluated active mesh, all its material slots and visible shader layers',
                'textures':paths,'bgsm':str(matpath.relative_to(stage)).replace('\\','/'),'mesh_object':mesh_object,
                'metal_policy':s.metal_policy,'glow_normalization':glow_peak,'emittance_multiplier':glow_peak*s.emittance,
                'alpha_mode':s.alpha_mode,'alpha_threshold':s.alpha_threshold,'resolution':int(s.resolution),
                'nif':nif_report,'mesh':str(nifpath.relative_to(stage)).replace('\\','/'),
                'notes':['NIF, FBX and baked_mesh.blend use the common baked game UV; only NIF is installed in Data/Meshes.',
                         'Static triangle collision follows the baked mesh, including openings; rigging and CK records are not generated.',
                         'Principled-to-Fallout reflectance is an authoring approximation; inspect in game.',
                         'Glow intensities are baked relatively, then normalized with one BGSM multiplier.']}
        if projection:report['geometry_projection']=projection
        (stage/'manifest.json').write_text(json.dumps(report,indent=2),encoding='utf-8')
        stage.rename(final)
    if not install:return final
    if progress:progress('Installing completed Fallout files',9,10)
    return finish_export(final,s)

def copy_special(s,directory,relative):
    paths={}
    for role,attr in [('environment','cubemap'),('wrinkles','wrinkle_map'),('palette','palette_map')]:
        path=getattr(s,attr,'')
        if not path:continue
        source=Path(bpy.path.abspath(path))
        if not source.is_file() or source.suffix.lower()!='.dds':raise ValueError(role+': choose an existing DDS file.')
        if role=='environment':map_tools.validate_cube(source)
        else:core.image_size(core.read_image(source,data=role=='wrinkles'))
        target=directory/(role+'_'+source.name)
        if target.exists():raise ValueError('Duplicate specialist texture filename.')
        shutil.copyfile(source,target);paths[role]=relative+'/'+target.name
    return paths

def pack(context,s,kind):
    root,final,name=destination(s);image_io.texconv_path()
    with tempfile.TemporaryDirectory(prefix='.tw-pack-',dir=root) as temp:
        stage=Path(temp)/'bundle';stage.mkdir()
        if kind=='SMOOTHSPEC':
            if not s.specular_map or not s.roughness_map:raise ValueError('Choose specular intensity and roughness maps.')
            spec=map_tools.image_pixels(s.specular_map);rough=map_tools.image_pixels(s.roughness_map)
            array=map_tools.smoothspec(spec,rough);role='smoothspec'
            for key,channel in [('specular',0),('smoothness',1)]:
                map_tools.save_png(map_tools.rgba(np.repeat(array[:,:,channel,None],3,axis=2)),stage/(key+'.png'))
        elif kind=='ALPHA':
            if not s.diffuse_map or not s.opacity_map:raise ValueError('Choose diffuse colour and opacity maps.')
            array=map_tools.diffuse_alpha(map_tools.image_pixels(s.diffuse_map,False),map_tools.image_pixels(s.opacity_map));role='diffuse'
            alpha=array[:,:,3];clip=(alpha>=s.alpha_threshold/255).astype(np.float32)
            map_tools.save_png(map_tools.rgba(np.repeat(clip[:,:,None],3,axis=2)),stage/'alpha_test.png')
            map_tools.save_png(map_tools.rgba(np.repeat(alpha[:,:,None],3,axis=2)),stage/'alpha.png')
        else:raise ValueError('Unknown pack operation.')
        if array.shape[0]&(array.shape[0]-1) or array.shape[1]&(array.shape[1]-1):raise ValueError('Use power-of-two dimensions for game DDS maps.')
        write_maps(stage,name,{role:array})
        (stage/'manifest.json').write_text(json.dumps({'operation':kind,'data_space':'Specular, smoothness and alpha are linear; diffuse RGB is sRGB.',
                                                    'alpha_threshold':s.alpha_threshold,'input_channel':'Red for scalar maps'},indent=2))
        stage.rename(final)
    return finish_export(final,s,'Packed')

def export_palette(s):
    root,final,name=destination(s);image_io.texconv_path()
    with tempfile.TemporaryDirectory(prefix='.tw-palette-',dir=root) as temp:
        stage=Path(temp)/'bundle';stage.mkdir()
        png=stage/(name+'_palette.png');map_tools.save_png(map_tools.palette(s.palette_dark,s.palette_light),png,True)
        map_tools.dds(png,stage,'BC7_UNORM_SRGB');stage.rename(final)
    return finish_export(final,s,'Exported palette')

def export_profile(s):
    root,final,name=destination(s);namespace=asset_namespace(s)
    with tempfile.TemporaryDirectory(prefix='.tw-profile-',dir=root) as temp:
        stage=Path(temp)/'bundle';stage.mkdir();directory=stage/'Data'/'Textures'/namespace/name;directory.mkdir(parents=True)
        paths=copy_special(s,directory,namespace+'/'+name)
        for role,attr in [('diffuse','diffuse_map'),('normal','normal_map'),('smoothspec','packed_map'),('glow','glow_map')]:
            raw=getattr(s,attr)
            if not raw:continue
            path=Path(bpy.path.abspath(raw))
            if not path.is_file() or path.suffix.lower()!='.dds':raise ValueError(role+': choose a game DDS texture.')
            core.image_size(core.read_image(path,data=role in {'normal','smoothspec'}))
            filename=role+'_'+path.name;shutil.copyfile(path,directory/filename);paths[role]=namespace+'/'+name+'/'+filename
        if not paths.get('diffuse'):raise ValueError('Choose a diffuse DDS for the material profile.')
        if s.palette_enabled and not paths.get('palette'):raise ValueError('Choose a palette DDS before enabling palette lookup.')
        if s.skin and paths.get('glow'):raise ValueError('Skin tint and glow require separate materials.')
        material=fo4_material.encode(paths,s.alpha_mode,s.alpha_threshold,s.two_sided,s.emittance,
                                    s.specular_multiplier,s.smoothness_multiplier,s.skin,s.palette_enabled)
        output=stage/'Data'/'Materials'/namespace/(name+'.bgsm');output.parent.mkdir(parents=True);output.write_bytes(material)
        (stage/'manifest.json').write_text(json.dumps({'textures':paths,'skin':s.skin,'palette':s.palette_enabled,
                       'notes':['Specialist shaders require matching mesh flags and authored texture conventions; this profile does not create facial animation.']},indent=2))
        stage.rename(final)
    return finish_export(final,s,'Exported BGSM profile')
