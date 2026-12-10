"""Start only bundled components. Edge uses a stable origin and a separate user profile."""
from contextlib import ExitStack
import ctypes
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import time
import urllib.request
import urllib.error

ROOT = Path(__file__).resolve().parent
DATA = Path(os.environ["LOCALAPPDATA"])/"ATCWorkbench"/"user"
SNAP = "atc-role1-full-20261208-v2"
FRONT = 4196
HTTP = urllib.request.build_opener(urllib.request.ProxyHandler({}))

def free_port():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1",0))
        return sock.getsockname()[1]

def start(stack,args,cwd,env,url):
    log = stack.enter_context((DATA/"startup.log").open("ab"))
    proc = subprocess.Popen(args,cwd=cwd,env=env,stdout=log,stderr=log,creationflags=subprocess.CREATE_NO_WINDOW)
    def stop():
        if proc.poll() is None: proc.terminate()
        proc.wait(8)
    stack.callback(stop)
    for _ in range(150):
        if proc.poll() is not None: raise RuntimeError("服务退出，请查看 "+str(DATA/"startup.log"))
        try:
            with HTTP.open(url,timeout=.5): return
        except (OSError,urllib.error.URLError): time.sleep(.12)
    raise RuntimeError("服务启动超时："+url)

def run():
    DATA.mkdir(parents=True,exist_ok=True)
    env=dict(os.environ,PYTHONUTF8="1")
    py=[str(ROOT/"runtime/python/python.exe"),"-B","-X","utf8","-m"]
    with ExitStack() as stack:
        # Prevent accidental connection to another program at the persistent UI origin.
        with socket.socket() as probe:
            probe.bind(("127.0.0.1",FRONT))
        port=free_port();kb=f"http://127.0.0.1:{port}"
        start(stack,py+["atc_kb","serve","--db",f"snapshots/{SNAP}/catalog.sqlite3","--port",str(port)],ROOT/"database",env,kb+"/v1/snapshots/"+SNAP)
        port=free_port();gw=f"http://127.0.0.1:{port}"
        start(stack,py+["atc_models","--log",str(DATA/"model-calls.jsonl"),"serve","--port",str(port)],ROOT/"services/models",env,gw+"/health")
        port=free_port();ag=f"http://127.0.0.1:{port}"
        env.update(ATC_KB_URL=kb,ATC_MODELS_URL=gw,ATC_AGENT_URL=ag,ATC_PREVIEW_PORT=str(FRONT),ATC_SNAPSHOT_ID=SNAP)
        start(stack,py+["uvicorn","app:app","--host","127.0.0.1","--port",str(port)],ROOT/"services/agent",env,ag+"/openapi.json")
        url=f"http://127.0.0.1:{FRONT}"
        start(stack,[str(ROOT/"runtime/node.exe"),str(ROOT/"apps/desktop/preview.mjs")],ROOT,env,url+"/")
        if "--verify" in sys.argv:
            req=urllib.request.Request(url+"/api/agent/chat",data=json.dumps({"question":"民航法第31条及其关联条款分别有什么规定？","snapshot_id":SNAP,"selected_model":"mock","enable_followup":True}).encode(),headers={"Content-Type":"application/json"})
            with HTTP.open(req,timeout=60) as resp: session=json.load(resp)
            if session["actual_model"]!="mock" or session["followup_count"]!=1 or not any(e["evidence_id"]=="MHL-2025-034-001" for e in session["evidence"]): raise RuntimeError("mock 验收失败")
            print("PASS",session["run_id"])
            return
        edge=next((p for key in ("ProgramFiles(x86)","ProgramFiles","LOCALAPPDATA") if os.environ.get(key) for p in [Path(os.environ[key])/"Microsoft/Edge/Application/msedge.exe"] if p.is_file()),None)
        if not edge: raise RuntimeError("请安装 Microsoft Edge 后从开始菜单重开。")
        subprocess.run([str(edge),"--app="+url,"--user-data-dir="+str(DATA/"edge"),"--no-first-run","--disable-background-mode"],check=True)

if __name__=="__main__":
    try: run()
    except Exception as exc:
        if "--verify" in sys.argv: raise
        ctypes.windll.user32.MessageBoxW(None,str(exc),"空管工作台启动失败",16)
