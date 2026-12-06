# Recherche — état de l'art et pistes pour cours-live

Veille menée le **5 décembre 2026**. Chaque affirmation porte sa source. Les
chiffres marqués *(vérifié)* viennent d'une fiche de modèle ou d'un article lu
directement ; ceux marqués *(non vérifié)* viennent d'un blog ou d'un éditeur
et n'ont pas été recoupés. Les classements de blogs se contredisaient
régulièrement : je ne m'appuie que sur les sources primaires.

---

## 0. Deux corrections de départ

**SoundStorm n'est pas de la reconnaissance vocale.** C'est un modèle de
*génération* audio (Google, 2023) qui produit des jetons sonores en parallèle
au lieu d'un par un, pour synthétiser de la parole très vite. Il n'a rien à
transcrire. Ce n'est donc pas « pas encore appliqué » au projet : c'est une
autre tâche. Ce genre de modèle deviendrait pertinent uniquement si l'objectif
changeait — une **voix** de doublage en direct au lieu de sous-titres.

**Les transformers sont déjà partout dans le projet.** Whisper est un
transformer encodeur-décodeur ; NLLB aussi. Il n'existe pas une étape du
pipeline qui n'en soit pas un. La question utile n'est donc pas « transformer
ou pas » mais **quelle structure de transformer** :

| structure | principe | dans le projet |
|---|---|---|
| **par blocs** (Whisper) | fenêtre fixe de 30 s, aucune mémoire entre appels, il faut tout re-décoder | **oui, c'est ce qu'on a** |
| **transducteur** (RNN-T, FastConformer, Zipformer) | avance trame par trame avec un état, coût constant | non |
| **flux retardés** (Kyutai DSM) | décodeur unique sur deux flux alignés, la sortie est décalée d'un délai fixe | non |

Tout le reste de ce document découle de cette ligne.

---

## 1. Le projet, traduit dans le vocabulaire du domaine

Beaucoup de nos choix maison ont un nom dans la littérature, et donc un état
de l'art auquel se comparer.

| ce que fait le projet | son nom dans le domaine | état |
|---|---|---|
| re-décoder le tampon toutes les 650 ms et figer un mot quand deux décodages sont d'accord | **LocalAgreement-2** | **déprécié par ses propres auteurs** (§2) |
| couper sur 900 ms de silence | **endpointing par VAD** | dépassé par le *semantic endpointing* (§3) |
| `SpeechGate` / Silero | **VAD neuronal** | à jour |
| imposer les mots déjà affichés via `target_prefix`, laisse de 12 | **politique read-write** ad hoc, sans alignement | AlignAtt fait ça proprement (§5) |
| Whisper puis NLLB en chaîne | **cascade ST** | alternative : traduction directe de la parole (§5) |
| un seul énoncé pour deux voix | problème de **diarisation en ligne** | résolu ailleurs (§4) |

---

## 2. Front A — la reconnaissance en flux

### Le fait qui dérange

`whisper_streaming`, le projet dont notre `streaming.py` reprend la méthode,
est **déprécié par l'équipe qui l'a écrit** (ÚFAL). Son successeur,
[SimulStreaming](https://github.com/ufal/SimulStreaming), abandonne
LocalAgreement au profit de la politique **AlignAtt**, pour la raison exacte
que nous avons mesurée de notre côté : LocalAgreement re-traite le tampon
depuis le début à chaque bloc. L'article d'origine de Whisper-Streaming
annonçait ~3,3 s de latence moyenne sur A40 *(vérifié,
[arXiv 2307.14743](https://arxiv.org/pdf/2307.14743))*.

### Le verrou japonais est tombé

J'écrivais dans `ARCHITECTURE.md` §9 qu'il n'existait pas de transducteur
streaming pour le japonais. **C'était vrai du zoo `sherpa-onnx`, ce n'est plus
vrai du domaine.**

**NVIDIA Nemotron 3.5 ASR Streaming Multilingual 0.6B** *(tout vérifié sur la
[fiche du modèle](https://huggingface.co/nvidia/NVIDIA-Nemotron-3.5-ASR-Streaming-Multilingual-0.6b))* :

- architecture **FastConformer-CacheAware-RNNT**, encodeur 24 couches, 600 M
  paramètres — un vrai transducteur, coût constant par trame ;
- **40 locales**, dont **japonais (ja-JP) en tier « transcription-ready »**,
  **français (fr-FR, fr-CA)** et **anglais** dans le même tier ; le
  **mandarin (zh-CN)** est au tier inférieur « broad-coverage » ;
- latences réglables par taille de bloc : **0,08 / 0,16 / 0,32 / 0,56 / 1,12 s** ;
- qualité sur FLEURS, du bloc le plus court au plus long :

  | langue | mesure | 0,08 s → 1,12 s |
  |---|---|---|
  | japonais | CER | 13,87 → **11,48** |
  | mandarin | CER | 20,56 → **19,28** |
  | français | WER | 10,97 → **9,03** |

- licence **OpenMDW-1.1**, usage commercial déclaré permis (je n'ai pas lu le
  texte de la licence) ;
- **OS annoncés : Linux et Linux4Tegra.** Aucun support Windows annoncé. Deux
  portes de sortie : `transformers ≥ 5.13` (`AutoModelForRNNT`), qui tournerait
  avec le torch déjà installé, et un **GGUF officiel** via NeMo-Speech.cpp.
  Aucun export ONNX officiel.

**Autres pistes multilingues, non vérifiées** : Qwen3-ASR 1.7B (Apache 2.0, 30
langues, streaming via vLLM), Voxtral Mini 4B Realtime (Mistral, Apache 2.0,
février 2026), Moonshine v2 Streaming (MIT), Fun-ASR-Nano (zh/en/ja).

### Kyutai : la bonne idée, la mauvaise langue

Le **Delayed Streams Modeling** *([arXiv 2509.08753](https://arxiv.org/html/2509.08753v1))*
est la formalisation la plus élégante du problème : un décodeur unique sur
deux flux temporellement alignés, la sortie décalée d'un délai fixe. Le modèle
`kyutai/stt-1b-en_fr` a **0,5 s de délai et un VAD sémantique intégré** — les
deux problèmes sur lesquels j'ai échoué cette semaine, résolus dans le même
modèle. **Mais il est anglais/français uniquement**, donc inutilisable pour
l'usage anime/japonais. À garder en tête si le projet se recentre un jour sur
le français.

---

## 3. Front B — la fin de tour de parole

C'est le chantier où j'ai échoué deux fois : la ponctuation de Whisper ne porte
aucun signal (24 décodages partiels sur 34 finissent par un point en pleine
phrase), et mon détecteur de F0 maison rendait des pentes absurdes.

Le domaine appelle ça le **semantic endpointing** et le traite avec un petit
modèle dédié, posé **après** le VAD.

**Pipecat Smart Turn v3.2** *(tout vérifié sur le
[dépôt](https://github.com/pipecat-ai/smart-turn))* :

- base **Whisper Tiny + une couche de classification linéaire**, ~8 M
  paramètres ;
- entrée **audio brut** (PCM 16 kHz mono, jusqu'à 8 s), pas du texte — donc il
  voit la prosodie, ce que ma tentative visait sans en avoir les moyens ;
- **mode d'emploi exact** : on le lance quand le VAD détecte un silence, sur
  l'enregistrement complet du tour, tronqué du début à ~8 s si besoin ;
- **10 ms sur certains CPU, moins de 100 ms sur la plupart** ; 8 Mo en int8,
  32 Mo en fp32 (~1 % plus précis) ;
- **23 langues, dont le japonais et le chinois** ;
- **licence BSD-2**, utilisable en autonome via `model.py` + `inference.py` et
  la fonction `predict_endpoint()`.

**Inworld SAVA** (Apache 2.0, novembre 2026) fusionne VAD et fin de tour dans
un seul modèle en flux, et annonce 85,5 % des fins de tour détectées sous
200 ms contre 30,8 % à Smart Turn v3.2 — *chiffre de l'éditeur, non vérifié,
et à prendre avec des pincettes puisqu'il compare au concurrent direct*.

Autres travaux 2026 repérés mais non lus : JEV-VAD (endpointing sans ASR sur
Qwen3-ASR-0.6B, [arXiv 2611.15362](https://arxiv.org/pdf/2611.15362)),
détection multilingue par encodeurs gelés
([arXiv 2610.39755](https://arxiv.org/pdf/2610.39755)).

---

## 4. Front C — la diarisation en ligne

Mon idée d'empreintes vocales + seuil de similarité est l'approche d'il y a
cinq ans. L'état de l'art fait de la **diarisation en ligne de bout en bout**.

**NVIDIA Streaming Sortformer 4spk v2** *(tout vérifié sur la
[fiche](https://huggingface.co/nvidia/diar_streaming_sortformer_4spk-v2))* :

- **4 locuteurs maximum**, sortie une matrice T×4 de probabilités d'activité,
  **une trame = 80 ms** ;
- un **cache de locuteurs** maintient l'identité d'un bloc à l'autre, sans
  étape de ré-étiquetage ;
- quatre réglages de latence, avec le facteur temps-réel mesuré sur RTX 6000 Ada :

  | réglage | latence | RTF |
  |---|---|---|
  | ultra basse | **0,32 s** | 0,180 |
  | basse | 1,04 s | 0,093 |
  | haute | 10,0 s | 0,005 |
  | très haute | 30,4 s | 0,002 |

- qualité : **DER 6,91 %** sur CALLHOME-part2 2 locuteurs à 0,32 s avec
  post-traitement ; 18,91 % sur DIHARD III Eval complet à 1,04 s ;
- 117 M paramètres, licence **CC-BY-4.0**, exécution par **NeMo** ou par un
  **GGUF officiel** (147 Mo en q8_0) via NeMo-Speech.cpp ; **pas d'ONNX** ;
- **réserve majeure** : « entraîné principalement sur de l'anglais […] les
  performances peuvent se dégrader sur de la parole non anglaise ». Or l'usage
  visé est l'anime japonais. **C'est précisément le cas où ça risque de moins
  bien marcher** — à mesurer avant d'y croire ;
- un successeur existe déjà, **Nemotron-3-Diarization**, qui monte à 8
  locuteurs.

---

## 5. Front D — la politique de traduction simultanée

### Ce que j'avais écrit sans le savoir

Après l'échec du préfixe glissant, j'avais noté dans le CHANGELOG : « il faut
un alignement source/cible, pas une règle de trois ». C'est **mot pour mot** la
thèse d'**AlignAtt** *([arXiv 2305.11408](https://arxiv.org/pdf/2305.11408))* :
utiliser les poids d'attention pour savoir quels jetons de sortie reposent déjà
sur de l'audio stable, et n'émettre que ceux-là. L'article annonce jusqu'à
**2 points de BLEU** de mieux qu'EDAtt à latence égale, et la méthode était
encore qualifiée d'état de l'art en 2024. Les travaux IWSLT 2026 l'adaptent aux
LLM décodeur-seul
*([AlignAtt4LLM, arXiv 2606.03967](https://arxiv.org/abs/2606.03967))*.

### Et la bonne nouvelle : c'est faisable ici, sans rien télécharger

**Vérifié localement le 5 décembre 2026**, sur l'installation du projet :

```
ctranslate2 4.8.2  |  faster_whisper 1.2.1
ctranslate2.models.Whisper.align(...) -> WhisperAlignmentResult
   .alignments = paires (indice de jeton, indice de trame audio)
```

Autrement dit, CTranslate2 **expose bien l'alignement attention → audio**, et
`faster_whisper.find_alignment` s'en sert déjà pour les horodatages de mots.
Or `streaming.py:_decode` demande **déjà** `word_timestamps=True` et construit
des `Word(texte, start, end)`.

**Le projet calcule donc déjà, à chaque cycle, exactement la donnée dont
AlignAtt a besoin — et ne s'en sert pas pour décider quoi afficher.** La
décision d'affichage est prise par LocalAgreement-2, qui coûte un cycle
d'attente supplémentaire (~650 ms sur les ~0,8 à 1,7 s de latence totale).

Une politique de type AlignAtt s'écrirait ici sans nouveau modèle : **n'émettre
que les mots dont la fin alignée précède d'au moins *f* trames la fin du
tampon**, et retenir le reste. C'est la piste la moins chère du document.

### L'alternative structurelle : arrêter la cascade

Le projet est une **cascade** : Whisper → NLLB. Les latences s'additionnent et
les erreurs de transcription se propagent dans la traduction. La traduction
directe de la parole (SeamlessM4T et successeurs) supprime l'étage
intermédiaire. Contrepartie sérieuse pour nous : on perdrait la transcription
dans la langue source, qui est la moitié du produit — le fichier `.md`, la vue
paroles, le pinyin. **À ne pas faire sans raison forte.**

---

## 6. Classement coût / bénéfice pour *ce* projet

Contraintes qui filtrent tout : 100 % local, Windows, une RTX 3070 Ti Laptop
8 Go déjà occupée par Whisper **et** NLLB, et trois langues source en/zh/ja.

| # | piste | coût | bénéfice attendu | risque |
|---|---|---|---|---|
| **1** | **Smart Turn v3.2** pour la fin de phrase | 8 Mo, CPU, BSD-2, aucune VRAM | règle le chantier 2 que j'ai raté deux fois ; coupe plus tôt et plus juste | faible — tourne hors GPU, japonais et chinois couverts |
| **2** | **Politique type AlignAtt** à la place de LocalAgreement-2 | **zéro téléchargement**, pur algorithme sur des données déjà calculées | jusqu'à ~650 ms de latence en moins | moyen — il faut régler *f* et vérifier qu'on ne gagne pas en latence ce qu'on perd en stabilité |
| **3** | **Streaming Sortformer** pour les voix | 147 Mo, NeMo ou GGUF, GPU partagé | règle le chantier 3 proprement | **élevé** : entraîné surtout sur de l'anglais, et l'usage visé est japonais |
| **4** | **Nemotron 3.5 ASR Streaming** à la place de Whisper | gros chantier, Windows non supporté officiellement | supprime le re-décodage, latence structurelle divisée | **élevé** : CER mandarin ~20 %, portage Windows incertain, perte probable de qualité hors-ligne |

Le classement n'est pas discutable sur les deux premières lignes : **1 et 2
sont presque gratuits et attaquent les deux échecs documentés de cette
semaine.** Les lignes 3 et 4 sont de la recherche, pas de l'ingénierie.

---

## 7. Les expériences décisives

Chacune est conçue pour **pouvoir échouer**, et pour échouer vite.

**E1 — Smart Turn contre nos 900 ms.** Prendre 30 pauses réelles extraites de
vrais enregistrements (anime, cours, discussion), étiquetées à la main en
« fin de phrase » / « pause interne ». Mesurer taux de bonne décision et temps
gagné. *Critère d'abandon : moins de 80 % de bonnes décisions, ou un gain
médian sous 200 ms.*

**E2 — AlignAtt contre LocalAgreement-2.** Rejouer le même audio dans les deux
politiques, mesurer (a) la latence d'apparition de chaque mot, (b) le nombre de
mots affichés puis corrigés, (c) le WER final. *Critère d'abandon : plus de
mots repris qu'aujourd'hui pour moins de 300 ms gagnés.*

**E3 — Sortformer sur du japonais.** C'est la réserve explicite de la fiche du
modèle : il faut la tester avant tout. Dix extraits de dialogue japonais à deux
voix, DER mesuré. *Critère d'abandon : DER au-delà de ~25 %, où la
segmentation par changement de voix ferait plus de mal que de bien.*

**E4 — Nemotron contre Whisper, japonais.** Le seul qui justifierait le gros
chantier. Même audio, comparer CER et latence perçue. *Critère d'abandon :
CER nettement pire que Whisper large-v3-turbo sur notre matériel réel — les
11,48 % annoncés sont sur FLEURS, qui est de la lecture propre, pas de
l'anime.*

Ordre recommandé : **E1, puis E2**, qui sont peu chers et répondent à des
échecs déjà constatés. E3 et E4 seulement si les deux premières passent.

---

## 8. Hors de portée, et pourquoi

- **Kyutai STT / DSM** — la meilleure architecture du lot, mais anglais et
  français seulement.
- **Entraînement ou fine-tuning (LoRA, QLoRA)** — il faudrait constituer un
  corpus aligné audio/texte du domaine visé. Le coût est dans les données, pas
  dans le calcul, et il n'a pas bougé.
- **SoundStorm et la génération audio** — autre tâche (§0).
- **Traduction directe parole→texte** — supprimerait la transcription source,
  qui est la moitié du produit (§5).

---

## 9. Corrections à apporter à `ARCHITECTURE.md`

1. **§9 point 4** affirme qu'il n'existe pas de transducteur streaming pour le
   japonais. **Faux depuis Nemotron 3.5** — corrigé dans le même commit que ce
   document.
2. **§5** présente LocalAgreement-2 sans dire qu'il est déprécié en amont et
   qu'une politique par alignement existe. À compléter si la piste 2 aboutit.

---

## 10. Sources

Lues directement : fiches de modèle
[Nemotron 3.5 ASR Streaming Multilingual](https://huggingface.co/nvidia/NVIDIA-Nemotron-3.5-ASR-Streaming-Multilingual-0.6b)
et [Streaming Sortformer 4spk v2](https://huggingface.co/nvidia/diar_streaming_sortformer_4spk-v2),
dépôt [pipecat-ai/smart-turn](https://github.com/pipecat-ai/smart-turn),
dépôt [ufal/SimulStreaming](https://github.com/ufal/SimulStreaming).

Articles : [AlignAtt](https://arxiv.org/pdf/2305.11408) ·
[AlignAtt4LLM, IWSLT 2026](https://arxiv.org/abs/2606.03967) ·
[Delayed Streams Modeling](https://arxiv.org/html/2509.08753v1) ·
[Streaming Sortformer](https://huggingface.co/papers/2507.18446) ·
[Whisper-Streaming](https://arxiv.org/pdf/2307.14743) ·
[WhisperRT](https://arxiv.org/pdf/2508.12301) ·
[JEV-VAD](https://arxiv.org/pdf/2611.15362).

Non vérifié, cité comme tel : [Inworld SAVA](https://inworld.ai/blog/introducing-sava),
classements de modèles open source 2026
([Northflank](https://northflank.com/blog/best-open-source-speech-to-text-stt-model-in-2026-benchmarks)),
et [WhisperLiveKit](https://github.com/QuentinFuxa/WhisperLiveKit), projet
local qui combine déjà ASR en flux, diarisation et traduction — à étudier comme
antériorité.

Vérification locale : `ctranslate2` 4.8.2 et `faster_whisper` 1.2.1 sur
l'installation du projet, 5 décembre 2026.

---

## 11. Résultats — Smart Turn appliqué (5 décembre 2026)

La piste 1 est faite et mesurée. Deux choses à retenir, dont une qui change
le diagnostic du projet.

**Le protocole de E1, tel qu'écrit au §7, était faux.** Il proposait de
comparer Smart Turn à la règle des 900 ms. Or cette règle est précisément ce
qu'on soupçonne d'être faux : on ne mesurait donc qu'un accord avec
l'existant, et chaque désaccord était compté comme une erreur alors que le
désaccord est le but. Première version du verdict : « aucun seuil
exploitable, 62 à 89 % de coupures à tort ». Elle était à l'envers.

**La bonne référence existait déjà sur le disque** : les 238 énoncés que le
programme avait lui-même enregistrés. Longueur médiane **54 mots**, **3
phrases par énoncé**, 72,7 % en contiennent au moins deux. Et la durée
médiane valait exactement 20,0 s, soit `max_speech_s` : **la règle des 900 ms
ne fermait presque jamais**, c'est la purge de sécurité qui découpait, en
plein mot. Le défaut n'était donc pas la latence mais la taille de l'unité —
et c'est la cause directe des traductions lentes, puisque NLLB recevait trois
phrases à la fois.

**E1b, protocole valide** : référence = décodage complet de chaque énoncé
(beam search, contexte entier). La ponctuation d'un décodage complet est
fiable ; ce que le §3 réfutait, c'était celle d'un décodage **partiel** d'un
tampon qui grandit. Deux questions différentes.

| seuil | coupures | sur une fin de phrase | en plein milieu | fins attrapées |
|---|---|---|---|---|
| 0,50 | 244 | 79,9 % | 20,1 % | 77 % |
| **0,95** | **193** | **88,6 %** | **11,4 %** | **68 %** |
| 0,98 | 133 | 92,5 % | 7,5 % | 48 % |

**Effet après câblage**, même audio, même code : l'énoncé médian passe de
**20,0 s / 55 mots / 3,5 phrases** à **5,4 s / 16 mots / 1,43 phrase** sur une
session, et à 4,3 s / 13 mots / 1,40 sur l'autre. Coût 1,2 % du temps réel sur
CPU, zéro VRAM.

### Ce que ça change pour la suite

1. **AlignAtt (piste 2) devient plus intéressant encore.** Avec des énoncés
   d'une phrase, le `target_prefix` de NLLB reste sous la laisse de 12 jetons
   au lieu de la crever dès le premier tiers. Les deux pistes se renforcent.
2. **Le périmètre linguistique est corrigé.** Priorité réelle : anglais,
   puis chinois, français, japonais. Smart Turn couvre les quatre. Et
   Kyutai DSM, que le §2 écartait sur le seul japonais, couvre en fait les
   langues n°1 et n°3 — l'écarter était une erreur de cadrage.
3. **Combiner les modèles est la bonne architecture**, et le routeur existe
   déjà : `asr.py` verrouille la langue par un vote sur les premiers énoncés.
   Un seul ASR chargé à la fois, choisi à ce verrou, tient dans les 8 Go.

### Sur le full duplex

Un modèle full duplex (Moshi et ses suites) résout « quand est-ce que je
parle, moi » — un problème d'agent qui répond, que ce projet n'a pas. Mais sa
**moitié acquisition** est exactement ce qui manque ici : consommation
continue à cadence fixe, émission permanente, le silence étant un jeton comme
un autre, donc aucune porte et aucun minuteur. Cette moitié existe isolée
sous le nom de **Delayed Streams Modeling**, par le même laboratoire. Viser
le full duplex serait surdimensionné ; viser son mode d'acquisition, c'est
viser DSM ou un transducteur.

## 12. AlignAtt : mesuré, dominé, et pourquoi ce n'est pas une réfutation

La piste 2 du §6 annonçait « jusqu'à ~650 ms de latence en moins, zéro
téléchargement ». Mesurée, elle ne tient pas.

Rejeu de 25 énoncés réels, même décodeur, même cycle de 0,65 s :

| politique | retard médian | WER |
|---|---|---|
| **agreement** | 1,01 s | **7,2 %** |
| alignatt, marge 0,15 | 0,45 s | 31,9 % |
| alignatt, marge 0,25 | 0,57 s | 18,5 % |
| alignatt, marge 0,35 | 0,68 s | 14,0 % |
| alignatt, marge 0,50 | 0,84 s | 12,3 % |
| alignatt, marge 0,80 | 1,11 s | 10,3 % |

Dominé partout. **Mais ce n'est pas l'AlignAtt publié qui perd** : ce que
j'ai implémenté est un substitut par horodatage — figer les mots dont la fin
tombe avant une marge. Le vrai AlignAtt lit, à chaque pas de décodage, la
trame audio sur laquelle le jeton courant porte son attention. Les bornes de
mots de Whisper sont obtenues après coup par DTW puis filtre médian, et sont
notoirement approximatives au bord du tampon : le substitut hérite de cette
imprécision, et c'est précisément au bord que la décision se joue.

**Ce qu'un essai fidèle demanderait** : exploiter les paires (jeton, trame)
brutes de `ctranslate2.models.Whisper.align()` au lieu des bornes de mots
lissées que `find_alignment` en dérive. La donnée est accessible — c'est la
vérification du §5 — mais ce n'est pas la même donnée que celle que j'ai
utilisée ici. Le §6 surestimait donc la piste 2 : elle n'est pas gratuite,
elle demande de descendre sous l'API de faster-whisper.

**Et une observation qui vaut pour la suite** : avec des énoncés d'une phrase,
le retard médian est de ~1,0 s et il est dominé par le cycle de 0,65 s plus
l'attente d'accord. Ce sont les deux termes à attaquer, pas la politique de
validation.

## 13. Le figement et l'oubli sont deux décisions (5 décembre 2026)

Le §12 concluait qu'AlignAtt était dominé. L'autre session a ensuite livré un
harnais de mesure (`bench.py`) et deux chiffres qui obligeaient à y revenir :
un décodage coûte **289 ms + 26 ms par seconde de tampon**, et LocalAgreement-2
dépense environ **1,06 s à confirmer un mot déjà juste à l'écran**. Le gain
potentiel d'AlignAtt était donc là, pas dans le temps GPU.

### Ce que la relecture du code a établi avant toute mesure

Personne n'attend le figement. `app.py:1344` nourrit le traducteur avec
`st.text_so_far()`, soit **figé + provisoire**. `app.py:1338` envoie les deux à
l'écran dans le même souffle, le provisoire simplement d'une autre teinte.

Le bénéfice publié d'AlignAtt ne se transpose donc pas : il est mesuré sur des
systèmes qui n'affichent **que** le texte figé, où retarder le figement retarde
vraiment la lecture. Ici le provisoire est lisible tout de suite, donc le gain
de latence s'évapore par construction et il ne reste que le risque.

La mesure A/B le confirme sans ambiguïté : **l'affichage médian ne bouge pas**
sur toutes les variantes essayées — 0,80 à 0,96 s — alors que le figement varie
de 1,08 à 1,93 s.

### Le facteur confondu, et comment il a été levé

Premier balayage (8 extraits × 3 essais, entrelacés) : AlignAtt coûte 11 points
de WER à marge 0,25. Mais son tampon tombait de 3,13 s à 1,64 s, parce que
`step()` renvoyait `trim = settled[-1].end` **quelle que soit la politique** :
figer plus tôt jette l'audio plus tôt. Impossible de départager l'irréversibilité
du figement et la famine du décodeur.

D'où `keep_s`, qui sépare les deux décisions que les deux politiques publiées
traitent comme une seule : « ce mot est définitif à l'écran » et « on peut
oublier son audio ». Elles les confondent parce que re-décoder est supposé cher.
Sur ce matériel c'est faux : l'encodeur de Whisper rembourre à 30 s quoi qu'on
lui donne, donc garder deux secondes de plus coûte une cinquantaine de ms.

À tampon tenu, AlignAtt passe de 23,1 % à 15,0 % de WER. **Huit des onze points
venaient de la famine.** Mais il reste dominé : 15,0 % et 10,8 % contre 8,3 %
pour LocalAgreement-2 à rétention égale.

### Le résultat, qui n'est pas celui que l'expérience cherchait

Le témoin gagne. La politique livrée, inchangée, avec seulement la rétention :

| `keep_s` | WER médian | WER moyen | affichage p50 | figement p50 | réécritures/mot | décodage p50 |
|---|---|---|---|---|---|---|
| **0** (publié) | 12,8 % | 21,3 % | 0,854 s | 1,907 s | 0,150 | 354 ms |
| 1 s | 8,2 % | 12,6 % | 0,851 s | 1,938 s | 0,120 | 369 ms |
| **2 s** | 3,7 % | 9,2 % | 0,835 s | 1,929 s | 0,100 | 383 ms |
| 3 s | 5,6 % | 9,0 % | 0,861 s | 2,010 s | 0,145 | 398 ms |
| 4 s | 2,1 % | 7,6 % | 0,863 s | 1,945 s | 0,120 | 410 ms |

Aucun des huit extraits ne régresse ; quatre tombent à 0 % d'écart avec le
décodage hors-ligne. Un extrait difficile passe de **95,5 %** de WER — un échec
quasi total — à 29,5 %.

Le tampon **maximum** observé *baisse* : 8,12 s à 2 s de rétention contre 9,48 s
sans. Avec du contexte le décodeur fige plus régulièrement, donc il rogne plus
souvent ; sans contexte il reste parfois bloqué sans rien figer et le tampon
s'emballe. La rétention ne gonfle pas le pire cas, elle le réduit.

**Valeur retenue : 2 s.** Le grand pas est entre 0 et 2 s. Au-delà, 3 s mesure
*pire* que 2 s en médiane et équivalent en moyenne : ces trois points ne sont pas
distingués par ces données, et préférer 4 s serait relire le bruit.

### La lecture générale

Rogner n'achète presque rien et coûte du contexte. Pour des énoncés plus courts
qu'une dizaine de secondes — ce que Smart Turn produit désormais, médiane 5,4 s —
la bonne politique est de ne quasiment pas rogner. Les politiques publiées
rognent parce qu'elles ont été conçues sur des architectures où le coût du
décodage croît avec la longueur de l'entrée ; ce n'est pas le cas d'un encodeur
à fenêtre fixe.

### Ce qui reste ouvert

1. **Le seuil de rétention au-delà de 2 s n'est pas résolu.** Il faudrait plus
   d'extraits, et surtout un jeu où un seul extrait difficile ne domine pas la
   moyenne (ici l'écart médian et l'écart moyen ne classent pas pareil).
2. **Le risque de double figement** est contenu par 20 ms de jeu sur les bornes
   de mots (`streaming.py`, filtre de `_held`). Il n'a pas été observé, mais il
   n'est pas prouvé impossible : des bornes qui dérivent de plus de 20 ms entre
   deux décodages dupliqueraient un mot à l'écran.
3. **AlignAtt fidèle** reste à essayer, via les paires (jeton, trame) brutes de
   `ctranslate2.models.Whisper.align()` — cf. §12. Le résultat ci-dessus ne le
   réfute pas davantage que le §12 : il montre seulement qu'à rétention égale
   mon substitut par horodatage reste dominé.
4. **Ne plus rogner du tout** pour les énoncés courts, au lieu de 2 s, est la
   suite logique : si rogner n'achète rien, pourquoi rogner. Le coût est borné
   par `max_speech_s = 20 s`, soit environ +520 ms de décodage dans le pire cas,
   ce qui dépasserait le cycle. C'est donc un arbitrage à mesurer, pas une
   évidence.

*(Les points 1 et 2 ci-dessus sont périmés : voir §14. Le seuil a été mesuré
sans pouvoir être départagé, et le double figement n'est pas un risque mais un
défaut observé.)*

## 14. Ce que la rétention achète, et le défaut qu'elle introduit (6 décembre 2026)

Le §13 fixait `keep_s = 2.0` et laissait deux questions ouvertes : la valeur
au-delà de 2 s, et un risque de double figement jugé contenu. Les deux points
sont périmés. **Le premier n'a pas de réponse dans ces données, et le second
n'est pas un risque : c'est un défaut mesuré.**

### Pourquoi les trois premiers balayages se contredisaient

Trois jeux de mesures existaient : le mien sur 8 extraits, celui de la session
`main` sur les mêmes 8, et rien d'autre. Ils donnaient trois classements
différents de la plage 1–4 s, non monotones et en sens contraires. La cause
n'était pas le nombre d'essais.

La médiane agrégée, qui est ce que `bench.py compare` sait lire, **mélange la
difficulté de l'extrait et l'effet de la variante**. Or la difficulté domine
largement : d'un extrait à l'autre l'écart au décodage hors-ligne va de 0 % à
52 %, quand la rétention en déplace 5. Un classement lu là-dessus dépend de
quels extraits sont tombés dans l'échantillon.

La comparaison appariée annule cette difficulté : chaque variante rencontre
chaque extrait, et c'est la différence par extrait qui est testée.
L'**unité indépendante est l'extrait, pas le rejeu** — huit reprises du même
audio ne sont pas huit observations, les traiter comme telles resserrerait
l'intervalle en prétendant des preuves qui n'existent pas. D'où
`bench.py paired` : médiane par extrait, puis Wilcoxon apparié entre extraits,
avec l'estimé de Hodges-Lehmann pour la taille de l'effet.

Appliquée à mes propres 8 extraits, elle donnait déjà la réponse : rétention
contre absence, 8 extraits sur 8 plus bas, p = 0,008 ; entre 1 et 4 s, tous les
p ≥ 0,19 avec trois ex aequo sur cinq comparaisons. **Fixer 2 s sur ces
chiffres était lire du bruit**, et la médiane agrégée l'avait caché.

### Le jeu d'épreuve élargi

20 extraits de 10 s tirés de 18 enregistrements de séance différents (contre 8
venant de 6), plus les deux témoins, 8 essais entrelacés, 960 rejeux. Les
comptes de jetons distincts sont homogènes (21 à 36), là où l'ancien jeu avait
un extrait qui dominait la moyenne.

| `keep_s` | écart hors-ligne | mots repris | affichage p50 | tampon max | décodage p50 |
|---|---|---|---|---|---|
| 0 s | 16,3 % | 39,4 % | 1,04 s | 3,67 s | 344 ms |
| 1 s | 11,2 % | 25,4 % | 0,99 s | 4,60 s | 353 ms |
| 2 s | 14,1 % | 23,4 % | 0,93 s | 5,14 s | 362 ms |
| 3 s | 10,5 % | 22,9 % | 0,96 s | 6,14 s | 373 ms |
| 4 s | 7,8 % | 24,5 % | 0,96 s | 7,04 s | 378 ms |
| 6 s | 9,4 % | 20,6 % | 1,01 s | 8,54 s | 396 ms |

**Ce qui est établi.** La rétention bat son absence : cinq comparaisons, même
sens, 15 à 16 extraits sur 20 plus bas, p de 0,007 à 0,079 ; et les mots repris
passent de 39 % à environ 23 %, à latence d'affichage inchangée. Le coût est
monotone et sans exception : **+1 s de tampon et +9 ms de décodage par seconde
de rétention**.

**Ce qui ne l'est pas.** La plage 1–6 s. Une seule paire survit à la correction
pour quinze comparaisons, et elle est isolée dans un motif non monotone.
Surtout, le rang de 2 s change selon l'échantillon : meilleur de tous sur les 8
extraits, au-dessus de ses deux voisins sur les 20. Un classement qui s'inverse
avec l'échantillon n'est pas un classement.

### Le défaut : un mot sur quatre extraits est figé deux fois

Le détecteur de doubles écrit par la session `main` comptait 47 doubles à
rétention nulle — là où le mécanisme qu'il surveille **ne peut pas s'exécuter**.
Cause : il comparait `c.start < a.end` alors qu'un mot figé conserve les
horodatages **du tampon dans lequel il a été décodé**, et chaque rognage déplace
l'origine de ce tampon. Sur un extrait de dix secondes les horodatages de
`state.committed` redescendent six fois à zéro. `Tracker.observe` connaissait
l'invariant et ajoutait `abs_off` ; le détecteur, non. Corrigé dans `replay`,
qui convertit les bornes au cycle même — seul endroit où l'origine existe
encore.

Le détecteur corrigé donne **0 double à rétention nulle**, comme il le doit, et
des doubles à **toutes** les valeurs non nulles, sans tendance : 18, 9, 7, 11,
13 sur 40 rejeux pour 1, 2, 3, 4 et 6 s. Visible en clair dans le texte figé :
« A series of hydraulic **projects projects** ».

**La cause est structurelle, pas de la malchance.** Le rognage vaut
`end - keep_s`, donc la frontière de rétention tombe *par construction* sur une
fin de mot. La trace le montre : `resources.[1,60-2,00]`, `economic[1,40-2,00]`,
`development.[1,44-1,98]` pour un seuil à 2,02. Whisper déplace ses frontières
de quelques dizaines de millisecondes entre deux décodages, soit l'ordre de
grandeur des 20 ms de jeu. Le test est donc un tirage au sort à chaque cycle.
Élargir le jeu ne corrigerait rien : cela déplacerait le tirage, et écarterait
en plus de la parole neuve.

### Pourquoi ce défaut interdit de choisir la valeur maintenant

Un mot figé en double est une **insertion** : il gonfle l'écart mesuré. Apparié
par extrait, un rejeu qui contient un double mesure **+4,38 points**
(p = 0,0017) ; et une insertion sur un rejeu de 29 mots vaut mécaniquement
3,4 points. Le double *est* l'erreur, pas le symptôme d'un décodage dégradé. Il
touche **51 rejeux sur 200**.

La distorsion injectée vaut donc 0 à 4 points, sans tendance, **dans la plage
même qu'il s'agissait de classer**. C'est l'explication du désaccord entre les
trois premiers jeux de données. La conclusion n'est pas « 2 s » ni « 4 s » :
c'est qu'il faut corriger le figement en double, puis remesurer, et seulement
ensuite arrêter la valeur.

### Ce qui reste ouvert

1. **La valeur de `keep_s`**, à reprendre après correction du double figement.
   Les deux axes monotones (tampon, décodage) argumentent pour la plus petite
   valeur après saturation de la stabilité, qui est atteinte dès 2 s — mais
   l'écart au hors-ligne, lui, est contaminé.
2. **Le tampon maximum** croît d'une seconde par seconde de rétention et atteint
   10,8 s à 6 s de rétention. Borné par `max_speech_s = 20 s`, il finira par
   peser sur les énoncés longs : c'est la contrainte qui décidera du plafond.
3. **Les points 3 et 4 du §13 tiennent** (AlignAtt fidèle ; ne plus rogner du
   tout). Le point 4 devient plus plausible : si le bénéfice sature et que le
   coût est linéaire, le plafond est fixé par le tampon, pas par la précision.

### Après correction : le désordre était le défaut

Correctif choisi : **une garde au figement** plutôt qu'un meilleur filtre. Un
premier candidat ancrait le filtre sur le texte des mots retenus ; mesuré dans le
même processus que le code d'origine, il passait de 58 à 44 doubles au total mais
en ajoutait à 3 s (9 → 15) — il déplaçait l'heuristique sans rien garantir, et a
été rejeté. La garde refuse au figement un mot qui répète le précédent sur de
l'audio qui le chevauche : c'est la négation exacte du critère du détecteur, donc
zéro double par construction, et un vrai « that that » passe. Elle exige des
horodatages absolus dans `state.committed`, ce qui corrige au passage la dent de
scie qui faussait le détecteur.

Même jeu, 960 rejeux, code corrigé :

| `keep_s` | écart hors-ligne | mots repris | affichage p50 | tampon max | doubles |
|---|---|---|---|---|---|
| 0 s | 17,0 % | 32,3 % | 0,86 s | 3,53 s | 0 |
| 1 s | 12,3 % | 27,8 % | 0,86 s | 4,56 s | 0 |
| 2 s | 10,0 % | 25,3 % | 0,80 s | 5,14 s | 0 |
| 3 s | 9,6 % | 24,0 % | 0,81 s | 6,00 s | 0 |
| 4 s | 8,0 % | 22,8 % | 0,81 s | 6,83 s | 0 |
| 6 s | 5,5 % | 22,2 % | 0,82 s | 8,37 s | 0 |

**Zéro double, partout.** Et la non-monotonie a disparu : l'écart décroît
régulièrement, ce qui confirme que le désordre des trois premiers jeux venait du
défaut et non de l'échantillon.

**La rétention contre son absence** est maintenant nette : cinq comparaisons,
p ≤ 0,004, 15 à 17 extraits sur 20 plus bas, Hodges-Lehmann de +5,7 à
+8,6 points.

**Au-delà de la première seconde**, aucune paire n'est significative (plus petit
p = 0,088) et la tendance non plus : pente médiane −0,19 point par seconde,
11 extraits sur 20, p = 0,099. Le coût, lui, est certain : +0,8 s de tampon et
+7 ms de décodage par seconde. **`keep_s = 2.0` est conservé, mais pas comme un
optimum** : comme une marge au-delà de la marche qui compte, à coût faible. La
justification du §13 (« 2 s est la meilleure valeur ») était fausse, la valeur
ne l'est pas.

Reste ouvert : départager 1 à 6 s demanderait bien plus d'extraits — l'effet
recherché, s'il existe, est de l'ordre de 0,2 point par seconde ; et le plafond
réel sera fixé par le tampon sur les énoncés longs, pas par la précision.

