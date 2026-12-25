import hashlib
import io
import json
import os
from pathlib import Path
import tarfile
import tempfile
import unittest
from unittest.mock import patch

import release as r


class ReleaseTest(unittest.TestCase):
    def setUp(self):
        env = patch.dict(os.environ, GITHUB_EVENT_NAME='schedule')
        env.start()
        self.addCleanup(env.stop)
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.addCleanup(os.chdir, Path.cwd())
        os.chdir(tmp.name)
        self.sha = hashlib.sha256(b'deb').hexdigest()
        self.recipe = f"pkgver=2.3.10.30\npkgrel=2\nsha256sums=('{self.sha}')\n"
        Path('PKGBUILD').write_text(self.recipe)
        Path('yunshu.install').write_text('install')
        self.filename = 'yunshu-2.3.10.30-2-x86_64.pkg.tar.zst'
        desc = (f'%FILENAME%\n{self.filename}\n\n%VERSION%\n2.3.10.30-2\n\n'
                f'%CSIZE%\n3\n\n%SHA256SUM%\n{hashlib.sha256(b"pkg").hexdigest()}\n\n').encode()
        r.DB.mkdir(parents=True)
        assets = {self.filename: b'pkg'}
        for name in ('yunshu.db', 'yunshu.files'):
            with tarfile.open(r.DB / name, 'w:gz') as archive:
                info = tarfile.TarInfo('yunshu-2.3.10.30-2/desc')
                info.size = len(desc)
                archive.addfile(info, io.BytesIO(desc))
            data = (r.DB / name).read_bytes()
            (r.DB / (name + '.tar.gz')).write_bytes(data)
            assets[name] = assets[name + '.tar.gz'] = data
        self.latest = {'id': 7, 'tag_name': 'v2.3.10.30-2',
                       'body': r.notes(self.recipe, self.sha, '"known"'),
                       'assets': [{'name': name, 'state': 'uploaded', 'size': len(data),
                                   'digest': 'sha256:' + hashlib.sha256(data).hexdigest()}
                                  for name, data in assets.items()]}

    def plan(self, version='2.3.10.30', data=b'deb'):
        def fetch(v, etag):
            if data is None:
                self.assertEqual(etag, '"known"')
                return None, etag
            return hashlib.sha256(data).hexdigest(), '"new"'

        with patch.object(r, 'source', side_effect=fetch):
            return r.plan(version, self.latest)

    def test_unchanged_304(self):
        self.assertEqual(self.plan(data=None), 'skip')

    def test_full_digest_match(self):
        self.assertEqual(self.plan(), 'skip')

    def test_changed_deb_same_version(self):
        with self.assertRaises(ValueError):
            self.plan(data=b'different')

    def test_changed_install_needs_release_bump(self):
        Path('yunshu.install').write_text('new')
        with self.assertRaises(ValueError):
            self.plan()

    def test_release_bump(self):
        Path('PKGBUILD').write_text(self.recipe.replace('pkgrel=2', 'pkgrel=3'))
        self.assertEqual(self.plan(), 'build')
        self.assertIn('pkgrel=3', (r.OUT / 'PKGBUILD').read_text())

    def test_upstream_bump(self):
        self.assertEqual(self.plan('2.3.10.31', b'next'), 'build')
        recipe = (r.OUT / 'PKGBUILD').read_text()
        self.assertIn('pkgrel=1', recipe)
        self.assertIn(hashlib.sha256(b'next').hexdigest(), recipe)

    def test_published_before_git_push(self):
        snapshot = {p.name: p.read_bytes() for p in r.DB.iterdir()}
        for asset in self.latest['assets']:
            asset['browser_download_url'] = asset['name']
        (r.DB / 'yunshu.db').write_bytes(b'stale')

        def download(args, check):
            args[-2].write_bytes(snapshot[args[-1]])

        with patch.object(r.subprocess, 'run', side_effect=download):
            self.assertEqual(self.plan(), 'sync')
        self.assertEqual((r.OUT / 'yunshu.db').read_bytes(), snapshot['yunshu.db'])

    def test_manual_run_never_skips_source_validation(self):
        with patch.dict(os.environ, GITHUB_EVENT_NAME='workflow_dispatch'), \
             patch.object(r, 'source', return_value=(self.sha, '')) as get:
            self.assertEqual(r.plan('2.3.10.30', self.latest), 'skip')
            get.assert_called_once_with('2.3.10.30', '')

    def test_no_receipt_is_not_a_cache_hit(self):
        self.latest['body'] = ''
        with self.assertRaises(ValueError):
            self.plan()

    def test_numeric_upstream_order_and_platform(self):
        row = {'platform': 'linux', 'os_release': 'ubuntu', 'arch': 'x86_64'}
        items = [dict(row, version='2.3.9.99'), dict(row, version='2.3.10.1'),
                 dict(row, version='3.0.0.0', arch='arm64')]
        payload = {'code': 200, 'data': {'electron_downloads': items}}
        self.assertEqual(r.upstream(json.dumps(payload)), '2.3.10.1')
        payload['code'] = 503
        with self.assertRaises(ValueError):
            r.upstream(json.dumps(payload))

    def test_incomplete_or_inconsistent_release(self):
        for field, value in [('state', 'starter'), ('digest', 'sha256:' + '0' * 64), ('size', 42)]:
            with self.subTest(field=field), patch.dict(self.latest['assets'][0], {field: value}):
                with self.assertRaises(ValueError):
                    self.plan()
        self.latest['assets'].pop()
        with self.assertRaises(ValueError):
            self.plan()

    def test_reject_bad_or_older_version(self):
        for version in ('2.3.9.99', '2.3.10.30\nfoo=1', 'null', '', '2.3.10.30/abc'):
            with self.subTest(version=version), self.assertRaises(ValueError):
                self.plan(version)

    def test_bad_api_data_is_not_a_cache_hit(self):
        for payload in ({}, {'code': 200, 'data': {'electron_downloads': []}}):
            with self.assertRaises((ValueError, KeyError)):
                r.upstream(json.dumps(payload))


if __name__ == '__main__':
    unittest.main()
