# Plugin Google Antigravity ACP pour Hermes Agent

[![Release](https://img.shields.io/github/v/release/zeyxx/hermes-antigravity?sort=semver)](https://github.com/zeyxx/hermes-antigravity/releases)
[![PyPI](https://img.shields.io/pypi/v/hermes-antigravity)](https://pypi.org/project/hermes-antigravity/)
[![CI](https://github.com/zeyxx/hermes-antigravity/actions/workflows/ci.yml/badge.svg)](https://github.com/zeyxx/hermes-antigravity/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](https://opensource.org/licenses/MIT)
[![Python 3.10+](https://img.shields.io/badge/python-3.10+-blue.svg)](https://www.python.org/downloads/)

[English version](README.md) · [Documentation](docs/index.md)

Ce plugin expose Google Antigravity via le **CLI officiel Antigravity**
(`agy acp`) comme provider Hermes `antigravity-acp` (alias `agy-acp`). Hermes
dialogue avec le CLI via l'Agent Client Protocol (ACP) à travers la couture
`agent.acp_client` du core. Le plugin ne stocke et ne lit aucun identifiant :
`agy` gère sa propre connexion.

> **Version de la ligne fork `fork-v3.1.0` (ACP uniquement).** Cette variante
> `fork/talaria` est appairée avec `zeyxx/hermes-agent:talaria/dev` @
> `3a6e1568faf` (upstream `main` `b15b1618534` + six commits ACP) et ajoute le
> mode de session, les permissions natives `allow-once` optionnelles,
> `thought_level`, le rendu des événements internes/usage et le streaming
> direct. Ces fonctions exigent le cœur fork appairé ; sur un cœur upstream
> vanilla, quatre tests fork-only échouent par conception (voir
> [`FORK.md`](FORK.md)). La ligne alignée upstream reste `main` `v3.0.2`. La
> v3.0.0 a retiré l'ancien transport direct OAuth / Cloud Code Assist : il se
> présentait comme le client officiel de Google et a conduit à des
> bannissements de comptes. Ce plugin n'implémente plus OAuth, stockage de
> jetons ni client réseau ; il pilote uniquement le CLI officiel. Utiliser un
> agent via `agy` reste soumis aux conditions Antigravity de Google — à lire
> avant usage.

## Documentation

Commencer par l'[index de documentation](docs/index.md) : [architecture](docs/architecture.md),
[compatibilité](docs/compatibility.md), [migration v2 → v3](docs/migration-v2-to-v3.md),
[dépannage](docs/troubleshooting.md), [journal des changements](CHANGELOG.md), et
[mesures live](docs/measurements/2026-12-18-hermes-acp-relay-v3.0.1.md).

## Prérequis

- Hermes Agent avec `agent.acp_client` (**>= v0.22.6** ; mesures live sur la
  stable v1.0.6).
- Le CLI officiel Antigravity (`agy`) installé et connecté sur la machine.
  Lancez `agy` dans un terminal pour vous connecter ; le plugin ne fait jamais
  cette connexion.
- Python >= 3.10 pour le packaging/les tests du plugin. Aucune dépendance
  Python tierce au runtime.

## Installation et activation

1. Installez le plugin dans votre profil Hermes (clonez le tag `fork-v3.1.0` dans
   `~/.hermes/plugins/model-providers/antigravity`, ou utilisez votre
   installateur de plugins). Les artefacts de paquet sont aussi publiés sur
   PyPI sous `hermes-antigravity` ; le clone de répertoire reste l'installation
   standard du plugin.
   ```bash
   git clone --branch fork-v3.1.0 --depth 1 \
     https://github.com/zeyxx/hermes-antigravity.git \
     ~/.hermes/plugins/model-providers/antigravity
   ```
2. Choisissez **Antigravity ACP (official CLI)** dans `hermes model`, ou posez :
   ```yaml
   model:
     provider: antigravity-acp
     default: gemini-4-hydrogen
   ```
3. `hermes auth add antigravity-acp` affiche seulement comment se connecter
   avec `agy` ; aucune ligne du credential pool n'est créée.
4. Redémarrez le gateway depuis un shell normal ou le gestionnaire de service,
   puis vérifiez que `hermes plugins list --plain` montre une seule ligne
   antigravity en v3.1.0 et qu'un tour de chat réel aboutit.

### Surcharges d'environnement

- `ANTIGRAVITY_ACP_COMMAND` — binaire du CLI, défaut `agy`.
- `ANTIGRAVITY_ACP_ARGS` — suffixe d'argv, défaut `acp` (séparé par espaces).
- `ANTIGRAVITY_ACP_MODE` — mode de session ACP : `default`, `accept-edits`, `auto` ou `plan` (défaut : mode de l'agent).
- `ANTIGRAVITY_ACP_THOUGHT_LEVEL` — valeur ACP `thought_level` quand l'agent la propose : `low`, `medium`, `high` ou `xhigh` (défaut : valeur de l'agent).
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

La passerelle déclare explicitement ses fonctions dans
[`capabilities.json`](capabilities.json) — à afficher avec
`python3 tools/capabilities.py`. Résumé :

- **Pris en charge :** catalogue et sélection de modèles en direct, remontée
  d'usage, réutilisation des sessions inactives, streaming sur appel direct,
  pont d'outils Hermes (blocs `<tool_call>` JSON), pont fs lecture/écriture et
  rendu des événements de délégation asynchrone (les résultats des sous-agents
  Hermes arrivent au modèle ACP comme événements internes avec un état
  autoritatif).
- **Conditionnel :** `ANTIGRAVITY_ACP_MODE` et
  `ANTIGRAVITY_ACP_THOUGHT_LEVEL` ne s'appliquent que si la session les annonce ;
  les demandes de permission natives d'`agy` ne passent qu'avec
  `ANTIGRAVITY_ACP_PERMISSION=allow-once` et une option `allow_once` proposée
  (défaut : annulé, `allow_always` jamais sélectionné).
- **Non fourni :** les tours d'agent Hermes gardent les fournisseurs `acp://` en
  non-streaming (politique du cœur ; un appel direct `stream=True` diffuse bien) ;
  l'entrée image, `session/load`/`session/resume`, `session/cancel`, la capacité
  terminal ACP et les slash commands ne sont pas pris en charge.

Voir [Compatibilité](docs/compatibility.md) pour la matrice complète et
[Dépannage](docs/troubleshooting.md) pour le diagnostic.

## Développement

La suite n'utilise que la bibliothèque standard (pas de pytest) :

```bash
export PYTHONPATH=".:$HOME/.hermes/hermes-agent"
python3 tools/run_tests.py
python3 tools/check_acp_only.py
python3 tools/check_release_version.py v3.0.2
uvx ruff@0.17.7 check .
hermes plugins validate --json .
```

`tools/check_acp_only.py` garde la frontière : les modules directs supprimés
doivent rester absents, aucun module racine ne doit lire `os.environ`, et
aucun enregistrement de provider direct ne doit revenir.

`tools/probe_agy_acp.py` produit un rapport ACP lancé par l'opérateur
(`--dry-run` est sûr et ne lance rien). Les contributions suivent
[CONTRIBUTING.md](CONTRIBUTING.md).

## Licence

MIT — voir [`LICENSE`](LICENSE). La provenance et les attributions tierces sont
consignées dans [`NOTICE`](NOTICE).
