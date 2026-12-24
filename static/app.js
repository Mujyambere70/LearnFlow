const root = document.documentElement;
const theme = document.querySelector('#theme');
const isDark = () => root.dataset.theme === 'dark' ||
    (root.dataset.theme === 'auto' && matchMedia('(prefers-color-scheme: dark)').matches);
theme.setAttribute('aria-pressed', String(isDark()));
theme.onclick = () => {
    root.dataset.theme = isDark() ? 'light' : 'dark';
    localStorage.theme = root.dataset.theme;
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
