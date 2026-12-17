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
- `ANTIGRAVITY_ACP_MODE` — mode de session ACP : `default`, `accept-edits`, `auto` ou `plan` (défaut : mode de l'agent).
- `ANTIGRAVITY_ACP_PERMISSION` — optionnel ; seul `allow-once` répond aux demandes de permission ACP natives en sélectionnant l'option `allow_once` proposée (`allow_always` n'est jamais sélectionné ; défaut : annulation).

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

Mesuré sur Hermes `v1.0.5+2.gb63cfb5` (core `111c23a3`) + `agy` 1.5.32.
Voir [`docs/measurements/2026-12-17-hermes-acp-relay.md`](docs/measurements/2026-12-17-hermes-acp-relay.md)
pour les runs de bout en bout et [`docs/measurements/2026-12-16-agy-acp.md`](docs/measurements/2026-12-16-agy-acp.md)
pour la sonde ACP brute.

- **Les outils Hermes passent par un pont texte :** le core sérialise la
  conversation et les schémas d'outils Hermes dans le prompt
  (`agent/acp_openai_bridge.py`) et reconvertit les blocs `<tool_call>` en
  `tool_calls` OpenAI. Les tours live ont utilisé `write_file` et `terminal`
  de Hermes via le provider ACP, fichiers vérifiés sur disque. `agy` garde sa
  propre boucle et ses outils natifs ; quand l'outil Hermes correspondant
  n'est pas exposé, il peut agir avec ses outils natifs.
- **Les outils natifs peuvent encore buter sur les permissions :** `agy` peut
  émettre `session/request_permission` pour ses propres actions `edit`/shell
  gatées, et le core répond actuellement `cancelled` sans condition
  (`agent/acp_client.py:566`), sans aucune demande à l'opérateur. Le chemin
  normal avec outils Hermes ne l'a pas déclenché ; une action native gatée
  échouerait silencieusement. Le contexte compte : certaines actions natives
  s'exécutent sans demander.
- **Catalogue de modèles live, dépendant du CLI :** `session/new` annonce les
  modèles ; aucun catalogue statique de repli.
- **Pas de streaming temps réel :** le client ACP accumule le tour puis
  renvoie les chunks ; les métadonnées `usage_update`/`tool_call_update` ne
  remontent pas et l'usage de tokens rapporté est zéro.
- **Un processus par tour, prompt lourd :** mesuré **21,9 s** pour une réponse
  texte simple et **38–41 s** pour les tours édition/shell avec tous les
  schémas d'outils Hermes sérialisés (TTFT médian de la sonde ACP brute :
  ~2,6 s).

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
