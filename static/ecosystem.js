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
    if(script.study==='yes'){
        let active=Date.now();
        for(const name of ['keydown','scroll','pointerdown','input']) document.addEventListener(name,()=>active=Date.now(),{passive:true,capture:true});
        setInterval(()=>{
            const watching = Array.from(document.querySelectorAll('video')).some(v =>
                !v.paused && !v.ended && v.readyState >= 3);
            if(!document.hidden && document.hasFocus() && (watching || Date.now()-active<65000))
                fetch('/api/study-minute',{method:'POST',headers:{'Content-Type':'application/json','X-CSRF-Token':script.csrf},body:'{}'}).catch(()=>{});
        },60000);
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
