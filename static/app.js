const root = document.documentElement;
const theme = document.querySelector('#theme');
const isDark = () => root.dataset.theme === 'dark' ||
    (root.dataset.theme === 'auto' && matchMedia('(prefers-color-scheme: dark)').matches);
theme.setAttribute('aria-pressed', String(isDark()));
theme.onclick = () => {
    root.dataset.theme = isDark() ? 'light' : 'dark';
    try { localStorage.theme = root.dataset.theme; } catch { /* Current page only. */ }
    theme.setAttribute('aria-pressed', String(isDark()));
};
const dialog = document.querySelector('dialog');

function openSearch() {
    dialog.showModal();
    dialog.querySelector('input').focus();
}
document.querySelector('#find').onclick = openSearch;
dialog.querySelector('.close').onclick = () => dialog.close();
document.addEventListener('keydown', event => {
    if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === 'k') {
        event.preventDefault();
        openSearch();
    }
});

// Result pages can finish laying out after native fragment navigation.
(() => {
    const result = document.querySelector('#quiz-result, .quiz-feedback, #study-result');
    if (result && (!location.hash || ['#assessment','#quiz-feedback','#quiz-result','#study-result'].includes(location.hash))) {
        result.tabIndex = -1;
        result.focus({preventScroll:true});
        result.scrollIntoView({block:'center'});
    }
    const form = document.getElementById('theory-form');
    const count = document.getElementById('quiz-count');
    if (form && count) {
        const fields = [...form.querySelectorAll('[required]')];
        function update() {
            const missing = fields.filter(f => !f.value.trim());
            count.replaceChildren(document.createTextNode((fields.length-missing.length)+' / '+fields.length));
            if (!missing.length) return;
            count.append(' · '+count.dataset.missing+' ');
            for (const field of missing) {
                const link = document.createElement('a');
                link.href = '#'+field.id;
                link.textContent = field.tagName === 'SELECT' ? field.id.slice(6) :
                    field.parentElement.querySelector('span').textContent.slice(0,40);
                count.append(link,' ');
            }
        }
        form.addEventListener('input',update);
        form.addEventListener('invalid',update,true);
        window.addEventListener('pageshow',update);
    }
    for (const quiz of document.querySelectorAll('#theory-form, #attempt')) {
        const button = quiz.querySelector('button');
        quiz.addEventListener('submit', event => {
            if (button.disabled) {event.preventDefault();return;}
            button.disabled=true;
            if (count) count.textContent=count.dataset.saving;
        });
        window.addEventListener('pageshow',()=>{button.disabled=false;});
    }
})();

// Drafts contain selected editor fields only, never form or session tokens.
(() => {
    const bar = document.querySelector('[data-quiz-draft]');
    const cache = window.flowCache;
    const form = document.querySelector('#theory-form, #attempt, #note-form');
    if (!bar || !cache || !form) return;
    const note = form.matches('#note-form');
    const key = (note ? '' : 'quiz:') + bar.dataset.quizDraft;
    let version = note ? form.elements.revision.value :
        form.elements.quiz_revision?.value || bar.dataset.quizDraft;
    const fields = note ? [form.elements.title, form.elements.body] :
        [...form.elements].filter(el => /^(answer|choice)\d*$/.test(el.name));
    const keep = bar.querySelector('[data-keep]');
    const load = bar.querySelector('[data-load]');
    const remove = bar.querySelector('[data-delete]');
    const status = bar.querySelector('[role=status]');
    const values = () => fields.map(el => el.value);
    function read() {
        const raw = cache.draft(key);
        let draft;
        // Leave a damaged local copy removable even when it cannot be loaded.
        try { draft = raw ? JSON.parse(raw) : null; } catch { draft = null; }
        const stale = note && draft && draft.version !== version;
        const usable = (draft?.version === version || stale) && Array.isArray(draft.values) &&
            draft.values.length === fields.length && draft.values.every((v, i) => {
                const el = fields[i];
                return typeof v === 'string' && (el.tagName === 'SELECT' ?
                    [...el.options].some(option => option.value === v) : v.length <= el.maxLength);
            });
        remove.hidden = !raw;
        load.hidden = !usable;
        status.textContent = raw && (stale || !usable) ? bar.dataset.changed : '';
        return usable ? {answers:draft.values, stale} : null;
    }
    function safely(fn) {
        try { fn(); } catch { status.textContent = bar.dataset.error; }
    }
    keep.onclick = () => safely(() => {
        const prior = read();
        const answers = values();
        if (!remove.hidden && JSON.stringify(prior?.answers) !== JSON.stringify(answers) &&
            !confirm(bar.dataset.confirm)) return;
        cache.saveDraft(key, JSON.stringify({version, values:answers}));
        read();
        status.textContent = bar.dataset.saved;
    });
    load.onclick = () => safely(() => {
        const draft = read();
        if (!draft) return;
        const {answers, stale} = draft;
        if ((stale || fields.some((el,i) => el.value && el.value !== answers[i])) &&
            !confirm(bar.dataset.confirm)) return;
        if (stale) {
            // Preserve the newer server copy even if the learner clicks normal Save.
            form.elements.namedItem('id').value = '';
            form.elements.revision.value = '';
            version = 'copy';
        }
        fields.forEach((el,i) => { el.value = answers[i]; });
        form.dispatchEvent(new Event('input', {bubbles:true}));
        status.textContent = stale ? bar.dataset.changed : bar.dataset.loaded;
        (fields.find(el => !el.value) || fields[0])?.focus();
    });
    remove.onclick = () => safely(() => {
        if (!confirm(bar.dataset.confirm)) return;
        cache.saveDraft(key, null);
        read();
    });
    form.addEventListener('input', () => { status.textContent = ''; });
    window.addEventListener('pageshow', () => safely(read));
    window.addEventListener('storage', () => safely(read));
    bar.hidden = false;
    safely(read);
})();

// Let mobile users check a password before submitting it. Mask it again on exit.
for (const label of document.querySelectorAll('[data-show-password]')) {
    const toggle = label.querySelector('input');
    const form = label.closest('form');
    const passwords = form.querySelectorAll('input[type=password]');
    const mask = () => {
        toggle.checked = false;
        passwords.forEach(field => { field.type = 'password'; });
    };
    toggle.addEventListener('change', () => {
        passwords.forEach(field => { field.type = toggle.checked ? 'text' : 'password'; });
    });
    form.addEventListener('submit', mask);
    window.addEventListener('pagehide', mask);
    document.addEventListener('visibilitychange', () => { if (document.hidden) mask(); });
    label.hidden = false;
}
