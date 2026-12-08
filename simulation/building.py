"""Building floor plan on a regular grid (1 cell = 0.4 m x 0.4 m).

Plans are plain text files in simulation/layouts/ so they can be edited by hand. Legend:
    #  wall
    .  floor
    D  doorway inside the building (walkable floor; separates rooms)
    O  furniture / obstacle (not walkable, but a fuel load)
    E  exit door to the outside
    C  floor with a smoke detector on the ceiling above it

Coordinates: x = column (from the left), y = row (from the top). Arrays are indexed [y, x].
"""
from pathlib import Path

import numpy as np

FLOOR, WALL, EXIT, OBSTACLE, DOOR = 0, 1, 2, 3, 4
SYMBOLS = {".": FLOOR, "#": WALL, "E": EXIT, "O": OBSTACLE, "D": DOOR, "C": FLOOR}
LAYOUT_DIR = Path(__file__).resolve().parent / "layouts"
NEIGHBOURS_4 = ((1, 0), (-1, 0), (0, 1), (0, -1))


def load_plan(name_or_rows):
    """Returns the plan as a list of strings: a layout name, a path or a list of rows."""
    if isinstance(name_or_rows, (list, tuple)):
        return list(name_or_rows)
    path = Path(name_or_rows)
    if not path.suffix:
        path = LAYOUT_DIR / f"{name_or_rows}.txt"
    return [row for row in path.read_text(encoding="utf-8").splitlines() if row.strip()]


class Building:
    def __init__(self, plan, closed_exits=()):
        rows = load_plan(plan)
        if len({len(r) for r in rows}) != 1:
            raise ValueError("All rows of the plan must have the same length")
        unknown = {c for r in rows for c in r} - set(SYMBOLS)
        if unknown:
            raise ValueError(f"Unknown symbols in the plan: {sorted(unknown)}")
        self.rows = rows
        # smoke detectors marked in the plan; plans without them get one detector per room (below)
        self.detectors = [(x, y) for y, r in enumerate(rows) for x, ch in enumerate(r) if ch == "C"]
        self.height, self.width = len(rows), len(rows[0])
        self.grid = np.array([[SYMBOLS[c] for c in r] for r in rows], dtype=np.int8)
        exits = self._group(self.grid == EXIT)
        names = self._unique([self._exit_name(cells) for cells in exits])
        unknown_exits = set(closed_exits) - set(names)
        if unknown_exits:
            raise ValueError(f"Unknown exits {sorted(unknown_exits)}; available: {names}")
        for name, cells in zip(names, exits):
            if name in closed_exits:            # a locked door behaves like a wall
                for x, y in cells:
                    self.grid[y, x] = WALL
        self.rows = ["".join(".#EOD"[v] for v in r) for r in self.grid.tolist()]
        self.walkable = np.isin(self.grid, (FLOOR, DOOR, EXIT))
        self.open = self.grid != WALL                  # air can flow (smoke, heat)
        self.exits = self._group(self.grid == EXIT)     # list of lists of (x, y)
        if not self.exits:
            raise ValueError("The plan contains no open exit (E)")
        self.exit_names = self._unique([self._exit_name(cells) for cells in self.exits])
        self.exit_of_cell = {c: k for k, cells in enumerate(self.exits) for c in cells}
        self.rooms = self._group(self.grid == FLOOR)    # areas separated by walls and doorways
        self.room_of_cell = np.full(self.grid.shape, -1, dtype=np.int32)
        for k, cells in enumerate(self.rooms):
            for x, y in cells:
                self.room_of_cell[y, x] = k
        self.main_exit = int(np.argmax([len(c) for c in self.exits]))   # widest exit = entrance
        if not self.detectors:
            self.detectors = [self._centre_cell(cells) for cells in self.rooms]

    # ------------------------------------------------------------------
    def in_bounds(self, x, y):
        return 0 <= x < self.width and 0 <= y < self.height

    def floor_cells(self):
        ys, xs = np.nonzero(self.grid == FLOOR)
        return list(zip(xs.tolist(), ys.tolist()))

    def exit_width_m(self, k, cell_size):
        return len(self.exits[k]) * cell_size

    def is_corridor(self, room):
        """A room is treated as a corridor if it touches an exit directly."""
        return any(self.room_of_cell[y + dy, x + dx] == room
                   for cells in self.exits for x, y in cells for dx, dy in NEIGHBOURS_4
                   if self.in_bounds(x + dx, y + dy))

    def to_dict(self, cell_size):
        """Static description of the building for the web front end."""
        return {
            "width": self.width, "height": self.height, "cell_size_m": cell_size,
            "rows": self.rows,
            "exits": [{"name": n, "cells": [list(c) for c in cells]}
                      for n, cells in zip(self.exit_names, self.exits)],
            "detectors": [list(c) for c in self.detectors],
        }

    @staticmethod
    def _centre_cell(cells):
        """The cell of a room closest to its centre (default detector position)."""
        cx = sum(x for x, _ in cells) / len(cells)
        cy = sum(y for _, y in cells) / len(cells)
        return min(cells, key=lambda c: (c[0] - cx) ** 2 + (c[1] - cy) ** 2)

    # ------------------------------------------------------------------
    def _group(self, mask):
        """Connected components (4-neighbourhood) of a boolean mask, as lists of (x, y)."""
        seen = np.zeros(mask.shape, dtype=bool)
        groups = []
        ys, xs = np.nonzero(mask)
        for start in zip(xs.tolist(), ys.tolist()):
            if seen[start[1], start[0]]:
                continue
            stack, group = [start], []
            seen[start[1], start[0]] = True
            while stack:
                x, y = stack.pop()
                group.append((x, y))
                for dx, dy in NEIGHBOURS_4:
                    nx, ny = x + dx, y + dy
                    if self.in_bounds(nx, ny) and mask[ny, nx] and not seen[ny, nx]:
                        seen[ny, nx] = True
                        stack.append((nx, ny))
            groups.append(sorted(group))
        return groups

    @staticmethod
    def _unique(names):
        """Adds a number to exits on the same side: north-1, north-2, ..."""
        out = []
        for n in names:
            if names.count(n) > 1:
                out.append(f"{n}-{sum(1 for o in out if o.startswith(n + '-')) + 1}")
            else:
                out.append(n)
        return out

    def _exit_name(self, cells):
        x, y = cells[0]
        if x == 0:
            return "west"
        if x == self.width - 1:
            return "east"
        if y == 0:
            return "north"
        if y == self.height - 1:
            return "south"
        return f"exit ({x},{y})"
