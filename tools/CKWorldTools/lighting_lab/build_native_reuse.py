"""Validate the published post-input identity before skipping native generation."""
import hashlib
import json

from . import GAME
from .build_incremental import read_json
from .build_native_worker import plain_path, relative_name, sha256, ReadGuard


def published_alias(project_path, workspace, identity):
    registry_path = workspace/'published.json'
    if not registry_path.is_file():
        return None
    try:
        registry = read_json(registry_path)
        signature = hashlib.sha256(json.dumps(identity, sort_keys=True).encode()).hexdigest()
        if (registry.get('schema') != 1 or registry.get('published') is not True or
                registry.get('native_build_complete') is not True or plain_path(registry['project']) != project_path or
                registry['post_identity'] != identity or registry['post_signature'] != signature):
            return None
        request_path = plain_path(registry['request'])
        if not request_path.is_relative_to(workspace/'jobs') or sha256(request_path) != registry['request_sha256']:
            return None
        request = read_json(request_path)
        if plain_path(request['project']) != project_path:
            return None
        validation_path = plain_path(registry['validation']['path'])
        if sha256(validation_path) != registry['validation']['sha256']:
            return None
        validation = read_json(validation_path)
        if validation['request_signature'] != request['signature']:
            return None
        for tool, digest in validation['tool_files'].items():
            if sha256(plain_path(tool)) != digest:
                return None
        collision = validation['collision']
        if sha256(plain_path(collision['validator'])) != collision['validator_sha256']:
            return None
        # Most invalidations are small owned outputs. Reject those before
        # rehashing gigabytes of stock dependencies or decoding native products.
        for name, digest in registry['delivered_files'].items():
            if sha256(plain_path(GAME/'Data'/relative_name(name))) != digest:
                return None
        from .native_product_validation import validate_completed
        host = plain_path(validation['host'])
        plan = read_json(host/'worker-plan.json')
        # Master/runtime/archive changes invalidate reuse even when the private
        # old host still contains its original copies. Content identity, not only
        # modification times, is authoritative for these native dependencies.
        for tool, digest in (plan['preparation_tools'] | plan['profile']['tools']).items():
            if sha256(plain_path(tool)) != digest:
                return None
        if validation.get('build_receipt'):
            from .build_native_execute import checked_receipt
            fresh = checked_receipt(validation['build_receipt'], request_path)
        else:
            # Operator-built pilot receipts predate automatic run receipts.
            for entry in plan['copied_inputs']+plan['archives']:
                with ReadGuard(entry['source']):
                    if sha256(plain_path(entry['source'])) != entry['sha256']:
                        return None
            fresh = validate_completed(host/'worker-plan.json', host/'merged-precombine-audit.json')
        # Canonical native structure/linkage is recomputed; a status flag or a
        # handwritten file/hash manifest alone never grants completed reuse.
        if any(validation.get(key) != value for key, value in fresh.items()):
            return None
        return {'state': 'reused', 'job': str(request_path), 'status': str(request_path.parent/'status.json'),
            'duplicate': True, 'post_signature': signature, 'registry': str(registry_path),
            'message': 'Unchanged inputs and published native products verified; no native rebuild needed.'}
    except (OSError, ValueError, KeyError, TypeError):
        return None
