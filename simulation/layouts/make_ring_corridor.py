"""Generate the 'ring_corridor' floor layout (30 m x 26 m, 0.4 m cells).

Legend of the text grid (same as simulation/building.py):
    '#' wall, '.' floor, 'D' doorway, 'O' furniture / obstacle, 'E' exit,
    'C' floor with a smoke detector on the ceiling above it

Usage:
    python simulation/layouts/make_ring_corridor.py            # writes ring_corridor.txt
    python simulation/layouts/make_ring_corridor.py --preview  # also writes a PNG preview

The script checks the plan before writing it (no walls inside rooms, closed outline except
exits, every walkable cell connected to an exit, no doorway blocked by furniture, every detector
on floor and no point of a room farther than 4.5 m from a detector).
"""

from collections import deque
from pathlib import Path

CELL = 0.4  # m
W, H = 75, 65  # columns, rows -> 30.0 m x 26.0 m

grid = [["." for _ in range(W)] for _ in range(H)]


def fill(c0, c1, r0, r1, ch):
    """Fill the inclusive cell rectangle cols c0..c1, rows r0..r1."""
    for r in range(r0, r1 + 1):
        for c in range(c0, c1 + 1):
            grid[r][c] = ch


def hwall(row, c0, c1):
    fill(c0, c1, row, row, "#")


def vwall(col, r0, r1):
    fill(col, col, r0, r1, "#")


# ---------------------------------------------------------------- walls
hwall(0, 0, W - 1)
hwall(H - 1, 0, W - 1)
vwall(0, 0, H - 1)
vwall(W - 1, 0, H - 1)

hwall(20, 0, W - 1)          # north band / corridor
vwall(50, 0, 20)             # R2 | R3

vwall(15, 20, 51)            # west band | corridor
vwall(59, 20, 51)            # corridor | east band
hwall(32, 0, 15)             # R4 | west vestibule
hwall(39, 0, 15)             # west vestibule | R5
hwall(32, 59, W - 1)         # R6 | east vestibule
hwall(39, 59, W - 1)         # east vestibule | R7

fill(22, 52, 27, 27, "#")    # R1 north wall
fill(22, 52, 44, 44, "#")    # R1 south wall
vwall(22, 27, 44)            # R1 west wall
vwall(52, 27, 44)            # R1 east wall

hwall(51, 0, W - 1)          # corridor / south band
vwall(22, 51, H - 1)         # R8 | lobby
vwall(52, 51, H - 1)         # lobby | R9

# ------------------------------------------------- openings (no door leaf)
fill(15, 15, 33, 38, ".")    # west vestibule open to corridor
fill(59, 59, 33, 38, ".")    # east vestibule open to corridor
fill(23, 51, 51, 51, ".")    # lobby open to corridor

# ---------------------------------------------------------------- doors
DOORS = {
    "R2": [(34, 39, 20, 20)],                # double-leaf, 2.4 m
    "R3": [(55, 57, 20, 20)],
    "R1": [(45, 47, 27, 27), (28, 30, 44, 44)],
    "R4": [(15, 15, 23, 24)],
    "R5": [(15, 15, 44, 45)],
    "R6": [(59, 59, 23, 24)],
    "R7": [(59, 59, 44, 45)],
    "R8": [(17, 19, 51, 51)],
    "R9": [(55, 57, 51, 51)],
}
for spans in DOORS.values():
    for c0, c1, r0, r1 in spans:
        fill(c0, c1, r0, r1, "D")

# ---------------------------------------------------------------- exits
EXITS = {
    "W": (0, 0, 34, 37),     # 1.6 m
    "E": (74, 74, 35, 37),   # 1.2 m
    "S": (35, 39, 64, 64),   # 2.0 m, main
}
for c0, c1, r0, r1 in EXITS.values():
    fill(c0, c1, r0, r1, "E")

# ------------------------------------------------------------- furniture
FURNITURE = [
    # R2: four rows of tables, central aisle facing the double door
    *[(3, 33, r, r + 1) for r in (3, 7, 11, 15)],
    *[(40, 47, r, r + 1) for r in (3, 7, 11, 15)],
    # R3: two tables, one long table, cabinet along the east wall
    (54, 62, 5, 8), (54, 62, 11, 14), (65, 70, 5, 14), (73, 73, 2, 17),
    # R1: four tables, cabinet along the west wall
    (28, 35, 31, 34), (39, 46, 31, 34), (28, 35, 36, 39), (39, 46, 36, 39),
    (23, 23, 30, 40),
    # R4: L-shaped corner desk, square table, low cabinet
    (1, 5, 24, 25), (1, 2, 26, 30), (8, 9, 26, 27), (7, 12, 31, 31),
    # R5: cabinet on the west wall, two facing desks
    (1, 1, 42, 49), (5, 9, 43, 46),
    # R6: desk along the east wall, square table, bench
    (72, 73, 24, 30), (65, 66, 25, 26), (63, 69, 31, 31),
    # R7: meeting table
    (64, 69, 43, 47),
    # R8: U-shaped shelving and a free-standing island
    (1, 1, 54, 63), (2, 21, 63, 63), (6, 14, 57, 58),
    # R9: counter on the east wall, row of four cubicles
    (73, 73, 54, 59), (58, 73, 60, 63),
    # Lobby: reception counter and bench
    (48, 48, 54, 62), (24, 24, 55, 62),
]
for c0, c1, r0, r1 in FURNITURE:
    fill(c0, c1, r0, r1, "O")

# ------------------------------------------------------- smoke detectors
# (row, col) of the floor cell under each ceiling detector. In every room and in the corridor the
# smallest number of detectors was chosen so that no point of the room (floor or furniture) is
# farther than DETECTOR_REACH from a detector (about one detector per 6 m x 6 m); in the ring
# corridor they are placed symmetrically along its axis. 27 detectors in total.
DETECTOR_REACH = 4.5   # m
DETECTORS = [
    # north hall (149 m2): 4 in a row along the central aisle
    (10, 7), (10, 19), (10, 31), (10, 43),
    # north-east room (70 m2)
    (4, 57), (10, 71), (15, 57),
    # side rooms (25 m2): one each
    (26, 7), (26, 67), (42, 66), (47, 7),
    # central room R1 (74 m2)
    (35, 30), (35, 44),
    # south corner rooms (40 m2): two each
    (57, 5), (57, 16), (57, 58), (57, 68),
    # ring corridor, side vestibules and lobby (206 m2)
    (23, 37), (26, 21), (26, 53), (35, 9), (35, 65), (45, 21), (45, 53), (49, 37), (57, 29), (57, 45),
]
for r, c in DETECTORS:
    if grid[r][c] != ".":
        raise ValueError(f"detector at row {r}, col {c} is not on floor ('{grid[r][c]}')")
    grid[r][c] = "C"


# --------------------------------------------- spaces (interior bounds)
SPACES = {
    "R1": {"kind": "room", "cols": [23, 51], "rows": [28, 43]},
    "R2": {"kind": "room", "cols": [1, 49], "rows": [1, 19]},
    "R3": {"kind": "room", "cols": [51, 73], "rows": [1, 19]},
    "R4": {"kind": "room", "cols": [1, 14], "rows": [21, 31]},
    "R5": {"kind": "room", "cols": [1, 14], "rows": [40, 50]},
    "R6": {"kind": "room", "cols": [60, 73], "rows": [21, 31]},
    "R7": {"kind": "room", "cols": [60, 73], "rows": [40, 50]},
    "R8": {"kind": "room", "cols": [1, 21], "rows": [52, 63]},
    "R9": {"kind": "room", "cols": [53, 73], "rows": [52, 63]},
    "lobby": {"kind": "lobby", "cols": [23, 51], "rows": [52, 63]},
}


# ------------------------------------------------------------ validation
def cells_of(space):
    (c0, c1), (r0, r1) = space["cols"], space["rows"]
    return [(r, c) for r in range(r0, r1 + 1) for c in range(c0, c1 + 1)]


def check():
    errors = []

    # Interior of every space must not contain walls.
    for name, sp in SPACES.items():
        walls = [rc for rc in cells_of(sp) if grid[rc[0]][rc[1]] == "#"]
        if walls:
            errors.append(f"{name}: {len(walls)} wall cells inside")

    # Boundary may only be wall or exit.
    for r in range(H):
        for c in range(W):
            if (r in (0, H - 1) or c in (0, W - 1)) and grid[r][c] not in "#E":
                errors.append(f"boundary cell ({r},{c}) is '{grid[r][c]}'")

    # Every walkable cell must reach an exit (4-neighbourhood, conservative).
    walkable = {".", "D", "E", "C"}
    start = deque((r, c) for r in range(H) for c in range(W) if grid[r][c] == "E")
    seen = set(start)
    while start:
        r, c = start.popleft()
        for dr, dc in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            nr, nc = r + dr, c + dc
            if 0 <= nr < H and 0 <= nc < W and (nr, nc) not in seen \
                    and grid[nr][nc] in walkable:
                seen.add((nr, nc))
                start.append((nr, nc))
    trapped = [(r, c) for r in range(H) for c in range(W)
               if grid[r][c] in ".DC" and (r, c) not in seen]
    if trapped:
        errors.append(f"{len(trapped)} walkable cells cannot reach an exit, "
                      f"e.g. {trapped[:5]}")

    # Doors must sit in a wall line: walkable on both sides of the opening.
    for name, spans in DOORS.items():
        for c0, c1, r0, r1 in spans:
            if r0 == r1:   # horizontal wall
                sides = [(r0 - 1, c0), (r0 + 1, c0)]
            else:          # vertical wall
                sides = [(r0, c0 - 1), (r0, c0 + 1)]
            if any(grid[r][c] not in walkable for r, c in sides):
                errors.append(f"door of {name} at cols {c0}-{c1}, rows {r0}-{r1} "
                              "is obstructed")

    # Every point of a room (floor or furniture) must be within DETECTOR_REACH of a detector
    # of the same room (rooms are separated by walls and doorways).
    room = {}
    for r in range(H):
        for c in range(W):
            if grid[r][c] in ".OC" and (r, c) not in room:
                k = len(set(room.values()))
                queue = deque([(r, c)])
                room[(r, c)] = k
                while queue:
                    rr, cc = queue.popleft()
                    for dr, dc in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                        n = (rr + dr, cc + dc)
                        if 0 <= n[0] < H and 0 <= n[1] < W and n not in room and grid[n[0]][n[1]] in ".OC":
                            room[n] = k
                            queue.append(n)
    for k in set(room.values()):
        cells = [rc for rc, kk in room.items() if kk == k]
        dets = [rc for rc in cells if grid[rc[0]][rc[1]] == "C"]
        if not dets:
            errors.append(f"room with cell {cells[0]} has no smoke detector")
            continue
        far = max(min(((r - dr) ** 2 + (c - dc) ** 2) ** 0.5 for dr, dc in dets) for r, c in cells) * CELL
        if far > DETECTOR_REACH:
            errors.append(f"room with cell {cells[0]}: a point is {far:.1f} m from the nearest detector")
    return errors


def summary():
    rows = []
    for name, sp in SPACES.items():
        cells = cells_of(sp)
        free = sum(grid[r][c] in ".DC" for r, c in cells)
        w = (sp["cols"][1] - sp["cols"][0] + 1) * CELL
        h = (sp["rows"][1] - sp["rows"][0] + 1) * CELL
        rows.append((name, w, h, w * h, free * CELL * CELL))
    return rows


def door_width(span):
    c0, c1, r0, r1 = span
    return max(c1 - c0 + 1, r1 - r0 + 1) * CELL


# ---------------------------------------------------------------- output
def render(path: Path):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.colors import ListedColormap
    import numpy as np

    codes = {"#": 0, ".": 1, "D": 2, "O": 3, "E": 4, "C": 1}
    arr = np.array([[codes[ch] for ch in row] for row in grid])
    cmap = ListedColormap(["#2C2C2A", "#F1EFE8", "#1D9E75", "#B4B2A9", "#639922"])
    fig, ax = plt.subplots(figsize=(9, 8))
    ax.imshow(arr, cmap=cmap, vmin=0, vmax=4, interpolation="nearest")
    for name, sp in SPACES.items():
        cx = (sp["cols"][0] + sp["cols"][1]) / 2
        cy = (sp["rows"][0] + sp["rows"][1]) / 2
        ax.text(cx, cy, name, ha="center", va="center", fontsize=10,
                color="#26215C", weight="bold")
    for r, c in DETECTORS:
        ax.text(c, r, "*", ha="center", va="center", fontsize=12, color="#2563eb", alpha=0.7)
    for name, (c0, c1, r0, r1) in EXITS.items():
        ax.text((c0 + c1) / 2, (r0 + r1) / 2, name, ha="center", va="center",
                fontsize=9, color="white", weight="bold")
    ax.set_xticks(range(0, W, 5))
    ax.set_yticks(range(0, H, 5))
    ax.set_xticks(np.arange(-0.5, W, 1), minor=True)
    ax.set_yticks(np.arange(-0.5, H, 1), minor=True)
    ax.grid(which="minor", color="#D3D1C7", linewidth=0.2)
    ax.tick_params(labelsize=7)
    ax.set_title("ring_corridor: 75 x 65 cells (30.0 m x 26.0 m), cell 0.4 m",
                 fontsize=10)
    fig.tight_layout()
    fig.savefig(path, dpi=160)


if __name__ == "__main__":
    import sys

    out = Path(__file__).resolve().parent
    problems = check()
    for name, w, h, a, free in summary():
        print(f"{name:6s} {w:5.1f} x {h:4.1f} m  area {a:6.1f} m2  free {free:6.1f} m2")
    for k, s in EXITS.items():
        print(f"exit {k}: {door_width(s):.1f} m")
    print(f"smoke detectors: {len(DETECTORS)}")
    if problems:
        print("\n".join(problems))
        sys.exit(1)
    (out / "ring_corridor.txt").write_text(
        "\n".join("".join(row) for row in grid) + "\n", encoding="utf-8")
    print("OK -> ring_corridor.txt")
    if "--preview" in sys.argv:
        render(out / "ring_corridor_preview.png")
