import importlib.util
import sys
import tempfile
import unittest
from pathlib import Path

PLUGIN = Path(__file__).resolve().parents[2]


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


document = load('placeholder_document', PLUGIN / 'skills/inhere-doc-workflow/scripts/validate_document.py')


class PlaceholderDetectionTests(unittest.TestCase):
    def check(self, body):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'doc.md'
            path.write_text(body, encoding='utf-8')
            return 'UNRESOLVED_PLACEHOLDER' in document.validate(path, 'runbook', False)

    def test_placeholder_in_prose_is_reported(self):
        self.assertTrue(self.check('# Title\n\nOwner: {{owner}}\n'))

    def test_placeholder_in_fenced_block_is_ignored(self):
        self.assertFalse(self.check('# Title\n\n```yaml\nheaders:\n  x-session: "{{session_id}}"\n```\n'))

    def test_placeholder_in_inline_code_is_ignored(self):
        self.assertFalse(self.check('# Title\n\nUse `{{session_id}}` in header values.\n'))

    def test_prose_placeholder_next_to_inline_code_is_reported(self):
        self.assertTrue(self.check('# Title\n\nSee `x` and {{todo}}.\n'))


if __name__ == '__main__':
    unittest.main()
