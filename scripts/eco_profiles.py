import os, json, subprocess, tempfile
from pathlib import Path
from urllib.parse import unquote
from xml.etree import ElementTree

def profile(args):
    root = args.path
    if not root.is_dir(): raise ValueError("Expected project root")
    result = set()
    for here, dirs, names in os.walk(root):
        dirs[:] = [d for d in dirs if not d.startswith('.') and d.lower() not in
                   {'library','temp','logs','obj','node_modules','venv','__pycache__','usersettings','builds','target','vendor'} and not os.path.isjunction(Path(here)/d)]
        here = Path(here)
        for name in names:
            n = name.lower()
            if n == 'projectversion.txt' and here.name.lower()=='projectsettings':
                result.add('unity')
            if n.endswith(('.bsl','.os','.cfe','.cf','.epf','.erf')) or n in ('configuration.mdo','configdumpinfo.xml','.bsl-language-server.json'):
                result.add('1c')
            if n=='configuration.xml':
                with (here/name).open('rb') as f:
                    head=f.read(8192).lower()
                if b'v8.1c.ru' in head and b'configuration' in head: result.add('1c')
        if len(result)==2: break
    print(' '.join(sorted(result)) or 'general')

def xml(args):
    files = [args.path] if args.path.is_file() else [p for p in args.path.rglob('*') if p.suffix.lower() in ('.xml','.mdo','.form') and p.is_file()]
    if not files: raise ValueError('No XML metadata')
    bad=0
    for path in files:
        try:
            for _, elem in ElementTree.iterparse(path): elem.clear()
        except ElementTree.ParseError as e:
            bad+=1
            if bad<=10: print(path,e)
    print(f'XML files={len(files)} invalid={bad}')
    return int(bool(bad))

def bsl(args):
    exe=Path(os.environ.get('ECO_BSL_EXE') or Path(__file__).parent/'bsl107/bsl-language-server/bsl-language-server.exe')
    if not args.path.is_dir(): raise ValueError('Specify a source directory')
    with tempfile.TemporaryDirectory(prefix='eco-bsl-') as tmp:
        cmd=[str(exe)]
        if args.config: cmd+=['-c',str(Path(args.config).resolve(strict=True))]
        cmd+=['analyze','-s',str(args.path),'-r','json','-o',tmp]
        run=subprocess.run(cmd,cwd=tmp,capture_output=True,timeout=600)
        report=Path(tmp)/'bsl-json.json'
        if run.returncode or not report.exists():
            raise ValueError((run.stdout+run.stderr).decode('utf8','replace')[-900:] or 'Missing report')
        files=json.loads(report.read_text(encoding='utf-8-sig'))['fileinfos']
        if not files: raise ValueError('No modules analyzed')
        count=bad=0
        for f in files:
            for d in f['diagnostics']:
                count+=1
                error=d['severity']=='Error' or d['code']=='ParseError'
                bad+=int(error)
                if count<=15 or error and bad<=10:
                    print(unquote(f['path']),d['range']['start']['line']+1,d['code'],d['message'][:170])
        print(f'BSL modules={len(files)} diagnostics={count} errors={bad}')
        return int(bool(bad))
