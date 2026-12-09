const names = new Intl.Collator('en', { sensitivity: 'base' });

function addCount(counts, key, count) {
  counts.set(key, (counts.get(key) ?? 0) + count);
}

function ranked(rows) {
  rows.sort((a, b) => b.count - a.count || names.compare(a.name, b.name) || a.name.localeCompare(b.name, 'en'));
  let rank = 0;
  return rows.map((row, index) => {
    if (index === 0 || row.count !== rows[index - 1].count) rank = index + 1;
    return { ...row, rank };
  });
}

function rankAuthors(counts, displayNames) {
  const leaders = [];
  if (!counts.size) return { count: 0, leaders };

  // Tally score frequencies first so only the candidate top 50 need sorting.
  const scoreCounts = new Map();
  for (const count of counts.values()) addCount(scoreCounts, count, 1);
  let candidates = 0;
  let minimum = 1;
  for (const score of [...scoreCounts.keys()].sort((a, b) => b - a)) {
    candidates += scoreCounts.get(score);
    if (candidates >= 50) {
      minimum = score;
      break;
    }
  }
  for (const [id, count] of counts) {
    if (count >= minimum) leaders.push({ name: displayNames.get(id), count });
  }
  return { count: counts.size, leaders: ranked(leaders).slice(0, 50) };
}

export function createAuthorRanking(start, endBefore, fields) {
  const displayNames = new Map();
  const counts = new Map();
  const codes = Object.keys(FIELD_NAMES);
  const selectedMask = fields.reduce((mask, field) => mask | (1 << codes.indexOf(field)), 0);
  let papers = 0;

  function includeYear(year) {
    const keys = [];
    const credited = new Set();
    for (const [date, rows] of Object.entries(year.days)) {
      if (date < start || date >= endBefore) continue;
      for (const [mask, ...authors] of rows) {
        if ((mask & selectedMask) === 0) continue;
        papers++;
        credited.clear();
        for (const author of authors) {
          const name = year.authors[author];
          const id = keys[author] ??= name.normalize('NFKC').trim().replace(/\s+/g, ' ').toLocaleLowerCase('en');
          if (!displayNames.has(id)) displayNames.set(id, name);
          credited.add(id);
        }
        for (const id of credited) addCount(counts, id, 1);
      }
    }
  }

  function finish() {
    return { ...rankAuthors(counts, displayNames), papers };
  }

  return { includeYear, finish };
}

export const FIELD_NAMES = {
  'math.AC': 'Commutative Algebra',
  'math.AG': 'Algebraic Geometry',
  'math.AP': 'Analysis of PDEs',
  'math.AT': 'Algebraic Topology',
  'math.CA': 'Classical Analysis and ODEs',
  'math.CO': 'Combinatorics',
  'math.CT': 'Category Theory',
  'math.CV': 'Complex Variables',
  'math.DG': 'Differential Geometry',
  'math.DS': 'Dynamical Systems',
  'math.FA': 'Functional Analysis',
  'math.GM': 'General Mathematics',
  'math.GN': 'General Topology',
  'math.GR': 'Group Theory',
  'math.GT': 'Geometric Topology',
  'math.HO': 'History and Overview',
  'math.IT': 'Information Theory',
  'math.KT': 'K-Theory and Homology',
  'math.LO': 'Logic',
  'math.MG': 'Metric Geometry',
  'math.MP': 'Mathematical Physics',
  'math.NA': 'Numerical Analysis',
  'math.NT': 'Number Theory',
  'math.OA': 'Operator Algebras',
  'math.OC': 'Optimization and Control',
  'math.PR': 'Probability',
  'math.QA': 'Quantum Algebra',
  'math.RA': 'Rings and Algebras',
  'math.RT': 'Representation Theory',
  'math.SG': 'Symplectic Geometry',
  'math.SP': 'Spectral Theory',
  'math.ST': 'Statistics Theory',
};
