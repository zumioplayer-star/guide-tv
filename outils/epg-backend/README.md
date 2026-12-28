# Guide TV centralisé

Télécharge des guides XMLTV publics, garde la meilleure source de chaque chaîne, puis écrit de petits
fichiers JSON statiques. Les téléviseurs Samsung et LG et l'Apple TV n'ont plus de gros
fichier XMLTV à lire. L'application Android garde son guide local (`live.db`) et lit ces fichiers pour
les chaînes sans programme, et `images/` pour les autres.

Python 3.10 ou plus, sans aucune bibliothèque à installer.

```
python -m unittest discover -s tests     tests, sans réseau
python build.py                          génère dist/
```

## Fichiers générés

| Fichier | Contenu |
|---|---|
| `index.json` | date de génération, statistiques, état de chaque source, catalogue des chaînes |
| `channels/{id}.json` | grille complète d'une chaîne, 100 ko au plus (15 compressés) |
| `images/{id}.json` | la même grille réduite aux images et aux genres, pour compléter un guide que l'appareil a déjà |
| `featured/{thème}.json` | cartes d'« À la une » des 24 prochaines heures : `sport`, `info`, `jeunesse`, `divertissement`, `films`, `series`, `documentaires` |

Toutes les heures sont en secondes Unix UTC. Dans les grilles et le catalogue, un champ inconnu est absent ou `null`.

**index.json**, une chaîne :
`{"id":"france2.fr","name":"France 2","names":["France 2 HD"],"ids":[],"country":"fr","icon":"https://…","source":"xmltvfr","programmes":168,"start":…,"stop":…}`
`names` et `ids` sont les autres noms et identifiants connus : ils servent à relier une chaîne de playlist à sa grille.

**channels/france2.fr.json** :
`{"id","name","icon","source","generated","programmes":[{"start","stop","title","subtitle","description","image","category","theme","season","episode"}]}`

**featured/sport.json** :
`{"theme","generated","from","to","items":[{"channel_id","channel_name","title","subtitle","poster","start","stop"}]}`
Ces sept champs sont toujours présents ; `poster` est l'image du guide.

## Règles

- **Fenêtre** : de 24 h avant à 72 h après la génération.
- **Identifiants** : minuscules, sans accents, sans qualité, `+` écrit `plus`, pays gardé. `France.2.fr`, `France2.fr@HD`
  et `FRANCE 2 HD.fr` donnent `france2.fr`.
- **Une chaîne = une seule source** : celle qui a le plus de programmes valides ; à égalité, la plus prioritaire. Deux
  guides ne sont jamais mélangés. Même chaîne = même identifiant, ou même nom dans le même pays.
- **Programme valide** : heures lisibles, de 1 minute à 24 h, titre réel (pas « Programme indisponible »), sans
  chevauchement. Une fin absente devient le début du programme suivant.
- **Thème** : le genre du programme, avec les mêmes mots que l'application (`themes.json`), sinon la spécialité de la
  chaîne (iptv-org). Un genre adulte n'est jamais mis en avant.
- **Taille** : si une grille dépasse 100 ko, ses résumés sont raccourcis, puis ses champs secondaires retirés (sous-titre, saison,
  genre, et l'image en dernier). Tous les programmes restent. `images/` n'est jamais réduit. (Jusqu'au 28/12/2026 : 30 ko, et
  France 2, 3, 4 et 5 perdaient leurs images.)
- **Langue** : une émission annoncée dans une autre langue que `languages` reste dans la grille, mais pas dans `featured/`.
- **Pannes** : une source en panne ou un fichier coupé est ignoré. Sous 50 chaînes, la génération échoue et la version
  en ligne reste.

## Réglages

- `sources.json` : guides, priorités, fenêtre, taille maximale, minimum de chaînes. Nouvelle source = une ligne avec
  `id`, `name`, `priority` et `urls` (adresses essayées dans l'ordre ; XML, gzip, xz ou zip). `"enabled": false` la coupe.
  49 guides d'autres pays sont prêts mais coupés, en attendant l'accord pour les republier. Essai du 26/12/2026 avec tous :
  13 311 chaînes, 1,34 million de programmes, 280 Mo, `index.json` de 3,2 Mo, 2 min 30, 1,4 Go de mémoire
  (Cloudflare Pages gratuit : 20 000 fichiers au plus).
- `themes.json` : mots des genres. À garder identiques à `CategoryWords.kt`.

## Mise en ligne

Le plus simple est un dépôt à part, qui contient seulement `outils/epg-backend/` et `.github/workflows/build-epg.yml` :
le code de l'application reste privé.

**GitHub Pages**
1. Settings › Pages › Source : « GitHub Actions ».
2. Actions › Guide TV › Run workflow. L'adresse s'affiche à la fin. Ensuite, le guide se refait toutes les 6 heures.

**Cloudflare** (`cloudflare.py`, `wrangler.jsonc` ; conseillé pour la version publique)
1. Jeton : https://dash.cloudflare.com/profile/api-tokens › Create Token › modèle « Edit Cloudflare Workers », pour votre
   seul compte. Il ne sert qu'à publier et ne va jamais dans un fichier du dépôt.
2. Dépôt › Settings › Secrets and variables › Actions › New repository secret : `CLOUDFLARE_API_TOKEN`. (Si le jeton ouvre
   plusieurs comptes : aussi `CLOUDFLARE_ACCOUNT_ID`.)
3. Actions › Guide TV › Run workflow : l'adresse est à la fin de l'étape « Cloudflare », après une vérification.
4. Quand plus rien ne lit l'ancienne adresse : variable `GITHUB_PAGES` = `non`, pour ne plus publier sur GitHub Pages.

Fichiers statiques : demandes gratuites et illimitées, 20 000 fichiers au plus en offre gratuite. La génération reste faite
par GitHub Actions. Sans secret, rien ne change : seul GitHub Pages est publié.

## À savoir

- Avant la publication sur les stores, vérifiez l'accord des guides pour la republication. GitHub Pages n'est pas prévu pour un service commercial.
- GitHub peut suspendre un workflow programmé après 60 jours sans activité dans un dépôt public : un bouton le réactive.
