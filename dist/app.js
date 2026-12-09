import { createAuthorComparison } from './compare.js';
import { FIELD_NAMES } from './rankings.js';

const byId = (id) => document.getElementById(id);
const form = byId('date-form');
const start = byId('start');
const end = byId('end');
const apply = byId('apply');
const errorBox = byId('error');
const status = byId('status');
const resultsNode = byId('comparison');
const presets = [...document.querySelectorAll('[data-preset]')];
const monthName = new Intl.DateTimeFormat('en-US', { month: 'short', year: 'numeric', timeZone: 'UTC' });
const dateName = new Intl.DateTimeFormat('en-US', { month: 'short', day: 'numeric', year: 'numeric', timeZone: 'UTC' });
const monthPattern = /^\d{4}-(0[1-9]|1[0-2])$/;
const params = new URLSearchParams(location.search);
const fieldOptions = Object.entries(FIELD_NAMES).sort((a, b) => a[1].localeCompare(b[1], 'en'));
const defaultFields = ['math.QA'];
const requestedFields = params.get('fields') ?? params.get('field');
let selectedFields = requestedFields === null ? defaultFields : [...new Set(requestedFields.split(',').filter((code) => Object.hasOwn(FIELD_NAMES, code)))];
let metadata;
let worker;
let activeQuery;
let displayedQuery;
let comparison;
let calculating = false;
let queuedQuery;

function formatMonth(month) {
  return monthName.format(new Date(`${month}-01T00:00:00Z`));
}

function formatDate(date) {
  return dateName.format(new Date(`${date}T00:00:00Z`));
}

function shiftMonth(month, delta) {
  const [year, index] = month.split('-').map(Number);
  return new Date(Date.UTC(year, index - 1 + delta, 1)).toISOString().slice(0, 7);
}

function lastDayOfMonth(month) {
  const [year, index] = month.split('-').map(Number);
  return new Date(Date.UTC(year, index, 0)).toISOString().slice(0, 10);
}

function setError(message = '') {
  errorBox.hidden = !message;
  errorBox.textContent = message;
}

function setBusy(busy) {
  calculating = busy;
  apply.disabled = busy;
  for (const button of presets) button.disabled = busy;
  resultsNode.setAttribute('aria-busy', String(busy));
  comparison?.setBusy(busy);
}

function updateUrl() {
  const url = new URL(location.href);
  url.searchParams.delete('field');
  url.searchParams.set('start', displayedQuery.first);
  url.searchParams.set('end', displayedQuery.last);
  url.searchParams.set('fields', displayedQuery.fields.join(','));
  history.replaceState(null, '', url);
}

function showResult(result) {
  displayedQuery = activeQuery;
  const { first, last } = displayedQuery;
  const range = first === last ? formatMonth(first) : `${formatMonth(first)} – ${formatMonth(last)}`;
  const partial = last === end.max && metadata.max_date < lastDayOfMonth(last);
  byId('period').textContent = partial ? `${range} · partial through ${formatDate(metadata.max_date)}` : range;
  status.textContent = '';
  comparison.render(result, displayedQuery.fields);
  updateUrl();
}

function handleFailure(message) {
  setError(message);
  status.textContent = '';
}

function calculate() {
  if (calculating) return;
  const first = start.value;
  const last = end.value;
  if (![first, last].every((month) => monthPattern.test(month) && month >= start.min && month <= end.max)) {
    setError(`Choose months from ${formatMonth(start.min)} to ${formatMonth(end.max)}.`);
    return;
  }
  if (first > last) {
    setError('The start month must be on or before the end month.');
    return;
  }
  setError();
  calculateRange(first, last);
}

function calculateRange(first, last) {
  const years = metadata.years.filter((year) => year >= Number(first.slice(0, 4)) && year <= Number(last.slice(0, 4)));
  const query = { first, last, years, fields: [...selectedFields] };
  if (calculating) {
    queuedQuery = query;
    return;
  }
  if (!worker) {
    worker = new Worker(new URL('./worker.js', import.meta.url), { type: 'module' });
    worker.onmessage = ({ data }) => {
      if (data.loaded !== undefined) {
        status.textContent = `Loading snapshot (${data.loaded} of ${activeQuery.years.length} years)…`;
        return;
      }
      setBusy(false);
      if (queuedQuery) {
        const next = queuedQuery;
        queuedQuery = undefined;
        sendQuery(next);
        return;
      }
      if (data.error) handleFailure(data.error);
      else showResult(data.result);
    };
    worker.onerror = () => {
      worker.terminate();
      worker = undefined;
      queuedQuery = undefined;
      setBusy(false);
      handleFailure('Could not calculate rankings. Try updating the rankings again.');
    };
  }
  sendQuery(query);
}

function sendQuery(query) {
  activeQuery = query;
  setBusy(true);
  status.textContent = 'Calculating rankings…';
  worker.postMessage({ start: `${query.first}-01`, endBefore: `${shiftMonth(query.last, 1)}-01`, years: query.years, fields: query.fields });
}

form.addEventListener('submit', (event) => {
  event.preventDefault();
  calculate();
});
for (const button of presets) {
  button.addEventListener('click', () => {
    const latest = end.max;
    end.value = latest;
    const trailingYear = shiftMonth(latest, -11);
    start.value = { latest, year: trailingYear < start.min ? start.min : trailingYear, all: start.min }[button.dataset.preset];
    calculate();
  });
}

async function initialize() {
  const response = await fetch('./data/papers/metadata.json', { cache: 'no-cache' });
  if (!response.ok) throw new Error('Could not load snapshot dates. Reload the page to try again.');
  metadata = await response.json();
  if (JSON.stringify(metadata.category_codes) !== JSON.stringify(Object.keys(FIELD_NAMES))) {
    throw new Error('The data snapshot uses a different set of arXiv categories. Reload the page to try again.');
  }
  const minimum = metadata.min_date.slice(0, 7);
  const maximum = metadata.max_date.slice(0, 7);
  for (const control of [start, end]) {
    control.min = minimum;
    control.max = maximum;
    control.disabled = false;
  }
  const requestedStart = params.get('start');
  const requestedEnd = params.get('end');
  const validRange = [requestedStart, requestedEnd].every((month) => monthPattern.test(month) && month >= minimum && month <= maximum) && requestedStart <= requestedEnd;
  start.value = validRange ? requestedStart : maximum;
  end.value = validRange ? requestedEnd : maximum;
  byId('snapshot-label').textContent = `Through ${formatDate(metadata.max_date)}`;
  byId('coverage').textContent = `Available ${formatMonth(minimum)} – ${formatMonth(maximum)}`;
  comparison = createAuthorComparison({
    container: resultsNode,
    fields: fieldOptions,
    onChange(codes) {
      selectedFields = codes;
      const range = queuedQuery ?? activeQuery;
      setError();
      calculateRange(range.first, range.last);
    },
  });
  comparison.setSelection(selectedFields);
  calculate();
}

initialize().catch((error) => {
  resultsNode.setAttribute('aria-busy', 'false');
  handleFailure(error.message);
});
