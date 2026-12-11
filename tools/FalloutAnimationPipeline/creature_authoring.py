"""Plain-language creature setup built on the existing typed record contract.

These helpers edit authoring data only. They never build, install, enable plugins
or discard settings outside the fields explicitly selected by the author.
"""
from __future__ import annotations

from copy import deepcopy
import math
import re

from creature_record_data import LISTS, SCALARS, normalize_settings, parse_form


STAT_FIELDS = {'health': '000002D4', 'damage': '000002DF', 'speed': '000002DA'}
_PROFILES = {
    'timid': ('Timid animal', 'Avoids starting fights and flees ordinary combat.',
              {'aggression': 0, 'confidence': 0, 'assistance': 0}, []),
    'defensive': ('Defensive creature', 'Does not treat the player as an inherited faction enemy; can retaliate.',
                  {'aggression': 1, 'confidence': 2, 'assistance': 0}, []),
    'hostile': ('Hostile creature', 'Attacks enemies and neutral targets, including the player.',
                {'aggression': 2, 'confidence': 4, 'assistance': 0},
                [{'form_id': '00106C2F', 'rank': 0}]),
}


def _lookup(value):
    if value is not None:
        return value
    from creature_registration import _lookup as installed_records
    return installed_records()


def _settings(value):
    if not isinstance(value, dict):
        raise ValueError('Creature settings must be an object')
    return deepcopy(value)


def ai_profiles():
    """List native AI choices without promising patrol/follower/package logic."""
    return [dict(id=key, label=row[0], description=row[1], changed_fields=['ai', 'factions'])
            for key, row in _PROFILES.items()]


def apply_ai_profile(settings, profile_id, lookup=None):
    """Replace AI and factions only; advanced attachments remain untouched."""
    result = _settings(settings)
    if not isinstance(profile_id, str) or profile_id not in _PROFILES:
        raise ValueError('Choose Timid, Defensive or Hostile AI')
    _, _, ai, factions = _PROFILES[profile_id]
    authored = dict(ai=deepcopy(ai), factions=deepcopy(factions))
    normalize_settings(authored, _lookup(lookup))
    result.update(authored)
    return result


def actor_stats(settings):
    """Read common authored overrides; None means the value remains inherited."""
    result = {key: None for key in STAT_FIELDS}
    rows = _settings(settings).get('actor_values', [])
    if not isinstance(rows, list):
        raise ValueError('Actor values must be a list')
    seen = set()
    by_id = {int(value, 16): key for key, value in STAT_FIELDS.items()}
    for row in rows:
        if not isinstance(row, dict) or set(row) != {'form_id', 'value'}:
            raise ValueError('Actor value entries require form_id and value')
        fid = parse_form(row['form_id'])
        if fid in seen:
            raise ValueError('Duplicate actor value override')
        seen.add(fid)
        number = row['value']
        if isinstance(number, bool) or not isinstance(number, (float, int)) or not math.isfinite(number):
            raise ValueError('Actor values must be finite numbers')
        if fid in by_id:
            result[by_id[fid]] = number
    return result


def set_actor_stat(settings, stat, value, lookup=None):
    """Merge one named stat. None removes that override and restores inheritance."""
    result = _settings(settings)
    if not isinstance(stat,str) or stat not in STAT_FIELDS:
        raise ValueError('Choose health, damage or speed')
    actor_stats(result)  # Reject ambiguous edits rather than dropping bad rows.
    fid = int(STAT_FIELDS[stat], 16)
    if value is not None:
        normalize_settings({'actor_values': [{'form_id': fid, 'value': value}]}, _lookup(lookup))
        if value < 0 or stat in ('health', 'speed') and value <= 0:
            raise ValueError('Health and speed must be positive; damage cannot be negative')
    rows = result.get('actor_values', [])
    result['actor_values'] = [row for row in rows if parse_form(row['form_id']) != fid]
    if value is not None:
        result['actor_values'].append({'form_id': STAT_FIELDS[stat], 'value': value})
    return result


def attachment_catalog(kind, query='', limit=100, lookup=None):
    """Search installed vanilla records by name or FormID for an explicit picker."""
    kinds = {name: sig for name, (_, sig) in SCALARS.items()}
    kinds.update(LISTS, factions=b'FACT', actor_values=b'AVIF', attack_spell=b'SPEL')
    kinds.update({sig.decode(): sig for sig in set(kinds.values())})
    if not isinstance(kind,str) or kind not in kinds:
        raise ValueError('Unsupported creature attachment kind')
    if not isinstance(query, str) or len(query) > 128 or any(ord(c) < 32 for c in query):
        raise ValueError('Use a short record name or FormID search')
    if type(limit) is not int or not 1 <= limit <= 500:
        raise ValueError('Search limit must be 1..500')
    wanted = query.strip().casefold()
    result = []
    for fid, record in _lookup(lookup).items():
        if record.signature != kinds[kind] or not 0 < fid < 0x01000000:
            continue
        form_id = f'{fid:08X}'
        name = record.editor_id or '(unnamed)'
        if wanted and wanted not in (name + ' ' + form_id).casefold():
            continue
        result.append(dict(form_id=form_id, editor_id=name, signature=record.signature.decode(),
                           label=name + ' [' + form_id + ']'))
    return sorted(result, key=lambda row: (row['editor_id'].casefold(), row['form_id']))[:limit]


def quickstart_config(identifier, display_name=None, ai_profile='defensive', authored=True):
    """Return a regular project document; the caller owns saving/new-file guards."""
    if not isinstance(identifier, str) or not re.fullmatch(r'[A-Za-z][A-Za-z0-9_]{0,39}', identifier):
        raise ValueError('Use an identifier beginning with a letter, up to 40 letters/digits/underscores')
    name = identifier if display_name is None else display_name
    if not isinstance(name, str) or not name.strip() or len(name) > 128 or any(ord(c) < 32 for c in name):
        raise ValueError('Use a display name of 1..128 characters')
    if type(authored) is not bool:
        raise ValueError('Choose authored behavior or the compatible donor workflow')
    data = apply_ai_profile({}, ai_profile)
    for stat, value in [('health', 100.), ('damage', 8.), ('speed', 100.)]:
        data = set_actor_stat(data, stat, value)
    if authored:
        # A clean new animal should not silently inherit mutant abilities or AI
        # packages from the native record template used for serialization.
        data.update(packages=[], keywords=[], spells=[], race_spells=[], attack_spell=None)
    result = dict(kind='creature_project', version=1, id=identifier, display_name=name.strip(),
                  donor=dict(folder='molerat', race='0001D810', npc='0001D966'),
                  model_receipt='assets/model-export.json', animations='animations',
                  data=data, data_files=[], output='build')
    if authored:
        result['behavior'] = 'behavior/creature-behavior.json'
        result['physics'] = 'physics.json'
    return result


quickstart = quickstart_config
