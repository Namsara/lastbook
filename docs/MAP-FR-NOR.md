# Lastbook avec la carte de Normandie sur Mac

Cette branche réunit le Calvados, l’Eure, la Manche, l’Orne et la Seine-Maritime sous le code `FR-NOR`.
Les deux modes utilisent le même dossier de données. Le premier permet d’ouvrir tout de suite la bibliothèque
existante, même avant la construction de la carte. Le second crée une application autonome pour Apple Silicon.

## Préparer le Mac

Sur un Mac Apple Silicon sous macOS 14 ou ultérieur, ouvrir le Terminal dans le dossier du dépôt sur la branche
`Namsara/normandie-mac`. Avec Homebrew, installer les outils manquants et vérifier le chemin de la bibliothèque.

```sh
brew install uv sevenzip
DATA="$HOME/Library/Application Support/Lastbook/LastbookData"
test -f "$DATA/library-data/catalog.json" && echo "Bibliothèque trouvée"
uv venv --python 3.11.18 .venv
uv pip install --python .venv/bin/python -r packaging/requirements_macos.txt osmium tifffile
.venv/bin/python -B -m unittest app.tests.test_shell_macos
```

Si le message « Bibliothèque trouvée » manque, régler `DATA` sur le dossier LastbookData déjà utilisé.
En ouvrant un autre Terminal, redéfinir cette variable. Les outils de carte acceptent aussi `py7zr` à la place de `7zz`.

## A. Lancer depuis les sources

```sh
.venv/bin/python app/main.py --data "$DATA"
```

Dans **Settings** puis **Library and local AI**, choisir **Français** et enregistrer avec **Save language**.
Le français couvre le catalogue disponible, notamment la navigation et une partie des réglages.
Le reste de l’interface et les documents gardent leur langue.

Pour utiliser le serveur seul, sans l’application :

```sh
.venv/bin/python server.py --data "$DATA" --no-index
```

Ouvrir ensuite `http://127.0.0.1:8890/?lang=fr#/guides` dans le navigateur pour avoir l’interface en français.
Sans `?lang=fr`, elle s’ouvre en anglais. Ce mode n’a pas de sélecteur de langue : garder cette adresse en favori.

La page **Guides** affiche en haut le panneau **Numéros d’urgence — France** (112, 15, 18, 17, 114, 196 et autres
services), en français ou dès qu’une carte française est installée. Il fonctionne hors ligne, à partir de
`content/emergency/FR.json`.

## Construire la carte une fois pour les deux modes

Prévoir environ 3,6 Go de téléchargements et bien plus pour les archives décompressées, les fichiers temporaires
et la copie de la carte. Par prudence, prévoir 35 Go libres sur le Mac. La durée dépend du réseau et du Mac.
Seule la commande `fetch` utilise le réseau. Elle conserve les fichiers déjà reçus et vérifie les empreintes IGN.

```sh
df -h .
.venv/bin/python tools/build_region_fr_nor.py fetch &&
.venv/bin/python tools/build_region_fr_nor.py build &&
.venv/bin/python tools/build_region_fr_nor.py check
```

Une carte construite maintenant contient les sources de l’IGN (BD TOPO, y compris les sources captées) ainsi que
les puits, pompes à main et points d’eau potable d’OpenStreetMap. Une carte construite avec une version précédente
n’a pas tous ces points d’eau : relancer `build`, `check` puis `install` ci-dessous pour les obtenir.
La carte indique où se trouve l’eau, pas si elle est potable : la traiter avant de la boire.

Pour explorer la carte séparément, `.venv/bin/python tools/build_region_fr_nor.py demo` crée une bibliothèque
de démonstration et indique comment l’ouvrir. Le dossier de travail est `derived/regions/FR-NOR/`.

**Quitter Lastbook** et terminer tout changement de carte en attente dans Setup avant l’installation.
Vérifier que `DATA` désigne bien la bibliothèque à conserver.

```sh
test -f "$DATA/library-data/catalog.json" &&
.venv/bin/python tools/build_region_fr_nor.py install --into "$DATA"
```

L’installation vérifie la copie avant de remplacer `derived/geo/` et `map-set.json`.
Elle déplace l’ancien dossier cartographique complet, y compris les index d’adresses, et son reçu dans
`$DATA/map-backup-…/`. Le chemin exact apparaît dans le Terminal. Elle laisse `library-data/` et `pack.json`
intacts. En cas d’erreur lors du remplacement, elle remet la carte précédente en place.
Pour revenir à l’ancienne carte plus tard, fermer Lastbook, déplacer ailleurs les deux nouveaux éléments puis
remettre ceux de la sauvegarde à leurs emplacements respectifs.

Relancer la commande du mode A ou ouvrir l’application du mode B. Dans la carte, essayer
`2 bd Georges Chauvin 27000` et `1517 place de l’Hôtel de Ville 76600`. Un changement de carte dans
Setup peut remplacer cette carte locale. La commande `install` permet de la réinstaller.

## B. Créer Lastbook.app

Les outils en ligne de commande de Xcode sont nécessaires. Si `xcode-select -p` échoue, exécuter
`xcode-select --install` et terminer l’installation. Pour inclure le moteur d’IA locale facultatif,
exécuter d’abord `brew install cmake` puis `bash packaging/llm/build_llm_macos.sh`.
Le modèle reste dans la bibliothèque. Le moteur est facultatif pour la carte et la recherche.

```sh
bash packaging/build_app_macos.sh --local &&
open -n "$PWD/derived/app-build/mac/Lastbook.app" --args --data "$DATA"
```

Le mode `--local` s’appuie sur la bibliothèque existante. Il se passe du manifeste de distribution absent du
dépôt et inclut le moteur d’IA si celui-ci a été compilé. Les contrôles TLS, le contrôle du catalogue et
l’analyse du paquet restent actifs. L’application est signée localement, sans notarisation. Le lien
`derived/app-build/mac/Lastbook.app` pointe sur la dernière compilation réussie.

## Couverture et contrôles

- Les deux GeoPackages Geofabrik fournissent rues, voies ferrées, occupations du sol, points d’aide et limites
  des départements pour les cultures. Les deux PBF fournissent hauteurs complémentaires et littoral.
  Le PBF Guernesey-Jersey ajoute les îles. © OpenStreetMap contributors, ODbL 1.0.
- Si un lien `latest-free.gpkg.zip` redirige vers une édition expirée, `fetch` vérifie le GeoPackage daté
  correspondant au PBF courant. L’URL utilisée, les tailles et les SHA-256 sont inscrits dans `build.json`.
- Le trait de côte continu va de l’est vers l’ouest. La mer se ferme par le nord et l’ouest, à l’extérieur
  de la région. Seules les portions ouvertes isolées du littoral voisin sont écartées. La carte est limitée
  au cadre élargi `-2.11,48.02,1.96,50.23` du [découpage français](REGIONS-FR.md).
- IGN BD TOPO 3.5 du 15 septembre 2026, BD ALTI 25 m, IGN/ASP RPG 2025 R28, Base Adresse Nationale et
  Sandre/OFB ROE sont utilisés sous Licence Ouverte 2.0. Les onze archives IGN ont une empreinte imposée.
- `check` vérifie les fichiers, les tables SQLite, les métadonnées, des points en mer et sur terre, six villes,
  leurs codes postaux et des adresses publiques. L’index `derived/geo/addresses/FR-NOR.sqlite` utilise `fr-1`.
  Comme dans les autres régions, le reçu de carte exclut cet index séparé. Le reçu de construction le contrôle.
