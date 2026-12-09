"""Refresh the author rankings using recent arXiv preprints."""

import argparse
from datetime import date, datetime, timedelta, timezone
import gzip
import json
from pathlib import Path
import re
import time
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen
from xml.etree import ElementTree

from paper_index import CATEGORY_CODES, append_papers, category_mask, name_key


PROJECT = Path(__file__).resolve().parents[1]
DATA_DIR = PROJECT / "dist" / "data" / "papers"
API = "https://export.arxiv.org/api/query"
API_DOCS = "https://info.arxiv.org/help/api/user-manual.html"
BASELINE_END = date(2026, 9, 30)
ATOM = "{http://www.w3.org/2005/Atom}"
ARXIV = "{http://arxiv.org/schemas/atom}"
SEARCH = "{http://a9.com/-/spec/opensearch/1.1/}"
PAGE_SIZE = 1000
WEEK_LENGTH = 7
REFRESH_DAYS = 14


class ArxivClient:
    def __init__(self):
        self.last_request = float("-inf")

    def page(self, first, last, offset):
        params = urlencode(
            {
                "search_query": (
                    "(cat:math.* OR cat:cs.IT OR cat:math-ph) AND "
                    f"submittedDate:[{first:%Y%m%d}0000 TO {last:%Y%m%d}2359]"
                ),
                "start": offset,
                "max_results": PAGE_SIZE,
                "sortBy": "submittedDate",
                "sortOrder": "ascending",
            }
        )
        request = Request(
            f"{API}?{params}",
            headers={
                "User-Agent": "arXiv Mathematics Rankings",
                "Accept": "application/atom+xml",
            },
        )
        for attempt in range(4):
            time.sleep(max(0, self.last_request + 3.2 - time.monotonic()))
            self.last_request = time.monotonic()
            try:
                with urlopen(request, timeout=45) as response:
                    root = ElementTree.fromstring(response.read())
                total = int(root.findtext(SEARCH + "totalResults"))
                if root.tag != ATOM + "feed":
                    raise ValueError("arXiv returned an invalid Atom feed")
                return total, root.findall(ATOM + "entry")
            except HTTPError as error:
                if error.code not in (408, 429, 500, 502, 503, 504) or attempt == 3:
                    raise
                retry_after = error.headers.get("Retry-After", "")
                delay = int(retry_after) if retry_after.isdigit() else 2 ** (attempt + 1)
                time.sleep(delay)
            except (URLError, TimeoutError, ElementTree.ParseError, ValueError, TypeError):
                if attempt == 3:
                    raise
                time.sleep(2 ** (attempt + 1))

    def window(self, first, last):
        entries, total = {}, None
        offset = 0
        while total is None or offset < total:
            received_total, page = self.page(first, last, offset)
            if total is not None and total != received_total:
                break
            total = received_total
            if not page:
                break
            for entry in page:
                identifier, day, mask, authors = parse_entry(entry)
                if not first.isoformat() <= day <= last.isoformat():
                    raise ValueError(f"arXiv returned {identifier} outside the requested interval")
                entries[identifier] = (day, mask, authors)
            offset += len(page)

        if len(entries) == total:
            return {identifier: record for identifier, record in entries.items() if record[1]}
        if first == last:
            raise ValueError(f"Incomplete arXiv results for {first}: got {len(entries)}, expected {total}")
        midpoint = first + timedelta(days=(last - first).days // 2)
        print(f"Retrying {first} to {last} in smaller windows.", flush=True)
        return self.window(first, midpoint) | self.window(midpoint + timedelta(days=1), last)


def parse_entry(entry):
    raw_id = entry.findtext(ATOM + "id", "")
    match = re.fullmatch(r"https?://arxiv[.]org/abs/(.+?)(?:v\d+)?", raw_id)
    if not match:
        raise ValueError(f"arXiv returned an invalid record ({raw_id})")
    identifier = match.group(1)
    stamp = datetime.fromisoformat(entry.findtext(ATOM + "published"))
    if stamp.tzinfo is None:
        raise ValueError(f"arXiv returned an undated record ({identifier})")
    day = stamp.astimezone(timezone.utc).date().isoformat()
    nodes = [*entry.findall(ATOM + "category"), *entry.findall(ARXIV + "primary_category")]
    if not nodes:
        raise ValueError(f"arXiv did not return categories ({identifier})")
    mask = category_mask(node.get("term", "") for node in nodes)
    if not mask:
        return identifier, day, 0, []
    authors = [name.text for name in entry.findall(ATOM + "author/" + ATOM + "name") if name.text]
    if not authors:
        raise ValueError(f"arXiv returned no named authors for {identifier}")
    return identifier, day, mask, authors


def write_atomic(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_bytes(data)
    temporary.replace(path)


def json_bytes(data):
    return json.dumps(data, ensure_ascii=False, separators=(",", ":")).encode()


def harvest(cache_dir, first, last, refresh):
    client = ArxivClient()
    result = {}
    refresh_from = last - timedelta(days=REFRESH_DAYS - 1)
    window_count = (last - first).days // WEEK_LENGTH + 1
    for window_index in reversed(range(window_count)):
        window_start = first + timedelta(days=window_index * WEEK_LENGTH)
        week_end = window_start + timedelta(days=WEEK_LENGTH - 1)
        window_end = min(week_end, last)
        cache = cache_dir / f"{window_start}_{week_end}.json"

        batch = None
        if not refresh and window_end < refresh_from and cache.is_file():
            cached = json.loads(cache.read_bytes())
            if cached.get("schema") == "paper-masks-v1" and cached["through"] == window_end.isoformat():
                batch = cached["records"]

        origin = "cache"
        if batch is None:
            batch = client.window(window_start, window_end)
            write_atomic(cache, json_bytes({"schema": "paper-masks-v1", "through": window_end.isoformat(), "records": batch}))
            origin = "arXiv"

        start_key, end_key = window_start.isoformat(), window_end.isoformat()
        if any(not start_key <= day <= end_key for day, _, _ in batch.values()):
            raise ValueError(f"Records outside the expected dates for window {window_start} to {window_end}")
        if result.keys() & batch.keys():
            raise ValueError("A paper appeared in more than one arXiv date window")
        result.update(batch)
        print(f"{window_start} to {window_end}: {len(batch):,} preprints ({origin})", flush=True)
    return result


def read_gzip(path):
    with gzip.open(path, "rt", encoding="utf-8") as data:
        return json.load(data)


def update_data(records, queried_through, data_dir):
    metadata = json.loads((data_dir / "metadata.json").read_bytes())
    if metadata["category_codes"] != list(CATEGORY_CODES):
        raise ValueError("The historical index and arXiv refresh use different category codes")
    baseline_date = BASELINE_END.isoformat()
    last_day = max(date.fromisoformat(record[0]) for record in records.values())
    previous_last_day = date.fromisoformat(metadata["max_date"])
    if not BASELINE_END < last_day <= queried_through:
        raise ValueError("The new records do not extend the previous snapshot within the requested range")
    if last_day < previous_last_day:
        raise ValueError("The source no longer reaches the most recently available submission date")

    recent_days = {}
    for offset in range(1, (last_day - BASELINE_END).days + 1):
        recent_days[(BASELINE_END + timedelta(days=offset)).isoformat()] = []
    for _, (day, mask, authors) in sorted(records.items()):
        recent_days[day].append((mask, authors))

    now = datetime.now(timezone.utc).isoformat(timespec="seconds")

    years = list(range(metadata["years"][0], last_day.year + 1))
    paper_total = 0
    author_keys = set()
    encoded_years = {}
    for year_number in years:
        path = data_dir / f"{year_number}.json.gz"
        if year_number <= BASELINE_END.year:
            year = read_gzip(path)
        else:
            year = {"authors": [], "days": {}}
        if year_number == BASELINE_END.year:
            year["days"] = {day: rows for day, rows in year["days"].items() if day <= baseline_date}
            baseline_names = 1 + max((author for rows in year["days"].values() for _, *authors in rows for author in authors), default=-1)
            year["authors"] = year["authors"][:baseline_names]
        if year_number >= BASELINE_END.year:
            series = {day: papers for day, papers in recent_days.items() if int(day[:4]) == year_number}
            append_papers(year, series)
            encoded_years[path] = gzip.compress(json_bytes(year), compresslevel=9, mtime=0)
        paper_total += sum(map(len, year["days"].values()))
        author_keys.update(name_key(name) for name in year["authors"])

    baseline_total = metadata.get("baseline_paper_count", metadata["paper_count"])
    if paper_total != baseline_total + len(records):
        raise ValueError("The updated author paper count does not add up to the baseline plus new records")
    metadata.update(
        {
            "max_date": last_day.isoformat(),
            "years": years,
            "generated_at": now,
            "paper_count": paper_total,
            "author_identity_count": len(author_keys),
            "baseline_generated_at": metadata.get("baseline_generated_at", metadata["generated_at"]),
            "baseline_paper_count": baseline_total,
            "recent_from": (BASELINE_END + timedelta(days=1)).isoformat(),
            "recent_paper_count": len(records),
            "recent_checked_through": queried_through.isoformat(),
            "recent_retrieved_at": now,
            "recent_source_url": API_DOCS,
        }
    )
    for path, encoded in encoded_years.items():
        write_atomic(path, encoded)
    write_atomic(data_dir / "metadata.json", json_bytes(metadata))
    print(f"Author rankings now include {len(records):,} recent preprints through {last_day}.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--through", type=date.fromisoformat, default=datetime.now(timezone.utc).date())
    parser.add_argument(
        "--cache",
        type=Path,
        default=PROJECT / ".arxiv-cache",
        help="Directory for weekly arXiv data. By default, windows overlapping the last 14 days are fetched again.",
    )
    parser.add_argument("--refresh", action="store_true", help="Fetch every date window from arXiv.")
    parser.add_argument("--cache-only", action="store_true", help="Fetch and validate records without writing ranking data.")
    parser.add_argument("--data-dir", type=Path, default=DATA_DIR)
    options = parser.parse_args()
    if options.through <= BASELINE_END:
        parser.error("--through must be after the original snapshot")
    records = harvest(options.cache, BASELINE_END + timedelta(days=1), options.through, options.refresh)
    if not records:
        raise SystemExit("No math preprints matched the requested dates.")
    if options.cache_only:
        print(f"Cached {len(records):,} arXiv papers through {max(record[0] for record in records.values())}.")
        return
    update_data(records, options.through, options.data_dir)


if __name__ == "__main__":
    main()
