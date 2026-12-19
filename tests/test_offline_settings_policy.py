from pathlib import Path
import tempfile
import unittest

from backend.video.contracts import DEGRADE, STRICT
from backend.video.pipeline import VideoPipeline
from backend.video.validation import ContractError


class Provider:
    def available(self):
        return False


class SettingsPolicyTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)

    def make_pipeline(self, settings, policy=None):
        return VideoPipeline(
            self.root, settings=settings, director=Provider(), tts=Provider(),
            sdxl=Provider(), svd=Provider(), composer=Provider(), policy=policy,
        )

    def test_default_policy_is_degrade(self):
        pipeline = self.make_pipeline({'video': {'resolution': '640x360'}})
        self.assertEqual(pipeline.policy, DEGRADE)

    def test_settings_policy_is_used(self):
        pipeline = self.make_pipeline({'video': {'resolution': '640x360', 'policy': 'strict'}})
        self.assertEqual(pipeline.policy, STRICT)

    def test_explicit_policy_overrides_settings(self):
        pipeline = self.make_pipeline(
            {'video': {'resolution': '640x360', 'policy': 'strict'}}, policy='degrade',
        )
        self.assertEqual(pipeline.policy, DEGRADE)

    def test_invalid_settings_policy_is_rejected(self):
        with self.assertRaises(ContractError):
            self.make_pipeline({'video': {'resolution': '640x360', 'policy': 'yolo'}})


if __name__ == '__main__':
    unittest.main()
