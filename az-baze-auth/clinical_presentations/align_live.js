/* Local geometry editor for the existing file-backed clinical presentations.
 * State belongs to one project/date/slide/slot/media revision. No image bytes
 * or captions are written to browser storage. The existing server owns JPEGs.
 */
(() => {
    "use strict";
    const byId = id => document.getElementById(id);
    const model = JSON.parse(byId("live-model").textContent);
    const editor = byId("live-editor"), pair = byId("live-pair"), status = byId("live-status");
    const exportForm = byId("live-export"), exportStatus = byId("live-export-status");
    const fields = ["scale", "dx", "dy", "rotation"];
    const inputs = Object.fromEntries(fields.map(f => [f, byId("live-" + f)]));
    const keyOf = x => [x.date, x.slide, x.index].join("/");
    const copy = x => Object.fromEntries(fields.map(f => [f, Number(x[f])]));
    const equal = (a,b) => fields.every(f => a[f] === b[f]);
    const LIMIT = {scale:[.6,1.5,.05], dx:[-.2,.2,.02], dy:[-.2,.2,.02], rotation:[-12,12,1]};
    function quantize(field, value) {
        const [min,max,step] = LIMIT[field];
        return Number(Math.max(min, Math.min(max, min + Math.round((value-min)/step)*step)).toFixed(8));
    }
    // Python/Pillow round ties to even. Output geometry is in target JPEG pixels.
    function even(v) {
        const n = Math.floor(v), f = v-n;
        return f === .5 ? n + (n % 2 !== 0 ? 1 : 0) : Math.round(v);
    }
    function layout(iw,ih,w,h,a) {
        let cw=Math.max(1,even(w*a.scale)), ch=Math.max(1,even(h*a.scale));
        if (iw/ih > cw/ch) ch=even(ih/iw*cw);
        else if (iw/ih < cw/ch) cw=even(iw/ih*ch);
        // Pillow rotate(expand=True) uses corner bounds, not ceil(width) alone.
        const rad=-((a.rotation+360)%360)*Math.PI/180;
        const c=Number(Math.cos(rad).toFixed(15)), s=Number(Math.sin(rad).toFixed(15));
        const cx=cw/2, cy=ch/2, tx=c*(-cx)+s*(-cy)+cx, ty=-s*(-cx)+c*(-cy)+cy;
        const points=[[0,0],[cw,0],[cw,ch],[0,ch]].map(([x,y])=>[c*x+s*y+tx,-s*x+c*y+ty]);
        const rw=a.rotation ? Math.ceil(Math.max(...points.map(p=>p[0])))-Math.floor(Math.min(...points.map(p=>p[0]))) : cw;
        const rh=a.rotation ? Math.ceil(Math.max(...points.map(p=>p[1])))-Math.floor(Math.min(...points.map(p=>p[1]))) : ch;
        return {cw,ch,x:even((w-rw)/2+a.dx*w)+rw/2,y:even((h-rh)/2+a.dy*h)+rh/2};
    }
    function paint(canvas,image,a) {
        const ctx=canvas.getContext("2d"), w=canvas.width, h=canvas.height;
        const p=layout(image.naturalWidth,image.naturalHeight,w,h,a);
        ctx.setTransform(1,0,0,1,0,0);ctx.fillStyle="#fff";ctx.fillRect(0,0,w,h);
        ctx.translate(p.x,p.y);ctx.rotate(-a.rotation*Math.PI/180);
        ctx.imageSmoothingEnabled=true;ctx.imageSmoothingQuality="high";
        if(p.cw && p.ch)ctx.drawImage(image,-p.cw/2,-p.ch/2,p.cw,p.ch);
        ctx.setTransform(1,0,0,1,0,0);
    }
    const storageKey="az-cp-live:"+model.scope+":"+model.pid;
    let drafts={}, storageFailed=false;
    try { drafts=JSON.parse(sessionStorage.getItem(storageKey)||"{}"); } catch (_) { storageFailed=true; }
    const records=new Map();
    for(const photo of model.photos) {
        const key=keyOf(photo), old=drafts[key], start=copy(photo.alignment);
        const r={...photo,key,saved:start,state:copy(start),history:[],conflict:false,image:null,overlay:null,frame:null};
        if(old && old.asset===photo.asset) {
            if(old.token===photo.token || equal(old.state,start) || (old.pending && equal(old.pending,start))) {
                r.state=copy(old.state);r.history=old.history.map(copy);
                if(old.token===photo.token && old.pending)r.pendingSnapshot=copy(old.pending);
            } else {r.state=copy(old.state);r.history=old.history.map(copy);r.conflict=true;}
        } else if(old) {
            // Different media at the same slot must never receive this draft.
            r.conflict=true;
        }
        records.set(key,r);
    }
    const dirty=r=>!equal(r.state,r.saved);
    function remember(r) {
        if(r.conflict)return;
        if(!dirty(r)&&!r.history.length&&!r.pendingSnapshot)delete drafts[r.key];
        else drafts[r.key]={date:r.date,slide:r.slide,index:r.index,asset:r.asset,token:r.token,
            state:copy(r.state),saved:copy(r.saved),history:r.history.map(copy),
            ...(r.pendingSnapshot?{pending:copy(r.pendingSnapshot)}:{})};
    }
    function persist() {
        for(const r of records.values())remember(r);
        try { sessionStorage.setItem(storageKey,JSON.stringify(drafts)); }
        catch (_) { storageFailed=true; }
    }
    let active=null, gesture=null, cancelledPointer=null, raf=0, pending=false, message="", error=false;
    let guideX=.5,guideY=[.25,.5,.75], guideVisible=false;
    const queued=new Set();
    function draw(r) {
        if (!r.image) return;
        if(r.frame) paint(r.frame,r.image,r.state);
        if(r.overlay) {paint(r.overlay,r.image,r.state);r.overlay.hidden=false;}
    }
    function frame() {
        raf=0;
        for(const r of queued)draw(r);
        queued.clear();
    }
    function schedule(r) {queued.add(r);if(!raf)raf=requestAnimationFrame(frame);}
    function flush() {if(raf)cancelAnimationFrame(raf);frame();}
    function setMessage(t,failed=false) {message=t;error=failed;sync();}
    function sync() {
        const r=active;
        if(!r)return;
        for(const f of fields) {
            inputs[f].value=String(r.state[f]);
            byId("value-"+f).textContent=String(r.state[f]);
            inputs[f].disabled=!r.image||r.conflict;
        }
        for(const b of editor.querySelectorAll("[data-step]"))b.disabled=!r.image||r.conflict;
        byId("live-undo").disabled=!r.history.length||!!gesture||r.conflict;
        byId("live-reset").disabled=!r.image||!!gesture||r.conflict;
        byId("live-discard").hidden=!r.conflict;
        byId("live-save-button").disabled=pending||!!gesture||r.conflict||!r.image||!dirty(r);
        exportForm.querySelector("button").disabled=pending||!!gesture;
        const pendingText=pending?"Сохранение… ":"";
        const text=r.conflict?"Фото или положение изменено после открытия. Черновик не перезапишет новые данные.":
            !r.image?"Загрузка фотографии…":dirty(r)?"Есть несохранённые изменения.":"Положение сохранено.";
        status.textContent=pendingText+(message?message+" ":"")+text+(storageFailed?" Черновик сохранён только до ухода со страницы.":"");
        status.classList.toggle("error",error||r.conflict);
    }
    function finish(cancel=false) {
        if(!gesture)return;
        const g=gesture;gesture=null;
        if(cancel) {
            if(g.type==="guide"){guideX=g.x;guideY=g.y;updateGuides();}
            else {g.r.state=copy(g.start);schedule(g.r);}
            if(g.id!==null)cancelledPointer=g.id;
        } else if(g.type!=="guide"&&!equal(g.start,g.r.state)) {
            g.r.history.push(g.start);remember(g.r);persist();
        }
        if(g.target && g.id!==null && g.target.hasPointerCapture?.(g.id))g.target.releasePointerCapture(g.id);
        flush();sync();
    }
    function discrete(r,change) {
        if(!r||gesture||r.conflict||!r.image)return;
        const start=copy(r.state);change(r.state);
        if(!equal(start,r.state)){r.history.push(start);schedule(r);persist();}
        message="";error=false;sync();
    }
    function updateGuides() {
        const inners=[...pair.querySelectorAll(".frame-inner")].map(x=>x.querySelector("canvas").getBoundingClientRect());
        const joined=guideVisible&&inners.length===2&&Math.abs(inners[0].top-inners[1].top)<1&&Math.abs(inners[0].height-inners[1].height)<1;
        guideY.forEach((y,index)=>{
            let bridge=pair.querySelector(`.guide-bridge[data-guide-index="${index}"]`);
            if(!bridge){
                bridge=document.createElement("div");bridge.className="guide-bridge";
                bridge.dataset.guideIndex=String(index);pair.append(bridge);
            }
            bridge.hidden=!joined;
            if(joined){
                const parent=pair.getBoundingClientRect();
                Object.assign(bridge.style,{left:(inners[0].right-parent.left)+"px",
                    top:(inners[0].top-parent.top+inners[0].height*y-.5)+"px",
                    width:Math.max(0,inners[1].left-inners[0].right)+"px"});
            }
        });
        for(const layer of pair.querySelectorAll(".guides")) {
            layer.hidden=!guideVisible;
            for(const line of layer.querySelectorAll("[data-guide-axis]")){
                if(line.dataset.guideAxis==="h")line.style.top=guideY[Number(line.dataset.guideIndex)]*100+"%";
                else line.style.left=guideX*100+"%";
            }
        }
    }
    new ResizeObserver(updateGuides).observe(pair);
    function startPointer(e,type,r,extra={}) {
        if(gesture||!e.isPrimary||e.button!==0){e.preventDefault();return false;}
        cancelledPointer=null;message="";error=false;
        gesture={id:e.pointerId,type,r,start:r?copy(r.state):null,target:e.currentTarget,
            startX:e.clientX,startY:e.clientY,...extra};
        sync();return true;
    }
    function capture(e) {e.currentTarget.setPointerCapture(e.pointerId);}
    function makeFrame(date,index,r) {
        const fig=document.createElement("figure");fig.className="live-frame";
        const caption=document.createElement("figcaption"), label=document.createElement("span");
        const selected=r && active===r;
        label.textContent=(selected?"Редактируемое фото":"Опорное фото")+" · "+date;
        caption.append(label);
        if(r&&!selected) {
            const b=document.createElement("button");b.type="button";b.textContent="Редактировать";
            b.addEventListener("click",()=>choose(r));caption.append(b);
        }
        fig.append(caption);
        if(!r){const p=document.createElement("div");p.className="live-missing";p.textContent="Фото этого ракурса отсутствует.";fig.append(p);return fig;}
        fig.classList.toggle("is-active",selected);
        const inner=document.createElement("div");inner.className="frame-inner";
        // Same relative positions for both frames; limit portrait height, equal width for same slot.
        const [, ,w,h]=r.box;inner.style.width="min(100%, "+Math.round(420*w/h)+"px)";
        const canvas=document.createElement("canvas");canvas.width=w;canvas.height=h;
        canvas.setAttribute("aria-label",selected?"Редактируемое фото":"Опорное фото");
        r.frame=canvas;inner.append(canvas);
        canvas.addEventListener("dragstart",e=>e.preventDefault());
        if(selected) {
            canvas.addEventListener("pointerdown",e=>{
                if(!r.image||r.conflict)return;
                const rect=canvas.getBoundingClientRect();
                if(startPointer(e,"photo",r,{rect})){e.preventDefault();capture(e);}
            });
        }
        const guides=document.createElement("div");guides.className="guides";
        // A separate handle layer keeps every guide selectable even when guides coincide.
        const addGuide=(axis,index)=>{
            const label=axis==="h"?"Горизонтальная направляющая "+(index+1):"Вертикальная направляющая";
            const line=document.createElement("div");line.className="guide-"+axis;
            const handle=document.createElement("div");handle.className="guide-handle guide-handle-"+axis;
            if(axis==="h")handle.style.left=(12+index*20)+"px";else handle.style.top="12px";
            for(const node of [line,handle]){
                node.dataset.guideAxis=axis;node.dataset.guideIndex=String(index);
                node.setAttribute("aria-label",label);node.title=label;
                node.addEventListener("pointerdown",e=>{
                    e.preventDefault();e.stopPropagation();
                    if(startPointer(e,"guide",null,{axis,index,x:guideX,y:guideY.slice(),rect:canvas.getBoundingClientRect()}))capture(e);
                });
                guides.append(node);
            }
        };
        guideY.forEach((_,index)=>addGuide("h",index));addGuide("v",0);
        inner.append(guides);fig.append(inner);schedule(r);return fig;
    }
    function choose(r,scroll=false) {
        finish(true);active=r;message="";error=false;
        for(const item of records.values())item.frame=null;
        pair.replaceChildren();editor.hidden=false;
        byId("live-position").textContent="позиция "+r.index;
        byId("live-confirm").checked=false;
        // Render both dates in chronological order, even when editing the earlier one.
        for(const date of model.dates)pair.append(makeFrame(date,r.index,records.get(keyOf({date,slide:model.slide,index:r.index}))));
        updateGuides();sync();
        if(scroll)editor.scrollIntoView({block:"start",behavior:"instant"});
    }
    for(const r of records.values()) {
        const canvas=document.createElement("canvas"), [x,y,w,h]=r.box;
        canvas.width=w;canvas.height=h;canvas.className="live-overlay";canvas.hidden=true;
        Object.assign(canvas.style,{left:x/1920*100+"%",top:y/1080*100+"%",width:w/1920*100+"%",height:h/1080*100+"%"});
        document.querySelector(".preview-shell").append(canvas);r.overlay=canvas;
        const image=new Image();image.src=r.url;
        image.decode().then(()=>{
            r.image=image;schedule(r);if(active===r)sync();
        }).catch(()=>{if(active===r)setMessage("Не удалось загрузить фото. Обновите страницу.",true);});
    }
    for(const b of document.querySelectorAll(".live-edit-trigger")) {
        b.disabled=false;b.addEventListener("click",()=>{
            const index=Number(b.dataset.index);
            const r=records.get(keyOf({date:model.date,slide:model.slide,index}))||
                [...records.values()].find(x=>x.index===index);
            if(r)choose(r,true);
        });
    }
    for(const f of fields) {
        const input=inputs[f];
        input.addEventListener("pointerdown",e=>{
            if(!active?.image||active.conflict){e.preventDefault();return;}
            startPointer(e,"range",active,{field:f});
        });
        input.addEventListener("input",()=>{
            if(!active)return;
            if(cancelledPointer!==null||gesture&&(gesture.type!=="range"||gesture.field!==f)){sync();return;}
            const value=quantize(f,Number(input.value));
            if(gesture){gesture.r.state[f]=value;schedule(gesture.r);sync();}
            else discrete(active,a=>a[f]=value);
        });
    }
    for(const b of editor.querySelectorAll("[data-step]"))b.addEventListener("click",()=>{
        const f=b.getAttribute("aria-controls").slice(5);
        discrete(active,a=>a[f]=quantize(f,a[f]+Number(b.dataset.step)*LIMIT[f][2]));
    });
    function updatePointer(e) {
        const g=gesture;if(!g||e.pointerId!==g.id)return;
        if(g.type==="photo") {
            if(!g.rect.width||!g.rect.height)return;
            g.r.state.dx=e.clientX===g.startX?g.start.dx:quantize("dx",g.start.dx+(e.clientX-g.startX)/g.rect.width);
            g.r.state.dy=e.clientY===g.startY?g.start.dy:quantize("dy",g.start.dy+(e.clientY-g.startY)/g.rect.height);
            schedule(g.r);sync();
        } else if(g.type==="guide") {
            if(!g.rect.width||!g.rect.height)return;
            if(g.axis==="h")guideY[g.index]=Math.max(0,Math.min(1,g.y[g.index]+(e.clientY-g.startY)/g.rect.height));
            else guideX=Math.max(0,Math.min(1,g.x+(e.clientX-g.startX)/g.rect.width));
            updateGuides();
        }
    }
    window.addEventListener("pointermove",updatePointer,true);
    window.addEventListener("pointerup",e=>{
        if(gesture?.id===e.pointerId){updatePointer(e);finish();}
        if(cancelledPointer===e.pointerId)cancelledPointer=null;
    },true);
    window.addEventListener("pointercancel",e=>{if(gesture?.id===e.pointerId)finish(true);cancelledPointer=null;},true);
    window.addEventListener("lostpointercapture",e=>{if(gesture?.id===e.pointerId)finish(true);},true);
    window.addEventListener("blur",()=>finish(true));
    document.addEventListener("keydown",e=>{if(e.key==="Escape"&&gesture){e.preventDefault();finish(true);}else if(!gesture)cancelledPointer=null;});
    byId("live-guides").addEventListener("change",e=>{if(gesture)finish(true);guideVisible=e.target.checked;updateGuides();});
    byId("live-undo").addEventListener("click",()=>{
        if(!active||gesture||!active.history.length)return;
        active.state=active.history.pop();schedule(active);persist();message="";error=false;sync();
    });
    byId("live-reset").addEventListener("click",()=>discrete(active,a=>Object.assign(a,active.initial)));
    byId("live-discard").addEventListener("click",()=>{
        if(!active?.conflict)return;
        delete drafts[active.key];active.conflict=false;active.state=copy(active.saved);active.history=[];delete active.pendingSnapshot;
        schedule(active);persist();sync();
    });
    function outstanding() {
        persist();
        return Object.values(drafts).filter(d=>!equal(d.state,d.saved));
    }
    async function transmit(action) {
        if(pending)return;
        finish(true);
        const selected=action==="save"?[active].filter(Boolean):[...records.values()].filter(r=>model.dates.includes(r.date));
        const sentActive=active;
        const target=action==="save"?status:exportStatus;
        target.classList.remove("error");
        if(selected.some(r=>r.conflict)){target.textContent="Сначала устраните конфликт черновика.";return;}
        const all=outstanding();
        const chosen=action==="save"?all.filter(d=>keyOf(d)===active?.key):all.filter(d=>model.dates.includes(d.date));
        const changes=chosen.map(d=>({date:d.date,slide:d.slide,index:d.index,token:d.token,alignment:copy(d.state)}));
        if(action==="save"&&!changes.length)return;
        const sent=new Map(changes.map(d=>[keyOf(d),d]));
        const form=new URLSearchParams({csrf:model.csrf,action,revision:model.revision,changes:JSON.stringify(changes),date:model.date,compare:model.compare});
        // If navigation interrupts a request after it was committed, a later
        // page can reconcile its acknowledged state while retaining newer edits.
        for(const [key,item] of sent) {
            const r=records.get(key);
            if(r)r.pendingSnapshot=copy(item.alignment);
            else if(drafts[key])drafts[key].pending=copy(item.alignment);
        }
        persist();
        pending=true;message="";error=false;target.textContent="Сохранение…";sync();exportForm.querySelector("button").disabled=true;
        try {
            const response=await fetch(model.endpoint,{method:"POST",body:form,credentials:"same-origin",cache:"no-store"});
            if(!response.ok)throw Error(response.status===409?"Данные изменились. Откройте актуальное состояние; черновик сохранён.":"Не удалось сохранить. Повторите попытку.");
            const result=await response.json();
            if(result.changes.length!==changes.length)throw Error("Не получено подтверждение всех изменений.");
            for(const ack of result.changes) {
                const key=keyOf(ack), original=sent.get(key);
                if(!original||!equal(ack.alignment,original.alignment))throw Error("Получено неверное подтверждение.");
            }
            model.revision=result.revision;
            for(const ack of result.changes) {
                const key=keyOf(ack), r=records.get(key), draft=drafts[key];
                if(r){r.saved=copy(ack.alignment);r.token=ack.token;delete r.pendingSnapshot;remember(r);}
                else if(draft){draft.saved=copy(ack.alignment);draft.token=ack.token;delete draft.pending;}
            }
            persist();
            if(result.version) {
                const v=result.version, row=document.createElement("div"), head=document.createElement("div");
                row.style.cssText="border-top:1px solid var(--line);padding:10px 0";head.className="row";
                const label=document.createElement("strong");label.textContent=v.dates.join(" → ");
                const stamp=document.createElement("span");stamp.className="muted";stamp.textContent=v.created.slice(0,10)+" · "+v.slides.length+" слайдов";
                head.append(label,stamp);
                if(model.can_download){const a=document.createElement("a");a.className="button";a.href=model.version_base+v.id;a.textContent="Скачать PDF";head.append(a);}
                row.append(head);const links=document.createElement("div");links.className="row";
                for(const s of v.slides){const a=document.createElement("a");a.href=model.version_base+v.id+"/"+s.slide;a.target="_blank";a.rel="noopener";a.textContent="Слайд "+s.slide;links.append(a);}
                row.append(links);byId("live-no-versions")?.remove();const versions=byId("live-versions");versions.insertBefore(row,versions.children[1]||null);
                exportStatus.textContent="Новая версия сохранена."+ (outstanding().length?" Есть более новые несохранённые изменения.":"");
            }
            if(active===sentActive)message=action==="save"?"Получено подтверждение записи.":"";
        } catch(e) {
            if(action==="export"||active===sentActive){error=true;message=e.message;target.textContent=e.message;target.classList.add("error");}
            else {exportStatus.textContent=e.message;exportStatus.classList.add("error");}
        }
        finally {pending=false;sync();exportForm.querySelector("button").disabled=!!gesture;}
    }
    byId("live-save-position").addEventListener("submit",e=>{e.preventDefault();transmit("save");});
    exportForm.addEventListener("submit",e=>{e.preventDefault();transmit("export");});
    exportForm.querySelector("button").disabled=false;
    window.addEventListener("beforeunload",e=>{
        finish(true);if(pending||outstanding().length){e.preventDefault();e.returnValue="";}
    });
    // Preserve completed local drafts on date/slide/case navigation; no automatic writes.
    document.addEventListener("visibilitychange",()=>{if(document.hidden){finish(true);persist();}});
    persist();
})();
