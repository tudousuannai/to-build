"""Compare handled records in two modern ASCII DXF exports locally."""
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


def inventory(path):
    records = {}
    handles = set()
    seen = set()
    current = None
    ended = False
    # Latin-1 maps bytes one-to-one, including legacy code pages.
    with path.open(encoding="latin1") as stream:
        for tags in group_tags(ascii_tags_loader(stream)):
            kind = tags[0].value
            if ended:
                raise ValueError("Unexpected record after EOF")
            if kind == "SECTION":
                current_name = tags.get_first_value(2, None)
                if current or not current_name or current_name in seen:
                    raise ValueError("Invalid or repeated DXF section")
                current = current_name
                seen.add(current)
            elif kind == "ENDSEC":
                if not current:
                    raise ValueError("Unexpected ENDSEC")
                current = None
            elif kind == "EOF":
                if current:
                    raise ValueError("Unclosed DXF section")
                ended = True
            elif not current:
                raise ValueError("Record outside a DXF section")
            elif current in SECTIONS and kind != "ENDTAB":
                handle = tags.get_first_value(105 if kind == "DIMSTYLE" else 5, "")
                if not re.fullmatch("[0-9a-fA-F]+", handle) or int(handle, 16) in handles:
                    raise ValueError("Missing, invalid or duplicate handle")
                handles.add(int(handle, 16))
                digest = sha256()
                for code, value in tags:
                    digest.update(f"{code}\n{value}\n".encode("latin1"))
                records[current, kind, int(handle, 16)] = digest.digest()
    if not ended or "ENTITIES" not in seen or not records:
        raise ValueError("Incomplete or empty DXF inventory")
    return records, sorted(seen - SECTIONS)


def compare(first, second):
    before, omitted_before = inventory(first)
    after, omitted_after = inventory(second)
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
        "before": len(before),
        "after": len(after),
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
