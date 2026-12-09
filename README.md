# arXiv Mathematics Author Rankings

Rank authors across one, several, or all 32 arXiv mathematics subfields. Choose the start and end months, then select **Update rankings**. Both months are included. Use **Choose subfields** to set which categories feed the combined leaderboard.

## Run locally

Install Python 3 if needed and run the local server from this folder.

```text
python -m http.server 8000 --bind 127.0.0.1 --directory dist
```

Open [the local rankings page](http://127.0.0.1:8000/) in a current browser. The app calculates rankings locally from bundled data. Open it over HTTP so browser workers and data requests can load.

## Sources and counting

A preprint qualifies when any selected category appears in its arXiv record, including cross-lists. Each qualifying arXiv ID counts once per coauthor in its UTC month of first submission. The arXiv aliases `cs.IT` and `math-ph` are grouped under `math.IT` and `math.MP`. Matching normalized display names are grouped and can represent different people. Equal counts share a ranking. The leaderboard shows up to 50 authors.

January 2010 through September 2026 uses the [arXiv metadata snapshot on Kaggle](https://www.kaggle.com/datasets/Cornell-University/arxiv). From October 2026 onward, records come from the [arXiv API](https://info.arxiv.org/help/api/index.html). The app displays the latest covered submission date. The current month remains partial while arXiv continues to announce new submissions.

## GitHub Pages refresh

The [public author rankings](https://enyu2023.github.io/arxiv-math-rankings/) are published by the **Refresh and publish rankings** workflow. It refreshes the arXiv records daily at 05:17 UTC and can also be run manually from the repository’s Actions tab. The site keeps its previous deployment if a refresh fails.

## Refresh a local copy

Run the updater from the program folder with an internet connection.

```text
python scripts/refresh-arxiv-data.py --cache .arxiv-cache
```

It refreshes recent submissions and reuses previously fetched weeks. Add `--refresh` to fetch the entire period since October 2026 again. The arXiv API limits how fast it can be queried, so the first refresh can take several minutes. Reload the local page after the script completes.
