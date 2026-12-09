"""Exercise graph node behavior offline; optional LangGraph runtime is stubbed."""
import asyncio
import importlib.util
import tempfile
import types
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch


def load_nodes():
    """Load node functions without requiring the optional Studio dependency."""
    fake_graph = types.ModuleType('langgraph.graph')
    fake_graph.START, fake_graph.END = '__start__', '__end__'
    fake_graph.StateGraph = MagicMock()
    module_path = Path(__file__).resolve().parents[1] / 'src/agent/partner_graph.py'
    spec = importlib.util.spec_from_file_location('partner_graph_under_test', module_path)
    module = importlib.util.module_from_spec(spec)
    with patch.dict('sys.modules', {'langgraph': types.ModuleType('langgraph'), 'langgraph.graph': fake_graph}):
        spec.loader.exec_module(module)
    return module


class PartnerGraphTests(unittest.TestCase):
    def setUp(self):
        self.nodes = load_nodes()
        async def inline(function, *args):
            return function(*args)
        # Keep this unit test independent of the optional runtime/thread executor.
        thread_patch = patch.object(self.nodes.asyncio, 'to_thread', side_effect=inline)
        thread_patch.start()
        self.addCleanup(thread_patch.stop)

    def test_existing_manifest_is_reused_without_network(self):
        with tempfile.TemporaryDirectory() as directory:
            manifest = Path(directory) / 'partners.json'
            manifest.write_text('{"partners": []}')
            with patch.object(self.nodes, '_download_manifest') as launch:
                result = asyncio.run(self.nodes.discover_partners({'manifest_path': str(manifest)}))
            self.assertEqual(result['manifest_path'], str(manifest))
            launch.assert_not_called()

    def test_discovery_error_is_propagated(self):
        with tempfile.TemporaryDirectory() as directory:
            manifest = str(Path(directory) / 'missing.json')
            with patch.object(self.nodes, '_download_manifest', side_effect=ValueError('directory source unavailable')):
                with self.assertRaisesRegex(RuntimeError, 'directory source unavailable'):
                    asyncio.run(self.nodes.discover_partners({'manifest_path': manifest}))

    def test_limit_and_workers_pass_to_resumable_research(self):
        mocked = AsyncMock(return_value={'partners': 20, 'pending': 17})
        with patch.object(self.nodes, 'run_batch', mocked), patch.object(self.nodes, 'load_env'):
            result = asyncio.run(self.nodes.research_partners({
                'manifest_path': '/tmp/test-manifest.json', 'max_partners': 3,
                'workers': 2, 'no_ai': True, 'retry_failed': True,
                'output_path': '/tmp/test-partners.csv',
            }))
        args = mocked.call_args.args[0]
        self.assertEqual(args.limit, 3)
        self.assertEqual(args.workers, 2)
        self.assertTrue(args.no_ai)
        self.assertTrue(args.retry_failed)
        self.assertEqual(result['csv_path'], '/tmp/test-partners.csv')
        self.assertEqual(result['summary']['partners'], 20)

    def test_zero_limit_means_all_and_invalid_worker_count_fails(self):
        mocked = AsyncMock(return_value={})
        with patch.object(self.nodes, 'run_batch', mocked), patch.object(self.nodes, 'load_env'):
            asyncio.run(self.nodes.research_partners({'manifest_path': '/tmp/test-manifest.json'}))
        self.assertEqual(mocked.call_args.args[0].limit, 0)
        with self.assertRaisesRegex(ValueError, 'workers'):
            asyncio.run(self.nodes.research_partners({'workers': 0}))


if __name__ == '__main__':
    unittest.main()
