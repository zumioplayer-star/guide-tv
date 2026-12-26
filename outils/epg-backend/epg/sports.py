"""Sport : matchs du jour et du lendemain (TheSportsDB, API gratuite, sans scores) croisés avec le guide."""
import bisect
import json
import re
import time
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Optional

from .fetch import fetch_bytes, log
from .text import phrase, plain, words

_VERSUS = re.compile(r"\s*/\s*|\s+[-–—]\s+|\s+(?:vs?\.?|contre|x)\s+", re.I)
_CLUB_WORDS = {"fc", "cf", "ac", "as", "sc", "afc", "rc", "ssc", "club", "calcio"}


@dataclass
class Event:
    start: int
    league: dict
    home: list
    away: list
    home_badge: Optional[str]
    away_badge: Optional[str]
    banner: Optional[str]


def _web(url):
    return url if isinstance(url, str) and url.startswith("http") else None


def _variants(name: str, teams: dict) -> list:
    """Écritures d'une équipe : nom officiel, sans les mots de club, noms français."""
    all_names = {phrase(name)}
    short = [w for w in words(name) if w not in _CLUB_WORDS]
    if short:
        all_names.add(" " + " ".join(short) + " ")
    key = plain(name)
    for official, others in teams.items():
        if plain(official) in (key, " ".join(short)) or key in map(plain, others):
            all_names |= {phrase(o) for o in others}
    return sorted((n for n in all_names if n.strip()), key=len, reverse=True)


def parse_event(raw: dict, league: dict, config: dict) -> Optional[Event]:
    text = (raw.get("strTimestamp") or "").replace("Z", "").split("+")[0]
    try:
        start = int(datetime.fromisoformat(text).replace(tzinfo=timezone.utc).timestamp())
    except ValueError:
        return None
    suffix = config.get("badge_suffix", "")

    def badge(field):
        u = _web(raw.get(field))
        return u + suffix if u else None

    home, away = raw.get("strHomeTeam") or "", raw.get("strAwayTeam") or ""
    solo = league.get("individual", False)
    return Event(
        start, league,
        [] if solo else _variants(home, config["teams"]), [] if solo else _variants(away, config["teams"]),
        None if solo else badge("strHomeTeamBadge"), None if solo else badge("strAwayTeamBadge"),
        _web(raw.get("strThumb")) or _web(raw.get("strBanner")),
    )


def load_events(config: dict, now: int, key: str = None, get=fetch_bytes, sleep=time.sleep) -> tuple:
    """Matchs d'aujourd'hui et de demain, et nombre de demandes sans réponse. Une demande par compétition et par jour ;
    la clé gratuite n'y renvoie que 3 matchs, alors une réponse pleine est complétée par la journée de championnat
    entière. Une panne n'arrête jamais la génération du guide."""
    today = datetime.fromtimestamp(now, timezone.utc).date()
    days = [str(today), str(today + timedelta(days=1))]
    events, errors = {}, 0

    def ask(league: dict, query: str) -> list:
        nonlocal errors
        try:
            data = json.loads(get(f"{config['api']}/{key or config['public_key']}/{query}", tries=3) or b"{}") or {}
            return [r for r in data.get("events") or [] if str(r.get("idLeague")) == league["id"]]
        except Exception as e:
            errors += 1
            # L'adresse contient la clé : elle n'est jamais écrite dans le journal
            log(f"  sport : {league['name']} illisible ({e.__cause__ or type(e).__name__})")
            return []
        finally:
            sleep(config["delay_seconds"])

    for league in config["leagues"]:
        rounds = set()
        found = []
        for day in days:
            raws = ask(league, f"eventsday.php?d={day}&l={league['id']}")
            found += raws
            if len(raws) >= config["day_limit"]:
                rounds |= {(r.get("intRound"), r.get("strSeason")) for r in raws}
            if errors >= 4 and not events and not found:
                log("  sport : service indisponible, guide généré sans écussons")
                return [], errors
        for number, season in sorted((r, s) for r, s in rounds if str(r or "0") != "0" and s):
            found += ask(league, f"eventsround.php?id={league['id']}&r={number}&s={season}")
        for raw in found:
            if (e := parse_event(raw, league, config)) and (raw.get("strTimestamp") or "")[:10] in days:
                events[raw.get("idEvent") or id(raw)] = e
    return list(events.values()), errors


class Matcher:
    def __init__(self, events: list, config: dict):
        self.events = sorted(events, key=lambda e: e.start)
        self.starts = [e.start for e in self.events]
        self.tolerance = config["tolerance_minutes"] * 60
        # Noms partagés par plusieurs équipes (« Paris », « Real », « Milan ») : insuffisants quand une seule est citée
        known = [set(_variants(t, config["teams"])) for t in config["teams"]] + [set(t) for e in events for t in (e.home, e.away)]
        self.shared = {n for t in known for n in t if any(n in o for u in known if not (u & t) for o in u)}
        self.keywords = {l["id"]: [phrase(k) for k in l["keywords"]] for l in config["leagues"]}

    def find(self, p) -> Optional[Event]:
        """Match diffusé par ce programme. Dans le doute, rien : pas d'écussons vaut mieux que de faux écussons."""
        near = self.events[bisect.bisect_left(self.starts, p.start - self.tolerance):
                           bisect.bisect_right(self.starts, p.start + self.tolerance)]
        if not near:
            return None
        head = f"{p.title} | {p.subtitle or ''}"
        title, full = phrase(head), phrase(f"{head} | {' '.join(p.categories)} | {(p.description or '')[:200]}")

        def has(names, text):
            return any(n in text for n in names)

        def closest(found):
            return min(found, key=lambda e: abs(e.start - p.start)) if found else None

        # 1. Les deux équipes citées
        for text in (title, full):
            if both := [e for e in near if e.home and e.away and has(e.home, text) and has(e.away, text)]:
                return closest(both)
        # 2. Une équipe et la compétition, si le titre ne cite pas une autre affiche et qu'un seul match convient
        if not _VERSUS.search(f"{p.title} {p.subtitle or ''}"):
            one = [e for e in near if e.home and self._league(e, full)
                   and any(n in title for n in e.home + e.away if n not in self.shared)]
            if len(one) == 1:
                return one[0]
        # 3. Sport sans équipes : la compétition suffit
        return closest([e for e in near if e.league.get("individual") and self._league(e, full)])

    def _league(self, e, text) -> bool:
        return any(k in text for k in self.keywords[e.league["id"]])


def enrich(channels: list, matcher: Matcher) -> int:
    count = 0
    for ch in channels:
        for p in ch.programmes:
            if p.theme == "sport" and (e := matcher.find(p)):
                p.home_badge, p.away_badge, p.banner = e.home_badge, e.away_badge, e.banner
                count += 1
    return count
