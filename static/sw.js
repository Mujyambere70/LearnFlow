const cacheName = 'learnflow-public-v151-study11';
const shell = ['/offline', '/static/style.css', '/static/icon-192.png', '/static/icon-512.png', '/static/manifest.json',
    '/static/offline.js', '/static/runner.js', '/static/sync.js', '/static/pyjudge_worker.js',
    ...['pyodide.js','pyodide.asm.js','pyodide.asm.wasm','pyodide-lock.json','python_stdlib.zip']
        .map(name => '/static/vendor/pyodide/'+name)];
self.addEventListener('install', event => event.waitUntil((async () => {
    const cache = await caches.open(cacheName);
    await cache.addAll(shell.map(path=>new Request(path,{credentials:'omit',cache:'reload'})));
    await self.skipWaiting();
})()));
self.addEventListener('activate', event => event.waitUntil((async () => {
    for (const key of await caches.keys()) {
        if (key.startsWith('learnflow-public-') && key!==cacheName) await caches.delete(key);
    }
    await self.clients.claim();
})()));
self.addEventListener('fetch', event => {
    const req = event.request, url = new URL(req.url);
    if (url.origin !== location.origin || req.method !== 'GET') return;
    if (req.mode==='navigate' && req.destination==='document') {
        event.respondWith(fetch(req).catch(async () => (await caches.open(cacheName)).match('/offline')));
    } else if (shell.includes(url.pathname) && url.pathname.startsWith('/static/') && !url.search) {
        event.respondWith(caches.open(cacheName).then(async cache=>(await cache.match(url.pathname)) || fetch(req)));
    }
});
self.addEventListener('push',event=>{
    let info={};
    try{info=event.data.json();}catch{}
    const body = /^\d{8}$/.test(info.check) ? 'LearnFlow · ' + info.check : 'Open your reminders.';
    event.waitUntil(self.registration.showNotification('LearnFlow',{body,tag:info.id||'learnflow'}));
});
self.addEventListener('notificationclick',event=>{
    event.notification.close();
    event.waitUntil(self.clients.openWindow('/notifications'));
});
