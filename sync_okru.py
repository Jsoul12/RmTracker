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
MAX_VIDEOS_TO_OPEN = 300
MIN_EPISODE = 819  # Salta episodios <= 818 que ya tienes en index.html
# API pública de Wikipedia (sin API key) para autocompletar título, invitados y fecha
WIKI_API_URL = "https://en.wikipedia.org/w/api.php"
WIKI_PAGES = [
    "List of Running Man episodes (2025)",
    "List of Running Man episodes (2026)",
]

# Expresión regular más flexible para detectar "RM E830", "RM822", "RM-822", "Running Man 819", etc.
EP_REGEX = re.compile(r"\b(?:rm|running\s*man)[\s_-]*e?(\d{3,4})\b", re.IGNORECASE)
VIDEO_ID_REGEX = re.compile(r"/video/(\d+)")


def clean_wiki_text(text: str) -> str:
    """Limpia etiquetas HTML/referencias de Wikipedia."""
    text = re.sub(r"\[[^\]]*\]", "", text)
    text = re.sub(r"<[^>]+>", " ", text)
    text = re.sub(r"\s+", " ", text)
    return text.strip()


def fetch_wikipedia_metadata() -> dict:
    """Obtiene {ep_num: {title, guests, date}} desde la API pública de Wikipedia."""
    import urllib.parse
    import urllib.request
    from html import unescape

    meta = {}
    for page_title in WIKI_PAGES:
        params = urllib.parse.urlencode({
            "action": "parse",
            "page": page_title,
            "prop": "text",
            "format": "json",
        })
        url = f"{WIKI_API_URL}?{params}"
        req = urllib.request.Request(url, headers={"User-Agent": "RmTrackerBot/1.0"})
        try:
            with urllib.request.urlopen(req, timeout=20) as resp:
                data = json.loads(resp.read().decode("utf-8"))
            html = data.get("parse", {}).get("text", {}).get("*", "")
            if not html:
                continue

            # Buscar filas de tabla que empiecen por número de episodio (700–999)
            rows = re.findall(r"<tr[^>]*>(.*?)</tr>", html, flags=re.S | re.I)
            for row in rows:
                cells = re.findall(r"<t[dh][^>]*>(.*?)</t[dh]>", row, flags=re.S | re.I)
                if len(cells) < 3:
                    continue
                first = clean_wiki_text(unescape(cells[0]))
                ep_match = re.match(r"^(\d{3,4})\b", first)
                if not ep_match:
                    continue
                ep_num = int(ep_match.group(1))
                if ep_num < 715:
                    continue

                # Detectar fecha en las primeras columnas
                date_val = ""
                for c in cells[1:4]:
                    c_text = clean_wiki_text(unescape(c))
                    iso_match = re.search(r"(20\d{2}-\d{2}-\d{2})", c_text)
                    if iso_match:
                        date_val = iso_match.group(1)
                        break

                title_val = clean_wiki_text(unescape(cells[2])) if len(cells) > 2 else ""
                guests_val = clean_wiki_text(unescape(cells[3])) if len(cells) > 3 else ""
                if not guests_val or guests_val.lower() in ("none", "n/a", "—", "-"):
                    guests_val = "Sin invitados"

                if ep_num not in meta:
                    meta[ep_num] = {
                        "titleEs": title_val or f"Episodio {ep_num}",
                        "guests": guests_val,
                        "date": date_val,
                    }
        except Exception as exc:
            print(f"No se pudo consultar Wikipedia ({page_title}): {exc}")

    print(f"Metadatos cargados desde Wikipedia: {len(meta)} episodios.")
    return meta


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
        context = browser.new_context(
            user_agent=(
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) "
                "Chrome/124.0.0.0 Safari/537.36"
            ),
            locale="es-ES",
        )

        # Si hay cookies guardadas en GitHub Secrets (OKRU_COOKIES_JSON), las cargamos
        cookies_raw = os.environ.get("OKRU_COOKIES_JSON", "").strip()
        if cookies_raw:
            try:
                cookies = json.loads(cookies_raw)
                if isinstance(cookies, list):
                    valid_same_site = {"strict": "Strict", "lax": "Lax", "none": "None", "no_restriction": "None"}
                    cleaned = []
                    for c in cookies:
                        if not isinstance(c, dict) or "name" not in c or "value" not in c:
                            continue
                        item = {
                            "name": str(c["name"]),
                            "value": str(c["value"]),
                            "domain": c.get("domain", ".ok.ru"),
                            "path": c.get("path", "/"),
                        }
                        if "secure" in c:
                            item["secure"] = bool(c["secure"])
                        if "httpOnly" in c:
                            item["httpOnly"] = bool(c["httpOnly"])
                        raw_ss = str(c.get("sameSite", "")).lower()
                        if raw_ss in valid_same_site:
                            item["sameSite"] = valid_same_site[raw_ss]
                        cleaned.append(item)
                    context.add_cookies(cleaned)
                    print(f"Cookies cargadas: {len(cleaned)}")
            except Exception as exc:
                print(f"No se pudieron cargar cookies: {exc}")

        page = context.new_page()
        page.goto(PROFILE_URL, wait_until="domcontentloaded", timeout=45000)
        page.wait_for_timeout(4000)

        # Hacer scroll hacia abajo para que carguen más videos del perfil
        for _ in range(18):
            page.evaluate("window.scrollTo(0, document.body.scrollHeight)")
            page.wait_for_timeout(2000)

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
        existing_ids = {str(item.get("id")) for item in existing.values()}
        seen_ids = set()
        opened_count = 0
        for item in links:
            href = item.get("href", "")
            text = item.get("text", "")
            id_match = VIDEO_ID_REGEX.search(href)
            if not id_match:
                continue
            vid = id_match.group(1)
            if vid in seen_ids or vid in existing_ids:
                continue
            seen_ids.add(vid)

            # Si el texto de la tarjeta no trae "RM / Running Man", abrir el video para leer su título real
            if not EP_REGEX.search(text):
                if opened_count >= MAX_VIDEOS_TO_OPEN:
                    continue
                opened_count += 1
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
        if ep_num < MIN_EPISODE:
            continue
        if ep_num in existing:
            print(f"  [Ep {ep_num}] ya existe en {OUTPUT_FILE}, se omite.")
            continue
        existing[ep_num] = {
            "ep": ep_num,
            "id": video_id,
            "titleEs": f"Episodio {ep_num}",
            "guests": "Por completar",
        }
        found += 1

    # Autocompletar título, invitados y fecha desde la API de Wikipedia
    wiki_meta = fetch_wikipedia_metadata()
    enriched = 0
    for ep_num, item in existing.items():
        w = wiki_meta.get(ep_num)
        if not w:
            continue
        changed = False
        if (not item.get("titleEs") or item.get("titleEs") == f"Episodio {ep_num}") and w.get("titleEs"):
            item["titleEs"] = w["titleEs"]
            changed = True
        if (not item.get("guests") or item.get("guests") == "Por completar") and w.get("guests"):
            item["guests"] = w["guests"]
            changed = True
        if not item.get("date") and w.get("date"):
            item["date"] = w["date"]
            changed = True
        if changed:
            enriched += 1

    ordered = [existing[k] for k in sorted(existing.keys())]
    with open(OUTPUT_FILE, "w", encoding="utf-8") as f:
        json.dump(ordered, f, ensure_ascii=False, indent=2)

    print(f"Listo: {found} episodios nuevos, {enriched} autocompletados con Wikipedia. Total en {OUTPUT_FILE}: {len(ordered)}.")


if __name__ == "__main__":
    main()
