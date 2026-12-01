import json
import os
import re
import shutil
import subprocess
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

TOKEN = os.environ.get("TELEGRAM_BOT_TOKEN", "")
ALLOWED = os.environ.get("TELEGRAM_ALLOWED_USER_ID", "")
API_URL = os.environ.get("OPENCODE_API_URL", "http://127.0.0.1:4096").rstrip("/")
REPO_DIR = "/work/repo"
PROJECTS_DIR = "/work/projects"
MODEL = "opencode/hy4-flash-free"
AGENT = "techpriest"

state = {
    "mode": "menu",
    "session": None,
    "projects": [],
    "offset": 0,
    "busy": False,
    "last_answer": "",
    "project": REPO_DIR,
    "pending_context": "",
}

MEMORY_DIR = "/projects/techpriest"
SESSION_FILE = os.path.join(MEMORY_DIR, "session.json")
TRANSCRIPT_FILE = os.path.join(MEMORY_DIR, "transcript.json")
RITES_DIR = os.path.join(MEMORY_DIR, "rites")


def rites_path(repo):
    return os.path.join(RITES_DIR, re.sub(r"[^A-Za-z0-9_.-]", "_", repo) + ".md")


def telegram(method, params=None, payload=None, timeout=35):
    url = "https://api.telegram.org/bot" + TOKEN + "/" + method
    data = None
    headers = {}
    if payload is not None:
        data = json.dumps(payload).encode("utf-8")
        headers["Content-Type"] = "application/json"
    elif params:
        url += "?" + urllib.parse.urlencode(params)
    request = urllib.request.Request(url, data=data, headers=headers)
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return json.load(response)


def opencode(method, path, payload=None, timeout=120, extra_headers=None):
    url = API_URL + path
    data = None
    headers = dict(extra_headers or {})
    if payload is not None:
        data = json.dumps(payload).encode("utf-8")
        headers["Content-Type"] = "application/json"
    request = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            body = response.read().decode("utf-8")
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", "replace")[:400]
        raise RuntimeError("HTTP " + str(exc.code) + ": " + detail) from exc
    return json.loads(body) if body else None


def send_text(text, markup=None):
    print("[bridge] send " + str(text)[:100], flush=True)
    payload = {"chat_id": ALLOWED, "text": text[:3900]}
    if markup:
        payload["reply_markup"] = markup
    telegram("sendMessage", payload=payload)


def menu_markup():
    return {
        "inline_keyboard": [
            [
                {"text": "Rechercher un projet", "callback_data": "menu:search"},
                {"text": "Lien GitHub", "callback_data": "menu:github"},
            ],
            [{"text": "Projet courant", "callback_data": "menu:current"}],
        ]
    }


def show_menu():
    state["mode"] = "menu"
    send_text("Choisis : recherche de projet, lien GitHub, ou continue sur le projet courant.", menu_markup())


def project_list(query=""):
    try:
        projects = opencode("GET", "/project") or []
    except Exception as exc:
        send_text("Impossible de lister les projets : " + str(exc))
        return []
    state["projects"] = projects
    if query:
        projects = [p for p in projects if query.lower() in json.dumps(p).lower()]
    return projects


def show_projects(query=""):
    projects = project_list(query)
    if not projects:
        send_text("Aucun projet trouvé. Tu peux coller un lien GitHub avec le bouton dédié.")
        return
    rows = []
    for project in projects[:10]:
        worktree = project.get("worktree") or {}
        path = worktree.get("path") or project.get("id") or ""
        label = os.path.basename(str(path)) or str(project.get("id"))
        rows.append([{"text": label[:60], "callback_data": "project:" + str(path)[:200]}])
    send_text("Projets trouvés (" + str(len(projects)) + ") :", {"inline_keyboard": rows})


def load_json(path, default):
    try:
        with open(path, encoding="utf-8") as handle:
            return json.load(handle)
    except (OSError, ValueError):
        return default


def save_json(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as handle:
        json.dump(data, handle, ensure_ascii=False)


def remember_session(project, session_id):
    data = load_json(SESSION_FILE, {"sessions": {}})
    data.setdefault("sessions", {})[project] = session_id
    save_json(SESSION_FILE, data)


def recall_session(project):
    data = load_json(SESSION_FILE, {"sessions": {}}) or {}
    return (data.get("sessions") or {}).get(project)


def append_transcript(project, role, text):
    entries = load_json(TRANSCRIPT_FILE, [])
    if not isinstance(entries, list):
        entries = []
    entries.append({"project": project, "role": role, "text": str(text)[:2000], "time": time.time()})
    save_json(TRANSCRIPT_FILE, entries[-200:])


def transcript_context(project):
    entries = load_json(TRANSCRIPT_FILE, [])
    if not isinstance(entries, list):
        return ""
    tail = [item for item in entries if item.get("project") == project][-20:]
    if not tail:
        return ""
    lines = [str(item.get("role")) + ": " + str(item.get("text")) for item in tail]
    return "Reprise apres redemarrage, voici les derniers echanges :\n" + "\n".join(lines)


def create_session(path):
    remembered = recall_session(path)
    if remembered:
        try:
            session = opencode("GET", "/session/" + remembered, timeout=30)
            state["pending_context"] = transcript_context(path)
            print("[bridge] session reprise " + remembered, flush=True)
        except Exception:
            session = None
    else:
        session = None
    if not session:
        query = urllib.parse.urlencode({"directory": path})
        session = opencode(
            "POST",
            "/session?" + query,
            {},
            extra_headers={"x-opencode-directory": path},
        )
        state["pending_context"] = ""
        print("[bridge] session nouvelle " + str(session.get("id")), flush=True)
    state["session"] = session.get("id")
    state["project"] = path
    remember_session(path, state["session"])
    return session


def select_project(path):
    if not os.path.isdir(path):
        send_text("Chemin introuvable : " + path)
        return
    create_session(path)
    send_text("Projet actif : " + path + "\nEnvoie ton prompt.", {"remove_keyboard": True})


def clone_github(url):
    parsed = urllib.parse.urlparse(url.strip())
    parts = [part for part in parsed.path.split("/") if part]
    if (
        parsed.scheme not in ("http", "https")
        or parsed.netloc.lower() != "github.com"
        or len(parts) < 2
        or not re.match(r"^[\w.-]+$", parts[0])
        or not re.match(r"^[\w.-]+$", parts[1])
    ):
        send_text("URL GitHub invalide. Exemple : https://github.com/user/repo")
        return
    owner = parts[0]
    repo = parts[1][:-4] if parts[1].endswith(".git") else parts[1]
    branch = parts[3] if len(parts) >= 4 and parts[2] == "tree" else None
    target = os.path.join(PROJECTS_DIR, repo)
    os.makedirs(PROJECTS_DIR, exist_ok=True)
    if os.path.exists(target):
        print("[bridge] removing existing " + target, flush=True)
        shutil.rmtree(target, ignore_errors=True)
    send_text("Clonage de " + owner + "/" + repo + ("@" + branch if branch else "") + " ...")
    command = ["git", "clone", "--depth", "1"]
    if branch:
        command += ["--branch", branch]
    command += ["https://github.com/" + owner + "/" + repo + ".git", target]
    try:
        result = subprocess.run(command, capture_output=True, text=True, timeout=300)
    except subprocess.TimeoutExpired:
        send_text("Clone trop long, abandonné.")
        return
    if result.returncode != 0:
        send_text("Échec du clone : " + result.stderr[-500:])
        return
    brain = os.path.join(REPO_DIR, ".opencode")
    destination = os.path.join(target, ".opencode")
    if os.path.isdir(brain) and not os.path.exists(destination):
        shutil.copytree(brain, destination, dirs_exist_ok=True)
        print("[bridge] greffon copie vers " + destination, flush=True)
    rites = os.path.join(target, "RITES.md")
    persisted = rites_path(repo)
    os.makedirs(RITES_DIR, exist_ok=True)
    if os.path.isfile(persisted):
        shutil.copyfile(persisted, rites)
        print("[bridge] rites restaure depuis le volume", flush=True)
    else:
        template_name = "RITES_PERTURABO.md" if repo == "PERTURABO" else "MODELE_RITES.md"
        template = os.path.join(REPO_DIR, template_name)
        if os.path.isfile(template):
            shutil.copyfile(template, rites)
            shutil.copyfile(rites, persisted)
            print("[bridge] rites cree depuis " + template_name, flush=True)
    select_project(target)


def extract_text(parts):
    chunks = []
    for part in parts or []:
        if isinstance(part, dict):
            if part.get("type") == "text" and part.get("text"):
                chunks.append(str(part["text"]))
            elif part.get("type") == "step-finish" and part.get("text"):
                chunks.append(str(part["text"]))
    return "\n".join(chunks).strip()


def ask_permission(session_id, parts):
    for part in parts or []:
        if not isinstance(part, dict):
            continue
        permission_id = part.get("id") or part.get("permissionID")
        if not permission_id or "permission" not in str(part.get("type", "")):
            continue
        markup = {
            "inline_keyboard": [
                [
                    {"text": "Approuver", "callback_data": "perm:approve:" + str(permission_id)},
                    {"text": "Refuser", "callback_data": "perm:deny:" + str(permission_id)},
                ]
            ]
        }
        send_text("Approbation demandée : " + str(part.get("name") or part.get("title") or "action sensible"), markup)


def chat_worker(prompt):
    try:
        if not state["session"]:
            create_session(REPO_DIR)
        session_id = state["session"]
        full_prompt = prompt
        if state["pending_context"]:
            full_prompt = state["pending_context"] + "\n\n" + prompt
            state["pending_context"] = ""
        append_transcript(state["project"], "user", prompt)
        result = opencode(
            "POST",
            "/session/" + session_id + "/message",
            {
                "agent": AGENT,
                "model": {"providerID": "opencode", "modelID": "hy4-flash-free"},
                "parts": [{"type": "text", "text": full_prompt}],
            },
            timeout=600,
        )
        parts = (result or {}).get("parts") or []
        answer = extract_text(parts)
        ask_permission(session_id, parts)
        state["last_answer"] = answer or "Action lancée, sans texte de retour."
        append_transcript(state["project"], "agent", state["last_answer"])
        send_text(state["last_answer"])
    except Exception as exc:
        print("[bridge] opencode error " + str(exc)[:300], flush=True)
        send_text("Erreur OpenCode : " + str(exc)[:500])
    finally:
        state["busy"] = False


def chat(prompt):
    if state["busy"]:
        send_text("Une tâche est déjà en cours. Tape /status pour suivre.")
        return
    state["busy"] = True
    send_text("Le Tech-Prêtre travaille ...")
    threading.Thread(target=chat_worker, args=(prompt,), daemon=True).start()


def status():
    message = "Tâche en cours : " + ("oui" if state["busy"] else "non")
    if state["last_answer"]:
        message += "\nDernière réponse : " + state["last_answer"][:400]
    send_text(message)


def abort():
    if not state["session"]:
        send_text("Aucune session à interrompre.")
        return
    try:
        opencode("POST", "/session/" + state["session"] + "/abort", {}, timeout=60)
        send_text("Tâche interrompue.")
    except Exception as exc:
        send_text("Interruption impossible : " + str(exc)[:300])
    state["busy"] = False


def clone_worker(url):
    try:
        clone_github(url)
    finally:
        state["busy"] = False


def sync_project():
    project = state.get("project") or REPO_DIR
    lines = []
    for path, label in ((REPO_DIR, "greffon"), (project, "projet")):
        try:
            result = subprocess.run(
                ["git", "-C", path, "pull", "--ff-only"],
                capture_output=True,
                text=True,
                timeout=120,
            )
            lines.append(label + " : " + (result.stdout + result.stderr)[-250:])
        except Exception as exc:
            lines.append(label + " : " + str(exc)[:200])
    source = os.path.join(REPO_DIR, ".opencode")
    destination = os.path.join(project, ".opencode")
    if os.path.isdir(source) and os.path.isdir(destination):
        shutil.copytree(source, destination, dirs_exist_ok=True)
        lines.append("greffon recopie dans le projet")
    rites = os.path.join(project, "RITES.md")
    if os.path.isfile(rites):
        os.makedirs(RITES_DIR, exist_ok=True)
        shutil.copyfile(rites, rites_path(os.path.basename(project)))
        lines.append("rites sauvegarde sur le volume")
    send_text("\n".join(lines)[:1500] + "\nRedemarre la session pour recharger la config des agents.")


def sync_worker():
    try:
        sync_project()
    finally:
        state["busy"] = False


def handle_callback(data, callback_id):
    print("[bridge] callback " + data[:80], flush=True)
    telegram("answerCallbackQuery", payload={"callback_query_id": callback_id})
    if data.startswith("menu:"):
        choice = data.split(":", 1)[1]
        if choice == "search":
            state["mode"] = "search"
            send_text("Tape un nom à rechercher, ou choisis dans la liste :")
            show_projects()
        elif choice == "github":
            state["mode"] = "github"
            send_text("Colle une URL GitHub (ex. https://github.com/user/repo).")
        else:
            if not state["session"]:
                create_session(REPO_DIR)
            send_text("Reprise sur le projet courant. Envoie ton prompt.")
    elif data.startswith("project:"):
        state["mode"] = "chat"
        select_project(data.split(":", 1)[1])
    elif data.startswith("perm:"):
        _, response, permission_id = data.split(":", 2)
        value = "approve" if response == "approve" else "reject"
        try:
            opencode(
                "POST",
                "/session/" + str(state["session"]) + "/permissions/" + permission_id,
                {"response": value},
            )
            send_text("Approbation envoyée : " + value)
        except Exception as exc:
            send_text("Approbation impossible : " + str(exc))


def handle_message(message):
    text = message.get("text") or ""
    print("[bridge] message " + text[:80], flush=True)
    lowered = text.strip().lower()
    if lowered in ("/status", "status", "tu en es où", "tu en es ou", "où en es tu", "ou en es tu", "ça avance", "ca avance"):
        status()
        return
    if lowered in ("/abort", "abort"):
        abort()
        return
    if lowered in ("/sync", "sync"):
        if state["busy"]:
            send_text("Une tâche est déjà en cours. Tape /sync quand elle sera finie.")
            return
        state["busy"] = True
        threading.Thread(target=sync_worker, daemon=True).start()
        return
    link = re.search(r"https://github\.com/[^\s]+", text)
    if link:
        state["mode"] = "chat"
        url = link.group(0).rstrip(".,;:)")
        if state["busy"]:
            send_text("Une tâche est déjà en cours. Je clonerai ce lien après.")
            return
        state["busy"] = True
        threading.Thread(target=clone_worker, args=(url,), daemon=True).start()
        return
    mode = state["mode"]
    if mode == "github":
        state["mode"] = "chat"
        clone_github(text)
    elif mode == "search":
        state["mode"] = "chat"
        show_projects(text)
    elif text in ("/start", "/help", "menu"):
        show_menu()
    elif not text.startswith("/"):
        chat(text)
    else:
        send_text("Commande inconnue. Tape /start pour le menu.")


def main():
    telegram("getUpdates", params={"offset": -1, "limit": 1})
    print(
        "[bridge] memoire session="
        + str(bool(recall_session(REPO_DIR)))
        + " transcript="
        + str(len(load_json(TRANSCRIPT_FILE, []))),
        flush=True,
    )
    send_text("Tech-Prêtre en ligne. Tape /start pour choisir un projet ou donner un lien GitHub.")
    while True:
        try:
            updates = telegram(
                "getUpdates",
                params={"offset": state["offset"], "timeout": 10},
                timeout=20,
            )
            for update in updates.get("result", []):
                state["offset"] = update["update_id"] + 1
                callback = update.get("callback_query")
                if callback:
                    chat_id = str((callback.get("from") or {}).get("id"))
                    if chat_id == ALLOWED:
                        handle_callback(callback.get("data", ""), callback["id"])
                    continue
                message = update.get("message") or {}
                chat_id = str((message.get("chat") or {}).get("id"))
                if chat_id == ALLOWED:
                    handle_message(message)
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            time.sleep(3)
        except Exception as exc:
            try:
                send_text("Erreur interne du pont : " + str(exc))
            except Exception:
                pass
            time.sleep(3)


if __name__ == "__main__":
    main()
