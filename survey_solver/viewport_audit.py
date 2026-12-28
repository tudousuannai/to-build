"""Compare saved paper space viewport and page settings in two millimetre DXFs."""

import argparse
import json
import math
from pathlib import Path

import ezdxf

from survey_solver.dxf import PRECISION_MM

PAGE_FIELDS = (
    'plot_configuration_file', 'paper_size', 'plot_paper_units', 'plot_rotation',
    'plot_type', 'paper_width', 'paper_height', 'left_margin', 'right_margin',
    'top_margin', 'bottom_margin', 'plot_origin_x_offset', 'plot_origin_y_offset',
    'scale_numerator', 'scale_denominator', 'plot_layout_flags',
)
VIEW_FIELDS = (
    'id', 'status', 'flags', 'center', 'width', 'height', 'view_center_point',
    'view_height', 'view_direction_vector', 'view_target_point', 'view_twist_angle',
)
EXACT = {'id', 'status', 'flags', 'plot_paper_units', 'plot_rotation', 'plot_type',
         'plot_layout_flags', 'plot_configuration_file', 'paper_size'}


def _equal(a, b, field):
    if a is None or b is None:
        return a is b
    if field in EXACT:
        return a == b
    if isinstance(a, (int, float)) and isinstance(b, (int, float)):
        tolerance = (1e-10 if field == 'view_twist_angle' else
                     1e-12 if field in {'view_direction_vector', 'scale_numerator', 'scale_denominator'}
                     else float(PRECISION_MM))
        return math.isfinite(a) and math.isfinite(b) and abs(a - b) <= tolerance
    try:
        left, right = tuple(a), tuple(b)
    except TypeError:
        return a == b
    return len(left) == len(right) and all(_equal(x, y, field) for x, y in zip(left, right))


def _fields(entity, names):
    return {name: getattr(entity.dxf, name, None) for name in names}


def _layouts(doc):
    return {layout.name.casefold(): layout for layout in doc.layouts if not layout.is_modelspace}


def compare(before, after):
    if before.units != ezdxf.units.MM or after.units != ezdxf.units.MM:
        raise ValueError('Both drawings must use millimetres')
    left, right = _layouts(before), _layouts(after)
    rows = []
    for index, name in enumerate(sorted(left.keys() | right.keys())):
        if name not in left or name not in right:
            rows.append({'layout_index': index, 'missing_from': 'before' if name not in left else 'after'})
            continue
        a, b = left[name], right[name]
        pa, pb = (_fields(layout.dxf_layout, PAGE_FIELDS) for layout in (a, b))
        va, vb = ({entity.dxf.handle: _fields(entity, VIEW_FIELDS)
                   for entity in layout.query('VIEWPORT')} for layout in (a, b))
        changed = {}
        for handle in sorted(va.keys() & vb.keys()):
            fields = [field for field in VIEW_FIELDS if not _equal(va[handle][field], vb[handle][field], field)]
            if fields:
                changed[handle] = fields
        rows.append({'layout_index': index, 'viewports_before': len(va), 'viewports_after': len(vb),
                     'page_fields_changed': [f for f in PAGE_FIELDS if not _equal(pa[f], pb[f], f)],
                     'viewports_removed': sorted(va.keys() - vb.keys()),
                     'viewports_added': sorted(vb.keys() - va.keys()), 'viewports_changed': changed})
    return {'layouts': rows, 'rendering_verified': False}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('before', type=Path)
    parser.add_argument('after', type=Path)
    args = parser.parse_args()
    try:
        report = compare(ezdxf.readfile(args.before), ezdxf.readfile(args.after))
    except (OSError, ValueError, ezdxf.DXFError) as error:
        parser.exit(2, f'Cannot compare DXFs: {type(error).__name__}\n')
    print(json.dumps(report, indent=2))
    return int(any(row.get('missing_from') or row.get('page_fields_changed') or
                   row.get('viewports_removed') or row.get('viewports_added') or
                   row.get('viewports_changed') for row in report['layouts']))


if __name__ == '__main__':
    raise SystemExit(main())
