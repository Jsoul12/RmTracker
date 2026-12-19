"""
Script automático con Playwright para extraer episodios de Running Man desde un perfil de OK.RU
y guardarlos en un archivo JSON (episodes_auto.json) para GitHub Actions.
"""

import json
import os
import re
from playwright.sync_api import sync_playwright

PROFILE_URL = "https://ok.ru/profile/591857113543/video"
SEARCH_URL = "https://ok.ru/video/search?q=RM%20E8"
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

        # También buscar en el buscador de OK.RU los episodios recientes "RM E8xx"
        page.goto(SEARCH_URL, wait_until="domcontentloaded", timeout=45000)
        page.wait_for_timeout(4000)
        for _ in range(3):
            page.evaluate("window.scrollTo(0, document.body.scrollHeight)")
            page.wait_for_timeout(1500)

        links = page.eval_on_selector_all(
            'a[href*="/video/"]',
            """els => els.map(a => {
                // Buscar el texto en el contenedor de la tarjeta (subiendo hasta 4 niveles)
                let cardText = '';
                let node = a;
                for (let i = 0; i < 4 && node; i++) {
                    const t = (node.innerText || '').replace(/\\s+/g, ' ').trim();
                    if (t && t.length > cardText.length && t.length < 300) {
                        cardText = t;
                    }
                    node = node.parentElement;
                }
                const text = (a.title || a.getAttribute('aria-label') || cardText || a.innerText || '').replace(/\\s+/g, ' ').trim();
                return {
                    href: a.getAttribute('href') || '',
                    text: text
                };
            })"""
        )
        page_title = page.title()

        print(f"Título de la página: {page_title}")
        print(f"Enlaces /video/ cargados con Playwright: {len(links)}")
        seen_ids = set()
        for item in links:
            href = item.get("href", "")
            text = item.get("text", "")
            id_match = VIDEO_ID_REGEX.search(href)
            if not id_match:
                continue
            vid = id_match.group(1)
            if vid in seen_ids:
                continue
            seen_ids.add(vid)

            # Si el texto de la tarjeta no trae "RM / Running Man", abrir el video para leer su título real
            if not EP_REGEX.search(text):
                try:
                    page.goto(f"https://ok.ru/video/{vid}", wait_until="domcontentloaded", timeout=25000)
                    page.wait_for_timeout(2000)
                    real_title = page.evaluate(
                        """() => {
                            const h1 = document.querySelector('h1.vp-layer-info_h, h1');
                            return h1 ? h1.innerText.trim() : document.title;
                        }"""
                    )
                    print(f"  [video {vid}] título real leído: {real_title!r}")
                    text = real_title
                except Exception as exc:
                    print(f"  [video {vid}] no se pudo abrir: {exc}")
            else:
                print(f"  [video {vid}] texto en tarjeta: {text!r}")

            candidates.append((vid, text))

        browser.close()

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
   
