(() => {
    const script = document.currentScript.dataset;
    const ask = document.querySelector('#ask-flow'), form = document.querySelector('#ask-form');
    document.querySelector('#ask-open').onclick = () => ask.showModal();
    document.querySelector('#ask-close').onclick = () => ask.close();
    form.onsubmit = async event => {
        event.preventDefault();
        const results = document.querySelector('#answers'), payload = new FormData(form);
        form.elements.consent.checked = false;
        form.querySelector('button').disabled = true;
        const controller=new AbortController();
        const timer=setTimeout(()=>controller.abort(),25000);
        results.textContent = results.dataset.wait;
        try {
            const response = await fetch(form.action,{method:'POST',body:payload,redirect:'error',signal:controller.signal});
            if(!response.ok) throw Error();
            const r = await response.json();
            results.textContent = r.answer ? r.provider+' · '+r.answer :
                payload.get('provider')==='local' ? results.dataset.local : results.dataset.fallback;
            if(!r.results.length) results.append(document.createTextNode(' · '+results.dataset.none));
            for(const hit of r.results){
                const box = document.createElement('article'), link = document.createElement('a'), text = document.createElement('p');
                box.className='milestone';
                link.href=hit.url;
                link.textContent=hit.kind+' · '+hit.title;
                text.textContent=hit.text;
                box.append(link,text);
                results.append(box);
            }
        } catch { results.textContent=results.dataset.error; }
        finally {clearTimeout(timer); form.querySelector('button').disabled=false;}
    };
    // The notebook runs OCR and dictation locally. No activity requests from this editor.
    if(script.study==='yes' && !document.getElementById('scan-language')){
        let active=0, lastMinute=-1, readingUntil=0;
        const reading = document.querySelector('#reading');
        if (reading) {
            const startLabel = reading.textContent, timer = document.querySelector('#reading-time');
            let interval;
            function stop() {
                clearInterval(interval);
                readingUntil = 0;
                reading.textContent = startLabel;
                reading.setAttribute('aria-pressed', 'false');
                timer.textContent = '';
            }
            function tick() {
                const remaining = Math.ceil((readingUntil-Date.now())/1000);
                if (remaining <= 0 || document.hidden || !document.hasFocus()) return stop();
                timer.textContent = Math.floor(remaining/60)+':'+String(remaining%60).padStart(2,'0');
            }
            reading.hidden = false;
            reading.addEventListener('click', () => {
                if (readingUntil) return stop();
                readingUntil = Date.now()+300000;
                reading.textContent = reading.dataset.stop;
                reading.setAttribute('aria-pressed','true');
                interval = setInterval(tick,1000);
                tick();
            });
            window.addEventListener('blur',stop);
            window.addEventListener('pagehide',stop);
            document.addEventListener('visibilitychange',()=>{if(document.hidden) stop();});
        }
        for(const name of ['keydown','scroll','pointerdown','input']) document.addEventListener(name,()=>{
            if (!document.hidden && document.hasFocus()) {
                active=Date.now();
                recordActivity();
            }
        },{passive:true,capture:true});
        function recordActivity(){
            const now=Date.now(), minute=Math.floor(now/60000);
            if(document.hidden || !document.hasFocus() || minute===lastMinute) return;
            const watching = Array.from(document.querySelectorAll('video')).some(v =>
                !v.paused && !v.ended && v.readyState >= 3);
            if(!watching && now>=readingUntil && (!active || Math.floor(active/60000)!==minute)) return;
            lastMinute=minute;
            fetch('/api/study-minute',{method:'POST',headers:{'Content-Type':'application/json','X-CSRF-Token':script.csrf},body:'{}',keepalive:true})
                .then(response=>{if(!response.ok) lastMinute=-1;}).catch(()=>{lastMinute=-1;});
        }
        // Capture continued playback. A single interaction can count only in its own minute.
        setInterval(recordActivity,10000);
    }
    const settings=document.querySelector('#channels');
    if(settings) settings.onsubmit=async e=>{
        const push=settings.querySelector('[value=push]');
        if(!push?.checked || (push.defaultChecked && !settings.elements.replace_push?.checked))return;
        e.preventDefault();
        try {
            if(!settings.dataset.vapid || await Notification.requestPermission()!=='granted') throw Error();
            await navigator.serviceWorker.register('/sw.js');
            const reg=await Promise.race([navigator.serviceWorker.ready,
                new Promise((_,reject)=>setTimeout(reject,30000))]);
            const subscription=await reg.pushManager.getSubscription() || await reg.pushManager.subscribe({
                userVisibleOnly:true,applicationServerKey:settings.dataset.vapid});
            settings.elements.subscription.value=JSON.stringify(subscription);
            settings.submit();
        }catch{
            const info=document.querySelector('#push-info');
            info.textContent=info.dataset.error;
            info.scrollIntoView({block:'center'});
        }
    };
})();
