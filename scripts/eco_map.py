"""Incremental Unity metadata index. No file bodies or project code execution."""
from collections import Counter, defaultdict
import json
import os
from pathlib import Path
import re
import sqlite3
from eco_store import folder_for

TYPES={".cs",".asmdef",".asmref",".prefab",".unity",".asset",".controller",".mat",".anim",".playable",".overridecontroller"}
REF=re.compile(rb"\bguid:\s*([a-f0-9]{32})\b",re.I)
CLASS=re.compile(r"\b(?:class|struct|interface|enum|record)\s+(\w+)(?:\s*:\s*([\w., \t]+))?")
TEST=re.compile(r"\[\s*(?:\w+\.)*(?:Test|TestCase|TestCaseSource|UnityTest)\b")
COMMENT=re.compile(r'//[^\n]*|/\*.*?\*/|@"(?:""|[^"])*"|"(?:\\.|[^"\\])*"', re.S)

def register(commands):
    sub=commands.add_parser("map",help="Update a private Unity index and print a bounded overview")
    sub.add_argument("path",type=Path)
    sub.add_argument("--find",help="Filter rows by path, type, assembly or GUID")
    sub.add_argument("--limit",type=int,default=12)
    sub.add_argument("--offset",type=int,default=0)
    sub.add_argument("--changes",action="store_true",help="Only differences since last indexing")
    sub.add_argument("--refresh",action="store_true")
    sub.set_defaults(run=run)

def linked(p):
    return p.is_symlink() or getattr(p,"is_junction",lambda:False)()

def files(root):
    def fail(exc):
        raise exc
    for base in (root/"Assets",root/"Packages"):
        if not base.exists() or linked(base):
            continue
        for folder,dirs,names in os.walk(base,onerror=fail):
            parent=Path(folder)
            dirs[:]=sorted(d for d in dirs if not d.startswith(".") and not d.endswith("~") and not linked(parent/d))
            for name in names:
                path=parent/name
                if path.suffix.lower() in TYPES and not linked(path):
                    yield path

def stamp(path):
    if not path.is_file() or linked(path):
        return "-"
    st=path.stat()
    return f"{st.st_mtime_ns}:{st.st_size}"

def inspect(path,meta):
    kind=path.suffix.lower()
    item={"kind":kind,"names":[],"refs":[],"guid":""}
    if meta.is_file() and not linked(meta):
        with meta.open("rb") as f:
            m=re.search(rb"(?m)^guid:\s*([a-fA-F0-9]{32})\b",f.read(4096))
            if m:
                item["guid"]=m[1].decode().lower()
    if kind==".cs":
        text=COMMENT.sub(" ",path.read_text(encoding="utf-8-sig",errors="replace"))
        item["names"]=[n+(":"+base.strip()[:85] if base else "") for n,base in CLASS.findall(text)]
        item["tests"]=len(TEST.findall(text))
    elif kind in (".asmdef",".asmref"):
        data=json.loads(path.read_text(encoding="utf-8-sig"))
        item["names"]=[data.get("name") or data.get("reference","")]
        item["assemblies"]=data.get("references",[])
        if not all(isinstance(n,str) for n in item["names"]+item["assemblies"]):
            raise ValueError(f"Invalid assembly metadata: {path.name}")
    else:
        with path.open("rb") as stream:
            if not stream.read(12).removeprefix(b"\xef\xbb\xbf").startswith(b"%YAML"):
                item["binary"]=True
            else:
                stream.seek(0)
                item["refs"]=sorted({m[1].decode().lower() for line in stream for m in REF.finditer(line)})
    return item

def update(root,refresh):
    file=folder_for(root)/"unity-map.sqlite"
    db=sqlite3.connect(file,timeout=10)
    try:
        with db:
            db.execute("CREATE TABLE IF NOT EXISTS assets(path TEXT PRIMARY KEY, stamp TEXT, info TEXT)")
            db.execute("BEGIN IMMEDIATE")
            old={path:(sig,info) for path,sig,info in db.execute("SELECT path,stamp,info FROM assets")}
            data={}
            changes={}
            for path in files(root):
                key=path.relative_to(root).as_posix()
                meta=Path(str(path)+".meta")
                sig=stamp(path)+"/"+stamp(meta)
                prior=old.pop(key,None)
                if not refresh and prior and prior[0]==sig:
                    data[key]=json.loads(prior[1])
                    continue
                item=inspect(path,meta)
                if sig!=stamp(path)+"/"+stamp(meta):
                    raise ValueError(f"Changed during scan: {key}. Retry.")
                db.execute("INSERT OR REPLACE INTO assets VALUES(?,?,?)",(key,sig,json.dumps(item)))
                changes[key]="modified" if prior else "added"
                data[key]=item
            for key in old:
                db.execute("DELETE FROM assets WHERE path=?",(key,))
                changes[key]="removed"
            return data,changes
    finally:
        db.close()

def run(args):
    root=args.path
    if not (root/"Assets").is_dir() or linked(root/"Assets") or not (root/"ProjectSettings/ProjectVersion.txt").is_file():
        raise ValueError("Expected a Unity project with local Assets")
    if not 1<=args.limit<=100 or args.offset<0:
        raise ValueError("Expected --limit 1..100 and --offset >=0")
    try:
        data,changes=update(root,args.refresh)
    except (sqlite3.Error,TypeError,AttributeError) as exc:
        raise ValueError(f"Index update failed: {exc}") from exc
    kinds=Counter(d["kind"] for d in data.values())
    guids=defaultdict(list)
    incoming=defaultdict(list)
    for name,d in data.items():
        if d["guid"]:
            guids[d["guid"]].append(name)
        for ref in d["refs"]:
            incoming[ref].append(name)
    print(" ".join(f"{k}={v}" for k,v in sorted(kinds.items())))
    print("files=",len(data)," updated=",len(changes)," test-attributes=",sum(d.get("tests",0) for d in data.values()),
          " binary/other=",sum(bool(d.get("binary")) for d in data.values())," duplicate-guids=",sum(len(v)>1 for v in guids.values()),sep="")
    search=(args.find or "").casefold()
    matches=0
    for key in sorted(changes if args.changes else data,key=str.casefold):
        item=data.get(key,{})
        names=item.get("names",[])
        asm=item.get("assemblies",[])
        if search and search not in " ".join([key,item.get("guid",""),*names,*asm]).casefold():
            continue
        matches+=1
        if not args.offset<matches<=args.offset+args.limit:
            continue
        refs=item.get("refs",[])
        targets=[p for g in refs for p in guids.get(g,())]
        callers=incoming.get(item.get("guid"),[])
        text=[changes.get(key,""),key,*names[:4]]
        if item.get("tests"):
            text.append(f"test-attributes={item['tests']}")
        if refs:
            text.append(f"direct GUIDs={len(refs)}")
        if item.get("binary"):
            text.append("[not YAML]")
        for label,items in (("targets",targets),("used by",callers),("assemblies",asm)):
            if items:
                text.append(f"{label}({len(items)}): "+", ".join(sorted(items)[:4]))
        print(" ".join(" ".join(text).split())[:500])
    print(f"matches={matches} offset={args.offset} limit={args.limit}")
    return 0