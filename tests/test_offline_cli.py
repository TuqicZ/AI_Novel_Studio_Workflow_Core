import unittest
from unittest.mock import patch

import run_video


class VideoCliTests(unittest.TestCase):
    def test_episode_argument_is_required(self):
        with self.assertRaises(SystemExit):
            run_video.build_parser().parse_args([])

    def test_parser_defaults(self):
        args = run_video.build_parser().parse_args(['--episode', 'episodes/episode.json'])
        self.assertEqual(args.episode, 'episodes/episode.json')
        self.assertIsNone(args.config)
        self.assertFalse(args.regenerate)

    def test_regenerate_flag_is_parsed(self):
        args = run_video.build_parser().parse_args(['--episode', 'e.json', '--regenerate'])
        self.assertTrue(args.regenerate)

    def test_main_forwards_regenerate_to_pipeline(self):
        with patch.object(run_video, 'VideoPipeline') as pipeline, \
                patch.object(run_video, 'print'), \
                patch('sys.argv', ['run_video.py', '--episode', 'episode.json', '--regenerate']):
            pipeline.return_value.run.return_value = {'video': 'result.mp4'}
            run_video.main()
        pipeline.return_value.run.assert_called_once()
        self.assertTrue(pipeline.return_value.run.call_args.kwargs['regenerate'])
        self.assertEqual(pipeline.return_value.run.call_args.args[0], 'episode.json')


if __name__ == '__main__':
    unittest.main()
