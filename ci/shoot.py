import os, traceback
from playwright.sync_api import sync_playwright
os.makedirs("shots", exist_ok=True)
with sync_playwright() as p:
    b = p.chromium.launch(); pg = b.new_page(viewport={"width": 390, "height": 844}, device_scale_factor=2)
    try:
        pg.goto("http://localhost:8501"); pg.wait_for_timeout(15000); pg.screenshot(path="shots/1_home.png")
        for i, name in enumerate(["Crypto", "Signals", "Positions", "History", "Lab"], 2):
            pg.get_by_role("radio", name=name).click(); pg.wait_for_timeout(12000 if name == "Crypto" else 5000)
            pg.screenshot(path=f"shots/{i}_{name.lower()}.png", full_page=True)
            t = pg.inner_text("body")
            if "Traceback" in t or "Error" in t: print(f"[{name}] page mentions an error")
    except Exception:
        traceback.print_exc(); pg.screenshot(path="shots/fail.png", full_page=True)
    b.close()
print("done")
