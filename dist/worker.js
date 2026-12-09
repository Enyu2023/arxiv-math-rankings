import { createAuthorRanking } from './rankings.js';

const yearCache = new Map();

async function readGzip(path) {
  const response = await fetch(new URL(path, import.meta.url));
  if (!response.ok) throw new Error(`Could not load ${path.split('/').at(-1)} (${response.status}).`);
  const bytes = new Uint8Array(await response.arrayBuffer());
  if (bytes[0] === 0x1f && bytes[1] === 0x8b) {
    const stream = new Blob([bytes]).stream().pipeThrough(new DecompressionStream('gzip'));
    return new Response(stream).json();
  }
  return JSON.parse(new TextDecoder().decode(bytes));
}

function loadYear(year) {
  const data = yearCache.get(year) ?? readGzip(`./data/papers/${year}.json.gz`);
  yearCache.delete(year);
  yearCache.set(year, data);
  if (yearCache.size > 4) yearCache.delete(yearCache.keys().next().value);
  data.catch(() => {
    if (yearCache.get(year) === data) yearCache.delete(year);
  });
  return data;
}

self.onmessage = async ({ data: { start, endBefore, years, fields } }) => {
  try {
    const calculation = createAuthorRanking(start, endBefore, fields);
    if (!fields.length) {
      self.postMessage({ result: calculation.finish() });
      return;
    }
    for (let index = 0; index < years.length; index += 3) {
      const batch = await Promise.all(years.slice(index, index + 3).map(loadYear));
      for (const year of batch) calculation.includeYear(year);
      self.postMessage({ loaded: index + batch.length });
    }
    self.postMessage({ result: calculation.finish() });
  } catch (error) {
    self.postMessage({ error: error.message });
  }
};
