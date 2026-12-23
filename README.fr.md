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

> **v3.0.2 — version courante (ACP uniquement).** La v3.0.0 a retiré l'ancien
> transport direct OAuth / Cloud Code Assist : il se présentait comme le client
> officiel de Google et a conduit à des bannissements de comptes. Ce plugin
> n'implémente plus OAuth, stockage de jetons ni client réseau ; il pilote
> uniquement le CLI officiel. La v3.0.1 corrige la découverte en double du
> plugin sur une installation par répertoire. La v3.0.2 expose les modèles ACP
> live à `/model` et au sélecteur Desktop. Utiliser un agent via `agy`
> reste soumis aux conditions Antigravity de Google — à lire avant usage.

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

1. Installez le plugin dans votre profil Hermes (clonez le tag `v3.0.2` dans
   `~/.hermes/plugins/model-providers/antigravity`, ou utilisez votre
   installateur de plugins). Les artefacts de paquet sont aussi publiés sur
   PyPI sous `hermes-antigravity` ; le clone de répertoire reste l'installation
   standard du plugin.
   ```bash
   git clone --branch v3.0.2 --depth 1 \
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
   antigravity en v3.0.2 et qu'un tour de chat réel aboutit.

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

Mesures live du relais du **2026-12-18** (plugin v3.0.1, Hermes v1.0.6,
`agy` 1.6.0) : tours texte à chaud **17,2 s** (Hydrogen) et **24,7 s**
(Neon) ; le premier tour texte Hydrogen a pris **52,0 s** avec le démarrage à
froid. Les tours édition/shell avec outils par défaut (échantillons uniques)
allaient de **44,5 s** à **160,3 s**, avec une variance fournisseur notable ;
les runs restreints `-t web` n'ont pas répondu, ont expiré ou ont refusé. Ce
sont des observations, pas un SLA. Commandes et détails :
[`docs/measurements/2026-12-18-hermes-acp-relay-v3.0.1.md`](docs/measurements/2026-12-18-hermes-acp-relay-v3.0.1.md) ;
base précédente : [`2026-12-17`](docs/measurements/2026-12-17-hermes-acp-relay.md).

- **Les outils Hermes passent par un pont texte :** le core sérialise la
  conversation et les schémas d'outils Hermes dans le prompt
  (`agent/acp_openai_bridge.py`) et reconvertit les blocs `<tool_call>` en
  `tool_calls` OpenAI. Les tours live ont utilisé `write_file` et `terminal`
  de Hermes via le provider ACP, fichiers vérifiés sur disque. `agy` garde sa
  propre boucle et ses outils natifs ; quand l'outil Hermes correspondant n'est
  pas exposé, il peut essayer ses outils natifs.
- **Rendu du prompt côté plugin (v3.0.2+ local) :** le plugin remplace le texte du
  prompt ACP pour conserver nom/arguments des `tool_calls` assistant, étiqueter
  comme non humains les évènements internes Hermes (`[ASYNC DELEGATION ...]`,
  notices de compaction) et ajouter un bloc d'état autoritaire quand une
  délégation d'arrière-plan est finie. Corrige la boucle mesurée où le modèle
  ACP répétait que les sous-agents tournaient alors que le lot complet était
  déjà livré. Le relais du cœur reste inchangé.
- **Les outils natifs peuvent encore buter sur les permissions :** `agy` peut
  émettre `session/request_permission` pour ses propres actions `edit`/shell
  gatées, et le core Hermes v1.0.6 répond actuellement `cancelled` sans
  condition (`agent/acp_client.py:566`), sans demande à l'opérateur. Le chemin
  ponté a fonctionné lors des derniers runs ; une action native gatée
  échouerait silencieusement. Ne comptez pas sur `-t web` comme repli d'écriture
  native.
- **Catalogue de modèles live, dépendant du CLI :** `session/new` annonce les
  modèles ; aucun catalogue statique de repli. Passez des ids de base comme
  `gemini-4-hydrogen` / `gemini-4-neon` ; les ids combinés comme
  `gemini-4-neon-high` sont signalés comme non proposés et retombent sur le
  défaut.
- **Pas de streaming temps réel :** le client ACP accumule le tour puis renvoie
  les chunks ; les métadonnées `usage_update`/`tool_call_update` ne remontent
  pas et l'usage de tokens rapporté est zéro.
- **Un processus par tour, prompt lourd :** chaque tour lance `agy acp` et paie
  un gros prompt de schémas d'outils sérialisé ; le démarrage à froid est plus
  lent que les tours à chaud.

Voir [Compatibilité](docs/compatibility.md) pour les limites complètes et les
liens des issues amont, et [Dépannage](docs/troubleshooting.md) pour le
diagnostic.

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
