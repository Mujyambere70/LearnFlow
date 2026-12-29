(() => {
    const $=id=>document.getElementById(id), cache=window.flowCache;
    const root=document.documentElement;
    root.dataset.theme=localStorage.theme || (matchMedia('(prefers-color-scheme: dark)').matches?'dark':'light');
    let data=cache.read(), note, card, problem;
    const t=k=>data?.labels[k]||k;
    function status(message='Ready') {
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
    function render() {
        data=cache.read();
        if (!data) { $('tools').hidden=true; $('setup').hidden=false; return; }
        root.lang=data.lang;
        root.dir=data.lang==='ar'?'rtl':'ltr';
        for(const el of document.querySelectorAll('[data-label]')){
            el.dataset.key ||= el.textContent;
            el.textContent=t(el.dataset.key);
        }
        $('setup').hidden=true;
        $('tools').hidden=false;
        listNotes();
        select('decks',[...new Map(data.cards.map(c=>[c.deck,c.title]))]);
        select('problems',data.problems.map(p=>[p.slug,p.title]));
        openNote(); showCard(); openProblem(); status();
    }
    async function sync(refresh=true) {
        try {
            if(refresh) await cache.sync();
            data=cache.read();
            if (!data) { $('tools').hidden=true; $('setup').hidden=false; return; }
            listNotes();
            if (note?.id) note=data.notes.find(n=>n.id===note.id)||note;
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
    $('notes').onchange=openNote;
    $('decks').onchange=showCard;
    $('problems').onchange=openProblem;
    $('sync').onclick=sync;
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
            $('run').disabled=$('problems').disabled=false;
            if(document.activeElement===out) out.scrollIntoView({block:'start'});
        }
    };
    window.addEventListener('flow-sync',()=>sync(false));
    window.addEventListener('storage',e=>{if((!e.key || e.key.startsWith('lf4:snapshot')) && !cache.read())location.reload();});
    window.addEventListener('pageshow',()=>{if(data&&!cache.read())location.reload();});
    if (data && navigator.onLine) cache.sync().catch(()=>{}).finally(render);
    else render();
})();
