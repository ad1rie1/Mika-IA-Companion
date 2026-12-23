# Les décisions de Mika

Chaque décision d'architecture a son fichier, `docs/decisions/NNNN.md` : ce qui a été décidé, et pourquoi. Le code et
la documentation les citent par leur numéro (« ADR 0050 ») : ouvrir ce fichier, sans lire cette page. Elle est leur
index, le titre de chacune par thème, pour trouver celles d'un sujet avant d'y toucher. Les ADR complets d'avant leur
compilation restent dans l'historique git, sous `backendv2/docs/adr/`.

**Lire une décision.** Ses puces disent la décision au présent. « Révise » nomme les décisions qu'elle a changées ;
« Révisée par », celles qui l'ont changée après elle : la plus récente fait foi. Une décision « remplacée » ne vaut
plus que par ce qu'en garde son remplaçant.

**Ajouter une décision.** Un fichier au numéro suivant (un numéro ne sert jamais deux fois), sous la même forme : un
titre `# NNNN — Titre`, cinq puces au plus, une phrase *Pourquoi*, la ligne *Révise…* s'il y a lieu ; puis sa ligne
dans cet index, sous son thème, avec le même titre, et son numéro dans le « Révisée par » des décisions qu'elle
change. Comment c'est fait se lit dans la documentation de son sujet. En cas de désaccord avec le code, le code fait
foi : corriger la décision, ou en ajouter une.

**Numéros non attribués :** 0167. Sauté, il ne resservira pas. `tests/architecture/test_docs_agree.py` lit cette
ligne, et vérifie la numérotation et les renvois.

## Le noyau : journal, arbitrage, pipeline

- 0001 — Un journal d'événements, des réducteurs purs
- 0002 — Des faits typés et des contrats par propriétaire
- 0003 — L'initiative par preuves cumulées et déclenchement à taux
- 0006 — Le temps est injecté, le simulateur est une racine comme le serveur
- 0007 — Valider par des cibles d'intention, pas par parité avec la v1
- 0008 — Une décision se juge sur l'état où elle a été prise
- 0009 — Une question n'est réglée que par une réponse, ou un renoncement dit
- 0014 — Interprètes de perception ; salons ; Telegram
- 0015 — L'arbitre tire contre une borne locale
- 0021 — Une écriture lancée va au bout ; la configuration précède la vie
- 0040 — Le tour de conversation, la parole qui n'attend pas, des boucles sûres
- 0059 — Tenir des années
- 0149 — Prendre la parole, se mettre au travail : deux réglages d'usage
- 0151 — L'ordre du prompt est déclaré, pas déduit
- 0221 — Un type n'entre au vocabulaire partagé qu'avec trois propriétaires
- 0222 — Un port déclare ce qu'on lui demande
- 0223 — Un processus se réévalue à son propre quantum
- 0306 — « Préremplir » part tout de suite, et se suit en direct
- 0311 — Un secret ne va ni au journal, ni à un prompt, ni à une trace
- 0321 — Un geste refusé défait ce qu'il a déjà fait dehors
- 0346 — Les outils d'un même message qui ne font que lire partent ensemble

## Le stockage

- 0004 — Sans Django
- 0101 — Sa vie sur MariaDB : un schéma déclaré, deux moteurs
- 0212 — Un seul repli du texte, et une clé de nom qui ne bouge pas

## Sa mémoire et ce qu'elle sait

- 0010 — La mémoire : trois étages, un oubli qui se calcule, un index qui n'est qu'un cache
- 0011 — Ce que le premier test réel a changé : dans le doute, on ferme
- 0034 — La mémoire sait qui le lui a dit
- 0046 — La vie des autres, sa parole, et ce qui tient
- 0052 — Promesses, rappels et moments de leur vie
- 0055 — Ce qu'elle retient d'une conversation
- 0074 — Ce qu'elle sait, de qui, et devant qui
- 0076 — Ce qu'elle déplace, ce qu'elle a vécu, ce qu'elle tait, ses mensonges
- 0078 — Une seule porte vers ce qu'elle sait
- 0079 — Les fils des moments
- 0080 — Une proposition, des témoignages
- 0081 — Le vrai, le contesté, le révolu
- 0082 — Ce qui en dérive
- 0083 — Ce que chacun en ressent
- 0084 — Le temps des choses
- 0085 — Ce qu'elle lit devient ce qu'elle sait
- 0086 — Voir venir, constater
- 0087 — Ce qu'elle dit d'elle-même tient
- 0091 — Raconter sans nommer
- 0099 — La mémoire tient sa porte : sujets délicats, jours nommés, prévisions constatées, mémoire prête
- 0109 — Un modèle de plongements pour le français, choisi par la machine
- 0110 — Le monde dans sa mémoire : une seule base
- 0111 — Une échelle de similarité commune à tous les modèles
- 0153 — Ce qui écrit sur elle hors du pipeline sait qui elle est, et en juge
- 0224 — Une conversation lue sur un téléphone qui n'a pas pu être relue attend dans la file des reprises
- 0263 — Ce que le fil montre encore ne se redit pas
- 0264 — Sa mémoire et son récit ne recopient pas son portrait
- 0315 — Où va un sous-sujet de sa mémoire : ses événements au contrat, leur réduction dans `faculty.py`
- 0327 — Une détresse se dit le lendemain, comme un fait
- 0360 — Le moment d'un proche est aussi un moment de la vie de qui le raconte ; pas celui de quelqu'un de plus loin
- 0361 — Ce qu'elle pense des gens est à elle, et lui revient quand on les nomme
- 0362 — Ce qu'un tiers lui apprend de dur sur quelqu'un lui donne envie de prendre de ses nouvelles
- 0364 — Une situation se suit tant qu'on en parle ; un souvenir qui revient dit de quand il date
- 0367 — Elle sait ce qu'elle a déjà raconté, et à qui
- 0370 — Ce qui lui revient dit ce qu'il en reste
- 0371 — Une période se rappelle
- 0365 — Ce qu'elle voit passer ailleurs peut la rendre jalouse
- 0377 — Ce qui revient chez quelqu'un : une tendance tient à deux notes de deux jours
- 0382 — Ce que la relecture garde ne perd rien, ne dément rien, ne reproche rien à tort
- 0385 — Un secret, c'est ce qu'on lui a demandé de taire ; ce qui lui ressemble n'en crée pas un autre
- 0386 — En relisant un téléphone, elle voit ce qu'elle en a déjà gardé ; la nuit ne fond plus deux souvenirs
- 0387 — Une croyance pèse ce qu'elle a jugé, et dure en proportion
- 0388 — La nuit renforce le souvenir d'où vient une pensée ; elle n'en écrit pas une copie

## Identité et divulgation

- 0012 — La confiance se prouve ; le modèle ne peut que douter
- 0035 — Qui parle, et ce qui lie : identité, propriété, lecture de l'autre, liens
- 0075 — Un prénom se présume, il ne se relie pas
- 0092 — Nommer exige un lien ; raconté, c'est dit ; ce qui se reconnaît
- 0133 — Qui peut quoi : un moteur, des types de règles, une page
- 0134 — Qui, par où, quand : deux portes, six sortes de tableaux
- 0148 — Ce qu'un outil exige de qui est en face, il le déclare
- 0184 — Elle est une personne : dans « qui », par son nom
- 0185 — À qui est une boîte : elle sert à son propriétaire
- 0186 — Un Teams par personne : un compte sert à son propriétaire
- 0188 — Partager ce qui est à soi : lire, lire et préparer, s'en servir
- 0207 — Comment part ce qui part de ses comptes : sa propriétaire le règle
- 0220 — Un outil du code ne se diffère pas
- 0226 — La colonne d'un outil dit ce qu'il ouvre : son journal lit, douter reste avec ce qui lit
- 0298 — L'annuaire : tous ceux qu'elle connaît, même sans leur avoir parlé
- 0303 — Une fiche qui s'enrichit, un fil qui se remonte
- 0304 — Réunir ses contacts : d'office quand c'est sûr, un juge pour le reste
- 0345 — Une seule personne, une seule fiche : ce qui ne peut être qu'elle se réunit
- 0351 — Toute personne qu'elle connaît est une identité ; l'annuaire ne fait que montrer les sources
- 0355 — L'annuaire suit l'identité : une liaison réunit les fiches, une fiche qui réunit deux personnes connues les relie
- 0356 — Dans les clients, la fiche d'un contact dit ce que sa mémoire en garde : seulement ce que tu lui as confié ou montré
- 0357 — Un lien entre deux personnes se dit par la croyance qui le porte, et lui revient dès qu'on nomme l'une d'elles
- 0358 — L'entourage se montre par la croyance qui dit le lien : une entrée par phrase, dans la console et sur la fiche d'un contact
- 0359 — La fiche d'une personne qu'elle connaît est celle de l'annuaire : sa mémoire, son entourage, ses clés
- 0316 — Les droits d'une ressource sont à son propriétaire
- 0326 — En groupe, elle esquive comme entre amis

## Sa vie intérieure : affect, corps, besoins, liens, initiatives

- 0013 — Les liens se vivent : proximité, rythme, manque, réconfort, retenue
- 0016 — Le corps dort : deux processus, une porte de nuit, l'inertie du réveil
- 0017 — Évaluations déclarées, pensées, attentes, estime
- 0018 — Prendre la parole : l'envie, la retenue, le murmure
- 0019 — La nuit : journal, rêves, digestion, tri
- 0390 — Un rêve dit ce qu'il lui laisse, et le même moment ne revient pas deux fois
- 0028 — L'autre : deviner, s'étonner, apprendre de ce qui arrive, tenir parole
- 0032 — L'affect sur trois échelles : le moment, la journée, la relation
- 0033 — Ne pas harceler ; avoir de quoi parler ; une voix intérieure discrète
- 0036 — Soi, corps et nuit : une nature assumée, une estime qui a des causes, des nuits qui ressemblent à des nuits
- 0044 — Ce qui est dû, ce qui prévient, et le courrier dit à l'énoncé
- 0047 — Le cœur, le soi et la conversation
- 0053 — Ce qu'elle se raconte d'elle-même est vrai
- 0372 — Son journal lui revient devant qui sait déjà tout ce qu'il reprend
- 0374 — Ce qu'elle lit pour quelqu'un, cette personne le sait déjà
- 0058 — Les liens dans la durée
- 0088 — Ce qu'elle sait d'elle
- 0089 — Ce qui la passionne
- 0090 — Qui elle devient
- 0391 — Son récit intime part de sa vie avec les siens, et elle y revoit ce qu'elle pensait d'elle
- 0093 — Le modèle lit la personne ; ses émotions ont des facettes
- 0373 — Sa seconde couleur déclarée se dit telle qu'elle l'a déclarée
- 0375 — Ce qu'une relation a installé de sombre colore encore son matin
- 0094 — Chacun compte à sa façon : joignable, sa propriétaire, ce qu'elle ressent envers chacun
- 0095 — Chaque cause de ce qu'elle ressent se dit
- 0096 — Une réflexion apaise, ce n'est pas un exploit
- 0097 — Un but garde la filiation de la pensée d'où il est né
- 0098 — Seule et désœuvrée, elle a une vie : s'occuper, un souvenir qui revient
- 0100 — La matrice de personnalité : des curseurs en familles, des profils, des précisions
- 0107 — Les suites du parcours d'une émotion
- 0118 — Relancer, c'est prendre de ses nouvelles
- 0137 — L'intérêt pour les autres : c'est elle qui demande leur journée
- 0150 — Envers quelqu'un, des poids selon le lien, pas des portes
- 0155 — Sa colère pour quelqu'un n'est pas contre lui ; une humeur ne se dit pas en émotion à objet
- 0160 — Sa journée, ce sont ses vraies activités
- 0227 — Le corps dit l'instant de son sommeil paradoxal et la fin d'une nuit coupée
- 0283 — Ce qui la marque se lit sur l'échelle que sa voix emploie
- 0363 — Tendre n'est pas amoureuse : l'amour a sa mesure, réglée par son tempérament, vue de la console seule
- 0366 — Ce qu'elle lit pour quelqu'un reste une tâche ; sa fierté vient de ce qui compte
- 0384 — Ce qui nourrit sa tête : ce qu'elle vit avec quelqu'un d'abord

## Buts, projets, Forge et atelier

- 0005 — La Forge hors du processus
- 0020 — Buts et travail : entreprendre, prouver, raconter
- 0023 — La Forge hors processus
- 0030 — Piloter un projet : des outils qui arrivent, une fiche qui gouverne
- 0031 — Les projets : une boîte noire à part, séparée de ses buts
- 0039 — Agir dans le monde : un bac à sable qui tient, un accord qui porte sur ce qui part, une preuve qui veut dire quelque chose
- 0104 — Une app a un foyer : tous les chemins de son travail autour de la Forge
- 0105 — Une Forge libre et outillée : le web au travail, des outils déclarés, un réseau libre, une confiance par app
- 0143 — Un projet arrêté par des pannes, elle vient le dire
- 0144 — Ce que son labo de trading a montré : un constant à son rythme, une source ouverte, des parts en %
- 0145 — Un projet naît d'un plan : le cadrage
- 0161 — De la demande au livrable : les jointures du cadrage
- 0253 — Chaque objectif garde sa mémoire de travail
- 0254 — Un service branché se donne à un projet
- 0257 — Un projet en lit d'autres : les liens de lecture
- 0260 — Un projet lit les fichiers d'un autre : la vue de son atelier
- 0262 — Les sujets hérités d'un lien ne servent qu'à l'oubli ; la vue d'un atelier, resserrée
- 0265 — Un objectif constant devient dû par un événement : les déclencheurs
- 0268 — Le registre d'un projet : ses tickets et ses listes de suivi
- 0270 — Le parcours d'un ticket : ses étapes déduites, son plan, sa validation
- 0271 — Un projet demande à un autre : un ticket ouvert chez lui
- 0272 — Le registre relu : le niveau d'un élément, le ticket proposé, l'oubli d'une demande, la borne, le plan validé
- 0273 — Les jalons : où en est un objectif, et « fait » qui se vérifie
- 0274 — Un projet à dépôt distant passe par des pull requests : une branche par travail, et elle ne fusionne jamais
- 0275 — Les issues reflètent les tickets, le fil reste ici, et une pull request n'est prête que si ses vérifications passent
- 0276 — La relecture indépendante : une autre exécution relit le travail avant qu'il sorte
- 0277 — Les pull requests et la relecture, relues : une seule empreinte, la fusion qui clôt, rien ne sort sans verdict
- 0278 — Les jalons, les relectures de l'hôte et les issues, relus : qui a un rôle rouvre, rien d'elle ne part sans accord
- 0279 — Le banc du travail mesure la chaîne : un seul scénario, complet
- 0280 — Ce que le banc de la chaîne a montré : un lecteur s'éveille quand la base avance, un conflit a une issue
- 0289 — La documentation d'un projet : un espace à part de son dépôt, écrit dans le navigateur, par elle et par MCP
- 0313 — Un sous-sujet des projets garde ses événements dans son module
- 0322 — Une app de la Forge a des écrans pour les personnes : un kit de blocs que chaque client dessine
- 0324 — Une exécution ne clôt pas son projet ; un jalon vérifié par sa commande prouve « fait »
- 0335 — L'établi : un dossier en cage par personne, pour ouvrir ce qu'on lui envoie
- 0341 — Un projet archivé se supprime, et tout ce qu'il gardait s'efface
- 0344 — Ses outils de fichiers ont une seule forme : lire par lignes, retoucher en lot, chercher, dire une coupure
- 0348 — Ses outils de projet : ranger sa documentation, plusieurs gestes du registre en un appel

## Les sens et les plugins

- 0022 — Les sens : ce qui vient d'ailleurs est un signal, et une citation
- 0027 — Le courrier : des boîtes, des dossiers, sa voix, des brouillons qu'on lit avant qu'ils partent
- 0037 — Ce qui vient d'ailleurs : borné, cité, désigné par nous, montré en privé, en arrière-plan
- 0038 — Les bords : web, Telegram, passerelle et fournisseurs, MCP
- 0061 — Les fournisseurs d'images
- 0063 — Elle dessine
- 0064 — Ses outils, et ceux qui viennent d'ailleurs (MCP)
- 0066 — Chercher sur le web : un plugin système qui apporte son serveur MCP
- 0068 — Les réveils par API
- 0069 — Teams : lire et écrire par l'extension du navigateur
- 0106 — Ce qu'on lui envoie : gardé, lu de près, relié à ce qu'elle sait
- 0347 — Un PDF lu sur le web se garde et se lit comme une pièce reçue
- 0117 — Les réveils reçoivent des webhooks
- 0119 — Elle sait où tu es, quand ton téléphone le lui dit
- 0120 — Les messages de ton téléphone : elle les lit, s'en souvient, et t'aide à y répondre
- 0128 — Un service dit avec qui, ce qu'elle fait seule, et ce qu'elle en garde
- 0129 — Ce qu'un service propose se regarde, et qui peut quoi se voit
- 0130 — La fiche d'un service : trois onglets, quatre questions, un outil sur sa ligne
- 0131 — Qui peut quoi : des lignes d'accès, lues de haut en bas
- 0132 — Envoyer à ta place : des règles lues de haut en bas
- 0147 — Ce qu'un mail ou un message lui fait, le tri le dit
- 0163 — Ce qu'un service rend, elle le lit entier : seule la borne de l'épisode le coupe
- 0166 — Une boîte Microsoft entre par OAuth2, sans mot de passe
- 0168 — Ses outils de courrier datent chaque mail, disent son tri et jusqu'où remonte ce qu'elle a relevé
- 0171 — Les dossiers d'une boîte : cochés dans la liste du serveur, tous synchronisés si on le veut
- 0172 — Les pièces d'un mail sont gardées avec lui
- 0189 — Ce que tu envoies toi-même depuis le web part sous ton geste
- 0190 — Le téléphone : les apps qu'on choisit, plusieurs téléphones, l'application derrière la connexion
- 0191 — Ses brouillons se relisent là où ils partiront
- 0192 — Chacun branche ses services MCP
- 0193 — La carte de sa position passe par le serveur
- 0194 — Les lieux, les adresses et les itinéraires passent par le serveur
- 0195 — Les voyages se préparent à deux et restent dans sa vie
- 0383 — La carte dans la voiture : Mika y guide, par Android Auto
- 0196 — Elle propose une carte dans la conversation
- 0198 — Ce qui vient d'ailleurs : une seule neutralisation, la plus forte
- 0199 — Dans Teams, ta réponse rend la sienne sans objet
- 0211 — L'appel sur accord et son échéance : une mécanique dans le contrat, une panne qui se voit
- 0213 — Les portes à clé partagent leur machinerie, pas leur réponse
- 0214 — Joindre des fichiers à un mail qu'on écrit, et la copie cachée
- 0228 — Une adresse venue du dehors se juge par une seule règle
- 0229 — Le fond de carte est celui de tous les écrans
- 0236 — Les en-têtes d'un service ne suivent pas une adresse qui mène ailleurs
- 0238 — Mika livre son application Microsoft
- 0240 — Son tri lit ce qu'il peut, le reste attend ; le repli ne devine jamais une réponse attendue
- 0243 — Les consignes de tri d'une boîte : ranger, prévenir, juger
- 0244 — L'index des lieux se tire de l'extrait OpenStreetMap, avec ce qu'en dit une fiche
- 0245 — Les lieux touristiques et les événements de DATAtourisme, en cache par cases autour des personnes
- 0246 — L'extension de Teams se télécharge dans Paramètres, telle que le serveur l'a à côté de lui
- 0247 — Elle relève ses boîtes quand elle veut
- 0248 — Elle crée un dossier en rangeant
- 0249 — Tout garder en local, sinon chercher sur le serveur
- 0339 — Le courrier tient face aux vrais serveurs, et ce qu'on écrit part à son nom
- 0349 — Ouvrir un mail le marque lu, comme dans tout client de courrier
- 0250 — Les avis de Tripadvisor, en cache autour des personnes, que Mika lit : le choix de l'opérateur
- 0251 — L'extension de Teams en direct : un cache, des synchros ciblées, l'historique, et une WebSocket
- 0255 — Ce qu'un service rend après un accord revient au travail d'où la demande est partie
- 0256 — Les avis de Google Places, par son API officielle, à la place de Tripadvisor : le choix de l'opérateur
- 0258 — Les images de Teams : téléchargées par l'extension, gardées avec leur message, regardées par Mika
- 0259 — L'écran Carte lit les fiches, les événements et les photos ; elle les lit aussi, en données
- 0269 — La carte relue : la photo jointe à son adresse résolue, un pendant de la même sorte, « Actualiser » borné
- 0337 — La carte cherche d'abord une ville ou une adresse, et ne bouge que quand on lui montre un lieu
- 0299 — Messenger se lit comme WhatsApp : par ses notifications, sur sa case
- 0300 — Teams : les réactions et les photos de profil
- 0301 — Teams : envoyer sans ouvrir la conversation, par le worker de Teams
- 0302 — Un rangement se voit aussitôt ; le serveur range la sélection en une session
- 0305 — Teams : Mika cite le message auquel elle répond
- 0307 — « Corriger » : les fautes, sans changer les mots
- 0309 — L'agenda : ceux du système et ceux qu'on branche, chacun à quelqu'un, avec son tableau de droits
- 0323 — Les images de Teams : regardées d'elle-même sur 24 h, sinon quand elle le demande
- 0328 — Chaque agenda dit à Mika à quoi il sert
- 0329 — Le coffre : des mots de passe dont Mika se sert sans les voir
- 0330 — Le coffre : l'icône d'une entrée, et ranger en glissant
- 0331 — Le bastion SSH : le serveur de Mika parle SSH, une route ne porte que les octets
- 0332 — Le bastion : les secrets au coffre, l'injection, le masque
- 0333 — Le bastion : ce que Mika peut faire sur une machine
- 0334 — Le bastion : ce qui s'inscrit, qui relit, la console
- 0342 — Le bastion : un compte est une entrée du coffre, son identifiant compris
- 0343 — Le chat du terminal : le fil de la machine, elle lit ton écran et tape dans ton shell

## Les fournisseurs de modèles

- 0026 — Claude Code comme moteur (la CLI, son login, un relais MCP)
- 0072 — Claude Code : les outils d'un même message en un seul tour
- 0073 — Une panne se voit, un nom oublié s'efface
- 0127 — Un quota retenu n'est pas une panne
- 0136 — La fenêtre du modèle borne le contexte, elle ne le fixe pas
- 0142 — Le budget mesure ce qui part, une boucle finit où elle a commencé
- 0157 — Une réponse de la CLI en deux messages se garde entière
- 0158 — Une réponse reprise après un flux cassé se recolle à l'endroit de la coupure
- 0239 — Un outil à la demande ne pèse pas dans le budget, un défaut laissé n'est pas dit
- 0267 — La couche des modèles suit l'API d'aujourd'hui
- 0285 — L'effort se demande par appel : le rôle d'abord, la fiche à défaut
- 0325 — Un crédit épuisé retient le fond, et la santé lit tous les rôles
- 0378 — ChatGPT comme moteur, par Codex (son login, ses outils par stdio, dans la cage)

## Sa voix, sa persona, la genèse

- 0070 — Une vie importée : sa nature, son nom, la genèse et l'avance rapide
- 0071 — Sa voix dans un seul fichier : `persona/voix.yaml`
- 0112 — Une voix mesurée : le banc de conversation et la relecture avant envoi
- 0114 — Une autrice écrit ses messages
- 0115 — L'autrice écrit aussi ce qu'elle lance, et elle attend qu'on lui réponde
- 0124 — Ses autrices et leurs flux
- 0138 — Une seule maison par chose : le portrait, la matrice, la voix
- 0139 — Son caractère est écrit par le modèle, pas récité en mesures
- 0140 — La forme n'a qu'une maison : l'autrice du flux
- 0141 — Informer, pas ordonner : ses questions ne sont plus commandées
- 0146 — Le découpage en bulles suit le fond, sans plafond
- 0152 — Une seule Mika dans tous ses prompts
- 0154 — Une maison par règle : des faits, pas des ordres
- 0156 — Le contexte ne joue pas un caractère à sa place
- 0159 — Son élan suit son caractère, pas sa persona
- 0261 — L'autrice s'arrête où l'autre répond
- 0368 — Ses habitudes voient ses émojis, et la seconde passe les lit
- 0376 — Son humour est une précision de son expressivité ; ce qui l'agace ne se dit pas en trait

## Les clients, le fil, le monde

- 0041 — Le fil tel qu'on le perçoit : le temps, qui parle, et la tête qu'on ne peut pas imiter
- 0049 — Où elle est dans sa chambre
- 0050 — Le monde : un créateur l'écrit, elle le fait vivre, le moteur le joue
- 0051 — L'adaptateur du monde : `/ws/world`, les jetons, le bail
- 0056 — Le fil, le chat et ce que voit la personne
- 0060 — Telegram retiré, les identités inconnues gardées
- 0062 — L'application mobile : une messagerie, une présence, des fichiers
- 0065 — Mika en fond : des portraits pré-rendus dans l'application mobile
- 0067 — Mika en 3D native dans l'application mobile (Filament)
- 0077 — Le téléphone fermé ne garde rien d'ouvert : Firebase le notifie
- 0108 — Le fil garde la trace de ses outils
- 0113 — Ses réponses jugées par sa propriétaire, depuis le chat
- 0116 — Le mode pro : un travail demandé dans le chat
- 0162 — En mode pro et en projet, un service s'éprouve sans buter sur son plafond
- 0164 — En mode pro, des fils de travail, chacun son contexte
- 0165 — En mode pro, un accord demandé s'attend dans la boucle
- 0336 — En mode pro, un projet se crée et se travaille dans le fil, sans plafond
- 0170 — Une opératrice peut tout accepter d'avance, depuis son écran
- 0187 — Un client de tous les jours, à chacun ce qui est à lui
- 0200 — Mail dans frontendv2 : une pastille, un nom par vue, tes vues à toi, ranger dans un dossier
- 0208 — Chaque outil dit à la personne ce qu'il fait : un libellé déclaré avec lui
- 0209 — La matrice d'Outils parle à la personne : son pourquoi, ses comptes, des outils comptés, un canal sur un téléphone
- 0215 — Relire sa conversation, reprendre ses propres pièces
- 0233 — Le Téléphone ne montre que ce que le serveur sait
- 0235 — L'app Android, client de tous les jours
- 0242 — L'app Android montre un mail HTML dans sa mise en page, dans une WebView qui ne fait qu'afficher
- 0252 — Un modèle libre par défaut ; le sien, s'il est là
- 0282 — Les projets dans l'API par personne : ce qu'elle voit, « À faire », ses gestes
- 0284 — L'écran Projets du client web : « À faire » d'abord, le geste sur place
- 0286 — L'API des projets sert ses mots et ses raisons ; ce qu'un projet lit change lien par lien
- 0287 — L'effort d'une réponse se force depuis la conversation : pour toute la conversation, ou pour un fil
- 0288 — Le code d'un projet dans l'API par personne, et la fusion : le geste d'une personne
- 0290 — Gérer un projet depuis l'espace d'une personne : ce que l'écran montre s'y modifie
- 0291 — L'écran Projets refait d'après la maquette validée : trois zones, tout se gère dans l'écran
- 0292 — Ce que la relecture adverse des projets a fixé : le cadre réservé, la fusion et la CI, le point MCP, les pas, les fichiers cachés
- 0293 — Ce que l'écran Projets attendait encore : le parcours en six étapes, le mot d'un lien, ce que chaque vue lit sans rien recalculer
- 0294 — L'écran Projets d'accord avec ce que l'API sert ; un fichier Markdown du dépôt se lit rendu
- 0296 — L'écran Projets de l'app Android
- 0308 — Les écrans en direct : ce qui change leur est poussé, le courrier arrive dès qu'il est là
- 0312 — Les fichiers du chat : les revoir, les chercher, les reprendre
- 0319 — Le dépôt se resserre : un client web, l'app, l'extension ; plus de monde en 3D
- 0338 — Le client web joue le même visage et le même corps qu'Android
- 0340 — Dans le chat de l'app Android, Mika vit dans une fenêtre flottante
- 0350 — Le portrait sans à-coup, et une bouche qui se referme au repos
- 0352 — Sur le web aussi, elle respire et son corps vit entre les mouvements
- 0353 — Les gestes qui lui manquent sont générés en local, puis passés par l'atelier
- 0354 — Caresser sa tête : son portrait réagit sur le moment, sans le serveur
- 0369 — Elle sait qu'on lui caresse la tête, et peut y répondre
- 0389 — Sur le téléphone, Mika n'a toutes ses images que quand elle bouge
- 0379 — La console et le chat partagent le modèle libre et le profil de Multiverse
- 0380 — La langue de l'interface : une variable de l'installation, le français dans le code
- 0381 — Une seule langue d'un bout à l'autre : sa voix, ses outils et les textes du serveur suivent `MIKA_LANGUAGE`

## La console et l'exploitation

- 0024 — L'exploitation : voir, sonder, sauvegarder, oublier pour de bon
- 0025 — La console : un back-office que les facultés déclarent
- 0029 — La console refondue : des menus qui répondent à des questions, des pages qui ne montrent qu'un sujet
- 0042 — La console dit pourquoi, en mots, et ne laisse rien partir par erreur
- 0045 — Les bords, l'exploitation, la console : ce qui passait entre deux lots
- 0057 — La mise en route, l'exploitation et Telegram
- 0103 — La constellation : sa mémoire en une boule de points, et ce qui la parcourt
- 0121 — Elle, en ce moment : une page dessinée à la main, qui croise ses facultés
- 0122 — Régler ses outils, et ce qu'elle expose en MCP
- 0123 — Le bloc Outils, redessiné
- 0125 — Une restauration ne sort pas de son dossier
- 0126 — La console en MCP s'ouvre au réseau, si on le veut
- 0169 — Un mail HTML se lit tel qu'il a été écrit, dans un cadre isolé
- 0173 — Les réglages du courrier vivent dans le Courrier, en haut à droite
- 0174 — Le formulaire d'une boîte ne montre que ce qui sert, et suit ce qu'on tape
- 0175 — Le courrier au quotidien : ton non-lu, sa lecture à part, ranger d'un coup, ses images, ses outils
- 0176 — La console redessinée : la navigation en haut, trois gabarits, un onglet par écran
- 0177 — Chaque onglet a sa forme : plus de rendu bloc par bloc
- 0178 — Le menu montre les groupes de pages
- 0179 — La fiche d'une personne réunit ses fichiers : reçus et envoyés
- 0180 — Les identités à confirmer et les noms à relier ne se décident que dans « À valider »
- 0181 — Conversations s'ouvre sur les personnes, et chaque conversation est sur sa fiche
- 0182 — Mémoire › Pièces reçues dit aussi la place de chacun
- 0183 — Le dépôt git d'un projet face à son distant, issues et pull requests comprises
- 0197 — Les pages de réglages : des rubriques qui disent ce qu'elles contiennent, des formulaires qui n'écrasent rien
- 0201 — À valider : un seul lecteur du contexte d'une demande, un historique par demande tranchée
- 0202 — Le menu fait foi : un nom par page, un fil d'Ariane qui part de sa rubrique, Système en trois colonnes
- 0203 — D'où vient un geste audité
- 0204 — Les voyages d'une personne se voient dans la console, et un opérateur peut en supprimer un
- 0205 — Les fichiers envoyés se voient tous ensemble, et un opérateur retire un fichier à l'unité
- 0206 — Les réglages d'un plugin vivent dans sa destination, derrière sa roue
- 0210 — Les partages se voient tous dans la console, et un opérateur peut en retirer
- 0216 — Facultés et plugins ne nomment pas les adresses de la console
- 0217 — Les anciennes adresses de la console vivent dans une seule table
- 0218 — Une fiche dessinée lit ce que sa vue montre ; ce qu'elle lit à côté, elle le déclare
- 0219 — Ce que la console et Outils disent encore mal : un onglet Comptes sans boîte, des badges, des titres accordés
- 0225 — Un texte que la console affiche ne cite pas de numéro d'ADR
- 0230 — L'opératrice corrige sa mémoire, sans réécrire ce qu'elle a vécu
- 0231 — La console écrit dans toute conversation Teams, et dit sous quel nom il part
- 0232 — La console programme un rappel pour quelqu'un
- 0234 — La console répare là où la panne se voit
- 0237 — La console vit sous `/admin`
- 0241 — Les échanges d'une personne, une conversation à la fois, lus comme dans le chat
- 0281 — La fiche d'un projet rangée par ce qu'on y fait, et « à qui la main »
- 0295 — Les cartes se refont sur le serveur, toutes les deux semaines
- 0297 — La fiche d'un projet dans la console est calquée sur l'écran Projets
- 0310 — `app` rangé par domaine : une fiche et un dossier chacun
- 0317 — Une passerelle qu'un seul plugin sert est un domaine
- 0318 — Se connecter à un compte Microsoft ou Google n'est à aucun domaine
- 0320 — La doc se lit par cartes et par fiches, et sa taille est gardée

## Ce que les sondes et les audits ont fixé

- 0043 — Ce qu'une semaine avec un vrai modèle a montré
- 0048 — Les noms dont on lui a parlé, les au revoir, et la sonde
- 0054 — La seconde semaine de la sonde, et ce qu'elle a montré de la conversation
- 0102 — Les correctifs de l'audit du 12 octobre (émotions et mémoire)
- 0135 — Les correctifs de l'audit du 26 octobre (d'équerre, hors CI)
- 0266 — Les correctifs de texte de l'audit des contextes du 20 novembre
- 0314 — Un nom privé ne se lit pas d'un autre module
