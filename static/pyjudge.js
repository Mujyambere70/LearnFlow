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
        if (e.key === 'Tab' && !escapeTab && !e.shiftKey) {
            e.preventDefault();
            editor.setRangeText('    ',editor.selectionStart,editor.selectionEnd,'end');
            lines();
        }
        escapeTab = e.key === 'Escape';
    };
    lines();
    async function post(action,body) {
        const headers = {'X-CSRF-Token':ui.token};
        if (typeof body==='string') headers['Content-Type']='application/json';
        const r = await fetch('/api/code/'+action,{method:'POST',headers,body});
        if (!r.ok) throw Error();
        return r.json();
    }
    async function check(action) {
        const summary = $('practice-result');
        summary.hidden = false;
        summary.textContent = ui.busy;
        const source = editor.value, problem = ui.slug;
        buttons.forEach(b => b.disabled=true);
        editor.readOnly = true;
        output.textContent = '…';
        try {
            const report = await post('review',new URLSearchParams({csrf:ui.token,source,problem}));
            $('feedback').textContent = [ui.complexity+' · '+(report.complexity??'–'),
                ...report.issues.map(([label,line,name])=>[line,label,name].join(' '))].join('\n');
            output.textContent = report.valid ? ui.ready || '✓' : ui.failed;
            if (action==='review' || !report.valid) return;
            output.textContent = ui.loading;
            const data = await window.runPractice(source,ui,output);
            if (data.type==='timeout') {output.textContent=ui.timeout;return;}
            if (data.type!=='done') {output.textContent=ui.failed+'\n'+String(data.message).slice(-600);return;}
            const passed = data.results.map(row=>row[0]);
            const count = passed.filter(Boolean).length;
            summary.textContent = (count === tests.length ? ui.ok : ui.no) + ' · ' + count + ' / ' + tests.length;
            output.textContent = [count+' / '+tests.length+' · '+data.ms+' ms',
                ...data.results.map(([ok,actual,expected],i)=>{
                    const input = JSON.stringify(tests[i][0][0]);
                    const call = ui.mode === 'stdio' ? 'stdin: '+input : 'solve('+input+')';
                    return '#'+(i+1)+' '+(ok?ui.ok:ui.no)+' · '+call+'\n'+
                        ui.expected+': '+expected+'\n'+ui.actual+': '+actual;
                })].join('\n\n');
            if (action==='send') {
                const result = await post('submit',JSON.stringify({problem,source,ticket:report.ticket,ms:data.ms,passed}));
                summary.textContent += ' · ' + ui.saved + ' · +' + result.xp + ' XP';
                $('balance').textContent = result.balance;
                const status = $('lab-status');
                if (status && count === tests.length) {
                    status.textContent = status.dataset.done;
                    const progress = $('practice-progress');
                    if (progress) progress.textContent = status.dataset.done;
                }
                output.textContent += '\n\n'+ui.saved+' · +'+result.xp+' XP';
            }
        } catch {
            summary.textContent = ui.failed;
            output.textContent += '\n'+ui.failed;
        } finally {
            if (summary.textContent === ui.busy) summary.textContent = output.textContent.split('\n')[0];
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
