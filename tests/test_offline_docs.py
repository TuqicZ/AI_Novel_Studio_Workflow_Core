from pathlib import Path
import re
import unittest
from urllib.parse import unquote, urlsplit
import xml.etree.ElementTree as ET


ROOT = Path(__file__).resolve().parents[1]
READMES = ('README.md', 'README.en.md', 'README.ja.md', 'README.zh-TW.md')
DOCUMENTS = (*READMES, 'CONTRIBUTING.md', '使用手册.md', 'tests/README.md')


class DocumentationTests(unittest.TestCase):
    def test_each_readme_links_all_languages_and_shared_workflow_image(self):
        for filename in READMES:
            with self.subTest(document=filename):
                content = (ROOT / filename).read_text(encoding='utf-8')
                self.assertTrue(content.startswith('# AI Novel Studio'))
                for target in (*READMES, 'docs/assets/workflow.svg', 'CONTRIBUTING.md'):
                    self.assertIn(f']({target})', content)

    def test_local_inline_links_resolve_inside_repository(self):
        for filename in DOCUMENTS:
            document = ROOT / filename
            content = document.read_text(encoding='utf-8')
            for link in re.findall(r'\]\(([^\s)]+)\)', content):
                parsed = urlsplit(link)
                if parsed.scheme or parsed.netloc or not parsed.path:
                    continue
                with self.subTest(document=filename, link=link):
                    target = (document.parent / unquote(parsed.path)).resolve()
                    self.assertTrue(target.is_relative_to(ROOT))
                    self.assertTrue(target.is_file(), f'Missing local link: {target}')

    def test_translations_keep_essential_commands_and_configuration_names(self):
        required = (
            'git switch ft_20260221_devlop_branch',
            'run_workflow.py --input novels/input/demo_novel.txt --episodes 2',
            'run_video.py --episode episodes/book_1_EP001.json',
            'python tests/run_offline.py',
            'requirements-dev.txt', 'ollama.enabled=false',
            'svd.python_path', 'tts.provider', 'ffmpeg.binary',
            '--host 127.0.0.1 --port 8000',
        )
        for filename in READMES:
            content = (ROOT / filename).read_text(encoding='utf-8')
            for token in required:
                with self.subTest(document=filename, token=token):
                    self.assertIn(token, content)

    def test_fenced_examples_are_closed(self):
        for filename in DOCUMENTS:
            content = (ROOT / filename).read_text(encoding='utf-8')
            with self.subTest(document=filename):
                fences = sum(line.startswith('```') for line in content.splitlines())
                self.assertEqual(fences % 2, 0)

    def test_workflow_svg_has_accessible_text_and_no_active_content(self):
        root = ET.parse(ROOT / 'docs/assets/workflow.svg').getroot()
        namespace = '{http://www.w3.org/2000/svg}'
        self.assertEqual(root.tag, namespace + 'svg')
        self.assertEqual(root.attrib['viewBox'], '0 0 1200 640')
        for name in ('title', 'desc'):
            element = root.find(namespace + name)
            self.assertIsNotNone(element)
            self.assertTrue(''.join(element.itertext()).strip())
        for element in root.iter():
            self.assertNotIn(element.tag, (namespace + 'script', namespace + 'foreignObject'))
            for attribute, value in element.attrib.items():
                name = attribute.rsplit('}', 1)[-1].lower()
                self.assertFalse(name.startswith('on'))
                if name == 'href':
                    self.assertTrue(value.startswith('#'))


if __name__ == '__main__':
    unittest.main()