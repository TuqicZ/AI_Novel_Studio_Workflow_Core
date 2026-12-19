import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from backend.video.contracts import DEGRADE, STRICT, StageFailed, StageOutcome
from backend.video.validation import (
    ContractError, validate_episode, validate_resolution, validate_shots,
)
from backend.video.pipeline import VideoPipeline


class FakeDirector:
    def __init__(self, shots):
        self.shots = shots
        self.calls = 0

    def direct_episode(self, episode):
        self.calls += 1
        return {'scenes': [{'shots': self.shots}], 'directed_by': 'fake-director'}


class FakeImage:
    def __init__(self, available=True, error=None):
        self.is_available = available
        self.error = error
        self.calls = []

    def available(self):
        return self.is_available

    def generate(self, prompt, destination, **options):
        self.calls.append(prompt)
        if self.error:
            raise self.error
        destination = Path(destination)
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_bytes(b'image')
        return destination


class FakeVideo:
    def __init__(self, available=True, error=None):
        self.is_available = available
        self.error = error
        self.calls = []

    def available(self):
        return self.is_available

    def generate(self, image_path, destination, **options):
        self.calls.append(image_path)
        if self.error:
            raise self.error
        destination = Path(destination)
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_bytes(b'clip')
        return destination


class FakeSpeech:
    def __init__(self, result='audio', error=None):
        self.result = result
        self.error = error
        self.calls = []

    def synthesize(self, text, destination, voice=None, speed=1.0):
        self.calls.append((text, voice, speed))
        if self.error:
            raise self.error
        if self.result is None:
            return None
        destination = Path(destination)
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_bytes(b'audio')
        return destination


class FakeComposer:
    def __init__(self, error=None):
        self.error = error
        self.calls = []

    def compose(self, shots, frames_map, audio_map, workdir, destination,
                progress=None, clips_map=None):
        self.calls.append((shots, dict(frames_map), dict(audio_map), dict(clips_map or {})))
        if self.error:
            raise self.error
        Path(destination).write_bytes(b'video')
        if progress:
            progress(100, 'composed')
        return Path(destination)


class ContractTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.shots = [
            {'prompt': 'first scene', 'speaker': 'Alice', 'dialogue': 'Hello',
             'emotion': 'excited', 'duration': 4},
            {'prompt': 'second scene', 'speaker': 'Bob', 'dialogue': 'Hi',
             'duration': 4},
        ]
        self.episode = self.root / 'episode.json'
        self.episode.write_text(json.dumps({'book_id': 3, 'episode': 1}), encoding='utf-8')

    def make_pipeline(self, *, policy=DEGRADE, resolution='640x360', director=None,
                      image=None, video=None, speech=None, composer=None, shots=None):
        self.director = director or FakeDirector(shots if shots is not None else self.shots)
        self.image = image or FakeImage()
        self.video = video or FakeVideo()
        self.speech = speech or FakeSpeech()
        self.composer = composer or FakeComposer()
        return VideoPipeline(
            self.root,
            settings={'video': {'resolution': resolution}, 'tts': {'voice_pool': [{'edge': 'a'}]}},
            director=self.director, tts=self.speech, sdxl=self.image, svd=self.video,
            composer=self.composer, policy=policy,
        )

    def test_injected_fakes_replace_real_providers(self):
        names = ('DirectorAgent', 'TTS', 'SDXLGenerator', 'SVDGenerator', 'Composer')
        patches = [patch(f'backend.video.pipeline.{name}',
                         side_effect=AssertionError('real provider was constructed'))
                   for name in names]
        for replacement in patches:
            replacement.start()
            self.addCleanup(replacement.stop)
        pipeline = self.make_pipeline()
        result = pipeline.run(self.episode)
        self.assertEqual(result['frames_generated'], 2)
        self.assertEqual(result['providers']['director'], 'FakeDirector')
        self.assertEqual(result['providers']['composer'], 'FakeComposer')

    def test_invalid_resolution_fails_before_director_runs(self):
        pipeline = self.make_pipeline(resolution='1281x720')
        with self.assertRaises(ContractError):
            pipeline.run(self.episode)
        self.assertEqual(self.director.calls, 0)
        self.assertEqual(self.image.calls, [])

    def test_missing_required_shot_field_fails_before_generation(self):
        shots = [{'prompt': 'only prompt'}]
        pipeline = self.make_pipeline(shots=shots)
        with self.assertRaisesRegex(ContractError, 'missing required fields'):
            pipeline.run(self.episode)
        self.assertEqual(self.image.calls, [])
        self.assertEqual(self.composer.calls, [])

    def test_illegal_shot_duration_fails_before_generation(self):
        shots = [{'prompt': 'scene', 'duration': 30}]
        pipeline = self.make_pipeline(shots=shots)
        with self.assertRaisesRegex(ContractError, 'duration'):
            pipeline.run(self.episode)
        self.assertEqual(self.speech.calls, [])
        self.assertEqual(self.composer.calls, [])

    def test_degrade_policy_reports_providers_and_reasons(self):
        pipeline = self.make_pipeline(
            image=FakeImage(error=RuntimeError('no image')),
            video=FakeVideo(error=RuntimeError('no video')),
            speech=FakeSpeech(result=None),
        )
        result = pipeline.run(self.episode)
        self.assertTrue(result['degraded'])
        self.assertEqual(result['policy'], DEGRADE)
        self.assertEqual(result['providers']['image'], 'FakeImage')
        image_reasons = [s['reason'] for s in result['stages'] if s['stage'] == 'image']
        self.assertTrue(all('no image' in reason for reason in image_reasons))
        statuses = {(s['stage'], s['status']) for s in result['stages']}
        self.assertIn(('image', 'degraded'), statuses)
        self.assertIn(('video', 'skipped'), statuses)
        self.assertIn(('speech', 'degraded'), statuses)
        self.assertIn(('compose', 'success'), statuses)
        self.assertEqual(len(self.composer.calls), 1)

    def test_video_failure_is_recorded_as_degraded_static_frame(self):
        pipeline = self.make_pipeline(video=FakeVideo(error=RuntimeError('no video')))
        result = pipeline.run(self.episode)
        video_stages = [s for s in result['stages'] if s['stage'] == 'video']
        self.assertTrue(video_stages)
        self.assertTrue(all(s['status'] == 'degraded' for s in video_stages))
        self.assertIn('no video', video_stages[0]['reason'])

    def test_strict_policy_raises_when_a_stage_degrades(self):
        pipeline = self.make_pipeline(policy=STRICT, image=FakeImage(error=RuntimeError('broken')))
        with self.assertRaises(StageFailed) as context:
            pipeline.run(self.episode)
        self.assertEqual(context.exception.outcome.stage, 'image')
        self.assertEqual(self.composer.calls, [])

    def test_strict_policy_raises_when_required_provider_is_unavailable(self):
        pipeline = self.make_pipeline(policy=STRICT, image=FakeImage(available=False))
        with self.assertRaises(StageFailed):
            pipeline.run(self.episode)
        self.assertEqual(self.composer.calls, [])

    def test_compose_failure_marks_stage_failed_and_propagates(self):
        pipeline = self.make_pipeline(composer=FakeComposer(error=RuntimeError('compose broke')))
        with self.assertRaisesRegex(RuntimeError, 'compose broke'):
            pipeline.run(self.episode)
        self.assertEqual(pipeline._outcomes[-1].status, 'failed')
        self.assertEqual(pipeline._outcomes[-1].stage, 'compose')

    def test_unknown_policy_is_rejected(self):
        with self.assertRaises(ContractError):
            self.make_pipeline(policy='yolo')

    def test_contract_helpers_accept_existing_episode_fixture(self):
        fixture = Path(__file__).resolve().parents[1] / 'episodes/book_1_EP001.json'
        episode = json.loads(fixture.read_text(encoding='utf-8'))
        self.assertIs(validate_episode(episode), episode)
        self.assertEqual(validate_resolution('1280x720'), (1280, 720))
        self.assertEqual(validate_shots(self.shots), self.shots)

    def test_stage_outcome_serializes_all_fields(self):
        outcome = StageOutcome(stage='image', status='degraded', provider='placeholder',
                               shot=2, reason='missing model', artifact='x.png')
        self.assertEqual(outcome.as_dict(), {
            'stage': 'image', 'status': 'degraded', 'provider': 'placeholder',
            'shot': 2, 'reason': 'missing model', 'artifact': 'x.png',
        })


if __name__ == '__main__':
    unittest.main()
