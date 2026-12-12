"""Browser smoke test using software WebGL and local pinned Three.js.
No paid requests or real personal data are used."""
import io
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from datetime import datetime,timedelta
import httpx
from PIL import Image
from playwright.sync_api import sync_playwright,expect

ROOT=Path(__file__).resolve().parent.parent
THREE=ROOT/"node_modules"/"three"
BASE="http://127.0.0.1:8765"
def main():
    with tempfile.TemporaryDirectory() as tmp:
        env=dict(os.environ,ARDOKA_DATA_DIR=tmp)
        env.pop("WAVESPEED_API_KEY",None)
        server=subprocess.Popen([sys.executable,"run.py"],cwd=ROOT,env=env,stdout=subprocess.DEVNULL,stderr=subprocess.STDOUT)
        try:
            for _ in range(60):
                try:
                    if httpx.get(BASE+"/api/health",timeout=1).status_code==200:break
                except httpx.HTTPError:pass
                time.sleep(.25)
            else:raise RuntimeError("Server did not start")
            image=Path(tmp)/"synthetic.png";Image.new("RGB",(96,72),"#b4aea1").save(image)
            with sync_playwright() as p:
                browser=p.chromium.launch(headless=True,args=["--use-gl=angle","--use-angle=swiftshader","--enable-unsafe-swiftshader"])
                page=browser.new_page(viewport={"width":1600,"height":1000})
                page.set_default_timeout(20000)
                errors=[]
                page.on("pageerror",lambda e:errors.append(str(e)))
                def route_three(route):
                    prefix="https://cdn.jsdelivr.net/npm/three@0.169.0/"
                    name=route.request.url[len(prefix):]
                    path=(THREE/name).resolve()
                    if THREE.resolve() not in path.parents or not path.is_file():route.abort();return
                    route.fulfill(path=path,content_type="application/javascript",headers={"Access-Control-Allow-Origin":"*"})
                page.route("https://cdn.jsdelivr.net/npm/three@0.169.0/**",route_three)
                page.on("dialog",lambda d:d.accept("1") if d.type=="prompt" else d.accept())
                page.goto(BASE)
                page.locator("#choose-seller").click()
                expect(page.locator("#seller-panel")).to_be_visible()
                form=page.locator("#listing-form")
                for name,price in [("Oak sofa","50000"),("Budget sofa","30000")]:
                    for key,value in {"name":name,"category":"Furniture","style":"Modern oak","price_dzd":price,"quantity":"10","width":"1.5","depth":".7","height":".8"}.items():
                        form.locator(f'[name="{key}"]').fill(value)
                    form.locator('[name=file]').set_input_files(str(image))
                    form.locator('button[type=submit]').click()
                    expect(page.locator("#inventory h3").get_by_text(name,exact=True)).to_be_visible()
                page.locator("#client-mode").click()
                expect(page.locator("#client-panel")).to_be_visible()
                expect(page.locator("#catalog").get_by_text("Oak sofa",exact=True)).to_be_visible()
                page.goto(BASE)
                page.locator("#choose-client").click()
                page.locator("#room-file").set_input_files(str(image))
                page.locator("#room-name").fill("Browser test room")
                page.locator("#room-prompt").fill("Oak sofa modern")
                page.locator("#initial-engine").select_option("local")
                page.locator("#initial-previews").check()
                page.locator("#initial-budget").fill("70000")
                page.locator("#create-room").click()
                expect(page.locator("#scene-canvas canvas")).to_be_visible()
                expect(page.locator("#placed-list button")).to_have_count(1)
                page.locator("#placed-list button").click()
                expect(page.locator("#replacement-options button").first).to_be_visible()
                before=page.locator("#design-total").inner_text()
                page.locator("#replacement-options button").first.click()
                expect(page.locator("#design-total")).not_to_have_text(before)
                page.locator("#undo-design").click()
                expect(page.locator("#design-total")).to_have_text(before)
                page.locator("#redo-design").click()
                expect(page.locator("#design-total")).not_to_have_text(before)
                page.locator("#save-scene").click()
                expect(page.locator("#toast")).to_contain_text("Design saved")
                page.goto(BASE+"/marketplace")
                expect(page.locator("#shop-room option").get_by_text("Browser test room",exact=True)).to_have_count(1)
                page.locator("#quote-room").click()
                expect(page.locator("#scene-quote")).to_contain_text("Total:")
                page.locator("#scene-quote").get_by_role("button",name="Order all furniture").click()
                expect(page.locator("#client-orders")).to_contain_text("confirmed")
                assert not errors,errors
                browser.close()
                print("Browser/WebGL smoke test passed: seller listing, client design, replacement, undo/redo, save, checkout.")
        finally:
            server.terminate()
            try:server.wait(timeout=5)
            except subprocess.TimeoutExpired:server.kill()
if __name__=="__main__":main()
