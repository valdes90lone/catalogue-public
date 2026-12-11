# Catalogue public — Bibliothèque Mémoires

Application **autonome et en lecture seule** pour consulter les mémoires : recherche, filtres, pagination, fiches détaillées.
Elle possède **sa propre base de données** et **son propre serveur** ; elle n'a besoin ni de l'API ni du backend d'une autre application.

## Démarrer (Windows)

Double-cliquez sur **`start.bat`** (ou lancez-le dans PowerShell / cmd : `.\start.bat`). Puis ouvrez **http://127.0.0.1:5174** (le navigateur s'ouvre seul).

- Prérequis : **Python 3.11 ou plus récent** (aucune bibliothèque à installer). **Node.js** est utilisé à chaque lancement pour reconstruire le site (`dist/`) à partir de `src/`, afin que le site affiché corresponde toujours au code. Sans Node.js, le dernier `dist/` construit est utilisé, avec un avertissement.
- À chaque lancement : si la base `data\catalogue.db` n'existe pas, elle est créée **vide** et le message explique comment importer ; si elle existe, elle est utilisée telle quelle. **Aucun import automatique.**

### Si Python n'est pas trouvé ou ne se lance pas

`start.bat` et `importer.bat` utilisent le même détecteur (`trouver_python.bat`). Il **teste** chaque interpréteur avant de l'utiliser et prend le premier Python 3.11 ou plus récent qui fonctionne réellement : `py -3.14`, `py -3.13`, `py -3.12`, `py -3.11`, puis `python`, `python3`, et enfin `py -3`. Un ancien Python désinstallé, encore enregistré, est donc ignoré.

- Pour voir ce que l'ordinateur connaît : double-cliquez **`diagnostic_python.bat`** (lecture seule, ne modifie rien).
- Pour imposer un interpréteur précis, avant de lancer `start.bat` : `set CATALOGUE_PYTHON=C:\chemin\vers\python.exe`

## Importer les mémoires (une seule fois)

```powershell
.\importer.bat chemin\vers\memoires.xlsx
.\importer.bat chemin\vers\memoires.db
```

Deux sources possibles, lues sans jamais être modifiées et sans lancer l'autre application :

| Source | Ce qui est lu |
| --- | --- |
| Fichier Excel `.xlsx` | les 9 colonnes d'origine (Auteur, Theme, Filiere (LLM), Directeur, Annee (LLM), Filiere (Chemin), Sous-Filiere, Annee (Chemin), Fichier) |
| Fichier de base SQLite de l'application principale (`memoires.db`) | les mêmes 9 champs des fiches actives (la corbeille est ignorée) ; le fichier est d'abord copié dans un dossier temporaire |

Le rapport affiche : lignes lues, fiches uniques, doublons fusionnés, ajoutées / mises à jour / inchangées, total, et un **contrôle** (« toutes les fiches de la source sont dans la base : OK »).

### Doublons

Chaque fiche a une signature (auteur + thème + fichier, normalisés) **unique** dans la base. Une fiche répétée dans la source n'est gardée qu'une fois (la version la plus complète). Réimporter ne crée jamais de doublon.

### Mettre à jour plus tard

Relancez la même commande avec le fichier à jour :

- fiches nouvelles → ajoutées ; fiches modifiées → mises à jour ; fiches identiques → inchangées ;
- fiches absentes de la source → **conservées** par défaut ; ajoutez `--synchroniser` pour les retirer (miroir exact) :
  `.\importer.bat memoires.xlsx --synchroniser`
- une **sauvegarde automatique** de la base est faite avant chaque import (`data\sauvegardes\`, 10 conservées).
- Si une fiche est retouchée dans la source de façon à changer son auteur, son thème ou son fichier, elle est vue comme une nouvelle fiche : utilisez `--synchroniser` pour retirer l'ancienne version.

Contrôler la base à tout moment : `python catalogue.py verifier`.
Restaurer une sauvegarde : fermez le catalogue, puis copiez le fichier de `data\sauvegardes\` vers `data\catalogue.db`.

## Déploiement sur Render (base PostgreSQL Neon)

Les mémoires sont stockées dans une base **PostgreSQL gratuite chez Neon** ; Render héberge seulement l'application. Aucun disque Render n'est nécessaire : la base ne dépend donc plus du redémarrage ou du déploiement de Render.

Le fichier `render.yaml` décrit le service (Blueprint). Réglages équivalents à saisir à la main :

| Réglage | Valeur |
| --- | --- |
| Runtime | Python |
| Build Command | `pip install -r requirements.txt && npm install && npm run build` |
| Start Command | `python catalogue.py demarrer --sans-navigateur` |
| Health Check Path | `/api/sante` |

Variables d'environnement Render (à saisir dans le tableau de bord, jamais dans le code) :

| Variable | Valeur |
| --- | --- |
| `PYTHON_VERSION` | `3.13.5` |
| `NODE_VERSION` | `20` (construction du site) |
| `DATABASE_URL` | adresse de connexion Neon, de la forme `postgresql://…?sslmode=require` |
| `CATALOGUE_ADMIN_PASSWORD` | mot de passe administrateur, 12 caractères minimum |

Fonctionnement : Render fournit le port dans `PORT` ; le serveur écoute alors sur `0.0.0.0` et sur ce port. En local (Windows), sans ces variables, il écoute sur `127.0.0.1:5174` et utilise la base SQLite `data\catalogue.db`. `CATALOGUE_HOST` et `CATALOGUE_PORT` restent prioritaires si on les définit.

### Créer la base Neon (une seule fois, à la main)

1. Créer un compte gratuit sur neon.tech, puis un projet (région proche, par exemple Europe).
2. Dans le tableau de bord Neon, ouvrir la chaîne de connexion (« Connection string ») en mode PostgreSQL, et la copier.
3. Vérifier qu'elle contient `?sslmode=require` à la fin.
4. Dans Render, ouvrir le service, « Environment », ajouter `DATABASE_URL` avec cette chaîne, puis enregistrer.
5. Le serveur crée les tables automatiquement au premier démarrage. Il ne réinitialise jamais une base déjà remplie.

### Migrer les 2 588 mémoires (une seule fois, depuis votre PC)

La migration copie `data\catalogue.db` vers Neon. La base SQLite n'est jamais modifiée, et une copie de sauvegarde est faite avant toute opération.

1. Ouvrir une invite de commandes dans le dossier du projet.
2. Définir l'adresse Neon pour cette fenêtre seulement :
   `set DATABASE_URL=postgresql://…?sslmode=require` (coller la chaîne Neon)
3. Essai à blanc (rien n'est enregistré) : `python migrer_vers_postgres.py --simulation`
4. Migration réelle : `python migrer_vers_postgres.py`
5. Lire le rapport affiché (`rapports\migration-…txt`) : « Résultat : migre », « Signatures identiques : oui », « Source SQLite inchangée : oui ».
6. Relancer la même commande : elle répond « déjà migré » et ne modifie rien.

Si Neon contient déjà d'autres données, la migration s'arrête sans rien modifier. Un remplacement n'est possible qu'avec `python migrer_vers_postgres.py --ecraser --confirmer ECRASER` ; le contenu existant est alors sauvegardé en JSON dans `sauvegardes\migration` avant remplacement.

Les rapports et sauvegardes locales restent sur votre PC (dossiers `rapports/` et `sauvegardes/`, ignorés par Git). Ne jamais publier la chaîne Neon.

Limite de cette version : les PDF ne sont pas stockés sur Render (aucun stockage de fichiers supplémentaire n'est mis en place).

## Espace d'administration (`/admin`)

Page **distincte** du catalogue public, protégée par un mot de passe. Elle permet :

- **importer** des mémoires (fichier Excel `.xlsx` ou base `.db` de l'application principale) ;
- **exporter** toutes les mémoires dans un classeur Excel aux 9 colonnes d'origine (réimportable tel quel) ;
- **modifier** une mémoire (9 champs d'origine). Les champs calculés sont recalculés automatiquement.

Règles de sécurité :

- Le mot de passe se donne dans la variable `CATALOGUE_ADMIN_PASSWORD` (jamais dans le code ni dans la base). Choisissez-en un long (12 caractères ou plus). Sur Windows, par exemple : `set CATALOGUE_ADMIN_PASSWORD=...` dans la fenêtre avant `start.bat`, ou variable d'environnement permanente ; sur Render, dans *Environment*.
- Le catalogue **public** reste **en lecture seule** : toute écriture sur `/api/memoires…` reçoit toujours 405.
- Une connexion réussie ouvre une session de 8 heures, gardée en mémoire du serveur : un redémarrage la ferme.

Règle de cohabitation avec les imports :

- Une fiche modifiée dans l'administration porte la marque « modifiée » : **un import ne l'écrase plus et ne la supprime jamais** (même en mode miroir). Elle est comptée comme « préservée » dans le rapport.
- Si l'auteur, le thème ou le fichier sont modifiés et qu'une autre fiche porte déjà cette identité, la modification est **refusée** (erreur « doublon »).

## Données et fichiers

- Base : `data\catalogue.db` (SQLite, conservée sur le disque ; jamais versionnée).
- Le serveur ouvre la base en **lecture seule** et refuse toute requête autre que GET/HEAD (erreur 405).
- Champs affichés : thème, auteur, directeur, année, filière, sous-filière, filière et année du dossier de classement, nom du fichier. Il n'existe ni « mots-clés » ni « établissement » dans les données.
- Lien « Ouvrir le document » : uniquement si la variable `CATALOGUE_DOCUMENTS_DIR` désigne un dossier contenant les PDF.

## Configuration (variables d'environnement facultatives)

| Variable | Défaut |
| --- | --- |
| `CATALOGUE_PORT` | `5174` |
| `CATALOGUE_HOST` | `127.0.0.1` (visible seulement depuis cet ordinateur ; `0.0.0.0` pour le réseau local) |
| `CATALOGUE_DATA_DIR` | `data` (SQLite locale uniquement) |
| `DATABASE_URL` | aucun : SQLite locale. Si défini, PostgreSQL (Neon) est utilisé |
| `CATALOGUE_DOCUMENTS_DIR` | aucun |
| `CATALOGUE_ADMIN_PASSWORD` | aucun : **l'espace d'administration est désactivé tant que cette variable n'est pas définie** |

## Structure

```
catalogue.py        commandes : demarrer · importer · verifier
start.bat           lancement en un clic
importer.bat        importation
serveur/            serveur web, requêtes, importation, lecteur .xlsx (Python standard)
src/                interface React (Vite + Tailwind), thème vert
tests/              tests Python (unittest) ; src/*.test.js : tests Node
data/               base catalogue.db et sauvegardes (créés au premier lancement)
```

## Tests et développement

```powershell
python -m unittest discover -s tests -t .     # serveur, import, recherche
npm test                                       # utilitaires du site, lecture seule, autonomie
npm run build                                  # reconstruire le site après une modification de src\
npm run dev                                    # interface en mode développement (port 5176, relaie /api vers le serveur du catalogue)
```

Après une modification de l'interface, relancez `npm run build` puis `start.bat`.
