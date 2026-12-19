import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from backend.video.pipeline import VideoPipeline
from backend.video.voice_cast import (
    VoiceCastError, build_voice_overrides, parse_voice_override,
)
import run_video


class VoiceOverrideParsingTests(unittest.TestCase):
    def test_parse_valid_override(self):
        self.assertEqual(parse_voice_override('Alice=minimax:male-qn-qingse'),
                         ('Alice', 'minimax', 'male-qn-qingse'))

    def test_invalid_specs_are_rejected(self):
        for spec in ('Alice', 'Alice:minimax', 'Alice=unknown:voice', '=minimax:voice',
                     'Alice=minimax:', ' Alice = edge : zh-CN-YunxiNeural '):
            if spec == ' Alice = edge : zh-CN-YunxiNeural ':
                self.assertEqual(parse_voice_override(spec),
                                 ('Alice', 'edge', 'zh-CN-YunxiNeural'))
                continue
            with self.subTest(spec=spec):
                with self.assertRaises(VoiceCastError):
                    parse_voice_override(spec)

    def test_build_voice_overrides_merges_repeated_specs(self):
        overrides = build_voice_overrides([
            'Alice=minimax:voice-a', 'Alice=edge:voice-b', 'Bob=edge:voice-c',
        ])
        self.assertEqual(overrides, {
            'Alice': {'minimax': 'voice-a', 'edge': 'voice-b'},
            'Bob': {'edge': 'voice-c'},
        })
        self.assertEqual(build_voice_overrides(None), {})

    def test_cli_parser_collects_repeated_override_flags(self):
        args = run_video.build_parser().parse_args([
            '--episode', 'e.json',
            '--voice-override', 'Alice=minimax:voice-a',
            '--voice-override', 'Bob=edge:voice-b',
        ])
        self.assertEqual(args.voice_override, ['Alice=minimax:voice-a', 'Bob=edge:voice-b'])

    def test_main_forwards_parsed_overrides(self):
        with patch.object(run_video, 'VideoPipeline') as pipeline, \
                patch.object(run_video, 'print'), \
                patch('sys.argv', ['run_video.py', '--episode', 'e.json',
                                   '--voice-override', 'Alice=minimax:voice-a']):
            pipeline.return_value.run.return_value = {'video': 'x.mp4'}
            run_video.main()
        self.assertEqual(pipeline.return_value.run.call_args.kwargs['voice_overrides'],
                         {'Alice': {'minimax': 'voice-a'}})


class FakeDirector:
    def direct_episode(self, episode):
        return {'scenes': [{'shots': [
            {'prompt': 'p', 'speaker': 'Alice', 'dialogue': 'hi', 'emotion': '平静', 'duration': 4},
        ]}], 'directed_by': 'fake'}


class FakeImage:
    def available(self):
        return False


class FakeVideo:
    def available(self):
        return False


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
            progress(100, 'done')
        return Path(destination)


class VoiceOverridePipelineTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.episode = self.root / 'episode.json'
        self.episode.write_text(json.dumps({
            'book_id': 4, 'episode': 1, 'characters': ['Alice'],
        }), encoding='utf-8')

    def run_pipeline(self, overrides=None):
        speech = FakeSpeech()
        pipeline = VideoPipeline(
            self.root,
            settings={'video': {'resolution': '640x360'},
                      'tts': {'provider': 'minimax',
                              'voice_pool': [{'edge': 'edge-a', 'minimax': 'mm-a'}]}},
            director=FakeDirector(), tts=speech, sdxl=FakeImage(),
            svd=FakeVideo(), composer=FakeComposer(),
        )
        result = pipeline.run(self.episode, voice_overrides=overrides)
        return speech, result

    def test_override_is_passed_to_speech_provider(self):
        speech, _ = self.run_pipeline({'Alice': {'minimax': 'custom-voice'}})
        self.assertEqual(speech.voices, [{'edge': 'edge-a', 'minimax': 'custom-voice'}])

    def test_same_override_reuses_audio_and_changed_override_regenerates(self):
        speech, _ = self.run_pipeline({'Alice': {'minimax': 'custom-voice'}})
        self.assertEqual(len(speech.voices), 1)
        speech, second = self.run_pipeline({'Alice': {'minimax': 'custom-voice'}})
        self.assertEqual(speech.voices, [])
        self.assertGreaterEqual(second['reused_stages'], 1)
        speech, _ = self.run_pipeline({'Alice': {'minimax': 'other-voice'}})
        self.assertEqual(len(speech.voices), 1)
        self.assertEqual(speech.voices[-1]['minimax'], 'other-voice')


if __name__ == '__main__':
    unittest.main()
