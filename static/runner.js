(() => {
    let runtime;
    async function assets() {
        const root = '/static/vendor/pyodide/';
        const scripts = [], files = {};
        await Promise.all(['pyodide.js','pyodide.asm.js','pyjudge_worker.js','pyodide.asm.wasm','pyodide-lock.json','python_stdlib.zip'].map(async (name,i)=>{
            const controller = new AbortController();
            const timer = setTimeout(()=>controller.abort(),60000);
            try {
                const r = await fetch(i===2 ? '/static/pyjudge_worker.js' : root+name,{credentials:'omit',signal:controller.signal});
                if (!r.ok) throw Error();
                if (i<3) scripts[i] = (await r.text())+'\n;\n';
                else files[name] = await r.arrayBuffer();
            } finally {
                clearTimeout(timer);
            }
        }));
        return {scripts,files};
    }
    window.runPractice = async function(source, ui, output, frameHTML) {
        if (typeof source !== 'string' || source.length > 8000 || source.includes('\0')) throw Error('Invalid source');
        runtime ??= assets().catch(error => {runtime = null; throw error;});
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
                payload:{assets:files,source,mode:ui.mode,tests:ui.tests}},'*',[channel.port2]);
            if (frameHTML) frame.srcdoc = frameHTML;
            else frame.src = '/code/runtime';
            document.body.append(frame);
        });
    };
})();
