const initialRows = 10;
const formatNumber = new Intl.NumberFormat('en-US');

function node(tag, text, className) {
  const result = document.createElement(tag);
  if (text !== undefined) result.textContent = text;
  if (className) result.className = className;
  return result;
}

function button(text, click) {
  const result = node('button', text, 'text-button');
  result.type = 'button';
  result.addEventListener('click', click);
  return result;
}

function authorLeaderboard(selection, names, leaderboard) {
  const { count, leaders, papers } = leaderboard;
  const id = 'comparison-heading';
  const section = node('section', undefined, 'comparison-field');
  const heading = node('div', undefined, 'comparison-heading');
  const [firstCode] = selection;
  const single = selection.length === 1;
  const title = node('h3', single ? names.get(firstCode) : 'Combined author ranking');
  title.id = id;
  if (single) title.append(' ', node('span', firstCode, 'field-code'));
  section.setAttribute('aria-labelledby', id);
  heading.append(title);
  if (!single) {
    const categories = selection.length <= 3 ? selection.map((code) => names.get(code)).join(', ') : `${selection.length} selected subfields`;
    heading.append(node('p', categories));
  }
  const papersLabel = `${formatNumber.format(papers)} unique ${papers === 1 ? 'paper' : 'papers'}`;
  const authorsLabel = `${formatNumber.format(count)} active author ${count === 1 ? 'name' : 'names'}`;
  const rankingLabel = count > leaders.length ? ` · Top ${formatNumber.format(leaders.length)} ranked` : '';
  heading.append(node('p', `${papersLabel} · ${authorsLabel}${rankingLabel}`));
  section.append(heading);
  if (leaders.length === 0) {
    section.append(node('p', 'No authors found for this selection and period.', 'empty'));
    return section;
  }

  const table = node('table', undefined, 'rankings authors');
  table.setAttribute('aria-labelledby', id);
  const header = node('thead');
  const headerRow = node('tr');
  for (const [label, className] of [['Rank', 'rank'], ['Author', undefined], ['Papers', 'value']]) {
    const cell = node('th', label, className);
    cell.scope = 'col';
    headerRow.append(cell);
  }
  header.append(headerRow);
  const body = node('tbody');
  body.id = `${id}-rows`;
  table.append(header, body);
  section.append(table);

  let expanded = false;
  function renderRows() {
    const visible = expanded ? leaders : leaders.slice(0, initialRows);
    const rows = visible.map(({ rank, name, count }) => {
      const row = node('tr');
      row.append(node('td', formatNumber.format(rank), 'rank'), node('td', name, 'name'), node('td', formatNumber.format(count), 'value'));
      return row;
    });
    body.replaceChildren(...rows);
  }

  if (leaders.length > initialRows) {
    const footer = node('div', undefined, 'panel-footer');
    const more = button('', () => {
      expanded = !expanded;
      renderRows();
      labelButton();
    });
    function labelButton() {
      more.textContent = expanded ? 'Show fewer' : `Show all ${formatNumber.format(leaders.length)}`;
      more.setAttribute('aria-expanded', String(expanded));
    }
    more.setAttribute('aria-controls', body.id);
    labelButton();
    footer.append(more);
    section.append(footer);
  }
  renderRows();
  return section;
}

export function createAuthorComparison({ container, fields, onChange }) {
  const names = new Map(fields);
  let selected = [];
  const chooser = node('details', undefined, 'comparison-picker');
  const summary = node('summary');
  const actions = node('div', undefined, 'comparison-actions');
  const chooseAll = button(`Select all ${fields.length}`, () => updateSelection([...selected, ...names.keys()]));
  const clear = button('Clear selection', () => updateSelection([]));
  actions.append(chooseAll, clear);
  const options = node('div', undefined, 'comparison-options');
  options.setAttribute('role', 'group');
  options.setAttribute('aria-label', 'Subfields to include');
  const inputs = new Map();
  for (const [code, name] of fields) {
    const label = node('label');
    const checkbox = node('input');
    checkbox.type = 'checkbox';
    checkbox.value = code;
    checkbox.addEventListener('change', () => {
      updateSelection(checkbox.checked ? [...selected, code] : selected.filter((current) => current !== code));
    });
    label.append(checkbox, node('span', `${name} (${code})`));
    options.append(label);
    inputs.set(code, checkbox);
  }
  chooser.append(summary, actions, options);
  const results = node('div', undefined, 'comparison-grid');
  container.replaceChildren(chooser, results);

  function setSelection(selectedCodes) {
    selected = [...new Set(selectedCodes.filter((code) => names.has(code)))];
    summary.textContent = `Choose subfields (${selected.length} selected)`;
    const selectedSet = new Set(selected);
    for (const [code, input] of inputs) input.checked = selectedSet.has(code);
  }

  function updateSelection(selectedCodes) {
    setSelection(selectedCodes);
    onChange([...selected]);
  }

  function setBusy(busy) {
    results.setAttribute('aria-busy', String(busy));
  }

  function render(leaderboard, selectedCodes) {
    setSelection(selectedCodes);
    if (selected.length === 0) {
      results.replaceChildren(node('p', 'Choose at least one subfield to show its author rankings.', 'empty'));
      return;
    }
    results.replaceChildren(authorLeaderboard(selected, names, leaderboard));
  }

  return { render, setSelection, setBusy };
}
