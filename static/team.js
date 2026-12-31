(() => {
    const filter = document.querySelector('#member-filter');
    const rows = [...document.querySelectorAll('[data-member]')];
    if (!filter || !rows.length) return;
    const search = filter.querySelector('input');
    const role = filter.querySelector('select');
    const count = document.querySelector('#member-count');
    const members = rows.map(row => ({
        row,
        text: (row.querySelector('summary').textContent + ' ' + row.dataset.role + ' ' + row.dataset.member).toLowerCase()
    }));
    function update() {
        const query = search.value.trim().toLowerCase();
        let visible = 0;
        for (const {row, text} of members) {
            row.hidden = (role.value && role.value !== row.dataset.role) || !text.includes(query);
            if (!row.hidden) visible++;
        }
        count.textContent = visible ? visible + ' / ' + rows.length : count.dataset.empty;
    }
    filter.hidden = false;
    search.addEventListener('input', update);
    role.addEventListener('change', update);
    filter.querySelector('button').addEventListener('click', () => {
        search.value = role.value = '';
        update();
        search.focus();
    });
    window.addEventListener('pageshow', update);
    update();
})();
