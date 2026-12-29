'use strict';

function setupBookmark(video,controls) {
    const {lesson, bookmark:version} = controls.dataset;
    const cache = window.flowCache;
    const resume = controls.querySelector('[data-resume]');
    const clear = controls.querySelector('[data-clear]');
    const status = controls.querySelector('[role=status]');
    function read() {
        const time = cache.position(lesson,version);
        const valid = time !== null && time >= 0 && time < video.duration;
        resume.hidden = clear.hidden = !valid;
        resume.querySelector('bdi').textContent = valid ?
            Math.floor(time/60)+':'+String(Math.floor(time%60)).padStart(2,'0') : '';
        controls.hidden = !Number.isFinite(video.duration);
        return valid ? time : null;
    }
    function write(time) {
        try {
            cache.bookmark(lesson,version,time);
            status.textContent = time===null ? '' : status.dataset.saved;
        } catch {status.textContent=status.dataset.error;}
        read();
    }
    controls.querySelector('[data-save]').onclick = () => {
        write(Math.max(0,Math.min(video.currentTime,video.duration-1)));
    };
    clear.onclick = () => write(null);
    resume.onclick = () => {
        const time = read();
        if (time===null) return;
        video.currentTime=time;
        video.focus();
        video.play().catch(()=>{});
    };
    video.addEventListener('loadedmetadata',read);
    window.addEventListener('pageshow',read);
    window.addEventListener('storage',read);
    read();
}

for (const video of document.querySelectorAll('article video')) {
    const controls = video.nextElementSibling;
    const hasBookmark = controls?.matches('[data-bookmark]');
    if (hasBookmark && window.flowCache?.position) setupBookmark(video,controls);
    const details = hasBookmark ? controls.nextElementSibling : controls;
    if (!details?.matches('details[data-reader]')) continue;
    const text = details.querySelector('p');
    const tools = details.querySelector('[data-tools]');
    const list = details.querySelector('[data-cues]');
    const search = details.querySelector('input');
    const count = details.querySelector('[role=status]');
    const captions = video.querySelector('track');
    const speed = details.querySelector('select');
    speed.onchange = () => { video.playbackRate = Number(speed.value); };
    const download = details.querySelector('button');
    download.onclick = () => {
        const link = document.createElement('a');
        link.href = URL.createObjectURL(new Blob([text.textContent], {type:'text/plain;charset=utf-8'}));
        link.download = 'transcript.txt';
        link.click();
        setTimeout(() => URL.revokeObjectURL(link.href), 5000);
    };
    let fallback;
    function build(plain = false) {
        if (!details.open || tools.hidden === false) return;
        const cues = captions?.track.cues;
        if (captions && !cues?.length && !plain && captions.readyState !== 3) {
            if (captions.track.mode === 'disabled') captions.track.mode = 'hidden';
            clearTimeout(fallback);
            fallback = setTimeout(()=>build(true), 5000);
            return;
        }
        clearTimeout(fallback);
        const rows = cues?.length ? Array.from(cues, cue => ({
            time: cue.startTime, title: cue.getCueAsHTML().textContent
        })) : text.textContent.split('\n').map(title => ({title}));
        const buttons = [];
        for (const {time, title} of rows) {
            const row = document.createElement('div');
            if (time !== undefined) {
                const button = document.createElement('button');
                button.type = 'button';
                button.className = 'quiet';
                button.textContent = Math.floor(time / 60) + ':' + String(Math.floor(time % 60)).padStart(2, '0');
                button.setAttribute('aria-label', button.textContent + ' ' + title);
                button.onclick = () => {
                    video.currentTime = time;
                    video.focus();
                    video.play().catch(() => {});
                };
                row.append(button, ' ');
                buttons.push(button);
            }
            row.append(document.createTextNode(title));
            list.append(row);
        }
        if (cues?.length) {
            let current;
            captions.track.addEventListener('cuechange', () => {
                current?.removeAttribute('aria-current');
                const index = Array.prototype.indexOf.call(cues, captions.track.activeCues?.[0]);
                current = buttons[index];
                current?.setAttribute('aria-current', 'time');
            });
        }
        search.oninput = () => {
            const query = search.value.trim().toLocaleLowerCase();
            let matches = 0;
            rows.forEach(({title}, i) => {
                const visible = title.toLocaleLowerCase().includes(query);
                list.children[i].hidden = !visible;
                if (visible) matches++;
            });
            count.textContent = query ? matches + ' / ' + rows.length : '';
        };
        text.hidden = true;
        tools.hidden = false;
        search.oninput();
    }
    details.addEventListener('toggle', () => build());
    captions?.addEventListener('error', () => build(true));
    captions?.addEventListener('load', () => {
        if (captions.track.cues?.length && !tools.hidden && !list.querySelector('button')) {
            list.replaceChildren();
            tools.hidden = true;
        }
        build();
    });
    function openFromSearch() {
        if (location.hash === '#transcript') {
            details.open = true;
            details.querySelector('summary').focus();
        }
    }
    window.addEventListener('hashchange',openFromSearch);
    openFromSearch();
    build();
}
