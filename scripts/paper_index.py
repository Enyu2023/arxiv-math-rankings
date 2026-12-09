"""Shared compact representation for historical and current arXiv paper metadata."""

import re
import unicodedata


CATEGORY_CODES = tuple(f"math.{suffix}" for suffix in (
    "AC", "AG", "AP", "AT", "CA", "CO", "CT", "CV", "DG", "DS", "FA", "GM",
    "GN", "GR", "GT", "HO", "IT", "KT", "LO", "MG", "MP", "NA", "NT", "OA",
    "OC", "PR", "QA", "RA", "RT", "SG", "SP", "ST",
))
MASKS = {code: 1 << index for index, code in enumerate(CATEGORY_CODES)}
MASKS.update({"cs.IT": MASKS["math.IT"], "math-ph": MASKS["math.MP"]})


def category_mask(codes):
    mask = 0
    for code in codes:
        mask |= MASKS.get(code, 0)
    return mask


def name_key(name):
    return re.sub(r"[\s\ufeff]+", " ", unicodedata.normalize("NFKC", name)).strip().lower()


def append_papers(year, days):
    names = year["authors"]
    indexes = {name_key(name): index for index, name in reversed(list(enumerate(names)))}
    for day, papers in days.items():
        rows = []
        for mask, authors in papers:
            by_author = set()
            for name in authors:
                key = name_key(name)
                if not key:
                    continue
                if key not in indexes:
                    indexes[key] = len(names)
                    names.append(name)
                by_author.add(indexes[key])
            if not by_author:
                raise ValueError(f"An indexed paper has no usable authors on {day}")
            rows.append([mask, *sorted(by_author)])
        year["days"][day] = rows
