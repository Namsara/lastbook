# Kit de survie français + Stack Exchange pour Lastbook (Normandie)

Ce guide complète votre **Lastbook Small + carte Normandie (`FR-NOR`)** sur Mac avec :
- des **encyclopédies hors-ligne Kiwix** en français (WikiMed FR, iFixit FR, Wikipédia FR Mini optionnel),
- une sélection **Stack Exchange survie & résilience** (bricolage, plein air, potager, radio, cuisine, électronique, mécanique, autonomie),
- les **PDF officiels français** (guide *Tous responsables* du SGDSN, référentiel et logigrammes *Premiers secours citoyen* de la DGSCGC, fiche risque nucléaire / iode ASNR, consignes PPI Seine-Maritime, guides médicaux Médecins Sans Frontières en français),
- la **[fiche famille Normandie](FICHE-FAMILLE-NORMANDIE.md)**, avec sa [version à imprimer en 2 pages A4](FICHE-FAMILLE-NORMANDIE.html),
- un **export léger pour iPhone** (hors iCloud) et une copie de secours sur **clé USB-C EvaKit**.

Tout se télécharge et s’installe en une commande via [`tools/fetch_fr_kit.py`](../tools/fetch_fr_kit.py) (bibliothèque standard Python uniquement, zéro dépendance externe).

---

## 1. Profils disponibles et tailles réelles mesurées

Les URLs et tailles ci-dessous ont été vérifiées en direct en HTTP 200 (octobre-décembre 2026). Lors de `fetch`, l’outil vérifie automatiquement s’il existe une édition `.zim` plus récente sur les index Kiwix, avec repli sur l’URL datée vérifiée.

| Profil | Contenu inclus | Nombre de fichiers | Volume total mesuré |
| --- | --- | ---: | ---: |
| **`essentiel`** *(recommandé sur Mac)* | WikiMed FR complet + iFixit FR + 4 Stack Exchange compacts les plus utiles (`diy`, `gardening`, `outdoors`, `ham`) + 7 PDF officiels FR & MSF | 13 | **7,78 Go** *(7,25 Gio)* |
| **`complet`** | Tout `essentiel` + 5 autres Stack Exchange (`cooking`, `electronics`, `mechanics`, `medicalsciences`, `sustainability`) + Guide médical nucléaire ASNR | 19 | **12,72 Go** *(11,85 Gio)* |
| **`complet` + `--with-wikipedia-mini`** | Tout `complet` + Wikipédia FR Mini (résumés sans images) | 20 | **18,39 Go** *(17,13 Gio)* |
| **`iphone`** *(léger hors iCloud)* | WikiMed FR sans images (`nopic`) + 7 PDF officiels FR & MSF | 8 | **348 Mo** *(332 Mio)* |

### Détail du catalogue (tailles vérifiées en HTTP 200)

#### Encyclopédies Kiwix FR

| Identifiant | Fichier vérifié | Profils | Taille mesurée | Description |
| --- | --- | --- | ---: | --- |
| `wikimed-fr-maxi` | `wikipedia_fr_medicine_maxi_2026-10.zim` | `essentiel`, `complet` | 864,3 Mo | WikiMed FR avec schémas et images *(ne remplace pas un médecin)* |
| `wikimed-fr-nopic` | `wikipedia_fr_medicine_nopic_2026-10.zim` | `iphone` | 320,9 Mo | WikiMed FR sans images, optimisé pour Kiwix iOS |
| `ifixit-fr` | `ifixit_fr_all_2026-03.zim` | `essentiel`, `complet` | 3,65 Go | Guides de réparation iFixit en français |
| `wikipedia-fr-mini` | `wikipedia_fr_all_mini_2026-11.zim` | `--with-wikipedia-mini` | 5,67 Go | Résumés de Wikipédia FR sans images (optionnel) |

#### Stack Exchange survie & résilience (anglais, édition complète Kiwix `_en_all_`)

*(Note : Kiwix publie actuellement ces sites Stack Exchange uniquement en édition complète `_en_all_YYYY-MM.zim`, sans variante `nopic`.)*

| Identifiant | Fichier vérifié | Profils | Taille mesurée | Utilité pratique |
| --- | --- | --- | ---: | --- |
| `se-diy` | `diy.stackexchange.com_en_all_2026-10.zim` | `essentiel`, `complet` | 2,09 Go | Plomberie, électricité maison, chauffage, réparations |
| `se-gardening` | `gardening.stackexchange.com_en_all_2026-10.zim` | `essentiel`, `complet` | 933,1 Mo | Potager, semences, sols, cultures vivrières |
| `se-outdoors` | `outdoors.stackexchange.com_en_all_2026-10.zim` | `essentiel`, `complet` | 141,8 Mo | Bivouac, orientation, froid, eau, survie terrain |
| `se-ham` | `ham.stackexchange.com_en_all_2026-10.zim` | `essentiel`, `complet` | 77,1 Mo | Radioamateur, antennes de secours, propagation, VHF/UHF |
| `se-cooking` | `cooking.stackexchange.com_en_all_2026-10.zim` | `complet` | 238,1 Mo | Conservation, sécurité alimentaire, cuisson sobre |
| `se-mechanics` | `mechanics.stackexchange.com_en_all_2026-10.zim` | `complet` | 341,7 Mo | Mécanique auto, pannes courantes, moteurs |
| `se-electronics` | `electronics.stackexchange.com_en_all_2026-10.zim` | `complet` | 4,26 Go | Électronique, batteries 12 V / LiFePO4, solaire |
| `se-medicalsciences` | `medicalsciences.stackexchange.com_en_all_2026-10.zim` | `complet` | 60,7 Mo | Sciences médicales *(ne remplace jamais un médecin ni le 15)* |
| `se-sustainability` | `sustainability.stackexchange.com_en_all_2026-10.zim` | `complet` | 27,7 Mo | Autonomie, sobriété énergétique, récupération d’eau |

#### PDF officiels français & guides médicaux MSF

| Identifiant | Document | Profils | Taille mesurée | Source vérifiée |
| --- | --- | --- | ---: | --- |
| `pdf-tous-responsables` | Guide de l’État « Tous responsables » | `essentiel`, `complet`, `iphone` | 14,0 Mo | SGDSN (`sgdsn.gouv.fr`) |
| `pdf-psc-rtn` | Références techniques nationales — Premiers secours citoyen (PSC, juil. 2026) | `essentiel`, `complet`, `iphone` | 1,2 Mo | DGSCGC *(`secourisme.net`, miroir non officiel (empreinte SHA-256 vérifiée), voir note ci-dessous)* |
| `pdf-psc-logigrammes` | Logigrammes Premiers secours citoyen (PSC) | `essentiel`, `complet`, `iphone` | 1,2 Mo | DGSCGC *(`secourisme.net`, miroir non officiel (empreinte SHA-256 vérifiée))* |
| `pdf-asnr-iode` | La prise d’iode stable en cas d’accident nucléaire (sept. 2024) | `essentiel`, `complet`, `iphone` | 506 Ko | ASNR (`recherche-expertise.asnr.fr`) |
| `pdf-ppi-rouen` | Consignes de sécurité PPI Vallée de la Seine / Rouen 2025 | `essentiel`, `complet`, `iphone` | 166 Ko | Préfecture de la Seine-Maritime (`seine-maritime.gouv.fr`) |
| `pdf-msf-clinique` | MSF — Guide clinique et thérapeutique (FR) | `essentiel`, `complet`, `iphone` | 6,9 Mo | Médecins Sans Frontières (`medicalguidelines.msf.org`) |
| `pdf-msf-medicaments` | MSF — Médicaments essentiels (FR) | `essentiel`, `complet`, `iphone` | 2,9 Mo | Médecins Sans Frontières (`medicalguidelines.msf.org`) |
| `pdf-asnr-medical-nucleaire` | Guide national d’intervention médicale en situation d’urgence nucléaire (2023) | `complet` | 8,2 Mo | ASNR (`reglementation-controle.asnr.fr`) |

> **Note sur les PDF PSC et MSF :**
> - Le portail officiel `securite-civile.interieur.gouv.fr/documentation/secourisme-et-associations/secourisme-references-techniques-nationales.html` protège ses téléchargements par un filtre Cloudflare qui renvoie HTTP 403 aux scripts en ligne de commande. `fetch_fr_kit.py` utilise donc `secourisme.net`, un miroir non officiel (empreinte SHA-256 vérifiée), pour le document DGSCGC issu de l’arrêté du 7 juillet 2026. L’empreinte garantit que vous recevez le fichier relevé le 22 décembre 2026, pas qu’il a été comparé à l’original du ministère. Si le miroir change ce fichier, l’outil le refuse. Vous pouvez aussi ouvrir la page `securite-civile.interieur.gouv.fr` dans votre navigateur sur Mac si vous préférez vérifier la source manuellement.
> - Les deux guides MSF français sont téléchargés directement en PDF depuis `medicalguidelines.msf.org` (résolution automatique de la dernière version française avec repli sur l’URL vérifiée). MSF propose aussi l’app iOS gratuite **MSF Medical Guidelines** en mode hors-ligne.
> - **Avertissement médical :** WikiMed FR, les guides MSF et *Medical Sciences Stack Exchange* sont des outils d’information hors-ligne. Ils **ne remplacent jamais** un médecin ni les secours (`15` / `112`).

---

## 2. Télécharger et installer sur Mac

Depuis le dossier du dépôt Lastbook sur votre Mac :

### Étape A — Vérifier le catalogue et l’espace libre

```sh
df -h .
python3 tools/fetch_fr_kit.py list
```

### Étape B — Télécharger le profil choisi (résumable)

Pour le profil **essentiel (~7,8 Go)** :
```sh
python3 tools/fetch_fr_kit.py fetch --profile essentiel
```

Ou pour le profil **complet (~12,7 Go)**, avec ou sans Wikipédia FR Mini (+5,7 Go) :
```sh
python3 tools/fetch_fr_kit.py fetch --profile complet
# Optionnel : ajouter Wikipédia FR Mini
python3 tools/fetch_fr_kit.py fetch --profile complet --with-wikipedia-mini
```

Pour préparer aussi le fichier léger **iPhone (`wikimed-fr-nopic`, ~321 Mo)** dans le même dossier :
```sh
python3 tools/fetch_fr_kit.py fetch --profile iphone
```

Si la connexion coupe, relancez exactement la même commande : les `.zim` reprennent là où ils se sont arrêtés, les PDF (petits) repartent de zéro. Si un document échoue, les autres sont quand même téléchargés et l’outil affiche `INCOMPLET` avec la liste à reprendre. Cela arrive parfois avec le guide médical nucléaire de l’ASNR, dont le serveur coupe certaines connexions.

Un fichier n’est accepté que si sa taille et son en-tête (`ZIM\x04` ou `%PDF-`) sont corrects. Son empreinte SHA-256 est notée dans `derived/fr-kit/fr-kit-receipt.json`, puis revérifiée à chaque nouveau lancement et pendant l’installation.

### Étape C — Installer dans `LastbookData`

**Quittez Lastbook** avant l’installation, puis vérifiez le chemin de votre bibliothèque :

```sh
DATA="$HOME/Library/Application Support/Lastbook/LastbookData"
test -f "$DATA/library-data/catalog.json" &&
python3 tools/fetch_fr_kit.py install --into "$DATA"
```

Si rien ne s’affiche, `DATA` ne désigne pas votre bibliothèque : corrigez le chemin et recommencez. `install` refuse aussi tout dossier sans `library-data/catalog.json`.

Ce que fait `install` :
- copie tous les `.zim` téléchargés dans `$DATA/library-data/collections/` **sans jamais supprimer ni modifier** les encyclopédies existantes de Small (`mdwiki`, `appropedia`, etc.) ;
- si un `.zim` du même nom est déjà là, le laisse en place s’il est identique et **s’arrête sans rien copier** s’il est différent ;
- refuse les liens symboliques (raccourcis vers un autre dossier) : indiquez toujours le vrai dossier ;
- copie tous les PDF officiels français, la fiche famille (`.html` et `.md`) et le reçu `fr-kit-receipt.json` dans `$DATA/Survie-FR/`. Une fiche que vous auriez modifiée est gardée à côté sous le nom `FICHE-FAMILLE-NORMANDIE-sauvegarde-…` ;
- **ne touche jamais** à `library-data/catalog.json`, `derived/geo/`, `map-set.json` ni `pack.json`.

Au prochain lancement de Lastbook, toutes les nouvelles encyclopédies `.zim` apparaissent automatiquement dans la recherche et la page **Encyclopédies**.

---

## 3. Installer sur iPhone (hors iCloud)

### Étape A — Assembler le dossier `URGENCE-iPhone` sur le Mac

```sh
python3 tools/fetch_fr_kit.py fetch --profile iphone
python3 tools/fetch_fr_kit.py export-iphone --to "$HOME/Desktop"
```

Cela crée sur le Bureau un dossier propre `URGENCE-iPhone/` (~348 Mo) contenant :
- `wikipedia_fr_medicine_nopic_*.zim` (WikiMed FR léger),
- les 7 PDF officiels FR & MSF,
- `FICHE-FAMILLE-NORMANDIE.html` et `.md`,
- `LISEZMOI-IPHONE.txt`.

### Étape B — Transférer dans **Fichiers → « Sur mon iPhone »** (jamais sur iCloud)

1. Transférez le dossier `URGENCE-iPhone/` vers l’iPhone par **AirDrop** ou via une **clé USB-C** (branchée directement sur l’iPhone).
2. Enregistrez-le impérativement dans l’application **Fichiers → « Sur mon iPhone »** (et **pas** dans *iCloud Drive*, qui peut décharger automatiquement les fichiers du stockage local quand vous en avez besoin hors réseau).
3. Installez l’application gratuite et open-source **Kiwix** (App Store), puis ouvrez `wikipedia_fr_medicine_nopic_*.zim` dans Kiwix (soit depuis Fichiers → Partager → **Kiwix**, soit depuis le bouton `+` de Kiwix).

### Étape C — Les 2 compléments indispensables sur iPhone

1. **Cartes & GPS hors-ligne :** installer **Organic Maps** (gratuit, open-source, sans pub) → télécharger la région **France → Normandie** (environ 350–450 Mo).
2. **Traduction hors-ligne (utile pour les Stack Exchange en anglais) :** ouvrir **Apple Traduire** → Réglages → **Langues téléchargées** → télécharger **Français** et **Anglais**, puis activer le mode sur l’appareil.

---

## 4. Clé USB-C EvaKit (sauvegarde matérielle)

Préparez une clé USB-C (32 Go minimum, idéalement 64 Go) formatée en **exFAT** (lisible nativement sur Mac et sur iPhone USB-C) avec cette arborescence simple :

```text
EVAKIT-NORMANDIE/
├── URGENCE-iPhone/          <- copié depuis ~/Desktop/URGENCE-iPhone/
├── Survie-FR/               <- copié depuis LastbookData/Survie-FR/ (PDF + fiche famille)
└── Kiwix-ZIM/               <- copie des fichiers .zim de derived/fr-kit/zim/
```

### Imprimer la fiche famille (1 feuille A4 recto-verso)

```sh
open docs/FICHE-FAMILLE-NORMANDIE.html
```

La fiche s’ouvre dans le navigateur. Faites `Cmd+P` (ou cliquez sur **Imprimer**), choisissez **A4**, **recto-verso** (bord long) et l’échelle **100 %**, sans en-têtes ni pieds de page. L’aperçu doit montrer **exactement 2 pages** : les urgences au recto, votre famille au verso.

Testez les radios, remplissez le verso au stylo, puis plastifiez la feuille et glissez-la dans la pochette de l’EvaKit.

---

## 5. Checklist de test en vrai mode avion (< 30 secondes)

À faire **dès la fin de l’installation**, puis **une fois par an** (au changement d’heure d’automne) :

### Sur Mac (Wi-Fi coupé)
- [ ] Ouvrir Lastbook et lancer une recherche sur `brûlure` ou `hypothermie` → des résultats **WikiMed FR** s’ouvrent instantanément.
- [ ] Lancer une recherche sur `water filter` ou `plumbing` → des résultats **Stack Exchange** s’ouvrent.
- [ ] Ouvrir un PDF dans `LastbookData/Survie-FR/` (ex. `SGDSN_Guide_Tous_responsables.pdf` et `DGSCGC_Logigrammes_PSC.pdf`).
- [ ] Vérifier une adresse normande sur la carte `FR-NOR` (ex. `2 bd Georges Chauvin 27000`).

### Sur iPhone (Mode avion activé : Wi-Fi + cellulaire coupés)
- [ ] Ouvrir **Kiwix** → rechercher `déshydratation` dans WikiMed FR → l’article s’affiche.
- [ ] Ouvrir **Fichiers → « Sur mon iPhone » → URGENCE-iPhone** → ouvrir `SGDSN_Guide_Tous_responsables.pdf` et `ASNR_Fiche_iode_stable_accident_nucleaire.pdf` (aucune icône de nuage iCloud).
- [ ] Ouvrir **Organic Maps** → zoomer sur votre commune en Normandie et lancer un calcul d’itinéraire à pied.
- [ ] Ouvrir **Apple Traduire** → traduire une phrase anglais → français sans réseau.
