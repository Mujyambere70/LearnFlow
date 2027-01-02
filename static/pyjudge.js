(() => {
    const $ = id => document.getElementById(id);
    const ui = $('ide').dataset, editor = $('source'), output = $('console');
    const tests = JSON.parse(ui.tests);
    const buttons = [...document.querySelectorAll('.actions button')];
    $('download-python')?.addEventListener('click', () => {
        const link = document.createElement('a');
        link.href = URL.createObjectURL(new Blob([editor.value], {type:'text/plain;charset=utf-8'}));
        link.download = ui.slug + '.py';
        link.click();
        setTimeout(() => URL.revokeObjectURL(link.href), 30000);
    });
    let escapeTab = false;
    function lines() {
        $('lines').textContent = editor.value.split('\n').map((_,i)=>i+1).join('\n');
        $('lines').scrollTop = editor.scrollTop;
    }
    editor.oninput = lines;
    editor.onscroll = () => { $('lines').scrollTop = editor.scrollTop; };
    editor.onkeydown = e => {
        if (e.key === 'Tab' && !escapeTab && !e.ctrlKey && !e.metaKey && !e.altKey) {
            const start = editor.selectionStart, end = editor.selectionEnd;
            if (start !== end) {
                e.preventDefault();
                const left = editor.value.slice(0,start).lastIndexOf('\n') + 1;
                const block = editor.value.slice(left,end);
                const changed = e.shiftKey ? block.replace(/^(?: {1,4}|\t)/gm,'') :
                    block.replace(/^(?=[\s\S])/gm,'    ');
                editor.setRangeText(changed,left,end,'select');
                editor.dispatchEvent(new Event('input'));
            } else if (!e.shiftKey) {
                e.preventDefault();
                editor.setRangeText('    ',start,end,'end');
                editor.dispatchEvent(new Event('input'));
            }
        }
        escapeTab = e.key === 'Escape';
    };
    lines();
    // Opening a saved submission must always show the original code. Restoring
    // a device draft is explicit, even when offline practice saved a newer one.
    const drafts = $('draft-tools');
    if (window.flowCache) {
        const cache = window.flowCache;
        const notice = drafts.querySelector('[role=status]');
        let baseline = editor.value;
        function refreshDraft() {
            const draft = cache.draft(ui.slug);
            $('draft-load').hidden = draft === null || draft === editor.value;
            $('draft-remove').hidden = draft === null;
        }
        function changeDraft(source) {
            try {
                cache.saveDraft(ui.slug,source);
                if (source !== null) baseline = source;
                refreshDraft();
                notice.textContent = source === null ? '' : ui.saved;
            } catch { notice.textContent = drafts.dataset.error; }
        }
        $('draft-save').onclick = () => {
            const prior = cache.draft(ui.slug);
            if (prior !== null && prior !== editor.value && prior !== baseline &&
                !confirm(drafts.dataset.discard)) return;
            changeDraft(editor.value);
        };
        $('draft-load').onclick = () => {
            const source = cache.draft(ui.slug);
            if (editor.readOnly || source === null || source.length > editor.maxLength) return;
            if (editor.value !== baseline && !confirm(drafts.dataset.discard)) return;
            editor.value = baseline = source;
            lines();
            refreshDraft();
            $('practice-result').hidden = true;
            $('console').textContent = ui.ready;
            $('feedback').textContent = '';
            notice.textContent = '';
            editor.focus();
        };
        $('draft-remove').onclick = () => {
            if (confirm(drafts.dataset.discard)) changeDraft(null);
        };
        editor.addEventListener('input', () => {notice.textContent='';refreshDraft();});
        window.addEventListener('storage', () => {notice.textContent='';refreshDraft();});
        window.addEventListener('pageshow',refreshDraft);
        refreshDraft();
        drafts.hidden = false;
    }
    async function post(action,body) {
        const headers = {'X-CSRF-Token':ui.token};
        if (typeof body==='string') headers['Content-Type']='application/json';
        const controller = new AbortController();
        const timer = setTimeout(()=>controller.abort(),30000);
        try {
            const r = await fetch('/api/code/'+action,{method:'POST',headers,body,signal:controller.signal});
            if (r.redirected || !r.ok) throw Error(String(r.redirected ? 401 : r.status));
            return await r.json();
        } finally {
            clearTimeout(timer);
        }
    }
    async function check(action) {
        const summary = $('practice-result');
        const score = $('practice-score'), message = $('practice-message');
        const show = () => {
            summary.focus({preventScroll:true});
            summary.scrollIntoView({block:'center',behavior:'instant'});
        };
        const receipt = $('saved-code');
        if (receipt) receipt.hidden = true;
        summary.hidden = false;
        summary.dataset.state = 'busy';
        score.textContent = ui.busy;
        message.textContent = '';
        show();
        let saving = false;
        const source = editor.value, problem = ui.slug;
        buttons.forEach(b => b.disabled=true);
        editor.readOnly = true;
        output.textContent = '…';
        try {
            const report = await post('review',new URLSearchParams({csrf:ui.token,source,problem}));
            $('feedback').textContent = [ui.complexity+' · '+(report.complexity??'–'),
                ...report.issues.map(([label,line,name])=>[line,label,name].join(' '))].join('\n');
            output.textContent = report.valid ? ui.ready || '✓' : ui.failed;
            if (action==='review' || !report.valid) {
                score.textContent = output.textContent;
                message.textContent = $('feedback').textContent.split('\n').slice(0,2).join(' · ');
                return;
            }
            if (action==='send' && report.starter) {
                score.textContent = output.textContent = summary.dataset.starter;
                return;
            }
            score.textContent = ui.loading;
            output.textContent = ui.loading;
            const data = await window.runPractice(source,ui,output);
            if (data.type==='timeout') {output.textContent=ui.timeout;return;}
            if (data.type!=='done') {output.textContent=ui.failed+'\n'+String(data.message).slice(-600);return;}
            const passed = data.results.map(row=>row[0]);
            const count = passed.filter(Boolean).length;
            summary.dataset.state = count === tests.length ? 'passed' : 'retry';
            score.textContent = (count === tests.length ? ui.ok : ui.no) + ' · ' + count + ' / ' + tests.length;
            output.textContent = [count+' / '+tests.length+' · '+data.ms+' ms',
                ...data.results.map(([ok,actual,expected],i)=>{
                    const input = JSON.stringify(tests[i][0][0]);
                    const call = ui.mode === 'stdio' ? 'stdin: '+input : 'solve('+input+')';
                    return '#'+(i+1)+' '+(ok?ui.ok:ui.no)+' · '+call+'\n'+
                        ui.expected+': '+expected+'\n'+ui.actual+': '+actual;
                })].join('\n\n');
            const missed = passed.indexOf(false);
            if (missed >= 0) {
                const [,actual,expected] = data.results[missed];
                message.textContent = ('#'+(missed+1)+' · '+ui.expected+': '+expected+' · '+ui.actual+': '+actual).slice(0,180);
            }
            if (action==='send') {
                saving = true;
                const result = await post('submit',JSON.stringify({problem,source,ticket:report.ticket,ms:data.ms,passed}));
                saving = false;
                receipt.href = '/code/'+encodeURIComponent(problem)+'?submission='+encodeURIComponent(result.id)+'#ide';
                receipt.hidden = false;
                score.textContent += ' · ' + ui.saved + ' · +' + result.xp + ' XP';
                $('balance').textContent = result.balance;
                const status = $('lab-status');
                if (status && count === tests.length) {
                    status.textContent = status.dataset.done;
                    const progress = $('practice-progress');
                    if (progress) progress.textContent = status.dataset.done;
                }
                output.textContent += '\n\n'+ui.saved+' · +'+result.xp+' XP';
            }
        } catch (error) {
            const reason = error.message === '429' ? summary.dataset.limit :
                error.message === '401' ? summary.dataset.login : saving ? summary.dataset.unsaved : ui.failed;
            if (saving) message.textContent = reason;
            else score.textContent = reason;
            output.textContent += '\n'+reason;
            summary.dataset.state = 'retry';
        } finally {
            if (score.textContent === ui.loading || score.textContent === ui.busy)
                score.textContent = output.textContent.slice(0,200);
            if (summary.dataset.state === 'busy') summary.dataset.state = 'ready';
            if (document.activeElement === summary || document.activeElement === document.body) show();
            buttons.forEach(b=>b.disabled=false);
            editor.readOnly=false;
        }
    }
    $('hint-box').onsubmit = async e => {
        e.preventDefault();
        const form=e.target, payload=new FormData(form,e.submitter);
        e.submitter.disabled=true;
        try {
            const response=await fetch(form.action,{method:'POST',body:payload});
            if (!response.ok) throw Error();
            const updated=new DOMParser().parseFromString(await response.text(),'text/html');
            $('balance').textContent=updated.getElementById('balance').textContent;
            $('hint-box').replaceChildren(...updated.getElementById('hint-box').childNodes);
        } catch {
            e.submitter.disabled=false;
            output.textContent=ui.failed;
        }
    };
    buttons.forEach(b=> b.onclick=()=>check(b.id));
})();
