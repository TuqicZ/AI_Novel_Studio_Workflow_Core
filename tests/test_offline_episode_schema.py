import json
from pathlib import Path
import tempfile
import unittest

from backend.video.pipeline import VideoPipeline
from backend.workflow.episode_schema import (
    EPISODE_SCHEMA_VERSION, EpisodeSchemaError, describe_migrations, normalize_episode,
)


class EpisodeSchemaTests(unittest.TestCase):
    def test_legacy_episode_is_upgraded_without_mutating_input(self):
        legacy = {'book_id': 3, 'episode': 2, 'scenes': []}
        normalized = normalize_episode(legacy)
        self.assertEqual(normalized['schema_version'], EPISODE_SCHEMA_VERSION)
        self.assertEqual(normalized['scenes'], [])
        self.assertEqual(normalized['characters'], [])
        self.assertEqual(normalized['book_id'], 3)
        self.assertNotIn('schema_version', legacy)

    def test_missing_required_defaults_are_filled(self):
        normalized = normalize_episode({})
        self.assertEqual((normalized['book_id'], normalized['episode']), (0, 1))
        self.assertEqual(normalized['scenes'], [])
        self.assertEqual(normalized['characters'], [])

    def test_future_or_invalid_versions_are_rejected(self):
        for payload in (
            {'schema_version': 99},
            {'schema_version': -1},
            {'schema_version': True},
            {'schema_version': '1'},
            {'scenes': 'not-a-list'},
            ['not', 'a', 'dict'],
        ):
            with self.subTest(payload=payload):
                with self.assertRaises(EpisodeSchemaError):
                    normalize_episode(payload)

    def test_current_version_is_accepted_idempotently(self):
        episode = normalize_episode({'book_id': 1, 'episode': 1, 'schema_version': 1})
        self.assertEqual(normalize_episode(episode), episode)

    def test_migrations_are_described(self):
        self.assertIn(0, describe_migrations())


class FakeDirector:
    def direct_episode(self, episode):
        return {'scenes': [{'shots': [
            {'prompt': 'scene', 'speaker': 'Alice', 'dialogue': 'hi', 'emotion': '平静', 'duration': 4},
        ]}], 'directed_by': 'fake'}


class FakeImage:
    def available(self):
        return False


class FakeVideo:
    def available(self):
        return False


class FakeSpeech:
    def synthesize(self, text, destination, voice=None, speed=1.0):
        destination = Path(destination)
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_bytes(b'audio')
        return destination


class FakeComposer:
    def compose(self, shots, frames_map, audio_map, workdir, destination, progress=None, clips_map=None):
        Path(destination).write_bytes(b'video')
        if progress:
            progress(100, 'done')
        return Path(destination)


class LegacyEpisodePipelineTests(unittest.TestCase):
    def test_pipeline_renders_legacy_episode_without_schema_version(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        root = Path(temporary.name)
        episode_path = root / 'episode.json'
        episode_path.write_text(json.dumps({
            'book_id': 9, 'episode': 1,
            'scenes': [{'scene': 1, 'action': 'action'}],
        }), encoding='utf-8')
        pipeline = VideoPipeline(
            root, settings={'video': {'resolution': '640x360'},
                            'tts': {'provider': 'minimax', 'voice_pool': [{'edge': 'a', 'minimax': 'm'}]}},
            director=FakeDirector(), tts=FakeSpeech(), sdxl=FakeImage(),
            svd=FakeVideo(), composer=FakeComposer(),
        )
        result = pipeline.run(episode_path)
        self.assertEqual(result['book_id'], 9)
        self.assertTrue(Path(result['video']).is_file())

    def test_future_schema_version_fails_before_generation(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        root = Path(temporary.name)
        episode_path = root / 'episode.json'
        episode_path.write_text(json.dumps({'book_id': 9, 'episode': 1, 'schema_version': 99}),
                                encoding='utf-8')
        pipeline = VideoPipeline(
            root, settings={'video': {'resolution': '640x360'}},
            director=FakeDirector(), tts=FakeSpeech(), sdxl=FakeImage(),
            svd=FakeVideo(), composer=FakeComposer(),
        )
        with self.assertRaises(EpisodeSchemaError):
            pipeline.run(episode_path)


if __name__ == '__main__':
    unittest.main()
