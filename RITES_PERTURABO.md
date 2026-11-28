# RITES — contrat de lancement

Projet : PERTURABO / MONDE PARI
Installer : aucun (Python stdlib, Node uniquement pour le Worker)
Lancer : python MONDES_FORGES/PARI/ORCHESTRATOR/CODEBASE/orchestrator.py --mode workflow --cmd "/start"
Tester : python MONDES_FORGES/PARI/tests/test_write_env_pari.py
Déboguer : MONDES_FORGES/PARI/ORCHESTRATOR/CODEBASE/workflow.py ; état dans MONDES_FORGES/PARI/SHARED/STATE/campagne.json
Jobs distants : gh workflow run pari_listen.yml ; gh workflow run pari_daily.yml
Interdits : jamais de pari automatique ni de ticket sans validation du Warsmith ; pas de scrape Winner ; pas de Dixon-Coles ; pas de wrangler manuel ; pas de secret dans un fichier versionné.
