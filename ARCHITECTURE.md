# Architecture de Transcription live

Ce document explique **comment le programme marche**, module par module, et
**pourquoi** chaque pièce est faite comme ça. Tous les chiffres cités ont été
mesurés sur la machine de developpement (RTX 3070 Ti Laptop, 8 Go) : aucun
n'est repris d'une documentation.

---

## 1. Le probleme

Transcrire une voix *pendant* qu'elle parle, et la traduire *pendant* qu'elle
parle, sans envoyer un octet sur Internet.

Trois contraintes qui se contredisent :

| contrainte | consequence |
|---|---|
| **latence** : le texte doit apparaitre en moins d'une seconde | il faut decoder *avant* la fin de la phrase |
| **stabilite** : un mot affiche ne doit plus bouger | il faut attendre d'etre sur avant d'afficher |
| **local** : pas de serveur | un GPU portable fait tout, en meme temps |

Tout le reste de ce document est la negociation entre ces trois lignes.

---

## 2. Vue d'ensemble

Quatre fils d'execution, trois files d'attente. Personne n'attend personne.

```mermaid
flowchart TD
    subgraph T1["Fil audio (pilote par la carte son)"]
        MIC["Micro ou son systeme<br/>WASAPI loopback"] --> REC["Recorder<br/>blocs de 512 ech. / 32 ms"]
        REC --> GATE["SpeechGate<br/>Silero VAD, 0,107 ms/trame"]
        GATE --> SEG["Segmenter<br/>decoupe en enonces"]
        SEG --> SB["StreamBuffer<br/>la phrase en cours"]
        SEG --> QU(["file : enonces finis"])
    end

    subgraph T2["Fil worker (une boucle, toutes les 650 ms)"]
        SB --> STR["StreamingTranscriber<br/>LocalAgreement-2"]
        STR --> WHIS["Whisper large-v3-turbo<br/>CTranslate2 / CUDA"]
        WHIS --> STR
        QU --> FULL["decodage final<br/>beam search, phrase entiere"]
    end

    subgraph T3["Fil traduction"]
        LT["LiveTranslator<br/>garde seulement le brouillon le plus recent"]
        NLLB["NLLB-200 distilled 600M<br/>CTranslate2 / CUDA"]
        LT <--> NLLB
    end

    subgraph T4["Fil Tk (interface, 60 fois/s)"]
        TYPE["Typewriter<br/>revele + fondu"]
        WAVE["Wave<br/>onde ou spectre"]
        OVER["SubtitleOverlay<br/>bandeau par-dessus la video"]
    end

    STR -->|"mots stables + mots provisoires"| RES(["file : resultats"])
    FULL -->|"ligne figee"| RES
    STR -->|"texte courant"| LT
    LT -->|"brouillon de traduction"| RES
    RES --> TYPE
    REC -->|"1024 derniers echantillons"| WAVE
    TYPE --> OVER
```

**Pourquoi des files et pas des appels directs** : le fil audio est pilote par
la carte son. S'il attend quoi que ce soit, le pilote laisse tomber des blocs
et le son est perdu pour de bon. Il ne fait donc que du travail a cout borne
(un passage Silero, une copie memoire) et depose dans une file. Le decodage,
lui, peut prendre 400 ms sans gener personne.

---

## 3. Comment fonctionne le modele de reconnaissance (Whisper)

C'est la piece la plus importante a comprendre, parce que **sa forme explique
toute la latence du programme**.

```mermaid
flowchart LR
    A["audio 16 kHz<br/>fenetre de 30 s<br/>(completee de silence)"]
    B["spectrogramme log-Mel<br/>128 bandes x 3000 trames<br/>une trame = 10 ms"]
    C["2 convolutions<br/>pas de 2"]
    D["<b>encodeur</b><br/>Transformer<br/>1500 vecteurs"]
    E["<b>decodeur</b><br/>Transformer autoregressif"]
    F["jetons de texte<br/>un par un"]
    A --> B --> C --> D --> E --> F
    E -. "attention croisee<br/>sur les 1500 vecteurs" .-> D
    F -. "le jeton produit<br/>rentre dans le decodeur" .-> E
```

### Les trois faits qui comptent

**(a) La fenetre fait toujours 30 secondes.** Que tu aies parle 2 s ou 29 s,
Whisper complete avec du silence et traite 30 s. L'encodeur coute donc le
**meme prix** pour 2 s de parole que pour 25 s. C'est une contrainte du modele,
pas un reglage.

**(b) Le decodeur est autoregressif.** Il produit un jeton, le relit, produit
le suivant. Le cout du decodage est donc proportionnel au **nombre de mots a
sortir**, pas a la duree de l'audio.

**(c) C'est un modele *par blocs*, pas *par flux*.** Il n'a aucune memoire
d'un appel a l'autre. Pour suivre une phrase en train d'etre dite, la seule
option est de **re-decoder tout l'audio depuis le debut de la phrase**, encore
et encore. C'est exactement ce que fait `streaming.py`.

> **Comparaison honnete.** Chrome, Google Live Transcribe, ou le site japonais
> `ninshikiChan` sont rapides parce qu'ils utilisent une autre famille de
> modeles : des **transducteurs** (RNN-T / Zipformer), qui avancent trame par
> trame avec un etat interne et un cout **constant par trame**. Ils ne
> re-decodent jamais. Ce n'est pas un defaut d'optimisation de notre cote,
> c'est une difference de structure. `sherpa-onnx` publie de tels modeles en
> streaming pour l'anglais, le chinois, le coreen, le francais — mais **pas
> pour le japonais**, ou le seul modele disponible est lui aussi hors-ligne.

### Pourquoi `large-v3-turbo`

Meme encodeur que `large-v3`, mais **4 couches de decodeur au lieu de 32**. Or
le decodeur est la partie appelee en boucle. D'ou son choix par defaut, et la
liste `LIVE_READY` dans `app.py` : les modeles assez rapides pour etre
re-decodes plusieurs fois par seconde.

---

## 4. Comment fonctionne le modele de traduction (NLLB)

```mermaid
flowchart LR
    S["phrase source<br/>(anglais, chinois, japonais)"]
    T["jetons"]
    EN["<b>encodeur</b>"]
    DE["<b>decodeur</b>"]
    O["traduction"]
    S --> T --> EN --> DE --> O
    L["jeton de langue cible<br/>fra_Latn / eng_Latn / zho_Hans"] -->|"premier jeton impose"| DE
    P["target_prefix<br/>les mots deja affiches"] -->|"jetons imposes ensuite"| DE
```

NLLB-200 est **un seul modele multilingue** : changer la langue cible ne coute
rien d'autre qu'un premier jeton different. C'est pour ca que le selecteur de
langue de l'interface est instantane.

### La loi de cout mesuree

Pour traduire une phrase **en cours**, on ne peut pas repartir de zero a chaque
fois : la traduction sauterait sous les yeux. On impose donc au decodeur, via
`target_prefix`, les mots deja affiches, pour qu'il les reprenne a
l'identique et continue.

Le cout de ce procede a ete mesure directement :

```
cout d'un brouillon  =  167 ms  +  35 ms par jeton impose
```

Et les deux resultats contre-intuitifs qui vont avec :

- **la longueur de la phrase source est sans effet** — seul compte le nombre de
  jetons imposes en sortie ;
- **le nombre de beams est presque sans effet** (d'ou `DRAFT_BEAMS = 2`).

C'est pour ca que `LEASH = 12` : au-dela d'une douzaine de mots imposes, le
brouillon coute plus cher que le temps qu'il fait gagner.

### Le piege de la quantification

Le modele est converti en `int8` sur le disque. On pourrait croire qu'il faut
donc calculer en `int8_float16`. **Mesure : c'est 2,7 fois plus lent** — 452 ms
contre 167 ms pour un brouillon. Sur une carte Ampere, dequantifier coute plus
cher que ce que les calculs plus etroits economisent. Les poids restent `int8`
dans `model.bin` dans les deux cas ; seul le calcul change, donc **la sortie
est identique**. Le code force `float16`.

---

## 5. Le chemin d'une phrase, seconde par seconde

```mermaid
sequenceDiagram
    participant A as Fil audio
    participant W as Fil worker
    participant T as Fil traduction
    participant U as Interface

    A->>A: Silero : voix detectee
    Note over A: pre-roll de 300 ms garde<br/>le premier phoneme n'est jamais coupe
    A->>W: StreamBuffer grandit

    loop toutes les 650 ms
        W->>W: Whisper decode TOUT le tampon (greedy, beam=1)
        W->>W: LocalAgreement-2 : un mot est fige<br/>quand deux decodages consecutifs sont d'accord
        W->>U: mots stables + mots provisoires
        W->>T: texte courant
        T->>U: brouillon de traduction
        U->>U: Typewriter : apparition immediate + fondu de 170 ms
    end

    A->>A: Silero : plus de voix
    Note over A: 900 ms de silence...
    A->>W: enonce fini (file)
    W->>W: decodage final de la phrase entiere<br/>beam search, contexte complet
    W->>U: la ligne est figee — elle ne bougera plus
    T->>U: traduction definitive
```

**LocalAgreement-2**, en une phrase : on affiche un mot comme definitif
seulement quand deux decodages successifs tombent d'accord sur lui. Avantage :
les mots figes ne bougent plus jamais, ce qui est ce qui fatigue le plus a la
lecture. Cout : un retard d'environ un cycle, soit ~650 ms.

**Pourquoi un decodage final alors qu'on a deja le texte** : les brouillons
sont faits en *greedy* (beam=1) parce qu'ils tournent plusieurs fois par
seconde. Quand la phrase est finie, on peut se payer un vrai beam search sur
l'audio complet, avec le contexte. Le resultat est meilleur, et c'est **lui**
qui reste a l'ecran et part dans le fichier.

---

## 6. Les modules, un par un

```mermaid
flowchart TD
    LAUNCH["launcher.py<br/><i>l'exe qu'on double-clique</i>"] --> APP
    CUDA["cuda_fix.py<br/><i>expose les DLL cuDNN de torch<br/>a CTranslate2</i>"] --> APP
    APP["app.py<br/><i>chef d'orchestre : fils, files, etat</i>"]
    APP --> AUDIO["audio.py"]
    APP --> ASR["asr.py"]
    APP --> STRM["streaming.py"]
    APP --> TRANS["translate.py"]
    APP --> WID["widgets.py"]
    APP --> LYR["lyrics.py"]
    APP --> OVL["overlay.py"]
    APP --> ARCH["archive.py"]
    AUDIO -.->|"Utterance, StreamBuffer"| STRM
    STRM -.->|"texte"| TRANS
    WID -.->|"briques de dessin"| LYR
    WID -.->|"briques de dessin"| OVL
    WID -.->|"briques de dessin"| ARCH
```

### `audio.py` — capture et decoupage

**Ce qu'il fait.** Ouvre un micro *ou* la sortie son de Windows, produit des
blocs mono `float32` a 16 kHz, et decoupe le flux en **enonces**.

**Pourquoi `soundcard` et pas `sounddevice`.** Le PortAudio livre avec
`sounddevice` (19.7-devel) **n'a pas** le loopback WASAPI. Sans loopback, pas
de sous-titres sur un anime ou un film : on ne pourrait transcrire qu'un micro.
`soundcard` expose le loopback nativement et reechantillonne lui-meme.

**`SpeechGate`** — la porte vocale. Silero VAD pilote **trame par trame** :
512 echantillons (32 ms), etat recurrent `h`/`c` conserve d'un appel au
suivant, 64 echantillons de contexte. Un bloc = un passage ONNX, rien n'est
jamais recalcule. **0,107 ms par trame de 32 ms, soit 0,34 % du temps reel.**
Hysteresis 0,5 pour ouvrir / 0,35 pour fermer, afin qu'une respiration ne
coupe pas une phrase. **Echoue ouverte** : sans onnxruntime, tout bloc compte
comme de la parole — devenir sourd serait une panne plus grave que d'etre
bavard.

**`Segmenter`** — les quatre reglages et leur raison :

| reglage | valeur | pourquoi |
|---|---|---|
| `preroll_ms` | 300 | le premier phoneme n'est jamais coupe |
| `silence_ms` | 900 | un orateur fait des pauses *dans* une phrase (enumerations) |
| `min_speech_ms` | 400 | en dessous, c'est un bruit, pas un mot |
| `max_speech_s` | 20 | la fenetre de Whisper fait 30 s : on vide avant d'y arriver |

**`StreamBuffer`** — l'audio de la phrase en cours, pour le re-decodage.
L'audio deja *valide* est jete (`trim`) **avec deux secondes de retard**
(`keep_s`) : les mots figes restent un moment dans le tampon comme contexte du
decodage suivant. Garder ce contexte est ce qui compte — sur 20 extraits, la
retention fait tomber les mots repris de 39 % a 23 % et l'ecart au decodage
hors-ligne sur 15 a 16 extraits sur 20, a latence d'affichage inchangee, parce
que l'encodeur de Whisper rembourre a 30 s quoi qu'on lui donne : rogner
n'achete presque rien et coute du contexte.

**La valeur de 2 s n'est pas un optimum.** Presque tout le gain est dans la
premiere seconde ; au-dela, la plage 1–6 s n'est pas departageable, et chaque
seconde coute 0,8 s de tampon et 7 ms de decodage. **Un mot fige ne bouge plus a
l'ecran** : le tampon rend les mots retenus au decodage suivant, et le figement
refuse un mot qui repete le precedent sur de l'audio qui le chevauche. Les mots
figes portent un horodatage absolu. Voir
[RESEARCH.md](https://github.com/Ayidna/Transcription-live/blob/beta/RESEARCH.md) §13 et §14 (branche `beta`).

**Limite connue.** En dialogue, deux repliques enchainees en moins de 900 ms
partent dans **le meme enonce**. NLLB traduit alors un bloc a deux voix. C'est
la cause concrete des traductions bancales sur les animes. Voir §9.

### `asr.py` — la reconnaissance

Enveloppe faster-whisper. Deux choses non evidentes :

- **verrou de langue.** Whisper re-detecte la langue a chaque appel, ce qui est
  instable sur un enonce court : trois mots d'anglais peuvent passer pour du
  neerlandais. Un vote sur les premiers enonces fixe la langue, puis elle ne
  bouge plus.
- **le glossaire.** `Transcriber.context` est passe a Whisper en `hotwords` :
  le modele penche vers ces termes quand il hesite. Mesure sur une phrase de
  cours ou « chain rule » sort « charole », « charol » : sur les fragments en
  direct, le terme est correct **5 fois sur 13 sans glossaire et 11 fois sur
  13 avec**, et il est corrige **des 2,5 s d'audio au lieu de 4,6 s** — c'est
  la latence qui compte a la lecture. Le cout est de **+14 ms** par brouillon
  pour cinq termes, **+23 ms** pour soixante, contre ~450 ms pour le brouillon
  lui-meme. Le glossaire est branche sur les **deux** chemins, mais c'est sur
  les brouillons qu'il sert : le decodage final, avec la phrase entiere et un
  beam search, trouvait deja « chain rule » sans aide.

  *A savoir* : faster-whisper **ignore** `hotwords` si `prefix` est fourni en
  meme temps (voir `WhisperModel.get_prompt`). On ne passe jamais `prefix`.

- **`_strip_hallucination`.** Whisper *invente* du texte fluide a partir de
  bruit de salle (« Here, I will introduce… », « Merci d'avoir regarde cette
  video »). Ces formules sont filtrees en sortie.

### `streaming.py` — le mot a mot

`LocalAgreement-2` (voir §5). `separator()` sait qu'entre deux fragments on
met une espace, **sauf** si un des deux cotes est du CJK — le chinois et le
japonais ne separent pas les mots. `_norm()` compare les mots sans
ponctuation ni casse, parce que Whisper change les deux entre deux decodages
du meme mot.

### `translate.py` — la traduction

Deux backends, un seul modele. **CTranslate2** quand `models/nllb-ct2` existe
(le cas rapide), sinon `transformers`. `LiveTranslator` traduit la phrase
pendant qu'elle est dite, et **ne garde que le brouillon le plus recent** :
demander une traduction a chaque cycle ne coute donc rien quand le moteur est
encore occupe sur la precedente.

`pinyin()` est en cache parce que la phrase en cours est re-rendue a chaque
image d'animation.

### `widgets.py` — tout le dessin

Tk ne sait pas faire de coins arrondis, de degrades ni d'ombres, et ttk sur
Windows ignore la plupart des couleurs sur les boutons et les listes
deroulantes. **Donc chaque controle est peint sur un Canvas** : un degrade est
une colonne de lignes de 1 px, un coin arrondi est un coin repeint dans la
couleur du fond (`carve_corners`).

- **`Wave`** — l'onde, ou le spectre au clic. Un seul chiffre RMS peut allumer
  une barre mais ne montre pas la *forme* du son. L'onde est le max absolu par
  tranche ; le spectre est une fenetre de Hann puis `np.fft.rfft`, en bandes
  espacees logarithmiquement (`np.geomspace`), avec un gain automatique a
  decroissance lente.
- **`Typewriter`** — Whisper livre une rafale de plusieurs mots d'un coup
  toutes les ~650 ms. Peindre la rafale entiere d'un bloc donne une saccade.
  Le texte apparait donc **immediatement** (aucun retard ajoute) et chaque
  rafale **monte depuis le fond** en 170 ms. Une rafale qui arrive pendant un
  fondu *prolonge* le fondu en cours au lieu de le remplacer, sinon on voit
  des bandes de luminosite.

### `overlay.py` — le bandeau

Un spectateur qui ne comprend pas regarde **la video**, pas la fenetre du
programme. Le texte est donc recopie dans une bande arrondie sans bordure,
toujours au-dessus des autres fenetres, comme des sous-titres de film.
Defauts : 12 px, largeur 42 %, opacite 70 %.

### `lyrics.py` — la vue paroles

Construite comme l'ecran de paroles d'un lecteur de musique : les phrases
passees remontent en encre plus pale, la phrase en cours se tient aux deux
cinquiemes de la hauteur, la ou l'oeil se pose.

### `archive.py` — les transcriptions

Chaque session ecrit un `transcription.md`. Cet onglet les relit et les met en
page comme la vue directe, au lieu d'obliger a sortir du programme pour lire
du Markdown brut. La suppression passe par `SHFileOperationW` avec
`FOF_ALLOWUNDO` : le cours part a la **corbeille**, pas dans le vide.

### `launcher.py` / `cuda_fix.py`

Le `.exe` est un **demarreur**, pas une copie du programme : quelques centaines
de kilo-octets qui ouvrent `app.py` avec le Python qui a servi a le construire,
sans fenetre de console. `cuda_fix` doit etre importe **avant**
`faster_whisper` : il ajoute au chemin de recherche des DLL les `cudnn64_9.dll`
et `cublas64_12.dll` que les roues pip de torch embarquent deja.

---

## 7. Les decisions prises sur mesure

Rien dans ce tableau n'a ete decide a l'intuition.

| question | ce qui a ete mesure | decision |
|---|---|---|
| quantification de NLLB | `int8_float16` = **452 ms**, `float16` = **167 ms** | `float16` |
| cout du `target_prefix` | **167 ms + 35 ms/jeton impose** ; source sans effet | `LEASH = 12`, `DRAFT_BEAMS = 2` |
| prefixe glissant pour contourner la laisse | contenu **corrompu** : clauses repetees, mots inventes, mots jamais traduits | **abandonne** — il faut un alignement source/cible, pas une regle de trois |
| VAD d'energie contre Silero | impacts : **12 faux enonces contre 0** ; a 5 dB de SNR : **sourd contre 13,3 s trouvees** | Silero, trame par trame |
| fin de phrase par la ponctuation | **24 decodages partiels sur 34 finissent par un point en pleine phrase** | **refute** — le critere revenait a baisser `silence_ms` pour tous |
| fin de phrase par la prosodie | instrument defaillant (pentes a ±50 demi-tons/s, absurdes) et n=2 | **non conclu** — a refaire avec un vrai suiveur de F0 |

---

## 8. Le budget de latence

De la fin d'un mot prononce a son apparition a l'ecran :

| poste | duree |
|---|---|
| porte vocale (Silero) | 0,1 ms |
| attente du prochain cycle de decodage | 0 a 650 ms |
| decodage Whisper du tampon (greedy) | ~150 a 400 ms |
| LocalAgreement-2 : attendre l'accord | ~1 cycle, ~650 ms |
| affichage (`Typewriter`) | 0 ms (apparition immediate) |
| **texte a l'ecran** | **~0,8 a 1,7 s** |
| traduction du brouillon (en parallele) | +167 ms et plus |

Les deux postes dominants sont donc **le cycle de 650 ms** et **l'accord a
deux**. Ce sont aussi les deux garants de la stabilite du texte : les reduire
rendrait les mots dansants. C'est la negociation du §1, chiffree.

---

## 8 bis. Et si c'etait ecrit dans un autre langage ?

Question legitime, mesuree plutot que debattue. Chaque point d'entree C++ a
ete chronometre, et ce qui reste — temps de paroi moins temps passe dedans —
est la colle Python et numpy : la seule part qu'un autre langage remplacerait.

**Un cycle de decodage en direct**

| poste | par cycle | quoi |
|---|---|---|
| `encode` | 788 ms | C++ (CTranslate2) |
| `generate` | 120 ms | C++ (CTranslate2) |
| `align` | 17 ms | C++ (CTranslate2) |
| tout le reste | **26 ms** | **Python + numpy** |
| temps de paroi | 951 ms | |

**97,3 % C++, 2,7 % Python.** Reecrire la colle en C++ ou en Rust, et la
rendre *infiniment rapide*, ferait gagner 26 ms sur 951. (Les valeurs
absolues sont gonflees par le GPU qui retombe a 210 MHz entre les rafales ;
c'est le rapport qui compte, et lui est robuste.)

**Le fil audio**, le seul qui soit vraiment temps reel : **0,281 ms par bloc
de 32 ms, soit 0,9 % du budget** — dont 0,225 ms dans Silero (C++) et
0,081 ms de Python. Il reste 31,7 ms de marge a chaque bloc.

**La seule vraie faiblesse de Python etait ailleurs** : le ramasse-miettes.
Les generations 0 et 1 ne coutent rien, mais une passe complete (generation 2)
parcourait les ~192 000 objets permanents des modeles en **38 ms**, un a-coup
en pleine phrase pour rien, puisque aucun de ces objets ne sera jamais libere.
`gc.freeze()` apres le chargement les sort de sa portee : **0,00 ms** mesure
ensuite. Une ligne, pas un langage.

**Ce qui ferait vraiment gagner de la latence**, dans l'ordre :

1. **L'algorithme** — l'attente d'accord de LocalAgreement-2 coute ~650 ms,
   soit vingt-cinq fois toute la colle Python. Une politique de type AlignAtt
   la supprimerait.
2. **La famille de modele** — un transducteur en flux, a cout constant par
   trame, au lieu de re-decoder la phrase entiere a chaque cycle.
3. `gc.freeze()`, deja fait.

**Ou un autre langage aiderait reellement**, mais pas sur la latence : la
distribution (un binaire unique, sans Python a installer), la fluidite de
l'interface (Tk est la piece faible), et la memoire. En echange il faudrait
reecrire ce que faster-whisper apporte gratuitement — VAD, horodatage des
mots, repli de temperature, filtres d'hallucination.

## 9. Ce qui reste ouvert

1. **Deux locuteurs dans un seul enonce** (le vrai probleme des animes et des
   discussions). **Essaye le 05/12/2026, non livre.** Le modele d'empreinte
   vocale CAM++ (3D-Speaker, zh+en, 28 Mo) a ete telecharge et mesure :

   - **Couper a l'instant ou la voix change est impossible** : l'empreinte
     n'est fiable qu'a partir de **2 s** d'audio. En dessous de 1,5 s les
     distributions se recouvrent ; a 0,5 s, des paires de locuteurs
     *differents* atteignent une similarite de 1,000. A 2 s, la fusion a deja
     eu lieu.
   - **Apres coup, c'est precis entre genres** : sur une paire homme/femme,
     une fenetre glissante de 2 s trouve la frontiere a **0,09 s pres**, avec
     un contraste franc (0,139 contre 0,804).
   - **Et faux entre voix de meme genre** : sur deux voix feminines, le creux
     tombe a **1,06 s** de la vraie frontiere, ou la similarite est au
     contraire l'une des **plus hautes** du balayage. Un temoin fait d'une
     seule voix repetee produit un faux creux de son cote.

   Un mauvais decoupage est pire qu'une fusion : il corrompt les deux moities
   pour le traducteur. Rien n'a donc ete livre. Ce qui manque est du materiel
   honnete : ces voix venaient de la synthese vocale de Windows, et les
   dialogues d'anime sont souvent de meme genre. `bench_speaker.py`, sur la
   branche `beta`, repond a la question en une commande des qu'un vrai extrait
   a deux voix existe.
2. **La fin de phrase.** La ponctuation est refutee, la prosodie non conclue.
   A reprendre avec un vrai suiveur de F0 et du materiel reel multi-phrases.
3. ~~Un champ contexte / glossaire.~~ **Fait** (05/12/2026). Voir la section
   `asr.py` ci-dessus : `hotwords` est maintenant branche sur les deux chemins
   de decodage, pilote par la fenetre **Glossaire**.
4. **Streaming natif.** Un transducteur remplacerait le re-decodage par un
   cout constant par trame. J'ai longtemps ecrit qu'il n'en existait pas pour
   le japonais : **c'etait vrai du zoo `sherpa-onnx`, ce ne l'est plus du
   domaine.** NVIDIA Nemotron 3.5 ASR Streaming Multilingual 0.6B couvre le
   japonais en tier « transcription-ready ». Voir
   **[RESEARCH.md](https://github.com/Ayidna/Transcription-live/blob/beta/RESEARCH.md)** (branche `beta`)
   pour les chiffres, les reserves (Windows non supporte officiellement, CER
   mandarin ~20 %) et les experiences a mener.
