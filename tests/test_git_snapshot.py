import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / 'scripts' / 'git_snapshot.py'


def git(path, *args, check=True):
    return subprocess.run(['git', '-C', str(path), *args], check=check,
                          stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)


def run(*args, env=None):
    return subprocess.run([sys.executable, str(SCRIPT), *map(str, args)],
                          stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, env=env)


class SnapshotTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.repo = self.root / 'repo with spaces'
        self.repo.mkdir()
        git(self.repo, 'init', '-q')
        git(self.repo, 'config', 'user.name', 'Test User')
        git(self.repo, 'config', 'user.email', 'test@example.invalid')
        git(self.repo, 'config', 'commit.gpgsign', 'false')
        (self.repo / '.git' / 'no-hooks').mkdir()
        git(self.repo, 'config', 'core.hooksPath', '.git/no-hooks')
        (self.repo / 'tracked.txt').write_text('original\n')
        (self.repo / 'staged.txt').write_text('before\n')
        git(self.repo, 'add', '.')
        git(self.repo, 'commit', '-q', '-m', 'initial')

    def test_captures_counts_without_exposing_paths_or_contents(self):
        (self.repo / 'tracked.txt').write_text('private content in diff\n')
        (self.repo / 'staged.txt').write_text('change\n')
        git(self.repo, 'add', 'staged.txt')
        (self.repo / 'sensitive-name.txt').write_text('private token placeholder\n')
        result = run('capture', '--repo', self.repo)
        self.assertEqual(result.returncode, 0, result.stderr)
        repository = json.loads(result.stdout)['repositories'][0]
        self.assertEqual(repository['counts'], {'staged': 1, 'unstaged': 1,
                                                'untracked': 1, 'conflicted': 0})
        self.assertNotIn('paths', repository)
        self.assertNotIn('sensitive-name', result.stdout)
        self.assertNotIn('private content', result.stdout)
        self.assertNotIn('private token placeholder', result.stdout)
        self.assertEqual(repository['head'], git(self.repo, 'rev-parse', 'HEAD').stdout.strip())

    def test_compare_flags_changes_but_does_not_claim_matching_content(self):
        checkpoint = self.root / 'checkpoint.json'
        before = run('capture', '--repo', self.repo)
        checkpoint.write_text(before.stdout)
        same = json.loads(run('compare', checkpoint).stdout)
        self.assertEqual(same['repositories'][0]['metadata_changes'], {})
        self.assertIn('do not prove', same['note'])
        (self.repo / 'tracked.txt').write_text('edited\n')
        after = json.loads(run('compare', checkpoint).stdout)
        self.assertEqual(after['repositories'][0]['metadata_changes']['counts']['after']['unstaged'], 1)
        checkpoint.write_text(run('capture', '--repo', self.repo).stdout)
        (self.repo / 'tracked.txt').write_text('different content, same status\n')
        same_count = json.loads(run('compare', checkpoint).stdout)
        self.assertEqual(same_count['repositories'][0]['metadata_changes'], {})
        self.assertIn('do not prove', same_count['note'])

    def test_included_paths_preserve_rename_and_unusual_filename(self):
        name = 'new name.txt' if os.name == 'nt' else 'new\nname.txt'
        git(self.repo, 'mv', 'tracked.txt', name)
        result = run('capture', '--repo', self.repo, '--include-paths')
        self.assertEqual(result.returncode, 0, result.stderr)
        paths = json.loads(result.stdout)['repositories'][0]['paths']
        self.assertEqual(paths, [{'status': 'R ', 'path': name,
                                  'original_path': 'tracked.txt'}])

    def test_local_upstream_divergence_is_reported(self):
        original = git(self.repo, 'rev-parse', 'HEAD').stdout.strip()
        branch = git(self.repo, 'branch', '--show-current').stdout.strip()
        git(self.repo, 'remote', 'add', 'origin', str(self.root / 'unused-remote'))
        git(self.repo, 'update-ref', f'refs/remotes/origin/{branch}', original)
        git(self.repo, 'config', f'branch.{branch}.remote', 'origin')
        git(self.repo, 'config', f'branch.{branch}.merge', f'refs/heads/{branch}')
        (self.repo / 'tracked.txt').write_text('committed later\n')
        git(self.repo, 'add', 'tracked.txt')
        git(self.repo, 'commit', '-q', '-m', 'second')
        repository = json.loads(run('capture', '--repo', self.repo).stdout)['repositories'][0]
        self.assertEqual((repository['ahead'], repository['behind']), (1, 0))
        self.assertEqual(repository['upstream'], f'origin/{branch}')

    def test_inherited_git_environment_does_not_redirect_a_checkpoint(self):
        other = self.root / 'other'
        other.mkdir()
        git(other, 'init', '-q')
        env = os.environ.copy()
        env['GIT_DIR'] = str(other / '.git')
        env['GIT_WORK_TREE'] = str(other)
        result = run('capture', '--repo', self.repo, env=env)
        self.assertEqual(result.returncode, 0, result.stderr)
        repository = json.loads(result.stdout)['repositories'][0]
        self.assertEqual(Path(repository['path']).resolve(), self.repo.resolve())
        self.assertEqual(repository['head'], git(self.repo, 'rev-parse', 'HEAD').stdout.strip())

    def test_inherited_alternate_index_does_not_change_staged_counts(self):
        (self.repo / 'tracked.txt').write_text('staged change\n')
        git(self.repo, 'add', 'tracked.txt')
        env = os.environ.copy()
        env['GIT_INDEX_FILE'] = str(self.root / 'alternate-index')
        result = run('capture', '--repo', self.repo, env=env)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout)['repositories'][0]['counts']['staged'], 1)

    def test_conflicting_changes_are_counted(self):
        original_branch = git(self.repo, 'branch', '--show-current').stdout.strip()
        git(self.repo, 'checkout', '-q', '-b', 'other')
        (self.repo / 'tracked.txt').write_text('other\n')
        git(self.repo, 'commit', '-q', '-am', 'other change')
        git(self.repo, 'checkout', '-q', original_branch)
        (self.repo / 'tracked.txt').write_text('main\n')
        git(self.repo, 'commit', '-q', '-am', 'main change')
        self.assertNotEqual(git(self.repo, 'merge', 'other', check=False).returncode, 0)
        repository = json.loads(run('capture', '--repo', self.repo).stdout)['repositories'][0]
        self.assertEqual(repository['counts']['conflicted'], 1)

    @unittest.skipIf(os.name == 'nt', 'Windows filenames cannot contain newlines')
    def test_repository_path_with_trailing_newline_round_trips(self):
        path = self.root / 'repo\n'
        path.mkdir()
        git(path, 'init', '-q')
        result = run('capture', '--repo', path)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout)['repositories'][0]['path'], str(path.resolve()))

    def test_non_git_repository_is_reported_without_losing_other_results(self):
        result = run('capture', '--repo', self.repo, '--repo', self.root)
        self.assertEqual(result.returncode, 1)
        repositories = json.loads(result.stdout)['repositories']
        self.assertIn('head', repositories[0])
        self.assertIn('error', repositories[1])

    def test_unborn_and_detached_branches_are_explicit(self):
        empty = self.root / 'empty'
        empty.mkdir()
        git(empty, 'init', '-q')
        unborn = json.loads(run('capture', '--repo', empty).stdout)['repositories'][0]
        self.assertIsNone(unborn['head'])
        self.assertIsNotNone(unborn['branch'])
        git(self.repo, 'checkout', '-q', '--detach')
        detached = json.loads(run('capture', '--repo', self.repo).stdout)['repositories'][0]
        self.assertIsNone(detached['branch'])
        self.assertIsNotNone(detached['head'])

    def test_invalid_checkpoint_or_repo_mapping_fails(self):
        checkpoint = self.root / 'checkpoint.json'
        checkpoint.write_text(run('capture', '--repo', self.repo).stdout)
        bad_mapping = run('compare', checkpoint, '--repo', self.repo, '--repo', self.repo)
        self.assertEqual(bad_mapping.returncode, 2)
        checkpoint.write_text('{not-json')
        self.assertEqual(run('compare', checkpoint).returncode, 2)
        checkpoint.write_text('{"format_version": 1, "repositories": [{"path": "."}]}')
        self.assertEqual(run('compare', checkpoint).returncode, 2)


if __name__ == '__main__':
    unittest.main()
