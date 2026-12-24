(() => {
    // This non-secret account marker only selects local data. The server
    // authorizes every API request separately with its HttpOnly session.
    const marker = () => document.cookie.match(/(?:^|; )lf_scope=([a-f0-9]{32})(?:;|$)/)?.[1];
    const pageUser = document.currentScript.dataset.user;
    const user = pageUser ?? marker();
    const prefix = 'lf4:', snapshot = prefix+'snapshot:'+user, pending = prefix+'queue:'+user+':';
    const current = () => !!user && user === marker();
    const clear = () => {
        for (const k of Object.keys(localStorage)) {
            if (k.startsWith(prefix)) localStorage.removeItem(k);
        }
    };
    const parse = key => {
        try { return JSON.parse(localStorage.getItem(key)); }
        catch { return null; }
    };
    if (pageUser === '' || !marker()) clear();
    if (current()) {
        // Only migrate data which can be attributed to this signed-in user.
        const old = parse(prefix+'snapshot');
        if (old && old.uid === user && !localStorage.getItem(snapshot)) {
            for (const k of Object.keys(localStorage)) {
                if (k.startsWith('lf4:queue:') && parse(k)?.uid === user && !k.startsWith(pending)) {
                    localStorage.setItem(pending+k.slice(10),localStorage.getItem(k));
                    localStorage.removeItem(k);
                }
                if (k.startsWith('lf4:draft:') && !k.slice(10).includes(':')) {
                    localStorage.setItem('lf4:draft:'+user+':'+k.slice(10),localStorage.getItem(k));
                    localStorage.removeItem(k);
                }
            }
            localStorage.setItem(snapshot,JSON.stringify(old));
            localStorage.removeItem(prefix+'snapshot');
        } else if (old && old.uid !== user) clear();
        for (const k of Object.keys(localStorage)) {
            if (k.startsWith(prefix) && !k.startsWith(pending) && k!==snapshot &&
                !k.startsWith('lf4:draft:'+user+':')) localStorage.removeItem(k);
        }
    }
    const keys = () => current() ? Object.keys(localStorage).filter(k=>k.startsWith(pending)).sort() : [];
    function read() {
        const data = current() && parse(snapshot);
        return data && data.uid === user ? data : null;
    }
    let generation=0, busy, retryTimer, delay=2000;
    // Some browsers keep onLine true through a network outage and never
    // emit an online event. Retry only while this account has queued work.
    function scheduleRetry() {
        if (retryTimer || !keys().length) return;
        retryTimer=setTimeout(()=>{
            retryTimer=null;
            reconnect();
        },delay);
        delay=Math.min(delay*2,65000);
    }
    function forget() {
        generation++;
        clearTimeout(retryTimer);
        retryTimer=null;
        clear();
    }
    document.addEventListener('submit', event => {
        if (event.target.getAttribute('action')==='/logout') forget();
    });
    async function api(path, options={}) {
        const response = await fetch('/api/offline'+path,{cache:'no-store',redirect:'manual',...options});
        if (response.type==='opaqueredirect' || response.status===401) {
            if (current()) forget();
            throw Error('Signed out');
        }
        if (!response.ok) throw Error(String(response.status));
        return response.json();
    }
    async function refresh() {
        const before=generation;
        const data=await api('');
        if (!current() || before!==generation || data.uid!==user) throw Error('Account changed');
        localStorage.setItem(snapshot,JSON.stringify(data));
        return data;
    }
    function add(item) {
        if (!read()) throw Error('No local account');
        const op=crypto.randomUUID().replaceAll('-','');
        const id=item.kind==='code' ? op : item.kind+':'+item.id;
        localStorage.setItem(pending+id, JSON.stringify({...item,uid:user,op}));
        scheduleRetry();
    }
    async function drain() {
        if (!read()) return;
        const session=await api('/session');
        if (!current() || session.uid!==user) { if(current()) forget(); return; }
        for (const k of keys()) {
            const body=localStorage.getItem(k);
            if (!read() || !body || parse(k)?.uid!==user) continue;
            try {
                await api('/sync',{method:'POST',body,headers:{
                    'Content-Type':'application/json','X-CSRF-Token':session.csrf}});
                if (body===localStorage.getItem(k)) localStorage.removeItem(k);
            } catch (error) {
                if (error.message==='429') {
                    clearTimeout(retryTimer);
                    retryTimer=null;
                    delay=65000;
                    break;
                }
                if (!read()) break;
            }
        }
        if (read()) await refresh();
    }
    function sync() {
        if (!busy) busy=drain().finally(()=>{
            busy=null;
            if (keys().length) scheduleRetry();
            else {
                clearTimeout(retryTimer);
                retryTimer=null;
                delay=2000;
            }
        });
        return busy;
    }
    window.flowCache={read,refresh,clear:forget,add,sync,keys,
        draft:slug=>read() ? localStorage.getItem('lf4:draft:'+user+':'+slug) : null,
        saveDraft:(slug,source)=>{if(read()) localStorage.setItem('lf4:draft:'+user+':'+slug,source);},
        changes:()=>keys().map(parse).filter(x=>x?.uid===user)};
    function reconnect() {
        if (keys().length) sync().then(()=>window.dispatchEvent(new Event('flow-sync'))).catch(()=>{});
    }
    window.addEventListener('online',()=>{reconnect();setTimeout(reconnect,1500);});
    scheduleRetry();
    if (pageUser) reconnect();
})();
