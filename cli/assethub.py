"""AssetHub local read-only CLI. Python 3.10+; no third-party packages."""
import argparse
from contextlib import contextmanager
import hashlib
import http.client
import json
import os
from pathlib import Path
import re
import sys
import subprocess
import time
import tempfile
from urllib.parse import urlencode

BASE='/api/v1/assets'
FILTERS='exclude distinct composition query semantic similar frame type orientation category item color shade fit material neckline sleeve waist length pattern scene shot action style angle season purpose model-number label-brand accent palette shoe-type upper-height fastening toe outsole upper logo-at quantity usage shoot display background prop visibility human watermark lettering quality packaging intent brand packaging-brand product-brand clip-brand live-photo live-pair related same-style product-index scope cut strap depth closure shaping lacing tails waistband detail print-type print-text placement subject occasion'.split()


def cache_dir():
    if os.name=='nt':
        base=Path(os.environ['LOCALAPPDATA'])
    else:
        base=Path(os.environ.get('XDG_CACHE_HOME') or Path.home()/'.cache')
    if not base.is_absolute():raise ValueError('Invalid cache path')
    folder=base/'AssetHub'/'cache'/'previews'
    for p in (folder.parent.parent,folder.parent,folder):
        if p.is_symlink() or (p.exists() and getattr(p.stat(follow_symlinks=False),'st_file_attributes',0)&1024):
            raise ValueError('Linked cache directory')
    return folder


def clean_cache():
    folder=cache_dir()
    removed=0
    cutoff=time.time()-7*86400
    if folder.is_dir():
        for p in folder.iterdir():
            match=re.fullmatch(r'asset-[0-9]+-(?:preview|board)-([a-f0-9]{64})\.jpg',p.name)
            if not match:continue
            try:
                s=p.lstat()
                if s.st_mtime>=cutoff or s.st_nlink!=1 or p.is_symlink() or not p.is_file() or getattr(s,'st_file_attributes',0)&1024:continue
                with p.open('rb') as src:
                    h=hashlib.sha256()
                    while block:=src.read(1024*1024):h.update(block)
                if h.hexdigest()==match[1] and p.lstat().st_mtime_ns==s.st_mtime_ns:
                    p.unlink()
                    removed+=1
            except OSError:continue
    return dict(path=str(folder),days=7,removed=removed)


def settings():
    config = Path(__file__).with_name('assethub.settings.json')
    if not config.is_file():
        return 10, Path('.')
    try:
        data=json.loads(config.read_text(encoding='utf-8-sig'))
        limit, output=data['limit'], data['output']
        if type(limit) is not int or not 1<=limit<=100 or output not in ('.','assets','downloads'):
            raise ValueError
        return limit,Path(output)
    except (OSError,KeyError,ValueError,TypeError):
        raise SystemExit('Invalid assethub.settings.json')


def parse():
    limit,output=settings()
    parser=argparse.ArgumentParser(prog='assethub',description='Local AssetHub catalog')
    commands=parser.add_subparsers(dest='command',required=True)
    commands.add_parser('health')
    commands.add_parser('cache').add_argument('operation',choices=['clean'])
    commands.add_parser('tags').add_argument('operation',choices=['list','summary'])
    for name in ('categories','attributes','observed'):
        cmd=commands.add_parser(name)
        for flag in {'categories':['q','parent-gid','version'],'attributes':['category-gid','version'],'observed':['label']}[name]:
            cmd.add_argument('--'+flag,required=flag=='category-gid')
        cmd.add_argument('--limit',type=int,default=8)
        cmd.add_argument('--cursor',type=int,default=0)
    search=commands.add_parser('search',description='--same-style ID [--product-index N] for related designs, exact filters, --semantic TEXT, or --similar ID [--frame N]. See assethub tags list.')
    search.add_argument('--image',type=Path,help='Local JPEG/PNG/WebP up to 16 MiB. Use --allow-external for uncached embedding in auto mode.')
    for k in FILTERS:
        search.add_argument('--'+k,choices=['image','video','other'] if k=='type' else None)
    search.add_argument('--mode',choices=['auto','exact','registered','legacy'],default='auto')
    for key in ('min-score','sku','asset-id','category-gid','cursor'):
        search.add_argument('--'+key)
    for key in ('strict','allow-external','descendants'):
        search.add_argument('--'+key,action='store_true',default=None)
    for key in ('attributes','prefer'):
        search.add_argument('--'+key,action='append')
    search.add_argument('--wear',action='append',help='Additional garment, repeat e.g. --wear item=衬衫,color=白色')
    search.add_argument('--limit',type=int,default=limit)
    search.add_argument('--offset',type=int,default=0)
    search.add_argument('--board',action='store_true',default=None,help='JPEG sheet of up to 8 matches')
    search.add_argument('--full',action='store_true',default=None)
    search.add_argument('-o','--output',type=Path)
    collect=commands.add_parser('collect',help='Batch previews, frames and original links (no download)')
    collect.add_argument('ids',nargs='+',type=int)
    collect.add_argument('--format',choices=['json','markdown'],default='json')
    collect.add_argument('--check',action='store_true',help='Verify shared file access on Windows')
    for op in ('path','open','reveal'):
        p=commands.add_parser(op)
        if op=='path':p.add_argument('ids',type=int,nargs='+')
        else:
            p.add_argument('id',type=int)
            p.add_argument('--dry-run',action='store_true',help='Check access without launching a window')
        p.add_argument('--source',type=int,help='Shared source ID for a single asset')
    for cmd in ['group','get','sources','logs','vector','preview','download']:
        p=commands.add_parser(cmd)
        p.add_argument('id',type=int)
        if cmd=='preview':
            pick=p.add_mutually_exclusive_group()
            pick.add_argument('--at',type=float)
            pick.add_argument('--frame',type=int)
            pick.add_argument('--cover',action='store_true',default=None)
        if cmd=='download':p.add_argument('--source',type=int,help='Source ID from assethub sources. 0 selects the local original when available.')
        if cmd in ('preview','download'):
            p.add_argument('-o','--output',type=Path,default=output if cmd=='download' else None,help='Destination directory (previews default to a 7-day cache)')
    for p in commands.choices.values():
        p.add_argument('--json',action='store_true',help='Compact JSON')
    return parser.parse_args()


@contextmanager
def staged_file(folder):
    if os.name != 'nt':
        with tempfile.TemporaryDirectory(dir=folder) as td:
            yield (Path(td)/'content').open('xb')
        return

    # On Windows a rename preserves the private DACL of a TemporaryDirectory.
    # Create the file in its final parent so it inherits the normal directory ACL.
    output=tempfile.NamedTemporaryFile(dir=folder,suffix='.part',delete=False)
    try:
        yield output
    finally:
        output.close()
        Path(output.name).unlink(missing_ok=True)


def download(response,args):
    name=re.search(r'filename="(asset-[0-9]+-(?:download|preview|board)(?:-[a-f0-9]{12})?\.[a-z0-9]{1,10})"',response.getheader('Content-Disposition',''))
    if not name or not re.fullmatch(rf'asset-{args.id}-{args.command}(?:-[a-f0-9]{{12}})?\.[a-z0-9]{{1,10}}',name[1]):
        raise ValueError('Unexpected file name')
    cached=args.output is None and args.command in ('preview','board')
    folder=cache_dir() if cached else args.output.resolve()
    folder.mkdir(parents=True,exist_ok=True)
    dest=folder/name[1]
    total=int(response.getheader('Content-Length','-1'))
    if total<=0:
        raise ValueError('Missing file size')
    h=hashlib.sha256()
    with staged_file(folder) as output:
        tmp=Path(output.name)
        with output:
            while data:=response.read(1024*1024):
                h.update(data)
                output.write(data)
        if tmp.stat().st_size!=total:
            raise ValueError('Incomplete transfer')
        if cached:dest=folder/f'asset-{args.id}-{args.command}-{h.hexdigest()}.jpg'
        try:
            if os.name=='nt':
                tmp.rename(dest)
            else:
                os.link(tmp,dest)
            status='saved'
        except FileExistsError:
            if dest.is_symlink() or not dest.is_file() or dest.stat().st_size!=total:
                raise ValueError(f'File already exists: {dest}')
            existing=hashlib.sha256()
            with dest.open('rb') as current:
                while block:=current.read(1024*1024):
                    existing.update(block)
            if existing.digest()!=h.digest():
                raise ValueError(f'Different file already exists: {dest}')
            status='unchanged'
    if cached:dest.touch()
    return dict(id=args.id,path=str(dest),bytes=total,sha256=h.hexdigest(),status=status)


def original_path(data):
    path=data.get('path')
    root=os.getenv('ASSETHUB_SHARE_ROOT') or data.get('root') or r'\\fileserver\assets\素材'
    def valid_part(part):
        return (bool(part) and not part.endswith((' ','.'))
                and not any(c in '/:*?"<>|' or ord(c)<32 for c in part)
                and not re.fullmatch(r'CON|PRN|AUX|NUL|COM[1-9]|LPT[1-9]',part.split('.')[0],re.I))
    root=root.rstrip('\\')
    roots=root[2:].split('\\')
    prefix=root+'\\'
    if (not root.startswith('\\\\') or len(roots)<2 or not all(map(valid_part,roots))
        or not isinstance(path,str) or path[:len(prefix)].lower()!=prefix.lower()
        or not all(map(valid_part,path[len(prefix):].split('\\')))
        or Path(path).suffix.lower()[1:] not in 'jpg jpeg png gif webp bmp heic heif tif tiff avif mp4 mov m4v mkv avi webm wmv flv mpg mpeg'.split()):
        raise ValueError('Unexpected share or file type')
    return path


def show_original(data,cmd,dry):
    path=original_path(data)
    if os.name!='nt':raise ValueError('Use path on this platform. open/reveal require Windows')
    with open(path,'rb') as f:
        if os.fstat(f.fileno()).st_size!=data['bytes'] or not f.read(1):
            raise ValueError('Original size changed or empty')
    if not dry:
        if cmd=='open':os.startfile(path,'open')
        else:subprocess.Popen([os.path.join(os.environ['SystemRoot'],'explorer.exe'),'/select,',path])
    return dict(data,action=cmd,launched=not dry)


def collect_items(data,check):
    from concurrent.futures import ThreadPoolExecutor
    def one(item):
        ref=item['id']
        item['access']='not_checked' if item['status']=='ok' else item['status']
        if check and item['status']=='ok':
            try:
                show_original(item,'open',True)
                item['access']='readable'
            except (ValueError,OSError):
                item['access']='unreadable'
        if item['status']=='unavailable':return item
        try:
            opts=argparse.Namespace(command='preview',id=ref,frame=None,cover=None,at=None,output=None)
            item['preview']=request(opts)['path']
        except (OSError,ValueError,http.client.HTTPException) as error:
            item['preview_error']=str(error)
        return item
    with ThreadPoolExecutor(max_workers=4) as pool:
        return dict(items=list(pool.map(one,data['items'])))


def markdown(data):
    for item in data['items']:
        ref=item['id']
        lines=[f"### #{ref}"]
        if item.get('preview'):
            image=item['preview'].replace('\\','/').replace('%','%25').replace('#','%23').replace(' ','%20')
            lines.append(f"![#{ref}](<{image}>)")
        else:lines.append('预览不可用')
        if item.get('type')=='video':
            points=[str(f['seconds'])+'s' for f in item['frames'] if f.get('seconds') is not None]
            lines.append('采样点 '+' / '.join(points) if points else '缺少采样时间')
        lines.append(item.get('link',item['status']))
        if item['access']=='unreadable':lines.append('当前账号无法读取原件')
        yield '\n\n'.join(lines)


def main(args):
    cmd=args.command
    if cmd=='cache':return clean_cache()
    try:clean_cache()
    except (OSError,ValueError):pass
    return request(args)


def request(args):
    cmd=args.command
    body=None
    if cmd=='collect':
        if not 1<=len(args.ids)<=100 or not all(0<i<=2147483647 for i in args.ids):
            raise ValueError('Expected 1 to 100 positive IDs')
        url='/api/v1/collect?ids='+','.join(map(str,args.ids))
    elif cmd=='health':
        url='/health'
    elif cmd=='tags':
        url='/api/v1/tags'+('/summary' if args.operation=='summary' else '')
    elif cmd in ('categories','attributes','observed'):
        url=('/api/v1/tags/' if cmd=='observed' else '/api/v1/taxonomy/')+cmd+'?'+urlencode({
            k:v for k,v in vars(args).items() if k not in ('command','json') and v is not None})
    elif cmd in ('path','open','reveal'):
        ids=args.ids if cmd=='path' else [args.id]
        if not 1<=len(ids)<=100 or not all(0<i<=2147483647 for i in ids):raise ValueError('Expected 1 to 100 positive IDs')
        if len(ids)==1:
            url=f'{BASE}/{ids[0]}/path'
            if args.source is not None:url+='?source='+str(args.source)
        else:
            if args.source is not None:raise ValueError('--source requires one asset')
            url=BASE+'/paths?ids='+','.join(map(str,ids))
    elif cmd=='search':
        opts={k:v for k,v in vars(args).items() if v is not None and k not in ('command','json','image','output')}
        endpoint=BASE
        if args.image is not None:
            if args.semantic or args.similar or args.frame:raise ValueError('Choose one image, similar ID or semantic query')
            if not args.image.is_file() or not 0<args.image.stat().st_size<=16*1024*1024:
                raise ValueError('Expected a local image up to 16 MiB')
            with args.image.open('rb') as f:body=f.read(16*1024*1024+1)
            endpoint='/api/v1/search/image'
        url=endpoint+'?'+urlencode(opts,doseq=True)
    else:
        url=f'{BASE}/{args.id}'+('' if cmd=='get' else '/'+cmd)
    if cmd=='preview':
        opts={k:getattr(args,k) for k in ('at','frame','cover') if getattr(args,k) is not None}
        if opts:url+='?'+urlencode(opts)
    if cmd=='download' and args.source is not None:
        url+='?source='+str(args.source)
    conn=http.client.HTTPConnection('127.0.0.1',8788,timeout=95)
    try:
        try:
            conn.connect()
        except ConnectionRefusedError:
            if os.name!='nt':
                raise
            # A systemd service alone does not keep an idle WSL distribution alive.
            wake=subprocess.Popen(['wsl.exe','-d','AssetHub','-u','assethub','--exec','sleep','180'],
                                  stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,
                                  creationflags=subprocess.CREATE_NO_WINDOW)
            for _ in range(30):
                time.sleep(0.5)
                try:
                    conn.connect()
                    break
                except ConnectionRefusedError:
                    if wake.poll() is not None:
                        raise
            else:
                raise ConnectionError('Check AssetHub WSL and studiolab-api')
        if body is not None:
            conn.request('POST',url,body,{'Content-Type':'application/octet-stream'})
        else:conn.request('GET',url)
        res=conn.getresponse()
        if res.status!=200:
            raise ValueError(f'HTTP {res.status}: '+res.read(1024).decode('utf8','replace'))
        if cmd=='search' and args.board and res.getheader('Content-Type','').startswith('image/jpeg'):
            args.id,args.command=0,'board'
            return download(res,args)
        if cmd in ('preview','download'):
            return download(res,args)
        data=json.load(res)
        if cmd=='collect':return collect_items(data,args.check)
        if cmd in ('open','reveal'):return show_original(data,cmd,args.dry_run)
        return data
    finally:
        conn.close()


if __name__=='__main__':
    sys.stdout.reconfigure(encoding='utf-8')
    sys.stderr.reconfigure(encoding='utf-8')
    args=parse()
    try:
        result=main(args)
        if args.command=='collect' and args.format=='markdown':
            print('\n\n'.join(markdown(result)))
        else:print(json.dumps(result,ensure_ascii=False,indent=None if args.json else 2))
    except (ValueError,OSError,http.client.HTTPException) as error:
        print(json.dumps(dict(error=str(error)),ensure_ascii=False),file=sys.stderr)
        sys.exit(1)
