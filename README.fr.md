# Plugin Google Antigravity ACP pour Hermes Agent

[![Release](https://img.shields.io/github/v/release/zeyxx/hermes-antigravity?sort=semver)](https://github.com/zeyxx/hermes-antigravity/releases)
[![PyPI](https://img.shields.io/pypi/v/hermes-antigravity)](https://pypi.org/project/hermes-antigravity/)
[![CI](https://github.com/zeyxx/hermes-antigravity/actions/workflows/ci.yml/badge.svg)](https://github.com/zeyxx/hermes-antigravity/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](https://opensource.org/licenses/MIT)
[![Python 3.10+](https://img.shields.io/badge/python-3.10+-blue.svg)](https://www.python.org/downloads/)

[English version](README.md) · [Documentation](docs/index.md)

Ce plugin expose Google Antigravity via le **CLI officiel Antigravity**
(`agy acp`) comme provider Hermes `antigravity-acp` (alias `agy-acp`). Hermes
dialogue avec le CLI via l'Agent Client Protocol (ACP) à travers le client ACP
intégré du SDK Python public de Hermes (`hermes_sdk`). Le plugin ne stocke et
ne lit aucun identifiant : `agy` gère sa propre connexion.

> **Ligne fork (`fork/talaria`, manifeste `3.3.0` — migration SDK + pont MCP + switch à chaud `/acp` + trousseau de session `oo7`).** Cette
> variante s'appaire à `zeyxx/hermes-agent:talaria/dev` @ `30df7891e3`
> (amont `v1.1.0` + six commits ACP fork + pont MCP core + surcharge runtime `/acp` + isolation D-Bus/erreurs de configuration). Elle conserve les
> hooks fork : `ANTIGRAVITY_ACP_MODE`, `ANTIGRAVITY_ACP_THOUGHT_LEVEL`,
> `ANTIGRAVITY_ACP_PERMISSION`, le rendu d'événements du prompt et le pont
> Parked-MCP quand le core l'expose. Le dernier tag, `fork-v3.3.0`, précède la PR #114 ; la ligne alignée amont reste `main`. La v3.0.0 a retiré l'ancien
> transport direct OAuth / Cloud Code Assist : il se présentait comme le client
> officiel de Google et a conduit à des bannissements de comptes. Utiliser un
> agent via `agy` reste soumis aux conditions Antigravity de Google.

## Documentation

Commencer par l'[index de documentation](docs/index.md) : [architecture](docs/architecture.md),
[compatibilité](docs/compatibility.md), [migration v2 → v3](docs/migration-v2-to-v3.md),
[dépannage](docs/troubleshooting.md), [journal des changements](CHANGELOG.md),
[`FORK.md`](FORK.md), et [mesures live](docs/measurements/2026-12-18-hermes-acp-relay-v3.0.1.md).

## Prérequis

- Hermes Agent `>= 1.1.0`, la première release stable livrant le SDK Python
  public `hermes_sdk` (vérifié contre la v1.1.0). La ligne fork s'appaire à
  `talaria/dev` @ `30df7891e3` pour les hooks fork, le pont MCP, le switch à
  chaud `/acp` et la propagation isolée de `DBUS_SESSION_BUS_ADDRESS`.
- Le CLI officiel Antigravity (`agy`) installé et connecté sur la machine.
  Lancez `agy` dans un terminal pour vous connecter ; le plugin ne fait jamais
  cette connexion.
- Python >= 3.10 pour le packaging/les tests du plugin. Aucune dépendance
  Python tierce au runtime.

## Installation et activation

1. Installez le plugin dans votre profil Hermes. En attendant le prochain tag
   fork, clonez la branche `fork/talaria` dans
   `~/.hermes/plugins/model-providers/antigravity`, ou utilisez votre
   installateur de plugins :
   ```bash
   git clone --branch fork/talaria --depth 1 \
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
   antigravity et qu'un tour de chat réel aboutit. Sur une installation station
   dérivée, `python3 tools/update_station.py` (aperçu avec `--dry-run`) met à
   jour le cœur appairé et le plugin épinglé sous le verrou `.hermes-update-in-progress`.

### Surcharges d'environnement

- `ANTIGRAVITY_ACP_COMMAND` — binaire du CLI, défaut `agy`.
- `ANTIGRAVITY_ACP_ARGS` — suffixe d'argv, défaut `acp` (séparé par espaces).
- `ANTIGRAVITY_ACP_MODE` — mode de session ACP quand la session l'annonce :
  `default`, `accept-edits`, `auto` ou `plan` (défaut : celui de l'agent).
- `ANTIGRAVITY_ACP_THOUGHT_LEVEL` — valeur `thought_level` ACP quand la session
  l'annonce : `low`, `medium`, `high` ou `xhigh` (défaut : celui de l'agent).
- `ANTIGRAVITY_ACP_PERMISSION` — permissions natives opt-in : seul
  `allow-once` sélectionne une option `allow_once` proposée hors pont MCP
  (`allow_always` n'est jamais sélectionné ; défaut : annulation ; les sessions
  pont ne répondent qu'aux appels MCP Hermes vérifiés).

L'hôte Hermes résout command/args via le lecteur limité au profil du SDK
(déclarés dans `optional_env`) ; les hooks de session fork sont lus par le
client ACP du core appairé. Aucun module du plugin ne lit `os.environ`
directement.

Quand `DBUS_SESSION_BUS_ADDRESS` est défini pour le profil Hermes,
le SDK le transmet au sous-processus ACP d’Antigravity pour que `agy` accède
au trousseau de session. Cela ne démarre ni ne déverrouille le trousseau et
ne modifie pas les règles d’environnement des autres fournisseurs ; leurs
propres règles peuvent néanmoins transmettre une adresse de bus. Un trousseau
accessible et déverrouillé peut exposer des identifiants à `agy`.

Définissez une adresse valide et non vide pour le profil utilisé, ou laissez-la
absente. Certains cœurs transmettent une valeur vide ; son effet sur `agy` n'a pas
été vérifié. En mode multiprofil, le profil utilisé doit fournir sa propre
adresse de bus. Hors mode multiprofil, le SDK peut utiliser l'environnement du
processus. Le plugin ne déduit pas d'adresse de `XDG_RUNTIME_DIR`. L'accès au
bus de session peut aussi exposer à `agy` les autres services de ce bus.

### Switch à chaud (sans redémarrage)

Avec le core appairé, changez les réglages ACP pour le tour suivant depuis le
CLI ou un chat gateway, sans éditer l'environnement du gateway ni le
redémarrer :

```text
/acp status
/acp mode plan
/acp thought xhigh
/acp reset mode
```

Les surcharges sont limitées au profil, gagnent sur `ANTIGRAVITY_ACP_MODE` /
`ANTIGRAVITY_ACP_THOUGHT_LEVEL`, et `reset` retombe sur l'environnement ou le
défaut de l'agent. Seules les valeurs annoncées par la session ACP sont
appliquées. Sur un core plus ancien la commande est absente et les variables
d'environnement restent le seul réglage.

### Quotas de compte

Distinctement de la remontée d'usage en jetons par complétion
(`usage_reporting`), ce plugin expose les fenêtres de quota du compte dans
`/status` et sous forme de puces de quota bas à la demande
(`fetch_mode="on_demand"`, `display_mode="low_only"`, `show_in_status=True`).

- Requiert le CLI officiel `agy` installé, connecté et compatible avec
  `agy usage --json`.
- S'exécute avec l'environnement enfant ACP filtré du profil (délai de `20 s`,
  aucun appel OAuth direct) et n'affiche jamais la sortie brute du CLI en cas
  d'erreur.
- Si le CLI est absent, ne supporte pas `agy usage --json`, n'est pas connecté
  ou n'atteint pas son magasin de jetons dans cet environnement, les quotas de
  compte affichent un motif d'indisponibilité sans affecter l'usage par
  complétion.

## Frontière de sécurité

- Aucun identifiant n'est stocké, lu ou rafraîchi par ce plugin.
- Aucun client HTTP/TLS direct, flux OAuth, QR de connexion, registre de
  comptes ni écriture dans le pool de jetons n'est embarqué.
- Aucun module du plugin ne lit `os.environ` ; les seuls noms de variables
  hérités conservés sont les `secret_env_vars` du profil, utilisées par la
  politique d'environnement enfant du SDK pour que d'anciens exports
  `ANTIGRAVITY_CLIENT_ID` / `ANTIGRAVITY_CLIENT_SECRET` ne soient pas hérités
  par `agy`.
- Le plugin publie seulement le `ProviderProfile` public `antigravity-acp` via
  `hermes_sdk` ; il ne modifie pas le core Hermes et ne se présente pas comme
  le client d'un éditeur.

## Ce que ACP apporte — et ce qu'il n'apporte pas

Le pont déclare explicitement son périmètre dans
[`capabilities.json`](capabilities.json) — l'afficher avec
`python3 tools/capabilities.py`. Résumé pour cette ligne fork :

- **Pont d'outils Hermes :** quand le core appairé expose
  `AcpOptions.mcp_bridge`, les outils Hermes passent par le pont MCP loopback
  et le core dépose un agent personnalisé verrouillé `hermes-bridge`
  (`tools: []`, `inheritMcp: false`) sélectionné via `--agent`. Sur un core
  sans pont, les schémas d'outils dans le prompt et le parsing
  `<tool_call>{...}</tool_call>` restent le repli.
- **Supporté :** catalogue et sélection de modèles live, remontée d'usage,
  réutilisation de sessions inactives, streaming direct, pont d'outils
  Parked-MCP, et rendu des événements de délégation asynchrone (les résultats
  de sous-agents arrivent comme événements internes avec un bloc d'état
  autoritatif).
- **Conditionnel :** `ANTIGRAVITY_ACP_MODE` et
  `ANTIGRAVITY_ACP_THOUGHT_LEVEL` ne s'appliquent que si la session les
  annonce. L'image en entrée n'est transmise que par le pont MCP du cœur
  appairé, si la session annonce `promptCapabilities.image` et qu'un modèle
  apte est sélectionné ; le chemin sans pont ne transmet que du texte. Les
  images de l’outil `vision_analyze` sont traitées par la vision auxiliaire
  d’Hermes ; le module n’active pas les résultats d’image natifs du pont MCP.
  Le cœur appairé limite aussi les requêtes ACP à 150 000 octets UTF-8 avant
  de les transmettre à `agy`. Les demandes de permission natives `agy` sont
  annulées dans les sessions avec pont ;
  hors pont, `ANTIGRAVITY_ACP_PERMISSION=allow-once` sélectionne une option
  `allow_once` proposée uniquement (`allow_always` jamais sélectionné).
- **Non fourni :** les tours d'agent Hermes gardent les providers `acp://` non
  streamés (les appels directs `stream=True` streament) ; `session/load` /
  `session/resume`, `session/cancel`, la capacité terminal ACP et les slash
  commands ne sont pas pris en charge.

Voir [Compatibilité](docs/compatibility.md) pour la matrice complète et
[Dépannage](docs/troubleshooting.md) pour le diagnostic.

## Développement

La suite n'utilise que la bibliothèque standard (pas de pytest) :

```bash
export PYTHONPATH=".:$HOME/.hermes/hermes-agent"
python3 tools/run_tests.py
python3 tools/check_acp_only.py
uvx ruff@0.17.7 check .
hermes plugins validate --json --require-sdk .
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
