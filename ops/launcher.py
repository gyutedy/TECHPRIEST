import os
import subprocess
import sys

root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
env_path = os.path.join(root, "env_techpriest")

if not os.path.isfile(env_path):
    print("env_techpriest absent : copier env_techpriest.example et remplir les cles", file=sys.stderr)
    raise SystemExit(1)

with open(env_path, encoding="utf-8") as handle:
    for line in handle:
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key, value = key.strip(), value.strip()
        if key and value:
            os.environ[key] = value

os.environ["PYTHONIOENCODING"] = "utf-8"
os.environ["PYTHONUTF8"] = "1"

repo_url = sys.argv[1] if len(sys.argv) > 1 else "https://github.com/gyutedy/TECHPRIEST"
command = [
    sys.executable,
    "-m",
    "modal",
    "run",
    "--detach",
    "ops/techpriest_ops.py::run_session",
    "--repo-url",
    repo_url,
]
result = subprocess.run(command, cwd=root)
raise SystemExit(result.returncode)
