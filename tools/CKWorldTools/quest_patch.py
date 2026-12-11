"""Stable-identity blueprint edits and deterministic semantic revision previews."""
import copy
import hashlib
import json
import os
from pathlib import Path
import re
import tempfile

import quest_native as native


# These keys identify authored entities, never their positions in an array.
COLLECTION_KEYS = {
    'stages': ('index',), 'objectives': ('index',), 'aliases': ('id',),
    'properties': ('name',), 'events': ('alias', 'event'),
    'contacts': ('editor_id',), 'actors': ('editor_id',),
    'kill_groups': ('id',), 'rewards': ('stage',),
    'dialogues': ('local_id',), 'deliveries': ('id',), 'escorts': ('id',),
    'defenses': ('id',), 'conversations': ('id',), 'nodes': ('local_id',),
    'investigations': ('id',), 'world_changes': ('stage',),
}
PROTECTED = {'contacts': ('editor_id', 'local_id', 'alias'),
             'actors': ('editor_id', 'local_id', 'alias'),
             'aliases': ('id', 'name'), 'properties': ('name', 'type'),
             'deliveries': ('id', 'player_alias', 'recipient_alias'),
             'escorts': ('id', 'alias'), 'defenses': ('id', 'controller_alias'),
             'conversations': ('id', 'alias'), 'investigations': ('id','review_alias','requires_stage','stage','insufficient_stage')}
MAX_BYTES = 8 * 1024 * 1024


def canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True,
                      separators=(',', ':'), allow_nan=False).encode('utf-8')


def sha256(data):
    return hashlib.sha256(data).hexdigest()


def read_snapshot(path):
    path = Path(path).resolve()
    raw = path.read_bytes()
    if len(raw) > MAX_BYTES:
        raise ValueError('Blueprint exceeds 8 MiB')
    def unique(pairs):
        result = {}
        for key, value in pairs:
            if key in result:
                raise ValueError('Duplicate JSON key: ' + key)
            result[key] = value
        return result
    value = json.loads(raw.decode('utf-8-sig'), object_pairs_hook=unique,
                       parse_constant=lambda value: _reject('Nonfinite JSON number: ' + value))
    if not isinstance(value, dict):
        raise ValueError('Blueprint must be an object')
    return value, sha256(raw)


def _reject(message):
    raise ValueError(message)


def _fields(value, allowed, required, label):
    if not isinstance(value, dict) or set(value) - set(allowed) or set(required) - set(value):
        raise ValueError('Invalid or unknown fields in ' + label)


def _key(row, collection):
    if not isinstance(row, dict):
        raise ValueError(collection + ' entries must be objects')
    values = []
    for key in COLLECTION_KEYS[collection]:
        value = row.get(key)
        expected = str if key in ('name', 'editor_id', 'event') or key == 'id' and collection != 'aliases' else int
        if type(value) is not expected or expected is str and not value:
            raise ValueError(collection + '.' + key + ' has an invalid identity type')
        values.append(value.casefold() if isinstance(value, str) else value)
    return tuple(values)


def _rows(rows, collection):
    if not isinstance(rows, list):
        raise ValueError(collection + ' must be an array')
    result = {}
    for row in rows:
        key = _key(row, collection)
        if key in result:
            raise ValueError('Duplicate identity in ' + collection)
        result[key] = row
    return result


def _dialogues(contact):
    if 'dialogues' in contact:
        return contact['dialogues']
    if 'shared_response' not in contact:
        return []
    return [dict(local_id=contact['local_id'] + 3,
                 **{key: contact[key] for key in ('shared_response', 'requires_stage', 'stage')})]


def validate(value):
    """Use the owning generator for all current native schema and graph checks."""
    if not isinstance(value, dict):
        raise ValueError('Blueprint must be an object')
    canonical(value)  # Reject NaN/Infinity even when called directly from Python.
    for name in COLLECTION_KEYS:
        if name in value:
            _rows(value[name], name)
    for contact in value.get('contacts', []):
        _rows(_dialogues(contact), 'dialogues')
    for conversation in value.get('conversations', []):
        _rows(conversation.get('nodes', []), 'nodes')
    native.scripts_for(value)


def protect_identities(before, after):
    """All existing entities survive with their original native identities."""
    for field in ('schema', 'plugin'):
        if before.get(field) != after.get(field):
            raise ValueError('Keep stable quest ' + field)
    if before.get('masters', ['Fallout4.esm']) != after.get('masters', ['Fallout4.esm']):
        raise ValueError('Keep stable ordered masters')
    if before['quest']['editor_id'] != after['quest']['editor_id']:
        raise ValueError('Keep stable quest editor_id')
    for collection, keys in COLLECTION_KEYS.items():
        if collection in ('dialogues', 'nodes'):
            continue
        old, new = _rows(before.get(collection, []), collection), _rows(after.get(collection, []), collection)
        for key, row in old.items():
            if key not in new:
                raise ValueError('Cannot remove or renumber existing ' + collection)
            for field in PROTECTED.get(collection, keys):
                if row.get(field) != new[key].get(field):
                    raise ValueError('Keep stable ' + collection + '.' + field)
            if collection == 'contacts':
                old_dialogue = _rows(_dialogues(row), 'dialogues')
                new_dialogue = _rows(_dialogues(new[key]), 'dialogues')
                if not old_dialogue.keys() <= new_dialogue.keys():
                    raise ValueError('Keep stable dialogue local_id')
            if collection == 'conversations':
                if not _rows(row.get('nodes', []), 'nodes').keys() <= _rows(new[key].get('nodes', []), 'nodes').keys():
                    raise ValueError('Keep stable conversation node local_id')
            if collection == 'investigations':
                from quest_systems import preserve_clues
                preserve_clues(row,new[key])


def _target(value, operation):
    collection = operation['collection']
    if collection not in COLLECTION_KEYS:
        raise ValueError('Unknown patch collection: ' + str(collection))
    if collection in ('dialogues', 'nodes'):
        parent_collection, parent_field = ('contacts', 'contact') if collection == 'dialogues' else ('conversations', 'conversation')
        parent = operation.get(parent_field)
        if not isinstance(parent, str) or not parent:
            raise ValueError(collection + ' edits require ' + parent_field)
        parent_key = parent.casefold()
        parents = _rows(value.get(parent_collection, []), parent_collection)
        if (parent_key,) not in parents:
            raise ValueError('Unknown ' + parent_field + ': ' + parent)
        row = parents[(parent_key,)]
        if collection == 'dialogues' and 'dialogues' not in row:
            row['dialogues'] = _dialogues(row)
            for key in ('shared_response', 'requires_stage', 'stage'):
                row.pop(key, None)
        return row.setdefault(collection, [])
    if 'contact' in operation or 'conversation' in operation:
        raise ValueError('Parent selector only applies to dialogues or nodes')
    return value.setdefault(collection, [])


def patched(blueprint, patch):
    """Apply keyed partial field updates in memory, then validate the entire result."""
    _fields(patch, ('schema', 'operations', 'quest', 'instructions'), ('schema', 'operations'), 'patch')
    if type(patch['schema']) is not int or patch['schema'] != 1:
        raise ValueError('Patch schema must be 1')
    if not isinstance(patch['operations'], list) or len(patch['operations']) > 1000:
        raise ValueError('Patch operations must be an array of at most 1000 entries')
    if len(canonical(patch)) > MAX_BYTES:
        raise ValueError('Patch exceeds 8 MiB')
    validate(blueprint)
    result = copy.deepcopy(blueprint)
    if 'quest' in patch:
        _fields(patch['quest'], ('title', 'priority', 'type', 'start_game_enabled', 'run_once'), (), 'quest changes')
        result['quest'].update(copy.deepcopy(patch['quest']))
    if 'instructions' in patch:
        if not isinstance(patch['instructions'], str):
            raise ValueError('instructions must be text')
        result['instructions'] = patch['instructions']
    for operation in patch['operations']:
        _fields(operation, ('op', 'collection', 'key', 'values', 'contact', 'conversation'),
                ('op', 'collection', 'key', 'values'), 'patch operation')
        mode, collection = operation['op'], operation['collection']
        if mode not in ('add', 'update', 'upsert') or not isinstance(collection, str):
            raise ValueError('Patch op must be add, update or upsert')
        rows = _target(result, operation)
        _fields(operation['key'], COLLECTION_KEYS[collection], COLLECTION_KEYS[collection], 'entity key')
        if not isinstance(operation['values'], dict) or not operation['values']:
            raise ValueError('Patch values must be a nonempty object')
        if collection == 'contacts' and 'dialogues' in operation['values'] or collection == 'conversations' and 'nodes' in operation['values']:
            raise ValueError('Edit nested dialogues/nodes with their stable-ID collection')
        key = _key(operation['key'], collection)
        existing = _rows(rows, collection).get(key)
        if mode == 'add' and existing is not None:
            raise ValueError('Entity already exists in ' + collection)
        if mode == 'update' and existing is None:
            raise ValueError('Unknown entity in ' + collection)
        row = copy.deepcopy(existing if existing is not None else operation['key'])
        row.update(copy.deepcopy(operation['values']))
        if _key(row, collection) != key:
            raise ValueError('Patch cannot change stable key in ' + collection)
        if existing is None:
            rows.append(row)
        else:
            rows[rows.index(existing)] = row
    protect_identities(blueprint, result)
    validate(result)
    return result


def semantic_diff(before, after):
    """Stable paths and sort order make previews independent of array ordering."""
    changes = []
    def walk(left, right, path, collection=None):
        if type(left) is type(right) and left == right:
            return
        if isinstance(left, dict) and isinstance(right, dict):
            for field in sorted(set(left) | set(right)):
                child = path + '.' + field if path else field
                if field not in left:
                    changes.append({'op': 'add', 'path': child, 'after': right[field]})
                elif field not in right:
                    changes.append({'op': 'remove', 'path': child, 'before': left[field]})
                else:
                    walk(left[field], right[field], child, field)
        elif isinstance(left, list) and isinstance(right, list) and collection in COLLECTION_KEYS:
            lrows, rrows = _rows(left, collection), _rows(right, collection)
            for key in sorted(set(lrows) | set(rrows), key=lambda key: canonical(key)):
                identity = ','.join(field + '=' + str(value) for field, value in zip(COLLECTION_KEYS[collection], key))
                child = path + '[' + identity + ']'
                if key not in lrows:
                    changes.append({'op': 'add', 'path': child, 'after': rrows[key]})
                elif key not in rrows:
                    changes.append({'op': 'remove', 'path': child, 'before': lrows[key]})
                else:
                    walk(lrows[key], rrows[key], child)
        else:
            changes.append({'op': 'change', 'path': path, 'before': left, 'after': right})
    walk(before, after, '')
    return changes


def preview_patch(input_path, patch, expected_sha256):
    before, source_hash = read_snapshot(input_path)
    if not isinstance(expected_sha256, str) or not re.fullmatch('[0-9a-f]{64}', expected_sha256):
        raise ValueError('expected_sha256 must be the source hash returned by inspect')
    if source_hash != expected_sha256:
        raise ValueError('Blueprint changed since inspection; inspect again')
    after = patched(before, patch)
    changes = semantic_diff(before, after)
    return {'ok': True, 'source': str(Path(input_path).resolve()), 'source_sha256': source_hash,
            'patch_sha256': sha256(canonical(patch)), 'blueprint_sha256': sha256(native.json_bytes(after)),
            'changes': changes, 'change_count': len(changes), 'blueprint': after,
            'validation': {'blueprint': True, 'compiler': False, 'installed_references': False, 'gameplay': False}}


def write_revision(input_path, value, out_path, expected_sha256):
    """Publish a complete file exclusively; source drift cannot be overwritten."""
    source, destination = Path(input_path).resolve(), Path(out_path).resolve()
    if source == destination or destination.exists() or not destination.parent.is_dir():
        raise ValueError('Output must be a NEW file in an existing directory')
    original, source_hash = read_snapshot(source)
    if source_hash != expected_sha256:
        raise ValueError('Blueprint changed since inspection; inspect again')
    protect_identities(original, value)
    validate(value)
    data = native.json_bytes(value)
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(prefix=destination.name + '.pending-', dir=destination.parent, delete=False) as stream:
            temporary = Path(stream.name)
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        if sha256(source.read_bytes()) != source_hash:
            raise ValueError('Blueprint changed during revision creation')
        # A hard link is atomic and refuses an existing destination on Windows/POSIX.
        os.link(temporary, destination)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)
    return {'ok': True, 'blueprint': str(destination), 'sha256': sha256(data), 'source_sha256': source_hash}


def apply_patch_revision(input_path, patch, out_path, expected_sha256):
    preview = preview_patch(input_path, patch, expected_sha256)
    result = write_revision(input_path, preview.pop('blueprint'), out_path, expected_sha256)
    return {**preview, **result}
