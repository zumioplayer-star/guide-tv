# Guide TV centralisé

Télécharge des guides XMLTV publics, garde la meilleure source de chaque chaîne, ajoute les affiches et écussons des
matchs, puis écrit de petits fichiers JSON statiques. Les téléviseurs Samsung et LG et l'Apple TV n'ont plus de gros
fichier XMLTV à lire. L'application Android garde son guide local (`live.db`) et ne lit que `featured/sport.json`.

Python 3.10 ou plus, sans aucune bibliothèque à installer.

```
python -m unittest discover -s tests     tests, sans réseau
python build.py                          génère dist/
python build.py --no-sport               plus rapide, sans TheSportsDB
```

## Fichiers générés

| Fichier | Contenu |
|---|---|
| `index.json` | date de génération, statistiques, état de chaque source, catalogue des chaînes |
| `channels/{id}.json` | grille complète d'une chaîne, 30 ko au plus |
| `featured/{thème}.json` | cartes d'« À la une » des 24 prochaines heures : `sport`, `info`, `jeunesse`, `divertissement`, `films`, `series`, `documentaires` |

Toutes les heures sont en secondes Unix UTC. Dans les grilles et le catalogue, un champ inconnu est absent ou `null`.

**index.json**, une chaîne :
`{"id":"france2.fr","name":"France 2","names":["France 2 HD"],"ids":[],"country":"fr","icon":"https://…","source":"xmltvfr","programmes":168,"start":…,"stop":…}`
`names` et `ids` sont les autres noms et identifiants connus : ils servent à relier une chaîne de playlist à sa grille.

**channels/france2.fr.json** :
`{"id","name","icon","source","generated","programmes":[{"start","stop","title","subtitle","description","image","category","theme","season","episode","home_badge","away_badge","banner"}]}`

**featured/sport.json** :
`{"theme","generated","from","to","items":[{"channel_id","channel_name","title","subtitle","poster","home_badge","away_badge","start","stop"}]}`
Ces neuf champs sont toujours présents. Pour un match reconnu, `poster` est l'affiche du match, sinon l'image du guide.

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
- **Sport** : match à 15 minutes près et ses deux équipes citées ; ou une équipe et la compétition, si un seul match
  convient. F1 et tennis : la compétition suffit, bannière sans écussons. Dans le doute, rien n'est ajouté.
- **Taille** : si une grille dépasse 30 ko, ses résumés sont raccourcis, puis ses champs secondaires retirés (genre, image,
  sous-titre). Tous les programmes restent : une chaîne aux centaines de dessins animés courts peut dépasser 30 ko.
- **Langue** : une émission annoncée dans une autre langue que `languages` reste dans la grille, mais pas dans `featured/`.
- **Pannes** : une source en panne ou un fichier coupé est ignoré. Sous 50 chaînes, la génération échoue et la version
  en ligne reste.

## Réglages

- `sources.json` : guides, priorités, fenêtre, taille maximale, minimum de chaînes. Nouvelle source = une ligne avec
  `id`, `name`, `priority` et `urls` (adresses essayées dans l'ordre ; XML, gzip, xz ou zip). `"enabled": false` la coupe.
  49 guides d'autres pays sont prêts mais coupés, en attendant l'accord pour les republier. Essai du 26/12/2026 avec tous :
  13 311 chaînes, 1,34 million de programmes, 280 Mo, `index.json` de 3,2 Mo, 2 min 30 sans le sport, 1,4 Go de mémoire
  (Cloudflare Pages gratuit : 20 000 fichiers au plus).
- `sports.json` : compétitions suivies et noms français des équipes.
- `themes.json` : mots des genres. À garder identiques à `CategoryWords.kt`.

## Mise en ligne

Le plus simple est un dépôt à part, qui contient seulement `outils/epg-backend/` et `.github/workflows/build-epg.yml` :
le code de l'application reste privé.

**GitHub Pages**
1. Settings › Pages › Source : « GitHub Actions ».
2. Actions › Guide TV › Run workflow. L'adresse s'affiche à la fin. Ensuite, le guide se refait toutes les 6 heures.

**Cloudflare Pages** (conseillé pour la version publique)
1. Créez un projet Pages vide, et un jeton d'API avec le droit « Cloudflare Pages : modifier ».
2. Settings › Secrets and variables › Actions : secrets `CLOUDFLARE_API_TOKEN` et `CLOUDFLARE_ACCOUNT_ID`, variable
   `CLOUDFLARE_PROJECT` (nom du projet). Variable `GITHUB_PAGES` = `non` pour ne plus publier sur GitHub Pages.

Puis donnez cette adresse à l'application.

Clé TheSportsDB personnelle (facultative) : secret `THESPORTSDB_KEY`. Elle n'est jamais écrite dans le journal.

## À savoir

- La clé publique de TheSportsDB ne renvoie que 3 matchs par compétition et par jour. Les championnats sont complétés par
  leur journée entière ; en NBA, certains matchs peuvent rester sans écussons.
- Avant la publication sur les stores, vérifiez les conditions de TheSportsDB (usage commercial, mention de la source) et
  l'accord des guides pour la republication. GitHub Pages n'est pas prévu pour un service commercial.
- GitHub peut suspendre un workflow programmé après 60 jours sans activité dans un dépôt public : un bouton le réactive.
