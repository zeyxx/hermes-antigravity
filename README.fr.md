# Plugin Google Antigravity pour Hermes Agent


[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](https://opensource.org/licenses/MIT)
[![Python 3.10+](https://img.shields.io/badge/python-3.10+-blue.svg)](https://www.python.org/downloads/)
[![PRs Welcome](https://img.shields.io/badge/PRs-welcome-brightgreen.svg)](CONTRIBUTING.md)

[🇬🇧 English Version](README.md) | [🇫🇷 Version Française](README.fr.md)

## ⚠️ Avertissement — à lire avant toute connexion

Ce plugin utilise l'authentification OAuth Antigravity dans un logiciel tiers.
**Cela viole les [conditions d'utilisation Antigravity de Google, section 6](https://antigravity.google/terms).**
Google indique que cela peut entraîner la **suspension ou la suppression des
comptes Antigravity et/ou Gemini CLI**. Le mainteneur a subi un bannissement.
Les comptes d'entreprise peuvent dépendre d'autres accords : consultez votre administrateur.

Pour les agents tiers, Google recommande une [clé API Google AI Studio ou Gemini
Enterprise](https://antigravity.google/docs/faq#why-cant-i-use-third-party-software-such-as-claude-code-openclaw-or-opencode-with-my-antigravity-login).
Ces services sont distincts et peuvent avoir leurs propres tarifs et conditions.

---

Ce plugin intègre l'infrastructure d'inférence **Google Antigravity / Cloud Code Assist** dans **Hermes Agent** (`nousresearch/hermes-agent`). Il permet d'utiliser les modèles de pointe Gemini et Claude avec un support complet du streaming, du tool calling (function calling) et des tokens de réflexion (thinking/reasoning).

Le plugin utilise OAuth Antigravity pour accéder aux modèles d'abonnement en dehors du client officiel de Google. Cet accès viole les conditions décrites ci-dessus ; ce n'est pas une alternative prise en charge à une clé API.
**Provenance :** ce plugin est né comme une adaptation Python de [`pi-antigravity`](https://github.com/Rahularya01/pi-antigravity) par Rahul Arya ([@Rahularya01](https://github.com/Rahularya01)), ré-architecturée en `ProviderProfile` natif Hermes. Il est aujourd'hui maintenu de façon indépendante : son comportement wire est validé directement contre le CLI officiel Antigravity (empreinte mesurée) et le relay Cloud Code Assist live (découverte live des modèles, quotas, tags de retrait) — et non en suivant les avancées de pi-antigravity. pi-antigravity reste crédité ci-dessous comme le projet pionnier du reverse-engineering. Chaque constante wire est suivie dans [`UPSTREAM_DRIFT.md`](UPSTREAM_DRIFT.md), afin qu'une divergence avec la référence mesurée reste visible au lieu d'être silencieuse. Voir [Remerciements & Provenance](#-remerciements--provenance-open-source).


## 🧪 Provider ACP (`antigravity-acp`, optionnel)

Le CLI officiel Antigravity embarque un serveur ACP (`agy acp`). Quand le cœur Hermes fournit
`agent.acp_client` (Hermes ≥ v0.22.6), ce plugin enregistre un second provider, **optionnel**,
`antigravity-acp` (alias `agy-acp`), à côté du défaut OAuth direct. La décision est dans
[`docs/decisions/2026-12-16-acp-vs-direct-oauth.md`](docs/decisions/2026-12-16-acp-vs-direct-oauth.md)
et les runs bruts dans [`docs/measurements/2026-12-16-agy-acp.md`](docs/measurements/2026-12-16-agy-acp.md).

### L'activer

1. Installez le CLI officiel Antigravity et connectez-vous avec lui (lancez `agy` dans un
   terminal). Le provider ne vous connecte jamais et ne stocke aucun identifiant :
   `hermes auth add antigravity-acp` renvoie seulement vers `agy`.
2. Choisissez « Antigravity ACP (official CLI) » dans `hermes model`, ou posez
   `model.provider: antigravity-acp`.
3. Surcharges optionnelles : `ANTIGRAVITY_ACP_COMMAND` (binaire, défaut `agy`) et
   `ANTIGRAVITY_ACP_ARGS` (queue d'argv, défaut `acp`).

### Ce que vous perdez (mesuré sur `agy` 1.5.30 → 1.5.32)

- **Pas de tool calling Hermes.** `agy` garde la boucle d'agent et exécute ses propres outils ;
  la surface d'outils et le prompt système Hermes ne s'appliquent pas.
- **Les permissions ne vous sont pas montrées — et le gating dépend du contexte.** Dans un
  cwd git, un `edit` et une commande shell non-lecture (`printf hi > exec-test.txt`)
  déclenchent chacun `session/request_permission`, auquel le client ACP de Hermes répond
  `cancelled` sans condition — ils échouent en silence. Dans un cwd `/tmp` simple, un `edit`
  s'est exécuté sans aucune demande ; un `ls -la` en lecture seule s'exécute partout sans
  demander. Une réponse client `allow` débloque une édition gardée (mesuré 2026-12-17), mais
  le core Hermes n'a aucune surface pour vous la demander.
- **Un catalogue différent, dépendant de la version.** Le picker interroge `session/new` en
  direct et ne garde aucun repli ; le catalogue est passé de 4 ids (1.5.30) à 20 (1.5.32) et
  n'est pas celui du relay ci-dessus.
- **Pas de streaming temps réel.** Le client ACP de Hermes collecte tout le tour, puis renvoie
  les chunks.
- **Un processus par tour** : mesuré `session/new` ≈ 1,0–1,6 s et init ≈ 0,11–0,15 s
  (échantillons uniques).
- **Conditions différentes du chemin que ce README dénonce :** ACP pilote le CLI officiel sous
  votre propre connexion `agy`. Ce n'est pas une autorisation générale ; lisez les conditions
  Antigravity.

Les mesures viennent de `tools/probe_agy_acp.py` — un rapport JSON par run ; `--dry-run`
affiche l'argv (expurgé) et ne lance rien. En live, il lance le `agy` connecté et envoie un
prompt : geste opérateur, pas un test. `--permission-answer allow` sélectionne la première
option allow proposée par le CLI au lieu du `cancelled` par défaut (comportement actuel du core Hermes).

## 🏗️ Architecture

```text
┌─────────────────────────────────────────────────────────────┐
│                 Hermes Agent (AIAgent Loop)                 │
└──────────────────────────────┬──────────────────────────────┘
                               │ client.chat.completions.create()
                               ▼
┌─────────────────────────────────────────────────────────────┐
│           Hermes Antigravity Plugin (ProviderProfile)        │
│                                                             │
│  ┌──────────────────────┐        ┌───────────────────────┐  │
│  │       auth.py        │        │     translator.py     │  │
│  │  - OAuth 2.0 PKCE    │        │  - OpenAI <-> Google  │  │
│  │  - Token Auto-refresh│        │  - SSE Chunk Parser   │  │
│  │  - loadCodeAssist    │        │  - Thinking & Tools   │  │
│  └──────────┬───────────┘        └───────────▲───────────┘  │
│             │ Bearer Token                   │ SSE Stream   │
│             ▼                                │              │
│  ┌───────────────────────────────────────────┴───────────┐  │
│  │                  client.py (Transport)                │  │
│  │  POST /v1internal:streamGenerateContent?alt=sse       │  │
│  │  Failover: daily-cloudcode-pa -> cloudcode-pa         │  │
│  └───────────────────────────┬───────────────────────────┘  │
└──────────────────────────────┼──────────────────────────────┘
                               │ HTTPS (User-Agent: antigravity/cli)
                               ▼
┌─────────────────────────────────────────────────────────────┐
│           Google Cloud Code Assist / Antigravity API        │
│    (Gemini 3.8 Flash, Gemini 3.7, Claude Sonnet/Opus)       │
└─────────────────────────────────────────────────────────────┘
```
---

## 🚀 Fonctionnalités

- **Découverte de modèles en direct (pas de catalogue en dur)** :
  - le sélecteur interroge `fetchAvailableModels` en direct ; les ids servis suivent le palier du compte et le dernier relevé mesuré (avec les ids retirés) vit dans [`UPSTREAM_DRIFT.md`](UPSTREAM_DRIFT.md) — une liste statique ici se périmerait ;
  - un id retiré peut répondre 403 avec une page HTML plutôt qu'en JSON — suivi dans #67.
- **Routage de modèles** : les IDs publics sont convertis vers les IDs runtime suffixés sur lesquels Google impute le quota. Envoyer un ID public nu retourne 429 même avec du quota restant — le client route automatiquement, selon l'effort de réflexion.
- **Prompt système en premier tour (#62)** : le prompt Hermes part comme premier tour `user` suivi d'un séparateur `model: "Understood."` au lieu de `systemInstruction`, car le relais répond `429 RESOURCE_EXHAUSTED` au prompt placé dans `systemInstruction` alors que le quota est intact. Le texte est inchangé. Limite connue : un cinquième appel dans un long tour peut encore 429 (non isolé).
- **Enveloppe de session** : IDs de conversation/trajectoire stables plus labels de requête à chaque appel, pour une attribution multi-tours correcte.
- **Plafonds de sortie par modèle** : `max_tokens` est borné au plafond de chaque famille (Claude 64000, gpt-oss 32768) au lieu d'échouer en HTTP 400.
- **Assainissement strict des schémas** : les schémas d'outils sont purgés des mots-clés que Claude rejette (`anyOf`, `oneOf`, `allOf`, …) avant déclaration.
- **Streaming natif & Thinking** : support du flux Server-Sent Events (SSE) avec affichage en direct des réflexions (`reasoning_content`) dans la TUI et la Gateway Hermes.
- **Tool Calling bidirectionnel** : conversion transparente des déclarations d'outils et des appels de fonction.
- **Authentification Hybride** :
  - Onboarding de compte via la surface d'authentification Hermes (`hermes auth add antigravity` et `hermes auth remove antigravity`).
  - Flux interactif Google OAuth 2.0 PKCE avec serveur de callback local (`http://localhost:51121/oauth-callback`) ou saisie manuelle en mode headless ; exige votre propre client OAuth.
  - Persistance et rotation des jetons via le pool d'identifiants Hermes (`load_pool` / `PooledCredential`) et `ProviderProfile.refresh_credential` ; le plugin ne conserve aucun fichier de jetons annexe et ne lit ni n'écrit jamais `auth.json` directement.
- **Intégration native dans `hermes model` & `/model`** :
  - Sélection interactive du provider et du modèle avec configuration persistante dans `~/.hermes/config.yaml`.
  - Commandes auth natives : `hermes auth add antigravity`, `hermes auth list`, `hermes auth status antigravity`, `hermes auth remove antigravity`.
  - **Quota en direct dans le statut** : `hermes auth status antigravity` ajoute le quota restant du compte (plan, groupes agrégés sur les abonnements payants, résumé par modèle en offre gratuite), lu directement depuis Antigravity.
  - Multi-comptes sur le pool d'identifiants Hermes.
> **Modèle d'identifiants v2.0.0 (rupture) :** le plugin n'embarque plus et n'utilise plus par défaut le client desktop OAuth Antigravity de Google ; il ne garde plus son propre fichier de comptes. Créez votre propre client OAuth **Desktop app** dans Google Cloud, ajoutez `http://localhost:51121/oauth-callback` comme URI de redirection, et exportez `ANTIGRAVITY_CLIENT_ID` / `ANTIGRAVITY_CLIENT_SECRET` avant la connexion. Les jetons OAuth vivent uniquement dans le pool d'identifiants Hermes (`$HERMES_HOME/auth.json`, géré par le core) ; le plugin y accède exclusivement via les API publiques du pool et les hooks d'auth du provider.

- **Résilience Réseau** : bascule automatique entre les endpoints candidats (`daily-cloudcode-pa.googleapis.com`, `daily-cloudcode-pa.sandbox.googleapis.com`, `cloudcode-pa.googleapis.com`) plus relance avec backoff sur les HTTP 429 transitoires.

---

## 📦 Installation & Découverte

> **Statut catalogue :** ce plugin n'est **pas** listé dans le catalogue officiel des providers Hermes Agent de Nous Research (refusé le 2026-10-24 lorsqu'il embarquait l'empreinte du client officiel Antigravity de Google). La v2.0.0 retire ce client et n'utilise que le pool d'identifiants Hermes ; une nouvelle candidature au catalogue reste soumise à la revue upstream. Instructions d'installation ci-dessous.

### Prérequis

**Hermes Agent v0.20.0 ou plus récent.** Ce plugin fournit l'inférence via
`ProviderProfile.create_client()`. Sur les cores plus anciens, ce hook n'existe pas : le
provider se charge quand même et apparaît dans `hermes model`, mais chaque requête échoue
en **HTTP 404** — le core construit discrètement son propre client de forme OpenAI et
l'envoie à l'API Antigravity, qui ne parle pas cette forme.

Si des requêtes répondent 404 sur un provider qui semble correctement configuré, vérifiez
d'abord la version de votre core. Le plugin journalise une erreur explicite au chargement
lorsque le hook est absent.

**Mettre à jour une installation existante :** ne faites pas de `cp` par-dessus. Le plugin
installé est lui-même un clone git et peut contenir des commits ou des modifications qui
n'existent nulle part ailleurs ; une simple copie les détruit sans diff ni erreur. Utilisez
la synchronisation protégée à la place :

```bash
./tools/sync-installed.sh --dry-run   # rapporte les changements, n'écrit rien
./tools/sync-installed.sh             # synchronise, en refusant si la copie locale a du travail
```

Elle refuse quand l'arborescence installée est sale, quand elle contient des commits
absents de son propre amont, ou quand elle est sur une révision inattendue — un travail qui
n'existe que sur cette machine devient un échec bruyant plutôt qu'une perte silencieuse.
`--force` passe outre, et le message indique ce que vous perdriez.

**Option A — pip (recommandé) :**
```bash
pip install hermes-antigravity
```
Hermes Agent découvre le plugin automatiquement via son entry point.

**Option B — git clone (développement / révision épinglée) :**
Clonez simplement le dépôt dans votre répertoire de plugins Hermes :

**Linux & macOS :**
```bash
git clone https://github.com/zeyxx/hermes-antigravity ~/.hermes/plugins/model-providers/antigravity
```

**Windows (PowerShell) :**
```powershell
git clone https://github.com/zeyxx/hermes-antigravity "$env:USERPROFILE\.hermes\plugins\model-providers\antigravity"
```

Pour vérifier la détection par Hermes :
```bash
python3 -c "from providers import get_provider_profile; print(get_provider_profile('antigravity'))"
```

---

## 🔑 Authentification

### 0. Votre propre client OAuth Google (obligatoire)

Le plugin n'embarque aucun identifiant ni secret OAuth. Dans Google Cloud Console :

1. Créez (ou réutilisez) un projet et activez les API requises.
2. Créez un client OAuth de type **Desktop app**.
3. Ajoutez `http://localhost:51121/oauth-callback` comme URI de redirection autorisée.
4. Exportez l'identifiant/secret dans l'environnement où tourne Hermes :

```bash
export ANTIGRAVITY_CLIENT_ID="your-client-id.apps.googleusercontent.com"
export ANTIGRAVITY_CLIENT_SECRET="<your-client-secret>"
```

Les secrets sont lus via le scope de secrets Hermes (`agent.secret_scope`) ; les valeurs ne sont jamais stockées dans ce dépôt ni dans un fichier du plugin. Sans les deux variables, `hermes auth add antigravity` s'arrête avec une erreur explicite nommant la variable manquante.

### 1. Déclenchement automatique via `hermes model` (Recommandé)
Lancez simplement :
```bash
hermes model
```
Choisissez **Google Antigravity**. Si vous n'êtes pas encore connecté, Hermes lance automatiquement le flux interactif Google OAuth 2.0 PKCE dans votre terminal.

### 2. Commande autonome de connexion
`hermes auth add antigravity` et la connexion interactive autonome affichent tous deux
l'avertissement sur les conditions avant de démarrer OAuth. La connexion non interactive est refusée.
Vous pouvez également vous authentifier ou vérifier le statut à tout moment :
```bash
# Vérifier le statut
python3 ~/.hermes/plugins/model-providers/antigravity/auth.py status

# Mesurer le quota restant (lecture seule ; JSON avec --json)
python3 ~/.hermes/plugins/model-providers/antigravity/auth.py quota
python3 ~/.hermes/plugins/model-providers/antigravity/auth.py quota --json

# Connexion interactive
python3 ~/.hermes/plugins/model-providers/antigravity/auth.py
```

### Connexion headless / distante (sans loopback)

Sur un hôte distant, le navigateur de votre portable ne peut jamais joindre le
callback `localhost:51121` du plugin. Demandez explicitement le flux manuel :

```bash
ANTIGRAVITY_HEADLESS=1 hermes auth add antigravity
# ou
python3 ~/.hermes/plugins/model-providers/antigravity/auth.py login --headless
```

Le plugin saute alors entièrement le listener loopback : il affiche l'URL
Google, écrit un PNG de QR code (`ANTIGRAVITY_QR_OUT`, par défaut
`~/.hermes/cache/scratch/`), affiche le même QR en demi-blocs dans le terminal,
puis attend le code ou l'URL de redirection complète collée en retour.
`ANTIGRAVITY_MANUAL=1` est un alias accepté, et `ANTIGRAVITY_AUTH_CODE` (ou
`--code`) pré-remplit la valeur pour une exécution sans aucune invite.

Le QR est généré dans le processus par une copie vendue de qrcodegen de Project
Nayuki (`_qrgen.py`, MIT) : aucune dépendance `qrcode`/`Pillow`, aucun binaire
externe, et **l'URL d'autorisation n'est jamais envoyée à un raccourcisseur ou
à un service d'images** — le state OAuth et le challenge PKCE restent sur la
machine.

Les exécutions non interactives restent refusées sauf demande explicite du mode
headless : `cron`, gateway et les runs avec stdin redirigé échouent
immédiatement au lieu d'attendre une saisie qui n'arrivera jamais.

### 3. Variables d'environnement
- `ANTIGRAVITY_CLIENT_ID` / `ANTIGRAVITY_CLIENT_SECRET` : client OAuth **Desktop app** Google Cloud personnel, **obligatoire**, lu via le scope de secrets Hermes.
- `ANTIGRAVITY_HEADLESS` / `ANTIGRAVITY_MANUAL` : `1` utilise le flux de connexion manuel
  (sans listener loopback).
- `ANTIGRAVITY_AUTH_CODE` : pré-remplit le code d'autorisation pour une connexion headless
  non interactive.
- `ANTIGRAVITY_QR_OUT` : chemin du PNG de QR code écrit pendant la connexion.
- `ANTIGRAVITY_QUOTA_WARN_AT` : seuil d'avertissement de quota.

### 4. Sécurité des identifiants

**Aucun client OAuth n'est embarqué.** Créez votre propre client OAuth Desktop Google Cloud et fournissez `ANTIGRAVITY_CLIENT_ID` / `ANTIGRAVITY_CLIENT_SECRET` ; le plugin ne se présente pas comme le client de Google ni d'un autre éditeur.

- **Les identifiants réellement sensibles sont les jetons, et ils ne sont jamais dans ce dépôt.** `ANTIGRAVITY_REFRESH_TOKEN` est un identifiant de compte vivant : gardez-le hors du contrôle de version, des issues et des logs de discussion.
- **Les jetons sont stockés par Hermes, pas par le plugin.** Les lignes OAuth vivent dans le pool d'identifiants Hermes (`$HERMES_HOME/auth.json`), écrites et tournées via l'API publique `agent.credential_pool` et `ProviderProfile.refresh_credential`. Le plugin ne garde aucun `antigravity-accounts.json` et ne lit ni n'écrit jamais `auth.json` directement.
- **Aucune commande d'export de jeton.**

Si un scanner signale un jeton dans un log, considérez-le comme vivant et faites-le tourner ; il n'y a aucune valeur client embarquée dans ce dépôt à whitelister.

Scopes OAuth demandés à la connexion :

| Scope | Raison |
| --- | --- |
| `aicode` | Accès au catalogue et aux endpoints Cloud Code Assist / Antigravity |
| `cloud-platform` | Accès général à l'API Cloud Code Assist |
| `userinfo.email`, `userinfo.profile` | Identifier le compte Google connecté |
| `cclog` | Endpoints de logging/télémétrie Cloud Code Assist utilisés par l'API |
| `experimentsandconfigs` | Flags d'expérimentation et de configuration côté serveur |

Examinez ces permissions avant d'approuver l'accès. Si des identifiants expirent ou sont
révoqués, relancez `hermes model` et resélectionnez Google Antigravity.

### 5. Plusieurs profils Hermes

La découverte des plugins est par profil. Si vous utilisez plusieurs profils Hermes
(`hermes -p <profile> ...`, ou une surcharge de `HERMES_HOME`), liez le plugin dans chacun :

```bash
for profile in work personal; do
  mkdir -p ~/.hermes/profiles/$profile/plugins/model-providers
  ln -s ~/.hermes/plugins/model-providers/antigravity \
          ~/.hermes/profiles/$profile/plugins/model-providers/antigravity
done
```

**Chaque profil conserve ses propres comptes.** Le pool d'identifiants est résolu via le
`HERMES_HOME` du profil, donc les identifiants ne fuient jamais entre profils. Connectez-vous
une fois par profil :

```bash
hermes -p work model     # puis sélectionnez Google Antigravity
hermes -p personal model # puis sélectionnez Google Antigravity
```

Il n'y a plus de fichier de comptes côté plugin à lier symboliquement : le partage de comptes
entre profils relève de l'outillage pool/profil du core, pas d'une copie de fichier de jetons.

---

## 🛠️ Utilisation avec Hermes Agent

### Sélection interactive
```bash
hermes model
# ou dans le chat TUI :
/model
```

### Lancement direct en ligne de commande
```bash
hermes -z "Explique ce code en une phrase" --provider antigravity --model gemini-3.8-flash-tiered
```

### Configuration persistante dans `~/.hermes/config.yaml`
```yaml
model:
  provider: antigravity
  default: gemini-3.8-flash-tiered
  reasoning_effort: medium
```

---

## 🧪 Tests

Pour exécuter l'ensemble des tests (96 actuellement — vérifiez avec
`--collect-only`, un module qui ne s'importe pas perd ses tests en silence) :
```bash
export PYTHONPATH=".:$HOME/.hermes/hermes-agent"   # le plugin importe `providers` depuis le cœur Hermes
python3 tools/run_tests.py --collect-only
python3 tools/run_tests.py --min-tests "$(python3 tools/run_tests.py --collect-only)"
```

Ni pytest, ni dépendances : le lanceur n'utilise que la bibliothèque standard
(voir [`CONTRIBUTING.md`](CONTRIBUTING.md) pour le parcours contributeur complet).

---

## Transport TLS (surface de détection)

Le client officiel `agy` est un binaire **Go** ; ce plugin parle TLS via la stdlib Python `ssl`/OpenSSL avec un handshake par défaut. Leur ClientHello TLS (donc leur empreinte JA3) diffère, et cet écart est **assumé tel quel** : mesuré le 2026-10-14, le relais répond 200 avec le handshake par défaut, donc le tuning d'empreinte a été retiré (pas de mimicry sans besoin mesuré). L'écart stdlib-vs-Go reste documenté dans `UPSTREAM_DRIFT.md` et mesuré par `tools/transport_check.py`. Cela **ne rend pas** l'intégration conforme aux ToS.

**Utilisation à vos propres risques.** Les auteurs de ce plugin ne sont pas responsables des conséquences liées à son utilisation.

---

## 🔄 Dérive vis-à-vis de l'amont

Ce plugin parle directement à l'API Cloud Code Assist de Google. Ses références sont le CLI officiel `agy` (empreinte wire, mesurée live) et les réponses du relay live (catalogue de modèles, quotas, tags de retrait) — pas les notes de version d'une réimplémentation tierce. Google avance ; rien ne compile contre lui pour s'en apercevoir.

**[`UPSTREAM_DRIFT.md`](UPSTREAM_DRIFT.md)** liste chaque champ wire, sa valeur mesurée,
et la date de la dernière vérification. Les tests asserteraient le côté plugin, donc
une évolution du relay ou du CLI se traduit par un test rouge plutôt que par une dégradation silencieuse
— le mode de défaillance derrière chaque incident réel dans l'historique de ce plugin (une
empreinte de CLI périmée, un hook de core manquant).

`tools/check_upstream_drift.py` vérifie l'empreinte du CLI officiel (version + build) contre `models.py` ; le reste de `UPSTREAM_DRIFT.md` est une mesure manuelle datée. Si vous modifiez quelque chose vis-à-vis de la référence, mettez à jour ce fichier dans la même PR.

**Vérification automatisée :**

```bash
python3 tools/check_upstream_drift.py --refresh
```

Le script compare les constantes extraites de l'amont à celles du code, signale les écarts,
et peut être utilisé en local comme dans la CI.

## 🙏 Remerciements & Provenance Open Source

Ce projet s'appuie sur le travail précieux de la communauté open source. L'attribution et la traçabilité du code sont indispensables à la pérennité et à l'éthique de notre écosystème.

Le reverse-engineering des endpoints Google Cloud Code Assist (`daily-cloudcode-pa.googleapis.com`), le flux OAuth PKCE et les conventions d'appel de l'API Antigravity ont été initialement pionniérisés en TypeScript par **Rahul Arya** ([@Rahularya01](https://github.com/Rahularya01)) pour le harness Pi :

- **Dépôt d'origine** : [`Rahularya01/pi-antigravity`](https://github.com/Rahularya01/pi-antigravity)
- **Auteur original** : Rahul Arya
- **Harness d'origine** : Pi Coding Agent ([`@earendil-works/pi`](https://github.com/earendil-works/pi))
- **Licence d'origine** : Licence MIT

Nous avons adapté, réécrit et intégré ces principes d'architecture dans un plugin Python natif `model-provider` pour **Hermes Agent** (`nousresearch/hermes-agent`). Portés à l'identique depuis le source TypeScript : la table de routage public-vers-runtime, l'enveloppe de session/trajectoire, le nettoyage des schémas d'outils, la gestion des thought-signatures pour Gemini 3+, et le protocole de streaming SSE.

C'était le point de départ. Le plugin est aujourd'hui maintenu indépendamment des avancées de pi-antigravity : l'empreinte wire est mesurée contre le CLI officiel, le catalogue de modèles, les quotas et les signaux de retrait sont lus depuis le relay live, et la validation tourne en CI Linux, macOS et Windows. Tout le mérite et notre gratitude pour les recherches initiales sur l'API Cloud Code Assist reviennent à Rahul Arya et aux contributeurs de l'écosystème Pi.

Le QR code de la connexion headless est généré par [`_qrgen.py`](_qrgen.py), une copie vendue et non modifiée de **qrcodegen de Project Nayuki** (MIT, <https://www.nayuki.io/page/qr-code-generator-library>). Le fichier reste identique à l'amont et est exclu du lint/format pour que la provenance reste auditable.

---

## 📄 Licence

Licence MIT (c) 2026 zeyxx. Développé pour la communauté Hermes Agent.
