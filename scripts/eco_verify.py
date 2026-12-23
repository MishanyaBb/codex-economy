"""Unity Pipeline 1.1: bounded results, recompile and test runs pinned to the requested project."""
from collections import Counter
import time

def register(sub):
    group=sub.add_mutually_exclusive_group()
    group.add_argument('--filter',help='EditMode name filter')
    group.add_argument('--auto',action='store_true',help='Select related EditMode tests by C# filename, or all local non-explicit EditMode tests')
    sub.add_argument('--play-filter',help='Additionally run matching PlayMode tests asynchronously')
    sub.add_argument('--timeout',type=int,default=120,help='Per-operation timeout, in seconds')

def rows(value):
    if isinstance(value,dict):
        value=value.get("results", [value])
    if not isinstance(value,list) or any(not isinstance(row,dict) for row in value):
        raise ValueError("Unexpected Pipeline record format")
    return value

def select(records, target):
    records=[r for r in records if not r.get("Explicit",r.get("explicit",False))]
    if not records:
        raise ValueError("No non-explicit EditMode tests discovered")
    if not target:
        return ""
    from pathlib import Path
    name=Path(target).stem
    if any(name.casefold() in str(r.get("FullName",r.get("fullName",""))).casefold() for r in records):
        return name
    raise ValueError("No EditMode test name matches "+name+". Use --filter with a known fixture or --auto without --file for the full suite.")

def idle(call, testing):
    info=call("editor","status")
    if info.get("playMode")!="stopped" or info.get("compiling") or info.get("domainReloadInProgress") or info.get("status","ready")!="ready":
        raise ValueError("Editor is not idle. Wait for Edit Mode.")
    if testing:
        if info.get("sceneDirty") is not False:
            raise ValueError("Unsaved or unknown scene state. Tests not started.")
        if call("test","status","--detail","summary").get("status") not in ("no_tests","completed","failed","cancelled","error","timed_out"):
            raise ValueError("Existing or unknown test run. Tests not started.")

def poll(call,kind,first,timeout):
    current=first.get("operation",first)
    token=current.get("id")
    stop=time.monotonic()+timeout
    while current.get("status") not in ("completed","up_to_date"):
        if current.get("failed") or current.get("status") in ("failed","error","superseded","idle","cancelled","timed_out","no_tests"):
            raise ValueError(str(current)[:1100])
        if not token:
            raise ValueError("Missing operation ID: "+str(current)[:360])
        if time.monotonic()>=stop:
            raise ValueError(f"{kind} timeout, check operation {token}")
        time.sleep(1)
        try:
            if kind=="test":
                current=call("test","status","--id",str(token),"--detail","failures")
            else:
                current=call("script","recompile_status","--id",str(token))
        except ValueError as exc:
            # Domain reload temporarily removes the Pipeline listener.
            if not any(marker in str(exc).lower() for marker in ("(12)","connection refused","not reachable","editor_not_running","connection reset","connection closed","broken pipe","error sending request","(13)","(7)")):
                raise
            continue
        if current.get("id") and current["id"]!=token:
            raise ValueError("Operation replaced by another run")
    return current

def run_tests(call, mode, pattern, timeout):
    idle(call,True)
    opts=["--mode",mode,"--timeout",str(timeout)]
    if pattern:
        opts+=["--filter",pattern]
    label="EditMode" if mode=="editor" else "PlayMode"
    print(label,"filter:",pattern or "(all non-explicit)")
    if mode=="editor":
        result=rows(call("test","run",*opts))
        count=Counter(str(x.get("status","")).lower() for x in result)
        total,passed,skipped=len(result),count["passed"],count["skipped"]
        bad=[x for x in result if str(x.get("status","")).lower() not in ("passed","skipped")]
    else:
        start=call("test","run",*opts,"--async-tests","true")
        response=poll(call,"test",start,timeout)
        summary=response.get("summary") or {}
        total,passed,skipped=[int(summary.get(k,0)) for k in ("total","passed","skipped")]
        bad=response.get("results") or []
        if summary.get("failed") or summary.get("inconclusive"):
            raise ValueError(str(response)[:1200])
    print(f"{label}: {passed}/{total} passed, {skipped} skipped")
    if not passed or bad or passed+skipped!=total:
        raise ValueError("No passing tests or incomplete suite: "+str(bad[:2])[:1100])

def verify(args,pipeline,analyze):
    if not 5<=args.timeout<=130:
        raise ValueError("--timeout must be 5..130 seconds")
    for value in (args.filter,args.play_filter):
        if value is not None and not value.strip():
            raise ValueError("Empty test filter")
    def call(group,action,*params):
        return pipeline(args.path,group,action,*params)
    before=call("console","status")
    idle(call,bool(args.filter or args.auto or args.play_filter))
    failed=0
    try:
        current=poll(call,"compile",call("script","recompile"),args.timeout)
        if current.get("failed") or current.get("compilationFailed"):
            raise ValueError("Compile failed: "+str(current)[:800])
        print("Editor compilation:",current.get("status"))
        failed=int(analyze(args))
        if failed:
            print("Tests skipped after analysis errors")
        else:
            pattern=args.filter
            if args.auto:
                pattern=select(rows(call("test","list","--mode","editor")),args.file)
            if pattern is not None:
                run_tests(call,"editor",pattern,args.timeout)
            if args.play_filter:
                run_tests(call,"playmode",args.play_filter,args.timeout)
            if pattern is None and not args.play_filter:
                print("Tests: not requested")
    except (ValueError,OSError,TimeoutError) as exc:
        print("Verification failed:",str(exc)[:1500])
        failed=1
    after=call("console","status")
    truth=after.get("groundTruth") or {}
    print("Console: errors",truth.get("consoleErrors"),"warnings",truth.get("consoleWarnings"))
    if truth.get("compilationFailed") is not False or truth.get("compiling") is not False or truth.get("consoleErrors")!=0:
        failed=1
    if before.get("session") and before.get("cursor") is not None:
        logs=call("console","get","--since",str(before["cursor"]),"--since-session",before["session"],"--level","error","--tail","4")
        for message in (logs.get("entries") or [])[:3]:
            print(str(message)[:650])
            failed=1
        if logs.get("reset") or logs.get("dropped"):
            print("Console history incomplete. Inspect the original log.")
            failed=1
    return failed