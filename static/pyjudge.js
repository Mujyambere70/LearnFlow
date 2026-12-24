(() => {
    const $ = id => document.getElementById(id);
    const ui = $('ide').dataset, editor = $('source'), output = $('console');
    const tests = JSON.parse(ui.tests);
    const buttons = [...document.querySelectorAll('.actions button')];
    let escapeTab = false, runtime;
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
    async function assets() {
        const root = '/static/vendor/pyodide/';
        const scripts = [], files = {};
        await Promise.all(['pyodide.js','pyodide.asm.js','pyjudge_worker.js','pyodide.asm.wasm','pyodide-lock.json','python_stdlib.zip'].map(async (name,i)=>{
            const r = await fetch(i===2 ? '/static/pyjudge_worker.js' : root+name);
            if (!r.ok) throw Error();
            if (i<3) scripts[i] = (await r.text())+'\n;\n';
            else files[name] = await r.arrayBuffer();
        }));
        return {scripts,files};
    }
    async function run(source) {
        runtime ??= assets();
        const {scripts,files} = await runtime;
        return new Promise((resolve,reject)=>{
            const frame = document.createElement('iframe');
            frame.hidden = true;
            frame.title = 'Pyodide';
            frame.setAttribute('sandbox','allow-scripts');
            const channel = new MessageChannel();
            const cleanup = () => { clearTimeout(timer); frame.remove(); channel.port1.close(); };
            const timer = setTimeout(()=>{cleanup();reject(Error());},45000);
            channel.port1.onmessage = ({data})=>{
                if (data.type === 'ready') { output.textContent = ui.busy; return; }
                cleanup();
                resolve(data);
            };
            frame.onload = () => frame.contentWindow.postMessage({scripts,
                payload:{assets:files,source,tests:ui.tests}},'*',[channel.port2]);
            frame.src = '/code/runtime';
            document.body.append(frame);
        });
    }
    async function post(action,body) {
        const headers = {'X-CSRF-Token':ui.token};
        if (typeof body==='string') headers['Content-Type']='application/json';
        const r = await fetch('/api/code/'+action,{method:'POST',headers,body});
        if (!r.ok) throw Error();
        return r.json();
    }
    async function check(action) {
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
            const data = await run(source);
            if (data.type==='timeout') {output.textContent=ui.timeout;return;}
            if (data.type!=='done') {output.textContent=ui.failed+'\n'+String(data.message).slice(-600);return;}
            const passed = data.results.map(row=>row[0]);
            const count = passed.filter(Boolean).length;
            output.textContent = [count+' / '+tests.length+' · '+data.ms+' ms',
                ...data.results.map(([ok,actual,expected],i)=>
                    '#'+(i+1)+' '+(ok?ui.ok:ui.no)+' · solve('+JSON.stringify(tests[i][0][0])+')\n'+
                    ui.expected+': '+expected+'\n'+ui.actual+': '+actual)].join('\n\n');
            if (action==='send') {
                const result = await post('submit',JSON.stringify({problem,source,ticket:report.ticket,ms:data.ms,passed}));
                $('balance').textContent = result.balance;
                output.textContent += '\n\n'+ui.saved+' · +'+result.xp+' XP';
            }
        } catch {
            runtime = null;
            output.textContent += '\n'+ui.failed;
        } finally {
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
