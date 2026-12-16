/* Local geometry editor for the existing file-backed clinical presentations.
 * State belongs to one project/date/slide/slot/media revision. No image bytes
 * or captions are written to browser storage. The existing server owns JPEGs.
 */
(() => {
    "use strict";
    const byId = id => document.getElementById(id);
    const model = JSON.parse(byId("live-model").textContent);
    const editor = byId("live-editor"), pair = byId("live-pair"), status = byId("live-status");
    const saveReceipt=byId("live-save-receipt");
    const exportForm = byId("live-export"), exportStatus = byId("live-export-status");
    const fields = ["scale", "dx", "dy", "rotation"];
    const inputs = Object.fromEntries(fields.map(f => [f, byId("live-" + f)]));
    const keyOf = x => [x.date, x.slide, x.index].join("/");
    const copy = x => Object.fromEntries(fields.map(f => [f, Number(x[f])]));
    const equal = (a,b) => fields.every(f => a[f] === b[f]);
    const LIMIT = {scale:[.6,1.5,.0125], dx:[-.2,.2,.005], dy:[-.2,.2,.005], rotation:[-12,12,.25]};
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
    let guideY=[.25,.5,.75], guideVisible=false;
    // Distances are integer pixels in the final 1920x1080 slide, NOT screen pixels.
    // The first and middle lines are measured from the left, the third from the right.
    const verticalNames=["Левая · слева", "Средняя · слева", "Правая · справа"];
    const guidePanel=byId("live-guide-panel"), overviewToggle=byId("live-guides-overview");
    const numbered=[];
    for(const date of model.dates){
        const remaining=[...records.values()].filter(r=>r.date===date).sort((a,b)=>a.box[1]-b.box[1]||a.box[0]-b.box[0]);
        while(remaining.length){
            const first=remaining.shift(), row=[first];
            for(let i=0;i<remaining.length;){
                const next=remaining[i];
                if(Math.abs(first.box[1]-next.box[1])<=Math.max(3,Math.min(first.box[3],next.box[3])*.12))row.push(...remaining.splice(i,1));
                else i++;
            }
            row.sort((a,b)=>a.box[0]-b.box[0]||a.index-b.index);numbered.push(...row);
        }
    }
    numbered.forEach((r,i)=>{
        r.number=i+1;r.guideGroup=0;
        r.guideOffsets=[Math.round(r.box[2]*.25),Math.round(r.box[2]*.5),Math.round(r.box[2]*.25)];
        r.guideInputs=[];
    });
    function bounds(items){
        const x=Math.min(...items.map(r=>r.box[0])), y=Math.min(...items.map(r=>r.box[1]));
        return [x,y,Math.max(...items.map(r=>r.box[0]+r.box[2]))-x,Math.max(...items.map(r=>r.box[1]+r.box[3]))-y];
    }
    const boardBounds=numbered.length?bounds(numbered):[0,0,1920,1080];
    const rows=[];
    const remaining=numbered.slice().sort((a,b)=>a.box[1]-b.box[1]||a.box[0]-b.box[0]);
    while(remaining.length){
        const first=remaining.shift(), row=[first];
        for(let i=0;i<remaining.length;){
            const r=remaining[i];
            if(Math.abs(first.box[1]-r.box[1])<=Math.max(3,Math.min(first.box[3],r.box[3])*.12))row.push(...remaining.splice(i,1));
            else i++;
        }
        rows.push({box:bounds(row),layers:[]});
    }
    function positionBox(node,box,container){
        const [x,y,w,h]=box,[cx,cy,cw,ch]=container;
        Object.assign(node.style,{left:(x-cx)/cw*100+"%",top:(y-cy)/ch*100+"%",width:w/cw*100+"%",height:h/ch*100+"%"});
    }
    pair.style.aspectRatio=boardBounds[2]+"/"+boardBounds[3];
    let boardStarted=false, resumeGuides=true;
    function fitBoard(){
        if(editor.hidden||gesture)return;
        // Keep the entire work area (all photos + controls) visible on a desktop screen.
        const extras=editor.getBoundingClientRect().height-pair.getBoundingClientRect().height;
        const height=Math.max(180,Math.min(560,window.innerHeight-extras-18));
        const width=Math.max(1,Math.floor(Math.min(editor.clientWidth-16,height*boardBounds[2]/boardBounds[3])));
        if(pair.style.width!==width+"px")pair.style.width=width+"px";
    }
    new ResizeObserver(fitBoard).observe(editor);
    window.addEventListener("resize",fitBoard);
    function groupMembers(r){return r.guideGroup?numbered.filter(x=>x.guideGroup===r.guideGroup):[r];}
    function guideLimit(r){return Math.min(...groupMembers(r).map(x=>x.box[2]));}
    function clampOffset(value,limit){return Math.max(0,Math.min(limit,Math.round(value)));}
    function setGuideOffset(r,i,value){
        if(!Number.isFinite(value))return;
        const offset=clampOffset(value,guideLimit(r));
        for(const x of groupMembers(r))x.guideOffsets[i]=offset;
        updateGuides(true);
    }
    function setGuideGroup(r,group){
        if(gesture)finish(true);
        if(group===r.guideGroup)return;
        const reference=group?numbered.find(x=>x!==r&&x.guideGroup===group):null;
        const source=(reference||r).guideOffsets.slice();r.guideGroup=group;
        const offsets=source.map(v=>clampOffset(v,guideLimit(r)));
        for(const x of groupMembers(r))x.guideOffsets=offsets.slice();
        updateGuides(true);
    }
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
        exportForm.querySelector("button").disabled=pending||!!gesture;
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
        const changes=numbered.filter(dirty), conflicts=numbered.filter(x=>x.conflict);
        byId("live-save-button").disabled=pending||!!gesture||!!conflicts.length||!changes.length||changes.some(x=>!x.image);
        for(const x of numbered){
            if(x.figure){
                x.figure.classList.toggle("is-active",x===r);
                x.figure.classList.toggle("has-draft",dirty(x));
                x.figure.classList.toggle("has-conflict",x.conflict);
            }
            if(x.card)x.card.classList.toggle("is-active",x===r);
            if(x.selectButton)x.selectButton.setAttribute("aria-pressed",String(x===r));
        }
        const pendingText=pending?"Сохранение… ":"";
        const text=conflicts.length?"Конфликт фото "+conflicts.map(x=>x.number).join(", ")+". Выберите фото и устраните конфликт.":
            !r.image?"Загрузка фотографии…":changes.length?"Есть несохранённые изменения: фото "+changes.map(x=>x.number).join(", ")+".":"Положения сохранены.";
        status.textContent=pendingText+(message?message+" ":"")+text+(storageFailed?" Черновик сохранён только до ухода со страницы.":"");
        status.classList.toggle("error",error||!!conflicts.length);
    }
    function finish(cancel=false) {
        if(!gesture)return;
        const g=gesture;gesture=null;
        if(cancel) {
            if(g.type==="guide"){guideY=g.y;for(const [r,offsets] of g.offsets)r.guideOffsets=offsets;updateGuides(true);}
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
    function updateGuides(forceInputs=false) {
        for(const row of rows)for(const layer of row.layers){
            layer.hidden=!guideVisible;
            for(const line of layer.querySelectorAll("[data-guide-index]"))
                line.style.top=guideY[Number(line.dataset.guideIndex)]*100+"%";
        }
        guidePanel.hidden=!guideVisible;
        overviewToggle.checked=guideVisible;byId("live-guides").checked=guideVisible;
        for(const r of numbered){
            for(const layer of [r.overviewGuides,r.frameGuides]){
                if(!layer)continue;
                layer.hidden=!guideVisible;
                for(const line of layer.querySelectorAll("[data-guide-axis]")){
                    const i=Number(line.dataset.guideIndex);
                    if(line.dataset.guideAxis==="h")line.style.top=guideY[i]*100+"%";
                    else {
                        const offset=r.guideOffsets[i], w=r.box[2];
                        line.style.left=(i===2?w-offset:offset)/w*100+"%";
                        line.title=verticalNames[i]+": "+offset+" пикс.";
                        line.setAttribute("aria-label","Фото "+r.number+" · "+line.title);
                    }
                }
            }
            for(const [i,input] of r.guideInputs.entries()){
                input.max=String(guideLimit(r));
                if(forceInputs||document.activeElement!==input||gesture)input.value=String(r.guideOffsets[i]);
            }
            if(r.guideGroupSelect)r.guideGroupSelect.value=String(r.guideGroup);
        }
    }

    function startPointer(e,type,r,extra={}) {
        if(gesture||!e.isPrimary||e.button!==0){e.preventDefault();return false;}
        cancelledPointer=null;message="";error=false;
        gesture={id:e.pointerId,type,r,start:r?copy(r.state):null,target:e.currentTarget,
            startX:e.clientX,startY:e.clientY,...extra};
        sync();return true;
    }
    function capture(e) {e.currentTarget.setPointerCapture(e.pointerId);}
    function makeFrame(r){
        const fig=document.createElement("figure");fig.className="live-frame";fig.dataset.photoNumber=String(r.number);
        positionBox(fig,r.box,boardBounds);r.figure=fig;
        const inner=document.createElement("div");inner.className="frame-inner";
        const [, ,w,h]=r.box, canvas=document.createElement("canvas");
        canvas.width=w;canvas.height=h;canvas.tabIndex=0;
        canvas.setAttribute("aria-label","Фото "+r.number+" · "+r.date+" · позиция "+r.index);
        r.frame=canvas;inner.append(canvas);
        canvas.addEventListener("dragstart",e=>e.preventDefault());
        canvas.addEventListener("focus",()=>{if(!gesture&&active!==r)choose(r);});
        canvas.addEventListener("pointerdown",e=>{
            if(gesture||!e.isPrimary||e.button!==0)return;
            if(active!==r)choose(r);
            if(!r.image||r.conflict)return;
            const rect=canvas.getBoundingClientRect();
            if(startPointer(e,"photo",r,{rect})){e.preventDefault();capture(e);}
        });
        const badge=document.createElement("button");badge.type="button";badge.className="guide-photo-number board-photo-number";
        badge.textContent=String(r.number);badge.title="Редактировать фото "+r.number+" · "+r.date+" · позиция "+r.index;
        badge.setAttribute("aria-label",badge.title);r.selectButton=badge;badge.addEventListener("click",()=>choose(r));
        r.frameGuides=makeGuides(r,canvas,true);inner.append(r.frameGuides,badge);fig.append(inner);
        schedule(r);return fig;
    }
    function makeHorizontalRow(row,root,container){
        const layer=document.createElement("div");layer.className="row-guides";
        positionBox(layer,row.box,container);row.layers.push(layer);root.append(layer);
        guideY.forEach((_,index)=>{
            const line=document.createElement("div");line.className="guide-h";
            const handle=document.createElement("div");handle.className="guide-handle guide-handle-h";
            handle.style.left=(12+index*20)+"px";
            for(const node of [line,handle]){
                node.dataset.guideIndex=String(index);node.title="Горизонтальная направляющая "+(index+1);
                node.setAttribute("aria-label",node.title);
                node.addEventListener("pointerdown",e=>{
                    e.preventDefault();e.stopPropagation();
                    if(startPointer(e,"guide",null,{axis:"h",index,y:guideY.slice(),offsets:[],rect:layer.getBoundingClientRect()}))capture(e);
                });
                layer.append(node);
            }
        });
    }
    function makeGuides(r,canvas,horizontal){
        const guides=document.createElement("div");guides.className="guides";guides.dataset.photoNumber=String(r.number);
        // Independent handles at different heights/widths keep coincident lines selectable.
        const addGuide=(axis,index)=>{
            const label=axis==="h"?"Горизонтальная направляющая "+(index+1):"Вертикальная направляющая "+(index+1);
            const line=document.createElement("div");line.className="guide-"+axis;
            const handle=document.createElement("div");handle.className="guide-handle guide-handle-"+axis;
            handle.style.top=(horizontal?25+index*20:25+index*17)+"px";
            for(const node of [line,handle]){
                node.dataset.guideAxis=axis;node.dataset.guideIndex=String(index);
                node.setAttribute("aria-label",label);node.title=label;
                node.addEventListener("pointerdown",e=>{
                    e.preventDefault();e.stopPropagation();
                    const members=axis==="v"?groupMembers(r):[];
                    const offsets=members.map(x=>[x,x.guideOffsets.slice()]);
                    if(startPointer(e,"guide",r,{axis,index,x:r.guideOffsets[index],y:guideY.slice(),offsets,rect:canvas.getBoundingClientRect()}))capture(e);
                });
                guides.append(node);
            }
        };
        
        verticalNames.forEach((_,index)=>addGuide("v",index));
        return guides;
    }
    function addOverviewGuides(r){
        const [x,y,w,h]=r.box;
        const wrap=document.createElement("div");wrap.className="overview-guides";
        Object.assign(wrap.style,{left:x/1920*100+"%",top:y/1080*100+"%",width:w/1920*100+"%",height:h/1080*100+"%"});
        r.overviewGuides=makeGuides(r,wrap,false);
        const number=document.createElement("button");number.type="button";number.className="guide-photo-number";
        number.textContent=String(r.number);number.title="Редактировать фото "+r.number+" · "+r.date+" · позиция "+r.index;
        number.setAttribute("aria-label",number.title);number.addEventListener("click",()=>choose(r,true));
        r.overviewGuides.append(number);wrap.append(r.overviewGuides);document.querySelector(".preview-shell").append(wrap);
        const card=document.createElement("div");card.className="guide-card";card.dataset.photoNumber=String(r.number);r.card=card;
        const title=document.createElement("div");title.className="guide-card-title";
        const edit=document.createElement("button");edit.type="button";edit.textContent="Фото "+r.number;edit.title="Редактировать фото "+r.number;edit.addEventListener("click",()=>choose(r));
        const date=document.createElement("span");date.className="muted";date.textContent=model.dates.length>1?r.date:"";
        title.append(edit,date);card.append(title);
        const groupLabel=document.createElement("label");groupLabel.textContent="Синхронизация";groupLabel.className="guide-group-label";
        const select=document.createElement("select");r.guideGroupSelect=select;select.setAttribute("aria-label","Синхронизация фото "+r.number);
        for(let i=0;i<=numbered.length;i++){
            const option=document.createElement("option");option.value=String(i);option.textContent=i?"Группа "+i:"Отдельно";select.append(option);
        }
        select.addEventListener("change",()=>setGuideGroup(r,Number(select.value)));
        groupLabel.append(select);title.append(groupLabel);
        const inputs=document.createElement("div");inputs.className="guide-offsets";
        ["Слева", "Средняя", "Справа"].forEach((label,i)=>{
            const l=document.createElement("label");l.textContent=label;
            const input=document.createElement("input");input.type="number";input.min="0";input.step="1";input.inputMode="numeric";
            input.setAttribute("aria-label","Фото "+r.number+" · "+verticalNames[i]+" (пикс.)");input.title=verticalNames[i]+" (пикс.)";
            input.value=String(r.guideOffsets[i]);r.guideInputs.push(input);
            input.addEventListener("change",()=>{
                if(gesture)finish(true);
                if(input.value.trim()!=="")setGuideOffset(r,i,Number(input.value));
                input.value=String(r.guideOffsets[i]);
            });
            l.append(input);inputs.append(l);
        });
        card.append(inputs);byId("live-guide-cards").append(card);
    }
    function choose(r,scroll=false){
        if(!r)return;
        finish(true);
        const reopening=editor.hidden, changed=active!==r;active=r;message="";error=false;
        saveReceipt.hidden=true;editor.hidden=false;
        if(!boardStarted){
            boardStarted=true;
            for(const item of numbered)pair.append(makeFrame(item));
            for(const row of rows)makeHorizontalRow(row,pair,boardBounds);
            guideVisible=true;
        }else if(reopening)guideVisible=resumeGuides;
        byId("live-position").textContent="фото "+r.number+" · "+r.date;
        const missing=model.dates.filter(date=>!records.has(keyOf({date,slide:r.slide,index:r.index})));
        const missingNote=byId("live-missing");
        missingNote.hidden=!missing.length;
        missingNote.textContent=missing.length?"Фото этого ракурса отсутствует: "+missing.join(", "):"";
        if(changed||reopening)byId("live-confirm").checked=false;
        updateGuides();sync();fitBoard();
        if(scroll)editor.scrollIntoView({block:"start",behavior:"instant"});
    }
    function showSaveReceipt(count){
        // Only a fully acknowledged, current save may close the workspace.
        // Never interrupt a gesture or hide changes made while the request was pending.
        if(gesture||numbered.some(r=>dirty(r)||r.conflict))return;
        resumeGuides=guideVisible;guideVisible=false;
        updateGuides();flush();
        editor.hidden=true;byId("live-confirm").checked=false;
        byId("live-save-receipt-count").textContent="Сохранено фото: "+count+".";
        saveReceipt.hidden=false;
        byId("live-save-receipt-status").focus({preventScroll:true});
        saveReceipt.scrollIntoView({block:"start",behavior:"instant"});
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
    for(const r of numbered)addOverviewGuides(r);
    for(const row of rows)makeHorizontalRow(row,document.querySelector(".preview-shell"),[0,0,1920,1080]);
    byId("live-guide-overview-row").hidden=!numbered.length;
    for(const id of ["live-open-workspace","live-reopen-workspace"])
        byId(id).addEventListener("click",()=>choose(active||numbered.find(r=>r.date===model.date)||numbered[0],true));
    updateGuides();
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
            else {
                const delta=(e.clientX-g.startX)/g.rect.width*g.r.box[2]*(g.index===2?-1:1);
                setGuideOffset(g.r,g.index,g.x+delta);return;
            }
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
    for(const toggle of [byId("live-guides"),overviewToggle])toggle.addEventListener("change",e=>{
        const enabled=e.target.checked;
        if(gesture)finish(true);
        if(enabled&&editor.hidden&&numbered.length)choose(active||numbered.find(r=>r.date===model.date)||numbered[0],true);
        guideVisible=enabled;updateGuides();fitBoard();
    });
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
        const selected=numbered;
        const sentActive=active;
        const target=action==="save"?status:exportStatus;
        target.classList.remove("error");
        if(selected.some(r=>r.conflict)){target.textContent="Сначала устраните конфликт черновика.";return;}
        const all=outstanding();
        const chosen=action==="save"?all.filter(d=>records.has(keyOf(d))):all.filter(d=>model.dates.includes(d.date));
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
            if(!Array.isArray(result.changes)||result.changes.length!==changes.length||typeof result.revision!=="string"||!result.revision)
                throw Error("Не получено подтверждение всех изменений.");
            const acknowledged=new Set();
            for(const ack of result.changes) {
                const key=keyOf(ack), original=sent.get(key);
                if(!original||acknowledged.has(key)||typeof ack.token!=="string"||!ack.token||!ack.alignment||!equal(ack.alignment,original.alignment))
                    throw Error("Получено неверное подтверждение.");
                acknowledged.add(key);
            }
            model.revision=result.revision;
            const slideRevision=byId("slide-add-revision");if(slideRevision)slideRevision.value=result.revision;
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
                for(const s of v.slides){const a=document.createElement("a");a.href=model.version_base+v.id+"/"+s.slide;a.target="_blank";a.rel="noopener";a.textContent="Слайд "+(s.number??s.slide)+(s.title?" · "+s.title:"");links.append(a);}
                row.append(links);byId("live-no-versions")?.remove();const versions=byId("live-versions");versions.insertBefore(row,versions.children[1]||null);
                exportStatus.textContent="Новая версия сохранена."+ (outstanding().length?" Есть более новые несохранённые изменения.":"");
            }
            if(action==="save"){
                message="Сохранены изменения: "+changes.length+".";
                showSaveReceipt(changes.length);
            }else if(active===sentActive)message="";
        } catch(e) {
            if(action==="save"||action==="export"||active===sentActive){error=true;message=e.message;target.textContent=e.message;target.classList.add("error");}
            else {exportStatus.textContent=e.message;exportStatus.classList.add("error");}
        }
        finally {pending=false;sync();exportForm.querySelector("button").disabled=!!gesture;}
    }
    byId("live-save-position").addEventListener("submit",e=>{e.preventDefault();if(byId("live-confirm").checked)transmit("save");});
    exportForm.addEventListener("submit",e=>{e.preventDefault();transmit("export");});
    exportForm.querySelector("button").disabled=false;
    window.addEventListener("beforeunload",e=>{
        finish(true);if(pending||outstanding().length){e.preventDefault();e.returnValue="";}
    });
    // Preserve completed local drafts on date/slide/case navigation; no automatic writes.
    document.addEventListener("visibilitychange",()=>{if(document.hidden){finish(true);persist();}});
    persist();
})();
