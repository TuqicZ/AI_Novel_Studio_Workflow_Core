import json
from pathlib import Path
import tempfile
import unittest

from backend.video.pipeline import VideoPipeline
from backend.video.voice_cast import VoiceCast, VoiceCastError

POOL = [
    {'edge': 'edge-a', 'minimax': 'mm-a'},
    {'edge': 'edge-b', 'minimax': 'mm-b'},
    {'edge': 'edge-c', 'minimax': 'mm-c'},
]


def settings_for(provider='minimax'):
    return {'video': {'resolution': '640x360'},
            'tts': {'provider': provider, 'voice_pool': [dict(entry) for entry in POOL],
                    'emotion_speed': {'平静': 1.0}}}


class VoiceCastTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)

    def make_cast(self, book_id=5, provider='minimax'):
        return VoiceCast(self.root, book_id, settings_for(provider))

    def test_first_episode_persists_mapping_for_legacy_project(self):
        cast = self.make_cast()
        mapped = cast.voice_for('Alice')
        self.assertEqual(mapped['minimax'], 'mm-a')
        mapping_file = self.root / 'config/voices_book_5.json'
        self.assertTrue(mapping_file.is_file())
        stored = json.loads(mapping_file.read_text(encoding='utf-8'))
        self.assertEqual(stored['assignments']['Alice']['minimax'], 'mm-a')

    def test_order_change_does_not_change_existing_mapping(self):
        cast = self.make_cast()
        cast.register_cast(['Alice', 'Bob'])
        alice = cast.voice_for('Alice')
        bob = cast.voice_for('Bob')
        cast.register_cast(['Bob', 'Alice'])
        self.assertEqual(cast.voice_for('Alice'), alice)
        self.assertEqual(cast.voice_for('Bob'), bob)

    def test_new_cast_after_restart_reuses_mapping(self):
        first = self.make_cast()
        first.register_cast(['Alice', 'Bob'])
        expected = first.voice_for('Bob')
        second = self.make_cast()
        self.assertEqual(second.voice_for('Bob'), expected)

    def test_first_episode_order_is_independent_when_cast_is_known(self):
        forward = VoiceCast(self.root, 10, settings_for())
        forward.register_cast(['Alice', 'Bob'])
        reverse = VoiceCast(self.root, 11, settings_for())
        reverse.register_cast(['Bob', 'Alice'])
        self.assertEqual(forward.voice_for('Alice')['minimax'],
                         reverse.voice_for('Alice')['minimax'])
        self.assertEqual(forward.voice_for('Bob')['minimax'],
                         reverse.voice_for('Bob')['minimax'])

    def test_alias_resolves_to_canonical_character_voice(self):
        cast = self.make_cast()
        cast.register_cast([{'name': 'Alice', 'aliases': ['小艾', 'A']}])
        canonical = cast.voice_for('Alice')
        self.assertEqual(cast.voice_for('小艾'), canonical)
        self.assertEqual(cast.voice_for(' A '), canonical)

    def test_user_override_wins_and_persists(self):
        cast = self.make_cast()
        cast.voice_for('Alice')
        cast.set_override('Alice', 'minimax', 'custom-voice')
        self.assertEqual(cast.voice_for('Alice')['minimax'], 'custom-voice')
        reloaded = self.make_cast()
        self.assertEqual(reloaded.voice_for('Alice')['minimax'], 'custom-voice')

    def test_incompatible_override_degrades_visibly_to_pool_voice(self):
        cast = self.make_cast(provider='minimax')
        cast.register_cast(['Alice'])
        cast.set_override('Alice', 'edge', 'edge-only')
        mapped = cast.voice_for('Alice')
        self.assertEqual(mapped['minimax'], 'mm-a')
        self.assertNotEqual(mapped.get('minimax'), 'edge-only')
        self.assertTrue(any('minimax' in warning for warning in cast.warnings))

    def test_provider_switch_uses_provider_specific_ids(self):
        minimax = self.make_cast(provider='minimax')
        minimax.register_cast(['Alice'])
        minimax.set_override('Alice', 'minimax', 'mm-override')
        edge = self.make_cast(provider='edge')
        mapped = edge.voice_for('Alice')
        self.assertEqual(mapped['edge'], 'edge-a')
        self.assertEqual(mapped['minimax'], 'mm-override')

    def test_books_are_configured_independently(self):
        first = self.make_cast(book_id=20)
        first.set_override('Alice', 'minimax', 'book-20-voice')
        second = self.make_cast(book_id=21)
        self.assertEqual(first.voice_for('Alice')['minimax'], 'book-20-voice')
        self.assertEqual(second.voice_for('Alice')['minimax'], 'mm-a')
        self.assertTrue((self.root / 'config/voices_book_20.json').is_file())
        self.assertTrue((self.root / 'config/voices_book_21.json').is_file())

    def test_corrupted_mapping_file_raises_explicit_error(self):
        path = self.root / 'config/voices_book_30.json'
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text('{not-json', encoding='utf-8')
        with self.assertRaises(VoiceCastError):
            self.make_cast(book_id=30)


class FakeDirector:
    def __init__(self, shots):
        self.shots = shots

    def direct_episode(self, episode):
        return {'scenes': [{'shots': self.shots}], 'directed_by': 'fake'}


class FakeImage:
    def available(self):
        return False

    def generate(self, *arguments, **options):
        raise AssertionError('image provider must not be called')


class FakeVideo:
    def available(self):
        return False

    def generate(self, *arguments, **options):
        raise AssertionError('video provider must not be called')


class FakeSpeech:
    def __init__(self):
        self.voices = []

    def synthesize(self, text, destination, voice=None, speed=1.0):
        self.voices.append(dict(voice or {}))
        destination = Path(destination)
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_bytes(b'audio')
        return destination


class FakeComposer:
    def compose(self, shots, frames_map, audio_map, workdir, destination, progress=None, clips_map=None):
        Path(destination).write_bytes(b'video')
        if progress:
            progress(100, 'composed')
        return Path(destination)


class PipelineVoiceIntegrationTests(unittest.TestCase):
    def test_cross_episode_order_change_keeps_same_voice(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        root = Path(temporary.name)
        episode = root / 'episode.json'

        def run(shots, ep_no):
            episode.write_text(json.dumps({'book_id': 12, 'episode': ep_no}), encoding='utf-8')
            speech = FakeSpeech()
            pipeline = VideoPipeline(
                root, settings=settings_for(),
                director=FakeDirector(shots), tts=speech, sdxl=FakeImage(),
                svd=FakeVideo(), composer=FakeComposer(),
            )
            result = pipeline.run(episode)
            return speech.voices, result

        first_voices, first_result = run([
            {'prompt': 'a', 'speaker': 'Alice', 'dialogue': 'one', 'duration': 4},
            {'prompt': 'b', 'speaker': 'Bob', 'dialogue': 'two', 'duration': 4},
        ], 1)
        second_voices, second_result = run([
            {'prompt': 'c', 'speaker': 'Bob', 'dialogue': 'three', 'duration': 4},
            {'prompt': 'd', 'speaker': 'Alice', 'dialogue': 'four', 'duration': 4},
        ], 2)
        self.assertEqual(first_voices[0], second_voices[1])
        self.assertEqual(first_voices[1], second_voices[0])
        self.assertIn('voice_warnings', first_result)
        self.assertIn('voice_warnings', second_result)


if __name__ == '__main__':
    unittest.main()
