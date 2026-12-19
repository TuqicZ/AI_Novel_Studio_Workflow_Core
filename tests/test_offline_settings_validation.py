from pathlib import Path
import tempfile
import unittest

from backend.settings import SettingsError, load_settings, validate_settings
from backend.video.pipeline import VideoPipeline


class SettingsValidationTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)

    def test_missing_settings_file_returns_empty_mapping(self):
        self.assertEqual(load_settings(self.root), {})

    def test_valid_file_is_loaded_and_validated(self):
        target = self.root / 'config/settings.json'
        target.parent.mkdir(parents=True)
        target.write_text('{"video": {"resolution": "640x360"}, "encoding_candidates": ["utf-8"]}',
                          encoding='utf-8')
        loaded = load_settings(self.root)
        self.assertEqual(loaded['video']['resolution'], '640x360')
        self.assertIs(validate_settings(loaded), loaded)

    def test_unreadable_or_non_object_settings_raise(self):
        target = self.root / 'config/settings.json'
        target.parent.mkdir(parents=True)
        target.write_text('{broken', encoding='utf-8')
        with self.assertRaises(SettingsError):
            load_settings(self.root)
        target.write_text('[]', encoding='utf-8')
        with self.assertRaises(SettingsError):
            load_settings(self.root)

    def test_invalid_section_types_are_rejected(self):
        for payload in (
            {'video': 'bad'},
            {'tts': []},
            {'tasks': None},
            {'encoding_candidates': 'utf-8'},
            {'encoding_candidates': ['utf-8', 1]},
            [],
        ):
            with self.subTest(payload=payload):
                with self.assertRaises(SettingsError):
                    validate_settings(payload)

    def test_unknown_extra_keys_are_allowed(self):
        data = {'video': {'resolution': '640x360'}, 'custom_experiment': {'enabled': True}}
        self.assertEqual(validate_settings(data), data)

    def test_repository_settings_file_is_valid(self):
        root = Path(__file__).resolve().parents[1]
        data = validate_settings(load_settings(root))
        self.assertIn('video', data)
        self.assertIn('tasks', data)

    def test_pipeline_rejects_invalid_settings_before_generation(self):
        with self.assertRaises(SettingsError):
            VideoPipeline(self.root, settings={'video': 'not-an-object'})


if __name__ == '__main__':
    unittest.main()
