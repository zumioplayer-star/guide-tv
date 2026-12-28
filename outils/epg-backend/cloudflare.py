#!/usr/bin/env python3
"""Publie dist/ chez Cloudflare (réglages : wrangler.jsonc), puis vérifie l'adresse. Bibliothèque standard, et Node.js pour wrangler.

CLOUDFLARE_API_TOKEN : jeton « Edit Cloudflare Workers ». CLOUDFLARE_ACCOUNT_ID : seulement si le jeton ouvre plusieurs comptes."""
import json
import os
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
WRANGLER = "wrangler@4.177.0"
API = os.environ.get("CLOUDFLARE_API_BASE_URL") or "https://api.cloudflare.com/client/v4"


def account(token: str) -> str:
    """Compte du jeton. wrangler ne le trouve pas seul avec un jeton de compte (« /memberships » refusé)."""
    request = urllib.request.Request(f"{API}/accounts", headers={"Authorization": f"Bearer {token}", "User-Agent": "guide-tv"})
    try:
        with urllib.request.urlopen(request, timeout=30) as r:
            found = json.load(r)["result"]
    except urllib.error.HTTPError as e:
        raise SystemExit(f"ERREUR : jeton refusé par Cloudflare (code {e.code}). Refaites-le et remplacez le secret CLOUDFLARE_API_TOKEN.") from None
    if len(found) != 1:
        raise SystemExit(f"ERREUR : le jeton ouvre {len(found)} comptes. Ajoutez le secret CLOUDFLARE_ACCOUNT_ID.")
    return found[0]["id"]


def publish() -> str:
    """Envoie dist/ et rend l'adresse publique."""
    env = {**os.environ, "WRANGLER_SEND_METRICS": "false", "WRANGLER_HIDE_BANNER": "true"}
    env["CLOUDFLARE_ACCOUNT_ID"] = env.get("CLOUDFLARE_ACCOUNT_ID") or account(env.get("CLOUDFLARE_API_TOKEN", ""))
    if env.get("GITHUB_ACTIONS"):
        print(f"::add-mask::{env['CLOUDFLARE_ACCOUNT_ID']}", flush=True)  # les journaux d'un dépôt public sont publics
    with tempfile.TemporaryDirectory() as d:
        output = Path(d, "wrangler.ndjson")
        env["WRANGLER_OUTPUT_FILE_PATH"] = str(output)
        if subprocess.run(["npx", "--yes", WRANGLER, "deploy"], cwd=HERE, env=env).returncode:
            raise SystemExit("ERREUR : envoi refusé par Cloudflare (voir plus haut).")
        return address(output.read_text(encoding="utf-8"))


def address(output: str) -> str:
    """Adresse publique annoncée par wrangler (une ligne JSON par étape)."""
    for line in output.splitlines():
        entry = json.loads(line) if line.strip() else {}
        if entry.get("type") == "deploy":
            for target in entry.get("targets") or []:
                if "workers.dev" in target:
                    return (target if target.startswith("https://") else "https://" + target).rstrip("/")
    raise ValueError("adresse absente de la sortie de wrangler")


def ask(url: str) -> tuple:
    """Code, en-têtes et contenu ; code 0 sans réponse."""
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "guide-tv"}), timeout=20) as r:
            return r.status, r.headers, r.read()
    except urllib.error.HTTPError as e:
        return e.code, e.headers, b""
    except OSError:
        return 0, {}, b""


def problem(base: str, dist: Path) -> str | None:
    """Ce qui ne va pas, ou None."""
    channel = json.loads((dist / "index.json").read_bytes())["channels"][0]["id"]
    for path in ("index.json", f"channels/{channel}.json", f"images/{channel}.json", "featured/sport.json"):
        code, headers, body = ask(f"{base}/{path}")
        if code != 200:
            return f"{path} : code {code}"
        if body != (dist / path).read_bytes():
            return f"{path} : ce n'est pas encore la version envoyée"
        if headers.get("Access-Control-Allow-Origin") != "*":
            return f"{path} : lecture refusée aux téléviseurs Samsung et LG (en-tête absent)"
    code, _, _ = ask(f"{base}/channels/chaine-absente.json")
    return None if code == 404 else f"fichier absent : code {code} au lieu de 404"


def main(tries: int = 30, pause: float = 10) -> int:
    base = publish()
    error = None
    for i in range(tries):  # une adresse neuve met parfois quelques minutes à répondre
        if i:
            time.sleep(pause)
        error = problem(base, HERE / "dist")
        if error is None:
            print(f"Guide en ligne : {base}")
            return 0
    print(f"ERREUR : {base} : {error}")
    return 1


if __name__ == "__main__":
    sys.exit(main())
