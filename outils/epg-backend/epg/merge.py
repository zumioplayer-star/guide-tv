"""Fusion des sources : 1 chaîne = 1 seule source gagnante, jamais deux guides mélangés."""
from collections import defaultdict
from dataclasses import dataclass, field
from typing import Optional

from .text import country_of, name_key, normalize_id
from .xmltv import tidy


@dataclass
class Candidate:
    source: str
    priority: int
    raw_id: str
    id: str
    names: list
    icon: Optional[str]
    programmes: list


@dataclass
class Merged:
    id: str
    name: str
    names: list
    ids: list
    country: str
    icon: Optional[str]
    source: str
    programmes: list = field(default_factory=list)


def candidates(source: dict, channels: dict, window) -> list:
    out = []
    for ch in channels.values():
        programmes = tidy(ch, window)
        ch.programmes = []
        if programmes:
            out.append(Candidate(source["id"], source["priority"], ch.raw_id, normalize_id(ch.raw_id),
                                 ch.names or [ch.raw_id], ch.icon, programmes))
    return out


def merge(cands: list) -> list:
    """Même chaîne : même identifiant normalisé, ou même nom dans le même pays. Gagne la source qui a le plus de
    programmes valides ; à égalité, la plus prioritaire."""
    parent = list(range(len(cands)))

    def root(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    seen = {}
    for i, c in enumerate(cands):
        country = country_of(c.raw_id)
        # Un nom sans lettre est un numéro de chaîne : jamais un point commun
        names = [name_key(n) for n in c.names if any(x.isalpha() for x in n)]
        for key in [("id", c.id)] + [("nom", country, n) for n in names]:
            parent[root(i)] = root(seen.setdefault(key, i))
    groups = defaultdict(list)
    for i, c in enumerate(cands):
        groups[root(i)].append(c)

    out = []
    for members in groups.values():
        members.sort(key=lambda c: (c.priority, c.source, c.id, c.raw_id))
        best = max(members, key=lambda c: (len(c.programmes), -c.priority))
        # Identifiant et nom : ceux de la source la plus prioritaire, pour qu'ils ne changent pas avec le gagnant
        first = members[0]
        out.append(Merged(
            id=first.id, name=first.names[0], country=country_of(first.raw_id),
            names=list(dict.fromkeys(n for c in members for n in c.names)),
            ids=list(dict.fromkeys(c.id for c in members)),
            icon=next((c.icon for c in [best] + members if c.icon), None),
            source=best.source, programmes=best.programmes,
        ))
    out.sort(key=lambda m: (name_key(m.name), m.id))
    return out
