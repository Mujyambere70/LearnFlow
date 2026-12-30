const grades = document.querySelector('#grades');
if (grades) {
    const error = document.getElementById('grade-error');
    if (error) window.addEventListener('pageshow', () => {
        error.focus({preventScroll:true});
        error.scrollIntoView({block:'center'});
    });
    document.querySelector('#add').onclick = () => {
        if (grades.children.length >= 60) return;
        const row = grades.firstElementChild.cloneNode(true);
        row.querySelectorAll('input').forEach(input => input.value = '');
        grades.append(row);
        row.querySelector('input').focus();
    };
    grades.onclick = event => {
        if (!event.target.matches('.remove')) return;
        if (grades.children.length > 1) event.target.closest('.grade-row').remove();
        else grades.querySelectorAll('input').forEach(input => input.value = '');
    };
}
const timer = document.querySelector('#timer');
if (timer) {
    const end = Date.now() + Number(timer.dataset.time) * 1000;
    const interval = setInterval(() => {
        const left = Math.max(0, Math.ceil((end - Date.now()) / 1000));
        timer.textContent = left;
        if (!left) {
            clearInterval(interval);
            document.querySelector('#attempt').requestSubmit();
        }
    }, 200);
}
const speechStatus = document.querySelector('#speech-status');
if (speechStatus) {
    const synth = window.speechSynthesis;
    synth?.getVoices();
    document.querySelectorAll('.pronounce').forEach(button => {
        button.onclick = () => {
            const {lang,text} = button.dataset;
            const voice = synth?.getVoices().find(v => v.localService && v.lang.replace('_','-').toLowerCase() === lang.toLowerCase());
            if (!voice) {
                speechStatus.textContent = speechStatus.dataset.error;
                button.setAttribute('aria-describedby', speechStatus.id);
                return;
            }
            speechStatus.textContent = '';
            const phrase = new SpeechSynthesisUtterance(text);
            phrase.voice = voice;
            phrase.lang = lang;
            phrase.onerror = () => { speechStatus.textContent = speechStatus.dataset.error; };
            synth.cancel();
            synth.speak(phrase);
        };
    });
    window.addEventListener('pagehide', () => synth?.cancel());
}

const noteSearch = document.querySelector('[data-note-search]');
if (noteSearch) {
    const box = noteSearch.querySelector('input');
    const links = noteSearch.closest('aside').querySelectorAll('a.deck');
    const count = document.getElementById('note-count');
    noteSearch.hidden = false;
    box.oninput = () => {
        const term = box.value.toLocaleLowerCase().trim();
        let matches = 0;
        for (const link of links) {
            link.hidden = !link.textContent.toLocaleLowerCase().includes(term);
            if (!link.hidden) matches++;
        }
        count.textContent = term ? matches + ' / ' + links.length : '';
    };
    box.oninput();
}
const exportNote = document.getElementById('export-note');
if (exportNote) {
    exportNote.hidden = false;
    exportNote.onclick = () => {
        const editor = document.getElementById('editor');
        const title = editor.form.elements.title.value;
        const link = document.createElement('a');
        link.href = URL.createObjectURL(new Blob([title, '\n\n', editor.value], {type:'text/plain;charset=utf-8'}));
        link.download = 'LearnFlow-note.txt';
        link.click();
        setTimeout(() => URL.revokeObjectURL(link.href), 5000);
    };
}
