import os
import socket
import subprocess
import sys
import time

import modal

DEFAULT_KEYS = (
    "TELEGRAM_BOT_TOKEN",
    "TELEGRAM_ALLOWED_USER_ID",
    "GITHUB_TOKEN",
    "MODAL_TOKEN_ID",
    "MODAL_TOKEN_SECRET",
)


def repo_root():
    return os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def load_env_file(root=None):
    base = root or repo_root()
    loaded = []
    for name in (".env", "env_techpriest"):
        path = os.path.join(base, name)
        if not os.path.isfile(path):
            continue
        try:
            with open(path, encoding="utf-8") as handle:
                for line in handle:
                    line = line.strip()
                    if not line or line.startswith("#") or "=" not in line:
                        continue
                    key, value = line.split("=", 1)
                    key, value = key.strip(), value.strip()
                    if key and value and not os.environ.get(key):
                        os.environ[key] = value
                        loaded.append(key)
        except OSError:
            continue
    return loaded


def missing_keys(keys=DEFAULT_KEYS):
    return [key for key in keys if not os.environ.get(key)]


def local_secret_values(keys=DEFAULT_KEYS):
    return {key: os.environ[key] for key in keys if os.environ.get(key)}


APP_NAME = "techpriest-ops"

SESSION_SECONDS = 3600
IDLE_SECONDS = 600
STARTUP_GRACE_SECONDS = 180
BRIDGE_SCRIPT = "ops/telegram_bridge.py"

app = modal.App(APP_NAME)

if modal.is_local():
    load_env_file()
    absent = missing_keys()
    if absent:
        print("[env_techpriest] cles manquantes : " + ", ".join(absent), file=sys.stderr)
    runtime_secret = modal.Secret.from_dict(local_secret_values())
else:
    runtime_secret = modal.Secret.from_dict({})

OPS_DIR = os.path.dirname(os.path.abspath(__file__))

image = modal.Image.from_dockerfile(
    os.path.join(OPS_DIR, "image.Dockerfile"),
    add_python="3.12",
)

projects_volume = modal.Volume.from_name("techpriest-projects", create_if_missing=True)


def _configure_git_credentials():
    helper = "!f() { printf 'username=x-access-token\\npassword=%s\\n' \"$GITHUB_TOKEN\"; }; f"
    subprocess.run(
        ["git", "config", "--global", "credential.https://github.com.helper", helper],
        check=True,
    )
    subprocess.run(
        ["git", "config", "--global", "credential.https://github.com.username", "x-access-token"],
        check=True,
    )


def _wait_for_port(port, timeout_seconds):
    deadline = time.monotonic() + timeout_seconds
    while time.monotonic() < deadline:
        try:
            with socket.create_connection(("127.0.0.1", port), timeout=2):
                return
        except OSError:
            time.sleep(2)
    raise RuntimeError("opencode server not listening on port " + str(port))


def _stop(process):
    if process.poll() is None:
        process.terminate()
    try:
        process.wait(timeout=10)
    except subprocess.TimeoutExpired:
        process.kill()
        process.wait(timeout=10)


@app.function(
    image=image,
    cpu=1,
    memory=2048,
    timeout=SESSION_SECONDS,
    scaledown_window=IDLE_SECONDS,
    volumes={"/projects": projects_volume},
    secrets=[runtime_secret],
)
def run_session(repo_url: str, worktree: str | None = None):
    if os.environ.get("GITHUB_TOKEN"):
        _configure_git_credentials()

    work = "/work/repo"
    subprocess.run(["git", "clone", repo_url, work], check=True)
    if worktree:
        linked = "/work/wt"
        subprocess.run(
            ["git", "-C", work, "worktree", "add", linked, worktree],
            check=True,
        )
        work = linked
    os.chdir(work)

    os.environ.setdefault("XDG_DATA_HOME", "/projects/opencode-data")
    os.makedirs("/projects/opencode-data", exist_ok=True)
    os.environ.setdefault("XDG_CONFIG_HOME", "/projects/opencode-config")
    os.makedirs("/projects/opencode-config", exist_ok=True)

    os.environ["OPENCODE_SERVER_VERSION"] = "v1"
    os.environ["OPENCODE_API_URL"] = "http://127.0.0.1:4096"
    os.environ.setdefault("OPENCODE_MODEL_PROVIDER", "opencode")
    os.environ.setdefault("OPENCODE_MODEL_ID", "hy4-flash-free")
    os.environ.setdefault("BOT_LOCALE", "fr")

    server = subprocess.Popen(["opencode", "serve", "--port", "4096", "--hostname", "127.0.0.1"])
    try:
        _wait_for_port(4096, STARTUP_GRACE_SECONDS)
        bot = subprocess.Popen(["python3", os.path.join(work, BRIDGE_SCRIPT)])
        try:
            deadline = time.monotonic() + SESSION_SECONDS - 20
            while time.monotonic() < deadline:
                if server.poll() is not None:
                    raise RuntimeError("opencode server exited early")
                if bot.poll() is not None:
                    raise RuntimeError("telegram bridge exited early")
                time.sleep(10)
        finally:
            _stop(bot)
    finally:
        _stop(server)


if __name__ == "__main__":
    pass
