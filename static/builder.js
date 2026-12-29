'use strict';

function revealLesson() {
    const target = document.getElementById(location.hash.slice(1));
    if (target instanceof HTMLDetailsElement) {
        target.open = true;
        target.scrollIntoView();
    }
}
window.addEventListener('hashchange', revealLesson);
revealLesson();

let cancelActive;
for (const box of document.querySelectorAll('[data-studio]')) {
    const form = box.closest('form');
    const {video, transcript, speech_language: language, remove_video: remove} = form.elements;
    const status = box.querySelector('[role=status]');
    const retry = box.querySelector('[data-retry]');
    const auto = box.querySelector('[data-auto]');
    if (navigator.connection?.saveData || (navigator.deviceMemory && navigator.deviceMemory <= 2)) {
        auto.checked = false;
        box.querySelector('[data-resource-hint]').hidden = false;
    }
    const stop = box.querySelector('[data-stop]');
    const saved = box.querySelector('video');
    let active;
    function finish(message) {
        if (active) {
            active.worker?.terminate();
            active.abort.abort();
            clearTimeout(active.timer);
            active = null;
            cancelActive = null;
        }
        stop.hidden = true;
        undo.disabled = false;
        transcript.readOnly = retry.disabled = language.disabled = false;
        form.querySelectorAll('button:not([type=button])').forEach(button => button.disabled = false);
        status.textContent = message || '';
    }
    const importer = box.querySelector('[data-import]');
    const undo = box.querySelector('[data-undo]');
    let previous;
    function replace(text) {
        if (transcript.value || undo.hidden) previous = transcript.value;
        undo.hidden = false;
        transcript.value = text;
        transcript.setCustomValidity('');
    }
    undo.onclick = () => {
        transcript.value = previous;
        undo.hidden = true;
        transcript.setCustomValidity('');
    };
    let importId = 0;
    importer.onchange = async () => {
        const request = ++importId;
        const file = importer.files[0];
        const selected = video.files[0];
        importer.value = '';
        if (!file) return;
        try {
            if (file.size > 240000 || (!video.files.length && !saved)) throw Error();
            const source = (await file.text()).replace(/\r/g, '').trim();
            if (request !== importId || selected !== video.files[0] || remove?.checked) return;
            const text = /\.txt$/i.test(file.name) ? source : convertCaptions(source);
            if (!text || text.length > transcript.maxLength || !validTimes(text)) throw Error();
            finish(box.dataset.ready);
            if (remove) remove.checked = false;
            replace(text);
        } catch { if (request===importId) status.textContent = box.dataset.invalid; }
    };
    transcript.oninput = () => {
        importId++;
        transcript.setCustomValidity('');
    };
    box.querySelector('[data-export]').onclick = () => {
        const text = transcript.value.trim();
        if (!text || !validTimes(text)) {
            status.textContent = box.dataset.invalid;
            transcript.focus();
            return;
        }
        const vtt = toWebVTT(text);
        const link = document.createElement('a');
        link.download = vtt ? 'captions.vtt' : 'transcript.txt';
        link.href = URL.createObjectURL(new Blob([vtt || text], {
            type:vtt ? 'text/vtt;charset=utf-8' : 'text/plain;charset=utf-8'
        }));
        link.click();
        setTimeout(()=>URL.revokeObjectURL(link.href),5000);
    };
    function render({chunks, offset, end}) {
        let last = Math.round(offset * 1000);
        const lines = [];
        for (const {timestamp: [start, stopAt], text} of chunks) {
            const from = Math.max(last, Math.round(1000 * (offset + start)));
            const to = Math.round(1000 * Math.min(stopAt == null ? end : offset + stopAt, end));
            if (from >= to || !text.trim()) continue;
            lines.push([from / 1000, to / 1000, text.trim().replace(/\s+/g,' ')].join(' '));
            last = to;
        }
        return lines.join('\n');
    }
    async function generate() {
        importId++;
        cancelActive?.();
        const file = video.files[0];
        if (!file && !saved) return finish(box.dataset.limit);
        if (file && file.size > 64000000) return finish(box.dataset.limit);
        if (remove) remove.checked = false;
        const job = active = {abort: new AbortController()};
        const fail = () => { if (job === active) finish(box.dataset.failed); };
        cancelActive = () => finish();
        stop.hidden = false;
        undo.disabled = true;
        transcript.readOnly = retry.disabled = language.disabled = true;
        form.querySelectorAll('button:not([type=button])').forEach(button => button.disabled = true);
        status.textContent = box.dataset.loading;
        function deadline() {
            clearTimeout(job.timer);
            job.timer = setTimeout(fail, 15 * 60 * 1000);
        }
        deadline();
        try {
            // Check duration before allocating a large decoded audio buffer.
            const preview = document.createElement('video');
            const localUrl = file && URL.createObjectURL(file);
            try {
                await new Promise((resolve, reject) => {
                    preview.onloadedmetadata = resolve;
                    preview.onerror = reject;
                    job.abort.signal.addEventListener('abort', reject, {once:true});
                    preview.preload = 'metadata';
                    preview.src = localUrl || saved.src;
                });
                if (active !== job) return;
                if (!Number.isFinite(preview.duration) || preview.duration > 2700) return finish(box.dataset.limit);
            } finally {
                preview.removeAttribute('src');
                preview.load();
                if (localUrl) URL.revokeObjectURL(localUrl);
            }
            const source = file || await fetch(saved.src, {signal:job.abort.signal});
            if (active !== job) return;
            if (!file && (!source.ok || Number(source.headers.get('Content-Length')) > 64000000))
                return finish(box.dataset.limit);
            const data = await source.arrayBuffer();
            if (active !== job) return;
            if (data.byteLength > 64000000) return finish(box.dataset.limit);
            const audio = await new OfflineAudioContext(1, 1, 16000).decodeAudioData(data);
            if (active !== job) return;
            if (audio.duration > 2700) return finish(box.dataset.limit);
            // Transfer one minute at a time. Never allocate a second full recording.
            const worker = job.worker = new Worker('/static/transcribe_worker.js', {type:'module'});
            const rate = audio.sampleRate;
            let position = 0;
            function sendNext() {
                if (active !== job) return;
                const start = position;
                position = Math.min(start + rate * 60, audio.length);
                const samples = new Float32Array(position - start);
                for (let i=0; i<audio.numberOfChannels; i++) {
                    const channel = audio.getChannelData(i);
                    for (let j=0; j<samples.length; j++)
                        samples[j] += channel[start+j] / audio.numberOfChannels;
                }
                worker.postMessage({samples, language:language.value, offset:start/rate,
                    end:position/rate}, [samples.buffer]);
            }
            // Keep the previous transcript intact until all segments succeed.
            let output = '';
            worker.onerror = fail;
            worker.onmessage = ({data}) => {
                if (active !== job) return;
                deadline();
                if (data.stage) { status.textContent = box.dataset.running; return; }
                if (!data.chunks) return fail();
                const section = render(data);
                if (section) {
                    const next = output ? output + '\n' + section : section;
                    if (next.length > transcript.maxLength) return fail();
                    output = next;
                }
                status.textContent = box.dataset.running + ' ' + Math.floor(position * 100 / audio.length) + '%';
                if (position < audio.length) return sendNext();
                if (!output || !validTimes(output)) return fail();
                replace(output);
                finish(box.dataset.ready);
            };
            sendNext();
        } catch { fail(); }
    }
    form.addEventListener('submit', event => {
        if (active) return event.preventDefault();
        if (!remove?.checked && !validTimes(transcript.value)) {
            event.preventDefault();
            transcript.setCustomValidity(box.dataset.invalid);
            transcript.reportValidity();
        }
    });
    stop.onclick = () => finish(box.dataset.failed);
    retry.onclick = generate;
    video.onchange = () => {
        importId++;
        finish();
        transcript.setCustomValidity('');
        video.setCustomValidity('');
        if (transcript.value && transcript.value !== transcript.defaultValue) {
            previous = transcript.value;
            undo.hidden = false;
        }
        if (!video.files.length) { transcript.value = transcript.defaultValue; return; }
        if (remove) remove.checked = false;
        form.elements.clip.value = form.elements.url.value = '';
        transcript.value = '';
        if (video.files[0].size > 64000000) video.setCustomValidity(box.dataset.limit);
        if (auto.checked) generate();
    };
    if (remove) remove.onchange = () => {
        if (remove.checked) {
            finish();
            transcript.setCustomValidity('');
            video.value = '';
            video.setCustomValidity('');
            transcript.value = transcript.defaultValue;
        }
    };
}

const timedLine = /^(\d{1,5}(?:\.\d{1,3})?) +(\d{1,5}(?:\.\d{1,3})?) +(.+)$/;
function toWebVTT(text) {
    function clock(seconds) {
        const ms = Math.round(Number(seconds)*1000);
        const pad = n => String(n).padStart(2,'0');
        return pad(Math.floor(ms/3600000))+':'+pad(Math.floor(ms/60000)%60)+':'+
            pad(Math.floor(ms/1000)%60)+'.'+String(ms%1000).padStart(3,'0');
    }
    const cues = [];
    for (const line of text.split('\n')) {
        if (!line.trim()) continue;
        const match = line.trim().match(timedLine);
        if (!match) return '';
        const caption = match[3].replaceAll('&','&amp;').replaceAll('<','&lt;').replaceAll('>','&gt;');
        cues.push(clock(match[1])+' --> '+clock(match[2])+'\n'+caption);
    }
    return 'WEBVTT\n\n'+cues.join('\n\n')+'\n';
}

function validTimes(text) {
    let last = 0, timed = 0;
    const lines = text.split(/\r?\n/).map(s => s.trim()).filter(Boolean);
    for (const line of lines) {
        const match = line.match(timedLine);
        if (!match) continue;
        const start = Number(match[1]), end = Number(match[2]);
        if (start < last || start >= end || end > 86400) return false;
        last = end;
        timed++;
    }
    return !timed || timed === lines.length;
}

function convertCaptions(source) {
    function seconds(time) {
        const m = time.match(/^(?:(\d{1,2}):)?([0-5]\d):([0-5]\d)[.,](\d{3})$/);
        if (!m) throw Error();
        return Number(m[1] || 0) * 3600 + Number(m[2]) * 60 + Number(m[3] + '.' + m[4]);
    }
    const cues = [];
    for (const block of source.split(/\n\s*\n/)) {
        const lines = block.split('\n');
        if (/^(WEBVTT|NOTE|STYLE|REGION)\b/.test(lines[0])) continue;
        if (!lines[0].includes('-->')) lines.shift();
        const timing = lines.shift()?.match(/^(\S+)\s+-->\s+(\S+)/);
        if (!timing || !lines.length) throw Error();
        const content = lines.join(' ').trim().replace(/&lt;/g,'<').replace(/&gt;/g,'>').replace(/&amp;/g,'&');
        if (!content) throw Error();
        cues.push([seconds(timing[1]), seconds(timing[2]), content].join(' '));
    }
    return cues.join('\n');
}
