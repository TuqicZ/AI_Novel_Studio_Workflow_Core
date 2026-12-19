import json
from pathlib import Path
import tempfile
import threading
import unittest

from backend.video.contracts import DEGRADE, STRICT, StageFailed
from backend.video.episode_lock import EpisodeBusy
from backend.video.pipeline import VideoPipeline


BASE_SHOTS = [
    {'prompt': 'p1', 'speaker': 'Alice', 'dialogue': 'd1', 'emotion': '平静', 'duration': 4},
    {'prompt': 'p2', 'speaker': 'Bob', 'dialogue': 'd2', 'emotion': '平静', 'duration': 4},
]


def settings(resolution='640x360'):
    return {
        'video': {'resolution': resolution},
        'tts': {'provider': 'minimax', 'voice_pool': [
            {'edge': 'edge-a', 'minimax': 'mm-a'},
            {'edge': 'edge-b', 'minimax': 'mm-b'},
        ], 'emotion_speed': {'平静': 1.0}},
    }


class FakeDirector:
    def __init__(self, shots):
        self.shots = shots
        self.calls = 0

    def direct_episode(self, episode):
        self.calls += 1
        return {'scenes': [{'shots': self.shots}], 'directed_by': 'fake-director'}


class FakeImage:
    def __init__(self, available=True, fail_prompts=()):
        self.is_available = available
        self.fail_prompts = set(fail_prompts)
        self.calls = []

    def available(self):
        return self.is_available

    def generate(self, prompt, destination, **options):
        self.calls.append(prompt)
        if prompt in self.fail_prompts:
            raise RuntimeError(f'image failed for {prompt}')
        destination = Path(destination)
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_bytes(b'image:' + prompt.encode('utf-8'))
        return destination


class FakeVideo:
    def __init__(self, available=True):
        self.is_available = available
        self.calls = []

    def available(self):
        return self.is_available

    def generate(self, image_path, destination, **options):
        self.calls.append(Path(image_path).name)
        destination = Path(destination)
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_bytes(b'clip')
        return destination


class FakeSpeech:
    def __init__(self):
        self.calls = []

    def synthesize(self, text, destination, voice=None, speed=1.0):
        self.calls.append(text)
        destination = Path(destination)
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_bytes(b'audio')
        return destination


class FakeComposer:
    def __init__(self, content=b'video', error=None):
        self.content = content
        self.error = error
        self.calls = 0

    def compose(self, shots, frames_map, audio_map, workdir, destination,
                progress=None, clips_map=None):
        self.calls += 1
        if self.error:
            raise self.error
        Path(destination).write_bytes(self.content)
        if progress:
            progress(100, 'composed')
        return Path(destination)


class BlockingImage(FakeImage):
    def __init__(self):
        super().__init__()
        self.started = threading.Event()
        self.release = threading.Event()

    def generate(self, prompt, destination, **options):
        self.calls.append(prompt)
        self.started.set()
        if not self.release.wait(10):
            raise RuntimeError('test did not release generator')
        destination = Path(destination)
        destination.write_bytes(b'image')
        return destination


class ResumeTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.episode = self.root / 'episode.json'
        self.write_episode(1)

    def write_episode(self, marker):
        self.episode.write_text(json.dumps({
            'book_id': 7, 'episode': 1, 'title': f'variant-{marker}',
        }), encoding='utf-8')

    def pipeline(self, *, policy=DEGRADE, shots=None, image=None, video=None,
                 speech=None, composer=None, director=None, resolution='640x360'):
        self.director = director or FakeDirector(shots if shots is not None else BASE_SHOTS)
        self.image = image or FakeImage()
        self.video = video or FakeVideo()
        self.speech = speech or FakeSpeech()
        self.composer = composer or FakeComposer()
        return VideoPipeline(
            self.root, settings=settings(resolution), policy=policy,
            director=self.director, tts=self.speech, sdxl=self.image,
            svd=self.video, composer=self.composer,
        )

    def output_dir(self):
        return self.root / 'output/book_7/EP001'

    def test_interrupted_run_resumes_completed_stages(self):
        first = self.pipeline(policy=STRICT, image=FakeImage(fail_prompts=['p2']))
        with self.assertRaises(StageFailed):
            first.run(self.episode)
        self.assertEqual(self.director.calls, 1)
        self.assertEqual(self.image.calls, ['p1', 'p2'])
        self.assertTrue((self.output_dir() / 'manifest.json').is_file())

        resumed = self.pipeline(policy=STRICT)
        result = resumed.run(self.episode)
        self.assertEqual(self.director.calls, 0)
        self.assertEqual(self.image.calls, ['p2'])
        self.assertEqual(self.video.calls, ['shot_002.png'])
        self.assertEqual(self.speech.calls, ['d2'])
        self.assertGreaterEqual(result['reused_stages'], 4)
        self.assertTrue(Path(result['video']).is_file())

    def test_missing_artifact_is_regenerated_but_other_stages_are_reused(self):
        result = self.pipeline().run(self.episode)
        original = json.loads(Path(result['manifest']).read_text(encoding='utf-8'))
        shot_one = original['shots']['1']
        assert shot_one['image']['path'] == 'frames/shot_001.png'
        (self.output_dir() / 'frames/shot_001.png').unlink()
        (self.output_dir() / 'clips/shot_001.mp4').unlink()

        rerun = self.pipeline().run(self.episode)
        self.assertEqual(self.director.calls, 0)
        self.assertEqual(self.image.calls, ['p1'])
        self.assertEqual(self.video.calls, ['shot_001.png'])
        self.assertEqual(self.speech.calls, [])
        self.assertGreaterEqual(rerun['reused_stages'], 4)

    def test_prompt_change_invalidates_only_affected_shot(self):
        first = self.pipeline().run(self.episode)
        first_fingerprint = json.loads(
            Path(first['manifest']).read_text(encoding='utf-8'))['shots']['1']['image']['fingerprint']

        changed_shots = [dict(BASE_SHOTS[0], prompt='p1-new'), dict(BASE_SHOTS[1])]
        self.write_episode(2)
        second = self.pipeline(shots=changed_shots).run(self.episode)
        self.assertEqual(self.director.calls, 1)
        self.assertEqual(self.image.calls, ['p1-new'])
        self.assertEqual(self.video.calls, ['shot_001.png'])
        self.assertEqual(self.speech.calls, [])
        self.assertEqual(second['reused_stages'], 4)
        manifest = json.loads(Path(second['manifest']).read_text(encoding='utf-8'))
        self.assertNotEqual(manifest['shots']['1']['image']['fingerprint'], first_fingerprint)

    def test_resolution_change_invalidates_image_and_video_not_audio(self):
        self.pipeline().run(self.episode)
        self.pipeline(resolution='800x450').run(self.episode)
        self.assertEqual(self.image.calls, ['p1', 'p2'])
        self.assertEqual(self.video.calls, ['shot_001.png', 'shot_002.png'])
        self.assertEqual(self.speech.calls, [])

    def test_failed_composition_keeps_previous_video_and_success_replaces_atomically(self):
        first = self.pipeline(composer=FakeComposer(content=b'first-video')).run(self.episode)
        final = Path(first['video'])
        self.assertEqual(final.read_bytes(), b'first-video')

        with self.assertRaises(RuntimeError):
            self.pipeline(composer=FakeComposer(error=RuntimeError('compose broke'))).run(self.episode)
        self.assertEqual(final.read_bytes(), b'first-video')

        third = self.pipeline(composer=FakeComposer(content=b'second-video')).run(self.episode)
        self.assertEqual(final.read_bytes(), b'second-video')
        self.assertEqual(Path(third['video']), final)

    def test_explicit_regenerate_ignores_cached_stages(self):
        self.pipeline().run(self.episode)
        result = self.pipeline().run(self.episode, regenerate=True)
        self.assertEqual(self.director.calls, 1)
        self.assertEqual(self.image.calls, ['p1', 'p2'])
        self.assertEqual(self.video.calls, ['shot_001.png', 'shot_002.png'])
        self.assertEqual(self.speech.calls, ['d1', 'd2'])
        self.assertTrue(result['regenerate'])
        self.assertEqual(result['reused_stages'], 0)

    def test_concurrent_submit_is_rejected_without_deleting_artifacts(self):
        output = self.output_dir()
        (output / 'frames').mkdir(parents=True, exist_ok=True)
        sentinel = output / 'frames/keep.txt'
        sentinel.write_text('keep', encoding='utf-8')
        blocking = BlockingImage()
        first = self.pipeline(image=blocking)
        results = {}

        def worker():
            try:
                results['result'] = first.run(self.episode)
            except BaseException as error:
                results['error'] = error

        thread = threading.Thread(target=worker)
        thread.start()
        self.assertTrue(blocking.started.wait(10))
        try:
            with self.assertRaises(EpisodeBusy):
                self.pipeline().run(self.episode)
            self.assertEqual(sentinel.read_text(encoding='utf-8'), 'keep')
        finally:
            blocking.release.set()
            thread.join(15)
        self.assertFalse(thread.is_alive())
        self.assertNotIn('error', results)
        self.assertTrue(Path(results['result']['video']).is_file())

    def test_run_uses_isolated_directory_and_reports_run_id(self):
        result = self.pipeline().run(self.episode)
        self.assertTrue(result['run_id'])
        run_dir = self.output_dir() / 'runs' / result['run_id']
        self.assertTrue((run_dir / 'work').is_dir())
        self.assertTrue(Path(result['script']).is_file())


if __name__ == '__main__':
    unittest.main()
