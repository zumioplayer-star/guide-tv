"""Thème d'un programme : son genre d'abord, sinon la spécialité de la chaîne. Mêmes mots que l'application."""
from .text import words

THEME_FILES = ("sport", "info", "jeunesse", "divertissement", "films", "series", "documentaires")


class Themes:
    def __init__(self, config: dict, channel_categories: dict = None):
        self.adult = self._entries(config["adult"])
        self.not_adult = self._entries(config["not_adult"])
        self.themes = [(t["file"], self._entries(t["words"])) for t in config["themes"]]
        self.by_category = config["channel_categories"]
        self.channel_categories = channel_categories or {}
        self.memo = {}

    @staticmethod
    def _entries(text: str) -> list:
        out = []
        for e in (x.strip() for x in text.split(",")):
            parts = []
            for p in e.split():
                ws = words(p.rstrip("*"))
                parts += [(w, p.endswith("*") and i == len(ws) - 1) for i, w in enumerate(ws)]
            if parts:
                out.append(parts)
        return out

    @staticmethod
    def _matches(entries: list, ws: list) -> bool:
        return any(
            all(ws[i + j].startswith(w) if start else ws[i + j] == w for j, (w, start) in enumerate(e))
            for e in entries for i in range(len(ws) - len(e) + 1)
        )

    def of_category(self, category: str):
        if category not in self.memo:
            ws = words(category)
            adult = self._matches(self.adult, ws) and not self._matches(self.not_adult, ws)
            self.memo[category] = "adulte" if adult else next((f for f, e in self.themes if self._matches(e, ws)), None)
        return self.memo[category]

    def of_programme(self, programme, channel_ids: list):
        """Thème du programme, ou None. Un genre adulte n'est jamais mis en avant."""
        found = [self.of_category(c) for c in programme.categories]
        if "adulte" in found:
            return None
        known = [f for f in found if f]
        if known:
            # Plusieurs genres (« Film », « Animation ») : l'ordre des thèmes décide
            order = [f for f, _ in self.themes]
            return min(known, key=order.index)
        for i in channel_ids:
            for c in self.channel_categories.get(i, ()):
                if c in self.by_category:
                    return self.by_category[c]
        return None
