(() => {
    // This non-secret account marker only selects local data. The server
    // authorizes every API request separately with its HttpOnly session.
    try { void window.localStorage.length; void document.cookie; }
    catch { return; }
    const marker = () => document.cookie.match(/(?:^|; )lf_scope=([a-f0-9]{32})(?:;|$)/)?.[1];
    const pageUser = document.currentScript.dataset.user;
    const user = pageUser ?? marker();
    const prefix = 'lf4:', snapshot = prefix+'snapshot:'+user, pending = prefix+'queue:'+user+':';
    const marks = prefix+'bookmark:'+user+':';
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
            if (k.startsWith(prefix) && !k.startsWith(pending) && !k.startsWith(marks) && k!==snapshot &&
                !k.startsWith('lf4:draft:'+user+':')) localStorage.removeItem(k);
        }
    }
    const keys = () => current() ? Object.keys(localStorage).filter(k=>k.startsWith(pending)).sort() : [];
    function read() {
        const data = current() && parse(snapshot);
        return data && data.uid === user ? data : null;
    }
    const waiting = () => keys().some(k=>!parse(k)?._blocked);
    function discard(op) {
        const k = keys().find(k=>parse(k)?.op===op);
        if (!k || parse(k)?.op!==op) return false;
        localStorage.removeItem(k);
        return true;
    }
    let generation=0, busy, retryTimer, delay=2000;
    // Some browsers keep onLine true through a network outage and never
    // emit an online event. Retry only while this account has queued work.
    function scheduleRetry() {
        if (retryTimer || !waiting()) return;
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
        if (event.defaultPrevented || event.target.getAttribute('action')!=='/logout') return;
        if (keys().length && !confirm(event.target.dataset.confirm)) {
            event.preventDefault();
            return;
        }
        forget();
    });
    function endLocalSession() {
        // A late response from an old tab must not clear a different user's data.
        if (current()) forget();
        window.dispatchEvent(new Event('flow-signed-out'));
    }
    async function api(path, options={}) {
        const controller = new AbortController();
        const timeout = setTimeout(()=>controller.abort(),30000);
        try {
            const response = await fetch('/api/offline'+path,{
                cache:'no-store',redirect:'manual',signal:controller.signal,...options
            });
            if (response.type==='opaqueredirect' || response.status===401) {
                endLocalSession();
                throw Error('Signed out');
            }
            if (!response.ok) throw Error(String(response.status));
            return await response.json();
        } finally { clearTimeout(timeout); }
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
    async function checkSession() {
        if (!read()) return;
        const session = await api('/session');
        if (!current() || session.uid !== user) {
            endLocalSession();
            return;
        }
        return session;
    }
    async function drain(manual) {
        const session = await checkSession();
        if (!session) return;
        for (const k of keys()) {
            const body=localStorage.getItem(k);
            const item=parse(k);
            if (!read() || !body || item?.uid!==user || (item._blocked && !manual)) continue;
            delete item._blocked;
            try {
                const reply=await api('/sync',{method:'POST',body:JSON.stringify(item),headers:{
                    'Content-Type':'application/json','X-CSRF-Token':session.csrf}});
                if (current() && body===localStorage.getItem(k)) {
                    localStorage.removeItem(k);
                    if (reply.conflict) window.dispatchEvent(new CustomEvent('flow-conflict',
                        {detail:{id:item.id, copy:reply.copy_id}}));
                }
            } catch (error) {
                if (['400','403','404','413','422'].includes(error.message) && current()
                        && body===localStorage.getItem(k)) {
                    localStorage.setItem(k, JSON.stringify({...item,_blocked:true}));
                }
                if (error.message==='429') {
                    clearTimeout(retryTimer);
                    retryTimer=null;
                    delay=65000;
                    break;
                }
                if (!read() || error.name==='AbortError' || error instanceof TypeError) break;
            }
        }
        if (read()) await refresh();
    }
    function sync(manual=false) {
        if (!busy) busy=drain(manual).finally(()=>{
            busy=null;
            if (waiting()) scheduleRetry();
            else {
                clearTimeout(retryTimer);
                retryTimer=null;
                delay=2000;
            }
        });
        return busy;
    }
    window.flowCache={read,refresh,checkSession,clear:forget,add,sync,keys,discard,
        position:(lesson,version)=>{
            const item=current() && parse(marks+lesson);
            return item?.version===version && Number.isFinite(item.time) ? item.time : null;
        },
        bookmark:(lesson,version,time)=>{
            if (!current()) throw Error('Account changed');
            if (time===null) localStorage.removeItem(marks+lesson);
            else localStorage.setItem(marks+lesson,JSON.stringify({version,time}));
        },
        draft:slug=>current() ? localStorage.getItem('lf4:draft:'+user+':'+slug) : null,
        saveDraft:(slug,source)=>{
            if (!current()) throw Error('Account changed');
            const k = 'lf4:draft:'+user+':'+slug;
            if (source===null) localStorage.removeItem(k);
            else localStorage.setItem(k,source);
        },
        changes:()=>keys().map(parse).filter(x=>x?.uid===user)};
    function reconnect() {
        if (waiting()) sync().then(()=>window.dispatchEvent(new Event('flow-sync'))).catch(()=>{});
    }
    window.addEventListener('online',()=>{reconnect();setTimeout(reconnect,1500);});
    scheduleRetry();
    if (pageUser) reconnect();
})();
