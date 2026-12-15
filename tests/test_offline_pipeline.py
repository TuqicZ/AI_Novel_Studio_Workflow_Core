import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from backend.video.pipeline import VideoPipeline


class VideoPipelineTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.providers = {}
        for name in ('DirectorAgent', 'TTS', 'SDXLGenerator', 'SVDGenerator', 'Composer'):
            replacement = patch(f'backend.video.pipeline.{name}', autospec=True)
            self.providers[name] = replacement.start().return_value
            self.addCleanup(replacement.stop)
        self.shots = [
            {'prompt': 'first scene', 'speaker': 'Alice', 'dialogue': 'Hello',
             'emotion': 'excited', 'duration': 4},
            {'prompt': 'second scene', 'speaker': 'Bob', 'dialogue': 'Hi',
             'duration': 4},
            {'prompt': 'third scene', 'speaker': 'Alice', 'dialogue': 'Again',
             'duration': 4},
        ]
        self.providers['DirectorAgent'].direct_episode.return_value = {
            'scenes': [{'shots': self.shots}],
        }
        self.providers['SDXLGenerator'].available.return_value = True
        self.providers['SVDGenerator'].available.return_value = True
        for name, method in (('SDXLGenerator', 'generate'), ('SVDGenerator', 'generate'),
                             ('TTS', 'synthesize')):
            getattr(self.providers[name], method).side_effect = self.write_artifact
        self.providers['Composer'].compose.side_effect = self.compose
        self.pipeline = VideoPipeline(self.root, settings={
            'video': {'resolution': '640x360'},
            'tts': {'voice_pool': [{'edge': 'voice-a'}, {'edge': 'voice-b'}],
                    'emotion_speed': {'excited': 1.2, 'invalid': 'not-a-number'}},
        })
        self.episode = self.root / 'episode.json'
        self.episode.write_text(json.dumps({'book_id': 12, 'episode': 2}), encoding='utf-8')
        self.progress = []

    @staticmethod
    def write_artifact(source, destination, **options):
        destination = Path(destination)
        destination.write_bytes(b'test artifact')
        return destination

    @staticmethod
    def compose(shots, frames, audio, workdir, destination, progress=None, clips_map=None):
        Path(destination).write_bytes(b'test video')
        if progress:
            progress(100, 'composed')
        return destination

    def run_episode(self):
        return self.pipeline.run(self.episode, progress=lambda value, message: self.progress.append(value))

    def test_success_passes_generated_artifacts_to_composer(self):
        result = self.run_episode()
        self.assertEqual((result['book_id'], result['episode'], result['shots']), (12, 2, 3))
        self.assertEqual(result['frames_generated'], 3)
        self.assertEqual(result['video_clips'], 3)
        self.assertEqual(result['audio_generated'], 3)
        self.assertTrue(Path(result['video']).is_file())
        self.assertTrue(Path(result['video']).is_relative_to(self.root))
        script = json.loads(Path(result['script']).read_text(encoding='utf-8'))
        self.assertEqual(script['scenes'][0]['shots'], self.shots)
        call = self.providers['Composer'].compose.call_args
        self.assertEqual(call.args[0], self.shots)
        for artifacts in (call.args[1], call.args[2], call.kwargs['clips_map']):
            self.assertEqual(set(artifacts), {1, 2, 3})
            self.assertTrue(all(path.is_file() for path in artifacts.values()))
        self.assertEqual(self.progress[-1], 100)
        self.assertTrue(all(0 <= value <= 100 for value in self.progress))

    def test_missing_models_use_placeholders(self):
        self.providers['SDXLGenerator'].available.return_value = False
        self.providers['SVDGenerator'].available.return_value = False
        result = self.run_episode()
        self.assertFalse(result['sdxl_used'])
        self.assertFalse(result['svd_used'])
        self.assertEqual(result['frames_generated'], 0)
        self.assertEqual(result['video_clips'], 0)
        self.providers['SDXLGenerator'].generate.assert_not_called()
        self.providers['SVDGenerator'].generate.assert_not_called()
        self.providers['Composer'].compose.assert_called_once()

    def test_image_failure_degrades_without_invoking_video_generation(self):
        self.providers['SDXLGenerator'].generate.side_effect = RuntimeError('image unavailable')
        with self.assertLogs('video', level='WARNING'):
            result = self.run_episode()
        self.assertEqual(result['frames_generated'], 0)
        self.assertEqual(result['video_clips'], 0)
        self.assertEqual(result['audio_generated'], 3)
        self.providers['SVDGenerator'].generate.assert_not_called()
        self.assertTrue(Path(result['video']).is_file())

    def test_video_failure_retains_still_images(self):
        self.providers['SVDGenerator'].generate.side_effect = RuntimeError('video unavailable')
        with self.assertLogs('video', level='WARNING'):
            result = self.run_episode()
        self.assertEqual(result['frames_generated'], 3)
        self.assertEqual(result['video_clips'], 0)
        self.assertEqual(len(self.providers['Composer'].compose.call_args.args[1]), 3)

    def test_unavailable_audio_is_not_passed_to_composer(self):
        self.providers['TTS'].synthesize.side_effect = None
        self.providers['TTS'].synthesize.return_value = None
        result = self.run_episode()
        self.assertEqual(result['audio_generated'], 0)
        self.assertEqual(self.providers['Composer'].compose.call_args.args[2], {})

    def test_blank_dialogue_skips_speech_generation(self):
        for shot in self.shots:
            shot['dialogue'] = '  '
        result = self.run_episode()
        self.assertEqual(result['audio_generated'], 0)
        self.providers['TTS'].synthesize.assert_not_called()

    def test_voice_is_stable_within_one_run_and_emotion_sets_speed(self):
        self.run_episode()
        calls = self.providers['TTS'].synthesize.call_args_list
        self.assertEqual(calls[0].kwargs['voice'], {'edge': 'voice-a'})
        self.assertEqual(calls[1].kwargs['voice'], {'edge': 'voice-b'})
        self.assertEqual(calls[2].kwargs['voice'], calls[0].kwargs['voice'])
        self.assertEqual(calls[0].kwargs['speed'], 1.2)
        self.assertEqual(calls[1].kwargs['speed'], 1.0)
        self.assertEqual(self.pipeline._speed_for('invalid'), 1.0)
        self.assertEqual(self.pipeline._voice_for('  '), {})

    def test_composition_failure_does_not_report_completion(self):
        self.providers['Composer'].compose.side_effect = RuntimeError('composition failed')
        with self.assertRaisesRegex(RuntimeError, 'composition failed'):
            self.run_episode()
        self.assertNotIn(100, self.progress)

    def test_invalid_episode_json_fails_before_generation(self):
        self.episode.write_text('{invalid', encoding='utf-8')
        with self.assertRaises(json.JSONDecodeError):
            self.run_episode()
        self.providers['DirectorAgent'].direct_episode.assert_not_called()


if __name__ == '__main__':
    unittest.main()