"""Noms et mots : clé d'un nom de chaîne, identifiant normalisé, découpage en mots sans accents."""
import hashlib
import re
import unicodedata

_MARKS = re.compile(r"[\u0300-\u036f\u0610-\u061a\u064b-\u065f\u0670\u0640\u20d0-\u20ff\ufe00-\ufe0f]")
_PLAIN = str.maketrans({"ł": "l", "ø": "o", "đ": "d", "ı": "i", "ß": "ss", "æ": "ae", "œ": "oe", "ة": "ه", "ى": "ي"})
_SPLIT = re.compile(r"[^\w]+|_+")
_QUALITY = {"sd", "hd", "fhd", "uhd", "hdr", "4k", "8k", "hevc", "h265", "hd1", "1080p", "720p"}
_PREFIX = re.compile(r"^\s*(?:[|\[(][A-Za-z0-9 +]{1,8}[|\])]\s*[-:]?\s*|[A-Za-z]{2}\s*:\s*)")


def plain(text: str) -> str:
    """Minuscules, sans accents ni décorations (« Télé Québec » → « tele quebec »)."""
    t = unicodedata.normalize("NFKD", text.lower().translate(_PLAIN))
    return _MARKS.sub("", t).translate(_PLAIN)


def words(text: str) -> list:
    """Mots nettoyés ; l'article arabe collé est retiré (« الأطفال » → « اطفال »)."""
    out = []
    for w in _SPLIT.split(plain(text)):
        if len(w) > 4 and w.startswith("وال"):
            w = w[3:]
        elif len(w) > 3 and w.startswith("ال"):
            w = w[2:]
        if w:
            out.append(w)
    return out


def phrase(text: str) -> str:
    """Mots entourés d'espaces, pour chercher un nom entier : « Paris-SG / OM » → « paris sg om » avec bords."""
    return " " + " ".join(words(text)) + " "


def name_key(name: str) -> str:
    """Clé d'un nom de chaîne : « FR: Télé Québec HD » = « Tele Quebec ». Jamais vide."""
    base = _PREFIX.sub("", name, count=1)
    base = base if base.strip() else name
    t = re.sub(r"[^\w+]+|_+", " ", plain(base)).split()
    kept = [w for w in t if w not in _QUALITY] or t
    return "".join(kept) or name.strip().lower()


def country_of(raw_id: str) -> str:
    """Pays écrit à la fin d'un identifiant XMLTV (« TF1.fr@SD » → « fr »), ou vide."""
    m = re.search(r"\.([a-z]{2})\d?$", raw_id.strip().lower().split("@")[0])
    return m.group(1) if m else ""


def normalize_id(raw_id: str) -> str:
    """Identifiant commun à toutes les sources, utilisable comme nom de fichier :
    « France.2.fr », « France2.fr@HD » et « FRANCE 2 HD.fr » → « france2.fr »."""
    base = raw_id.strip().split("@")[0]
    country = country_of(base)
    body = base[: base.rfind(".")] if country else base
    parts = re.sub(r"[^\w]+|_+", " ", plain(body.replace("+", " plus "))).split()
    parts = [p for p in parts if p not in _QUALITY] or parts
    joined = "".join(parts)
    joined = re.sub(r"(?<=[^\W_]{3})(?:fhd|uhd|hd)$", "", joined)
    if not joined or not joined.isascii():
        joined = "c" + hashlib.sha1((joined or raw_id).encode()).hexdigest()[:12]
    return (joined + "." + country if country else joined)[:120]
