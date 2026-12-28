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
    function build() {
        if (!details.open || tools.hidden === false) return;
        const cues = captions?.track.cues;
        if (captions && !cues?.length) return;
        const rows = cues ? Array.from(cues, cue => ({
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
        if (captions) {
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
    }
    details.addEventListener('toggle', build);
    captions?.addEventListener('load', build);
    build();
}
