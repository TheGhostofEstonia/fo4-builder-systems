"""Fixed trusted native generation chain; no project-selected executable code."""
import configparser
import hashlib
import json
from pathlib import Path
import re
import time
import uuid

from . import GAME, ROOT
from .build_incremental import read_json, save
from .build_native_worker import prepare, plain_path, relative_name, sha256, ReadGuard
from .build_native_profile import configure
from .build_native_pilot import run_precombine
from .build_native_phases import run_phase
from .build_native_assets import inspect_request

RUNTIME_NAMES = (
    'CreationKit.exe', 'winhttp.dll', 'CKPE.dll', 'CKPE.Common.dll', 'CKPE.Fallout4.dll',
    'ssce5564.dll', 'steam_api64.dll', 'GFSDK_SSAO_D3D11.win64.dll', 'GFSDK_GodraysLib.x64.dll',
    'msvcp110.dll', 'msvcr110.dll', 'd3dcompiler_46.dll', 'bink2w64.dll', 'cudart64_75.dll',
    'flexExtRelease_x64.dll', 'flexRelease_x64.dll', 'nvToolsExt64_1.dll', 'flowchartx64.dll',
    'CreationKitPlatformExtended_FO4_Databases.pak', 'CreationKitPlatformExtended_FO4_Dialogs.pak',
    'CreationKitPlatformExtended_FO4_Resources.pak', 'CreationKitPlatformExtendedCustomTheme.toml',
    'CreationKitPlatformExtendedMessagesBlacklist.txt')
ARCHIVES = {
    'Fallout4 - Interface.ba2': 'Data/Fallout4 - Interface.ba2',
    'Fallout4 - Shaders.ba2': 'Data/Fallout4 - Shaders.ba2',
    'Fallout4 - Meshes.ba2': 'CERemake/backup/Fallout4 - Meshes.ba2',
    'Fallout4 - MeshesExtra.ba2': 'CERemake/backup/Fallout4 - MeshesExtra.ba2',
    'Fallout4 - Materials.ba2': 'Data/Fallout4 - Materials.ba2',
    'Fallout4 - Misc.ba2': 'Data/Fallout4 - Misc.ba2',
    'Fallout4 - Animations.ba2': 'Data/Fallout4 - Animations.ba2',
}
GAME_INPUTS = {*RUNTIME_NAMES, *ARCHIVES.values(), 'Data/Fallout4.esm',
               'CreationKit.ini', 'CreationKitPlatformExtended.toml'}
PROXY = ROOT.parent/'native/worker/CKWPROF.dll'
INSPECTOR = ROOT/'native_source_inspection.py'


def check_live_inputs(pins, proxy_sha256):
    """Reject an updated live runtime even when old private copies still match."""
    if set(pins) != GAME_INPUTS:
        raise ValueError('Completion receipt omits the fixed live native input closure')
    for name, digest in pins.items():
        source = plain_path(GAME/relative_name(name))
        with ReadGuard(source):
            if sha256(source) != digest:
                raise ValueError('Native game input changed after building: '+name)
    with ReadGuard(PROXY):
        if sha256(PROXY) != proxy_sha256:
            raise ValueError('Native profile proxy changed after building')


def make_recipe(request, backend, attempt):
    """Build only the native runtime/stock closure already proven by the pilot."""
    pins = backend['game_inputs']
    if set(pins) != GAME_INPUTS:
        raise ValueError('Trusted profile must pin the complete fixed native runtime/stock closure')
    def pin(name, destination):
        source = plain_path(GAME/relative_name(name))
        with ReadGuard(source):
            if sha256(source) != pins[name]:
                raise ValueError('Accepted native game input changed: '+name)
        return {'source': str(source), 'destination': destination, 'sha256': pins[name]}
    # Validate configuration provenance before deriving private worker settings.
    pin('CreationKit.ini', 'CreationKit.ini')
    pin('CreationKitPlatformExtended.toml', 'CreationKitPlatformExtended.toml')
    ini = configparser.ConfigParser(interpolation=None, strict=False)
    ini.optionxform = str
    ini.read(GAME/'CreationKit.ini', encoding='utf-8-sig')
    ini['General']['bUseMyGamesDirectory'] = '0'
    ini['General']['SLocalMasterPath'] = 'Data\\'
    ini['General']['bAllowMultipleEditors'] = '1'
    ini['Archive'] = {'sResourceArchiveList': ', '.join(name for name in ARCHIVES if 'Animations' not in name),
        'sResourceArchiveList2': 'Fallout4 - Animations.ba2', 'sResourceIndexFileList': ''}
    for name in ('CreationKit.ini', 'CreationKitCustom.ini'):
        with (attempt/name).open('w', encoding='utf-8') as stream:
            ini.write(stream)
    toml = (GAME/'CreationKitPlatformExtended.toml').read_text(encoding='utf-8-sig')
    toml = re.sub(r'(?m)^bShowWindow\s*=.*$', 'bShowWindow=false', toml)
    toml = re.sub(r'(?m)^sOutputFile\s*=.*$', "sOutputFile='worker-ckpe-console.log'", toml)
    # Avoid a duplicate key if the operator already has the explicit boolean.
    toml = re.sub(r'(?m)^bGenerateForPC\s*=.*\n?', '', toml)
    toml = toml.replace('[PreCombined]', '[PreCombined]\nbGenerateForPC=true')
    (attempt/'CreationKitPlatformExtended.toml').write_text(toml, encoding='utf-8')
    runtime = [pin(name, name) for name in RUNTIME_NAMES]
    runtime += [{'source': str(attempt/name), 'destination': name, 'sha256': sha256(attempt/name)}
                for name in ('CreationKit.ini', 'CreationKitCustom.ini', 'CreationKitPlatformExtended.toml')]
    return {'schema': 1, 'kind': 'precombine', 'id': 'OwnedStaticInterior',
        'source_root': request['source_root'], 'plugin': request['config']['plugin'],
        'runtime': runtime, 'masters': [pin('Data/Fallout4.esm', 'Data/Fallout4.esm')],
        'archives': [pin(source, 'Data/'+name) for name, source in ARCHIVES.items()]}


def run(request_path, backend_profile_path):
    """Execute the accepted fixed chain; root controls activation of its profile."""
    from .build_native_coordinator import gate, TRUSTED_PROFILE, current_inputs_match
    from .native_product_validation import validate_precombine, validate_completed
    request_path = plain_path(request_path)
    request = read_json(request_path)
    checked = gate(request['project'])
    if (not checked['enabled'] or plain_path(backend_profile_path) != plain_path(TRUSTED_PROFILE) or
            checked['backend_profile'] != str(plain_path(backend_profile_path))):
        raise ValueError('Only the installed accepted native backend may execute')
    backend = read_json(backend_profile_path)
    accepted = read_json(checked['acceptance'])
    if backend['game_inputs'] != accepted['game_inputs'] or backend['proxy_sha256'] != accepted['proxy_sha256']:
        raise ValueError('Runtime/profile pins differ from accepted native generation')
    if not current_inputs_match(request):
        raise ValueError('Source export is already stale')
    tools = accepted['tools']
    if str(INSPECTOR) not in tools or sha256(PROXY) != backend['proxy_sha256']:
        raise ValueError('Accepted canonical inspector/profile proxy is not installed')
    name = request['signature'][:12]+'-'+time.strftime('%Y%m%d-%H%M%S')+'-'+uuid.uuid4().hex[:8]
    attempt = request_path.parent/'attempts'/name
    attempt.mkdir(parents=True)
    host_root = plain_path(backend['host_root'])
    if host_root == plain_path(GAME) or host_root.is_relative_to(plain_path(GAME)):
        raise ValueError('Native hosts cannot be inside the live game installation')
    host = host_root/name
    run_path = attempt/'run.json'
    progress = {'schema': 1, 'request': str(request_path), 'request_signature': request['signature'],
        'backend_profile': str(backend_profile_path), 'backend_profile_sha256': checked['backend_profile_sha256'],
        'game_inputs': backend['game_inputs'], 'proxy_sha256': backend['proxy_sha256'],
        'host': str(host), 'native_build_complete': False, 'published': False, 'state': 'checking_source'}
    save(run_path, progress)
    def stage(value):
        progress['state'] = value
        save(run_path, progress)
        if not current_inputs_match(request):
            raise ValueError('A changed source superseded this retained native attempt')
        refreshed = gate(request['project'])
        if not refreshed['enabled'] or refreshed['backend_profile_sha256'] != checked['backend_profile_sha256']:
            raise ValueError('Native activation/profile changed during generation')
    try:
        inspect_request(request_path, INSPECTOR, tools[str(INSPECTOR)], output=attempt/'source-validation.json')
        stage('preparing_host')
        recipe = make_recipe(request, backend, attempt)
        recipe_path = attempt/'worker-recipe.json'
        save(recipe_path, recipe)
        plan_path = prepare(recipe_path, host)
        configure(host, PROXY, backend['proxy_sha256'])
        plan = read_json(plan_path)
        plan.update(request=str(request_path), request_signature=request['signature'],
            command_selection_verified=True,
            selection_evidence='Accepted CK137 source-contributed interior clean/all partition0 contract')
        save(plan_path, plan)
        stage('precombine')
        run_precombine(plan_path, timeout=600)
        stage('precombine_validation')
        admission = validate_precombine(plan_path)
        admission_path = host/'merged-precombine-audit.json'
        save(admission_path, admission)
        for phase in ('compress', 'cdx', 'previs'):
            stage(phase)
            run_phase(plan_path, admission_path, phase, timeout=600)
        stage('final_product_validation')
        validation = validate_completed(plan_path, admission_path)
        if validation.get('state') != 'native_products_verified' or validation.get('native_build_complete') is not True:
            raise ValueError('Native validator did not accept all generation products')
        progress.update(state='native_products_verified', native_build_complete=True,
            plan=str(plan_path), admission=str(admission_path), admission_sha256=sha256(admission_path),
            validation=validation, request_sha256=sha256(request_path), tools=tools)
        save(run_path, progress)
        return run_path
    except BaseException as error:
        progress.update(state='failed', error=str(error), native_build_complete=False)
        save(run_path, progress)
        raise


def checked_receipt(path, request_path):
    """Recompute canonical product validation before publication or reuse."""
    from .native_product_validation import validate_completed
    from .build_native_coordinator import TRUSTED_PROFILE
    value = read_json(plain_path(path))
    request_path = plain_path(request_path)
    request = read_json(request_path)
    if (value.get('state') != 'native_products_verified' or value.get('native_build_complete') is not True or
            plain_path(value['request']) != request_path or value['request_signature'] != request['signature'] or
            value['request_sha256'] != sha256(request_path) or sha256(value['admission']) != value['admission_sha256']):
        raise ValueError('Native completion receipt does not match the immutable request')
    profile = plain_path(TRUSTED_PROFILE)
    if (plain_path(value['backend_profile']) != profile or
            value['backend_profile_sha256'] != sha256(profile)):
        raise ValueError('Trusted native profile changed after building')
    backend = read_json(profile)
    if value['game_inputs'] != backend['game_inputs'] or value['proxy_sha256'] != backend['proxy_sha256']:
        raise ValueError('Completion inputs differ from the trusted native profile')
    check_live_inputs(value['game_inputs'], value['proxy_sha256'])
    for tool, digest in value['tools'].items():
        if sha256(plain_path(tool)) != digest:
            raise ValueError('Native implementation changed after building')
    result = validate_completed(value['plan'], value['admission'])
    if result.get('request_signature') != request['signature']:
        raise ValueError('Native product validation belongs to another export')
    return result
