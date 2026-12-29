'use strict';

for (const video of document.querySelectorAll('article video')) {
    const details = video.nextElementSibling;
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
    build();
}
