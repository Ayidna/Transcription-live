# Transcription live

Sous-titres **en direct**, mot à mot, d'un cours anglais, chinois ou japonais,
avec traduction en français, anglais ou chinois qui s'écrit **pendant** que la
phrase est prononcée, pinyin au-dessus du chinois, et un affichage en colonne
centrée à la manière des paroles d'un lecteur de musique.
100 % local (aucune donnée n'est envoyée sur Internet), GPU NVIDIA.

> **[ARCHITECTURE.md](ARCHITECTURE.md)** explique en détail comment les
> modèles et les modules fonctionnent, avec des schémas et les mesures qui
> ont dicté chaque choix.
> Le détecteur de fin de phrase attend `models/smart-turn/smart-turn-v3.2-cpu.onnx`
> (8,7 Mo, BSD-2, dépôt `pipecat-ai/smart-turn-v3` sur Hugging Face). Sans ce
> fichier le programme fonctionne, mais revient à l'ancienne attente de 900 ms.

> **[RESEARCH.md](https://github.com/Ayidna/Transcription-live/blob/beta/RESEARCH.md)** situe le projet face à l'état de l'art
> (ASR en flux, fin de tour, diarisation, traduction simultanée) et liste les
> expériences à mener, avec leurs critères d'abandon. Ce document vit sur la
> branche `beta`, où se mène la recherche ; `main` ne porte que ce qui est
> livré.

> **Mesurer une modification.** `bench.py` rejoue un audio fixe dans la boucle
> de transcription en temps simulé et stocke des chiffres comparables d'une
> version à l'autre ; `bench_plot.py` en tire les graphiques. En pratique :
> `python bench.py fixtures` une fois, puis
> `python bench.py ab --label essai --variants etabli,filtre` pour comparer
> deux variantes sous la même horloge GPU, et
> `python bench_plot.py essai-etabli essai-filtre`.

## Lancer

Double-clic sur l'exécutable, qui **porte le nom de ce dossier** — ici
**`Transcription live.exe`**, et `Transcription live beta.exe` dans la copie
de recherche, pour qu'on ne les confonde pas. Ou bien :

```bash
python app.py
```

Cet exécutable n'est qu'un lanceur de 12 Mo : il ouvre `app.py` avec le
Python de ce PC, sans fenêtre noire derrière. Il doit rester dans ce dossier,
à côté de `app.py` — pour un raccourci sur le Bureau, clic droit sur le `.exe`
→ *Envoyer vers* → *Bureau (créer un raccourci)*.

Pour le reconstruire après avoir changé de version de Python :

```bash
python launcher.py --build
```

### Une fois, pour la traduction en direct

```bash
ct2-transformers-converter --model facebook/nllb-200-distilled-600M --output_dir models/nllb-ct2 --quantization int8_float16   # charge ensuite en float16 : 2,7x plus rapide ici
```

Convertit le traducteur au format **CTranslate2** (le moteur que faster-whisper
utilise déjà), dans `models/nllb-ct2` — environ 600 Mo, quelques minutes. Sans
lui l'app marche, en passant par transformers, mais trois à quatre fois plus
lentement : la traduction n'arrive alors qu'à la fin de la phrase.

Mesuré sur RTX 3070 Ti, une demi-phrase traduite :

| moteur | phrase courte | phrase entière |
|---|---|---|
| **CTranslate2 float16** | **35 à 75 ms** | **130 à 600 ms** |
| transformers fp16 | 510 ms | 1 540 à 2 380 ms |

1. Choisis la **source audio** (la sortie système est pré-sélectionnée) :
   - `[SYSTÈME] …` → vidéo, visio ou cours en ligne joué sur le PC. Capture directement
     le son des haut-parleurs (WASAPI loopback) : **aucun micro, aucun branchement**.
     Prends la sortie que tu écoutes vraiment (casque *ou* haut-parleurs).
   - `[MICRO] …` → cours en présentiel.
2. **Langue parlée** : `Anglais`, `Chinois`, `Japonais` ou `Auto`. Force toujours la
   langue si tu la connais, c'est plus fiable que `Auto` (qui vote sur les 3 premières
   phrases puis verrouille).
3. **Démarrer**. Le premier lancement télécharge le modèle (1,6 Go, une seule fois).

Le direct est le seul mode : le texte s'écrit toujours mot à mot, il n'y a rien à cocher.

### Les interrupteurs

| Chip | Effet |
|---|---|
| **Sous-titres écran** | ouvre le bandeau flottant par-dessus la vidéo (voir plus bas) |
| **⚙** | ouvre les réglages du bandeau (et le bandeau lui-même s'il est fermé) |
| **Traduire en** | décoché = transcription seule, le modèle de traduction n'est même pas chargé. Verrouillé pendant une session : le traducteur est chargé au démarrage |
| *(liste à côté)* | langue d'arrivée : **français**, **anglais** ou **chinois** |
| **Vue paroles** | remplace les deux volets par une colonne centrée, façon paroles de chanson (voir plus bas) |
| **Écriture animée** | le texte s'écrit lettre à lettre au lieu d'apparaître par paquets (voir plus bas) |
| **Au premier plan** | garde la fenêtre principale au-dessus du cours |
| **pastilles de couleur** | couleur du quadrillage de fond — vert par défaut |
| **A− / A+** | taille du texte, partout. **Ctrl + molette** fait la même chose, et marche aussi quand la fenêtre est trop petite pour afficher les chips |
| **Transcriptions** | relit les cours passés dans la fenêtre, avec une recherche qui les traverse tous ; le dossier reste accessible depuis l'onglet |

### Deux volets côte à côte

La transcription s'écrit à **gauche**, la traduction à **droite**, chaque phrase
horodatée des deux côtés. Sans traduction, le volet droit n'existe pas et la
transcription prend toute la largeur. Le titre du volet droit suit la langue
choisie (`FRANÇAIS`, `ANGLAIS`, `CHINOIS`).

Traduire une langue vers elle-même ne donne rien : si la langue parlée et la
langue d'arrivée sont les mêmes, l'app le dit au démarrage et le volet droit
reste vide.

### La traduction pendant la phrase

La traduction n'attend plus la fin de la phrase. Un **brouillon** est demandé à
chaque fois que la transcription avance, dans son propre fil : en clair ce qui
est acquis, en gris ce qui vient de s'ajouter.

Un sous-titre devient illisible non parce qu'il arrive tard mais parce qu'il
change après qu'on l'a lu. Alors le français déjà affiché est **rendu au
décodeur comme début imposé** : il écrit la suite, et rien d'autre. Se
contredire n'est plus quelque chose à détecter — c'est impossible. Et comme il
ne lui reste que la suite à produire, c'est aussi beaucoup plus rapide.

Mesuré sur cinq phrases :

| ce qui est publié | réécriture | pire latence | premiers mots |
|---|---|---|---|
| le brouillon tel quel | 1880 car. | 1101 ms | tout de suite, illisible |
| accord de trois brouillons | 112 car. | 1101 ms | jusqu'à +8,2 s |
| **continuation imposée** | **0 car.** | **465 ms** | **+0,9 à +1,3 s** |

Deux garde-fous. L'affiché ne devance jamais ce qui a été dit : sinon le
décodeur se voit forcé de défendre des mots qu'il a inventés et part en boucle.
Et un brouillon a deux faisceaux plutôt qu'un — 84 ms de plus pour un français
nettement meilleur, abordable parce qu'il n'y a que quelques jetons à écrire.

Deux habitudes du modèle sont corrigées au passage. NLLB répond toujours une
phrase complète, donc un fragment revient arrondi d'une proposition et d'un
point que l'orateur n'a pas encore prononcés : cette fin inventée est retirée.
Et sous trois mots — six caractères en chinois — rien n'est demandé du tout,
今天我们 (« aujourd'hui nous ») revenant en « Aujourd'hui, nous sommes à la
hauteur. ». Quand la phrase se termine, elle
est retraduite une dernière fois en faisceau, et c'est cette version-là qui
reste et qui part dans le `.md`.

Mesuré sur un cours réel : un brouillon toutes les **0,9 s** environ pendant que
la phrase se dit, et la version définitive **0,1 à 0,5 s** après le point final.
La transcription n'en souffre pas (15 décodages, 200 ms de moyenne, avec et
sans traduction).

NLLB ne sait pas traduire en continu : chaque appel redécode toute la sortie.
D'où le fil séparé, qui ne garde qu'**un seul brouillon en attente**, toujours
le plus récent, et jette ceux qu'il n'a pas eu le temps de traiter — un
brouillon périmé de la même phrase ne vaut rien. Les phrases terminées, elles,
passent par une file : aucune ne doit être perdue.

Conséquence : avec la traduction activée, le démarrage prend une trentaine de
secondes de plus, le temps de charger le traducteur.

### Le chinois et son pinyin

Dès qu'une ligne est en chinois — la transcription d'un cours chinois, ou une
traduction *vers* le chinois — son **pinyin** s'affiche en petit juste au-dessus,
en orange. Les kana distinguent le japonais du chinois, qui s'écrivent tous deux
avec des caractères han : une phrase japonaise n'a donc pas de pinyin.

Le pinyin est une ligne à part, pas un vrai ruby syllabe-par-caractère : un
widget texte Tk ne sait pas empiler deux textes, et la ligne se replie de toute
façon.

### La vue paroles

Le chip **Vue paroles** remplace les deux volets par une seule colonne centrée,
comme l'écran des paroles d'un lecteur de musique : la phrase en cours au tiers
de la hauteur, en gros et en clair, les précédentes qui remontent en s'estompant,
et le défilement qui glisse au lieu de sauter — 24 px par image au plus, mesuré,
contre 220 px auparavant. Chaque phrase y tient en trois
lignes centrées — pinyin, original, traduction.

Les deux volets restent à un clic, pour relire.

### Une petite fenêtre

La fenêtre descend jusqu'à **340 × 220**. Sous 820 × 430 elle passe en mode
compact : la carte de réglages disparaît au profit d'une barre de quatre
boutons, et le texte prend toute la place — c'est ce qu'on veut d'une fenêtre
posée dans un coin de l'écran. Sous 680 px de large, les deux volets se mettent
l'un au-dessus de l'autre au lieu d'être côte à côte, et la vue paroles réduit
sa taille de texte pour qu'une phrase entière tienne encore.

### L'écriture animée

Whisper ne livre pas les mots un par un : il rend un paquet de plusieurs mots
tous les 650 ms. Affiché tel quel, le texte apparaît par blocs. L'écriture
animée étale ce paquet sur les quelques centaines de millisecondes suivantes,
lettre après lettre, comme une main qui écrit — c'est plus lisible, et ça laisse
le temps de suivre.

Le rythme s'adapte : plus le retard est grand, plus l'écriture accélère, de
sorte que le texte n'est jamais en retard de plus que le délai réglé
(**Vitesse d'écriture**, dans les réglages du ⚙). Quand Whisper se corrige, seule
la fin change : la partie déjà figée ne se réécrit pas.

Décoche le chip pour revenir à l'affichage par paquets.

### Le fond quadrillé

Le fond de la fenêtre est un quadrillage de 48 px qui réagit à la souris : la
case survolée s'allume, une voisine sur deux s'allume à fond puis s'éteint en
une demi-seconde, et un halo de 400 px suit le curseur. Les pastilles de
couleur de la rangée de chips en changent la teinte à chaud.

### Comment lire l'écran

```
12:34  The derivative of a composite function    equals the
       ───────── figé, ne changera plus ───────  ── provisoire ──
```

Le texte **clair** est définitif. Le **gris** est l'hypothèse en cours, que Whisper
peut encore corriger. Un mot ne passe en clair que lorsque deux décodages successifs
sont d'accord sur lui, et son audio est alors retiré du buffer : un mot figé ne peut
plus bouger.

Quand la phrase se termine, elle est **redécodée en entier** en mode précis et la ligne
est remplacée par cette version — c'est elle qui part dans le `.md`.

## Les sous-titres sur l'écran (overlay)

Un spectateur regarde la vidéo, pas la fenêtre de l'app. Le chip **Sous-titres sur
l'écran** ouvre donc un bandeau sans cadre, toujours au-dessus de toutes les fenêtres,
posé en bas de l'écran comme des sous-titres de film.

| Geste | Effet |
|---|---|
| Glisser le milieu | déplacer le bandeau n'importe où |
| Glisser un bord gauche/droit | changer la largeur |
| Glisser le bord haut/bas | agrandir / réduire le texte |
| Glisser un coin | les deux à la fois |
| Clic droit | menu : réglages, taille du texte, replacer, fermer |
| Ctrl + molette | agrandir / réduire le texte |

Le bandeau se redimensionne donc à la souris, comme une fenêtre. Sa **hauteur**
appartient au texte : elle se cale toute seule sur ce qu'il y a à afficher, donc
tirer le bord du bas grossit le texte au lieu d'ajouter du vide. Les curseurs
des réglages suivent en direct ce que fait la souris.

Le bandeau a deux emplacements : une **petite ligne grisée** en haut, une **grande
ligne claire** en bas, avec le **pinyin** au-dessus de la grande quand elle est
en chinois. Ce qu'on y met dépend du mode.

La traduction y arrive elle aussi pendant la phrase : partie confirmée en clair,
fin provisoire en gris, remplacée par la version définitive à la fin.

### Réglages (clic droit → « Réglages des sous-titres… », ou le bouton ⚙)

| Réglage | Valeurs |
|---|---|
| **Contenu** | `Transcription` · `Traduction` · `Les deux` |
| **En gros, sur la ligne du bas** | `Traduction` ou `Transcription` — seulement en mode « Les deux » |
| **Taille du texte** | 14 à 56 px |
| **Largeur** | 30 à 100 % de l'écran |
| **Opacité** | 30 à 100 % |
| **Lignes max** | 1 à 4 |
| **Vitesse d'écriture** | 1 (main lente) à 10 (quasi instantané) — vaut aussi pour les volets |
| **Position** | en bas ou en haut |
| **Phrase précédente** | afficher ou non la phrase d'avant en petit |

Tout s'applique en direct pendant qu'on déplace le curseur, et les réglages sont
conservés si on ferme puis rouvre le bandeau.

En mode « Transcription », la grande ligne montre la phrase en cours mot à mot :
partie figée en clair, partie provisoire en gris. En mode « Traduction », elle montre
la dernière phrase traduite. En mode « Les deux », la transcription défile en direct
d'un côté et la traduction arrive à chaque fin de phrase de l'autre — NLLB ne peut
traduire qu'une phrase complète, c'est ce décalage que tu vois.

La hauteur du bandeau se règle toute seule sur le texte, pour ne masquer que le strict
nécessaire de l'image, et ne rétrécit **jamais** au milieu d'une phrase (sinon il
tremblerait à chaque mot). Sous Windows les coins arrondis sont réellement transparents
(`-transparentcolor`), donc la vidéo se voit derrière.

### Le modèle compte, en direct

Mesuré sur RTX 3070 Ti, temps d'un décodage de la phrase en cours :

| modèle | 8 s de buffer | utilisable en direct |
|---|---|---|
| `large-v3-turbo` | **268 ms** | oui, large marge |
| `large-v3` | 6 781 ms | non |

Le cycle est de 650 ms, donc seul un modèle rapide suit la parole. `large-v3-turbo` est
présélectionné ; un avertissement s'affiche si tu en choisis un trop lent.

### Vérifier la capture du son système

```bash
python test_loopback.py test_en.wav --model small --lang en
```

Joue le fichier sur les haut-parleurs, le recapture en loopback et le transcrit.
Si tu vois du texte, la chaîne complète fonctionne.

## Ce qui est produit

Chaque session crée `sessions/AAAA-MM-JJ_HHhMM/` :

| Fichier | Contenu |
|---|---|
| `audio.wav` | l'enregistrement complet, 16 kHz mono |
| `transcription.md` | texte original + traduction, horodatés, écrit **au fil de l'eau** |

Le `.md` est écrit à chaque phrase : même si l'app plante ou que la batterie lâche, rien n'est perdu.

## Fonctionnement

Pour le détail — schémas, définitions, avantages et limites de chaque
module — voir **[ARCHITECTURE.md](ARCHITECTURE.md)**.

```
micro / loopback ─► VAD énergie ─► Whisper turbo ─┬─► LocalAgreement-2 ─► écran + overlay
   16 kHz mono       adaptative     (faster-whisper)│      (mot à mot)
                                                    └─► redécodage de la phrase
                                                        ─► [NLLB-200] ─► .md
```

La capture passe par **soundcard** et non sounddevice : le PortAudio 19.7-devel livré
avec sounddevice n'expose pas le loopback WASAPI (`WasapiSettings` n'a pas d'argument
`loopback`), donc le son système était inaccessible par cette voie.

La découpe se fait sur les silences (900 ms), avec 300 ms de pré-roll pour ne pas
couper la première syllabe, et un flush forcé à 20 s pour les monologues.

### Les fichiers

| Fichier | Rôle |
|---|---|
| [app.py](app.py) | fenêtre, orchestration, écriture du `.md` |
| [lyrics.py](lyrics.py) | la vue paroles : colonne centrée, défilement glissé |
| [archive.py](archive.py) | l'onglet transcriptions : relecture et recherche des cours |
| [launcher.py](launcher.py) | le lanceur, et sa construction en `.exe` |
| [widgets.py](widgets.py) | widgets arrondis à dégradé, fond quadrillé, machine à écrire |
| [overlay.py](overlay.py) | le bandeau de sous-titres et sa fenêtre de réglages |
| [audio.py](audio.py) | capture, VAD, découpe en phrases |
| [asr.py](asr.py) | Whisper, verrouillage de langue, anti-hallucination |
| [streaming.py](streaming.py) | LocalAgreement-2, jonction des mots |
| [translate.py](translate.py) | NLLB-200 vers le français, l'anglais ou le chinois, le fil de traduction en direct, le pinyin |
| [cuda_fix.py](cuda_fix.py) | expose les DLL CUDA 12 à CTranslate2 |

## Les deux versions

Le projet vit dans deux dossiers, et deux branches :

| dossier | branche | exécutable | rôle |
|---|---|---|---|
| `Transcription live` | `main` | `Transcription live.exe` | **la version qui marche** — celle à utiliser |
| `Transcription live beta` | `beta` | `Transcription live beta.exe` | la version de recherche, mergée dans `main` quand elle a fait ses preuves |

**Le programme porte le nom de son dossier** — l'exécutable, la barre de titre
et le bouton de la barre des tâches. Rien n'est codé en dur : les deux copies
ne peuvent donc pas se confondre, et le nom ne crée jamais de conflit au
moment de fusionner les branches. Pour reconstruire un exécutable après avoir
renommé un dossier : `python launcher.py --build`.

Les dossiers `models/` et `sessions/` de la version stable sont des **jonctions
Windows** vers ceux de la version beta : un seul jeu de poids sur le disque
(633 Mo au lieu de 1,3 Go) et un seul historique de transcriptions, quelle que
soit la version lancée. Ne pas supprimer ces deux dossiers depuis la copie
stable — ce sont les vrais.

## Glossaire

La puce **Glossaire** ouvre une zone de saisie : un terme par ligne — noms de
personnages, de lieux, jargon d'un cours. Whisper penche vers ces mots quand
il hésite. C'est appliqué **immédiatement**, même en pleine session.

Mesuré sur une phrase de cours où le modèle hésite (« chain rule » sortant
« charole », « charol ») : sur les fragments en direct, le terme est correct
**5 fois sur 13 sans glossaire, 11 fois sur 13 avec** — et il est corrigé dès
2,5 s d'audio au lieu de 4,6 s, ce qui est la latence qui compte à la
lecture. Le coût est de +14 ms par brouillon pour cinq termes, contre ~450 ms
pour le brouillon lui-même.

Le contenu est gardé dans `glossaire.txt`, à côté du programme : un fichier
texte ordinaire, modifiable dans le Bloc-notes sans ouvrir l'application.

## Réglages utiles

| Envie | Où |
|---|---|
| Plus rapide, un peu moins précis | modèle `distil-large-v3` ou `medium` |
| Coupe les phrases trop tôt / trop tard | `silence_ms` dans `Segmenter`, [audio.py](audio.py) |
| Salle bruyante, il ne détecte rien | baisse les seuils dans `Segmenter._thresholds` |
| Texte plus gros dans la fenêtre | boutons `A+` / `A−`, ou Ctrl + molette |
| Colonne centrée façon paroles | chip « Vue paroles » |
| Relire un cours passé | chip « Transcriptions » |
| Retrouver un mot dit il y a trois cours | chip « Transcriptions », puis le champ de recherche |
| Fenêtre minuscule dans un coin | la réduire : sous 820 × 430 elle se simplifie toute seule |
| Texte plus gros dans le bandeau | tirer son bord du bas, Ctrl + molette, ou ⚙ |
| Bandeau trop large | tirer son bord gauche ou droit |
| Bandeau trop haut | ⚙ → Lignes max |
| Texte qui défile trop vite | ⚙ → Vitesse d'écriture, vers 1 |
| Couleur du fond | les pastilles de la rangée de chips |
| Changer le reste des couleurs | la palette en haut de [widgets.py](widgets.py) |

## Contraintes

- **Windows** pour la capture du son système (WASAPI loopback) et pour les coins
  transparents du bandeau. Le micro et le reste marchent partout.
- VRAM : `large-v3-turbo` + NLLB ≈ 3 Go. Sur une RTX 3070 Ti (8 Go) c'est confortable.
- La traduction locale (NLLB-200-distilled-600M) est bonne mais reste en dessous de
  DeepL sur le chinois très technique. Le texte original est conservé pour vérifier.
- Un brouillon de traduction porte sur une phrase incomplète : il se corrige en
  cours de route, et c'est voulu. Seule la partie en clair est stable.
- Le pinyin demande `pypinyin`. Sans lui, tout le reste fonctionne.
- Le loopback capte **tout** le son du PC, notifications comprises.
- Le vocabulaire propre au domaine reste approximatif (`Water Consumency` pour
  *Conservancy*). Un champ « glossaire du cours » passé en `initial_prompt` statique
  corrigerait ça ; il n'est pas encore là.
- **Pas de version téléphone.** Un téléphone ne fait pas tourner `large-v3-turbo`
  en direct ; il faudrait descendre à `small` ou `tiny`, donc perdre la précision.
  Le chemin réaliste serait de laisser le PC calculer et d'afficher les
  sous-titres sur le téléphone via une page web locale ; ce n'est pas fait.
- L'exécutable est un **lanceur**, pas un paquet autonome : Python et les
  bibliothèques doivent rester installés. Un vrai `.exe` autonome ferait 5 à 7 Go
  (torch + les DLL CUDA) et serait à reconstruire à chaque modification.

## Dépannage

**`Could not locate cudnn64_9.dll` / erreur CUDA au chargement** — les libs CUDA 12
manquent : `python -m pip install nvidia-cublas-cu12 nvidia-cudnn-cu12`.
[cuda_fix.py](cuda_fix.py) les ajoute au chemin de recherche au démarrage.

**Le VU-mètre reste à zéro en mode SYSTÈME** — la sortie choisie n'est pas celle qui
joue le son. Change de périphérique dans la liste et relance.

**Rien n'est transcrit alors que le VU-mètre bouge** — le seuil de voix est trop haut
pour ta source : parle plus près, monte le volume système, ou baisse les seuils
(voir tableau ci-dessus).

**Le texte part en boucle ou répète une phrase** — classique sur du silence long ou de
la musique. Le filtre anti-hallucination en attrape une partie ; forcer la langue aide.

**Le bandeau a disparu** — il est peut-être hors écran après un glisser. Décoche puis
recoche le chip, ou clic droit dessus → « Replacer en bas de l'écran ».
