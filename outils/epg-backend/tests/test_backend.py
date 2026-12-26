"""Tests du guide centralisé : python -m unittest discover -s tests (sans réseau)."""
import calendar
import contextlib
import gzip
import io
import json
import lzma
import sys
import tempfile
import time
import unittest
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import build  # noqa: E402
from epg import sports  # noqa: E402
from epg.fetch import open_guide  # noqa: E402
from epg.merge import candidates, merge  # noqa: E402
from epg.output import channel_json, featured  # noqa: E402
from epg.text import name_key, normalize_id  # noqa: E402
from epg.themes import THEME_FILES, Themes  # noqa: E402
from epg.xmltv import Channel, Programme, parse_time, read, tidy  # noqa: E402

NOW = calendar.timegm((2026, 12, 25, 18, 0, 0))
WINDOW = (NOW - 24 * 3600, NOW + 72 * 3600)
H = 3600
SPORT = build.load(build.HERE / "sports.json")
THEMES = build.load(build.HERE / "themes.json")


def stamp(t, zone="+0000"):
    return time.strftime("%Y%m%d%H%M%S", time.gmtime(t)) + " " + zone


def prog(channel, start, stop, title, extra=""):
    end = f' stop="{stamp(stop)}"' if stop else ""
    return f'<programme start="{stamp(start)}"{end} channel="{channel}"><title>{title}</title>{extra}</programme>'


def guide(channels, programmes):
    head = "".join(f'<channel id="{i}"><display-name>{n}</display-name></channel>' for i, n in channels)
    return f'<?xml version="1.0" encoding="UTF-8"?><tv>{head}{"".join(programmes)}</tv>'.encode()


def parsed(data, languages=("fr",)):
    return read(io.BytesIO(data), WINDOW, list(languages))


def source(id="a", priority=1):
    return {"id": id, "priority": priority}


class Names(unittest.TestCase):
    def test_ids(self):
        for raw, wanted in {
            "TF1.fr": "tf1.fr", "France.2.fr": "france2.fr", "France2.fr@HD": "france2.fr", "FRANCE 2 HD.fr": "france2.fr",
            "TF1HD.fr": "tf1.fr", "Canal+.fr": "canalplus.fr", "CanalPlus.fr": "canalplus.fr", "Canal+ Sport.fr": "canalplussport.fr",
            "Télé.Québec.ca": "telequebec.ca", "RTL.TVI.be": "rtltvi.be", "BBC.One.uk2": "bbcone.uk", "SansPays": "sanspays", "HD1.fr": "hd1.fr",
        }.items():
            self.assertEqual(wanted, normalize_id(raw), raw)

    def test_id_is_always_a_safe_and_stable_file_name(self):
        ids = [normalize_id(x) for x in ("الجزيرة.qa", "العربية.ae", "../../etc/passwd", "a/b\\c:d.fr", "*", "+")]
        self.assertEqual(len(ids), len(set(ids)))
        for i in ids:
            self.assertRegex(i, r"^[a-z0-9]+(\.[a-z]{2})?$")
        self.assertEqual(normalize_id("الجزيرة.qa"), normalize_id("الجزيرة HD.qa"))

    def test_name_key(self):
        self.assertEqual(name_key("FR: Télé Québec HD"), name_key("Tele Quebec"))
        self.assertEqual(name_key("|FR| TF1 FHD"), name_key("TF1"))
        self.assertNotEqual(name_key("Canal+"), name_key("Canal"))
        self.assertNotEqual(name_key("الجزيرة"), name_key("العربية"))
        self.assertTrue(name_key("HD") and name_key("***"))


class Xmltv(unittest.TestCase):
    def test_times_are_utc_seconds(self):
        self.assertEqual(NOW, parse_time("20261225190000 +0100"))
        self.assertEqual(NOW, parse_time("20261225180000"))
        self.assertEqual(NOW, parse_time("202612251800 +0000"))
        self.assertEqual(NOW, parse_time("20261225123000 -0530"))
        for bad in (None, "", "demain", "20261345000000", "20260230000000 +0100"):
            self.assertIsNone(parse_time(bad))

    def test_window(self):
        ch = parsed(guide([("a.fr", "A")], [
            prog("a.fr", NOW - 26 * H, NOW - 25 * H, "trop vieux"), prog("a.fr", NOW - 25 * H, NOW - 23 * H, "à cheval"),
            prog("a.fr", NOW + 71 * H, NOW + 73 * H, "encore dedans"), prog("a.fr", NOW + 72 * H, NOW + 73 * H, "trop loin"),
        ]))["a.fr"]
        self.assertEqual(["à cheval", "encore dedans"], [p.title for p in tidy(ch, WINDOW)])

    def test_missing_stop_overlap_duplicates_and_fillers(self):
        ch = parsed(guide([("a.fr", "Chaîne A")], [
            prog("a.fr", NOW, None, "sans fin"), prog("a.fr", NOW + H, NOW + 3 * H, "trop long"),
            prog("a.fr", NOW + 2 * H, NOW + 3 * H, "double"), prog("a.fr", NOW + 2 * H, NOW + 3 * H, "double", "<desc>Le bon</desc>"),
            prog("a.fr", NOW + 3 * H, NOW + 4 * H, "Programme indisponible"), prog("a.fr", NOW + 4 * H, NOW + 12 * H, "CHAINE A"),
            prog("a.fr", NOW + 12 * H, None, "dernier sans fin"),
        ]))["a.fr"]
        out = tidy(ch, WINDOW)
        self.assertEqual([("sans fin", NOW, NOW + H), ("trop long", NOW + H, NOW + 2 * H), ("double", NOW + 2 * H, NOW + 3 * H)],
                         [(p.title, p.start, p.stop) for p in out])
        self.assertEqual("Le bon", out[2].description)

    def test_fields(self):
        extra = ('<title lang="en">News</title><sub-title>Édition du soir</sub-title><desc>' + "mot " * 600 + '</desc><category>Journal</category>'
                 '<icon src="https://img.test/a.jpg"/><episode-num system="xmltv_ns">1.4.0/1</episode-num>')
        data = guide([("a.fr", "A")], [prog("a.fr", NOW, NOW + H, "x", extra).replace("<title>x</title>", '<title lang="de">Nachrichten</title>', 1)])
        p = parsed(data, ("fr", "en"))["a.fr"].programmes[0]
        self.assertEqual(("News", "Édition du soir", 2, 5, "https://img.test/a.jpg"), (p.title, p.subtitle, p.season, p.episode, p.image))
        self.assertLessEqual(len(p.description), 1500)
        self.assertTrue(p.description.endswith("…"))

    def test_truncated_file_is_refused(self):
        with self.assertRaises(ET.ParseError):
            parsed(guide([("a.fr", "A")], [prog("a.fr", NOW, NOW + H, "x")])[:-20])

    def test_compressions(self):
        with tempfile.TemporaryDirectory() as d:
            zipped = io.BytesIO()
            with zipfile.ZipFile(zipped, "w") as z:
                z.writestr("g.xml", "<tv/>")
            for name, data in {"a.xml": b"<tv/>", "a.gz": gzip.compress(b"<tv/>"), "a.xz": lzma.compress(b"<tv/>"), "a.zip": zipped.getvalue()}.items():
                path = Path(d) / name
                path.write_bytes(data)
                with open_guide(str(path)) as f:
                    self.assertEqual(b"<tv/>", f.read(), name)


class Merge(unittest.TestCase):
    def cands(self, src, channels, programmes):
        return candidates(src, parsed(guide(channels, programmes)), WINDOW)

    def test_one_channel_one_winning_source(self):
        first = self.cands(source("un", 1), [("TF1.fr", "TF1"), ("France2.fr", "France 2")],
                           [prog("TF1.fr", NOW, NOW + H, "un")] + [prog("France2.fr", NOW + i * H, NOW + (i + 1) * H, "un") for i in range(2)])
        second = self.cands(source("deux", 2), [("TF1.HD.fr", "TF1 HD"), ("France.2.fr", "France 2")],
                            [prog("TF1.HD.fr", NOW + i * H, NOW + (i + 1) * H, "deux") for i in range(3)]
                            + [prog("France.2.fr", NOW + (5 + i) * H, NOW + (6 + i) * H, "deux") for i in range(2)])
        out = {c.id: c for c in merge(second + first)}
        self.assertEqual({"tf1.fr", "france2.fr"}, set(out))
        # Le plus de programmes valides gagne, sans mélange
        self.assertEqual(("deux", ["deux"] * 3), (out["tf1.fr"].source, [p.title for p in out["tf1.fr"].programmes]))
        # À égalité : la source prioritaire
        self.assertEqual(("un", ["un"] * 2), (out["france2.fr"].source, [p.title for p in out["france2.fr"].programmes]))
        self.assertEqual("TF1", out["tf1.fr"].name)

    def test_same_name_same_country_only(self):
        first = self.cands(source("un", 1), [("C192.fr", "TF1"), ("C1.fr", "Discovery")], [prog("C192.fr", NOW, NOW + H, "x"), prog("C1.fr", NOW, NOW + H, "x")])
        second = self.cands(source("deux", 2), [("TF1.fr", "TF1 HD"), ("Discovery.be", "Discovery")], [prog("TF1.fr", NOW, NOW + H, "x"), prog("Discovery.be", NOW, NOW + H, "x")])
        self.assertEqual({"c192.fr", "c1.fr", "discovery.be"}, {c.id for c in merge(first + second)})

    def test_channel_numbers_do_not_merge(self):
        data = (b'<tv><channel id="a.fr"><display-name>A</display-name><display-name>12</display-name></channel>'
                b'<channel id="b.fr"><display-name>B</display-name><display-name>12</display-name></channel>'
                + prog("a.fr", NOW, NOW + H, "x").encode() + prog("b.fr", NOW, NOW + H, "x").encode() + b"</tv>")
        self.assertEqual(2, len(merge(candidates(source(), parsed(data), WINDOW))))


class ThemesTest(unittest.TestCase):
    def test_programme_themes(self):
        t = Themes(THEMES, {"bein1.fr": ["sports"], "tf1.fr": ["general"]})
        def of(cats, ids=("tf1.fr",)):
            return t.of_programme(Programme(NOW, NOW + H, "x", categories=tuple(cats)), list(ids))
        for cat, wanted in {
            "Film d'animation": "films", "Téléfilm dramatique": "films", "Série policière": "series", "Football": "sport",
            "Magazine sportif": "sport", "Journal": "info", "Météo": "info", "Dessin animé": "jeunesse", "Documentaire animalier": "documentaires",
            "Jeu": "divertissement", "Concert": "divertissement", "Spielfilm": "films", "رياضة": "sport", "Autre": None, "Film érotique": None,
        }.items():
            self.assertEqual(wanted, of([cat]), cat)
        self.assertEqual("films", of(["Animation", "Film"]))
        self.assertEqual("sport", of([], ("bein1.fr",)))
        self.assertIsNone(of([], ("tf1.fr",)))

    def test_every_theme_file_has_words(self):
        self.assertEqual(set(THEME_FILES), {t["file"] for t in THEMES["themes"]})


def event(home, away, league="4334", at=NOW + 3 * H, **more):
    return {"idLeague": league, "strTimestamp": time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(at)), "strHomeTeam": home, "strAwayTeam": away,
            "strHomeTeamBadge": f"https://img.test/{home}.png".replace(" ", ""), "strAwayTeamBadge": f"https://img.test/{away}.png".replace(" ", ""),
            "strThumb": "https://img.test/affiche.jpg", **more}


class Sport(unittest.TestCase):
    def matcher(self, *raws):
        leagues = {l["id"]: l for l in SPORT["leagues"]}
        return sports.Matcher([sports.parse_event(r, leagues[r["idLeague"]], SPORT) for r in raws], SPORT)

    def find(self, m, title, subtitle=None, desc=None, at=NOW + 3 * H, cats=("Football",)):
        return m.find(Programme(at, at + 2 * H, title, subtitle, desc, categories=cats))

    def test_both_teams(self):
        m = self.matcher(event("Paris SG", "Marseille"), event("Lyon", "Monaco"))
        for title, sub, desc in (("Football : PSG / Marseille", None, None), ("Football", "Marseille - Paris-SG", None),
                                 ("Ligue 1", None, "Paris Saint-Germain / OM. 17e journée."), ("OLYMPIQUE DE MARSEILLE vs PARIS SG", None, None)):
            e = self.find(m, title, sub, desc)
            self.assertIsNotNone(e, title)
            self.assertEqual("https://img.test/ParisSG.png/small", e.home_badge)
        self.assertEqual("https://img.test/Lyon.png/small", self.find(m, "Lyon / Monaco").home_badge)

    def test_accents_and_french_names(self):
        m = self.matcher(event("Barcelona", "Atletico Madrid", "4335"), event("Napoli", "Inter Milan", "4332"))
        self.assertIsNotNone(self.find(m, "FC Barcelone / Atlético de Madrid"))
        self.assertIsNotNone(self.find(m, "Naples - Inter"))

    def test_fifteen_minutes(self):
        m = self.matcher(event("Paris SG", "Marseille"))
        self.assertIsNotNone(self.find(m, "PSG / OM", at=NOW + 3 * H - 15 * 60))
        self.assertIsNone(self.find(m, "PSG / OM", at=NOW + 3 * H - 16 * 60))
        self.assertIsNone(self.find(m, "PSG / OM", at=NOW + 3 * H + 16 * 60))

    def test_never_wrong_badges(self):
        m = self.matcher(event("Paris SG", "Marseille"), event("Real Madrid", "Barcelona", "4335"))
        self.assertIsNone(self.find(m, "Ligue 1 : PSG / Nantes"))
        self.assertIsNone(self.find(m, "Ligue 1", "Multiplex"))
        self.assertIsNone(self.find(m, "Ligue 1 : Paris FC"))       # « Paris » seul : deux clubs possibles
        self.assertIsNone(self.find(m, "Liga : Real Sociedad"))
        self.assertIsNone(self.find(m, "Comme à la maison", desc="Un magazine tourné à Marseille."))
        self.assertIsNotNone(self.find(m, "Ligue 1 : Olympique de Marseille"))

    def test_individual_sports_get_the_banner_only(self):
        m = self.matcher(event("", "", "4370"))
        e = self.find(m, "Formule 1 : Grand Prix de Monaco", cats=("F1",))
        self.assertEqual((None, None, "https://img.test/affiche.jpg"), (e.home_badge, e.away_badge, e.banner))
        self.assertIsNone(self.find(m, "MotoGP : Grand Prix de France", cats=("Moto",)))

    def test_requests(self):
        urls = []
        def get(url, tries):
            urls.append(url)
            if "l=4334" in url and "2026-12-25" in url:
                return json.dumps({"events": [event("Paris SG", "Marseille"), event("X", "Y", "9999")]}).encode()
            if "l=4328" in url:
                raise OSError("panne")
            return b'{"events": null}'
        with contextlib.redirect_stderr(io.StringIO()) as err:
            events, errors = sports.load_events(SPORT, NOW, "cle-privee", get=get, sleep=lambda s: None)
        self.assertEqual((1, 2, 2 * len(SPORT["leagues"])), (len(events), errors, len(urls)))
        self.assertIn("/cle-privee/eventsday.php?d=2026-12-26&l=4546", urls[-1 - 2 * 3])
        self.assertNotIn("cle-privee", err.getvalue())

    def test_full_answer_is_completed_by_the_round(self):
        day = [event(f"A{i}", f"B{i}", idEvent=str(i), intRound="17", strSeason="2026-2027") for i in range(3)]
        rest = [event("Lens", "Lille", idEvent="9"), event("Nice", "Brest", idEvent="10", at=NOW + 80 * H)]
        def get(url, tries):
            if "eventsround.php?id=4334&r=17&s=2026-2027" in url:
                return json.dumps({"events": day + rest}).encode()
            return json.dumps({"events": day if "l=4334" in url and "2026-12-25" in url else None}).encode()
        events, _ = sports.load_events(SPORT, NOW, get=get, sleep=lambda s: None)
        self.assertEqual(4, len(events))  # ni doublon, ni match d'un autre jour

    def test_paris_saint_germain_is_psg_and_not_paris_fc(self):
        m = self.matcher(event("Paris Saint-Germain", "Lyon"))
        self.assertIsNotNone(self.find(m, "PSG / OL"))
        self.assertNotIn(" psg ", self.matcher(event("Paris FC", "Lyon")).events[0].home)

    def test_service_down_stops_quickly(self):
        calls = []
        def get(url, tries):
            calls.append(url)
            raise OSError("panne")
        with contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(([], 4), sports.load_events(SPORT, NOW, get=get, sleep=lambda s: None))
        self.assertEqual(4, len(calls))


class Output(unittest.TestCase):
    FIELDS = ["channel_id", "channel_name", "title", "subtitle", "poster", "home_badge", "away_badge", "start", "stop"]

    def run_build(self, d, sources, **config):
        base = build.load(build.HERE / "sources.json")
        base.update(sources=sources, min_channels=1, channel_categories_url=None, **config)
        path = Path(d) / "sources.json"
        path.write_text(json.dumps(base), encoding="utf-8")
        with contextlib.redirect_stderr(io.StringIO()) as err:
            code = build.main(["--sources", str(path), "--out", f"{d}/dist", "--now", str(NOW), "--no-sport"])
        return code, err.getvalue()

    def file_source(self, d, name, data, priority=1):
        p = Path(d) / name
        p.write_bytes(data)
        return {"id": name.split(".")[0], "name": name, "priority": priority, "urls": [p.as_uri()]}

    def test_whole_run(self):
        long = "Un résumé assez long pour peser. " * 40
        many = [prog("TF1.fr", NOW + (i - 40) * 1800, NOW + (i - 39) * 1800, f"Émission {i}", f"<desc>{long}</desc><category>Jeu</category>") for i in range(180)]
        with tempfile.TemporaryDirectory() as d:
            ok = self.file_source(d, "bon.xml.gz", gzip.compress(guide([("TF1.fr", "TF1"), ("beIN.1.fr", "beIN Sports 1")], many + [
                prog("beIN.1.fr", NOW, NOW + 2 * H, "PSG / OM", "<category>Football</category>"),
                prog("beIN.1.fr", NOW + 25 * H, NOW + 27 * H, "Trop tard", "<category>Football</category>")])))
            cut = self.file_source(d, "coupe.xml", guide([("TF1.fr", "TF1")], many)[:-30], 2)
            code, _ = self.run_build(d, [ok, cut, {"id": "absent", "name": "absent", "priority": 3, "urls": [Path(d, "rien").as_uri()]}])
            self.assertEqual(0, code)
            dist = Path(d) / "dist"
            index = json.loads((dist / "index.json").read_text(encoding="utf-8"))
            self.assertEqual(["bein1.fr", "tf1.fr"], sorted(c["id"] for c in index["channels"]))
            self.assertEqual([True, False, False], [s["ok"] for s in index["stats"]["sources"]])
            self.assertEqual(NOW, index["generated"])
            tf1 = (dist / "channels" / "tf1.fr.json")
            self.assertTrue(15 * 1024 <= tf1.stat().st_size <= 30 * 1024, tf1.stat().st_size)
            grid = json.loads(tf1.read_text(encoding="utf-8"))
            self.assertEqual(180, len(grid["programmes"]))
            self.assertEqual(set(f"{t}.json" for t in THEME_FILES), {p.name for p in (dist / "featured").iterdir()})
            feed = json.loads((dist / "featured" / "sport.json").read_text(encoding="utf-8"))
            self.assertEqual(["PSG / OM"], [i["title"] for i in feed["items"]])
            self.assertEqual(self.FIELDS, list(feed["items"][0]))
            self.assertTrue((dist / ".nojekyll").exists() and (dist / "_headers").exists())

    def test_too_few_channels_keeps_the_previous_site(self):
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / "dist").mkdir()
            (Path(d) / "dist" / "ancien").write_text("x")
            code, err = self.run_build(d, [{"id": "absent", "name": "absent", "priority": 1, "urls": [Path(d, "rien").as_uri()]}])
            self.assertEqual(1, code)
            self.assertIn("Rien n'est publié", err)
            self.assertTrue((Path(d) / "dist" / "ancien").exists())

    def test_cards(self):
        def ch(i, *ps):
            return type("C", (), dict(id=i, name=i.upper(), icon=None, source="s", programmes=list(ps)))()
        film = lambda at, image=None: Programme(at, at + H, "Le Film", image=image, theme="films")
        a, b = ch("a", film(NOW + H)), ch("b", film(NOW + 2 * H, "https://img.test/f.jpg"), Programme(NOW - H, NOW + H, "En cours", theme="films"))
        cards = featured([a, b], "films", NOW, 24, 300)
        self.assertEqual([("En cours", "b"), ("Le Film", "b")], [(c["title"], c["channel_id"]) for c in cards])
        # Autre langue annoncée par le guide : dans la grille, jamais en avant
        b.programmes[1].language = "de"
        self.assertEqual(["Le Film"], [c["title"] for c in featured([a, b], "films", NOW, 24, 300, ["fr"])])
        # Sport : toutes les chaînes ; affiche du match avant l'image générale du guide
        s = lambda: Programme(NOW, NOW + H, "PSG / OM", image="https://img.test/ballon.jpg", banner="https://img.test/match.jpg", theme="sport")
        cards = featured([ch("a", s()), ch("b", s())], "sport", NOW, 24, 300)
        self.assertEqual(["https://img.test/match.jpg"] * 2, [c["poster"] for c in cards])

    def test_channel_file_keeps_every_programme(self):
        ps = [Programme(NOW + i * 60, NOW + (i + 1) * 60, "Titre " * 20, description="x " * 700) for i in range(500)]
        c = type("C", (), dict(id="a", name="A", icon=None, source="s", programmes=ps))()
        self.assertEqual(500, len(json.loads(channel_json(c, NOW, 1000))["programmes"]))
        # Dessins animés : l'image et la catégorie cèdent avant le titre
        ps = [Programme(NOW + i * 60, NOW + (i + 1) * 60, "Épisode", image="https://img.test/" + "x" * 90, categories=("Dessin animé",)) for i in range(400)]
        c.programmes = ps
        data = channel_json(c, NOW, 30 * 1024)
        self.assertLessEqual(len(data), 30 * 1024)
        self.assertEqual({"start", "stop", "title"}, set(json.loads(data)["programmes"][0]))


if __name__ == "__main__":
    unittest.main()
