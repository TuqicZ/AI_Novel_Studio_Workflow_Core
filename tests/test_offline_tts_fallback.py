from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from backend.video.tts import TTS, TTSError, resolve_provider_chain


class ProviderChainTests(unittest.TestCase):
    def test_default_chain_is_minimax_then_edge(self):
        self.assertEqual(resolve_provider_chain({}), ['minimax', 'edge'])

    def test_fallback_accepts_string_or_list_and_deduplicates(self):
        self.assertEqual(resolve_provider_chain({'provider': 'minimax', 'fallback': 'edge'}),
                         ['minimax', 'edge'])
        self.assertEqual(
            resolve_provider_chain({'provider': 'edge', 'fallback': ['minimax', 'edge', 'minimax']}),
            ['edge', 'minimax'],
        )

    def test_fallback_null_or_empty_disables_fallback(self):
        self.assertEqual(resolve_provider_chain({'provider': 'edge', 'fallback': None}), ['edge'])
        self.assertEqual(resolve_provider_chain({'provider': 'edge', 'fallback': ''}), ['edge'])

    def test_unknown_provider_is_rejected(self):
        with self.assertRaises(TTSError):
            resolve_provider_chain({'provider': 'unknown'})
        with self.assertRaises(TTSError):
            resolve_provider_chain({'provider': 'edge', 'fallback': 'unknown'})

    def test_invalid_fallback_type_is_rejected(self):
        with self.assertRaises(TTSError):
            resolve_provider_chain({'provider': 'edge', 'fallback': 42})


class FallbackDispatchTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.output = self.root / 'audio.mp3'

    def settings(self, provider='minimax', fallback='edge', api_key='key', edge_enabled=True):
        return {'tts': {
            'provider': provider, 'fallback': fallback,
            'minimax': {'enabled': True, 'api_key': api_key},
            'edge': {'enabled': edge_enabled},
        }}

    def write_audio(self, *arguments, **options):
        Path(arguments[1]).write_bytes(b'audio')

    def test_primary_failure_falls_back_in_configured_order(self):
        tts = TTS(self.settings(provider='minimax', fallback='edge'))
        with patch.object(tts, '_minimax', side_effect=RuntimeError('cloud down')), \
                patch.object(tts, '_edge', side_effect=self.write_audio) as edge:
            result = tts.synthesize('hello', self.output)
        self.assertEqual(result, self.output)
        self.assertEqual(tts.last_provider, 'edge')
        edge.assert_called_once()

    def test_reversed_primary_and_fallback_order(self):
        tts = TTS(self.settings(provider='edge', fallback=['minimax']))
        with patch.object(tts, '_edge', side_effect=RuntimeError('edge down')), \
                patch.object(tts, '_minimax', side_effect=self.write_audio) as minimax:
            result = tts.synthesize('hello', self.output)
        self.assertEqual(result, self.output)
        self.assertEqual(tts.last_provider, 'minimax')
        minimax.assert_called_once()

    def test_disabled_or_unconfigured_provider_is_skipped(self):
        tts = TTS(self.settings(provider='minimax', fallback='edge', api_key=''))
        with patch.object(tts, '_minimax') as minimax, \
                patch.object(tts, '_edge', side_effect=self.write_audio) as edge:
            result = tts.synthesize('hello', self.output)
        self.assertEqual(result, self.output)
        minimax.assert_not_called()
        edge.assert_called_once()

    def test_disabled_edge_can_fail_without_fallback(self):
        tts = TTS(self.settings(provider='minimax', fallback='edge', api_key='', edge_enabled=False))
        with patch.object(tts, '_minimax') as minimax, patch.object(tts, '_edge') as edge:
            with self.assertLogs('tts', level='WARNING'):
                self.assertIsNone(tts.synthesize('hello', self.output))
        minimax.assert_not_called()
        edge.assert_not_called()
        self.assertIsNone(tts.last_provider)

    def test_all_providers_failing_returns_none(self):
        tts = TTS(self.settings())
        with patch.object(tts, '_minimax', side_effect=RuntimeError('bad')), \
                patch.object(tts, '_edge', side_effect=RuntimeError('blocked')):
            with self.assertLogs('tts', level='WARNING'):
                self.assertIsNone(tts.synthesize('hello', self.output))
        self.assertIsNone(tts.last_provider)

    def test_blank_text_does_not_call_providers(self):
        tts = TTS(self.settings())
        with patch.object(tts, '_minimax') as minimax, patch.object(tts, '_edge') as edge:
            self.assertIsNone(tts.synthesize('   ', self.output))
        minimax.assert_not_called()
        edge.assert_not_called()


if __name__ == '__main__':
    unittest.main()
