"""Écriture des fichiers JSON : index.json, channels/{id}.json, images/{id}.json et featured/{thème}.json."""
import json
import os
import shutil

from .text import name_key
from .themes import THEME_FILES
from .xmltv import _cut

HEADERS = "/*\n  Access-Control-Allow-Origin: *\n  Cache-Control: public, max-age=1800\n"
SPORT_MIN = 15 * 60  # plus court : clips et bandes-annonces des chaînes thématiques, jamais un match
# Champs retirés un par un d'une grille encore trop lourde sans ses résumés
LIGHT_ORDER = ("subtitle", "season", "episode", "category", "image")


def dumps(data) -> bytes:
    return json.dumps(data, ensure_ascii=False, separators=(",", ":")).encode()


def _write(path: str, data: bytes) -> int:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as f:
        f.write(data)
    return len(data)


def programme_json(p, desc_size: int, light: int = 0) -> dict:
    d = {
        "start": p.start, "stop": p.stop, "title": p.title, "subtitle": p.subtitle,
        "description": _cut(p.description, desc_size) if desc_size else None, "image": p.image,
        "category": p.categories[0] if p.categories else None, "theme": p.theme, "season": p.season, "episode": p.episode,
    }
    for key in LIGHT_ORDER[:light]:
        d[key] = None
    return {k: v for k, v in d.items() if v is not None}


def channel_json(ch, generated: int, max_bytes: int) -> bytes:
    """Grille d'une chaîne, sous la taille voulue : résumés raccourcis, puis, pour les chaînes aux centaines de
    programmes très courts (dessins animés), champs secondaires retirés. Les programmes sont tous gardés."""
    data = b""
    steps = [(size, 0) for size in (1500, 800, 500, 350, 260, 180, 120, 60, 0)] + [(0, n + 1) for n in range(len(LIGHT_ORDER))]
    for size, light in steps:
        data = dumps({"id": ch.id, "name": ch.name, "icon": ch.icon, "source": ch.source, "generated": generated,
                      "programmes": [programme_json(p, size, light) for p in ch.programmes]})
        if len(data) <= max_bytes:
            break
    return data


def images_json(ch) -> bytes:
    """Images et genres d'une chaîne, sans le reste : pour compléter un guide que l'appareil a déjà (4 fois plus léger)."""
    return dumps({"id": ch.id, "programmes": [
        {k: v for k, v in (("start", p.start), ("stop", p.stop), ("title", p.title), ("image", p.image),
                           ("category", p.categories[0] if p.categories else None)) if v is not None}
        for p in ch.programmes if p.image or p.categories]})


def featured(channels: list, theme: str, now: int, hours: int, limit: int, languages=()) -> list:
    """Programmes d'un thème sur les prochaines heures (celui en cours compris), avec les seuls champs des cartes.
    Une émission annoncée dans une autre langue que [languages] n'est pas mise en avant (elle reste dans la grille)."""
    until = now + hours * 3600
    found = []
    for ch in channels:
        for p in ch.programmes:
            if p.theme == theme and p.stop > now and p.start < until and (not languages or not p.language or p.language in languages):
                found.append((ch, p))
    if theme == "sport":
        found = [(ch, p) for ch, p in found if p.stop - p.start >= SPORT_MIN]
    # Une carte par émission : la prochaine diffusion, avec image de préférence
    best = {}
    for ch, p in found:
        key = (name_key(p.title), name_key(p.subtitle) if p.subtitle else "")
        old = best.get(key)
        if old is None or (p.image is None, p.start) < (old[1].image is None, old[1].start):
            best[key] = (ch, p)
    found = list(best.values())
    # Trop de cartes : celles qui ont une image d'abord, puis les plus proches
    found.sort(key=lambda x: (not x[1].image, x[1].start, x[0].id))
    kept = sorted(found[:limit], key=lambda x: (x[1].start, x[0].id))
    return [{
        "channel_id": ch.id, "channel_name": ch.name, "title": p.title, "subtitle": p.subtitle,
        "poster": p.image, "start": p.start, "stop": p.stop,
    } for ch, p in kept]


def write_all(out: str, channels: list, now: int, config: dict, sources: list) -> dict:
    """Écrit tout dans un dossier voisin, puis remplace [out] d'un coup : jamais de site à moitié écrit."""
    tmp = out.rstrip("/\\") + ".tmp"
    shutil.rmtree(tmp, ignore_errors=True)
    index, sizes = [], []
    for ch in channels:
        size = _write(f"{tmp}/channels/{ch.id}.json", channel_json(ch, now, config["channel_file"]["max_bytes"]))
        sizes.append(size)
        _write(f"{tmp}/images/{ch.id}.json", images_json(ch))
        index.append({
            "id": ch.id, "name": ch.name, "names": [n for n in ch.names if n != ch.name],
            "ids": [i for i in ch.ids if i != ch.id], "country": ch.country or None, "icon": ch.icon, "source": ch.source,
            "programmes": len(ch.programmes), "start": ch.programmes[0].start, "stop": ch.programmes[-1].stop,
        })
    counts = {}
    f = config["featured"]
    for theme in THEME_FILES:
        items = featured(channels, theme, now, f["hours"], f["max_items"], config["languages"])
        counts[theme] = len(items)
        _write(f"{tmp}/featured/{theme}.json",
               dumps({"theme": theme, "generated": now, "from": now, "to": now + f["hours"] * 3600, "items": items}))
    stats = {
        "channels": len(channels), "programmes": sum(len(c.programmes) for c in channels),
        "channel_bytes": {"average": sum(sizes) // max(len(sizes), 1), "max": max(sizes, default=0)},
        "featured": counts, "sources": sources,
    }
    _write(f"{tmp}/index.json", dumps({
        "generated": now, "from": now - config["window"]["past_hours"] * 3600,
        "to": now + config["window"]["future_hours"] * 3600, "stats": stats, "channels": index,
    }))
    _write(f"{tmp}/_headers", HEADERS.encode())
    _write(f"{tmp}/.nojekyll", b"")
    shutil.rmtree(out, ignore_errors=True)
    os.replace(tmp, out)
    return stats
