<!-- =========================================================================
Programme          : README.md (Documentation Utilisateur APC GemBox Live)
Chef de Projet     : Mister Ed'
Assistant en chef  : Gemini
========================================================================== -->

# 🎹 APC GemBox Live — Clip Launcher, Looper & DJ Player

> **Version 3.0** • Station autonome dédiée au contrôleur **Akai APC mini MK2**
> Conçue et développée par **Mister Ed ©** & son assistant en chef **Gemini** 🎛️

**APC GemBox Live** transforme votre **Akai APC mini MK2** en une station complète de lancement de clips multi-pages (256 pads), d'édition audio, de bouclage temps réel, de warping rythmique, de synchronisation MIDI et de mixage DJ, prête à l'emploi en live comme en studio.

---

## ✨ Fonctionnalités principales

- **Grille Multi-Pages 4 × (8×8) = 256 Pads synchronisés (Écran + LEDs RGB MK2)** :
  - **4 banques indépendantes (`PAGE A`, `PAGE B`, `PAGE C`, `PAGE D`)** par preset avec témoin lumineux (`*`) sur les pages occupées, basculement instantané sans jamais couper l'audio en cours sur les autres pages, et **retour automatique sur la `PAGE A`** au démarrage et à chaque chargement/rappel de preset.
  - **Isolation visuelle & matérielle** : les pads actifs, les barres de progression et les LEDs RGB de l'APC mini MK2 reflètent uniquement la page affichée, tandis que les clips lancés sur les autres pages continuent de tourner en parallèle.
  - **Sélection rectangulaire MultiPads (`Shift + Glisser` à la souris)** : ouvre un menu radial par lot permettant d'activer/désactiver le Warp, basculer Loop/1-Shot, copier, déplacer ou supprimer toute une zone de pads (y compris entre les pages).
  - Pads avec relief tactile (`raised` / `sunken`), lancement de clips individuels ou de scènes complètes (`▶` / boutons latéraux `112..119` avec retour lumineux : éteint, vert fixe ou vert clignotant, et arrêt de la scène au second clic).
  - **Enchaînements automatiques de scènes (`AUTO : ON / OFF`)** : clic droit sur un bouton `SCENE 1..8` pour programmer la transition après `N` mesures (*Suivante*, *Précédente*, *S1*, *Aléatoire sans répétition*, *Stop All*, ou **saut précis vers une scène et une page cible `A..D`**, ex. `S8 → B:S1`).
  - Enchaînement séquentiel intelligent des scènes actives via **`SCENE ▲`** et **`SCENE ▼`** (saute automatiquement les scènes vides et coupe les pistes inutilisées).
  - Modes de lecture **Loop** (vert fixe) et **1-Shot** (clignotant vert/blanc) accessibles par clic droit via le **menu radial**.
  - **Transitions audio douces sans clic (Fade-In / Fade-Out automatiques)** : enveloppe d'attaque de **15 ms** au lancement et fondu de sortie progressif de **65 ms** à l'arrêt de chaque clip, éliminant toute coupure brutale ou clic numérique.
  - **Barres de progression temps réel** intégrées dans chaque pad actif (jaune vif en lecture, bleu roi en enregistrement) avec **graduations verticales des mesures** qui s'adaptent automatiquement au BPM et à la signature rythmique.
  - Retour visuel d'attente (`⏳` + cadre jaune vif + LED jaune MK2) lorsque le déclenchement d'un clip est calé sur la mesure suivante.
  - Glisser-déposer de fichiers audio (`.wav`, `.ogg`, `.mp3`, `.flac`) et déplacement/échange entre pads.

- **Clip Workbench — Éditeur audio intégré (`Infos Clip` → `✂ Éditer`)** :
  - **Forme d'onde interactive** calée sur la largeur de l'application avec graduations automatiques des mesures (`M1`, `M2`...) et des temps.
  - **Zoom & Navigation fluide** : zoom horizontal de `1x` à `128x` (molette ou boutons `- / + / 1x`) et glissement latéral par **clic molette glissé**.
  - **Découpe chirurgicale & Snap libre par défaut (`OFF`)** : curseurs `Start` (vert) et `End` (rouge) libres par défaut (`Snap : OFF`) pour un calage au sample près, avec magnétisme rythmique activable à la demande (`1/4 Temps`, `1 Temps`, `1 Mesure`) et raccourcis DJ en mesures exactes (`1M`, `2M`, `4M`, `8M`, `16M`).
  - **Traitements & Pré-écoute temps réel** : lecture en boucle avec **tête de lecture jaune temps réel**, fondus anti-clic (`Fade In / Fade Out`), réglage de **Gain (dB)** et **Normalisation (`-0.5 dB`)** avec visualisation instantanée de l'amplitude sur la forme d'onde, inversion (`Reverse`), et sauvegarde sur le pad d'origine ou sur un pad libre.

- **Warping dynamique WSOLA (sans altération du pitch)** :
  - **Détection automatique du BPM** (depuis le nom du fichier ou par analyse des transitoires) et correction rapide **`BPM ÷2` / `BPM ×2`** depuis la fenêtre **Infos Clip**.
  - **Time-Stretch WSOLA vectorisé NumPy** à pitch constant, exécuté en arrière-plan sans jamais bloquer l'interface.
  - **Indicateurs visuels & cache persistant** : Badge **`W` rouge** lorsqu'un clip warpé attend d'être synchronisé au tempo actuel, **`W` bleu** dès qu'il est calé via le bouton **`⚡ WARP !`** ou **`⚡ WARP ALL !`** (avec mise en cache mémoire et sauvegarde directe dans les presets pour un rappel instantané).

- **Séparation IA en 4 Stems & Export Multipiste** :
  - **Éclatement IA par clic droit (`Stems IA (4)`)** : sépare automatiquement n'importe quel morceau ou boucle en 4 pistes indépendantes (**`[DRUMS]`**, **`[BASS]`**, **`[OTHER]`**, **`[VOCALS]`**) placées sur les pistes libres à droite de la même scène, tout en conservant le BPM et l'état Warp du clip d'origine.
  - **Export Multipiste DAW (`Fichier → Exporter les Stems`)** : génère des pistes WAV 24-bit parfaitement alignées au temps 1 (avec volumes, panoramiques et mutes/solos de la console) prêtes à importer dans n'importe quel séquenceur.

- **Horloge musicale intelligente, Métronome découplé & MIDI Clock Out** :
  - Afficheur de statut encadré haute lisibilité (avec logos **APC** et **MISTER ED'**), compteur **`MESURE | TEMPS`** et LEDs de temps qui démarrent automatiquement dès le lancement d'un clip ou d'un enregistrement, se mettent en pause à l'arrêt et se réinitialisent par **double-clic** (ou via le bouton général **`⏹ ARRÊTER TOUT`**).
  - Bouton **`🔊 MÉTRO On / 🔇 MÉTRO Off`** agissant comme un **contacteur d'armement silencieux à l'arrêt** : il ne se fait entendre que pendant la lecture des clips, le décompte (`COUNT-IN`) ou l'enregistrement.
  - **Partage MIDI à chaud (`🟢 MIDI ACTIF` / `⏸ MIDI PAUSE`)** : libère instantanément les ports MIDI de l'APC mini MK2 d'un clic pour piloter un autre logiciel (DAW, *APC Light Show*, etc.) sans fermer l'application.
  - **MIDI Clock Out (24 PPQN)** : envoi automatique des messages MIDI `Start`, `Clock` et `Stop` vers n'importe quel port MIDI externe (boîte à rythmes, looper, synthétiseur, port virtuel) depuis le menu **`Contrôleur → ⏱ MIDI Clock Out`**.
  - **Quantification de lancement** au choix : **`INSTANT`**, **`1 TEMPS`**, **`1 MESURE`**, **`2 MESURES`** ou **`4 MESURES`**.

- **Enregistrement audio temps réel, Compensation de latence & Capture Master Mix (WAV 24-bit)** :
  - Compatible avec les interfaces audio professionnelles **ASIO** comme avec les pilotes standard de Windows (**MME**, **DirectSound**, **WASAPI** avec tampon haute stabilité `1024` samples sans dropout).
  - Sélection rapide de l'entrée audio, du mode **Mono / Stéréo** et de la **compensation de latence REC (`LAT : 0..300 ms`)** depuis la barre supérieure (sauvegardée automatiquement dans `config.json` et rappelée à chaque ouverture) pour caler la première attaque au sample près (`0.00s`), avec décompte visuel et sonore (`COUNT-IN`), Tap Tempo (`T`), signature rythmique (`2/4` à `7/8`) et longueur d'enregistrement automatique (`LEN-REC`).
  - **Enregistrement du Master Mix (`⏺ REC MIX`)** : arme la capture stéréo **WAV 24-bit** du bus Master (clips + effets Delay & Reverb, sans le clic du métronome) avec **démarrage automatique dès le premier son joué** et accès direct au dossier des mix via **`📂 MIXES`**.

- **Mixage, Effets stéréo & Contrôle Hardware complet** :
  - 8 faders de pistes + 1 fader **MASTER** (`CC 56`) avec rattrapage doux (*soft takeover*) et contrôle direct du volume du métronome via **`Shift + Fader MASTER`**.
  - Modes de faders : **`VOL`** (Volume), **`PAN`** (Panoramique), **`DEL (Send)`** (Délai stéréo) et **`REV (Device)`** (Bus de réverbération stéréo haute densité).
  - Gestion de piste **Mute (`M`)** et **Solo (`S`)** mutuellement exclusifs, **Clip Stop** et **Rec Arm direct** sur la grille matérielle.

- **Gestionnaire de Presets complets (4 Pages + Mixage + Warp + Follow Actions)** :
  - Sauvegarde et rappel instantané des **256 pads (Pages A, B, C, D)** incluant les fichiers audio déjà warpés, du BPM, de la signature rythmique, des règles d'enchaînement de scènes et de tous les réglages de console.
  - Restauration automatique des 4 pages du dernier set actif dès le redémarrage (positionné sur la **Page A**), et **alerte de confirmation avant fermeture (`EXIT` / `X`)** en cas de modifications non sauvegardées.

---

## 🚀 Démarrage rapide & Compilation (Windows)

1. Branchez votre **Akai APC mini MK2** (et votre interface audio / matériel MIDI si vous en utilisez).
2. Lancez **`dist\APC GemBox Live\APC GemBox Live.exe`** (ou générez une nouvelle release horodatée avec sauvegarde automatique des sources via **`py build_apc_gembox.py`**).
3. Au premier démarrage, choisissez votre **dossier de clips**, votre **dossier des Mix Master** et vos **entrées/sorties audio** (ASIO ou Windows MME / WASAPI) dans la fenêtre de configuration (**`⚙`**).
4. *(Optionnel)* Pour synchroniser un appareil externe au tempo d'*APC GemBox Live*, ouvrez le menu **`Contrôleur → ⏱ MIDI Clock Out`** et sélectionnez votre sortie MIDI.

> **Note Antivirus :** Lors du premier lancement, pensez à ajouter le dossier de l'application aux exceptions de votre antivirus (ex. Avast / Windows Defender) afin d'éviter toute analyse en bac à sable qui réinitialiserait votre configuration initiale.

---

## ⌨ Raccourcis Hardware (Akai APC mini MK2)

### Grille principale 8x8 (`0` à `63`)
- **Appui simple** : Lance ou arrête le pad sur la page active (ou **démarre immédiatement le décompte REC** sur un pad vide lorsque le mode **`REC ARM`** est actif).
- **`Shift` + Pad 1 (`56` - haut gauche)** : Bascule sur la **Page A**.
- **`Shift` + Pad 2 (`57` - haut gauche)** : Bascule sur la **Page B**.
- **`Shift` + Pad 3 (`58` - haut gauche)** : Bascule sur la **Page C**.
- **`Shift` + Pad 4 (`59` - haut gauche)** : Bascule sur la **Page D**.
- **`Shift` + Pad `S8, T1` (`0` - bas gauche)** : Interrupteur **`AUTO : ON / OFF`** des enchaînements automatiques de scènes (Follow Actions).

### Boutons latéraux droits (`112` à `119`)
- **Appui simple** : Lance la scène correspondante (`Scène 1` à `Scène 8`) ou l'arrête si elle joue déjà.
- **`Shift` + Bouton 1 (`112`)** : Mode boutons du bas → **Clip Stop**
- **`Shift` + Bouton 2 (`113`)** : Mode boutons du bas → **Solo**
- **`Shift` + Bouton 3 (`114`)** : Mode boutons du bas → **Mute**
- **`Shift` + Bouton 4 (`115`)** : Mode boutons du bas → **Rec Arm** (armement direct des pads libres de la grille)
- **`Shift` + Bouton 5 (`116`)** : Armer / Désarmer le **Métronome** (`🔊 On` / `🔇 Off`)
- **`Shift` + Bouton 6 (`117`)** : **Tap Tempo**
- **`Shift` + Bouton 7 (`118`)** : Bascule rapide de **Quantification** (`TEMPS` / `MESURE`)
- **`Shift` + Bouton 8 (`119`)** : **Stop Q** (arrêt quantifié des clips avec mise en pause du compteur)

### Boutons inférieurs (`100` à `107`) & Faders (`CC 48..56`)
- **Appui simple (`100..107`)** : Exécute l'action active (`STOP`, `SOLO`, `MUTE` ou `REC`) sur la piste correspondante.
- **`Shift` + Boutons 1 à 4 (`100..103`)** : Change le mode des faders (**`VOL`**, **`PAN`**, **`DEL (Send)`**, **`REV (Device)`**).
- **`Shift` + Bouton 5 (`104` / Up)** : Charge le **Preset précédent**.
- **`Shift` + Bouton 6 (`105` / Down)** : Charge le **Preset suivant**.
- **`Shift` + Bouton 7 (`106` / Left)** : Lance la **Scène précédente** (`SCENE ▲`).
- **`Shift` + Bouton 8 (`107` / Right)** : Lance la **Scène suivante** (`SCENE ▼`).
- **`Shift` + Fader MASTER (`CC 56`)** : Contrôle directement le **volume du métronome (`0%` à `150%`)**.

---

## 🙌 Crédits & Mot de Bienvenue

Conçu, imaginé et développé avec passion par **Mister Ed ©** et son assistant en chef **Gemini** 🎛️.

> **À tous les musiciens, beatmakers et bidouilleurs sonores qui vont essayer *APC GemBox Live* :**
> Branchez votre APC mini MK2, chargez vos meilleurs samples, envoyez le groove et laissez parler votre créativité — que ce soit pour improviser en studio ou faire vibrer la scène. Bon live à toutes et à tous ! 🎶

## 🔄 Mise à jour — Affichage MAX-Auto, ASIO 256/512 & fiabilisation

### Affichage proportionnel (`APCmini_scale.py` & menu `Affichage`)
- Paliers disponibles : **`MAX-Auto`**, **`100%`**, **`87.5%`** et **`75%`** (sauvegardés dans `config.json` sous la clé `ui_scale`).
- **`MAX-Auto`** interroge la zone utile réelle (`rcWork`, hors barre des tâches) de l'écran actif via `MonitorFromWindow` et `GetMonitorInfoW`, puis adapte la fenêtre et les widgets (y compris les logos d'en-tête) en multi-écrans.
- Le recalcul s'exécute fenêtre masquée (`withdraw()` / `deiconify()`), et le calage initial au lancement (`_fit_top_left` dans `APCmini_main.py`) respecte le facteur actif.

### Audio ASIO & périphériques (`APCmini_init_audio.py`, `APCmini_interface.py`)
- Verrouillage du tampon ASIO sur **`256`** ou **`512` samples** (`latency = asio_buf / samplerate`), évitant le repli à `2048` samples sur pilote Thesycon X-AIR.
- Libération explicite du flux (`del stream`) avec pause de 250 ms et jusqu'à 3 tentatives sur l'erreur `-9992`.
- Filtrage des entrées `IN` sur le même pilote (`hostapi`) que la sortie active, et persistance de `rec_latency_ms` (`LAT`) à la fermeture.

### Presets, Warp, MultiPads & Follow Actions
- **`APCmini_presets.py`** : sauvegarde non-destructive des buffers originaux (`raw_sounds`), recalcul du Warp au chargement, nettoyage complet des 4 pages à la suppression, et alerte Oui/Non/Annuler (`_has_unsaved_changes()`) au changement de preset à la volée en proposant le nom du preset modifié.
- **`APCmini_warp.py` & `APCmini_pads.py`** : détection des tempos isolés entre séparateurs (`_110_`, `-125-`), `Warp : OFF` par défaut à l'enregistrement live avec héritage exact du BPM maître, et extinction complète des LEDs matérielles via `clear_hardware_leds`.
- **`APCmini_clips.py` & `APCmini_metronome.py`** : action **`Norm. (-0.5dB)`** par zone rectangulaire (`normalize_zone_clips`) et interrupteur **`AUTO : ON / OFF`** global commun aux 4 pages.

## 🔄 Mise à jour — Historique Undo/Redo & Clip Workbench avancé

### Historique Undo / Redo (`APCmini_undo.py`)
- Raccourcis globaux **`Ctrl+Z`** (annuler) et **`Ctrl+Y`** (rétablir), ignorés automatiquement lorsque le focus est dans un champ de saisie (`Entry`, `Spinbox`, `Combobox`).
- Instantanés cibles par coordonnées `(page, track, scene)` dans une pile bornée (`MAX_HISTORY = 25`) : sauvegarde des buffers RAM (`raw_sound`, `sound`), des octets du fichier `.wav` sur disque et des métadonnées Warp (`clip_bpm`, `warped`, `applied_warp_bpm`).
- Branché sur l'enregistrement de pad, le glisser-déposer, la suppression, le collage, le déplacement/échange, la suppression et la normalisation de zone, ainsi que sur la validation depuis le Clip Workbench ; réinitialisation au chargement de preset ou kit vierge.

### Clip Workbench (`APCmini_clip_editor.py`)
- Lecture directe de l'état matériel des touches modificatrices via `ctypes.windll.user32.GetAsyncKeyState` (`c_short`, bit de signe `< 0`) pour éviter tout collage de touche sous Windows, avec réglette verticale de précision au repos (`M<mesure>.<temps>` + temps en secondes) et voyants clignotants par mode.
- **`Shift` (3 clics → Blanchir `T1` / `T2`)** : mise à zéro non destructive en durée avec rampes anti-clic en demi-cosinus aux frontières (début, milieu des deux côtés ou fin).
- **`Alt` (3 clics → Stretch sur-place `S1` / `S2`)** : prévisualisation interactive avec flèches `<-->` (étirer) / `-> <-` (squeezer) puis recalcul sans changement de hauteur via `time_stretch_wsola` en mode écrasement sur-place (les mesures situées après la zone ne sont jamais décalées ; un squeeze complète l'espace libéré par du silence).
- **`Ctrl` (3 clics → Déplacer bloc `D1` / `D2`)** : estompage semi-transparent de la zone d'origine, transport visuel de la forme d'onde du bloc sous la souris (traits de mesures/temps conservés par-dessus) et réinsertion sans changer la durée totale.
- **`Ctrl+Shift` (2 clics → Fade directionnel)** : ancrage `F1` au 1er clic puis application au 2e clic d'un `Fade In` en demi-cosinus si la souris part à droite ou d'un `Fade Out` si elle part à gauche, avec micro-raccord anti-clic de `4 ms`.
- **Calage rythmique exact (`1M`, `2M`, `4M`, `8M`, `16M`)** : complétion automatique par du silence si le clip est plus court que `num_bars * bar_samples`, garantissant une longueur identique au sample près entre clips lancés ensemble.
- **Grille progressive selon le zoom** : mesures (`M1`, `M2`...) et temps dès `1.0x`, demi-temps dès `1.8x` et quarts de temps dès `3.5x`, avec étiquettes de réglette placées sous la bande des repères.
- **Bouton `Lissage`** : détection locale des sauts/clics par dérivée seconde (`np.diff` d'ordre 2, seuil adaptatif sur médiane glissante) et gommage ponctuel par interpolation cubique d'Hermite sans écrêtage ni filtrage global.
- Annulation interne (`Ctrl+Z` dans la fenêtre), annulation d'opération en cours au 1er appui sur **`Échap`** (fermeture au 2e appui uniquement) et sauvegarde dans `APCmini_undo` lors de la validation sur le pad.

## 🔄 Mise à jour 3.0 — BPM par scène, Warp rattaché, contrôles MIDI étendus & fiabilisation

### BPM par scène (`(page, scene)`)
- Chaque rangée `SCENE 1`..`SCENE 8` (pages `A`, `B`, `C`, `D`) embarque son propre `Spinbox` BPM (`40..240`, initialisé au BPM maître) et est sauvegardée dans les presets (`scene_bpms`).
- Le lancement manuel d'une scène, les boutons latéraux de l'APC mini MK2 et les **Follow Actions** (`APCmini_metronome.py`) basculent automatiquement le BPM maître sur le tempo de la scène cible.
- Le **Warp** (`APCmini_pads.get_scene_target_bpm`), les badges `W` (bleu/rouge), la fenêtre *Infos du clip* et les boutons `WARP` / `WARP ALL` comparent chaque clip au BPM de **sa propre scène**.

### Contrôles Hardware MK2 étendus, Démarrage rapide & Stems IA
- **`Shift + Pad S8, T1` (`note == 0`)** : bascule directement l'interrupteur global **`AUTO : ON / OFF`** des Follow Actions depuis le contrôleur (`APCmini_midi.py`).
- **`Shift + Fader MASTER` (`CC 56`)** : pilote en continu le **volume du métronome (`0%` à `150%`)** sans affecter le volume Master (`APCmini_midi.py`).
- **Armement direct en mode `REC ARM`** : lorsque le mode boutons du bas est réglé sur **`REC`**, un simple appui sur un pad libre de la grille `8x8` déclenche immédiatement le décompte (`COUNT-IN`) et l'enregistrement sans passer par le bouton `CHOISIR UN PAD`.
- **Purge synchronisée des états d'attente (`pending_scene` / `pending_page`)** : rafraîchissement garanti des pads en vert vif et des LEDs MK2 lors des lancements quantifiés de scènes et de clips sur page chargée (`APCmini_clips.py`, `APCmini_metronome.py`).
- Ouverture instantanée sur une **grille vide** avec la liste des presets prête dans le menu déroulant.
- Chargement parallèle des presets (`ThreadPoolExecutor`) avec recalcul WSOLA automatique au tempo de chaque scène et cache disque `.npy` dans `Clips/_warp_cache`.
- Bouton `SHIFT` seul de l'APC mini MK2 protégé par un filtre de **4 frappes consécutives** avant de modifier le tempo.
- Handshake MIDI SysEx doublé avec fermeture propre des anciens handles et purge d'entrée (`APCmini_midi.py`).
- Extraction des 4 stems Demucs (`APCmini_stems_ai.py`) lancée sans fenêtre console Windows (`CREATE_NO_WINDOW`).
## 🔄 Mise à jour 3.1 — Clip Workbench (1..240 mesures & Forçage BPM), REC + Scène, Propagation BPM & Instance Unique

### Enregistrement synchronisé avec la scène (`APCmini_top_bar.py`, `APCmini_metronome.py`)
- **Option `REC + Scène`** : case à cocher placée à droite de `LEN-REC` dans la barre supérieure ; lorsqu'elle est cochée, le déclenchement de l'enregistrement à la fin du décompte `COUNT-IN` (`1 | 1`) démarre simultanément tous les clips déjà présents sur la scène cible (`_start_scene_alongside_recording`) pour enregistrer en rythme par-dessus l'arrangement.

### Clip Workbench avancé (`APCmini_clip_editor.py`)
- **Sélecteur de durée libre (`1` à `240` mesures, défaut `32`)** : `Spinbox` + bouton **`M`** placés à droite de `16M` permettant de caler la durée exacte d'un morceau ou d'un stem sur n'importe quel nombre de mesures.
- **Détection et forçage du BPM dans l'éditeur** : boutons **`🔍 BPM`**, **`÷2`**, **`×2`**, case **`Spinbox` (`40.0` à `300.0`)** et coche **`Forcer BPM`** mettant à jour en temps réel la grille musicale (`M1`, `M2`...) et enregistrant ce BPM forcé (`clip_bpms`) lors de la validation sur le pad (avec recalcul WSOLA automatique si le Warp est actif).

### Propagation intelligente du BPM, Presets & Verrou d'instance (`APCmini_metronome.py`, `APCmini_presets.py`, `APCmini_main.py`, `APCmini_pads.py`)
- **Propagation ciblée du BPM maître manuel** : modifier manuellement le BPM général en haut met automatiquement à jour le tempo de **toutes les scènes vierges** sur les 4 pages (`A..D`) sans jamais modifier les scènes contenant des clips ; à l'inverse, le lancement d'une scène ou d'un pad aligne le BPM maître sur la scène lancée (`_scene_driven_bpm_change`) sans altérer le BPM des autres scènes.
- **Isolation multi-pages des scènes et LEDs MK2** : vérification stricte de la page active (`is_pad_playing_on_current_page`) dans `refresh_scene_buttons()` et `sync_hardware_leds()` pour les boutons `LANCER` et les LEDs matérielles.
- **Démarrage propre & Résolution des chemins de presets** : remise à zéro des Follow Actions (`AUTO : OFF` et règles de scène) au démarrage sur grille vide (`APCmini_clips.load_clips`), et résolution automatique des chemins de fichiers audio dans `preset_banks/` lors du rappel d'un preset même après déplacement ou compilation (`APCmini_presets.py`).
- **Alerte explicite sur instance unique Windows** : si une instance d'**APC GemBox Live** tourne déjà, la nouvelle exécution ramène la fenêtre existante au premier plan et affiche un message explicite en console ainsi qu'une boîte d'information Windows (`APCmini_main.py`).

<!-- MISTER_ED_LINK_START -->
## Liaison avec Guit'Amp Mister Ed

### Routage audio XR18
- `Guit'Amp Mister Ed` traite l'instrument en direct et envoie sa sortie stéréo sur les canaux auxiliaires **17-18** de la XR18.
- **APC GemBox Live** récupère cette paire **17-18** en entrée `IN` (latence ASIO directe, sans câble audio virtuel).

### Lancement détaché et focus (`APCmini_interface.py` & `tempo_clock_link.py`)
- Le bouton **`Guit'Amp`** placé juste après `ARRÊTER TOUT` publie le BPM courant puis appelle `launch_guit_amp(...)`.
- Si `Guit'Amp Mister Ed` est déjà ouvert, `focus_existing_guit_amp()` restaure la fenêtre et lui donne le focus sans popup d'avertissement.

### Horloge maître et commandes partagées (`tempo_clock_link.py`)
- Structure binaire de **64 octets** (`<QqqdIIIIII8x`) dans `%TEMP%\gembox_mister_ed_clock.bin` avec `time.perf_counter_ns()`.
- Le BPM et la signature de **Guit'Amp Mister Ed** suivent en continu toute modification sur **APC GemBox Live** (même à l'arrêt après plus de 10 s ; le délai de fraîcheur de 10 s ne s'applique qu'à `running`).
- **APC GemBox Live** garde seul le clic audio de fond ; `Guit'Amp Mister Ed` cale ses bips de décompte (`2100 Hz` / `1550 Hz`) sur le prochain temps 1 strictement futur.
- Le bouton **`Go OFF / Go ON`** (en colonne 9, relié à `self.rec_with_scene` et basculable via `Shift + S8/T8`, note 7) pilote la coupure pendant le décompte et la relance des pistes actives.
- Lors d'un `REC / DUB` dans **Guit'Amp Mister Ed**, `request_restart_active(bars=...)` transmet le nombre exact de mesures du décompte (1 à 15) : en `Go ON`, GemBox coupe les pistes actives pendant le décompte et les relance pile à la fin de ces mesures ; en `Go OFF`, la lecture continue sans coupure.
- La touche **`Espace`** sur la fenêtre principale de GemBox met la lecture en vraie **Pause / Reprise** sans remettre les curseurs de pistes à zéro.
<!-- MISTER_ED_LINK_END -->
