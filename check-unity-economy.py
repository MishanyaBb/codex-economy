"""Local checks only. No Codex model request or Editor launch."""
from pathlib import Path
import json, os, shutil, subprocess, tempfile, tomllib, sys
home=Path(os.getenv('CODEX_HOME') or Path.home()/'.codex')
base=home/'codex-economy'
dev=base/'scripts'
def check(ok,name):
    if not ok:
        raise SystemExit('FAIL  '+name)
    print('OK    '+name)
def run(cmd,text='',cwd=None):
    p=subprocess.run(cmd,input=text,encoding="utf8",errors="replace",capture_output=True,timeout=30,cwd=cwd)
    check(p.returncode==0,Path(cmd[0]).name+' '+str(cmd[1])[:18])
    return p.stdout
cfg=tomllib.loads((home/'config.toml').read_text(encoding='utf-8-sig'))
servers=[s for s in cfg['mcp_servers'] if s.replace('-','_')=='context_mode']
check(len(servers)==1 and cfg['mcp_servers'][servers[0]].get('enabled',True),'one Context Mode registration')
skills={'unity-log','unity-check','unity-map','codex-handoff','unity-refs'}
check(all((home/'skills'/k/'SKILL.md').is_file() for k in skills),'local skills')
check((dev/'eco_dev.py').is_file() and bool(shutil.which('unity.exe')),'CLI paths')
hooks=json.loads((home/'hooks.json').read_text(encoding='utf-8-sig'))['hooks']
for event in ('PreToolUse','PostToolUse','SessionStart','UserPromptSubmit'):
    commands=[x['command'] for row in hooks.get(event,[]) for x in row['hooks']]
    check(sum('hook.mjs' in s and '--agent codex' in s for s in commands)==1,event)
    if event=='PreToolUse':
        check(commands.count('rtk hook codex')==1,'one RTK handler')
with tempfile.TemporaryDirectory(prefix='unity-economy-check-') as tmp:
    file=Path(tmp)/'sample.log'
    file.write_bytes(b'A'*450000+b'\n')
    payload=dict(hook_event_name='PreToolUse',tool_name='Bash',session_id='economy-local-check',cwd=tmp,
                 permission_mode='default',tool_use_id='offline',transcript_path='')
    for command,expected in [('git status',(True,False)),('Get-Content -Raw sample.log',(False,True)),('eco-dev verify .',(False,False))]:
        data=json.dumps(dict(payload,tool_input={'command':command}))
        answers=[]
        for cmd in (['rtk.exe','hook','codex'],['node',str(Path(cfg['mcp_servers'][servers[0]]['args'][0]).with_name('hook.mjs')),'--agent','codex']):
            result=run(cmd,data,tmp).strip()
            answers.append(json.loads(result).get('hookSpecificOutput',{}) if result else {})
        actual=(bool(answers[0].get('updatedInput')),answers[1].get('permissionDecision')=='deny')
        check(actual==expected and not answers[1].get('updatedInput'),'handler separation / '+command)
    cli=[sys.executable,'-B','-X','utf8',str(dev/'eco_dev.py')]
    mark=run(cli+['log',str(file),'--mark']).strip()
    with file.open('ab') as f:
        f.write(b"Build completed with a result of Failed\n")
    p=subprocess.run(cli+['log',str(file),'--since',mark],capture_output=True,timeout=15)
    check(p.returncode==1 and b'Build: Failed' in p.stdout,'failed build detected')
    help_text=run(cli+['--help'])
    check(all(x in help_text for x in ['verify','scene','log','map','handoff','analyze','bsl','xml']),'eco-dev subcommands')
print('PASS  Local integration checks. No Editor, agent or model started.')
