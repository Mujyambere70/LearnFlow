(() => {
    const $=id=>document.getElementById(id), cache=window.flowCache;
    const root=document.documentElement;
    if (!cache) {
        $('info').textContent=$('info').dataset.storage;
        $('prepare').disabled=true;
        return;
    }
    root.dataset.theme=localStorage.theme || (matchMedia('(prefers-color-scheme: dark)').matches?'dark':'light');
    let data=cache.read(), note, card, problem;
    const t=k=>data?.labels[k]||k;
    let conflict;
    window.addEventListener('flow-conflict', e=>{conflict=e.detail;});
    function recovery() {
        const host=$('blocked');
        if (!host) return;
        const blocked=cache.changes().filter(x=>x._blocked);
        $('recovery').hidden=!blocked.length;
        host.replaceChildren();
        for (const change of blocked) {
            const row=document.createElement('div');
            row.className='row';
            const title=document.createElement('strong');
            title.textContent=change.title||change.problem||t('Flashcards');
            row.append(title);
            if(change.kind!=='card'){
                const content=document.createElement('textarea');
                content.readOnly=true;
                content.setAttribute('aria-label',t('Review')+' '+title.textContent);
                content.value=change.body||change.source;
                row.append(content);
            }
            if(change.kind==='note'){
                const copy=document.createElement('button');
                copy.textContent=t('Save a separate copy');
                copy.onclick=()=>{
                    if(!cache.changes().some(x=>x.op===change.op))return recovery();
                    const id=crypto.randomUUID().replaceAll('-','');
                    if(!enqueue({kind:'note',id,title:change.title,body:change.body,newNote:'yes',revision:'0'}))return;
                    cache.discard(change.op);
                    listNotes();
                    if(note?.id===change.id){$('notes').value=id;openNote();}
                    status('Saved');
                };
                row.append(copy);
            }
            const remove=document.createElement('button');
            remove.className='quiet';
            remove.textContent=t('Remove');
            remove.onclick=()=>{
                if(!confirm(t('Discard this change?')))return;
                const selected=note?.id===change.id;
                cache.discard(change.op);
                listNotes();
                if(selected)openNote();
                showCard();status();
            };
            row.append(remove);host.append(row);
        }
    }
    function status(message='Ready') {
        recovery();
        if(conflict && message==='Ready')message='This note changed on another device. Both versions were saved.';
        $('info').textContent=t(message)+' · '+t('Pending changes')+': '+cache.keys().length;
    }
    function select(id,items) {
        const prior=$(id).value;
        $(id).replaceChildren(...items.map(([value,title])=>new Option(title,value)));
        if (items.some(([v])=>v===prior)) $(id).value=prior;
    }
    function listNotes() {
        const notes=new Map(data.notes.map(n=>[n.id,n.title]));
        for(const n of cache.changes()) if(n.kind==='note') notes.set(n.id,n.title);
        select('notes',[['',t('New note')],...notes]);
    }
    function openNote() {
        note=cache.changes().find(n=>n.kind==='note'&&n.id===$('notes').value)
            ||data.notes.find(n=>n.id===$('notes').value);
        $('title').value=note?.title||'';
        $('body').value=note?.body||'';
    }
    function showCard() {
        const done=new Set(cache.changes().filter(x=>x.kind==='card').map(x=>x.id));
        const list=data.cards.filter(c=>c.deck===$('decks').value&&!done.has(c.id));
        const due=list.filter(c=>c.due<=Date.now()/1000);
        card=due[0]||list[0];
        $('due').textContent=t('Due')+' · '+due.length;
        $('front').textContent=card?.front||t('No records');
        $('back').textContent=card?.back||'';
        $('reveal').open=false;
        $('reveal').hidden=!card;
        $('grades').hidden=!due.length;
    }
    function openProblem() {
        problem=data.problems.find(p=>p.slug===$('problems').value);
        $('run').disabled = $('source').disabled = !problem;
        if (!problem) {
            $('task').textContent=t('No records');
            $('source').value=$('result').textContent='';
            return;
        }
        $('task').textContent=problem.task;
        $('source').value=cache.draft(problem.slug)??problem.starter;
        $('result').textContent='';
    }
    function refreshLists() {
        root.lang=data.lang;
        root.dir=data.lang==='ar'?'rtl':'ltr';
        for(const el of document.querySelectorAll('[data-label]')){
            el.dataset.key ||= el.textContent;
            el.textContent=t(el.dataset.key);
        }
        listNotes();
        select('decks',[...new Map(data.cards.map(c=>[c.deck,c.title]))]);
        select('problems',data.problems.map(p=>[p.slug,p.title]));
        const fresh=data.problems.find(p=>p.slug===$('problems').value);
        if (!problem || fresh?.slug!==problem.slug || fresh?.revision!==problem.revision) openProblem();
    }
    function render() {
        data=cache.read();
        if (!data) { $('tools').hidden=true; $('setup').hidden=false; return; }
        $('setup').hidden=true;
        $('tools').hidden=false;
        refreshLists();
        openNote(); showCard(); status();
    }
    async function sync(refresh=true) {
        try {
            if(refresh) await cache.sync(refresh==='manual');
            data=cache.read();
            if (!data) { $('tools').hidden=true; $('setup').hidden=false; return; }
            refreshLists();
            if (note?.id) {
                const id=conflict?.id===note.id ? conflict.copy : note.id;
                const updated=data.notes.find(n=>n.id===id);
                // Only advance the revision when the visible text matches the
                // saved version. Never overwrite an unseen remote edit.
                if(updated && updated.body===note.body &&
                        (updated.title===note.title || id!==note.id)){
                    if ($('title').value===note.title) $('title').value=updated.title;
                    note=updated;
                    $('notes').value=id;
                }
            }
            showCard(); status();
        } catch { status('Try again'); }
    }
    $('prepare').onclick=async()=>{
        $('prepare').disabled=true;
        try {
            status('Offline copy');
            await navigator.serviceWorker.register('/sw.js');
            await Promise.race([navigator.serviceWorker.ready,new Promise((_,reject)=>setTimeout(reject,90000))]);
            await cache.refresh();
            render();
        } catch {status('Check failed. Try again.');}
        finally {$('prepare').disabled=false;}
    };
    $('notes').onchange=()=>{conflict=null;openNote();status();};
    $('decks').onchange=showCard;
    $('problems').onchange=openProblem;
    $('sync').onclick=()=>sync('manual');
    $('remove').onclick=()=>{if (!cache.keys().length||confirm(t('Pending changes')+' · '+t('Remove')+'?')){cache.clear();location.reload();}};
    function enqueue(change) {
        try {cache.add(change);status('Saved');}
        catch {status('Check failed. Try again.');return false;}
        if(navigator.onLine) sync();
        return true;
    }
    $('save').onclick=()=>{
        if(!$('title').value.trim()||!$('body').value.trim()) return status('Try again');
        const change={kind:'note',id:note?.id||crypto.randomUUID().replaceAll('-',''),
            title:$('title').value,body:$('body').value,revision:String(note?.revision||0)};
        if (!note || note.newNote) change.newNote='yes';
        if (!enqueue(change)) return;
        listNotes();
        $('notes').value=change.id;
        note=change;
    };
    $('grades').onclick=e=>{
        if(!card||!e.target.value)return;
        enqueue({kind:'card',id:card.id,card:card.id,deck:card.deck,grade:e.target.value,due:String(card.due)});
        showCard();
    };
    $('source').oninput=()=>{
        try {cache.saveDraft(problem.slug,$('source').value);}
        catch {status('Check failed. Try again.');}
    };
    $('run').onclick=async()=>{
        const source=$('source').value, out=$('result'), p=problem;
        $('run').disabled=$('problems').disabled=true;
        out.textContent='…';
        out.focus();
        out.scrollIntoView({block:'center'});
        try {
            const r=await window.runPractice(source,{mode:p.mode,tests:p.testJSON,busy:'…'},out,$('workspace').dataset.frame);
            if (p !== problem) return;
            if(r.type==='timeout'){out.textContent=t('Stopped after five seconds');return;}
            if(r.type!=='done') throw Error();
            const passed=r.results.map(row=>row[0]);
            out.textContent=passed.filter(Boolean).length+' / '+passed.length+' · '+r.ms+' ms\n'+
                r.results.map(([ok,actual,expected],i)=>(i+1)+(ok?' ✓ ':' ✗ ')+actual+' → '+expected).join('\n');
            if(source.trim() && source.trim()!==p.starter.trim()) {
                const queued=enqueue({kind:'code',problem:p.slug,source,revision:p.revision,passed,ms:r.ms});
                out.textContent += '\n'+t(queued?'Pending changes':'Check failed. Try again.');
            }
        } catch {out.textContent=t('Check failed. Try again.');}
        finally {
            $('run').disabled=!problem;
            $('problems').disabled=false;
            if(document.activeElement===out) out.scrollIntoView({block:'start'});
        }
    };
    function checkAccess() {
        // Losing the network is not evidence that a session ended.
        if (!data || !navigator.onLine || document.hidden) return;
        if (!cache.read()) return location.reload();
        cache.checkSession().catch(()=>{});
    }
    window.addEventListener('flow-signed-out',()=>{
        if (!data) return;
        data = note = card = problem = null;
        $('tools').replaceChildren();
        location.reload();
    });
    window.addEventListener('online',checkAccess);
    document.addEventListener('visibilitychange',checkAccess);
    window.addEventListener('flow-sync',()=>sync(false));
    window.addEventListener('storage',e=>{if((!e.key || e.key.startsWith('lf4:snapshot')) && !cache.read())location.reload();});
    window.addEventListener('pageshow',()=>{if(data&&!cache.read())location.reload();});
    // Never hold the local workspace behind a slow or unreachable server.
    render();
    if (data && navigator.onLine) sync();
})();
