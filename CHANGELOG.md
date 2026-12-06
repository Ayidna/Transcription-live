# Changelog

## 2026-12-06 (11) — la nouvelle interface rejoint `beta`, `beta` rejoint `main`

- `beta` rebasée sur l'interface reprise de `main` (`7d59847`, `0d2dc8b`).
  Deux collisions résolues : le CHANGELOG (deux entrées « (7) », l'AlignAtt
  devient « (7 bis) ») et les numéros de section du jeu de tests — `main` va
  jusqu'à [31], la section de rétention devient **[32]**. 300 vérifications
  vertes.
- Le lien d'`ARCHITECTURE.md` vers `RESEARCH.md` pointe désormais sur la branche
  `beta` : relatif, il aurait été cassé sur `main`, qui ne porte pas ce fichier.
- Le dossier de recherche s'appelle **`Transcription live beta`** (table du
  README), comme l'annonçait déjà la section « Lancer ».

## 2026-12-06 (10) — un mot figé ne s'affiche plus deux fois

- **Garde au figement.** `streaming.step` refuse de figer un mot qui répète le
  précédent sur de l'audio qui le chevauche — la négation exacte du critère du
  détecteur, donc zéro double par construction. Un vrai « that that » ne se
  chevauche pas lui-même et passe. Mesuré : **0 double sur 960 rejeux**, contre
  un rejeu sur quatre avant.
- **Horodatages absolus dans `state.committed`.** Ils gardaient le repère du
  tampon de décodage et redescendaient à zéro à chaque rognage. `bench.py` cesse
  de compenser à la main (`Tracker.observe`, détecteur de doubles).
- **Un premier correctif rejeté à la mesure** : ancrer le filtre sur le texte
  des mots retenus faisait 58 → 44 doubles mais en ajoutait à 3 s.
- **La valeur de `keep_s` remesurée sur code propre** : l'écart décroît
  régulièrement (17,0 % → 5,5 % de 0 à 6 s) ; la rétention contre son absence
  donne p ≤ 0,004. Au-delà de 1 s, ni paire ni tendance établie (p = 0,099),
  pour +0,8 s de tampon et +7 ms par seconde. **2 s conservé comme marge, pas
  comme optimum** ; le commentaire de `KEEP` est réécrit en conséquence.
- `test_ui.py` [32] : quatre vérifications de plus (borne qui dérive, garde,
  vraie répétition, horodatage absolu) — 241 au total.

## 2026-12-06 (9) — la valeur de la rétention n'est pas départageable sur ce code

- **Le classement de `keep_s` était lu sur la mauvaise statistique.** Trois jeux
  de mesures donnaient trois classements contradictoires de la plage 1–4 s. La
  cause n'était pas le nombre d'essais : la médiane agrégée, seule chose que
  `bench.py compare` sait lire, mélange la difficulté de l'extrait et l'effet de
  la variante — et la difficulté domine largement (de 0 % à 52 % d'un extrait à
  l'autre, quand la rétention en déplace 5). Nouvelle sous-commande
  **`bench.py paired`** : médiane par extrait, puis Wilcoxon apparié *entre
  extraits*, avec l'estimé de Hodges-Lehmann. L'unité indépendante est
  l'extrait, pas le rejeu ; huit reprises du même audio ne sont pas huit
  observations.
- **Jeu d'épreuve élargi** à 20 extraits tirés de 18 enregistrements de séance
  différents, contre 8 venant de 6, dont un dominait la moyenne.
- **Ce qui est établi** (960 rejeux) : la rétention bat son absence — cinq
  comparaisons, même sens, 15 à 16 extraits sur 20 plus bas, p de 0,007 à
  0,079 ; mots repris de 39 % à ~23 % ; latence d'affichage inchangée. Le coût
  est monotone : **+1 s de tampon et +9 ms de décodage par seconde de
  rétention**.
- **Ce qui ne l'est pas** : la plage 1–6 s. Le rang de 2 s s'inverse selon
  l'échantillon. Fixer 2 s au §13 était lire du bruit.
- **Détecteur de double figement corrigé.** Il comptait 47 doubles à rétention
  nulle, là où le mécanisme qu'il surveille ne peut pas s'exécuter : il
  comparait des bornes issues de tampons différents, alors qu'un mot figé
  conserve les horodatages du tampon où il a été décodé et que chaque rognage
  déplace cette origine. `replay` convertit maintenant les bornes au cycle même.
  Résultat : **0 double à rétention nulle**, et des doubles à toutes les valeurs
  non nulles.
- **Le figement en double est un vrai défaut, mesuré.** 51 rejeux sur 200 en
  contiennent un. Apparié par extrait, un rejeu qui en contient un mesure
  **+4,38 points** (p = 0,0017), soit le coût mécanique de l'insertion
  elle-même. La distorsion injectée est donc de 0 à 4 points, sans tendance,
  dans la plage même qu'il s'agissait de classer : **la valeur ne peut pas être
  arrêtée avant correction**. Cause et pistes dans `RESEARCH.md` §14.
- **Rétention explicite dans chaque variante du harnais.** `KEEP` valant
  désormais 2.0, les variantes AlignAtt en héritaient silencieusement et ne
  mesuraient plus « AlignAtt tel qu'il est publié ».

## 2026-12-06 — seconde passe sur l'interface, et le crash de suppression

- **Supprimer un cours ne fige plus le logiciel.** Diagnostic avant
  correction : la mise à la corbeille fonctionnait (testée isolément, à
  travers la jonction `sessions`, et dans la vraie fenêtre). Le défaut était
  la carte de confirmation : sans barre de titre, Windows ne l'empile pas
  au-dessus de la fenêtre principale. Avec **« Au premier plan »** actif, elle
  s'ouvrait *derrière*, bien placée mais invisible, pendant que sa saisie
  modale bloquait tous les clics : l'application semblait morte. Capture à
  l'appui, avant et après. La carte est maintenant elle-même au premier plan,
  et remise devant si la fenêtre principale repasse dessus. `transient` est
  retiré : sur une fenêtre sans cadre il ne servait à rien et, mesuré,
  renvoyait la carte au coin de l'écran une fois sur deux.

- **Les réglages sont mémorisés.** Taille et position de la fenêtre (plein
  écran compris), taille du texte, couleur du fond, source audio, langue
  parlée, modèle, traduction et langue cible, « Au premier plan », vitesse
  d'écriture et tous les réglages du bandeau de sous-titres reviennent au
  lancement suivant. Fichier `settings.json` propre à chaque copie, écrit par
  renommage atomique, sauvegardé toutes les 1,5 s s'il a changé et à la
  fermeture. Une valeur illisible est ignorée sans coûter les autres ; une
  fenêtre enregistrée sur un écran débranché ne revient pas hors de vue.

- **Icônes SVG.** Les boutons utilisaient des symboles de police et des emoji
  (↻ ⤓ ▶ ⏹ ⚙ 🗑 📂 ▾), dont le rendu dépendait de la police que Windows
  choisissait. Ce sont maintenant de vrais fichiers `assets/icons/*.svg`,
  lus par `icons.py` — un lecteur du sous-ensemble utile du SVG (`path` avec
  arcs et courbes, `circle`, `rect`, `line`, `polyline`), sans dépendance
  nouvelle — et rendus lissés. Tout SVG 24×24 de ce type déposé dans le
  dossier devient utilisable par son nom. Le petit bouton de démarrage passe
  aussi à « stop » pendant une session : il restait sur ▶.

- **Plus de rectangles autour des boutons.** Chaque bouton est un petit
  canevas opaque peint en couleur de page, posé sur le fond quadrillé dont
  le halo suit la souris : au survol, le halo était à son maximum autour du
  bouton et le rectangle opaque y découpait un trou. Le fond sait désormais
  se dessiner en image ; un bouton posé dessus compose sa forme arrondie sur
  **ce qu'il recouvre réellement** (grille, halo, case survolée), et se
  redessine quand le halo passe. Vaut pour les puces, la carte du haut et la
  pastille de couleur.

- **Le dégradé n'a plus de rupture.** La réduction Lanczos dépassait sur le
  bord dur de la forme et laissait un liseré plus clair que le dégradé
  lui-même. Le dégradé est maintenant produit à sa taille finale et seule la
  silhouette est suréchantillonnée, réduite par moyenne exacte (BOX).

- **Plus de cadre blanc autour des menus.** Les listes déroulantes (source,
  langue, modèle, langue cible) et le clic droit du bandeau de sous-titres
  étaient des menus Windows natifs : quelles que soient leurs couleurs,
  Windows les encadre de blanc. Essayé d'abord : repeindre ce cadre par DWM —
  l'appel réussit et le cadre reste blanc, Tk le dessinant à l'ancienne. Ils
  sont donc dessinés par l'app (`PopupMenu`) : panneau arrondi, survol doux,
  coche SVG sur l'élément choisi, flèches et Entrée au clavier, fermeture sur
  Échap ou dès que le focus part.

- **Les curseurs et la pastille de couleur sont lissés** : leurs cercles
  étaient tracés par Tk, sans antialiasing.

- **Espace démarre et arrête.** Sauf dans un champ où l'on écrit (recherche,
  glossaire) ; l'indication d'état le mentionne.

- **Cache d'images lié à la fenêtre.** Les images Tk mises en cache
  survivaient à la fenêtre qui les avait créées ; une seconde fenêtre dans le
  même processus plantait sur la première. Le cache se vide quand Tk change.

- `test_ui.py` : sections [26] à [31], et les réglages du test vont dans
  `_ui_check/`, jamais dans le `settings.json` de l'utilisateur.

## 2026-12-05 (8) — figer un mot n'oblige pas à oublier son audio

- **La politique d'affichage gardait deux décisions dans la même main.**
  `step()` renvoyait `trim = settled[-1].end` : dès qu'un mot était figé à
  l'écran, son audio était jeté du tampon. C'est ce que font LocalAgreement-2
  et AlignAtt tels qu'ils sont publiés, et pour une bonne raison dans leur
  contexte — re-décoder y coûte cher. Ici, non : l'encodeur de Whisper
  rembourre à 30 s quoi qu'on lui donne, donc un décodage coûte 289 ms plus
  **26 ms par seconde de tampon**. Garder deux secondes de plus coûte une
  cinquantaine de millisecondes.

  Les deux décisions sont désormais séparées par `keep_s` : le mot reste figé
  à l'écran, son audio reste dans le tampon comme contexte du décodage
  suivant. Les mots retenus reviennent forcément dans l'hypothèse suivante,
  donc ils y sont écartés, avec 20 ms de jeu pour absorber le tremblement des
  bornes de mots de Whisper.

- **Balayé sur 8 extraits × 3 essais entrelacés, contre le décodage
  hors-ligne.** Écart médian : **12,8 % sans rétention, 8,2 % à 1 s, 3,7 % à
  2 s.** Réécritures par mot 0,150 → 0,100. Aucun des huit extraits ne
  régresse, quatre tombent à 0 % d'écart, et un extrait difficile passe de
  95,5 % — un échec quasi total du modèle — à 29,5 %.

  **La latence d'affichage ne bouge pas** : 0,854 s sans rétention, 0,835 s
  avec. C'est le point important, et il tient à la façon dont cette
  application affiche : un mot est montré comme provisoire bien avant d'être
  figé, donc retarder le figement ne retarde pas la lecture. Le prix est de
  29 ms de décodage et 1,7 point d'occupation GPU.

  **Valeur retenue : 2 s.** Au-delà, 3 s mesure *pire* que 2 s en médiane et
  équivalent en moyenne : ces points ne sont pas distingués par ces données,
  et préférer 4 s serait relire le bruit.

- **Le tampon maximum baisse** au lieu de monter : 8,12 s avec rétention
  contre 9,48 s sans. Avec du contexte le décodeur fige plus régulièrement,
  donc il rogne plus souvent ; sans contexte il reste parfois bloqué sans rien
  figer, et le tampon s'emballe.

- **Ce que ça règle sur AlignAtt.** Le premier balayage lui coûtait 11 points
  de WER, mais son tampon tombait de 3,13 s à 1,64 s : figer tôt, c'était
  jeter l'audio tôt. À tampon tenu il remonte de 23,1 % à 15,0 % — **huit des
  onze points venaient de la famine du décodeur, pas de l'irréversibilité.**
  Il reste malgré tout dominé : 15,0 % et 10,8 % contre 8,3 % pour
  LocalAgreement-2 à rétention égale. La conclusion du 12e paragraphe de
  `RESEARCH.md` tient, mais pour la bonne raison cette fois.

- Section **[32]** du jeu de tests, 6 vérifications, dont celle qui épingle le
  non-figement en double — le seul endroit où ce mécanisme peut casser
  visiblement. **237 vérifications.**

## 2026-12-05 (7) — l'interface reprise point par point

- **Plus de barre de titre blanche.** C'était l'élément le plus voyant de
  l'écran. La solution n'est pas une barre dessinée à la main
  (`overrideredirect`), qui coûterait l'ancrage, le redimensionnement et
  l'aperçu de la barre des tâches : DWM permet de **repeindre la vraie barre**
  de Windows. Les trois fenêtres — principale, réglages, glossaire — la
  portent maintenant à la couleur du fond.

- **Les boutons ne sont plus crénelés.** Le canevas de Tk n'a aucun
  antialiasing, et les coins arrondis étaient peints en polygones pleins :
  l'escalier était inévitable. Ils sont désormais rendus par Pillow à
  **quatre fois la taille puis réduits**, et mis en cache par apparence. Les
  cartes en profitent aussi.

- **La palette ne crie plus, et elle dit quelle copie tourne.** Le dégradé
  orange-vers-rose était saturé à fond et se lisait comme un avertissement.
  L'accent est maintenant **rouge sourd pour la version stable, bleu pour la
  recherche**, dérivé du nom du dossier comme l'exécutable l'est déjà, avec
  sa complémentaire disponible pour les accents secondaires. Le survol passe
  de +13 % à +7 % de clarté.

- **Huit pastilles deviennent une.** Le choix de couleur du fond occupait un
  tiers de la barre pour une décision prise une fois. Un seul point l'ouvre
  désormais en **roue chromatique** (teinte en angle, saturation en rayon),
  dans un panneau sans cadre qui se ferme dès le choix fait. Les huit
  préréglages y restent sous la roue.

- **La liste des cours ressemble à une liste de conversations.** Un
  `tk.Listbox` ne sait ni arrondir une sélection, ni montrer un survol, ni
  tenir une seconde colonne discrète sur la même ligne. Les lignes sont
  maintenant dessinées : hauteur fixe, titre tronqué proprement, compte à
  droite en retrait, survol et sélection arrondis avec un filet d'accent. La
  taille y est fixe et compacte — suivre la taille de lecture la rendait
  énorme.

- **Plus aucune boîte de dialogue système.** `messagebox` ouvre une fenêtre
  blanche, carrée, dans une autre police : elle se lit comme si un autre
  programme parlait. Les cinq cas — suppression, cours occupé, échec,
  source manquante, ouverture impossible — passent par une carte intégrée,
  modale, avec la touche Échap et la touche Entrée câblées.

- **Le modèle se précharge.** Jusqu'ici Whisper se chargeait pendant le
  premier Démarrer : on appuyait, puis on attendait. Un bouton à côté du
  sélecteur le charge à l'avance et **annonce le temps que ça a pris** ; un
  verrou empêche un préchargement et un démarrage de récupérer les mêmes
  poids en même temps.

- **L'en-tête ne mentait plus qu'à moitié.** Il affichait encore `cours-live`
  en dur, faux depuis le renommage du dossier. Il suit `APP_NAME`, et le
  sous-titre annonce ce que fait le programme.

Sections `[24]` et `[25]` de `test_ui.py`, et la capture d'écran de contrôle
inclut maintenant le cadre de la fenêtre, puisque la barre de titre fait
partie de ce qui est jugé.

## 2026-12-05 (7 bis) — AlignAtt mesuré, et écarté

- **`streaming.py` sait maintenant tenir deux politiques d'affichage**, et
  `LocalAgreement-2` reste celle par défaut — non par conservatisme, mais
  parce qu'elle gagne à la mesure.

  Le contexte : l'équipe qui a publié LocalAgreement (ÚFAL, `whisper_streaming`)
  l'a elle-même dépréciée au profit d'AlignAtt. Il fallait donc vérifier.

- **Rejeu de 25 énoncés réels**, même audio, même décodeur, même cycle de
  0,65 s. Le retard est celui que vit le lecteur : combien de temps après
  qu'un mot a été prononcé il cesse d'être provisoire. La qualité est mesurée
  contre le décodage complet de l'énoncé.

  | politique | retard médian | WER |
  |---|---|---|
  | **agreement** | 1,01 s | **7,2 %** |
  | alignatt, marge 0,15 | 0,45 s | 31,9 % |
  | alignatt, marge 0,25 | 0,57 s | 18,5 % |
  | alignatt, marge 0,35 | 0,68 s | 14,0 % |
  | alignatt, marge 0,50 | 0,84 s | 12,3 % |
  | alignatt, marge 0,80 | 1,11 s | 10,3 % |

  AlignAtt est **dominé sur toute la courbe** : à chaque point il coûte plus
  de WER qu'il n'économise de retard, et à marge 0,80 il est même plus lent
  *et* moins bon. Il n'achète de la latence qu'en figeant des mots qui se
  révèlent faux ensuite — exactement ce que l'écriture animée rend visible.

- **Ce que ce résultat ne dit pas.** Il ne réfute pas l'AlignAtt publié. Ce
  que j'ai implémenté est un **substitut par horodatage** : figer les mots
  dont la fin tombe avant une marge. Le vrai AlignAtt regarde, à chaque pas de
  décodage, **sur quelle trame audio le jeton courant porte son attention** —
  un signal plus fin que des bornes de mots obtenues après coup par DTW et
  filtre médian, et dont on sait qu'elles sont approximatives au bord du
  tampon. Le substitut hérite donc de cette imprécision.

  Un essai fidèle demanderait de passer par `ctranslate2.models.Whisper.align()`
  et d'exploiter les paires (jeton, trame) brutes plutôt que les bornes de
  mots lissées. C'est noté comme piste, pas comme conclusion.

- Les deux politiques restent sélectionnables (`policy=`, `margin=`), parce
  que jeter le code jetterait aussi la possibilité de refaire la mesure.
  Section **[23]** du jeu de tests, 6 vérifications, dont une qui épingle la
  valeur par défaut pour qu'elle ne dérive pas par accident.
## 2026-12-05 (6) — un harnais de mesure, et le bug qu'il a trouvé

- **`bench.py` : rejouer un audio fixe et en sortir des chiffres
  comparables.** Jusqu'ici chaque mesure venait d'un script jetable, donc
  aucun chiffre n'était strictement comparable au précédent. Le harnais
  rejoue un extrait dans la boucle de transcription en **temps simulé
  fidèle** : pendant qu'un décodage tourne, l'audio continue d'arriver, et
  l'intervalle entre deux décodages est celui de `app.py` — la durée du
  décodage plus `STEP_S`. Une première version avançait l'horloge du seul
  temps de calcul : le tampon tombait à 0,8 s, Whisper y hallucinait, et
  l'écart mesuré doublait. Chaque run est stocké en JSON avec son commit, sa
  configuration et l'horloge GPU relevée aux deux bouts.

  Trois mesures par mot : **affichage** (le bon mot apparaît), **stabilisé**
  (la position cesse de bouger), **figement** (la politique le gèle). Plus un
  compte de **cycles de confirmation**, que l'horloge GPU ne peut pas
  déplacer, contrairement à toutes les durées.

- **`bench.py ab` : comparer sous la même horloge.** Deux runs séparés ne
  sont pas comparables en temps : entre deux mesures l'horloge est passée de
  1230 à 1515 MHz et le décodage médian de 334 à 281 ms, ce qui flattait le
  candidat d'environ 50 ms par cycle sans aucun rapport avec lui. Le mode A/B
  décode chaque extrait par toutes les variantes coup sur coup, en inversant
  l'ordre un essai sur deux.

- **Le jeu d'extraits est choisi par l'ASR, pas par l'énergie.** Deux des six
  premiers extraits étaient vides : un seuil d'énergie relatif sature sur une
  piste uniformément bruitée, toutes les fenêtres marquent 1,0, et l'égalité
  fait gagner la première — l'intro silencieuse. Le décodeur tranche
  désormais, et le critère compte les jetons **distincts** : compter le total
  récompensait l'hallucination, une fenêtre ayant gagné avec 223 mots pour 5
  distincts.

- **Corrigé — le direct affichait les hallucinations de Whisper.** `asr.py`
  filtre depuis toujours les phrases parasites du modèle (`请不吝点赞…`,
  « thanks for watching ») sur la ligne finale, mais `streaming.py` ne l'a
  jamais appelé. Le sous-titre en direct montrait donc le spam une seconde,
  puis le remplaçait sans bruit par la vraie phrase. Le harnais en a compté
  **cinq segments par replay de dix secondes** sur de l'audio chinois.

  Mesuré en A/B entrelacé sur 8 extraits × 3 essais : **mots repris 27,6 % →
  21,9 %**, réécritures par mot 0,35 → 0,27, p90 de figement 3,15 → 2,83 s.
  La latence médiane, elle, ne bouge pas (0,810 s contre 0,810 s) — le gain
  est de la stabilité, pas de la vitesse. Section `[24]` de `test_ui.py`.

- **Ce que la mesure apprend sur la latence.** Un décodage coûte
  **289 ms + 26 ms par seconde de tampon** : doubler le tampon de 2 à 4 s ne
  coûte que 52 ms, parce que l'encodeur de Whisper travaille sur une fenêtre
  de 30 s quoi qu'on lui donne. **Re-décoder tout le tampon est donc presque
  gratuit.** Ce que coûte LocalAgreement-2 n'est pas du calcul mais le cycle
  d'attente : affichage médian 0,85 s contre figement médian 1,91 s, soit
  environ **1,06 s passés à confirmer** un mot déjà correct à l'écran.

- **La recherche part sur `beta`.** `RESEARCH.md` et `bench_speaker.py`
  quittent `main`, qui ne porte plus que ce qui est livré. Les deux fichiers
  vivent sur la branche `beta`, et les renvois du README et de
  `ARCHITECTURE.md` y pointent.

## 2026-12-05 (5) — deux copies qu'on ne peut plus confondre

- **Le programme porte le nom de son dossier.** L'exécutable construit, la
  barre de titre et l'identité de la barre des tâches en découlent tous les
  trois, au lieu d'être écrits en dur sur `cours-live`. Une copie stable et
  une copie beta vivent côte à côte sur le bureau : deux fichiers nommés
  pareil étaient indistinguables à l'endroit précis où ça compte, le moment
  de lancer l'un des deux. Dériver le nom règle aussi le problème au merge,
  puisque les deux branches ne peuvent plus être en désaccord dessus.

  L'identité de la barre des tâches devient `cours-live.<nom-du-dossier>`, de
  sorte que Windows range les deux fenêtres sous des boutons séparés au lieu
  de les empiler.

  L'exécutable existant a simplement été renommé : c'est un démarreur, il
  trouve `app.py` par son propre dossier, aucune reconstruction nécessaire.

- **Séparation des deux versions.** `main` est la version fonctionnelle, dans
  `Transcription live`. `beta` est la version de recherche, dans son propre
  dossier. Les dossiers `models/` et `sessions/` de la copie stable sont des
  jonctions Windows vers ceux de la beta : un seul jeu de poids sur le disque,
  un seul historique de transcriptions.

- Section **[22]** du jeu de tests : 5 vérifications sur le nom dérivé.
  **220 vérifications.** Deux d'entre elles sont sensibles au temps et
  flanchent quand la machine est chargée (le fondu du texte, et le délai de
  réponse du détecteur de fin de phrase) : deux passages sur trois sont
  intégralement verts.

## 2026-12-05 — la fin de phrase, et ce qu'elle cachait

- **Le vrai défaut n'était pas la latence, c'était la taille de l'unité.** En
  relisant les 238 énoncés que le programme avait lui-même enregistrés :
  longueur médiane **54 mots**, **3 phrases par énoncé**, 72,7 % en
  contiennent deux ou plus. NLLB recevait donc trois phrases d'un coup — la
  cause directe des traductions lentes et bancales, puisqu'un jeton imposé
  coûte 35 ms et que la laisse de 12 est atteinte dès le premier tiers.

  Pire : la durée médiane d'un énoncé valait **exactement 20,0 s**, c'est-à-dire
  `max_speech_s`. **La règle des 900 ms ne fermait presque jamais** ; c'est la
  purge de sécurité qui découpait, en plein milieu d'un mot.

- **`audio.TurnDetector`** — Smart Turn v3.2 (Pipecat, BSD-2) : Whisper Tiny
  plus une couche linéaire, ~8 M paramètres, 8,68 Mo en int8, sur CPU. Il lit
  l'audio brut, pas une transcription, donc il entend la prosodie — ce qui
  distingue une phrase finie d'une respiration.

  Il tourne sur **son propre fil**. Le fil audio ne doit jamais bloquer (80 ms
  de travail y coûteraient des blocs perdus), et le fil worker est pris par
  Whisper jusqu'à 400 ms d'affilée, ce qui ferait arriver le verdict trop
  tard. Déclenché à 120 ms de silence, il répond avant les 300 ms.

- **Mesuré sur 62 minutes de cours réels**, contre le décodage complet
  (beam search, contexte entier) de chaque énoncé :

  | seuil | coupures | sur une fin de phrase | en plein milieu | fins attrapées |
  |---|---|---|---|---|
  | 0,50 | 244 | 79,9 % | 20,1 % | 77 % |
  | **0,95** | **193** | **88,6 %** | **11,4 %** | **68 %** |
  | 0,98 | 133 | 92,5 % | 7,5 % | 48 % |

  **0,95** par défaut : les deux erreurs ne sont pas symétriques. Une coupure
  à tort scinde une phrase et se voit dans la traduction ; une coupure
  manquée laisse simplement l'ancien comportement.

- **Effet sur les énoncés**, même audio, même code :

  | | énoncés | durée médiane | mots | phrases |
  |---|---|---|---|---|
  | avant (26,2 min) | 82 | 20,0 s | 55 | 3,52 |
  | **après** | 202 | **5,4 s** | **16** | **1,43** |
  | avant (36,1 min) | 103 | 20,0 s | 56 | 3,45 |
  | **après** | 284 | **4,3 s** | **13** | **1,40** |

  Coût : 19 s de CPU pour 26 min d'audio, **1,2 % du temps réel**, zéro VRAM.

- **Échoue ouvert** : sans le fichier de modèle, sans onnxruntime ou sans
  transformers, le détecteur ne déclenche jamais et les 900 ms reprennent la
  main. Le modèle vit dans `models/`, qui n'est pas versionné.

- *Deux erreurs de méthode, corrigées en route.* J'ai d'abord évalué Smart
  Turn **contre la règle des 900 ms**, et appelé « erreur » chacun de ses
  désaccords — alors que la règle est précisément ce qu'on soupçonnait d'être
  faux. On ne mesurait qu'un accord avec l'existant. Et j'avais annoncé
  184 ms d'inférence : mesure contaminée par les threads de `transformers`
  encore actifs ; au propre, **17 à 20 ms**.

  À noter aussi : avoir réfuté la ponctuation ne vaut que pour les décodages
  **partiels** d'un tampon qui grandit. Sur un décodage **complet**, elle est
  fiable — c'est ce qui en fait une référence d'évaluation valable ici.

- Section **[20b]** du jeu de tests : 9 vérifications, dont le gain de 608 ms
  mesuré sur le comportement réel du segmenteur.

## 2026-12-05 (4) — separer les voix : essaye, mesure, non livre

- **Erreur de ma part, corrigee partout.** `test_en.wav` et `test_zh.wav`
  sont a **22 050 Hz**, pas 16 000. Tous mes bancs d'essai les passaient a
  Whisper et a Silero comme du 16 kHz, donc ralentis d'un facteur 1,378 et
  transposes de six demi-tons vers le bas. Le jeu de tests reechantillonne
  desormais a la lecture. Consequences :

  - **Le glossaire : 5/13 sans, 11/13 avec**, et non 0/13 contre 7/13 comme
    annonce. Le gain reste net, et le point important est ailleurs : avec le
    glossaire le terme est correct **des 2,5 s d'audio au lieu de 4,6 s**,
    ce qui est la latence qui compte a la lecture.
  - **La porte vocale (chantier 1) tient au bon debit** : l'energie seule
    reste sourde a 5 dB de rapport signal/bruit (0 enonce), Silero entend
    toujours. Les cas d'impacts et de musique etaient synthetises a 16 kHz
    et n'etaient pas touches.

- **Separation des locuteurs : non livree.** Le modele CAM++ de 3D-Speaker
  (zh+en, 28 Mo, ONNX) a ete telecharge dans `models/speaker/` et mesure.

  | mesure | resultat |
  |---|---|
  | tours entiers (~4,3 s), homme/femme | meme voix 0,874 contre 0,255 — separable |
  | fenetres de 2 s | separable (0,573 contre 0,321) |
  | fenetres de 1 s ou moins | **recouvrement** ; a 0,5 s des locuteurs differents atteignent 1,000 |
  | frontiere, paire homme/femme | trouvee a **0,09 s** pres |
  | frontiere, deux voix feminines | **1,06 s d'erreur**, et la vraie frontiere est l'un des points les plus *semblables* |
  | temoin, une seule voix repetee | **faux creux** |
  | parole reelle (deux fichiers, deux personnes) | separable, mais marge mince : 0,708 contre 0,633 |
  | cout | 47 ms par empreinte avec `intra_op_num_threads=4`, contre 205 ms par defaut |

  Deux conclusions. **Couper a l'instant ou la voix change est hors de
  portee** : l'empreinte demande 2 s pour etre fiable, et a 2 s la fusion a
  deja eu lieu. **Apres coup, c'est precis entre genres et faux a l'interieur
  d'un genre** — or un mauvais decoupage est pire qu'une fusion, puisqu'il
  corrompt les deux moities pour le traducteur.

  Ce qui manque est du materiel honnete : ces voix venaient de la synthese
  vocale de Windows. **`bench_speaker.py`** est ajoute pour repondre en une
  commande des qu'un vrai extrait a deux voix existe :
  `python bench_speaker.py extrait.wav`.

- Les chiffres du glossaire sont corriges dans `asr.py`, `app.py`, le README
  et ARCHITECTURE.md. **206 verifications au vert.**

## 2026-12-05 (3) — ce que Python coutait vraiment

- **Mesure : le decodage est a 97,3 % du C++.** Chaque point d'entree
  CTranslate2 a ete chronometre a travers un mandataire. Par cycle :
  `encode` 788 ms, `generate` 120 ms, `align` 17 ms, et **26 ms** pour toute
  la colle Python et numpy, sur 951 ms de temps de paroi. Le fil audio, le
  seul vraiment temps reel, consomme **0,281 ms par bloc de 32 ms (0,9 %)**,
  dont 0,225 ms dans Silero. Reecrire le programme dans un autre langage
  viserait donc 2,7 % du probleme.

  *Fausse piste ecartee en route* : un premier profilage annonçait « 99,7 %
  Python ». C'etait un artefact — cProfile ne voit pas les appels pybind11
  comme des entrees distinctes, donc le temps passe dans le C++ de
  CTranslate2 etait impute a la fonction Python appelante.

- **`gc.freeze()` apres le chargement des modeles.** C'etait la seule
  latence que Python coutait reellement : une passe complete du
  ramasse-miettes parcourait les ~192 000 objets permanents des modeles en
  **38 ms**, un a-coup en pleine phrase pour rien, puisque aucun ne sera
  jamais libere. Apres le gel : **0,00 ms**. Les generations 0 et 1 ne
  coutaient deja rien.

- Section **[21]** du jeu de tests, et section **8 bis** de ARCHITECTURE.md.
  **206 verifications au vert.**

## 2026-12-05 (2) — un glossaire, et deux hypotheses tombees

- **Champ glossaire.** Une puce « Glossaire » ouvre une zone de saisie : un
  terme par ligne (noms de personnages, de lieux, jargon d'un cours). Les
  termes sont passes a Whisper en `hotwords`, qui penche vers eux quand le
  modele hesite. Applique **immediatement**, meme en pleine session, et garde
  dans `glossaire.txt` a cote du programme — un fichier texte ordinaire, pour
  qu'on puisse y coller une liste de personnages sans ouvrir l'application.

  Mesure, sur une phrase que le modele abime deja tout seul (« chain rule »
  sortant « Cha Rule », « chat », « Char-Rules ») : sur les fragments en
  direct, le terme est correct **0 fois sur 13 sans glossaire, 7 fois sur 13
  avec**. Cout : **+14 ms** par brouillon pour cinq termes, **+23 ms** pour
  soixante, contre ~450 ms pour le brouillon lui-meme.

  *Correction d'une mesure* : une premiere lecture annoncait +52 % et +88 %.
  Elle etait fausse — le GPU retombait a 210 MHz entre les rafales. Reprise en
  rafales continues (n=32 par cas), les ecarts reels sont ceux ci-dessus.

  *A savoir* : faster-whisper ignore `hotwords` quand `prefix` est fourni en
  meme temps. On ne passe jamais `prefix`.

- **Fin de phrase par la ponctuation : refute.** L'idee etait de fermer
  l'enonce apres 350 ms au lieu de 900 quand le texte courant finit par
  `. ? !`. Mesure : **24 decodages partiels sur 34 finissent par un point en
  pleine phrase**, y compris aux frontieres de mot. Whisper ponctue chaque
  fragment comme s'il etait complet. Le critere revenait donc a baisser
  `silence_ms` pour tout le monde, ce que les enumerations interdisent.
  **Non implemente.**

- **Fin de phrase par la prosodie : non conclu.** Le suiveur de F0 ecrit pour
  l'occasion rend des pentes a ±50 demi-tons par seconde, physiquement
  absurdes (une declination reelle fait −2 a −8). Avec deux fins de phrase
  dans le fichier d'essai, il n'y a rien a conclure. **Non implemente.**

- Section **[19]** du jeu de tests : 14 verifications sur le glossaire, dont
  l'arrivee effective sur les deux chemins de decodage. La porte vocale passe
  en **[20]**. **203 verifications au vert.**

## 2026-12-05 — une porte vocale devant Whisper

- **Le segmenteur ne decide plus a l'energie, mais a la voix.** Il ouvrait un
  enonce des que le niveau depassait son seuil, ce qui confond une voix et un
  bruit de meme force. Les deux pannes ont ete mesurees avant d'ecrire la
  moindre ligne, sur des signaux fabriques pour ca :

  | signal | avant (energie) | apres (Silero) |
  |---|---|---|
  | impacts (clavier, porte) | 12 enonces, 13,4 s | **0** |
  | musique de fond | 0 | 0 |
  | bruit puis parole | 2 enonces, 10,4 s (dont 6 s de musique) | **1 enonce, 4,3 s** |
  | parole + souffle a 5 dB | **0 — sourd** | **1 enonce, 4,4 s** |
  | parole propre | 1 enonce, 4,4 s | 1 enonce, 4,4 s |

  Le cas du souffle est le plus instructif, et contredit ce que j'avais
  suppose au depart : un bruit stationnaire n'ouvre pas d'enonce, puisque le
  plancher s'y adapte. Le seuil monte **avec** le plancher, et a 5 dB de
  rapport signal/bruit c'est la parole elle-meme qui ne l'atteint plus. Le
  programme devenait muet exactement quand on avait besoin de lui.

- **Comment la porte est branchee.** `audio.SpeechGate` pilote le modele
  Silero deja livre avec faster-whisper, mais **trame par trame** : 512
  echantillons (32 ms), l'etat recurrent `h`/`c` conserve d'un appel au
  suivant, et les 64 echantillons de contexte que le modele attend. Un bloc
  coute donc un seul passage et rien n'est jamais recalcule — **0,107 ms par
  trame de 32 ms, soit 0,34 % du temps reel**. Le wrapper fourni remet `h` et
  `c` a zero a chaque appel ; il fallait donc attaquer la session ONNX
  directement.

  Hysteresis 0,5 pour ouvrir, 0,35 pour fermer, afin qu'une respiration ne
  coupe pas une phrase. Le pre-roll, `silence_ms`, `min_speech_ms` et
  `max_speech_s` sont inchanges : seule la decision « est-ce de la voix »
  change de main.

- **Elle echoue ouverte.** Sans onnxruntime ou sans le modele, tout bloc
  compte comme de la parole et l'ancien test d'energie reprend la main.
  Devenir sourd serait une panne plus grave que d'etre bavard.

- *Reserve honnete* : sur ces enonces de bruit, Whisper n'avait de toute facon
  rien ecrit — les filtres de sortie les attrapaient. Ce qui est demontre ici,
  c'est du calcul GPU gaspille et une segmentation cassee, pas encore une
  hallucination de texte supprimee. Et a 5 dB le texte reste abime (« shine
  home » pour « Chain Rule ») : ca, c'est Whisper qui souffre du souffle, pas
  le segmenteur.

- Section **[19]** du jeu de tests : 9 verifications, dont l'avant/apres sur
  les impacts et sur le souffle, et le cout d'une trame. **190 verifications
  au vert.**

## 2026-12-04 — supprimer un cours depuis l'onglet, et un logo

- **Un cours se supprime depuis l'onglet Transcriptions**, par un bouton
  corbeille a cote de « Dossier ». Il part a la **corbeille de Windows**, pas
  dans le vide : une suppression par erreur se rattrape. L'appel passe par
  `SHFileOperationW` avec `FOF_ALLOWUNDO`.

  *Piege rencontre* : la structure `SHFILEOPSTRUCTW` ne doit **pas** etre
  empaquetee. Les trois dispositions ont ete essayees avant d'ecrire quoi que
  ce soit — `_pack_ = 1` aligne mal les champs en 64 bits et l'appel part en
  violation d'acces, tandis que la disposition normale rend 0 et le dossier
  arrive bien dans la corbeille.

  Deux garde-fous : le cours en cours de transcription ne peut pas etre
  supprime sous la session qui ecrit dedans, et la demande de confirmation
  annonce la corbeille plutot qu'une disparition. Apres coup, la vue se cale
  sur le cours voisin au lieu de sauter au plus recent.

- **Le programme a un logo.** Il n'en avait aucun et portait la plume de Tk.
  L'image est recadree sur ses propres bords (la transparence du PNG donne la
  boite exacte), centree sur un carre avec un peu d'air pour que les oreilles
  ne touchent pas le bord, et gravee en `assets/logo.ico` aux sept tailles que
  Windows reclame, de 16 a 256 px. `iconbitmap(default=...)` la pose sur la
  fenetre **et** sur les fenetres filles — bandeau, reglages. Le build de
  l'executable la reprend quand le fichier est la.

- **Correction du meme jour : le logo ne s'affichait pas.** `iconbitmap` avait
  ete appele avec le seul `default=`, ce qui n'habille pas la fenetre deja
  ouverte — interroge avec `WM_GETICON`, la fenetre repondait **0** sur ses
  trois emplacements et gardait l'icone de classe de Tk. Il faut nommer le
  fichier **sans** `default=` pour cette fenetre, et **avec** pour les
  suivantes. Mesure avant et apres :

  | | SMALL | BIG | SMALL2 |
  |---|---|---|---|
  | `iconbitmap(default=)` seul | 0 | 0 | 0 |
  | `iconbitmap(fichier)` | 0x12cd0d23 | 0x12cd0d23 | 0x12cd0d23 |

  Deuxieme cause, independante : le processus n'avait **aucune identite**
  declaree aupres du shell (`GetCurrentProcessExplicitAppUserModelID` rendait
  0x80004005). Windows rangeait alors la fenetre sous son executable hote et
  montrait l'icone de `pythonw.exe` — d'ou l'icone de fichier Python a cote de
  la fenetre, quoi que porte celle-ci. `SetCurrentProcessExplicitAppUserModelID`
  est maintenant appele avant toute fenetre.

  `default=` ne descend pas non plus dans les fenetres filles (une fille
  repondait 0 elle aussi), d'ou `widgets.apply_icon`, applique a la fenetre de
  reglages. Le bandeau de sous-titres, lui, est sans bordure : il n'a ni barre
  de titre ni entree dans la barre des taches, donc rien a habiller.

- `test_ui.py` gagne une section [18] : 10 verifications, dont le parcours
  complet de la suppression (protege, refuse, accepte) avec `messagebox`
  remplace par un double, pour que la suite tourne sans boite de dialogue.
  **177 OK.** Elle met un petit dossier de test a la corbeille a chaque
  passage : c'est le seul moyen d'eprouver reellement l'appel systeme.

## 2026-12-03 — la traduction cesse d'etre bridee par la quantification, onde sonore, texte immediat

- **Le modele de traduction tourne en `float16` et non plus en `int8_float16`.**
  Contre-intuitif : la quantification est censee accelerer. Mesure cote a cote
  dans un meme processus, sur cette RTX 3070 Ti portable, c'est l'inverse —
  dequantifier coute plus que le calcul etroit ne rapporte.

  | plancher d'un brouillon | avec 21 jetons forces |
  |---|---|
  | `int8_float16` : 452 ms | 1178 ms |
  | `float16` : **167 ms** | **909 ms** |

  Les poids restent quantifies dans `model.bin`, donc rien ne change a la
  sortie et il n'y a pas de reconversion a faire : seul le calcul change.
  `test_translate.py` echouait (pire cas 726 ms, au-dela du cycle de 650 ms) ;
  il passe. Le rapport **2,7x** est le chiffre a retenir : la valeur absolue
  varie de 142 a 594 ms selon l'etat du GPU, et ne vaut rien sans un
  `nvidia-smi` prealable.

- **Le cout d'un brouillon suit une loi, maintenant documentee.**
  Environ **167 ms + 35 ms par jeton deja affiche**. La longueur de la *source*
  n'y change rien (321 ms a 3 mots, 478 ms a 32) et le nombre de faisceaux
  presque rien (983 ms a 1, 1148 ms a 4). C'est le prefixe impose qui coute :
  chaque image refait marcher le decodeur sur toute la traduction deja lue. La
  consequence se voit a l'oeil — une phrase longue decroche de plus en plus,
  les brouillons passant de 650 ms a 1,9 s d'intervalle.

- **Tentative de prefixe glissant : annulee.** Garder six mots de prefixe et
  rogner la source en proportion bornait bien le cout, mais la conversion
  « mots francais → mots source » est trop grossiere : le modele retraduisait
  le recouvrement. Resultat sur une phrase de 45 mots — des propositions
  repetees, un « systeme de chaine » invente, et la fin de la phrase jamais
  traduite. Pire que lent, donc retire. Le vrai correctif demande un alignement
  source/cible, pas une regle de trois.

- **Le niveau sonore est une onde, plus une barre.** `audio.Segmenter` ne
  publiait qu'un RMS ; il garde desormais les 1024 derniers echantillons
  (64 ms), ce qu'une forme d'onde exige. Le nouveau `widgets.Wave` les dessine
  en 30 colonnes symetriques, avec un gain automatique a decroissance lente —
  sans lui la parole, autour de 0,02 RMS sur une echelle qui va a 1,0, serait
  une ligne plate. Un clic passe au **spectre** : fenetre de Hann, FFT reelle,
  bandes espacees logarithmiquement. Silence, voix et musique se distinguent
  enfin d'un coup d'oeil, et une entree morte ne ressemble plus a une barre
  simplement eteinte.

- **Le texte apparait des qu'il est decode, et monte depuis le fond.**
  La vitesse d'ecriture passe de 5 a 10 sur 10 : 110 ms au lieu de 420. Ce que
  le typewriter achetait en temps de lecture, un **fondu** le rend maintenant
  sans rien retenir — Tk n'ayant pas d'opacite sur du texte, il interpole la
  couleur depuis celle du fond sur 170 ms. Une rafale etalee sur plusieurs
  images s'eclaircit d'un bloc plutot que par bandes, et le fondu est coupe au
  droit du texte provisoire, dont la couleur d'arrivee n'est pas la meme.
  Le bandeau d'ecran n'est pas touche.

- `test_ui.py` gagne une section [17] : 12 verifications sur l'onde, le
  spectre, le gain apres un pic, le fondu et la vitesse par defaut. 165 OK.

- **Demarrer n'enregistre plus l'audio.** `audio.wav` n'est plus ecrit a cote
  de la transcription : transcrire n'est pas une raison de garder sur disque
  l'enregistrement d'un cours, d'un film ou d'une conversation. `RECORD_AUDIO`
  dans `app.py` suffit a le reactiver, `Recorder` acceptant deja `None`.

- **L'ecriture animee perd son bouton.** Elle est permanente, donc un
  interrupteur toujours arme ne faisait que prendre de la place. La variable
  reste en place comme commutateur interne.

- **Valeurs par defaut, choisies a l'usage** : texte du bandeau **12 px**,
  largeur **42 %**, opacite **70 %**, vitesse d'ecriture **2** sur 10. Cette
  derniere revient sur l'apparition immediate reglee le meme jour : le fondu
  absorbant deja la rafale, la revelation peut se permettre d'etre lente.
  Un test de largeur du bandeau supposait l'ancien 76 % et comparait dans un
  seul sens ; il teste maintenant les deux. 167 OK.

## 2026-11-08 — la traduction continue au lieu de recommencer, onglet transcriptions

- **Le décodeur reçoit la traduction déjà affichée et n'écrit que la suite.**
  CTranslate2 accepte un *préfixe de sortie imposé* ; il ne contenait jusqu'ici
  que le jeton de langue. Il porte maintenant le français déjà lu. Deux
  conséquences : le modèle ne *peut plus* contredire l'écran — se contredire
  cesse d'être quelque chose à détecter et à filtrer — et il n'a plus que
  3 à 15 jetons à produire au lieu de la phrase entière.
  Mesuré sur cinq phrases : pire latence **1101 ms → 465 ms**, premiers mots à
  l'écran **+0,9 à +1,3 s** après le début de la phrase (jusqu'à +8,2 s avant),
  une image toutes les 0,35 à 1,4 s, et **0 caractère repris** — contre 112
  avec l'accord à trois brouillons, et 1880 avec le brouillon brut.
  L'attente de confirmation disparaît donc complètement, elle n'a plus d'objet.
  *Deux garde-fous, mesurés eux aussi* : l'affiché ne doit jamais devancer ce
  qui a été dit, sans quoi le décodeur est forcé de défendre des mots qu'il a
  inventés et part en boucle (« la fonction extérieure à la fonction
  extérieur ») ; et un brouillon a deux faisceaux au lieu d'un, 84 ms de plus
  pour un français nettement meilleur, abordable justement parce qu'il n'y a
  que quelques jetons à décoder.
- **Un brouillon en retard d'une phrase ne contamine plus la suivante.** Un
  brouillon lancé avant la fin d'une phrase ne peut se terminer qu'après ;
  il écrasait le texte publié, et la phrase suivante était forcée de continuer
  la traduction de la précédente — le deuxième sous-titre s'ouvrait sur les
  mots du premier. Visible dès la première mesure : « La dérivée d'une fonction
  composite est un cas où vous deviez être prudent… ». Un brouillon porte
  désormais le numéro de sa phrase et est jeté si elle est terminée.
- **La transcription n'en souffre pas**, vérifié sur le même audio :
  233 ms de moyenne par décodage avec la traduction activée.
  *Au passage* : une série de mesures à 628–1242 ms n'était pas une
  régression mais un processus de test précédent qui tenait encore le GPU à
  100 %. Une mesure de latence sur cette machine ne vaut rien sans vérifier
  d'abord que le GPU est libre — `nvidia-smi` le dit en une ligne.
- **Onglet Transcriptions** (`archive.py`), à la place du bouton qui ouvrait
  l'explorateur. Les cours sont listés du plus récent au plus ancien avec leur
  nombre de phrases, relus dans la mise en page des volets — heure en gris,
  original, traduction dessous, pinyin au-dessus du chinois — et non plus en
  Markdown brut. Le champ de recherche traverse **tous** les cours, pas
  seulement celui qui est ouvert, et ne garde que les phrases trouvées. Le
  bouton « Dossier » reste là pour qui veut les fichiers. Les trois affichages
  — volets, paroles, transcriptions — sont exclusifs : en ouvrir un referme
  celui qui était là.
- **`cours-live.exe` ne démarrait plus rien.** Il sortait en code 0 sans un
  mot. Un journal d'erreur ajouté au lanceur (`COURS_LIVE_DEBUG=1` écrit
  `launcher.log`) a donné la cause en une ligne : PyInstaller pointe
  `TCL_LIBRARY` vers le dossier temporaire où il se déballe, l'app héritait de
  la variable, et Tk mourait au démarrage sur « Can't find a usable init.tcl ».
  Le lanceur retire maintenant du décor les variables que le paquet pose
  (`TCL_LIBRARY`, `TK_LIBRARY`, `PYTHONHOME`, `PYTHONPATH`…) et rend aux
  autres la valeur que PyInstaller avait mise de côté sous `<NOM>_ORIG`.
  L'exe est reconstruit.
- Tests : 153 vérifications dans `test_ui.py`, dont la lecture d'un
  `transcription.md`, la recherche, l'exclusivité des trois affichages et le
  brouillon en retard d'une phrase.

## 2026-11-06 (4) — la traduction cesse de se réécrire

- **Le volet de traduction empilait les images de l'animation.** Ce que l'on
  prenait pour une hallucination du modèle — « t, sans vous étonner de vSi vous
  êtes un vieil homme, vous devez aussi faire de moi un travail prudent, sans
  vous étonner de voirSi vous êtes… » — était trois images successives de la
  même phrase collées bout à bout. Reproduit sans charger le modèle.
  *Cause* : la position d'écriture était gardée dans une chaîne d'index Tk, et
  sa toute première utilisation la détruisait. `delete(index, "end")` pris en
  début de ligne vide avale le saut de ligne de la ligne précédente ; la ligne
  visée cesse d'exister, Tk rabat l'index périmé sur la fin du texte, et dès
  lors le `delete` ne supprime plus rien tandis que l'`insert` ajoute à la
  suite. Mesuré : après l'insertion du cartouche, `end = 4.0` et l'ancre
  vaut `3.0` ; après le premier `delete`, `end = 3.0` et l'ancre ne désigne
  plus rien. Deux **marques** Tk à gravité gauche remplacent les deux index.
  Le volet transcription n'était pas touché parce que son ancre tombe en
  milieu de ligne (`2.7`), où rien ne la détruit.
- **Les brouillons de traduction ne sont plus publiés tels quels.** Un
  sous-titre est illisible non parce qu'il arrive tard mais parce qu'il change
  après qu'on l'a lu. Le texte à l'écran n'est donc plus que *prolongé* ; un
  brouillon qui le contredit est ignoré jusqu'à ce que trois brouillons de
  suite disent la même chose — à ce stade c'est l'avis réfléchi du modèle et
  non du bruit, et la correction passe.
  Mesuré sur cinq phrases et cinquante brouillons, en caractères repris d'une
  image à la suivante : **1880 avant, 112 après — dix-sept fois moins**, et
  49 des 113 mots de la traduction définitive sont affichés pendant que la
  phrase se dit. Sur l'audio de `test_live.py`, le nombre de réécritures du
  sous-titre tombe de 14 à 4 pour le même enregistrement, sans un seul recul
  du texte déjà acquis.
  *Deux pièges du modèle, mesurés eux aussi* : NLLB répond toujours une phrase
  complète, donc un fragment revient arrondi d'une proposition et d'un point
  que l'orateur n'a pas encore dits — cette ponctuation finale et le dernier
  mot sont retirés ; et sous trois mots (six caractères en chinois) il n'y a
  rien à traduire, 今天我们 (« aujourd'hui nous ») revenait en « Aujourd'hui,
  nous sommes à la hauteur. », donc rien n'est demandé avant ce seuil.
  Les politiques écartées, sur les mêmes brouillons : préfixe commun à deux
  brouillons seulement, 1729 caractères ; prolongement sans correction
  possible, 112 mais le texte se fige dès que le modèle révise son début
  (33 mots montrés au lieu de 49) ; correction acceptée à deux, 249.
- **Vue paroles : la colonne ne sursaute plus.** La saccade ne venait pas du
  glissement mais de l'écriture. Les lignes vides sous la phrase en cours
  étaient supprimées et réécrites à *chaque* image, et retirées pour de bon à
  la fin de chaque phrase : le document raccourcissait d'un écran, Tk rabattait
  le défilement sur ce qui restait, et la colonne faisait un bond de 141 à
  220 px. Elles sont maintenant permanentes, et les blocs s'insèrent au-dessus
  grâce à une troisième marque à gravité droite. Le pas d'une image est en
  outre plafonné à 24 px, au lieu de 28 % de la distance restante — ce qui
  faisait 110 px sur la première image après l'ouverture d'un bloc.
  Mesuré, sur cinq phrases et 521 images : **pas maximal 220 px avant, 24 px
  après, et zéro changement de sens** (il y en avait cinq à neuf).
- Réglages du bandeau laissés tels quels, sur demande.
- Tests : 121 vérifications dans `test_ui.py`, dont la nouvelle politique de
  publication (prolongement, correction tenue, fragments trop courts) ;
  `test_live.py --translate fr` sur audio réel, 0 recul, 15 décodages à
  212 ms de moyenne.
  *Au passage*, trois vérifications de la vue paroles désignaient des lignes
  par leur numéro ; elles interrogent désormais l'étendue des étiquettes, ce
  qui ne dépend plus de l'endroit où le bloc se trouve.

## 2026-11-06 (3) — traduction pendant la phrase, pinyin, vue paroles, petite fenêtre

- **La traduction n'attend plus la fin de la phrase.** Un brouillon est demandé à
  chaque avancée de la transcription, dans son propre fil ; en clair ce sur quoi
  deux brouillons successifs s'accordent, en gris la fin qui bouge encore — le
  contrat déjà utilisé pour la transcription. À la fin de la phrase, une dernière
  passe en faisceau remplace le brouillon, et c'est elle qui part dans le `.md`.
  Mesuré sur un cours réel : **un brouillon toutes les 0,9 s**, version définitive
  **0,1 à 0,5 s** après le point final, sans rien coûter à la transcription
  (15 décodages, 200 ms de moyenne, avec comme sans traduction).
  NLLB ne traduit pas en continu : chaque appel redécode toute la sortie. D'où le
  fil séparé, qui ne garde qu'**un seul brouillon en attente** et jette ceux qu'il
  n'a pas eu le temps de traiter, tandis que les phrases terminées passent par une
  file où rien ne se perd.
- **Traducteur sur CTranslate2** (le moteur de faster-whisper), via
  `ct2-transformers-converter`. Une demi-phrase passe de 510 ms à **45–110 ms**,
  une phrase entière de 1 540–2 380 ms à **200–650 ms** : c'est ce qui rend le
  point précédent possible. Le chargement tombe aussi de 65 s à 17 s. Sans le
  modèle converti, l'app retombe sur transformers.
  *Deux pièges* : CTranslate2 cherche `cublas64_12.dll` sur le chemin de recherche
  des DLL, donc `cuda_fix.enable()` qui n'était appelé que par `asr.py` doit l'être
  ici aussi ; et un décodage glouton de demi-phrase émet `<unk>` et `</s>`, qui
  sans `skip_special_tokens` s'écrivaient tels quels dans les sous-titres.
- **Pinyin** au-dessus de toute ligne chinoise — transcription d'un cours chinois
  comme traduction *vers* le chinois — dans la fenêtre, la vue paroles et le
  bandeau. Les kana distinguent le japonais du chinois, qui s'écrivent tous deux
  en caractères han, donc une phrase japonaise n'en reçoit pas. C'est une ligne à
  part et non un vrai ruby : un widget texte Tk ne sait pas empiler deux textes.
- **Vue paroles** (`lyrics.py`) : une colonne centrée, phrase en cours au tiers de
  la hauteur en gros et en clair, précédentes qui remontent en s'estompant,
  défilement glissé. Chip pour basculer ; les deux volets restent à un clic.
  *Quatre obstacles de Tk, tous diagnostiqués à la mesure* : (1) le `-pady` d'un
  widget texte n'est pas de l'espace défilable mais un encart qui **rogne** la zone
  d'affichage — réglé à deux cinquièmes de la hauteur, il ne restait presque rien à
  voir ; l'air sous la dernière phrase est fait de lignes vides ; (2) `dlineinfo`
  répond `None` pour une ligne hors champ, ce qui est l'état normal juste après une
  écriture, et abandonner là laissait la colonne vide ; (3) un index pris avant une
  modification ne pointe plus au même endroit après, et `delete` jusqu'à `end`
  avale le saut de ligne précédent — d'où un bloc collé à la fin du précédent, et
  le passage à une **marque** Tk recréant son saut de ligne à chaque passe ;
  (4) `count ypixels` est borné à la hauteur du widget, donc s'en servir pour
  décider où placer le bloc rebouclait sur le défilement : la décision se prend
  maintenant une fois par bloc, avec 40 px d'hystérésis.
- **Petite fenêtre.** La limite passe de 880 × 480 à **340 × 220**. Sous 820 × 430
  la carte de réglages laisse la place à une barre de quatre boutons ; sous 680 px
  de large les deux volets s'empilent ; la vue paroles réduit sa taille de texte
  pour qu'une phrase entière tienne. **Ctrl + molette** change la taille partout,
  y compris quand les chips `A−` / `A+` sont masqués.
- Le `.md` d'une phrase n'est plus écrit à sa fin mais quand sa traduction arrive,
  avec un garde-fou de 6 s si le traducteur ne répond pas : sinon la ligne serait
  enregistrée sans sa traduction.
- Tests : `test_translate.py` (vitesse, propreté des sorties, trois langues
  d'arrivée, fil en direct), `test_live.py --translate fr` qui chronomètre les
  brouillons et les versions définitives, et trois sections de plus dans
  `test_ui.py` — 75 vérifications au total.
  *Au passage* : `test_live.py` lançait le son pendant le chargement du traducteur,
  si bien que le fichier était fini avant que la boucle n'écoute. Zéro mise à jour
  en direct, ce qui ressemblait à une régression de la transcription et n'était
  qu'un défaut du test.

## 2026-11-06 (2) — lanceur .exe, écriture animée, fond réactif, trois langues d'arrivée

Le projet déménage : tout tient maintenant dans `Desktop\Live transcript`, les
transcriptions comprises (`sessions/` est à côté de `app.py`).

- **`cours-live.exe`** — un lanceur de 12 Mo à double-cliquer, construit par
  `python launcher.py --build`. Il ouvre `app.py` avec le Python de ce PC, sans
  fenêtre de console derrière. Ce n'est pas un paquet autonome : un vrai `.exe`
  embarquant torch, CTranslate2 et les DLL CUDA pèserait 5 à 7 Go et serait à
  reconstruire à chaque modification.
  *Piège rencontré* : un exécutable PyInstaller en mode fenêtré n'a pas de
  descripteurs standard valides, et `subprocess.Popen` les hérite tant qu'on ne
  les nomme pas — sans `stdin/stdout/stderr=DEVNULL`, le lancement échouait en
  silence sur « handle invalide ». La version console marchait, pas l'autre.
- **Traduction vers le français, l'anglais ou le chinois.** NLLB-200 est un seul
  modèle multilingue : changer de cible ne change que le token imposé au premier
  pas de décodage, donc rien à recharger. Le titre du volet de droite suit la
  langue choisie, et traduire une langue vers elle-même renvoie désormais une
  chaîne vide (au lieu de recopier la phrase) — l'app prévient au démarrage.
- **Écriture animée** (`widgets.Typewriter`). Whisper rend un paquet de plusieurs
  mots tous les 650 ms ; affiché tel quel le texte arrive par blocs. Le paquet est
  maintenant étalé lettre à lettre sur les quelques centaines de millisecondes
  suivantes, à un rythme qui accélère avec le retard : le texte n'est jamais en
  retard de plus que le délai réglé, quelle que soit la taille du paquet.
  La reprise après correction est ancrée sur le **préfixe commun** de l'ancienne
  et de la nouvelle cible : quand Whisper se ravise, seule la fin se réécrit,
  jamais la phrase entière. Un curseur « Vitesse d'écriture » (1 à 10) et un chip
  pour tout couper. La fenêtre et le bandeau sont peints par la même machine à
  écrire, donc ils restent synchrones.
- **Fond quadrillé réactif** (`widgets.SquareBg`), d'après l'effet demandé :
  quadrillage de 48 px, case survolée allumée, une voisine sur deux qui flashe et
  s'éteint en une demi-seconde, halo de 400 px qui suit le curseur. Huit pastilles
  de couleur pour changer la teinte à chaud, **vert par défaut**.
  *Trois obstacles de Tk* : (1) aucun canal alpha, donc chaque « opacité » est une
  couleur mélangée au fond, et le halo est une pile d'ovales pleins gardés **sous**
  les lignes du quadrillage — peints au-dessus ils l'effaçaient au lieu de le
  faire briller ; (2) un canvas ne voit le pointeur que là où aucun enfant ne le
  couvre, donc le halo mourait dès qu'il touchait une carte : la liaison `<Motion>`
  est posée sur le toplevel, qui est dans les `bindtags` de tous ses descendants ;
  (3) un `Frame` est opaque, donc toute la mise en page passe de `pack` à `place`
  et les textes libres (titre, légendes, barre d'état) sont des éléments de canvas
  et non des `Label`, sinon ils auraient peint un rectangle plein sur le quadrillage.
- **Le bandeau se redimensionne à la souris**, comme une fenêtre : bords gauche et
  droit pour la largeur, bord du haut ou du bas pour la taille du texte, coins pour
  les deux. La hauteur appartient au texte — elle se cale sur ce qu'il y a à
  afficher — donc tirer le bord du bas grossit le texte plutôt que d'ajouter du
  vide. Le curseur change de forme sur chaque bord, et les réglages ouverts suivent
  le geste en direct (`SubtitleOverlay.on_change`).
- Renommages dans la rangée de chips pour qu'elle tienne sur une ligne, et repli
  automatique du groupe de droite sur une seconde ligne quand la fenêtre est étroite.
- Tests : quatre sections de plus dans `test_ui.py` (écriture animée, redimensionnement
  à la souris, langues d'arrivée, fond quadrillé), 55 vérifications au total.

## 2026-11-06 — bandeau réglable, transcription et traduction côte à côte

Retours d'usage après les premiers tests : rien de cassé, mais le bandeau n'était pas
réglable et la mise en page mélangeait les deux langues.

- **Deux volets dans la fenêtre** : transcription à gauche, français à droite, chaque
  phrase horodatée des deux côtés. Le volet droit n'apparaît que si la traduction est
  active. La case « Texte original » disparaît, elle n'a plus d'objet — l'original est
  toujours visible, dans son propre volet.
  Le chip « Traduire en français » est verrouillé pendant une session : le traducteur
  est chargé une fois au démarrage, le cocher en cours de route n'aurait rien traduit.
- **Le bandeau a deux emplacements** — petite ligne grisée en haut, grande ligne claire
  en bas — et trois modes : `Transcription`, `Traduction`, `Les deux`. En mode double,
  on choisit laquelle des deux occupe la grande ligne.
- **Fenêtre de réglages** (`SettingsWindow`, bouton ⚙ ou clic droit sur le bandeau) :
  contenu, ligne principale, taille 14–56 px, largeur 30–100 %, opacité 30–100 %,
  lignes max 1–4, position haut/bas, phrase précédente. Tout s'applique pendant qu'on
  bouge le curseur, et les réglages survivent à une fermeture du bandeau.
- **Le bandeau ne tremble plus** : sa hauteur ne peut que croître pendant qu'une phrase
  se construit, et ne redescend qu'à la fin de la phrase. Avant, chaque mot ajouté ou
  retiré pouvait la faire osciller d'une ligne.
- **Texte rogné en bas du bandeau (bug)** : la hauteur réservait `linespace + 5` par
  ligne, ce qui suffit pour `spacing1 + spacing3` mais pas pour les jambages du gras —
  la dernière ligne était coupée en deux. Marge portée à 8 par ligne, plus 8 au total.
  `test_ui.py` vérifie maintenant avec `dlineinfo` qu'aucune ligne ne déborde, à 18,
  28, 40 et 52 px.
- **Sliders redessinés** (`widgets.Slider`) : `tk.Scale` peint sa poignée avec la
  couleur de fond du widget, donc sur un panneau sombre elle était invisible, et
  `ttk.Scale` ignore les couleurs sous Windows. Ajout aussi de `widgets.Segmented`,
  un groupe de pilules à choix unique.

## 2026-11-05 (5) — japonais, sous-titres sur l'écran, interface refaite

- **Japonais ajouté** (`ja`), sélectionnable et votable en `Auto` au même titre que
  l'anglais et le chinois ; NLLB le traduit déjà (`jpn_Jpan`).
  Trois corrections étaient nécessaires pour que ce soit lisible :
  - `streaming._join` insérait une espace entre chaque token, et Whisper rend le
    japonais token par token : `今日 は 微分 を 勉強 し ます`. La jonction ne met
    plus d'espace dès qu'un des deux côtés est un caractère CJK, d'où
    `今日は微分を勉強します`. Même règle pour le texte provisoire à l'écran et dans
    le bandeau (`streaming.separator`).
  - `tk.Text` en `wrap="word"` ne coupe **qu'aux espaces** : une phrase japonaise,
    qui n'en a aucune, sortait tout droit du bandeau sans jamais revenir à la ligne.
    Le wrap bascule maintenant sur `"char"` dès qu'il y a du CJK.
  - Filtre anti-hallucination : ajout des formules de fin de vidéo que Whisper
    invente en japonais (`ご視聴ありがとうございました`, `チャンネル登録を…`) et
    extension du test de caractère répété, qui ne couvrait que le chinois.
- **Sous-titres sur l'écran** ([overlay.py](overlay.py)) : bandeau sans cadre, toujours
  au-dessus de tout, posé en bas de l'écran. Déplaçable à la souris, clic droit pour le
  menu, Ctrl+molette pour la taille. Phrase précédente en petit grisé, phrase en cours
  en clair avec sa queue provisoire en gris. Sous Windows les coins arrondis sont
  réellement transparents (`-transparentcolor`), donc la vidéo se voit à travers.
  La hauteur se cale sur le texte : un bandeau fixe laissait une bande noire morte
  sous un sous-titre d'une ligne, pile sur l'image qu'on veut voir.
- **La case « Mode direct » disparaît** : le direct est le seul mode. `_loop_blocks`
  et `_handle`, qui décodaient une phrase entière d'un coup, sont supprimés.
- **Interface refaite** dans le style de la feuille CSS fournie par l'utilisateur :
  fond `#050507`, cartes arrondies, texte crème `#f3efe8`, dégradé orange→rose.
  Tk ne sait dessiner ni coin arrondi, ni dégradé, ni ombre, et ttk ignore la plupart
  des couleurs sur Windows ; [widgets.py](widgets.py) peint donc chaque contrôle sur
  un Canvas — dégradé en colonnes de lignes 1 px, coins **creusés** en repeignant des
  quartiers à la couleur du fond. D'où le `page` obligatoire sur chaque widget.
  `ttk.Combobox` est remplacé par un `Select` en pilule à menu, qui garde la petite API
  de la combobox (`["values"]`, `current()`, `get()`, `configure(state=…)`) pour ne pas
  contaminer le reste du code.

Trois bugs trouvés en test pendant cette refonte :

- `Pill` stockait sa largeur dans `self._w` — qui est le **chemin Tcl interne** de tout
  widget tkinter. Toute reconfiguration partait alors en `invalid command name "330"`.
- `tk.Text.count(…, "ypixels")` est plafonné à la hauteur courante du widget : il
  répondait « une ligne » quoi qu'il contienne, donc le bandeau ne pouvait jamais
  grandir pour afficher ce qu'il mesurait. La hauteur est maintenant calculée avec les
  métriques de police (`Font.measure` / `linespace`), sans interroger Tk.
- `winfo_width()` est en retard d'un cycle sur `geometry()`, et `_resize` réécrivait
  cette valeur périmée : le bandeau se figeait à 378 px au lieu de 1380. La largeur est
  désormais mémorisée.
- Ajout de `test_ui.py` : construit la vraie fenêtre, pilote le bandeau, vérifie la
  jonction japonaise, le repli des longues phrases et la capture d'écran des deux.

## 2026-11-05 (4) — mode direct : le texte s'écrit mot à mot

Le mode par phrases attendait la fin de l'énoncé avant de décoder, donc le texte
tombait en blocs — illisible pour un spectateur qui suit en direct.

- **Nouveau mode direct (LocalAgreement-2)**, activé par défaut. La phrase en cours est
  redécodée toutes les 650 ms ; un mot n'est **figé** que lorsque deux décodages
  consécutifs sont d'accord sur lui, et l'audio correspondant est alors **retiré du
  buffer**, ce qui rend tout retour en arrière structurellement impossible. Le reste
  s'affiche en gris italique comme texte provisoire, révisable.
  Référence : Macháček, Dabre & Bojar, *Turning Whisper into Real-Time Transcription
  System*.
  Mesuré sur audio réel : 7 à 9 mises à jour par phrase, **0 recul** du texte figé.
- **Première version rejetée** : comparer seulement le nouveau suffixe laissait Whisper
  re-décoder les mots déjà figés et les changer — observé en test, `Today we` devenant
  `We will`. Le trim du buffer après chaque commit est la seule correction robuste.
- **Texte final redécodé proprement** : les mots diffusés en direct viennent d'un
  décodage greedy (`beam_size=1`) imposé par la vitesse, et sa qualité est inférieure.
  En fin de phrase, l'énoncé complet est donc redécodé une fois en beam search et c'est
  ce texte-là qui reste à l'écran et part dans le `.md`. Comparaison sur le même audio :
  greedy `the The or defunctions times…` contre final
  `the derivative of the UT function times…`.
- **`large-v3-turbo` ajouté et présélectionné.** Mesures sur RTX 3070 Ti, par décodage :

  | buffer | large-v3-turbo | large-v3 |
  |---|---|---|
  | 3 s | 227 ms | 5 593 ms |
  | 8 s | 268 ms | 6 781 ms |
  | 15 s | 291 ms | 7 362 ms |

  turbo tient donc le cycle de 650 ms avec une large marge ; `large-v3` est hors course
  pour le direct (mesure prise avec turbo encore en VRAM, ce qui l'a sans doute pénalisé,
  mais l'ordre de grandeur est sans appel). Un avertissement s'affiche si le mode direct
  est lancé avec un modèle trop lent, et le cycle s'auto-régule pour ne jamais empiler
  les décodages.
- **Garde-fou anti-hallucination** (`audio.has_speech`) : Whisper fabriquait des phrases
  à partir du bruit de fond — `Here, I will introduce some represented...` apparaissait
  avant le moindre son. Tout buffer trop proche du plancher de bruit mesuré n'est plus
  envoyé au modèle.
- `_repo()` interroge désormais `faster_whisper.utils._MODELS` au lieu de reconstruire le
  nom du dépôt : `large-v3-turbo` vit chez `mobiuslabsgmbh`, pas chez `Systran`, et la
  détection du cache vérifiait donc le mauvais dossier.
- Ajout de `test_live.py` : rejoue un son, espionne chaque mise à jour de l'écran et
  échoue si le texte figé recule.

## 2026-11-05 (3) — bug fix : horodatages faux + coupures de phrases

Analyse d'une vraie session de cours (6 min, conférence en anglais sur l'ingénierie
hydraulique) qui a révélé trois défauts.

- **Horodatages dupliqués (bug)** : dans `Segmenter._close`, la branche `keep_tail`
  réassignait `self._t0` pour le segment *suivant* **avant** le `return Utterance(...,
  start=self._t0)`. Tout segment fermé par flush forcé était donc horodaté avec sa propre
  fin, d'où 6 paires de timestamps identiques dans la session analysée (`00:00:22` deux
  fois, `00:00:49` deux fois…) et un premier segment annoncé à 22 s alors qu'il commençait
  à 8 s. Le début est maintenant capturé avant toute réassignation.
  Vérifié : sur 50 s de parole continue, `start` 0,03 s puis 19,70 s — croissants et
  distincts, là où l'ancien code renvoyait deux fois 19,70.
- **Coupures en milieu de mot** : le flush forcé à 14 s tranchait les phrases, et Whisper
  dupliquait ou inventait du texte à la jointure — `and hydrop-` / `The hydropower…`,
  `books on water…` / `water conservancy…`, `Lao Tzu that` / `that torsion follows nature`,
  et une date fausse (`It was founded in 2005.` juste avant `In 456 BC`).
  `max_speech_s` passe de 14 s à **20 s**, en restant sous la fenêtre native de 30 s de
  Whisper.
- **Fragments d'une énumération** : l'orateur marquant des pauses en énumérant, un silence
  de 650 ms découpait chaque terme en segment d'un mot, que Whisper transcrivait sans
  contexte — `Impartments!`, `Kenners?`, `Redverse.` pour *embankments, canals, reservoirs*.
  `silence_ms` passe de 650 ms à **900 ms** (latence de fin de phrase +250 ms).

Limite connue, non corrigée : le vocabulaire propre au domaine reste approximatif
(`Water Consumency` pour *Conservancy*, `Zhengguo Cannon` pour *Canal*, `geomagraphy`).
Cela demanderait un glossaire de cours passé en `initial_prompt` statique.

## 2026-11-05 (2) — bug fix : blocage au démarrage

Deux symptômes, une seule cause : `_run()` chargeait le modèle **avant** d'ouvrir la
capture audio. Avec `large-v3` pas encore téléchargé, le thread restait bloqué des
minutes dans `WhisperModel(...)`, donc (a) rien n'était capté puisque le `Recorder`
n'existait pas encore, et (b) « Arrêter » ne répondait pas : `stop()` appelait
`recorder.stop()` sur `None` et le worker bloqué ne voyait jamais le flag d'arrêt, donc
`_finish()` n'était jamais appelé et le bouton restait figé.
Constaté sur la session `2026-11-05_11h59` : `transcription.md` réduit à son en-tête et
**aucun** `audio.wav`.

- **La capture démarre maintenant en premier**, avant le chargement du modèle. L'audio
  s'accumule dans la queue pendant le chargement et est transcrit dès que le modèle est
  prêt : plus rien n'est perdu. Vérifié : 185 Ko de WAV écrits dans les 6 premières
  secondes, modèle encore en cours de chargement.
- `stop()` garantit le retour à l'état arrêté via un `after(1500, …)` de secours, même
  si le worker est bloqué dans un chargement non interruptible. Vérifié : arrêt en 0,2 s.
- Vérification du flag d'arrêt après chaque étape longue, pour ne pas enchaîner sur
  l'écoute quand l'utilisateur a déjà arrêté.
- Le sélecteur de modèle indique désormais ce qui est **téléchargé** (`✓`) ou **à
  télécharger** (`⤓ 3.1 Go`), et présélectionne le meilleur modèle déjà en cache — la
  situation qui a causé le blocage ne peut plus passer inaperçue.
  La détection ignore les blobs `*.incomplete` orphelins (un run interrompu en laisse,
  sans que `model.bin` soit pour autant incomplet).
- **Suppression du `initial_prompt` glissant** : Whisper recrachait le contexte dans sa
  sortie, un segment commençant par la répétition du précédent. `condition_on_previous_text`
  reste à `False`.
- Ajout de `test_startstop.py` : pilote la vraie fenêtre sans intervention humaine
  (démarrage, lecture d'un son pendant le chargement, arrêt) et vérifie les deux
  régressions.

## 2026-11-05 — capture du son système + mode transcription seule

- **Fix capture du son système** : le backend sounddevice ne pouvait pas faire de
  loopback WASAPI (son PortAudio 19.7-devel n'accepte pas `WasapiSettings(loopback=…)`,
  la PR amont n'est pas intégrée). Couche audio réécrite sur **soundcard**, qui expose
  le loopback nativement et resample vers 16 kHz lui-même — le resampler maison
  (boxcar + interpolation) n'est donc plus nécessaire.
  Capture validée de bout en bout : son joué sur les haut-parleurs → recapturé →
  transcrit (voir `test_loopback.py`).
- Passage d'un callback PortAudio à un thread de polling `record(numframes)`, avec
  remontée des erreurs d'ouverture du périphérique au thread appelant (`_ready`).
- Nouvelle case **« Traduire en français »**, décochée par défaut : en transcription
  seule, NLLB n'est pas chargé du tout (démarrage plus rapide, ~1,3 Go de VRAM en
  moins). Le texte original devient alors le texte principal, sans doublon à l'écran
  ni dans le `.md`.
- La **sortie système est pré-sélectionnée** au lancement, et la langue par défaut
  passe à **Anglais** (la détection auto se trompait sur des extraits courts : un
  audio anglais était détecté `fr` par le modèle `small`).
- Ajout de `test_loopback.py` : joue un WAV, le recapture en loopback, le transcrit.

## 2026-09-27 — version initiale

- Capture audio micro **et** son système (WASAPI loopback) via sounddevice, downmix
  mono + resampling 16 kHz maison (boxcar + interpolation linéaire).
- VAD par énergie adaptative : estimation du bruit ambiant pendant les silences,
  hystérésis on/off, pré-roll 300 ms, flush forcé à 14 s avec report de la queue
  pour ne pas couper un mot.
- Transcription faster-whisper (`large-v3` par défaut, CUDA float16), verrouillage
  de la langue par vote sur les 3 premiers segments en mode auto, prompt glissant
  de 220 caractères pour la continuité du vocabulaire technique.
- Filtre anti-hallucination : phrases parasites connues de Whisper, répétitions de
  tokens, caractères répétés en chinois.
- Traduction locale NLLB-200-distilled-600M (zh/en → fr), fp16, beam 4.
- Interface tkinter sombre : VU-mètre, indicateur de parole, langue détectée,
  latence par segment, zoom texte, toujours-au-premier-plan, affichage de
  l'original optionnel.
- Écriture incrémentale de `transcription.md` à chaque phrase (résistant au crash)
  et enregistrement `audio.wav` continu.
- `cuda_fix.py` : expose les DLL cuDNN/cuBLAS CUDA 12 à CTranslate2, en donnant la
  priorité aux wheels `nvidia-*-cu12` sur les libs CUDA 13 embarquées par torch.
