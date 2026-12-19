"""
Script automático para extraer episodios de Running Man desde un perfil de OK.RU
y guardarlos en un archivo JSON (episodes_auto.json) para GitHub Actions.
"""

import json
import os
import re
from urllib.request import Request, urlopen

PROFILE_URL = "https://ok.ru/profile/591857113543/video"
OUTPUT_FILE = "episodes_auto.json"

# Expresión regular para detectar "RM E830", "Running Man 819", etc.
EP_REGEX = re.compile(r"\b(?:rm|running\s*man)\s*e?(\d{3,4})\b", re.IGNORECASE)
LINK_ATTR_REGEX = re.compile(r'href="[^"]*?/video/(\d+)[^"]*"[^>]*title="([^"]+)"', re.IGNORECASE)
LINK_TEXT_REGEX = re.compile(r'<a[^>]*href="[^"]*?/video/(\d+)[^"]*"[^>]*>(.*?)</a>', re.IGNORECASE | re.DOTALL)
JSON_VIDEO_REGEX = re.compile(r'"(?:id|movieId|videoId)"\s*:\s*"?(\d{10,16})"?[^{}]{0,250}"(?:title|name)"\s*:\s*"([^"]+)"', re.IGNORECASE)
JSON_VIDEO_REV_REGEX = re.compile(r'"(?:title|name)"\s*:\s*"([^"]+)"[^{}]{0,250}"(?:id|movieId|videoId)"\s*:\s*"?(\d{10,16})"?', re.IGNORECASE)
HTML_TAG_REGEX = re.compile(r"<[^>]+>")


def fetch_profile_html(url: str) -> str:
    """Descarga el HTML del perfil de OK.RU simulando un navegador normal."""
    req = Request(
        url,
        headers={
            "User-Agent": (
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) "
                "Chrome/124.0.0.0 Safari/537.36"
            ),
            "Accept-Language": "es-ES,es;q=0.9,en;q=0.8",
        },
    )
    with urlopen(req, timeout=20) as resp:
        return resp.read().decode("utf-8", errors="ignore")


def load_existing(path: str) -> dict:
    """Carga episodios ya guardados para no perderlos."""
    if not os.path.exists(path):
        return {}
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
            return {int(item["ep"]): item for item in data if "ep" in item and "id" in item}
    except Exception:
        return {}


def main():
    existing = load_existing(OUTPUT_FILE)
    try:
        html = fetch_profile_html(PROFILE_URL)
    except Exception as exc:
        print(f"No se pudo leer OK.RU: {exc}")
        return

    print(f"HTML descargado: {len(html)} caracteres.")
    all_video_ids = re.findall(r"/video/(\d+)", html)
    print(f"Enlaces /video/ detectados en el HTML crudo: {len(all_video_ids)}")

    candidates = []
    for video_id, title in LINK_ATTR_REGEX.findall(html):
        candidates.append((video_id, title))
    for video_id, inner_html in LINK_TEXT_REGEX.findall(html):
        clean_text = HTML_TAG_REGEX.sub(" ", inner_html)
        clean_text = re.sub(r"\s+", " ", clean_text).strip()
        if clean_text:
            candidates.append((video_id, clean_text))
    for video_id, title in JSON_VIDEO_REGEX.findall(html):
        candidates.append((video_id, title))
    for title, video_id in JSON_VIDEO_REV_REGEX.findall(html):
        candidates.append((video_id, title))

    found = 0
    for video_id, title in candidates:
        match = EP_REGEX.search(title)
        if not match:
            continue
        ep_num = int(match.group(1))
        if ep_num not in existing:
            existing[ep_num] = {
                "ep": ep_num,
                "id": video_id,
                "titleEs": f"Episodio {ep_num}",
                "guests": "Por completar",
            }
            found += 1

    ordered = [existing[k] for k in sorted(existing.keys())]
    with open(OUTPUT_FILE, "w", encoding="utf-8") as f:
        json.dump(ordered, f, ensure_ascii=False, indent=2)

    print(f"Listo: {found} episodios nuevos agregados. Total en {OUTPUT_FILE}: {len(ordered)}.")


if __name__ == "__main__":
    main()
