"""Record a short trailer of the living map: headless Chromium screenshots -> ffmpeg mp4.

uv run python -I tools/trailer.py http://127.0.0.1:8765/ <frames_dir> <out.mp4>
"""
import asyncio
import subprocess
import sys
from pathlib import Path

from playwright.async_api import async_playwright

URL, FRAMES, OUT = sys.argv[1], Path(sys.argv[2]), sys.argv[3]
FPS = 15
FRAMES.mkdir(parents=True, exist_ok=True)
for f in FRAMES.glob("f*.png"):
    f.unlink()


async def main():
    n = 0
    async with async_playwright() as p:
        b = await p.chromium.launch(executable_path="/usr/bin/chromium", args=["--no-sandbox"])
        pg = await b.new_page(viewport={"width": 1280, "height": 720})
        await pg.goto(URL)
        await pg.wait_for_timeout(2500)
        await pg.evaluate("document.querySelector('#lenses').style.display='none';document.querySelector('#legend').style.display='none';document.querySelector('#toggles').style.display='none';document.querySelector('#search-wrap').style.display='none'")

        async def cap(seconds):
            nonlocal n
            for _ in range(int(seconds * FPS)):
                await pg.screenshot(path=str(FRAMES / f"f{n:05d}.png"))
                n += 1
                await pg.wait_for_timeout(1000 // FPS)

        async def caption(title, text):
            await pg.evaluate("""([t, x]) => { let c = document.getElementById('cap'); if (!c) { c = document.createElement('div'); c.id = 'cap';
              c.style.cssText = 'position:absolute;left:50%;transform:translateX(-50%);bottom:40px;z-index:40;background:rgba(10,14,18,.88);border:1px solid #d9b55b;border-radius:8px;padding:10px 18px;max-width:780px;text-align:center;font:15px Georgia,serif;color:#e8e2d0';
              document.body.appendChild(c); } c.innerHTML = `<div style="font:22px Cinzel,Georgia,serif;color:#f2d98d">${t}</div><div>${x}</div>`; }""", [title, text])

        # 1. overview, day to night time-lapse
        await pg.evaluate("A.hour = 15; A.speed = 12")
        await caption("SwissCiv", "Die Schweiz als Civilization-Karte, gebaut aus 58 öffentlichen Datensätzen")
        await cap(5)
        await caption("Eine lebendige Karte", "Züge, Trams, Schiffe, Gondeln und Flugzeuge fahren auf den realen Netzen. Dann bricht die Nacht herein.")
        await cap(6)
        await pg.evaluate("A.speed = 1; A.hour = 21.5")
        await caption("9 Millionen Bürger", "Jedes Licht ist ein Feld der Hektar-Bevölkerungsstatistik 2025")
        await cap(4)
        # 2. fly to Zürich by day
        await pg.evaluate("A.hour = 9.5; flyTo(2683000, 1247500, 0.014)")
        await caption("Zürich", "545’295 Arbeitsplätze. Jeder zehnte bei einer Bank – ein legendäres Handelszentrum")
        await cap(5)
        # 3. Basel pharma lens
        await pg.evaluate("setLens('pharma'); flyTo(2611500, 1267500, 0.012)")
        await caption("Basel", "Pharma-Campus: 17’018 Arbeitsplätze, 9-mal der Schweizer Anteil")
        await cap(4)
        # 4. Watch valley
        await pg.evaluate("setLens('watches'); flyTo(2560000, 1218000, 0.009)")
        await caption("Das Uhrental", "In La Chaux-de-Fonds stellt jeder vierte Arbeitsplatz Uhren und Präzisionsinstrumente her")
        await cap(4)
        # 5. Alps
        await pg.evaluate("setLens('terrain'); A.hour = 11; flyTo(2632000, 1150000, 0.016)")
        await caption("Die Alpen", "Gletscher aus dem GLAMOS-Inventar, 650 Seilbahnen, das Welterbe Jungfrau-Aletsch")
        await cap(5)
        await pg.evaluate("flyTo(2617000, 1093000, 0.016)")
        await caption("Naturwunder", "Matterhorn, Dufourspitze und die Viertausender des Wallis")
        await cap(4)
        # 6. City View
        await pg.evaluate("openCity(2701)")
        await caption("Stadtansicht", "Bezirke, Bürger und Gebäude für alle 2’110 Gemeinden")
        await cap(3)
        await pg.evaluate("document.querySelector('#modal-box').scrollTop = 600")
        await cap(2)
        await pg.evaluate("document.querySelector('#modal').classList.add('hidden'); setLens('vote_' + (S.meta.votes.find(v => /immigration|einwanderung/i.test(v.title))?.key.slice(5) || '')); flyTo(2660000, 1185000, Math.min(S.W/370000, S.H/235000)*0.95)")
        await caption("Der Röstigraben", "Masseneinwanderungsinitiative 2014: Ja-Anteil nach Gemeinde")
        await cap(4)
        await pg.evaluate("setLens('terrain'); A.hour = 18.8; A.speed = 4")
        await caption("SwissCiv", "60 Ansichten · 12 Berater · Explorer · jede Zahl aus einer amtlichen Quelle")
        await cap(5)
        await b.close()
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-framerate", str(FPS), "-i", str(FRAMES / "f%05d.png"),
                    "-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "24", OUT], check=True)
    print("frames", n, "->", OUT)

asyncio.run(main())
