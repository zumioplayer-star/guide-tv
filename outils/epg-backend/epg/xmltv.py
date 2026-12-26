"""Lecture d'un guide XMLTV en flux : la mémoire ne dépend que des programmes gardés, pas de la taille du fichier."""
import calendar
import re
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from typing import Optional

from .text import name_key, plain

_DATE = re.compile(r"^\s*(\d{8})(\d{2})(\d{2})(\d{2})?\s*(?:([+-])(\d{2}):?(\d{2})|Z|UTC|GMT)?\s*$")
_ONSCREEN = re.compile(r"[Ss](\d{1,3})\s*[Ee](?:p\.?\s*)?(\d{1,4})")
_days = {}

DESC_MAX = 1500
MAX_DURATION = 24 * 3600
_FILLERS = {
    "programme indisponible", "programmes indisponibles", "programme non disponible", "aucune information",
    "aucun programme", "pas d'information", "pas de programme", "a confirmer", "programme a venir", "sans titre",
    "fin des programmes", "fin de programme", "no information", "no programme information", "no data", "no epg",
    "no program", "no programme", "to be announced", "tba", "unknown", "off air", "n/a", "-", "...",
}
_NO_DESC = {"le resume n'est pas disponible", "aucune description", "aucune description disponible", "no description available"}


@dataclass
class Programme:
    start: int
    stop: int
    title: str
    subtitle: Optional[str] = None
    description: Optional[str] = None
    image: Optional[str] = None
    categories: tuple = ()
    season: Optional[int] = None
    episode: Optional[int] = None
    language: str = ""
    theme: Optional[str] = None
    banner: Optional[str] = None
    home_badge: Optional[str] = None
    away_badge: Optional[str] = None


@dataclass
class Channel:
    raw_id: str
    names: list = field(default_factory=list)
    icon: Optional[str] = None
    programmes: list = field(default_factory=list)


def parse_time(value: Optional[str]) -> Optional[int]:
    """« 20261225210000 +0100 » → secondes Unix UTC. Sans décalage : heure UTC (règle XMLTV)."""
    m = _DATE.match(value or "")
    if not m:
        return None
    day, hh, mm, ss, sign, oh, om = m.groups()
    base = _days.get(day)
    if base is None:
        month, dom = int(day[4:6]), int(day[6:8])
        if not (1 <= month <= 12 and 1 <= dom <= calendar.monthrange(max(int(day[:4]), 1), month)[1]):
            return None
        base = _days[day] = calendar.timegm((int(day[:4]), month, dom, 0, 0, 0))
    t = base + int(hh) * 3600 + int(mm) * 60 + int(ss or 0)
    if sign:
        shift = int(oh) * 3600 + int(om) * 60
        t += -shift if sign == "+" else shift
    return t


def _clean(text: Optional[str]) -> Optional[str]:
    t = " ".join((text or "").split())
    return t or None


def _pick(el, tag: str, languages) -> tuple:
    """Texte dans une des langues voulues, sinon le premier ; et sa langue, si le guide la donne."""
    first = (None, "")
    best = None
    for c in el.iterfind(tag):
        t = _clean(c.text)
        if not t:
            continue
        lang = (c.get("lang") or "").lower()[:2]
        first = first if first[0] else (t, lang)
        if lang in languages and (best is None or languages.index(lang) < best[0]):
            best = (languages.index(lang), t, lang)
    return best[1:] if best else first


def _web(url: Optional[str]) -> Optional[str]:
    u = (url or "").strip()
    return u if u.startswith(("http://", "https://")) else None


def _episode(el):
    for n in el.iterfind("episode-num"):
        text = n.text or ""
        if n.get("system") == "xmltv_ns":
            p = [re.match(r"\s*(\d+)", x) for x in text.split(".")]
            s = int(p[0].group(1)) + 1 if p and p[0] else None
            e = int(p[1].group(1)) + 1 if len(p) > 1 and p[1] else None
            if s or e:
                return s, e
        elif m := _ONSCREEN.search(text):
            return int(m.group(1)), int(m.group(2))
    return None, None


def _cut(text: Optional[str], size: int) -> Optional[str]:
    if text is None or len(text) <= size:
        return text
    return text[: size - 1].rsplit(" ", 1)[0].rstrip(" ,;:") + "…"


def read(stream, window, languages) -> dict:
    """Chaînes du guide avec leurs programmes de la fenêtre [window] = (début, fin). Fichier coupé : ET.ParseError."""
    begin, end = window
    channels = {}
    items = ET.iterparse(stream, events=("start", "end"))
    _, root = next(items)
    depth = 1
    for event, el in items:
        if event == "start":
            depth += 1
            continue
        depth -= 1
        if depth != 1:
            continue
        if el.tag == "channel":
            raw = (el.get("id") or "").strip()
            if raw:
                ch = channels.setdefault(raw, Channel(raw))
                icon = el.find("icon")
                ch.names += [n for n in (_clean(x.text) for x in el.iterfind("display-name")) if n and n not in ch.names]
                ch.icon = ch.icon or _web(icon.get("src") if icon is not None else None)
        elif el.tag == "programme":
            start = parse_time(el.get("start"))
            raw = (el.get("channel") or "").strip()
            if start is not None and raw and start < end and start > begin - MAX_DURATION:
                stop = parse_time(el.get("stop"))
                title, language = _pick(el, "title", languages)
                # Fin absente (0) : complétée par le début du programme suivant dans tidy()
                if title and (stop is None or stop > begin):
                    icon = el.find("icon")
                    season, episode = _episode(el)
                    desc = _pick(el, "desc", languages)[0]
                    channels.setdefault(raw, Channel(raw)).programmes.append(Programme(
                        start, stop or 0, title, _pick(el, "sub-title", languages)[0],
                        _cut(desc if plain(desc or "") not in _NO_DESC else None, DESC_MAX),
                        _web(icon.get("src") if icon is not None else None),
                        tuple(c for c in (_clean(x.text) for x in el.iterfind("category")) if c), season, episode, language,
                    ))
        root.clear()
    return channels


def tidy(ch: Channel, window) -> list:
    """Programmes valides d'une chaîne : triés, sans doublon ni chevauchement, sans titre de remplissage."""
    begin, end = window
    by_start = {}
    for p in ch.programmes:
        old = by_start.get(p.start)
        # Même début : on garde la fiche la plus complète
        if old is None or _richness(p) > _richness(old):
            by_start[p.start] = p
    ordered = [by_start[s] for s in sorted(by_start)]
    keys = {name_key(n) for n in ch.names}
    out = []
    for i, p in enumerate(ordered):
        following = ordered[i + 1].start if i + 1 < len(ordered) else None
        if p.stop <= 0 or (following and p.stop > following):
            p.stop = following or 0
        length = p.stop - p.start
        if length < 60 or length > MAX_DURATION or p.stop <= begin or p.start >= end:
            continue
        if plain(p.title) in _FILLERS or (length >= 4 * 3600 and name_key(p.title) in keys):
            continue
        out.append(p)
    return out


def _richness(p: Programme) -> int:
    return (p.stop > 0) * 4 + bool(p.description) * 2 + bool(p.image) + bool(p.subtitle)
