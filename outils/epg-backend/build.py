#!/usr/bin/env python3
"""Génère le guide TV centralisé dans dist/. Bibliothèque standard seulement (Python 3.10 ou plus). Voir README.md."""
import argparse
import json
import os
import sys
import time
from pathlib import Path

from epg import sports
from epg.fetch import download, fetch_bytes, log, open_guide
from epg.merge import candidates, merge
from epg.output import write_all
from epg.text import normalize_id
from epg.themes import Themes
from epg.xmltv import read

HERE = Path(__file__).resolve().parent


def load(name) -> dict:
    return json.loads(Path(name).read_text(encoding="utf-8"))


def read_source(source: dict, window, languages) -> tuple:
    """Chaînes d'une source et son bilan. Première adresse qui répond avec un guide entier ; un fichier coupé est refusé."""
    error = "aucune adresse"
    for url in source["urls"]:
        path = None
        began = time.time()
        try:
            path = download(url)
            size = os.path.getsize(path)
            with open_guide(path) as f:
                found = candidates(source, read(f, window, languages), window)
            count = sum(len(c.programmes) for c in found)
            if not count:
                raise ValueError("aucun programme dans la fenêtre")
            log(f"  {source['name']} : {len(found)} chaînes, {count} programmes, {size / 1e6:.1f} Mo, {time.time() - began:.0f} s")
            return found, {"id": source["id"], "name": source["name"], "ok": True, "channels": len(found), "programmes": count}
        except Exception as e:
            error = f"{type(e).__name__} : {e}"
            log(f"  {source['name']} : échec, {error}")
        finally:
            if path:
                os.unlink(path)
    return [], {"id": source["id"], "name": source["name"], "ok": False, "error": error[:200]}


def channel_categories(url: str) -> dict:
    """Spécialité des chaînes (iptv-org), par identifiant normalisé. Facultatif : sans elle, seul le genre compte."""
    try:
        return {normalize_id(c["id"]): c["categories"] for c in json.loads(fetch_bytes(url)) if c.get("categories")}
    except Exception as e:
        log(f"  spécialités des chaînes : indisponibles ({type(e).__name__})")
        return {}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--sources", default=HERE / "sources.json", help="liste des guides (défaut : sources.json)")
    ap.add_argument("--out", default=HERE / "dist", help="dossier généré (défaut : dist)")
    ap.add_argument("--no-sport", action="store_true", help="sans TheSportsDB (essai rapide)")
    ap.add_argument("--now", type=int, default=None, help="heure de référence, en secondes Unix (tests)")
    args = ap.parse_args(argv)

    config = load(args.sources)
    sport_config = load(HERE / "sports.json")
    now = args.now or int(time.time())
    window = (now - config["window"]["past_hours"] * 3600, now + config["window"]["future_hours"] * 3600)

    log("Guides")
    found, report = [], []
    for source in sorted((s for s in config["sources"] if s.get("enabled", True)), key=lambda s: s["priority"]):
        cands, status = read_source(source, window, config["languages"])
        found += cands
        report.append(status)
    channels = merge(found)
    for status in report:
        status["won"] = sum(1 for c in channels if c.source == status["id"])
    if len(channels) < config["min_channels"]:
        log(f"ERREUR : {len(channels)} chaînes seulement (minimum {config['min_channels']}). Rien n'est publié : la version en ligne reste.")
        return 1

    url = config.get("channel_categories_url")
    themes = Themes(load(HERE / "themes.json"), channel_categories(url) if url else None)
    for ch in channels:
        for p in ch.programmes:
            p.theme = themes.of_programme(p, ch.ids)

    sport = {"events": 0, "matched": 0, "source": "TheSportsDB"}
    if not args.no_sport:
        log("Sport")
        events, errors = sports.load_events(sport_config, now, os.environ.get("THESPORTSDB_KEY") or None)
        sport.update(events=len(events), errors=errors, matched=sports.enrich(channels, sports.Matcher(events, sport_config)))
        log(f"  {len(events)} matchs, {sport['matched']} programmes habillés")

    stats = write_all(str(args.out), channels, now, config, report, sport)
    log(f"Écrit : {stats['channels']} chaînes, {stats['programmes']} programmes, fichier de chaîne "
        f"{stats['channel_bytes']['average'] / 1024:.0f} ko en moyenne ({stats['channel_bytes']['max'] / 1024:.0f} ko au plus) ; "
        + ", ".join(f"{k} {v}" for k, v in stats["featured"].items()))
    return 0


if __name__ == "__main__":
    sys.exit(main())
