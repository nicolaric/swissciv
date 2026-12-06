"""Headless smoke test: load the app, collect console errors, take screenshots of main views."""
import sys, asyncio
from playwright.async_api import async_playwright
URL = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8765/"
OUT = sys.argv[2] if len(sys.argv) > 2 else "/tmp/claude-1000/s/300228654145/scratchpad"
STEPS = sys.argv[3].split(",") if len(sys.argv) > 3 else ["map"]
async def main():
    async with async_playwright() as p:
        b = await p.chromium.launch(executable_path="/usr/bin/chromium", args=["--no-sandbox"])
        pg = await b.new_page(viewport={"width": 1500, "height": 900})
        errs = []
        pg.on("console", lambda m: errs.append(f"{m.type}: {m.text}") if m.type in ("error", "warning") else None)
        pg.on("pageerror", lambda e: errs.append(f"pageerror: {e}"))
        await pg.goto(URL); await pg.wait_for_timeout(2500)
        for s in STEPS:
            if s == "map": pass
            elif s.startswith("lens:"): await pg.evaluate(f"setLens('{s[5:]}')")
            elif s.startswith("zoom:"):
                E, N, sc = s[5:].split("/"); await pg.evaluate(f"S.cam.E={E};S.cam.N={N};S.cam.scale={sc};draw()")
            elif s.startswith("city:"): await pg.evaluate(f"openCity({s[5:]})")
            elif s == "adv": await pg.evaluate("openAdvisors()")
            elif s.startswith("adv:"): await pg.evaluate(f"openAdvisors('{s[4:]}')")
            elif s == "exp": await pg.evaluate("openExplorer()")
            elif s == "civs": await pg.evaluate("openCivs()")
            elif s == "help": await pg.evaluate("openHelp()")
            elif s.startswith("hour:"): await pg.evaluate(f"A.hour={s[5:]}")
            elif s.startswith("wait:"): await pg.wait_for_timeout(int(s[5:]))
            elif s == "fps": print("fps", await pg.evaluate("new Promise(r=>{let n=0;const t0=performance.now();const f=()=>{n++; if(performance.now()-t0<2000) requestAnimationFrame(f); else r(n/2)}; requestAnimationFrame(f)})"))
            elif s == "tour": await pg.evaluate("startTour()")
            elif s == "next": await pg.click("#tour-next"); await pg.wait_for_timeout(900)
            elif s == "close": await pg.evaluate("document.querySelector('#modal').classList.add('hidden')")
            elif s.startswith("click:"):
                x, y = s[6:].split("/"); await pg.mouse.click(int(x), int(y))
            elif s.startswith("shot:"):
                await pg.wait_for_timeout(500); await pg.screenshot(path=f"{OUT}/{s[5:]}.png")
            elif s.startswith("full:"):
                await pg.wait_for_timeout(500); await pg.locator('#modal-box').screenshot(path=f"{OUT}/{s[5:]}.png")
        print("\n".join(errs) or "no console errors")
        await b.close()
asyncio.run(main())
