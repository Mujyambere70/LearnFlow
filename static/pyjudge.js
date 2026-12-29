(() => {
    const $ = id => document.getElementById(id);
    const ui = $('ide').dataset, editor = $('source'), output = $('console');
    const tests = JSON.parse(ui.tests);
    const buttons = [...document.querySelectorAll('.actions button')];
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
                lines();
            } else if (!e.shiftKey) {
                e.preventDefault();
                editor.setRangeText('    ',start,end,'end');
                lines();
            }
        }
        escapeTab = e.key === 'Escape';
    };
    lines();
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
