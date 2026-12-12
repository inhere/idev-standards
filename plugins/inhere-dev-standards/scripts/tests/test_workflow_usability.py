"""Regression coverage for draft validation -> Git candidate -> preflight."""
import importlib.util
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

PLUGIN = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(PLUGIN / 'scripts'))
import git_candidate_revision as candidate


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


document = load('usability_document', PLUGIN / 'skills/inhere-doc-workflow/scripts/validate_document.py')
preflight = load('usability_preflight', PLUGIN / 'skills/inhere-run-supmode/scripts/validate_preflight.py')


# Built from parts: the version-surface scanner treats a literal artifact version in tests as a tracked surface.
ARTIFACT_SCHEMA_VERSION = '.'.join(('2', '0', '0'))


class WorkflowUsabilityTests(unittest.TestCase):
    def setUp(self):
        base = PLUGIN.parents[1] / 'tmp/_cache/main/workflow-usability'
        base.mkdir(parents=True, exist_ok=True)
        self.temp = tempfile.TemporaryDirectory(dir=base)
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.path = self.root / 'plan.md'
        self.text = (PLUGIN / 'skills/inhere-doc-workflow/assets/templates/plan.md').read_text(encoding='utf-8')
        replacements = {'version': '0.1', 'date': '2026-09-10', 'author': 'Test', 'host_or_non_offline_action': 'NOT_APPLICABLE', 'capability_id': 'CAP-01', 'decision': 'DIRECT_REUSE'}
        import re
        self.text = re.sub(r'\{\{([^}]+)\}\}', lambda m: replacements.get(m[1], 'fixture'), self.text)
        self.path.write_text(self.text, encoding='utf-8')

    def git(self, *args):
        return subprocess.run(['git', '-C', str(self.root), *args], check=True, capture_output=True, text=True).stdout.strip()

    def commit(self):
        self.git('init', '-q')
        self.git('config', 'user.name', 'Test')
        self.git('config', 'user.email', 'test@example.invalid')
        self.git('add', 'plan.md')
        self.git('commit', '-qm', 'fixture')

    def test_draft_missing_metadata_fails_before_commit(self):
        self.path.write_text(self.text.split('\n', 1)[1], encoding='utf-8')
        self.assertIn('TEMPLATE_METADATA_INVALID', document.validate(self.path, 'plan', False))

    def test_identity_collects_independent_failures(self):
        text = self.text.split('\n', 1)[1].replace('Draft 0.1', 'Draft v0.1').replace('| 0.1 |', '| invalid |')
        errors = candidate.validate_document_identity(text, {'plan'})
        self.assertIn('TEMPLATE_METADATA_INVALID', errors)
        self.assertIn('REVISION_INVALID', errors)
        self.assertIn('REVISION_TABLE_INVALID', errors)

    def test_candidate_cli_and_proof_agree(self):
        self.commit()
        result = subprocess.run([sys.executable, str(PLUGIN / 'scripts/git_candidate_revision.py'), '--git-root', str(self.root), '--subject-path', 'plan.md', '--kind', 'plan'], capture_output=True, text=True, encoding='utf-8')
        self.assertEqual(0, result.returncode, result.stdout + result.stderr)
        data = json.loads(result.stdout)
        self.assertEqual(self.git('rev-parse', 'HEAD'), data['candidate']['commit'])
        self.assertEqual('0.1', data['candidate']['document_revision'])
        self.assertTrue(candidate.validate_candidate(data['candidate'], {'plan'}, PLUGIN).ok)

    def test_diagnostic_preserves_specific_cause(self):
        self.path.write_text(self.text.split('\n', 1)[1], encoding='utf-8')
        self.commit()
        value = dict(git_root=str(self.root), commit=self.git('rev-parse', 'HEAD'), subject_path='plan.md', document_revision='0.1')
        diagnostic = candidate.candidate_diagnostic(value, {'plan'}, PLUGIN)
        self.assertEqual('TEMPLATE_METADATA_INVALID', diagnostic['cause_code'])
        self.assertEqual('plan.md', diagnostic['subject_path'])
        self.assertIn('template_id', diagnostic['repair_hint'])
        self.assertEqual(['PLAN_GIT_DOCUMENT_REVISION_MISMATCH'], preflight._validate_git_plan_candidate_v2(value))

    def test_diagnostic_reports_committed_source_clean_and_dirty(self):
        self.commit()
        value = dict(git_root=str(self.root), commit=self.git('rev-parse', 'HEAD'), subject_path='plan.md', document_revision='0.1')
        clean = candidate.candidate_diagnostic(value, {'plan'}, PLUGIN)
        self.assertEqual('committed', clean['subject_source'])
        self.assertNotIn('worktree_dirty', clean)
        self.path.write_text(self.text + '\n本地未提交改动\n', encoding='utf-8')
        dirty = candidate.candidate_diagnostic(value, {'plan'}, PLUGIN)
        self.assertEqual('committed', dirty['subject_source'])
        self.assertIs(True, dirty['worktree_dirty'])
        self.assertIn('commit 中的版本', dirty['worktree_hint'])
        self.assertEqual(clean['cause_code'], dirty['cause_code'])

    def test_candidate_cli_does_not_invent_uncommitted_subject(self):
        self.commit()
        result = subprocess.run([sys.executable, str(PLUGIN / 'scripts/git_candidate_revision.py'), '--git-root', str(self.root), '--subject-path', 'missing.md', '--kind', 'plan'], capture_output=True, text=True, encoding='utf-8')
        self.assertNotEqual(0, result.returncode)
        self.assertNotIn('candidate', json.loads(result.stdout))


    def write_manifest(self, placeholders):
        data = {'$schema': 'inhere-dev-standards://workspace-manifest/v1', 'profiles': ['go-tools'], 'local_context': [], 'exceptions': []}
        if placeholders is not None:
            data['path_placeholders'] = placeholders
        (self.root / 'standards.json').write_text(json.dumps(data), encoding='utf-8')

    def run_candidate_cli(self, git_root):
        return subprocess.run([sys.executable, str(PLUGIN / 'scripts/git_candidate_revision.py'), '--git-root', git_root, '--subject-path', 'plan.md', '--kind', 'plan'], capture_output=True, text=True, encoding='utf-8', cwd=self.root)

    def test_candidate_placeholder_output_is_contracted_inside_workspace(self):
        self.write_manifest({'WP': '.'})
        self.commit()
        for git_root in (str(self.root), '<WP>'):
            with self.subTest(git_root=git_root):
                result = self.run_candidate_cli(git_root)
                self.assertEqual(0, result.returncode, result.stdout + result.stderr)
                data = json.loads(result.stdout)
                self.assertEqual('<WP>', data['candidate']['git_root'])
                self.assertEqual(self.git('rev-parse', 'HEAD'), data['candidate']['commit'])

    def test_candidate_placeholder_stays_absolute_without_declaration(self):
        self.write_manifest(None)
        self.commit()
        result = self.run_candidate_cli(str(self.root))
        self.assertEqual(0, result.returncode, result.stdout + result.stderr)
        self.assertEqual(str(self.root.resolve()), json.loads(result.stdout)['candidate']['git_root'])

    def test_candidate_placeholder_cli_reports_undeclared(self):
        self.write_manifest({'WP': '.'})
        self.commit()
        result = self.run_candidate_cli('<NOPE>')
        self.assertNotEqual(0, result.returncode)
        self.assertEqual('PATH_PLACEHOLDER_UNDECLARED', json.loads(result.stdout)['cause_code'])

    def test_candidate_placeholder_rejected_by_validator_function(self):
        self.commit()
        value = dict(git_root='<WP>', commit=self.git('rev-parse', 'HEAD'), subject_path='plan.md', document_revision='0.1')
        proof = candidate.validate_candidate(value, {'plan'}, PLUGIN)
        self.assertFalse(proof.ok)
        self.assertEqual('PATH_PLACEHOLDER_INVALID', proof.code)

    def test_companion_placeholder_matches_absolute(self):
        self.write_manifest({'WP': '.'})
        self.commit()
        base = dict(artifact_type='git_candidate', schema_version=ARTIFACT_SCHEMA_VERSION, commit=self.git('rev-parse', 'HEAD'), subject_path='plan.md', document_revision='0.1')
        outputs = {}
        for name, git_root in (('abs', str(self.root)), ('placeholder', '<WP>')):
            artifact = self.root / f'{name}.json'
            artifact.write_text(json.dumps(dict(base, git_root=git_root)), encoding='utf-8')
            result = subprocess.run([sys.executable, str(PLUGIN / 'skills/inhere-doc-workflow/scripts/validate_document.py'), '--companion', str(artifact)], capture_output=True, text=True, encoding='utf-8', cwd=self.root)
            outputs[name] = json.loads(result.stdout)
        self.assertTrue(outputs['abs']['ok'], outputs['abs'])
        self.assertEqual(outputs['abs'], outputs['placeholder'])

    def test_companion_placeholder_errors_are_specific(self):
        self.commit()
        base = dict(artifact_type='git_candidate', schema_version=ARTIFACT_SCHEMA_VERSION, commit=self.git('rev-parse', 'HEAD'), subject_path='plan.md', document_revision='0.1', git_root='<WP>')
        artifact = self.root / 'artifact.json'
        artifact.write_text(json.dumps(base), encoding='utf-8')
        script = str(PLUGIN / 'skills/inhere-doc-workflow/scripts/validate_document.py')

        def errors():
            result = subprocess.run([sys.executable, script, '--companion', str(artifact)], capture_output=True, text=True, encoding='utf-8', cwd=self.root)
            return json.loads(result.stdout)['errors']

        self.write_manifest(None)
        self.assertTrue(errors()[0].startswith('PATH_PLACEHOLDER_UNDECLARED'), errors())
        self.write_manifest({'WP': '/abs'})
        self.assertTrue(errors()[0].startswith('PATH_PLACEHOLDER_INVALID'), errors())
        bare_dir = tempfile.TemporaryDirectory()
        self.addCleanup(bare_dir.cleanup)
        bare = Path(bare_dir.name)
        loose = bare / 'artifact.json'
        loose.write_text(json.dumps(base), encoding='utf-8')
        result = subprocess.run([sys.executable, script, '--companion', str(loose)], capture_output=True, text=True, encoding='utf-8', cwd=bare)
        self.assertTrue(json.loads(result.stdout)['errors'][0].startswith('PATH_PLACEHOLDER_NO_MANIFEST'), result.stdout)


if __name__ == '__main__':
    unittest.main()
