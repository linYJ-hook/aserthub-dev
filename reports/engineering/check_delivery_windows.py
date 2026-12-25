"""Run the real Windows installers in a temporary profile and verify local delivery."""
import io
import json
import os
from pathlib import Path
from queue import Queue
import shutil
import subprocess
import tempfile
import sys
from zipfile import ZipFile
from threading import Thread
from urllib.request import urlopen

from PIL import Image

ROOT = Path(__file__).resolve().parents[2]
SITE = 'http://127.0.0.1:8282/connect'
PACKAGES = {'cli': 'CLI', 'skill': 'Codex', 'workbuddy': 'WorkBuddy'}
REF = 100108


def codex_skills(profile: Path):
    exe = shutil.which('codex.exe')
    if exe is None:
        raise RuntimeError('Codex CLI is required for the recognition check')
    project = profile / 'workspace'
    project.mkdir()
    env = {k: v for k, v in os.environ.items() if not k.startswith(('CODEX_', 'OPENAI_'))}
    env.update(CODEX_HOME=str(profile / '.codex'), USERPROFILE=str(profile), HOME=str(profile))
    proc = subprocess.Popen([exe, 'app-server', '--listen', 'stdio://'], cwd=project, env=env,
                            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                            text=True, encoding='utf8')
    queue = Queue()
    def read():
        for line in proc.stdout:
            queue.put(json.loads(line))
    Thread(target=read, daemon=True).start()
    def send(value):
        proc.stdin.write(json.dumps(value)+'\n')
        proc.stdin.flush()
    def response(index):
        for _ in range(60):
            value=queue.get(timeout=10)
            if value.get('id')==index:
                if 'error' in value:
                    raise RuntimeError(value['error'])
                return value['result']
        raise RuntimeError('No Codex response')
    try:
        send({'id': 1, 'method': 'initialize', 'params':
              {'clientInfo': {'name': 'assethub-local-check', 'version': '1.0'}}})
        response(1)
        send({'method': 'initialized'})
        send({'id': 2, 'method': 'skills/list', 'params': {'cwds': [str(project)], 'forceReload': True}})
        result = response(2)
        expected = profile / '.codex' / 'skills' / 'assethub' / 'SKILL.md'
        found = [item for row in result['data'] for item in row['skills']
                 if item['name']=='assethub' and Path(item['path'])==expected]
        assert len(found)==1 and found[0].get('enabled',True), result.get('data',[])[0].get('errors',[])
    finally:
        proc.terminate()
        proc.wait(timeout=10)


def execute(exe, *args, env=None):
    command=[str(exe)] if isinstance(exe,Path) else list(map(str,exe))
    return subprocess.check_output([*command, *map(str,args)], env=env, encoding='utf8', timeout=40)


def install(profile: Path):
    installers = []
    for kind, label in PACKAGES.items():
        name=f'AssetHub-{label}-Setup.exe'
        actual=name if kind!='cli' else 'AssetHub-CLI-Setup-17-assets.exe'
        url=f'{SITE}?package={kind}&setup=1&limit=17&output=assets'
        dest=profile/actual
        with urlopen(url,timeout=10) as response:
            assert response.status==200 and response.headers.get_filename()==actual
            dest.write_bytes(response.read())
        assert dest.read_bytes()==(ROOT/'cli'/'windows'/name).read_bytes()
        execute(dest,'--check-package',profile)
        installers.append(dest)
    rules=profile/'.assethub'/'skills'/'assethub'
    core=rules/'COMMON.md'
    custom=b'# Custom Windows test profile\n'
    core.write_bytes(custom)
    for dest in installers:
        execute(dest,'--check-package',profile)
    assert core.read_bytes()==custom
    assert (profile/'.workbuddy'/'skills'/'assethub'/'SKILL.md').is_file()
    core.write_bytes((ROOT/'skills'/'COMMON.md').read_bytes())
    cli=profile/'AppData'/'Local'/'Programs'/'AssetHub'/'bin'/'assethub.exe'
    assert json.loads(cli.with_suffix('.settings.json').read_text())=={'limit':17,'output':'assets'}
    return cli


def check_cli(cli, env):
    def call(*args):
        return json.loads(execute(cli,*args,'--json',env=env))
    assert call('health')['status']=='ok'
    base = ('--item','背心','--color','黑色','--type','image','--scope','product','--composition','单品')
    first = call('search',*base,'--limit',3,'--full')
    initial = [a['id'] for a in first['items']]
    assert initial and all(p['item']=='背心' and p['color']=='黑色' for a in first['items']
                           for frame in a['frames'] for p in frame['matched_products'])
    colors = call('search','--same-style',REF,'--distinct','product','--full','--limit',100)
    color_refs = [a['id'] for a in colors['items'] if all(
        p.get('color') not in (None,'黑色') for f in a['frames'] for p in f['matched_products'])]
    assert color_refs
    more = call('search',*base,'--exclude',','.join(map(str,initial)),'--distinct','style','--limit',3)
    remaining = [a['id'] for a in more['items']]
    assert remaining and not set(remaining).intersection(initial)
    for ref in initial:
        known = call('search','--same-style',ref,'--limit',100)
        assert not set(remaining).intersection(a['id'] for a in known['items'])
    requested = sorted(set(initial+color_refs+remaining))
    batch=call('collect',*requested,'--check')
    assert len(batch['items'])==len(requested)
    for item in batch['items']:
        assert item['access']=='readable', (item['id'],item['access'])
        with Image.open(item['preview']) as preview:
            preview.load()
        with Image.open(item['path']) as original:
            original.load()
    assert call('open',REF,'--dry-run')['launched'] is False
    label=cli.name if isinstance(cli,Path) else Path(cli[-1]).name
    print(label, '精确', initial, '换色',color_refs,'换一批',remaining,'可打开的原件与预览',len(requested))


def main():
    with tempfile.TemporaryDirectory(prefix='assethub-clean-windows-') as tmp:
        profile=Path(tmp)
        cli=install(profile)
        codex_skills(profile)
        print('Windows 临时安装与重装通过，Codex App Server 已识别技能')
        env=dict(os.environ)
        env.pop('ASSETHUB_SHARE_ROOT',None)
        with_windows_only=env | {'PATH': str(Path(os.environ['SystemRoot'])/'System32')}
        check_cli(cli,with_windows_only)
        with urlopen(SITE+'?package=cli&limit=17&output=assets',timeout=10) as response:
            archive=io.BytesIO(response.read())
        portable=profile/'python-cli'
        portable.mkdir()
        with ZipFile(archive) as zip_file:
            for name in ('assethub.py','assethub.settings.json'):
                (portable/name).write_bytes(zip_file.read(name))
        check_cli([sys.executable,portable/'assethub.py'],env | {'LOCALAPPDATA':str(portable)})


if __name__=='__main__':
    main()
