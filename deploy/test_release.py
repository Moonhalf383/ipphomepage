import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import release as cd


class ReleaseTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        paths = {key: root / key.lower() for key in ('CURRENT', 'PENDING', 'BLOCKED')}
        for key, value in dict(paths, ROOT=root).items():
            p = patch.object(cd, key, value)
            p.start()
            self.addCleanup(p.stop)
        self.old = root / ('1' * 40)
        self.new = root / ('2' * 40)
        self.old.mkdir()
        cd.link(cd.CURRENT, self.old)

    def test_gate(self):
        run = dict(id=1, head_branch='main', head_sha=self.new.name, event='push',
                   head_repository={'full_name': cd.REPO}, path='.github/workflows/ci.yml',
                   status='completed', conclusion='success')
        with patch.object(cd, 'api', return_value={'workflow_runs': [run]}):
            self.assertTrue(cd.passed(self.new.name))
            self.assertFalse(cd.passed(self.old.name))
            for k, v in [('event', 'pull_request'), ('conclusion', 'failure'), ('status', 'queued'),
                         ('head_branch', 'feature'), ('head_repository', {'full_name': 'fork/repo'})]:
                with patch.dict(run, {k: v}):
                    self.assertFalse(cd.passed(self.new.name))

    def test_no_release_if_main_changes(self):
        with patch.object(cd, 'head', side_effect=[self.new.name, '3' * 40]), \
             patch.object(cd, 'passed', return_value=True), patch.object(cd, 'build'), \
             patch.object(cd, 'activate') as switch:
            cd.deploy()
            switch.assert_not_called()

    def test_backup_failure(self):
        with patch.object(cd.sp, 'run', side_effect=subprocess.CalledProcessError(1, 'backup')), \
             self.assertRaises(subprocess.CalledProcessError):
            cd.activate(self.new)
        self.assertEqual(cd.CURRENT.readlink(), self.old)
        self.assertFalse(cd.PENDING.is_symlink())

    def test_bad_health_reverts_and_blocks(self):
        def restart(path):
            cd.link(cd.CURRENT, path)
            if path == self.new:
                raise RuntimeError('unhealthy')
        with patch.object(cd.sp, 'run'), patch.object(cd, 'restart', side_effect=restart), \
             self.assertRaises(RuntimeError):
            cd.activate(self.new)
        self.assertEqual(cd.CURRENT.readlink(), self.old)
        self.assertFalse(cd.PENDING.is_symlink())
        with patch.object(cd, 'head', return_value=self.new.name), patch.object(cd, 'passed') as gate:
            cd.deploy()
            gate.assert_not_called()

    def test_success_then_noop(self):
        self.new.mkdir()
        with patch.object(cd.sp, 'run'), patch.object(cd, 'restart', side_effect=lambda p: cd.link(cd.CURRENT, p)), \
             patch.object(cd, 'head', return_value=self.new.name), patch.object(cd, 'passed', return_value=True):
            cd.deploy()
            cd.deploy()
        self.assertEqual(cd.CURRENT.readlink(), self.new)
        self.assertEqual((cd.ROOT / 'previous').readlink(), self.old)
        self.assertFalse(cd.PENDING.is_symlink())


if __name__ == '__main__':
    unittest.main()
