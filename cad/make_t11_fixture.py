"""Create the synthetic input drawing for the T11 AutoCAD check."""

from argparse import ArgumentParser
from pathlib import Path

import ezdxf


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("destination", type=Path)
    args = parser.parse_args()
    if args.destination.suffix.lower() != ".dxf":
        parser.error("destination must have the .dxf extension")

    drawing = ezdxf.new("R2018", units=4)
    for name in ("SKETCH_INNER", "SKETCH_OUTER", "UNRELATED"):
        drawing.layers.new(name)
    model = drawing.modelspace()
    model.add_lwpolyline(
        [(0, 0), (800, 0), (800, 1400), (0, 1400)],
        close=True,
        dxfattribs={"layer": "SKETCH_INNER"},
    )
    outer = [(-200, -200), (1000, -200), (1000, 1700), (-200, 1700)]
    for first, second in zip(outer, outer[1:] + outer[:1]):
        model.add_line(first, second, dxfattribs={"layer": "SKETCH_OUTER"})
    model.add_line((-500, 0), (-400, 100), dxfattribs={"layer": "UNRELATED"})
    with args.destination.open("x", encoding="utf-8") as stream:
        drawing.write(stream)


if __name__ == "__main__":
    main()
