"""Reproducible, synthetic browser acceptance. Run as a module with Playwright.
Optional AZ_CP_BROWSER and AZ_CP_EVIDENCE point to Chromium and output directory.
No connection to AZ BAZE, no real patient material.
"""
import base64, io, json, math, os, tempfile, time, threading
from pathlib import Path
from PIL import Image, ImageDraw
from werkzeug.serving import make_server
from clinical_presentations.file_project import ProjectStore

D1,D2,D3="2026-01-10","2026-05-10","2026-12-10"

def synthetic(w,h,kind):
    im=Image.new("RGB",(w,h),"#e6eef1");d=ImageDraw.Draw(im)
    for x in range(0,w,max(1,w//15)):d.line((x,0,x,h),fill="#a9c5d2",width=3)
    for y in range(0,h,max(1,h//15)):d.line((0,y,w,y),fill="#a9c5d2",width=3)
    d.ellipse((w*.25,h*.13,w*.75,h*.67),fill="#d8bca7",outline="#664f43",width=8)
    d.ellipse((w*.35,h*.32,w*.43,h*.37),fill="#374757")
    d.ellipse((w*.57,h*.32,w*.65,h*.37),fill="#374757")
    d.rectangle((w*.18,h*.70,w*.82,h*.97),fill="#7895a8")
    d.rectangle((w*.46,h*.46,w*.54,h*.54),fill="#f00000")
    d.text((12,12),kind,fill="#253748")
    b=io.BytesIO();im.save(b,"PNG");return b.getvalue()

def run():
    from playwright.sync_api import sync_playwright
    from clinical_presentations.test_file_presentations import PresentationTest
    output=Path(os.environ.get("AZ_CP_EVIDENCE",tempfile.mkdtemp(prefix="azcp-browser-")))
    output.mkdir(parents=True,exist_ok=True)
    t=PresentationTest();t.setUp()
    store=ProjectStore(t.root);pid=store.create(7,"Синтетический тест · без данных пациентов")
    font=Path(__file__).parent/"assets"/"Montserrat.ttf"
    for day in (D1,D2,D3):store.add_date(pid,7,day)
    for day,size in ((D1,(1200,1800)),(D2,(2400,1600)),(D3,(1800,2400))):
        for slide,index,kind in ((1,4,"Portrait"),(2,1,"Full height"),(3,1,"Profile"),(6,1,"Intraoral")):
            store.put_photo(pid,7,day,slide,index,synthetic(*size,kind))
    store.put_photo(pid,7,D1,2,2,synthetic(900,1700,"Other angle"))
    store.put_photo(pid,7,D1,2,3,synthetic(1000,1900,"Third angle"))
    store.put_photo(pid,7,D1,2,4,synthetic(1500,1700,"Fourth angle"))
    old=store.save_version(pid,7,[D1,D3],font)
    p=t.root/pid
    oldbytes=(p/("version-"+old["id"]+".zip")).read_bytes()
    assets={f.name:f.read_bytes() for f in p.glob("asset-*")}
    srv=make_server("127.0.0.1",0,t.app,threaded=True)
    threading.Thread(target=srv.serve_forever,daemon=True).start()
    url="http://127.0.0.1:"+str(srv.server_port)+"/clinical-presentations/"+pid
    results={};errors=[];frames=[];events=[]
    def record(id,detail):results[id]=detail;print(id,detail,flush=True)
    with sync_playwright() as pw:
        browser=pw.chromium.launch(executable_path=os.environ.get("AZ_CP_BROWSER") or None,
            args=["--no-sandbox","--disable-dev-shm-usage","--disable-gpu","--disable-background-networking"])
        context=browser.new_context(viewport={"width":1360,"height":920},device_scale_factor=1,has_touch=True)
        page=context.new_page();page.on("pageerror",lambda e: errors.append(str(e)))
        page.on("dialog",lambda d:d.accept())
        cdp=context.new_cdp_session(page)
        frame_dir=output/"frames";frame_dir.mkdir(exist_ok=True)
        def screenshot(event):
            n=len(frames);ts=event["metadata"].get("timestamp",time.time())
            path=frame_dir/f"{n:06}.jpg";path.write_bytes(base64.b64decode(event["data"]))
            frames.append([str(path),ts])
            cdp.send("Page.screencastFrameAck",{"sessionId":event["sessionId"]})
        cdp.on("Page.screencastFrame",screenshot)
        def get_url(d=D3,c=D2,slide=2):return url+f"?date={d}&compare={c}&slide={slide}"
        def ready(index=1):
            page.locator(f'.live-edit-trigger[data-index="{index}"]').click()
            page.wait_for_function("!document.querySelector('#live-scale').disabled")
            if page.locator("#live-guides").is_checked():page.locator("#live-guides").uncheck()
            page.wait_for_timeout(300)
        def canvas():return page.locator(".live-frame.is-active canvas")
        def state():return {f:float(page.locator("#value-"+f).inner_text()) for f in ("scale","dx","dy","rotation")}
        def image_hash(loc):return loc.evaluate("c=>c.toDataURL()")
        def point(loc):
            loc.scroll_into_view_if_needed()
            b=loc.bounding_box();return b["x"]+b["width"]/2,b["y"]+b["height"]/2,b
        def plus(f):page.locator(f'button[aria-controls="live-{f}"][data-step="1"]').click()
        def undo():page.locator("#live-undo").click()
        def drag(dx,dy,finish=True):
            x,y,b=point(canvas());page.mouse.move(x,y);page.mouse.down()
            page.mouse.move(x+dx*b["width"],y+dy*b["height"],steps=15);page.wait_for_timeout(80)
            if finish:page.mouse.up()
            return x,y,b
        def save(reopen=True):
            guides_before=page.locator("#live-guides").is_checked()
            photo_before=page.locator(".live-frame.is-active").get_attribute("data-photo-number")
            group_before=page.locator(".guide-card select").evaluate_all("es=>es.map(e=>e.value)")
            offsets_before=page.locator(".guide-card input").evaluate_all("es=>es.map(e=>e.value)")
            page.locator("#live-confirm").check()
            with page.expect_response(lambda r:r.url.endswith("/align-live")) as response:
                page.locator("#live-save-button").click()
            assert response.value.status==200,response.value.text()
            page.wait_for_function("!document.querySelector('#live-save-receipt').hidden")
            assert page.locator("#live-editor").is_hidden()
            assert page.locator("#live-guide-panel").is_hidden()
            assert page.locator(".guide-h:visible,.guide-v:visible").count()==0
            assert not page.locator("#live-guides-overview").is_checked()
            assert "Выравнивание применено и сохранено." in page.locator("#live-save-receipt").inner_text()
            assert "Продолжите создание презентации." in page.locator("#live-save-receipt").inner_text()
            assert page.locator("#live-reopen-workspace").inner_text()=="Изменить выравнивание"
            assert page.locator(".preview-shell").is_visible()
            banner=page.locator("#live-save-receipt").bounding_box()
            assert 0<=banner["y"]<page.viewport_size["height"]
            assert not page.locator("#live-confirm").is_checked()
            if reopen:
                page.locator("#live-reopen-workspace").click()
                assert page.locator("#live-editor").is_visible() and page.locator("#live-save-receipt").is_hidden()
                assert page.locator(".live-frame.is-active").get_attribute("data-photo-number")==photo_before
                assert page.locator("#live-guides").is_checked()==guides_before
                assert page.locator(".guide-card select").evaluate_all("es=>es.map(e=>e.value)")==group_before
                assert page.locator(".guide-card input").evaluate_all("es=>es.map(e=>e.value)")==offsets_before
                assert page.locator("#live-save-button").is_disabled()
        def export():
            page.locator("#live-export button").scroll_into_view_if_needed()
            with page.expect_response(lambda r:r.url.endswith("/align-live")) as response:
                page.locator("#live-export button").click()
            return response.value
        def meta():return json.loads((p/"presentation.json").read_bytes())
        page.goto(get_url());ready()
        cdp.send("Page.startScreencast",{"format":"jpeg","quality":85,"maxWidth":1360,"maxHeight":920,"everyNthFrame":1})
        # AC01: changes before releasing the pointer, no jump at release.
        for f in ("scale","dx","dy","rotation"):
            loc=page.locator("#live-"+f);loc.scroll_into_view_if_needed()
            x,y,b=point(loc);before=state();pixels=image_hash(canvas())
            page.mouse.move(x,y);page.mouse.down()
            page.mouse.move(b["x"]+b["width"]*.81,y,steps=12);page.wait_for_timeout(80)
            during=state();assert during[f]!=before[f],(f,before,during)
            assert image_hash(canvas())!=pixels,f
            page.mouse.up();assert state()==during
            page.wait_for_timeout(200)
        record("AC-01","4 sliders: canvas changes while button held, release stable")
        page.locator("#live-reset").click()
        initial=state()
        expected_steps={"scale":.0125,"dx":.005,"dy":.005,"rotation":.25}
        untouched=image_hash(page.locator(".live-frame:not(.is-active) canvas"))
        for f,step in expected_steps.items():
            prior=state();plus(f)
            assert abs(state()[f]-prior[f]-step)<1e-8,(f,state(),prior)
            assert all(state()[k]==prior[k] for k in prior if k!=f)
            assert float(page.locator("#live-"+f).input_value())==state()[f]
            page.locator(f'button[aria-controls="live-{f}"][data-step="-1"]').click()
            assert state()==prior
            page.locator(f'button[aria-controls="live-{f}"][data-step="-1"]').click()
            assert abs(state()[f]-prior[f]+step)<1e-8
            plus(f);assert state()==initial
        assert image_hash(page.locator(".live-frame:not(.is-active) canvas"))==untouched
        page.locator("#live-dx").press("End");assert state()["dx"]==.2
        old_state=state();plus("dx");assert state()==old_state
        page.locator("#live-dx").press("ArrowLeft");assert state()["dx"]==.195
        page.locator("#live-dx").press("Home");assert state()["dx"]==-.2
        page.locator('button[aria-controls="live-dx"][data-step="-1"]').click();assert state()["dx"]==-.2
        record("AC-02","all four adjustment buttons exactly quarter step in both directions; slider exact, keyboard, bounds, other photo unchanged")
        page.locator("#live-reset").click();page.wait_for_timeout(120)
        reference=page.locator(".live-frame:not(.is-active) canvas")
        ref=image_hash(reference);before=state()
        drag(.12,.14);assert abs(state()["dx"]-.12)<=.0051 and abs(state()["dy"]-.14)<=.0051
        assert state()["scale"]==before["scale"] and image_hash(reference)==ref
        record("AC-03","diagonal pointer moves, stable comparison")
        # Pointer capture past frame; cancellation on escape, pointercancel and blur.
        drag(-.7,-.7);assert state()["dx"]==-.2 and state()["dy"]==-.2
        for mode in ("escape","cancel","blur","lost"):
            prior=state();x,y,b=drag(.15,.16,False);assert state()!=prior
            if mode=="escape":page.keyboard.press("Escape")
            elif mode=="cancel":canvas().dispatch_event("pointercancel",{"pointerId":1,"isPrimary":True})
            elif mode=="blur":page.evaluate("window.dispatchEvent(new Event('blur'))")
            else:canvas().dispatch_event("lostpointercapture",{"pointerId":1,"isPrimary":True})
            page.mouse.up();assert state()==prior,(mode,state(),prior)
        record("AC-04","capture, Escape, pointercancel, blur, lostpointercapture")
        # Touch via actual Chromium CDP touch injection.
        page.locator("#live-reset").click();x,y,b=point(canvas())
        cdp.send("Input.dispatchTouchEvent",{"type":"touchStart","touchPoints":[{"x":x,"y":y}]})
        cdp.send("Input.dispatchTouchEvent",{"type":"touchMove","touchPoints":[{"x":x+b["width"]*.12,"y":y+b["height"]*.12}]})
        page.wait_for_timeout(150);assert abs(state()["dx"]-.12)<=.0051
        cdp.send("Input.dispatchTouchEvent",{"type":"touchEnd","touchPoints":[]})
        # Scroll-free slider touch, and normal touchscreen scroll outside the canvas.
        scale=page.locator("#live-scale");scale.scroll_into_view_if_needed();x,y,b=point(scale)
        initial_scale=state()["scale"]
        cdp.send("Input.dispatchTouchEvent",{"type":"touchStart","touchPoints":[{"x":x,"y":y}]})
        cdp.send("Input.dispatchTouchEvent",{"type":"touchMove","touchPoints":[{"x":b["x"]+b["width"]*.8,"y":y}]})
        cdp.send("Input.dispatchTouchEvent",{"type":"touchEnd","touchPoints":[]})
        assert state()["scale"]!=initial_scale
        scroll_before=page.evaluate("window.scrollY")
        cdp.send("Input.dispatchTouchEvent",{"type":"touchStart","touchPoints":[{"x":8,"y":700}]})
        for y in range(680,330,-40):
            cdp.send("Input.dispatchTouchEvent",{"type":"touchMove","touchPoints":[{"x":8,"y":y}]})
        cdp.send("Input.dispatchTouchEvent",{"type":"touchEnd","touchPoints":[]})
        page.wait_for_timeout(300)
        assert page.evaluate("window.scrollY")!=scroll_before
        record("AC-05","Chromium touch photo, slider, normal page scroll outside editor")
        previous=state();page.locator(".live-frame:not(.is-active) button").click()
        assert state()=={"scale":1,"dx":0,"dy":0,"rotation":0};plus("rotation")
        page.locator(".live-frame:not(.is-active) button").click();assert state()==previous
        record("AC-06","intermediate date selected as reference/edit; isolated drafts")
        page.locator("#live-guides").check();prior=state()
        photo_hashes=[image_hash(c) for c in page.locator(".live-frame canvas").all()]
        def tops(i):
            return page.locator(f'.guide-h[data-guide-index="{i}"]').evaluate_all("els=>els.map(e=>e.style.top)")
        def positions():
            return [tops(i) for i in range(3)]
        assert positions()==[["25%"]*2,["50%"]*2,["75%"]*2]
        assert page.locator("#live-pair .row-guides:visible").count()==1
        assert page.locator(".guide-h").evaluate_all("els=>els.every(e=>getComputedStyle(e).height==='1px')")
        assert page.locator(".guide-v").evaluate_all("els=>els.every(e=>getComputedStyle(e).width==='1px')")
        for i,delta in enumerate((20,-15,18)):
            old_guides=positions()
            x,y,b=point(page.locator(f'#live-pair .guide-h[data-guide-index="{i}"]'));x=b["x"]+b["width"]*.7
            page.mouse.move(x,y);page.mouse.down();page.mouse.move(x,y+delta,steps=10);page.mouse.up()
            changed=positions()
            assert changed[i]!=old_guides[i] and len(set(changed[i]))==1,(i,old_guides,changed)
            assert all(changed[j]==old_guides[j] for j in range(3) if j!=i)
            assert state()==prior
            line=page.locator(f'#live-pair .guide-h[data-guide-index="{i}"]').bounding_box()
            boxes=[c.bounding_box() for c in page.locator("#live-pair .live-frame").all()]
            assert line["x"]<=min(b["x"] for b in boxes)+1 and line["x"]+line["width"]>=max(b["x"]+b["width"] for b in boxes)-1
        # Cancel a guide gesture and confirm all three positions remain intact.
        saved=positions()
        x,y,b=point(page.locator('#live-pair .guide-handle-h[data-guide-index="0"]'))
        page.mouse.move(x,y);page.mouse.down();page.mouse.move(x,y+30,steps=8)
        assert positions()!=saved
        page.keyboard.press("Escape");page.mouse.up();assert positions()==saved
        # Drag guides to overlap using distinct handles; each remains independently selectable.
        x,y,b=point(page.locator('#live-pair .guide-handle-h[data-guide-index="0"]'))
        target=page.locator('#live-pair .guide-handle-h[data-guide-index="1"]').bounding_box()
        page.mouse.move(x,y);page.mouse.down();page.mouse.move(x,target["y"]+target["height"]/2,steps=10);page.mouse.up()
        old_guides=positions();assert abs(float(old_guides[0][0][:-1])-float(old_guides[1][0][:-1]))<.6
        x,y,b=point(page.locator('#live-pair .guide-handle-h[data-guide-index="0"]'))
        page.mouse.move(x,y);page.mouse.down();page.mouse.move(x,y-25,steps=8);page.mouse.up()
        assert positions()[0]!=old_guides[0] and positions()[1:]==old_guides[1:]
        # Default vertical lines are independent; group membership enables exact sync.
        vertical=page.locator('.is-active .guide-v[data-guide-index="1"]')
        reference_vertical=page.locator('.live-frame:not(.is-active) .guide-v[data-guide-index="1"]')
        old_ref=reference_vertical.evaluate("e=>e.style.left")
        x,y,b=point(vertical);y=b["y"]+b["height"]*.12
        page.mouse.move(x,y);page.mouse.down();page.mouse.move(x+18,y,steps=10);page.mouse.up()
        assert reference_vertical.evaluate("e=>e.style.left")==old_ref and state()==prior
        card=page.locator(".guide-card")
        card.nth(0).locator("select").select_option("1")
        card.nth(1).locator("select").select_option("1")
        assert vertical.evaluate("e=>e.style.left")==reference_vertical.evaluate("e=>e.style.left")
        assert card.nth(0).locator("input").evaluate_all("es=>es.map(e=>e.value)")==card.nth(1).locator("input").evaluate_all("es=>es.map(e=>e.value)")
        page.locator(".is-active .guide-v[data-guide-index='1']").scroll_into_view_if_needed()
        x,y,b=point(vertical);y=b["y"]+b["height"]*.12
        old_left=vertical.evaluate("e=>e.style.left")
        page.mouse.move(x,y);page.mouse.down();page.mouse.move(x-15,y,steps=8);page.mouse.up()
        assert vertical.evaluate("e=>e.style.left")==reference_vertical.evaluate("e=>e.style.left") and vertical.evaluate("e=>e.style.left")!=old_left and state()==prior
        saved=positions()
        page.locator("#live-guides").uncheck();assert state()==prior
        assert page.locator("#live-pair .guide-h:visible").count()==0
        page.locator("#live-guides").check();assert positions()==saved
        page.locator("#live-guides").uncheck()
        assert [image_hash(c) for c in page.locator(".live-frame canvas").all()]==photo_hashes
        record("AC-07","three independent 1px horizontal row guides spanning both photos; overlapping handles, cancellation, visibility; no photo/state changes")
        before=state();drag(-.14,-.12);undo();assert state()==before
        plus("scale");undo();assert state()==before
        plus("rotation");plus("scale");undo();undo();assert state()==before
        record("AC-08","one drag = one undo; sequential undo")
        page.locator("#live-reset").click();assert state()=={"scale":1,"dx":0,"dy":0,"rotation":0}
        undo();assert state()==before
        record("AC-09","no actual auto algorithm in base; honest initial reset and undo")
        plus("rotation");plus("scale");before=state();save();page.locator("#live-guides").check()
        # Verify exact marker center after save + export, with navigation retaining other draft.
        png=canvas().evaluate("c=>c.toDataURL('image/png').split(',')[1]")
        preview=Image.open(io.BytesIO(base64.b64decode(png))).convert("RGB")
        response=export();assert response.status==200,response.text()
        version=response.json()["version"]
        model=page.locator("#live-model").evaluate("e=>JSON.parse(e.textContent)")
        box=next(x["box"] for x in model["photos"] if x["date"]==D3 and x["index"]==1)
        raw,_=store.version(pid,7,version["id"],2)
        assert raw==store.preview(pid,7,[D2,D3],2,font)
        jpeg=Image.open(io.BytesIO(raw)).convert("RGB");x,y,w,h=box
        def center(image):
            pts=[(x,y) for y in range(image.height) for x in range(image.width)
                if (lambda rgb:rgb[0]>180 and rgb[1]<55 and rgb[2]<55)(image.getpixel((x,y)))]
            assert pts
            return tuple(sum(p[i] for p in pts)/len(pts) for i in (0,1))
        a=center(preview);b=center(jpeg.crop((x,y,x+w,y+h)))
        assert math.dist(a,b)<=1,(a,b)
        page.goto(get_url());ready();assert state()==before
        record("AC-10",f"reopen exact state, JPEG marker distance {math.dist(a,b):.3f} px (1920×1080)")
        # Simulate delayed successful response: perform more edits in pending period.
        delayed=[]
        def hold(route):
            response=route.fetch();delayed.append((route,response))
        page.route("**/align-live",hold)
        plus("dx");snap=state();page.locator("#live-confirm").check();page.locator("#live-save-button").click()
        page.wait_for_timeout(250);assert delayed and page.locator("#live-editor").is_visible() and page.locator("#live-save-receipt").is_hidden()
        plus("dy");newer=state();assert newer!=snap
        route,r=delayed.pop();route.fulfill(response=r);page.wait_for_timeout(300)
        assert state()==newer and "несохранённые" in page.locator("#live-status").inner_text()
        assert page.locator("#live-editor").is_visible() and page.locator("#live-save-receipt").is_hidden()
        page.unroute("**/align-live");save()
        assert meta()["stages"][D3]["cells"]["02-01"]["alignment"]==newer
        # A response can also be lost entirely during page navigation.
        page.route("**/align-live",lambda route:(route.fetch(),route.abort()))
        plus("scale");sent_state=state();page.locator("#live-confirm").check()
        page.locator("#live-save-button").click()
        page.wait_for_timeout(350)
        assert meta()["stages"][D3]["cells"]["02-01"]["alignment"]==sent_state
        plus("dy");newer=state();page.unroute("**/align-live")
        page.goto(get_url());ready();assert state()==newer
        assert page.locator("#live-discard").is_hidden()
        save()
        record("AC-11","delayed response and lost response across navigation: newer draft retained, CAS persisted")
        page.route("**/align-live",lambda route:route.fulfill(status=503,body="synthetic failure"))
        plus("rotation");failed=state();count=len(meta()["versions"])
        response=export();assert response.status==503 and len(meta()["versions"])==count and state()==failed
        assert "Не удалось" in page.locator("#live-export-status").inner_text()
        page.unroute("**/align-live");save()
        # A failed or invalid SAVE must never collapse the editor or announce success.
        page.locator("#live-guides").check();plus("scale");unsaved=state();stored=meta()
        for code,body in ((503,"synthetic failure"),(200,'{"changes":[],"revision":"invalid"}')):
            def failed_route(route):route.fulfill(status=code,body=body,content_type="application/json")
            page.route("**/align-live",failed_route)
            page.locator("#live-confirm").check()
            with page.expect_response(lambda r:r.url.endswith("/align-live")) as failed_save:
                page.locator("#live-save-button").click()
            assert failed_save.value.status==code
            page.wait_for_function("document.querySelector('#live-status').classList.contains('error')")
            assert page.locator("#live-editor").is_visible() and page.locator("#live-guides").is_checked()
            assert page.locator("#live-save-receipt").is_hidden() and state()==unsaved and meta()==stored
            page.unroute("**/align-live")
        save()
        record("SAVE-FEEDBACK-FAIL","HTTP 503 and invalid acknowledgment leave editor, guides, unsaved values intact; confirmed retry closes and shows receipt; reopen restores guides")
        record("AC-12","export failure preserves draft and archive count, successful retry")
        page.goto(get_url(D1,D2));ready(2)
        assert "отсутствует" in page.locator(".live-missing").inner_text()
        record("AC-13","missing same-angle reference explicitly shown; rerouting to other date")
        page.goto(get_url());ready();before=state()
        page.set_viewport_size({"width":1040,"height":900});page.wait_for_timeout(200);assert state()==before
        cdp.send("Emulation.setPageScaleFactor",{"pageScaleFactor":1.1});page.wait_for_timeout(100);assert state()==before
        cdp.send("Emulation.setPageScaleFactor",{"pageScaleFactor":1})
        page.set_viewport_size({"width":1360,"height":920})
        record("AC-14","viewport and browser page scale preserve canonical values (marker check AC-10)")
        assert (p/("version-"+old["id"]+".zip")).read_bytes()==oldbytes
        assert all((p/k).read_bytes()==v for k,v in assets.items())
        record("AC-15","old ZIP and all optimized assets byte-identical after multiple exports")
        # Four simultaneously displayed unequal-width photos. Numbering is visual, not slot index.
        page.goto(get_url(D1,""));page.locator("#live-guides-overview").check()
        cards=page.locator(".guide-card");assert cards.count()==4
        model=page.locator("#live-model").evaluate("e=>JSON.parse(e.textContent)")
        assert len(set(x["box"][2] for x in model["photos"]))>1
        bounds=page.locator(".overview-guides").evaluate_all("es=>es.map(e=>e.getBoundingClientRect().x)")
        assert bounds==sorted(bounds) and page.locator(".overview-guides .guide-photo-number").all_text_contents()==["1","2","3","4"]
        assert page.locator(".overview-guides .guide-v:visible").count()==12
        assert page.locator(".overview-guides .guide-v").evaluate_all("es=>es.every(e=>getComputedStyle(e).width==='1px')")
        def card(n):return cards.nth(n-1)
        def values(n):return list(map(int,card(n).locator("input").evaluate_all("es=>es.map(e=>e.value)")))
        def group(n,g):card(n).locator("select").select_option(str(g))
        def put(n,i,v):
            loc=card(n).locator("input").nth(i);loc.fill(str(v));loc.press("Enter")
        def position(n,i):
            return float(page.locator(f'.overview-guides .guides[data-photo-number="{n}"] .guide-v[data-guide-index="{i}"]').evaluate("e=>e.style.left")[:-1])
        def graph_drag(n,i,delta,cancel=False):
            loc=page.locator(f'#live-pair .guides[data-photo-number="{n}"] .guide-handle-v[data-guide-index="{i}"]')
            loc.scroll_into_view_if_needed();x,y,b=point(loc);page.mouse.move(x,y);page.mouse.down()
            page.mouse.move(x+delta,y,steps=10)
            if cancel:page.keyboard.press("Escape")
            page.mouse.up()
        page.wait_for_function("[...document.querySelectorAll('.live-overlay')].every(e=>!e.hidden)")
        persistent=meta();canvas_pixels=page.locator(".live-overlay").evaluate_all("es=>es.map(e=>e.toDataURL())")
        # Independent edit and drag, no effect on other photos.
        untouched=[values(n) for n in (2,3,4)]
        put(1,0,40);assert values(1)[0]==40 and [values(n) for n in (2,3,4)]==untouched
        graph_drag(1,0,18);assert values(1)[0]>40 and [values(n) for n in (2,3,4)]==untouched
        # Arbitrary membership, two simultaneous nonadjacent groups.
        group(1,1);group(3,1);group(2,2);group(4,2)
        assert values(1)==values(3) and values(2)==values(4)
        g2=values(2);put(3,0,52);put(1,2,28)
        assert values(1)==values(3) and values(1)[0]==52 and values(1)[2]==28 and values(2)==g2 and values(4)==g2
        # Exact left/right pixel margins despite unequal output slot widths.
        model_sorted=sorted(model["photos"],key=lambda r:r["box"][0])
        for n in (1,3):
            width=model_sorted[n-1]["box"][2]
            assert abs(position(n,0)*width/100-52)<.01
            assert abs((100-position(n,2))*width/100-28)<.01
        before=values(1);graph_drag(3,2,-12);assert values(1)==values(3) and values(1)[2]>before[2] and values(2)==g2
        before=values(1);graph_drag(1,1,16,True);assert values(1)==values(3)==before
        # Pointer movement on the enlarged editor and overview use identical offsets.
        page.locator(".guide-card").nth(2).locator("button").click()
        v=page.locator('.is-active .guide-v[data-guide-index="0"]')
        assert abs(float(v.evaluate("e=>e.style.left")[:-1])-position(3,0))<.001
        v.scroll_into_view_if_needed();x,y,b=point(v);y=b["y"]+b["height"]*.55
        prev=values(3);page.mouse.move(x,y);page.mouse.down();page.mouse.move(x+20,y,steps=10);page.mouse.up()
        assert values(1)==values(3) and values(3)[0]>prev[0]
        # Independently reassign and unlink groups, and clamp to narrowest frame.
        group(3,0);prev=values(1);put(3,0,17);assert values(3)[0]==17 and values(1)==prev
        group(3,2);assert values(3)==values(2)==values(4)
        put(4,1,9999);assert values(2)==values(3)==values(4)
        assert values(4)[1]==min(model_sorted[n-1]["box"][2] for n in (2,3,4))
        old_guide_values=[values(n) for n in (1,2,3,4)]
        page.locator("#live-guides").uncheck();assert page.locator(".overview-guides .guide-v:visible").count()==0
        page.locator("#live-guides-overview").check();assert old_guide_values==[values(n) for n in (1,2,3,4)]
        page.locator("#live-editor").evaluate("e=>e.scrollIntoView({block:'start'})");page.screenshot(path=str(output/"guide-groups.png"),full_page=False)
        page.set_viewport_size({"width":750,"height":920});assert old_guide_values==[values(n) for n in (1,2,3,4)]
        page.set_viewport_size({"width":1360,"height":920})
        assert persistent==meta()
        assert canvas_pixels==page.locator(".live-overlay").evaluate_all("es=>es.map(e=>e.toDataURL())")
        # Guide-only edit and export must not alter JPEG rendering.
        before_jpeg=store.preview(pid,7,[D1],2,font)
        response=export();assert response.status==200,response.text()
        version=response.json()["version"]
        after_jpeg,_=store.version(pid,7,version["id"],2)
        assert before_jpeg==after_jpeg
        assert (p/("version-"+old["id"]+".zip")).read_bytes()==oldbytes
        assert all((p/k).read_bytes()==v for k,v in assets.items())
        record("GUIDE-GROUPS","four photos; independent and nonadjacent groups, reassignment, 3 exact pixel offsets, right-edge direction, cancellation, clamping, overview/editor, responsive, no image or previous version changes")
        # Actual request: four photos AND controls on the same laptop-sized viewport, with no view replacement.
        page.set_viewport_size({"width":1496,"height":663})
        page.goto(get_url(D1,""));page.locator("#live-open-workspace").click()
        page.wait_for_function("[...document.querySelectorAll('#live-pair canvas')].length===4 && !document.querySelector('#live-scale').disabled")
        page.wait_for_timeout(250)
        assert page.locator("#live-pair canvas:visible").count()==4
        assert page.locator("#live-pair .guide-h:visible").count()==3
        assert page.locator("#live-pair .guide-v:visible").count()==12
        page.locator("#live-editor").evaluate("e=>e.scrollIntoView({block:'start',behavior:'instant'})")
        page.wait_for_timeout(150)
        editor_box=page.locator("#live-editor").bounding_box()
        assert editor_box["y"]>=-2 and editor_box["y"]+editor_box["height"]<=663+2,(editor_box,page.viewport_size)
        assert page.locator("#live-guide-panel").is_visible()
        assert all(0<=c.bounding_box()["y"] and c.bounding_box()["y"]+c.bounding_box()["height"]<=663 for c in page.locator("#live-pair canvas").all())
        for n,g in ((1,1),(3,1),(2,2),(4,2)):group(n,g)
        put(1,0,45);put(2,2,38)
        assert values(1)==values(3) and values(2)==values(4)
        # Keep stable DOM and camera; drag each photo directly without selecting a separate screen.
        page.locator("#live-pair canvas").evaluate_all("es=>es.forEach((e,i)=>e.dataset.probe=String(i))")
        before_visible=page.locator("#live-pair canvas").evaluate_all("es=>es.map(e=>e.toDataURL())")
        current={}
        start_scroll=page.evaluate("window.scrollY")
        for n in (1,3,2,4):
            loc=page.locator(f'#live-pair .live-frame[data-photo-number="{n}"] canvas')
            b=loc.bounding_box()
            x=b["x"]+b["width"]*.35;y=b["y"]+b["height"]*.39
            page.mouse.move(x,y);page.mouse.down();page.mouse.move(x+b["width"]*.12,y+b["height"]*.06,steps=10)
            assert page.locator(".live-frame.is-active").get_attribute("data-photo-number")==str(n)
            during=state();assert abs(during["dx"]-.12)<=.0051 and abs(during["dy"]-.06)<=.0051,(n,during)
            page.wait_for_timeout(80)
            pixels=page.locator("#live-pair canvas").evaluate_all("es=>es.map(e=>e.toDataURL())")
            assert pixels[n-1]!=before_visible[n-1] and all(pixels[j]==before_visible[j] for j in range(4) if j!=n-1)
            page.mouse.up();assert state()==during
            # +/- scale updates only the selected photo, live, without scrolling away.
            plus("scale");current[n]=state();page.wait_for_timeout(60);before_visible=page.locator("#live-pair canvas").evaluate_all("es=>es.map(e=>e.toDataURL())")
            assert page.locator("#live-pair canvas").evaluate_all("es=>es.map(e=>e.dataset.probe)")==["0","1","2","3"]
            assert abs(page.evaluate("window.scrollY")-start_scroll)<3
        page.screenshot(path=str(output/"four-photo-workspace.png"),full_page=False)
        with page.expect_request(lambda r:r.url.endswith("/align-live")) as req:
            save(reopen=False)
        page.screenshot(path=str(output/"save-confirmation.png"),full_page=False)
        assert page.locator("#live-save-receipt-count").inner_text()=="Сохранено фото: 4."
        record("SAVE-FEEDBACK-4","validated one batch saved four photos; clean slide, no lines or controls, prominent green confirmation; visible under desktop viewport")
        from urllib.parse import parse_qs
        submitted=json.loads(parse_qs(req.value.post_data)["changes"][0])
        assert len(submitted)==4 and len({(d["date"],d["slide"],d["index"]) for d in submitted})==4
        # The entire batch is saved, and all four positions match the persisted state on reopen.
        page.reload();page.locator("#live-open-workspace").click()
        page.wait_for_function("!document.querySelector('#live-scale').disabled")
        for n in (1,2,3,4):
            page.locator(f".live-frame[data-photo-number='{n}'] button").click()
            assert state()==current[n],(n,state(),current[n])
        assert page.locator("#live-save-button").is_disabled()
        assert (p/("version-"+old["id"]+".zip")).read_bytes()==oldbytes and all((p/k).read_bytes()==v for k,v in assets.items())
        record("MULTI-PHOTO-WORKSPACE","all four photos plus guide controls, sliders and save within 1496x663; direct drag every photo, stable other canvases, no rebuild/scroll, one batch POST 4 changes, exact reopen; old versions/assets byte-identical")
        page.set_viewport_size({"width":1360,"height":920})
        page.goto(get_url());ready()
        page.wait_for_timeout(400);cdp.send("Page.stopScreencast")
        (output/"frames.json").write_text(json.dumps(frames))
        # Record performance trace and raw source-event timing; screenshot timestamps
        # are compositor screencast frames, not a claim of physical display latency.
        if os.environ.get("AZ_CP_PERF")=="1":
            trace_events=[]
            cdp.on("Tracing.dataCollected",lambda event:trace_events.extend(event["value"]))
            trace_done=[]
            cdp.on("Tracing.tracingComplete",lambda event:trace_done.append(True))
            cdp.send("Tracing.start",{"categories":"devtools.timeline,disabled-by-default-devtools.timeline.frame,blink.user_timing,cc,viz,benchmark","transferMode":"ReportEvents"})
            context.tracing.start(screenshots=True,snapshots=False,sources=False)
            page.evaluate("""() => {window.events=[]; for(const name of ['pointermove','input']) window.addEventListener(name,e=>{if(e.buttons||name==='input')window.events.push([name,performance.timeOrigin+e.timeStamp]);},true);}""")
            cdp.send("Network.emulateNetworkConditions",{"offline":False,"latency":500,"downloadThroughput":10000,"uploadThroughput":10000})
            for mode in ("photo","scale"):
                for trial in range(3):
                    loc=canvas() if mode=="photo" else page.locator("#live-scale")
                    loc.scroll_into_view_if_needed();x,y,b=point(loc);page.mouse.move(x,y);page.mouse.down()
                    end=time.monotonic()+10;start=time.monotonic()
                    while time.monotonic()<end:
                        f=(time.monotonic()-start)*2*math.pi/2
                        page.mouse.move(x+math.sin(f)*b["width"]*.3,y+(math.cos(f)*b["height"]*.12 if mode=="photo" else 0))
                        page.wait_for_timeout(10)
                    page.mouse.up()
            events=page.evaluate("window.events");context.tracing.stop(path=output/"performance-trace.zip")
            cdp.send("Tracing.end")
            deadline=time.monotonic()+15
            while not trace_done and time.monotonic()<deadline:page.wait_for_timeout(100)
            (output/"chrome-performance.json").write_text(json.dumps({"traceEvents":trace_events}))
            (output/"input-events.json").write_text(json.dumps(events))
            record("AC-16",f"6×10s slow network, {len(events)} event timestamps; visible-frame latency threshold not certified")
        else: record("AC-16","not measured")
        record("AC-17","HTTP authorization and CAS regression unit tests separate")
        record("AC-18","existing case, version, keyboard, same brand exporter; other fixtures seeded")
        assert not errors,errors
        print("BROWSER",browser.version,flush=True);browser.close()
    srv.shutdown();t.doCleanups()
    (output/"results.json").write_text(json.dumps(results,ensure_ascii=False,indent=2))
    print("BROWSER_SCENARIOS_COMPLETE",output,flush=True)

if __name__=="__main__":run()
