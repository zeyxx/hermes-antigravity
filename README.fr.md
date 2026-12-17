# Plugin Google Antigravity ACP pour Hermes Agent

[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](https://opensource.org/licenses/MIT)
[![Python 3.10+](https://img.shields.io/badge/python-3.10+-blue.svg)](https://www.python.org/downloads/)

[English version](README.md)

Ce plugin expose Google Antigravity via le **CLI officiel Antigravity**
(`agy acp`) comme provider Hermes `antigravity-acp` (alias `agy-acp`). Hermes
dialogue avec le CLI via l'Agent Client Protocol (ACP) à travers la couture
`agent.acp_client` du core. Le plugin ne stocke et ne lit aucun identifiant :
`agy` gère sa propre connexion.

> **v3.0.0 — transport direct supprimé.** L'ancien transport direct OAuth /
> Cloud Code Assist est retiré. Il se présentait comme le client officiel de
> Google et a conduit à des bannissements de comptes. Ce plugin n'implémente
> plus OAuth, stockage de jetons ni client réseau ; il pilote uniquement le
> CLI officiel. Utiliser un agent via `agy` reste soumis aux conditions
> Antigravity de Google — à lire avant usage.

## Prérequis

- Hermes Agent avec `agent.acp_client` (**>= v0.22.6**).
- Le CLI officiel Antigravity (`agy`) installé et connecté sur la machine.
  Lancez `agy` dans un terminal pour vous connecter ; le plugin ne fait jamais
  cette connexion.

## Installation et activation

1. Installez le plugin dans votre profil Hermes (clonez le dépôt dans
   `~/.hermes/plugins/model-providers/antigravity`, ou utilisez votre
   installateur de plugins).
2. Choisissez **Antigravity ACP (official CLI)** dans `hermes model`, ou posez :
   ```yaml
   model:
     provider: antigravity-acp
   ```
3. `hermes auth add antigravity-acp` affiche seulement comment se connecter
   avec `agy` ; aucune ligne du credential pool n'est créée.

### Surcharges d'environnement

- `ANTIGRAVITY_ACP_COMMAND` — binaire du CLI, défaut `agy`.
- `ANTIGRAVITY_ACP_ARGS` — suffixe d'argv, défaut `acp` (séparé par espaces).

Le client ACP du core Hermes résout ces variables ; aucun module du plugin ne
lit `os.environ` directement.

## Frontière de sécurité

- Aucun identifiant n'est stocké, lu ou rafraîchi par ce plugin.
- Aucun client HTTP/TLS direct, flux OAuth, QR de connexion, registre de
  comptes ni écriture dans le pool de jetons n'est embarqué.
- Aucun module du plugin ne lit `os.environ` ; les seuls noms de variables
  hérités conservés sont une liste d'expurgation pour que d'anciens exports
  `ANTIGRAVITY_CLIENT_ID` / `ANTIGRAVITY_CLIENT_SECRET` ne soient pas hérités
  par `agy`.
- Le plugin enregistre seulement le `ProviderProfile` public
  `antigravity-acp` ; il ne modifie pas le core Hermes et ne se présente pas
  comme le client d'un éditeur.

## Ce que ACP apporte — et ce qu'il n'apporte pas

- **Pas de tool calling Hermes ni de prompt système :** `agy` garde la boucle
  d'agent et exécute ses propres outils.
- **Permissions décidées par le CLI :** le core répond `cancelled` aux
  requêtes de permission ACP ; les éditions ou commandes shell peuvent être
  refusées silencieusement ou, hors d'un dépôt git, exécutées sans demande.
- **Catalogue de modèles live, dépendant du CLI :** `session/new` annonce les
  modèles ; aucun catalogue statique de repli.
- **Pas de streaming temps réel :** le client ACP accumule le tour puis
  renvoie les chunks.
- **Un processus par tour :** démarrage et création de session ajoutent de la
  latence.

Mesures : [`docs/measurements/2026-12-16-agy-acp.md`](docs/measurements/2026-12-16-agy-acp.md).

## Développement

La suite n'utilise que la bibliothèque standard (pas de pytest) :

```bash
export PYTHONPATH=".:$HOME/.hermes/hermes-agent"
python3 tools/run_tests.py
python3 tools/check_acp_only.py
uvx ruff@0.17.7 check .
hermes plugins validate --json .
```

`tools/check_acp_only.py` garde la frontière : les modules directs supprimés
doivent rester absents, aucun module racine ne doit lire `os.environ`, et
aucun enregistrement de provider direct ne doit revenir.

`tools/probe_agy_acp.py` produit un rapport ACP lancé par l'opérateur
(`--dry-run` est sûr et ne lance rien).

## Licence

MIT — voir [`LICENSE`](LICENSE).
