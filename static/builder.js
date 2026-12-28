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
        transcript.readOnly = retry.disabled = language.disabled = false;
        form.querySelectorAll('button:not([type=button])').forEach(button => button.disabled = false);
        status.textContent = message || '';
    }
    function render(chunks, duration) {
        let last = 0;
        const lines = [];
        for (const {timestamp: [start, end], text} of chunks) {
            const from = Math.max(last, Math.round(1000 * start));
            const to = Math.round(1000 * Math.min(end ?? duration, duration));
            if (from >= to || !text.trim()) continue;
            lines.push([from / 1000, to / 1000, text.trim().replace(/\s+/g,' ')].join(' '));
            last = to;
        }
        return lines.join('\n');
    }
    async function generate() {
        cancelActive?.();
        const file = video.files[0];
        if (!file && !saved) return finish(box.dataset.limit);
        if (file && file.size > 25000000) return finish(box.dataset.limit);
        if (remove) remove.checked = false;
        const job = active = {abort: new AbortController()};
        const fail = () => { if (job === active) finish(box.dataset.failed); };
        cancelActive = () => finish();
        stop.hidden = false;
        transcript.readOnly = retry.disabled = language.disabled = true;
        form.querySelectorAll('button:not([type=button])').forEach(button => button.disabled = true);
        status.textContent = box.dataset.loading;
        job.timer = setTimeout(fail, 15 * 60 * 1000);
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
                if (!Number.isFinite(preview.duration) || preview.duration > 900) return finish(box.dataset.limit);
            } finally {
                preview.removeAttribute('src');
                preview.load();
                if (localUrl) URL.revokeObjectURL(localUrl);
            }
            const source = file || await fetch(saved.src, {signal:job.abort.signal});
            const data = await source.arrayBuffer();
            if (active !== job) return;
            const audio = await new OfflineAudioContext(1, 1, 16000).decodeAudioData(data);
            if (active !== job) return;
            if (audio.duration > 900) return finish(box.dataset.limit);
            const samples = new Float32Array(audio.length);
            for (let i=0; i<audio.numberOfChannels; i++) {
                const channel = audio.getChannelData(i);
                for (let j=0; j<samples.length; j++) samples[j] += channel[j] / audio.numberOfChannels;
            }
            const worker = job.worker = new Worker('/static/transcribe_worker.js', {type:'module'});
            const samplesDuration = audio.duration;
            worker.onerror = fail;
            worker.onmessage = ({data}) => {
                if (active !== job) return;
                if (data.stage) { status.textContent = box.dataset.running; return; }
                if (!data.chunks?.length) return fail();
                const text = render(data.chunks, samplesDuration);
                if (!text || text.length > transcript.maxLength) return fail();
                transcript.value = text;
                finish(box.dataset.ready);
            };
            worker.postMessage({samples, language:language.value}, [samples.buffer]);
        } catch { fail(); }
    }
    form.addEventListener('submit', event => { if (active) event.preventDefault(); });
    stop.onclick = () => finish(box.dataset.failed);
    retry.onclick = generate;
    video.onchange = () => {
        finish();
        video.setCustomValidity('');
        if (!video.files.length) { transcript.value = transcript.defaultValue; return; }
        if (remove) remove.checked = false;
        form.elements.clip.value = form.elements.url.value = '';
        transcript.value = '';
        if (video.files[0].size > 25000000) video.setCustomValidity(box.dataset.limit);
        generate();
    };
    if (remove) remove.onchange = () => {
        if (remove.checked) {
            finish();
            video.value = '';
            video.setCustomValidity('');
            transcript.value = transcript.defaultValue;
        }
    };
}
