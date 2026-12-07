"""Run the Grok manifest's actual stdio command from a detached copy."""
import json
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]


def frame(id_, method, params=None):
    result = {'jsonrpc': '2.0', 'method': method}
    if id_ is not None:
        result['id'] = id_
    if params is not None:
        result['params'] = params
    return json.dumps(result).encode() + b'\n'


INIT = frame(1, 'initialize', {'protocolVersion': '2025-11-25', 'capabilities': {},
                               'clientInfo': {'name': 'fixture', 'version': '1'}})
READY = frame(None, 'notifications/initialized')


class GrokMcp(unittest.TestCase):
    def run_server(self, frames, *, status=0):
        with tempfile.TemporaryDirectory(prefix='grok-desk-') as tmp:
            base = Path(tmp)
            plugin = base / 'detached plugin root'
            for path in ('.grok-plugin', 'grok', 'escalation_desk'):
                shutil.copytree(ROOT / path, plugin / path, ignore=shutil.ignore_patterns('__pycache__'))
            manifest = json.loads((plugin / '.grok-plugin/plugin.json').read_text())
            self.assertNotIn('hooks', manifest)
            config = manifest['mcpServers']['escalation-desk']
            argv = [config['command'], *(arg.replace('${GROK_PLUGIN_ROOT}', str(plugin)) for arg in config['args'])]
            cwd = base / 'user checkout'
            cwd.mkdir()
            before = sorted(base.rglob('*'))
            process = subprocess.run(argv, input=b''.join(frames), capture_output=True, cwd=cwd, timeout=4)
            self.assertEqual(process.returncode, status, process.stderr)
            self.assertEqual(process.stderr, b'')
            self.assertEqual(sorted(base.rglob('*')), before)
            return [json.loads(line) for line in process.stdout.splitlines()]

    def call(self, actions):
        return frame(4, 'tools/call', {'name': 'review_plan', 'arguments': {'action_kinds': actions}})

    def test_handshake_and_read_only_tool_inventory(self):
        init, listing = self.run_server([INIT, READY, frame(2, 'tools/list')])
        self.assertEqual(init['result']['protocolVersion'], '2025-11-25')
        [tool] = listing['result']['tools']
        self.assertEqual(tool['name'], 'review_plan')
        self.assertIs(tool['annotations']['readOnlyHint'], True)

    def test_mixed_plan_uses_real_default_policy_unknowns_remain_held(self):
        _, response = self.run_server([INIT, READY, self.call(['read_state', 'refund', 'typo', 'add_note'])])
        verdict = json.loads(response['result']['content'][0]['text'])
        self.assertEqual(verdict['default_auto_indexes'], [0, 3])
        self.assertEqual(verdict['held_indexes'], [1, 2])
        self.assertIs(verdict['needs_human'], True)
        self.assertIs(verdict['authorizes_execution'], False)
        self.assertNotIn('typo', json.dumps(response))

    def test_even_default_auto_is_not_authorization(self):
        _, response = self.run_server([INIT, READY, self.call(['read_state'])])
        verdict = json.loads(response['result']['content'][0]['text'])
        self.assertEqual(verdict['default_auto_indexes'], [0])
        self.assertIs(verdict['needs_human'], False)
        self.assertIs(verdict['authorizes_execution'], False)

    def test_invalid_or_empty_labels_return_no_verdict(self):
        _, *responses = self.run_server([INIT, READY, self.call([]), self.call(['']), self.call([1]), self.call(['read_state'] * 33)])
        self.assertEqual([r['error']['code'] for r in responses], [-32602] * 4)

    def test_no_mcp_tool_without_initialization_or_for_dispatch(self):
        early, _, denied = self.run_server([self.call(['read_state']), INIT, READY,
            frame(2, 'tools/call', {'name': 'dispatch', 'arguments': {}})])
        self.assertEqual(early['error']['code'], -32002)
        self.assertEqual(denied['error']['code'], -32602)

    def test_duplicate_keys_cannot_hide_a_sensitive_action(self):
        duplicate = (b'{"jsonrpc":"2.0","id":5,"method":"tools/call","params":'
                     b'{"name":"review_plan","arguments":{"action_kinds":["refund"],'
                     b'"action_kinds":["read_state"]}}}\n')
        _, rejected = self.run_server([INIT, READY, duplicate])
        self.assertEqual(rejected['error']['code'], -32700)
        self.assertNotIn('result', rejected)

    def test_non_json_constants_are_rejected_even_in_ignored_params(self):
        invalid = [b'{"jsonrpc":"2.0","id":7,"method":"ping","params":{"ignored":' + value + b'}}\n'
                   for value in (b'NaN', b'Infinity', b'-Infinity')]
        replies = self.run_server([*invalid, frame(8, 'ping')])
        self.assertEqual([r['error']['code'] for r in replies[:-1]], [-32700] * len(invalid))
        self.assertEqual(replies[-1]['result'], {})

    def test_oversized_frame_stops_before_processing(self):
        self.assertEqual(self.run_server([b' ' * (128 * 1024 + 1)], status=1), [])
