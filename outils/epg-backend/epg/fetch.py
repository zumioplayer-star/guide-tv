"""Téléchargements : fichier temporaire, nouvelles tentatives, décompression reconnue par le contenu."""
import gzip
import lzma
import os
import shutil
import sys
import tempfile
import time
import urllib.error
import urllib.request
import zipfile

USER_AGENT = "Mozilla/5.0 (compatible; epg-backend/1.0)"
MAX_BYTES = 400 * 1024 * 1024


def log(message: str) -> None:
    print(message, file=sys.stderr, flush=True)


def _request(url: str, timeout: int):
    return urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": USER_AGENT}), timeout=timeout)


def download(url: str, tries: int = 3, timeout: int = 60, wait: float = 5) -> str:
    """Télécharge dans un fichier temporaire et renvoie son chemin (à effacer par l'appelant)."""
    last = None
    for attempt in range(tries):
        fd, path = tempfile.mkstemp(prefix="epg-")
        try:
            with os.fdopen(fd, "wb") as out, _request(url, timeout) as r:
                size = r.headers.get("Content-Length")
                total = 0
                while chunk := r.read(1 << 20):
                    total += len(chunk)
                    if total > MAX_BYTES:
                        raise ValueError("fichier trop gros")
                    out.write(chunk)
                if size and total != int(size):
                    raise OSError(f"téléchargement coupé ({total} sur {size} octets)")
            return path
        except Exception as e:  # réseau, HTTP, taille : même traitement
            os.unlink(path)
            last = e
            missing = isinstance(getattr(e, "reason", None), FileNotFoundError)  # adresse file:// (essais)
            if missing or isinstance(e, ValueError) or (isinstance(e, urllib.error.HTTPError) and e.code in (401, 403, 404, 410)):
                break
            if attempt + 1 < tries:
                # 429 : trop de demandes, le service veut une vraie pause
                time.sleep(60 if getattr(e, "code", 0) == 429 else wait * (attempt + 1))
    raise OSError(f"{url} : {last}") from last


def fetch_bytes(url: str, tries: int = 3, timeout: int = 30, wait: float = 5) -> bytes:
    path = download(url, tries, timeout, wait)
    try:
        with open(path, "rb") as f:
            return f.read()
    finally:
        os.unlink(path)


def open_guide(path: str):
    """Ouvre un guide compressé ou non (gzip, xz, zip, XML), d'après ses premiers octets."""
    with open(path, "rb") as f:
        head = f.read(6)
    if head[:2] == b"\x1f\x8b":
        return gzip.open(path, "rb")
    if head == b"\xfd7zXZ\x00":
        return lzma.open(path, "rb")
    if head[:4] == b"PK\x03\x04":
        tmp = tempfile.TemporaryFile()
        with zipfile.ZipFile(path) as z:
            name = max(z.infolist(), key=lambda i: i.file_size).filename
            with z.open(name) as src:
                shutil.copyfileobj(src, tmp)
        tmp.seek(0)
        return tmp
    return open(path, "rb")
