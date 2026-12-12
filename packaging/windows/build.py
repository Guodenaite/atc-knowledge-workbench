"""Build the Windows x64 acceptance installer using a dedicated Python 3.12 venv."""
import argparse
import hashlib
from importlib import metadata
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import zipfile


ROOT = Path(__file__).resolve().parents[2]
HERE = Path(__file__).resolve().parent
SNAP = "atc-role1-full-20261208-v2"

def download(url, dest, local_path=None):
    if local_path:
        shutil.copyfile(local_path, dest)
        return
    subprocess.run(["powershell.exe","-NoProfile","-NonInteractive","-Command",
                    "$ErrorActionPreference='Stop'; $ProgressPreference='SilentlyContinue'; Invoke-WebRequest -UseBasicParsing -Uri $env:ATC_BUILD_URL -OutFile $env:ATC_BUILD_DEST -TimeoutSec 60"],
                   env={**os.environ,"ATC_BUILD_URL":url,"ATC_BUILD_DEST":str(dest)},check=True)

def tree(src, dst):
    shutil.copytree(src, dst, ignore=shutil.ignore_patterns("__pycache__", "*.pyc", "site-packages"))

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--name", help="安装包文件名，例如 空管知识工作台v0.2.exe")
    args = parser.parse_args()
    if args.name and (Path(args.name).name != args.name or Path(args.name).suffix.lower() != ".exe"):
        parser.error("--name must be an .exe filename")
    if os.name != "nt" or sys.version_info[:2] != (3,12) or sys.prefix == sys.base_prefix or sys.maxsize <= 2**32:
        parser.error("Use a dedicated Windows x64 Python 3.12 venv with services/agent/requirements.txt installed")
    # Resolve the dependency closure instead of copying unrelated packages from the builder.
    from packaging.requirements import Requirement
    from packaging.utils import canonicalize_name
    requirements = (ROOT/"services/agent/requirements.txt").read_text(encoding="utf-8")
    todo = [Requirement(line.partition("#")[0].strip())
            for line in requirements.splitlines() if line.partition("#")[0].strip()]
    packages = {}
    while todo:
        requirement = todo.pop()
        if requirement.marker is not None and not requirement.marker.evaluate({"extra": ""}): continue
        dist = metadata.distribution(requirement.name)
        if dist.version not in requirement.specifier:
            raise ValueError(f"Installed {requirement.name} {dist.version} does not meet {requirement.specifier}")
        name = canonicalize_name(dist.metadata["Name"])
        if name in packages: continue
        packages[name] = dist
        for raw in dist.requires or ():
            todo.append(Requirement(raw))
    rev = subprocess.check_output(["git","rev-parse","--short=12","HEAD"],cwd=ROOT,text=True).strip()
    args.output.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory() as temp:
        work = Path(temp)
        dest = work/"payload"
        runtime = dest/"runtime"/"python"
        runtime.mkdir(parents=True)
        base = Path(sys.base_prefix)
        for path in [base/"python.exe",base/"pythonw.exe",base/"LICENSE.txt",*base.glob("*.dll")]:
            shutil.copy2(path,runtime/path.name)
        tree(base/"Lib",runtime/"Lib")
        tree(base/"DLLs",runtime/"DLLs")
        site = runtime/"Lib"/"site-packages"
        for dist in packages.values():
            for file in dist.files or ():
                if ".." in file.parts or "__pycache__" in file.parts or file.suffix==".pyc": continue
                target = site/file
                target.parent.mkdir(parents=True,exist_ok=True)
                shutil.copyfile(dist.locate_file(file),target)
        (runtime/"python312._pth").write_text("Lib\nDLLs\n.\nLib/site-packages\n../../database\n../../services/models\n../../services/agent\n",encoding="ascii")
        node = shutil.which("node")
        if not node: raise RuntimeError("Node.js is required on the build machine")
        shutil.copyfile(node,dest/"runtime/node.exe")
        node_version = subprocess.check_output([node,"-v"],text=True).strip()
        download(f"https://raw.githubusercontent.com/nodejs/node/{node_version}/LICENSE",dest/"runtime/NODE-LICENSE.txt", os.environ.get("ATC_NODE_LICENSE"))
        for folder in ["apps/desktop","database/atc_kb","services/models/atc_models"]:
            tree(ROOT/folder,dest/folder)
        for source in (ROOT/"services/agent").glob("*.py"):
            target = dest/"services/agent"/source.name
            target.parent.mkdir(parents=True,exist_ok=True)
            shutil.copyfile(source,target)
        for file in ["services/models/models.toml","contracts/session.example.json","data/samples/data/atc-sft-v1.0.jsonl", *[f"database/snapshots/{SNAP}/{f}" for f in ("catalog.sqlite3","source-bundle.json")]]:
            target=dest/file
            target.parent.mkdir(parents=True,exist_ok=True)
            shutil.copyfile(ROOT/file,target)
        shutil.copyfile(HERE/"launcher.py",dest/"launcher.py")
        (dest/"build.json").write_text(json.dumps({"commit":rev,"python":sys.version.split()[0],"node":subprocess.check_output([node,"-v"],text=True).strip(),"packages":{n:d.version for n,d in sorted(packages.items())}},indent=2))
        compiler=Path(os.environ["WINDIR"])/"Microsoft.NET/Framework64/v4.0.30319/csc.exe"
        sdk_version = "1.0.2903.40"
        sdk = work/"webview2.nupkg"
        sdk_url = f"https://api.nuget.org/v3-flatcontainer/microsoft.web.webview2/{sdk_version}/microsoft.web.webview2.{sdk_version}.nupkg"
        download(sdk_url,sdk,os.environ.get("ATC_WEBVIEW2_SDK"))
        if hashlib.sha256(sdk.read_bytes()).hexdigest() != "ef128016dd1e51c59178c827ed5b8aa3322c57afa8675d930f8109505542ad74":
            raise ValueError("WebView2 SDK checksum mismatch")
        with zipfile.ZipFile(sdk) as z:
            for member in ("lib/net462/Microsoft.Web.WebView2.Core.dll","lib/net462/Microsoft.Web.WebView2.WinForms.dll","runtimes/win-x64/native/WebView2Loader.dll","LICENSE.txt"):
                name = "WebView2-LICENSE.txt" if member=="LICENSE.txt" else Path(member).name
                (dest/name).write_bytes(z.read(member))
        subprocess.run([str(compiler),"/nologo","/target:winexe","/platform:x64","/codepage:65001","/r:System.Windows.Forms.dll","/r:System.Drawing.dll",
                        "/r:"+str(dest/"Microsoft.Web.WebView2.Core.dll"),"/r:"+str(dest/"Microsoft.Web.WebView2.WinForms.dll"),
                        "/out:"+str(dest/"ATCDesktop.exe"),str(HERE/"Desktop.cs")],check=True)
        archive=work/"payload.zip"
        with zipfile.ZipFile(archive,"w",zipfile.ZIP_DEFLATED,compresslevel=5) as z:
            for file in sorted(dest.rglob("*")):
                if file.is_file(): z.write(file,file.relative_to(dest))
        compiler=Path(os.environ["WINDIR"])/"Microsoft.NET/Framework64/v4.0.30319/csc.exe"
        out = args.output.resolve() / (args.name or f"ATC-Workbench-{rev}-win-x64-setup.exe")
        if out.exists():
            raise FileExistsError(out)
        subprocess.run([str(compiler),"/nologo","/target:winexe","/platform:x64","/codepage:65001","/r:System.Windows.Forms.dll","/r:System.IO.Compression.FileSystem.dll","/r:System.IO.Compression.dll","/r:Microsoft.CSharp.dll","/resource:"+str(archive)+",payload","/out:"+str(out),str(HERE/"Setup.cs")],check=True)
        print(out)
if __name__=="__main__": main()
