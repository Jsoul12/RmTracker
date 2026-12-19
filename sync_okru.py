"""
Script automático con Playwright para extraer episodios de Running Man desde un perfil de OK.RU
y guardarlos en un archivo JSON (episodes_auto.json) para GitHub Actions.
"""

import json
import os
import re
from playwright.sync_api import sync_playwright

PROFILE_URL = "https://ok.ru/profile/591857113543/video"
OUTPUT_FILE = "episodes_auto.json"

# Expresión regular para detectar "RM E830", "Running Man 819", etc.
EP_REGEX = re.compile(r"\b(?:rm|running\s*man)\s*e?(\d{3,4})\b", re.IGNORECASE)
VIDEO_ID_REGEX = re.compile(r"/video/(\d+)")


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
    candidates = []

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        page = browser.new_page(
            user_agent=(
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) "
                "Chrome/124.0.0.0 Safari/537.36"
            ),
            locale="es-ES",
        )
        page.goto(PROFILE_URL, wait_until="domcontentloaded", timeout=45000)
        page.wait_for_timeout(4000)

        # Hacer scroll hacia abajo para que carguen más videos del perfil
        for _ in range(5):
            page.evaluate("window.scrollTo(0, document.body.scrollHeight)")
            page.wait_for_timeout(2000)

        links = page.eval_on_selector_all(
            'a[href*="/video/"]',
            """els => els.map(a => {
                const parentText = (a.parentElement && a.parentElement.innerText) || '';
                const text = (a.innerText || a.title || a.getAttribute('aria-label') || parentText || '').replace(/\\s+/g, ' ').trim();
                return {
                    href: a.getAttribute('href') || '',
                    text: text
                };
            })"""
        )
        page_title = page.title()
        browser.close()

    print(f"Título de la página: {page_title}")
    print(f"Enlaces /video/ cargados con Playwright: {len(links)}")
    for i, item in enumerate(links[:15]):
        print(f"  [{i+1}] {item.get('href')} | texto: {item.get('text')!r}")

    for item in links:
        href = item.get("href", "")
        text = item.get("text", "")
        id_match = VIDEO_ID_REGEX.search(href)
        if not id_match or not text:
            continue
        candidates.append((id_match.group(1), text))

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
