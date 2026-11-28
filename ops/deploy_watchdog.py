import os
import secrets
import subprocess
import sys

root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
env_path = os.path.join(root, "env_techpriest")
token_path = os.path.join(root, ".watchdog_token")

if not os.path.isfile(env_path):
    print("env_techpriest absent", file=sys.stderr)
    raise SystemExit(1)

with open(env_path, encoding="utf-8") as handle:
    for line in handle:
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            key, value = line.split("=", 1)
            if key.strip() and value.strip():
                os.environ[key.strip()] = value.strip()

if os.path.isfile(token_path):
    with open(token_path, encoding="utf-8") as handle:
        watchdog_token = handle.read().strip()
else:
    watchdog_token = secrets.token_urlsafe(24)
    with open(token_path, "w", encoding="utf-8") as handle:
        handle.write(watchdog_token + "\n")
    os.chmod(token_path, 0o600)

os.environ["WATCHDOG_TOKEN"] = watchdog_token
os.environ["PYTHONIOENCODING"] = "utf-8"
os.environ["PYTHONUTF8"] = "1"

result = subprocess.run(
    [sys.executable, "-m", "modal", "deploy", "ops/modal_watchdog.py"],
    cwd=root,
    env=os.environ,
)
if result.returncode != 0:
    raise SystemExit(result.returncode)

print("WATCHDOG_TOKEN=" + watchdog_token)
print("Dans Cloudflare : wrangler secret put WATCHDOG_TOKEN ; wrangler secret put WATCHDOG_URL")
