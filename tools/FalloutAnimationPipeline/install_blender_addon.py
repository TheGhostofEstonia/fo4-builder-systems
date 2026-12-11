"""Install/enable the Blender add-on with recoverable file and preference backups."""
from pathlib import Path
import csv,io,json,os,subprocess,time,uuid
from installation import ROOT,transact,rollback,write,digest
from pipeline import load_config

def install():
    blender=load_config()['blender']
    if os.name=='nt':
        result=subprocess.run(['tasklist.exe','/FI','IMAGENAME eq blender.exe','/FO','CSV','/NH'],capture_output=True,text=True,
                              creationflags=subprocess.CREATE_NO_WINDOW,check=True)
        if any(row and row[0].lower()=='blender.exe' for row in csv.reader(io.StringIO(result.stdout))):
            raise RuntimeError('Close Blender before installing its add-on preferences')
    expression='import bpy,json;print("FAP_PATHS="+json.dumps({"scripts":bpy.utils.user_resource("SCRIPTS"),"config":bpy.utils.user_resource("CONFIG")}))'
    result=subprocess.run([blender,'--background','--factory-startup','--python-expr',expression],capture_output=True,text=True,timeout=60,check=True)
    paths=json.loads(next(line.split('=',1)[1] for line in result.stdout.splitlines() if line.startswith('FAP_PATHS=')))
    target=Path(paths['scripts'])/'addons/fap_animation_studio';preferences=Path(paths['config'])/'userpref.blend'
    original=preferences.read_bytes() if preferences.exists() else None
    backup=ROOT/'backups'/('blender-studio-'+time.strftime('%Y%m%d-%H%M%S')+'-'+uuid.uuid4().hex[:6]);backup.mkdir(parents=True)
    if original is not None:(backup/'userpref.before.blend').write_bytes(original)
    (backup/'recovery.json').write_text(json.dumps({'preferences':str(preferences),'original_existed':original is not None,'backup':str(backup/'userpref.before.blend')},indent=2))
    files=transact({target/'__init__.py':(ROOT/'blender_addon/fap_animation_studio/__init__.py').read_bytes()},label='Install Blender Animation Studio')
    script=backup/'enable.py';script.write_text('import bpy,addon_utils\naddon_utils.modules(refresh=True)\naddon_utils.enable("fap_animation_studio",default_set=True,persistent=True)\nassert addon_utils.check("fap_animation_studio")[1]\nbpy.ops.wm.save_userpref()\n')
    try:
        process=subprocess.run([blender,'--background','--python-exit-code','1','--python',str(script)],capture_output=True,text=True,timeout=120)
        (backup/'enable.log').write_text(process.stdout+'\n'+process.stderr)
        if process.returncode:raise RuntimeError('Enable failed: '+str(backup/'enable.log'))
        desired=preferences.read_bytes()
        # Capture the preference update as a normal reversible transaction too.
        if original is not None:write(preferences,original)
        else:preferences.unlink(missing_ok=True)
        prefs=transact({preferences:desired},label='Enable Blender Animation Studio')
    except BaseException:
        if original is not None:write(preferences,original)
        else:preferences.unlink(missing_ok=True)
        rollback(files['receipt']);raise
    report={'addon':str(target),'enabled':True,'addon_receipt':files['receipt'],'preferences_receipt':prefs['receipt'],
            'source_sha256':digest(target/'__init__.py'),'backup':str(backup)}
    (ROOT/'dist/blender-installation.json').write_text(json.dumps(report,indent=2));return report

if __name__=='__main__':print(json.dumps(install(),indent=2))
