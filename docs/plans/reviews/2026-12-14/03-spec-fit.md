## Verdict
WRONG SHAPE — l’implémentation précède la décision demandée par #61, et plusieurs preuves clés ne couvrent pas le chemin réellement utilisé par Hermes.

## Demand coverage table

| #61 demand | owning task | covered? | gap |
|---|---|---|---|
| Initialisation simulée | T1, T5 | Partiel | T5 est live; aucun test fake n’asserte l’initialisation. |
| Cycle de session simulé | T1, T3 | Partiel | Pas de test explicite de création, durée de vie et fermeture. |
| Streaming simulé | T3 | Non | Le test vérifie le texte final, pas un flux observable avant la fin. |
| Annulation | T3, case T7 | Non | Le test couvre un timeout, pas une annulation utilisateur. |
| Appels d’outils | Aucun | Non | Aucun aller-retour d’appel d’outil testé. |
| Permissions simulées | T4 | Partiel | L’assertion prévue contredit la réponse du client Hermes actuel. |
| Modèles réellement accessibles à Hermes | T2, T5 | Partiel | `list_models()` n’est pas raccordé au catalogue Hermes. |
| Essai officiel avec accord explicite | T5 | Partiel | Un siège opérateur est indiqué, mais pas le « go » explicite exigé. |
| Comportement et limites | T6, T7 | Partiel | La fiche T7 est interne; les READMEs ne couvrent pas les pertes. |
| Conditions applicables | T7 | Non | « terms exposure » n’est pas une analyse ni un avertissement utilisateur. |
| Migration possible | Aucun | Non | Aucune étape de bascule ou de retour arrière. |
| Ne pas collecter/publier données privées | Contrainte globale, T5 | Partiel | Tokens et emails sont exclus; la portée des données de compte et des demandes de permission ne l’est pas. |

## Findings

1. **BLOCKER | Ordre et périmètre** — #61 demande de documenter avant de décider d’implémenter ou de remplacer. Ici, T1–T4 construisent déjà le provider avant la mesure T5 et la décision T7. **Amendement :** faire mesure, conditions, limites et décision d’abord; ne créer le plan d’implémentation qu’après accord. Evidence : `issue-61.md:6-10`; plan `:41-55,215-270`.

2. **BLOCKER | Catalogue Hermes débranché** — T2 teste `ACPClient.list_models()`, mais le catalogue Hermes appelle `profile.fetch_models()` pour `external_process`; `discover_models()` est un hook distinct. `static_models=("acp",)` peut exposer le placeholder au picker. **Amendement :** raccorder les modèles live à `fetch_models()` et `discover_models()`, puis tester les surfaces Hermes et supprimer le fallback placeholder. Evidence : plan `:54,108-131`; `hermes_cli/models.py:1568-1576`; `providers/base.py:589-592,784-791`.

3. **BLOCKER | Compatibilité Hermes non respectée** — Le manifeste promet `>=0.20.0`, mais `agent.acp_client.ACPClient` manque dans les tags `v0.21.6` et `v0.22.5`, et existe dans `v0.22.6`. La CI valide contre `main`, pas contre le plancher. Un import ACP non protégé peut casser le provider OAuth existant. **Amendement :** vérifier le plancher; soit protéger l’import ACP sans désactiver `antigravity`, soit relever explicitement le plancher en acceptant l’impact. Evidence : `plugin.yaml:11`; plan `:7-9`; `.github/workflows/ci.yml:44-48,123-146`.

4. **BLOCKER | Secrets transmis au sous-processus** — Le client ACP hérite de l’environnement avec `inherit_credentials=True`. Le plan ne déclare pas `secret_env_vars`, prévu précisément pour retirer les secrets des sous-processus; le plugin déclare notamment `ANTIGRAVITY_CLIENT_SECRET` et lit aussi des jetons OAuth. **Amendement :** déclarer les variables OAuth à exclure et tester l’environnement reçu par le faux `agy`. Evidence : `agent/acp_client.py:113-118`; `providers/base.py:338-340`; `__init__.py:212-220,247-249`; plan `:53-55`.

5. **HIGH | Tests ACP incompatibles avec le client core** — T4 attend `deny`/`reject`; le client répond déjà `outcome: cancelled`. T3 teste une réponse finale sans `stream=True` et un timeout seulement. Le client ne retourne son flux de chunks qu’après la fin du prompt. **Amendement :** tester la réponse permission réelle, les appels d’outils, le flux observable et l’annulation; sinon documenter que le streaming n’est pas temps réel. Evidence : plan `:145-211`; `agent/acp_client.py:390-406,566-578`.

6. **HIGH | Contrat d’authentification incomplet** — `auth_required_hint` est mentionné comme entrée, mais absent des attributs produits; `login_args` est une question de T5 sans propriétaire d’implémentation. Le statut générique traite la présence du binaire comme `logged_in`. **Amendement :** définir l’aide de connexion et le statut vérifié, ou documenter clairement que Hermes ne vérifie que le binaire. Evidence : plan `:33-35,51-55,237-240`; `providers/base.py:271-275,584-592`; `hermes_cli/auth.py:2078-2092`.

7. **HIGH | Manifeste et CI** — Ajouter plusieurs profils au même plugin est structurellement possible; `plugin.yaml` décrit le plugin, pas une liste de providers. La validation rapporte les providers trouvés mais n’exige qu’au moins un profil. « Déclarer le second provider » dans `plugin.yaml` n’a donc pas de champ prévu. La CI valide le manifeste uniquement sur Ubuntu; le devcontainer ne fait que collecter les tests. **Amendement :** garder le manifeste plugin, tester les deux IDs exacts, ajouter le dry-run CI promis et préciser un lancement fake compatible Windows. Evidence : `providers/__init__.py:159-182`; `plugins_manifest.py:33-40`; `plugin_validate.py:529-560`; `.devcontainer/devcontainer.json:4`; plan `:231,247`.

8. **HIGH | Documentation utilisateur insuffisante** — T7 met les pertes dans un ADR, pas dans les READMEs. T6 n’exige pas l’avertissement sur l’agent loop, le contrôle du prompt système, le tool calling, le processus par tour et sa latence; il ne couvre ni les conditions applicables ni une migration/rollback. **Amendement :** faire porter ces disclosures et les étapes de bascule à T6, en anglais et en français. Définir aussi une liste blanche des champs publiables du rapport T5. Evidence : plan `:253-270`; `AGENTS.md:65-69`; `issue-61.md:8-10`.

9. **MED | Drift et conventions** — Les lignes ACP ajoutées à `UPSTREAM_DRIFT.md` ne seront pas contrôlées : le checker compare seulement les constantes de version/build dans `models.py`. Respecter aussi le « go » explicite avant le probe live. Le plan respecte déjà le runner hermétique et Ruff; seul `_qrgen.py` est exclu. Aucun `CHANGELOG` n’est suivi; pas de bump de version dans le PR feature, la release étant séparée par `chore(release)` et tag annoté. Evidence : `tools/check_upstream_drift.py:24-38,47-52`; `tools/run_tests.py:37-62`; `pyproject.toml:38-48`; `AGENTS.md:44-72`; `CONTRIBUTING.md:82-101`.

## Sequencing risks

Task1–4 avant T5/T7 ferait rejeter la branche : le code concrétise une option avant que #61 ait produit la décision. Même après décision, le catalogue, le plancher Hermes et la frontière des secrets doivent être prouvés avant que T6 puisse annoncer un provider utilisable.
