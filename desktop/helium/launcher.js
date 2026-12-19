const dialog = document.querySelector('dialog');
const input = dialog.querySelector('input');
const results = document.querySelector('#results');
const links = [...document.querySelectorAll('nav a')].map(link => ({
  name: link.textContent.trim(), url: link.href, hint: new URL(link.href).hostname
}));
// The package can prepend a catalog. With none, filter the local shortcuts only.
const engines = [];
if (typeof catalog !== 'undefined') {
  links.push(...catalog.links);
  engines.push(...catalog.engines);
}

let active = 0;
function select(index) {
  const rows = results.children;
  if (!rows.length) {
    input.removeAttribute('aria-activedescendant');
    return;
  }
  active = (index + rows.length) % rows.length;
  for (const row of rows) row.setAttribute('aria-selected', String(row === rows[active]));
  input.setAttribute('aria-activedescendant', rows[active].id);
  rows[active].scrollIntoView({ block: 'nearest' });
}

function render() {
  const query = input.value.trim();
  const [prefix, ...rest] = query.split(/\s+/);
  const scoped = rest.length && engines.find(([key]) => key === prefix.toLowerCase());
  const term = scoped ? rest.join(' ') : query;
  const key = query.toLowerCase();
  const choices = scoped ? [] : links.filter(({ name, alias }) => alias === key || name.toLowerCase().includes(key));
  // Prefer an exact destination (e.g. Issues) over a project-specific match.
  const exact = choices.findIndex(({ name, alias }) => alias === key || name.toLowerCase() === key);
  if (exact > 0) choices.unshift(...choices.splice(exact, 1));
  if (term) {
    for (const [key, name, base] of scoped ? [scoped] : engines) {
      choices.push({ name: `Search ${name} for “${term}”`, hint: key, url: base + encodeURIComponent(term) });
    }
  }
  results.replaceChildren();
  for (const { name, hint, url } of choices) {
    const row = document.createElement('a');
    row.href = url;
    row.tabIndex = -1;
    row.id = `choice-${results.childElementCount}`;
    row.setAttribute('role', 'option');
    const title = document.createElement('span');
    title.textContent = name;
    const detail = document.createElement('small');
    detail.textContent = hint;
    row.append(title, detail);
    results.append(row);
  }
  select(0);
}

function openLauncher() {
  input.value = '';
  dialog.showModal();
  input.focus();
  render();
}
document.querySelector('#open').onclick = openLauncher;
document.querySelector('#close').onclick = () => dialog.close();
dialog.addEventListener('click', event => { if (event.target === dialog) dialog.close(); });
document.addEventListener('keydown', event => {
  if (!dialog.open && event.key === '/' && !event.metaKey && !event.ctrlKey && !event.altKey) {
    event.preventDefault();
    openLauncher();
  }
});
input.addEventListener('input', render);
input.addEventListener('keydown', event => {
  if (event.isComposing) return;
  if (event.key === 'ArrowDown' || event.key === 'ArrowUp') {
    event.preventDefault();
    select(active + (event.key === 'ArrowDown' ? 1 : -1));
  } else if (event.key === 'Enter') {
    event.preventDefault();
    results.children[active]?.click();
  }
});
