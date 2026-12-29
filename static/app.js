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
