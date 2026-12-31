(() => {
    const filter = document.querySelector('#member-filter');
    const rows = [...document.querySelectorAll('[data-member]')];
    filter.hidden = false;
    filter.querySelector('input').oninput = event => {
        const query = event.target.value.trim().toLowerCase();
        let visible = 0;
        for (const row of rows) {
            row.hidden = !row.querySelector('summary').textContent.toLowerCase().includes(query);
            if (!row.hidden) visible++;
        }
        document.querySelector('#member-count').textContent = visible + ' / ' + rows.length;
    };
})();
