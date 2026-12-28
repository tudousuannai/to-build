"""Compare handled records and ordered metadata sections in two modern ASCII DXF exports locally."""
import argparse
from collections import Counter, defaultdict
from hashlib import sha256
import json
from pathlib import Path
import re

from ezdxf.lldxf.const import DXFError
from ezdxf.lldxf.tagger import ascii_tags_loader
from ezdxf.lldxf.tags import group_tags


SECTIONS = {"BLOCKS", "ENTITIES", "OBJECTS", "TABLES"}


ORDERED_SECTIONS = {"HEADER", "CLASSES", "ACDSDATA"}


def update_digest(digest, tags):
    for code, value in tags:
        digest.update(f"{code}\n{value}\n".encode("latin1"))


def inventory(path):
    records = {}
    metadata = {}
    handles = set()
    seen = set()
    current = None
    ended = False
    # Latin-1 maps bytes one-to-one, including legacy code pages.
    with path.open(encoding="latin1") as stream:
        for tags in group_tags(ascii_tags_loader(stream)):
            kind = tags[0].value
            if kind in ("ENDSEC", "EOF") and len(tags) != 1:
                raise ValueError("Unexpected tags on DXF terminator")
            if ended:
                raise ValueError("Unexpected record after EOF")
            if kind == "SECTION":
                current_name = tags.get_first_value(2, None)
                if current or not current_name or current_name in seen:
                    raise ValueError("Invalid or repeated DXF section")
                current = current_name
                seen.add(current)
                if current in ORDERED_SECTIONS:
                    section_digest = sha256()
                    update_digest(section_digest, tags)
            elif kind == "ENDSEC":
                if not current:
                    raise ValueError("Unexpected ENDSEC")
                if current in ORDERED_SECTIONS:
                    metadata[current] = section_digest.digest()
                current = None
            elif kind == "EOF":
                if current:
                    raise ValueError("Unclosed DXF section")
                # ezdxf stops reading at EOF even when extra records follow.
                if any(line.strip() for line in stream):
                    raise ValueError("Trailing data after DXF EOF")
                ended = True
            elif not current:
                raise ValueError("Record outside a DXF section")
            elif current in ORDERED_SECTIONS:
                update_digest(section_digest, tags)
            elif current in SECTIONS and kind != "ENDTAB":
                handle = tags.get_first_value(105 if kind == "DIMSTYLE" else 5, "")
                if not re.fullmatch("[0-9a-fA-F]+", handle) or int(handle, 16) in handles:
                    raise ValueError("Missing, invalid or duplicate handle")
                handles.add(int(handle, 16))
                digest = sha256()
                update_digest(digest, tags)
                records[current, kind, int(handle, 16)] = digest.digest()
    if not ended or "ENTITIES" not in seen or not records:
        raise ValueError("Incomplete or empty DXF inventory")
    return records, metadata, sorted(seen - SECTIONS - ORDERED_SECTIONS)


def compare(first, second):
    before, first_sections, omitted_before = inventory(first)
    after, second_sections, omitted_after = inventory(second)
    counts = {"before": len(before), "after": len(after)}
    for records, sections in ((before, first_sections), (after, second_sections)):
        for name, digest in sections.items():
            records[name, "SECTION", None] = digest
    changes = defaultdict(Counter)
    for key in before.keys() | after.keys():
        if before.get(key) == after.get(key):
            continue
        section, kind, _ = key
        if key not in before:
            action = "added"
        elif key not in after:
            action = "removed"
        else:
            action = "changed"
        changes[f"{section}/{kind}"][action] += 1
    return {
        **counts,
        "ordered_sections": {"before": sorted(first_sections), "after": sorted(second_sections)},
        "excluded_sections": {"before": omitted_before, "after": omitted_after},
        "differences": dict(changes),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("first", type=Path)
    parser.add_argument("second", type=Path)
    args = parser.parse_args()
    try:
        report = compare(args.first, args.second)
    except (OSError, ValueError, IndexError, DXFError) as error:
        parser.exit(2, f"Comparison failed ({type(error).__name__}). Check both ASCII DXF files.\n")
    print(json.dumps(report, indent=2, sort_keys=True))
    return int(bool(report["differences"]))


if __name__ == "__main__":
    raise SystemExit(main())
