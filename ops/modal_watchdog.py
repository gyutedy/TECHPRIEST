import json
import os
import subprocess
import sys
import time

import modal

app = modal.App("techpriest-watchdog")

lock = modal.Dict.from_name("techpriest-watchdog-lock", create_if_missing=True)

image = modal.Image.debian_slim(python_version="3.12").apt_install("git").pip_install("modal", "fastapi[standard]")

SECRET_KEYS = (
    "TELEGRAM_BOT_TOKEN",
    "TELEGRAM_ALLOWED_USER_ID",
    "GITHUB_TOKEN",
    "MODAL_TOKEN_ID",
    "MODAL_TOKEN_SECRET",
    "WATCHDOG_TOKEN",
)

if modal.is_local():
    runtime_secret = modal.Secret.from_dict({key: os.environ.get(key, "") for key in SECRET_KEYS})
else:
    runtime_secret = modal.Secret.from_dict({})


@app.function(image=image, secrets=[runtime_secret], timeout=300)
@modal.fastapi_endpoint(method="GET")
def watchdog(token: str = "", force: str = ""):
    if not token or token != os.environ.get("WATCHDOG_TOKEN", ""):
        return {"status": "unauthorized"}

    env = os.environ.copy()
    listed = subprocess.run(
        [sys.executable, "-m", "modal", "app", "list", "--json"],
        capture_output=True,
        text=True,
        env=env,
        timeout=60,
    )
    try:
        apps = json.loads(listed.stdout)
    except Exception:
        apps = []

    active = [
        item
        for item in apps
        if item.get("description") == "techpriest-ops"
        and str(item.get("tasks", "0")) != "0"
        and str(item.get("state", "")).startswith("ephemeral")
    ]
    if active and force.lower() in ("1", "true", "yes"):
        for item in active:
            subprocess.run(
                [sys.executable, "-m", "modal", "app", "stop", "-y", item["app_id"]],
                env=env,
                capture_output=True,
                text=True,
                timeout=60,
            )
        time.sleep(8)
        active = []

    if active:
        return {"status": "running", "app_id": active[0].get("app_id")}

    if not force:
        now = time.time()
        last = float(lock.get("last_start", 0) or 0)
        if now - last < 240:
            return {"status": "recently_started"}
        lock.put("last_start", now)

    repo = "/tmp/techpriest"
    subprocess.run(["rm", "-rf", repo], check=False)
    clone = subprocess.run(
        ["git", "clone", "--depth", "1", "https://github.com/gyutedy/TECHPRIEST.git", repo],
        capture_output=True,
        text=True,
        timeout=180,
    )
    if clone.returncode != 0:
        return {"status": "clone_error", "detail": clone.stderr[-400:]}

    with open(os.path.join(repo, "env_techpriest"), "w", encoding="utf-8") as handle:
        for key in SECRET_KEYS:
            if key != "WATCHDOG_TOKEN":
                handle.write(key + "=" + os.environ.get(key, "") + "\n")

    started = subprocess.run(
        [
            sys.executable,
            "-m",
            "modal",
            "run",
            "--detach",
            "ops/techpriest_ops.py::run_session",
            "--repo-url",
            "https://github.com/gyutedy/TECHPRIEST",
        ],
        cwd=repo,
        env=env,
        capture_output=True,
        text=True,
        timeout=300,
    )
    if started.returncode != 0:
        return {"status": "start_error", "detail": (started.stdout + started.stderr)[-500:]}
    return {"status": "started", "detail": started.stdout[-300:]}
