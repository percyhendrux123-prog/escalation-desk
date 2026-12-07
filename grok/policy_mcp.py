"""Local MCP transport for the existing default action policy; no desk I/O."""
import json
from pathlib import Path
import re
import sys

# The manifest launches with -BI from any workspace; import only from this package root.
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from escalation_desk.gate import Action, review

TOOL = {
    'name': 'review_plan',
    'description': 'Classify action type labels with the default desk policy. Never authorizes execution.',
    'inputSchema': {
        'type': 'object', 'required': ['action_kinds'], 'additionalProperties': False,
        'properties': {'action_kinds': {'type': 'array', 'minItems': 1, 'maxItems': 32,
            'items': {'type': 'string', 'pattern': '^[a-z0-9_]{1,64}$'}}},
    },
    'annotations': {'readOnlyHint': True, 'destructiveHint': False, 'openWorldHint': False},
}
VERSIONS = ('2025-11-25', '2025-06-18', '2025-03-26', '2024-11-05')
MAX_FRAME = 128 * 1024


def error(code, message):
    return {'error': {'code': code, 'message': message}}


def unique_keys(pairs):
    obj = {}
    for key, value in pairs:
        if key in obj:
            raise ValueError('Duplicate JSON key')
        obj[key] = value
    return obj


def reject_constant(_):
    raise ValueError('Invalid JSON constant')


def review_plan(params):
    if not isinstance(params, dict) or params.get('name') != TOOL['name']:
        return error(-32602, 'Unknown tool')
    args = params.get('arguments')
    if not isinstance(args, dict) or set(args) != {'action_kinds'}:
        return error(-32602, 'Supply only action_kinds')
    kinds = args['action_kinds']
    if not isinstance(kinds, list) or not 1 <= len(kinds) <= 32 or not all(
        isinstance(kind, str) and re.fullmatch(r'[a-z0-9_]{1,64}', kind) for kind in kinds
    ):
        return error(-32602, 'Supply 1–32 action labels using lowercase letters, digits or underscores')
    verdict = review(Action(kind, str(index)) for index, kind in enumerate(kinds))
    content = {'default_auto_indexes': [int(a.detail) for a in verdict.allowed],
               'held_indexes': [int(a.detail) for a in verdict.held],
               'needs_human': verdict.needs_human, 'authorizes_execution': False}
    return {'result': {'content': [{'type': 'text', 'text': json.dumps(content)}]}}


def main():
    negotiated = ready = False
    while line := sys.stdin.buffer.readline(MAX_FRAME + 1):
        if len(line) > MAX_FRAME or not line.endswith(b'\n'):
            return 1
        id_ = None
        try:
            row = json.loads(line.decode('utf-8'), object_pairs_hook=unique_keys, parse_constant=reject_constant)
        except (ValueError, RecursionError):
            response = error(-32700, 'Invalid JSON')
        else:
            if (not isinstance(row, dict) or row.get('jsonrpc') != '2.0' or
                    not isinstance(row.get('method'), str)):
                response = error(-32600, 'Invalid request')
            else:
                method, params = row['method'], row.get('params')
                if 'id' not in row:
                    if negotiated and method == 'notifications/initialized':
                        ready = True
                    continue
                if type(row['id']) not in (str, int):
                    response = error(-32600, 'Invalid request id')
                else:
                    id_ = row['id']
                    if method == 'initialize':
                        version = params.get('protocolVersion') if isinstance(params, dict) else None
                        if negotiated or not isinstance(version, str):
                            response = error(-32602, 'Invalid initialization')
                        else:
                            negotiated = True
                            response = {'result': {'protocolVersion': version if version in VERSIONS else VERSIONS[0],
                                'capabilities': {'tools': {}},
                                'serverInfo': {'name': 'escalation-desk', 'version': '0.1.0'}}}
                    elif method == 'ping':
                        response = {'result': {}}
                    elif not ready:
                        response = error(-32002, 'Initialize the session first')
                    elif method == 'tools/list':
                        response = {'result': {'tools': [TOOL]}}
                    elif method == 'tools/call':
                        response = review_plan(params)
                    else:
                        response = error(-32601, 'Method not found')
        print(json.dumps({'jsonrpc': '2.0', 'id': id_, **response}), flush=True)
    return 0


if __name__ == '__main__':
    sys.exit(main())
