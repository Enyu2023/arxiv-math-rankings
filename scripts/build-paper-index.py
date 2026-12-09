"""Build the historical paper-level author index from the arXiv metadata snapshot."""

import argparse
from collections import defaultdict
from datetime import date, datetime, timezone
from email.utils import parsedate_to_datetime
import gzip
from http.client import IncompleteRead
import json
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory
import time
from urllib.error import URLError
from urllib.request import Request, urlopen
from zipfile import ZipFile

from paper_index import CATEGORY_CODES, append_papers, category_mask, name_key


PROJECT = Path(__file__).resolve().parents[1]
DATA_DIR = PROJECT / "dist" / "data" / "papers"
FIRST_DAY = date(2010, 1, 1)
LAST_DAY = date(2026, 9, 30)
SNAPSHOT_VERSION = 315
SNAPSHOT_URL = "https://www.kaggle.com/datasets/Cornell-University/arxiv"
DOWNLOAD_URL = (
    "https://www.kaggle.com/api/v1/datasets/download/Cornell-University/arxiv"
    f"?datasetVersionNumber={SNAPSHOT_VERSION}"
)
MEMBER_NAME = "arxiv-metadata-oai-snapshot.json"


def download_snapshot(path):
    for attempt in range(3):
        offset = path.stat().st_size if path.exists() else 0
        headers = {"User-Agent": "arXiv Mathematics Rankings"}
        if offset:
            headers["Range"] = f"bytes={offset}-"
        print(f"Downloading arXiv metadata snapshot v{SNAPSHOT_VERSION} from byte {offset:,}.", flush=True)
        request = Request(DOWNLOAD_URL, headers=headers)
        try:
            with urlopen(request, timeout=60) as response:
                mode = "wb"
                expected = response.headers.get("Content-Length")
                if response.status == 206:
                    content_range = response.headers.get("Content-Range", "")
                    if not content_range.startswith(f"bytes {offset}-"):
                        raise OSError(f"Unexpected Kaggle download range {content_range!r}")
                    expected = content_range.rsplit("/", 1)[-1]
                    mode = "ab"
                with path.open(mode) as output:
                    shutil.copyfileobj(response, output, length=1024 * 1024)
            if expected and expected.isdecimal() and path.stat().st_size != int(expected):
                raise OSError("Kaggle returned an incomplete download")
            print(f"Downloaded {path.stat().st_size:,} bytes.", flush=True)
            return
        except (URLError, TimeoutError, OSError, IncompleteRead):
            if attempt == 2:
                raise
            time.sleep(2 ** (attempt + 1))


def first_submission(paper):
    first_version = paper["versions"][0]
    if first_version["version"] != "v1":
        raise ValueError(f"Missing first-version timestamp for {paper['id']}")
    stamp = parsedate_to_datetime(first_version["created"])
    if stamp.tzinfo is None:
        stamp = stamp.replace(tzinfo=timezone.utc)
    return stamp.astimezone(timezone.utc).date()


def author_names(paper):
    names = []
    for parsed in paper["authors_parsed"]:
        family, given, suffix = parsed[:3]
        name = " ".join(" ".join((given, family, suffix)).split())
        if name:
            names.append(name)
    if not names:
        raise ValueError(f"No structured author names on arXiv paper {paper['id']}")
    return names


def load_snapshot(path):
    papers_by_year = defaultdict(lambda: defaultdict(list))
    seen_ids = set()
    duplicates = 0
    with ZipFile(path) as archive, archive.open(MEMBER_NAME) as lines:
        for line in lines:
            paper = json.loads(line)
            mask = category_mask(paper["categories"].split())
            if not mask:
                continue
            day = first_submission(paper)
            if not FIRST_DAY <= day <= LAST_DAY:
                continue
            paper_id = paper["id"]
            if not isinstance(paper_id, str) or not paper_id:
                raise ValueError(f"Invalid arXiv paper identifier {paper_id!r}")
            if paper_id in seen_ids:
                duplicates += 1
                continue
            seen_ids.add(paper_id)
            papers_by_year[day.year][day.isoformat()].append((mask, author_names(paper)))
    if not seen_ids:
        raise ValueError("The snapshot contained no matching math papers")
    print(f"Read {len(seen_ids):,} unique papers and skipped {duplicates:,} duplicate records.", flush=True)
    return papers_by_year, len(seen_ids)


def write_json(path, payload, *, compress=False):
    encoded = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode()
    if compress:
        encoded = gzip.compress(encoded, compresslevel=6, mtime=0)
    path.write_bytes(encoded)


def validate_shard(shard):
    authors = shard["authors"]
    mask_limit = 1 << len(CATEGORY_CODES)
    papers = 0
    for entries in shard["days"].values():
        papers += len(entries)
        for mask, *indexes in entries:
            if not 0 < mask < mask_limit:
                raise ValueError(f"Invalid category mask {mask}")
            if not indexes or len(set(indexes)) != len(indexes) or not all(
                0 <= index < len(authors) for index in indexes
            ):
                raise ValueError(f"Invalid author indexes in a paper row: {indexes}")
    return papers


def build_index(snapshot, data_dir):
    papers_by_year, unique_papers = load_snapshot(snapshot)
    years = list(range(FIRST_DAY.year, LAST_DAY.year + 1))
    all_authors = set()
    emitted_papers = 0
    data_dir.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix="paper-index-", dir=data_dir.parent) as staging_dir:
        staging = Path(staging_dir)
        for year in years:
            raw = papers_by_year.pop(year, {})
            shard = {"authors": [], "days": {}}
            append_papers(shard, dict(sorted(raw.items())))
            count = validate_shard(shard)
            emitted_papers += count
            all_authors.update(name_key(name) for name in shard["authors"])
            write_json(staging / f"{year}.json.gz", shard, compress=True)
            print(f"{year}: {count:,} papers and {len(shard['authors']):,} author names.", flush=True)

        if emitted_papers != unique_papers:
            raise ValueError("The paper shards do not match the deduplicated paper total")
        stamp = datetime.now(timezone.utc).isoformat(timespec="seconds")
        metadata = {
            "min_date": FIRST_DAY.isoformat(),
            "max_date": LAST_DAY.isoformat(),
            "generated_at": stamp,
            "paper_count": unique_papers,
            "author_identity_count": len(all_authors),
            "years": years,
            "category_codes": CATEGORY_CODES,
            "baseline_paper_count": unique_papers,
            "baseline_generated_at": stamp,
            "baseline_max_date": LAST_DAY.isoformat(),
            "baseline_snapshot_version": SNAPSHOT_VERSION,
            "identity_basis": "normalized arXiv display name",
            "source_url": SNAPSHOT_URL,
        }
        write_json(staging / "metadata.json", metadata)
        for year in years:
            (staging / f"{year}.json.gz").replace(data_dir / f"{year}.json.gz")
        (staging / "metadata.json").replace(data_dir / "metadata.json")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--zip", type=Path, help=f"Use a local arXiv metadata snapshot v{SNAPSHOT_VERSION} ZIP.")
    parser.add_argument("--data-dir", type=Path, default=DATA_DIR, help="Directory for the index shards and metadata.")
    options = parser.parse_args()
    if options.zip:
        build_index(options.zip, options.data_dir)
    else:
        with TemporaryDirectory(prefix="arxiv-snapshot-") as download_dir:
            archive = Path(download_dir) / "arxiv.zip"
            download_snapshot(archive)
            build_index(archive, options.data_dir)


if __name__ == "__main__":
    main()
