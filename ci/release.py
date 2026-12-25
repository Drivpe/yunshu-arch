import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tarfile

DB = Path('docs/x86_64')
OUT = Path('out')
DATABASES = ('yunshu.db', 'yunshu.files', 'yunshu.db.tar.gz', 'yunshu.files.tar.gz')
VERSION = r'(?:0|[1-9][0-9]{0,8})(?:\.(?:0|[1-9][0-9]{0,8})){3}'
ETAG = r'"[a-zA-Z0-9_.:-]{1,128}"'
CURL = ['curl', '-fsSL', '--proto', '=https', '--retry', '2']


def require(condition, message):
    if not condition:
        raise ValueError(message)


def key(version):
    require(isinstance(version, str) and re.fullmatch(VERSION, version), '版本必须为四段数字')
    return tuple(map(int, version.split('.')))


def upstream(response):
    result = json.loads(response)
    require(result.get('code') == 200, '厂商版本接口返回业务错误')
    rows = result['data']['electron_downloads']
    versions = [x['version'] for x in rows if (x['platform'], x['os_release'], x['arch'])
                == ('linux', 'ubuntu', 'x86_64')]
    return max(versions, key=key)


def sha(path):
    with path.open('rb') as f:
        return hashlib.file_digest(f, 'sha256').hexdigest()


def fingerprint(recipe):
    return hashlib.sha256(recipe.encode() + b'\0' + Path('yunshu.install').read_bytes()).hexdigest()


def notes(recipe, digest, etag):
    receipt = {'recipe': fingerprint(recipe), 'sha256': digest, 'etag': etag}
    return ('云枢 Arch Linux 社区包。安装、升级和合规限制见仓库 README。\n\n'
            f'<!-- yunshu {json.dumps(receipt)} -->\n')


def source(version, etag):
    deb = f'eaglecloud_yunshu_{version}_amd64.deb'
    url = f'https://pkg-cdn-hz0.sase.eagleyun.com/app/linux/{version}/ubuntu/x86_64/{deb}'
    args = CURL + ['--max-time', '900', '--etag-save', 'response.etag', '-o', deb, '-w', '%{http_code}']
    if etag:
        args += ['-H', f'If-None-Match: {etag}', '-H', 'Cache-Control: no-cache']
    code = subprocess.check_output([*args, url], text=True)
    if code == '304' and etag:
        require(Path('response.etag').read_text().strip() == etag, 'CDN 返回的验证器不一致')
        return None, etag
    require(code == '200', f'CDN 返回 {code}')
    validator = Path('response.etag').read_text().strip()
    return sha(Path(deb)), validator if re.fullmatch(ETAG, validator) else ''


def verify_assets(release, directory):
    assets = {a['name']: a for a in release['assets'] if a['state'] == 'uploaded'}
    descriptions = []
    for name in DATABASES:
        path = directory / name
        require(name in assets and assets[name]['digest'] == 'sha256:' + sha(path), f'{name} 摘要不符')
        if name.endswith('.tar.gz'):
            require(path.read_bytes() == (directory / name[:-7]).read_bytes(), f'{name} 副本不一致')
            continue
        with tarfile.open(path, 'r:gz') as archive:
            entry, = [item for item in archive if item.name.endswith('/desc')]
            require(entry.isfile() and entry.size < 65536, '无效的仓库描述')
            descriptions.append(archive.extractfile(entry).read().decode())
    require(descriptions[0] == descriptions[1], 'db 与 files 描述不一致')
    fields = dict(re.findall(r'%([A-Z0-9]+)%\n([^\n]+)', descriptions[0]))
    version = fields['VERSION']
    require(re.fullmatch(VERSION + r'-[1-9][0-9]*', version), '仓库版本无效')
    filename = f'yunshu-{version}-x86_64.pkg.tar.zst'
    require(fields['FILENAME'] == filename and filename in assets, 'Release 缺少匹配的软件包')
    pkg = assets[filename]
    require(pkg['digest'] == 'sha256:' + fields['SHA256SUM'] and pkg['size'] == int(fields['CSIZE']),
            '软件包与数据库不符')
    return version


def plan(version, latest):
    recipe = Path('PKGBUILD').read_text()
    current, = re.findall(r'^pkgver=(.+)$', recipe, re.M)
    rel, = re.findall(r'^pkgrel=([1-9][0-9]*)$', recipe, re.M)
    pinned, = re.findall(r"^sha256sums=\('([a-f0-9]{64})'\)$", recipe, re.M)
    require(key(version) >= key(current), '拒绝降级，检查版本接口')
    OUT.mkdir(exist_ok=True)
    remote = {a['name']: a for a in latest['assets'] if a['state'] == 'uploaded'}
    require(all(name in remote for name in DATABASES), 'Release 附件不完整')
    sync = any(not (DB / n).is_file() or 'sha256:' + sha(DB / n) != remote[n]['digest'] for n in DATABASES)
    if sync:
        for name in DATABASES:
            subprocess.run([*CURL, '--max-time', '30', '--max-filesize', '1048576', '-o', OUT / name,
                            remote[name]['browser_download_url']], check=True)
    published = verify_assets(latest, OUT if sync else DB)
    old, oldrel = published.split('-')
    tag = latest['tag_name']
    require(tag in (f'v{old}', f'v{published}'), 'Release 标签与数据库不匹配')
    if version != current:
        rel = '1'
    target = f'{version}-{rel}'
    require((key(version), int(rel)) >= (key(old), int(oldrel)), '拒绝回退已发布版本')
    same = target == published
    receipt = {}
    if same:
        match = re.search(r'^<!-- yunshu (\{.*\}) -->$', latest['body'], re.M)
        require(match, '缺少发布记录，无法证明配方一致；请核验后提升 pkgrel')
        receipt = json.loads(match[1])
        pinned = receipt['sha256'] if version != current else pinned
        require(re.fullmatch('[0-9a-f]{64}', pinned) and pinned == receipt['sha256'], '已发布的源摘要不匹配')
    etag = receipt.get('etag', '')
    if not re.fullmatch(ETAG, etag) or os.getenv('GITHUB_EVENT_NAME') != 'schedule':
        etag = ''
    digest, validator = source(version, etag)
    if version == current or same:
        require(digest is None or digest == pinned, '同版本源包发生变化，拒绝自动更新校验值')
    else:
        pinned = digest
    recipe = re.sub(r'^pkgver=.*$', f'pkgver={version}', recipe, flags=re.M)
    recipe = re.sub(r'^pkgrel=.*$', f'pkgrel={rel}', recipe, flags=re.M)
    recipe = re.sub(r'^sha256sums=.*$', f"sha256sums=('{pinned}')", recipe, flags=re.M)
    (OUT / 'PKGBUILD').write_text(recipe)
    if same:
        require(receipt['recipe'] == fingerprint(recipe), '同版本配方已变更，请提升 pkgrel')
        if not sync and recipe == Path('PKGBUILD').read_text():
            return 'skip'
        if not sync:
            for name in DATABASES:
                shutil.copyfile(DB / name, OUT / name)
        return 'sync'
    (OUT / 'notes').write_text(notes(recipe, pinned, validator))
    return 'build'


if __name__ == '__main__':
    if sys.argv[1:] == ['verify']:
        print(verify_assets(json.load(sys.stdin), OUT))
    else:
        version = os.getenv('FORCED')
        if not version:
            response = subprocess.check_output([*CURL, '--max-time', '30', '--get', '--data-urlencode',
                                                'token=' + os.environ['PUBLIC_TOKEN'], '--data', 'lang=zh-cn',
                                                'https://brizoo.eagleyun.com/anonApi/v1/spa/download/app/versions'])
            version = upstream(response)
        latest = json.loads(subprocess.check_output(['gh', 'api', 'repos/{owner}/{repo}/releases/latest']))
        action = plan(version, latest)
        print(f'上游 {version}，已发布 {latest["tag_name"]}，操作 {action}')
        with open(os.environ['GITHUB_OUTPUT'], 'a') as output:
            print(f'action={action}\nbase={latest["id"]}', file=output)
