# Les gardes d'architecture

Les tests de `tests/architecture/` font échouer un changement qui casse une règle du moteur. Cette page dit, en une
ligne, ce que chacun garde ; le détail, ses listes et ses excuses sont dans la docstring du test. Les règles
d'import et de style (`lint-imports`, `ruff`) : la carte, `ARCHITECTURE.md` (« Couches »).

| Test | Ce qu'il garde |
|---|---|
| `test_composition` | Le démarrage refuse un registre incohérent ; `lint-imports` passe, et sa liste d'indépendance nomme chaque dossier de `faculties/` et de `plugins/` ; toute section d'un plugin est en zone volatile. |
| `test_ports_declared` | Chaque port, la passerelle LLM et le port d'entrée déclarent ce qu'on leur demande ; chaque implémentation a chaque membre déclaré. |
| `test_console_labels`, `test_console_registry` | Tout ce qui est déclaré est nommé ; sujets, onglets, actions et badges sont cohérents. |
| `test_console_paths` | Facultés et plugins ne nomment pas les adresses de la console. |
| `test_params_documented` | Tout paramètre a un `Knob` borné ; les extrêmes du tempérament donnent des valeurs valides. |
| `test_forgetting`, `test_people_texts` | Tout texte gardé déclare ses sujets ; les champs de personne en clair sont comptés. |
| `test_phrasebook`, `test_no_new_prose` | Les clés et les trous de `persona/voix.yaml` concordent ; pas de prose française neuve dans les facultés et les plugins ; leur console est déclarée dans leurs fichiers `inspect` ou `actions.py`. |
| `test_voices_agree` | Les voix et les personas de chaque langue ont les mêmes clés, les mêmes trous et les marques de leur langue (ADR 0381). |
| `test_server_phrases` | Une phrase du code qu'un client montre ou que le modèle lit a sa traduction dans `src/mika/lang/` ; aucune traduction sans phrase ; un outil ne répond pas en français brut. Une constante française que l'API par personne lit compte aussi. `phrases.py` dit comment elles se relèvent. |
| `test_memory_has_one_door` | La mémoire ne se lit que par les vues de `contracts/memory.py` ; hors d'elle, personne ne nomme ses tables. |
| `test_memory_reduces_in_one_place` | La mémoire réduit ses événements dans `faculties/memory/faculty.py` seul (ADR 0315). |
| `test_project_events_stay_with_their_subject` | Un sous-sujet des projets garde ses événements, ses réducteurs et sa projection dans son module (ADR 0313). |
| `test_views_read_the_journal_through_the_context` | Les vues lisent le journal par leur contexte, jamais en SQL. |
| `test_sql_portable`, `test_mail_sql_is_portable` | Rien que MariaDB lirait autrement. |
| `test_her_name_comes_from_her_persona` | Pas de « Mika » en dur : son nom vient de sa persona. |
| `test_tools_described` | Les lots, les outils et leurs conditions sont décrits ; chaque outil du code a un libellé pour la personne. |
| `test_causes_are_said` | Une cause d'humeur est un code de `vocab/causes.py` qui a sa phrase. |
| `test_contributions_are_imported` | Chaque module qui inscrit une contribution est importé par le `__init__.py` de son paquet, lui-même. |
| `test_initiative_reasons_are_classed` | Chaque raison d'initiative est rangée dans une sorte de `contracts/agency.py`, ou dans `ORDINARY`. |
| `test_audiences_say_who_knows_whom` | Toute audience réelle précise `untied_level`. |
| `test_changes_signalled` | Toute écriture d'une base tenue à côté du journal, des comptes et des réglages passe par sa seule porte et dit ce qu'elle change (ADR 0308). |
| `test_secrets_stay_out_of_the_journal` | Ce que les réglages d'un domaine donnent à ses plugins ne porte jamais un secret (ADR 0311) ; les valeurs du coffre restent scellées dans sa base. |
| `test_feelings_toward_people_stay_out_of_clients` | Ni l'API par personne, ni le chat, ni le port d'entrée ne lisent ce qu'elle ressent envers chacun (amour, attachement, chaleur, rancune, posture, ADR 0363) ; tout nom d'émotion qui sort passe par `outward`, et les clients web et Android traduisent exactement ces noms. |
| `test_vault_unseal_stays_out` | Ni une faculté, ni un plugin, ni le runtime, ni la console n'ouvrent une valeur du coffre (`unseal*`, ADR 0329). |
| `test_private_names_stay_in_their_module` | Un nom privé (`_nom`) ne se lit pas d'un autre module (ADR 0314). |
| `test_resource_rights_stay_with_their_owner` | Les droits d'une ressource sont à son propriétaire (ADR 0316). Ne voit pas un calcul d'une seule sorte ajouté à `vocab/rights.py`. |
| `test_frame_names_no_domain` | Le cadre d'`app` ne nomme aucun domaine ; chaque paquet est à un domaine ou au cadre ; un domaine n'en nomme un autre que s'il le déclare (ADR 0310). |
| `test_package_data` | La déclaration des données du paquet couvre chaque gabarit et chaque fichier statique de la console. |
| `test_docs_agree` | La doc dit ce que fait le code : les trames, les sous-commandes, les chemins cités, les numéros d'ADR et leurs renvois, la taille des pages. |
