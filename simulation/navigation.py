"""Static floor fields: walking distance to each exit, computed with Dijkstra's algorithm.

For every exit a map is computed in which each cell holds the cost [m] of reaching that exit.
The cost of entering a cell is its length multiplied by (1 + smoke penalty), so agents prefer
routes with clearer air. Burning cells are impassable. Diagonal moves are allowed but may not
cut wall corners. This is the static floor field of Burstedde et al. (2001) and
Kirchner & Schadschneider (2002), extended with a smoke-dependent cost as in FDS+Evac.
"""
import heapq
import math

import numpy as np

SQRT2 = math.sqrt(2.0)
# (dx, dy, length in cells)
MOVES = ((1, 0, 1.0), (-1, 0, 1.0), (0, 1, 1.0), (0, -1, 1.0),
         (1, 1, SQRT2), (1, -1, SQRT2), (-1, 1, SQRT2), (-1, -1, SQRT2))


def can_move(walkable, x, y, dx, dy):
    """Whether a step (x, y) -> (x+dx, y+dy) is allowed (no corner cutting)."""
    h, w = walkable.shape
    nx, ny = x + dx, y + dy
    if not (0 <= nx < w and 0 <= ny < h) or not walkable[ny, nx]:
        return False
    if dx and dy:
        return bool(walkable[y, nx] and walkable[ny, x])
    return True


def distance_map(walkable, targets, cell_size, extra_cost=None):
    """Dijkstra from the target cells. Returns the cost [m] of every cell (inf = no route)."""
    h, w = walkable.shape
    dist = [[math.inf] * w for _ in range(h)]
    walk = walkable.tolist()
    extra = extra_cost.tolist() if extra_cost is not None else None
    queue = []
    for x, y in targets:
        if walk[y][x]:
            dist[y][x] = 0.0
            queue.append((0.0, x, y))
    heapq.heapify(queue)
    while queue:
        d, x, y = heapq.heappop(queue)
        if d > dist[y][x]:
            continue
        # the agent coming from (nx, ny) enters cell (x, y) and pays its cost
        factor = cell_size * (1.0 + (extra[y][x] if extra else 0.0))
        for dx, dy, length in MOVES:
            nx, ny = x + dx, y + dy
            if not (0 <= nx < w and 0 <= ny < h) or not walk[ny][nx]:
                continue
            if dx and dy and not (walk[y][nx] and walk[ny][x]):
                continue
            nd = d + length * factor
            if nd < dist[ny][nx]:
                dist[ny][nx] = nd
                heapq.heappush(queue, (nd, nx, ny))
    return np.array(dist)


def local_distance(walkable, goal, radius):
    """Dijkstra distance [cells] to `goal` within a square window of the given radius.

    Used by helpers to walk around furniture towards the person they assist.
    Returns (array, x0, y0); the array covers cells x0.., y0.. and holds inf where unreachable.
    """
    h, w = walkable.shape
    gx, gy = goal
    x0, y0 = max(0, gx - radius), max(0, gy - radius)
    x1, y1 = min(w, gx + radius + 1), min(h, gy + radius + 1)
    sub = walkable[y0:y1, x0:x1].copy()
    sub[gy - y0, gx - x0] = True
    return distance_map(sub, [(gx - x0, gy - y0)], 1.0), x0, y0
