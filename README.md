# TECHPRIEST

Greffon OpenCode « drop-in » : un Tech-Prêtre qui développe, débogue et lance les rites du projet hôte, pilotable depuis Telegram via une sandbox Modal à la demande.

Statut : **tests locaux 12/12 OK** (exécutés le 2026-11-24). Les tests e2e réels (Telegram + Modal) restent **ATTENDU** : ils nécessitent tes propres secrets.

## Ce que c'est

Le greffon ajoute un agent principal `techpriest` et un sous-agent `servitor` à n'importe quel projet. Le projet hôte n'est pas restructuré : il reçoit la configuration OpenCode et un contrat `RITES.md` qui déclare ses commandes. Sans `RITES.md`, l'agent lit le code et le README mais refuse de lancer quoi que ce soit.

Le même code fonctionne en local (`cd projet && opencode`) et à distance (`opencode serve` + pont Telegram dans une sandbox Modal). Les actions `git push`, `gh workflow run` et `modal run` passent toujours par approbation.

## Arborescence

```
TECHPRIEST/
├── .opencode/
│   ├── opencode.jsonc
│   └── agents/
│       ├── techpriest.md
│       └── servitor.md
├── ops/
│   ├── techpriest_ops.py
│   ├── image.Dockerfile
│   ├── requirements.txt
│   ├── install.ps1
│   └── install.sh
├── tests/
│   └── test_plugin.py
├── MODELE_RITES.md
├── README.md
└── LICENSE
```

## Écart assumé au CDC

Le CDC affirme qu'un dossier `TECHPRIEST/` copié tel quel à la racine suffit. OpenCode ne découvre que les dossiers `.opencode/` situés entre le répertoire courant et la racine du projet : un `.opencode/` imbriqué dans `TECHPRIEST/` n'est pas vu quand on lance `opencode` depuis la racine hôte.

Le greffon livre donc `ops/install.ps1` et `ops/install.sh` : ils copient `.opencode/` à la racine du projet hôte et `MODELE_RITES.md` vers `RITES.md`. Rien du projet hôte n'est réécrit ; deux entrées sont ajoutées (`.opencode/` et `RITES.md`) au lieu d'une seule. C'est la condition nécessaire pour que l'affirmation (a) du CDC soit réellement vraie.

## Installation locale

Windows (PowerShell) :

```
powershell -ExecutionPolicy Bypass -File TECHPRIEST/ops/install.ps1 -Project <chemin-du-projet>
```

Linux / macOS :

```
bash TECHPRIEST/ops/install.sh <chemin-du-projet>
```

Ajouter `--force` (ou `-Force`) pour écraser des fichiers existants. Sans force, l'installateur affiche `SKIP` et laisse l'existant intact.

Puis remplir `RITES.md` à la racine du projet hôte :

```
Projet : <nom>
Installer :    <ex. pip install -r requirements.txt>
Lancer :       <ex. python main.py>
Tester :       <ex. pytest -q>
Déboguer :     <ex. logs dans logs/ ; mode verbeux : VERBOSE=1>
Jobs distants : <ex. gh workflow run build.yml ; modal run ops::app>
Interdits :    <ex. ne pas toucher à data/raw/>
```

Vérification : `cd <projet> && opencode`. L'agent `techpriest` s'ouvre par défaut avec le modèle `opencode/hy4-flash-free` (gratuit pour une durée limitée, politique de non-conservation des données). Pour changer de modèle, modifier une seule ligne : le champ `model` dans `.opencode/agents/techpriest.md` (et, si désiré, `model` dans `.opencode/opencode.jsonc`).

## Secrets — fichier local gitignoré (système PARI)

Écart au CDC §7 : les secrets ne sont plus des Secrets Modal stockés dans un dashboard, mais un fichier plat `env_techpriest` à la racine du dépôt, copié depuis `env_techpriest.example` et gitignoré. C'est le même mécanisme que `env_pari` dans PERTURABO/PARI.

| Clé | Utilisée par |
| --- | --- |
| `TELEGRAM_BOT_TOKEN`, `TELEGRAM_ALLOWED_USER_ID` | le pont Telegram dans la sandbox |
| `GITHUB_TOKEN` (scope `repo` + `workflow`) | clonage privé et CLI `gh` |
| `MODAL_TOKEN_ID`, `MODAL_TOKEN_SECRET` | la CLI `modal` pour relancer des runs |

`ops/env_loader.py` lit le fichier côté hôte au `modal run` et transmet les valeurs à la sandbox via `modal.Secret.from_dict(...)`. Aucune valeur n'entre dans l'image, dans un Volume ou dans git. Guide pas-à-pas : `GUIDE_SECRETS.md`.

Le dépôt étant public, `env_techpriest` ne doit jamais être commité. Les tests `LocalEnv` et `Doctrine.test_no_literal_secret_values` vérifient la règle à chaque exécution.

## Session distante

```
pip install -r ops/requirements.txt
modal setup
python ops/launcher.py [url-du-projet]
```

`ops/launcher.py` lit `env_techpriest` et lance la session avec `modal run --detach`. Sans argument, il ouvre `https://github.com/gyutedy/TECHPRIEST`. Pour relancer après l'expiration d'1 h ou un arrêt, retiens simplement cette commande depuis le PC.

### Auto-reprise sans PC (Cloudflare + Modal)

Le chien de garde tourne dans un Cloudflare Worker (cron toutes les 5 min) et appelle un endpoint web Modal déployé qui vérifie si `techpriest-ops` a encore un conteneur actif. Sinon, il relance une session détachée. Aucun PC n'est nécessaire après le déploiement.

Déploiement unique depuis le PC :

```
python ops/deploy_watchdog.py
cd cloudflare
wrangler secret put WATCHDOG_URL
wrangler secret put WATCHDOG_TOKEN
wrangler deploy
```

`deploy_watchdog.py` affiche l'URL du endpoint et génère `.watchdog_token` (gitignore) : sa valeur est à coller dans `WATCHDOG_TOKEN`. Le jeton Modal reste dans `env_techpriest`, jamais dans le dépôt. Le Worker redémarre la session en moins de 5 minutes après un arrêt.

### Mise à jour depuis GitHub

Le bot travaille sur un **instantané** cloné au démarrage de la session. Pour qu'il suive tes push :

- **Automatique** : dans le dépôt, Settings → Webhooks → Add webhook. Payload URL `https://techpriest-watchdog.pari-listen.workers.dev/reload`, content type `application/json`, secret `WEBHOOK_SECRET` (dans `cloudflare/secrets.json`, gitignoré), événement *Just the push event*. Le Worker vérifie la signature HMAC puis force l'arrêt de la session ; le watchdog relance un clone propre en moins de 5 min. Cela coupe une tâche en cours.
- **Manuel** : tape `/sync` dans Telegram. Le bot fait `git pull --ff-only` sur le greffon et le projet courant, recopie `.opencode`, et te demande de redémarrer la session pour recharger la config des agents.

Sans ces mécanismes, les changements GitHub ne sont visibles qu'au prochain redémarrage de session (1 h max + 5 min de watchdog).

### Où vivent les RITES

Chaque projet a son `RITES.md` dans son clone (`/work/projects/<repo>/RITES.md`). Pour qu'il survive aux redémarrages, le pont le copie aussi sur le Volume Modal dans `/projects/techpriest/rites/<repo>.md` : au prochain clone du même dépôt, ce fichier est restauré automatiquement. `MODELE_RITES.md` sert de modèle générique, `RITES_PERTURABO.md` de contrat rempli pour PERTURABO. La commande `/sync` sauvegarde aussi le `RITES.md` courant sur le Volume.

La sandbox construit l'image (binaire OpenCode, Node 22, `gh`, CLI `modal`), clone le dépôt, lance `opencode serve --port 4096` (mode V1 : le binaire installé n'expose pas le mode service V2), puis démarre `ops/telegram_bridge.py`. Ce pont maison affiche au `/start` un menu avec trois choix : **Rechercher un projet** (liste et filtre via `GET /project`), **Lien GitHub** (colle une URL, le dépôt est cloné puis ouvert) et **Projet courant**. Ensuite, chaque message est envoyé à l'agent `techpriest` via `POST /session/:id/message` et la réponse revient dans Telegram. Les demandes d'approbation sont présentées par boutons Approuver / Refuser. Aucun port entrant : polling Telegram sortant uniquement. La whitelist Telegram refuse tout utilisateur non autorisé.

`--detach` est indispensable : sans lui, la mort du client local (PC éteint ou réseau coupé) arrête l'app Modal. Avec lui, la sandbox et le bot continuent dans le cloud. Vérifié : après extermination des processus locaux, l'app reste avec 1 conteneur actif et le bot continue de répondre.

Durée : `timeout=3600` s (1 h), `scaledown_window=600` s (10 min d'inactivité ; `idle_timeout` a été remplacé par ce paramètre dans Modal 1.6). Coût déduit : environ 0,19 $/session en configuration minimale, 0,38 $ en configuration confort — dans les 30 $/mois du plan Modal Starter.

## Tests

```
python -m unittest discover -s tests -v
```

Résultat réel de la dernière exécution locale : `Ran 15 tests ... OK`.

| # | Test | État |
| --- | --- | --- |
| T30 | Greffon copié dans un projet vierge | PASSÉ (structure, config JSON valide, agent par défaut) |
| T31 | Permissions | PASSÉ (statique : `ask` sur les trois commandes, `deny` sur `rm -rf`) |
| T32 | Sous-agent Serviteur | PASSÉ (statique : `edit`/`shell`/`subagent` refusés) |
| T33 | Pont sur hôte distant | ATTENDU (nécessite un token Telegram et un serveur réel) |
| T34 | Pont dans une sandbox Modal | ATTENDU (nécessite un compte Modal et le cold-start à mesurer) |
| T35 | Choix du modèle | PASSÉ (modèle unique, remplaçable en une ligne) |
| T36 | Budget session 1 h | PASSÉ (statique : bornes déclarées) ; mesure de consommation ATTENDU |
| T37 | Quota réel du run | ATTENDU (sortie réelle à produire) |
| T38 | Doctrine secrets | PASSÉ (aucune valeur littérale détectée) |
| T39 | Généricité | PASSÉ (copie simulée dans un projet sans rapport, empreintes inchangées) |

## Limites connues

- Le modèle gratuit peut être retiré à tout moment : une ligne à changer, ne pas laisser l'agent muet.
- Le pont Telegram parle au serveur OpenCode V1 (`OPENCODE_SERVER_VERSION=v1`) ; le binaire de l'image n'expose pas le mode service V2.
- Le cold-start Modal cible moins de 3 minutes ; ce seuil reste à mesurer en conditions réelles.
- GitHub Actions (déclencheurs PR/dispatch) reste optionnel et hors de ce greffon.

## Statut au 2026-12-02 (développement en pause)

Code et infrastructure livrés et poussés : commit `8837063`, tests 18/18 OK. Secrets locaux gitignorés, `RITES.md` de PARI commité dans PERTURABO (`bcabd41`), watchdog Modal + Worker Cloudflare (cron `*/5 * * * *`) + webhook GitHub push opérationnels, mémoire sur Volume Modal (session, transcript, RITES par projet).

Point d'arrêt : le pont répond, mais le modèle gratuit `opencode/hy4-flash-free` provoque parfois des `timed out` après 10 min sur des questions simples. Prochain geste : basculer sur `deepseek-v4.1-flash-free` ou réduire le transcript injecté de 20 à 5 échanges. Le projet n'est donc **pas clos** ; le détail est dans `MONDES_FORGES/PARI/CONTINUATION.md` de PERTURABO.

## Licence

MIT — voir `LICENSE`.
