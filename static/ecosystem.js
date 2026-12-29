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
        results.textContent = 'Searching…';
        try {
            const response = await fetch(form.action,{method:'POST',body:payload,redirect:'error',signal:controller.signal});
            if(!response.ok) throw Error();
            const r = await response.json();
            results.textContent = r.answer ? r.provider+' · '+r.answer :
                payload.get('provider')==='local' ? 'Local results' : 'Local results · No external answer';
            if(!r.results.length) results.append(document.createTextNode(' · No matching items'));
            for(const hit of r.results){
                const box = document.createElement('article'), link = document.createElement('a'), text = document.createElement('p');
                box.className='milestone';
                link.href=hit.url;
                link.textContent=hit.kind+' · '+hit.title;
                text.textContent=hit.text;
                box.append(link,text);
                results.append(box);
            }
        } catch { results.textContent='Search unavailable. Try again shortly.'; }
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
        if(!push?.checked || push.defaultChecked)return;
        e.preventDefault();
        try {
            if(!settings.dataset.vapid || await Notification.requestPermission()!=='granted') throw Error();
            await navigator.serviceWorker.register('/sw.js');
            const reg=await navigator.serviceWorker.ready;
            const subscription=await reg.pushManager.getSubscription() || await reg.pushManager.subscribe({
                userVisibleOnly:true,applicationServerKey:settings.dataset.vapid});
            settings.elements.subscription.value=JSON.stringify(subscription);
            settings.submit();
        }catch{document.querySelector('#push-info').textContent='Push is unavailable. Clear Push to save other channels.';}
    };
})();
