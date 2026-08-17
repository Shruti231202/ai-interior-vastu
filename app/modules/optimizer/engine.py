"""Layout optimizer: multi-objective GA (NSGA-II style) over normalized 2D
furniture layouts.

Chromosome per movable item: (x, y, angle_flag). Objectives (minimized):
  1. feasibility      = overlap + containment violations (target: 0)
  2. functionality    = 1 - blend(corridor, adjacency)
  3. aesthetics       = 1 - blend(balance, clutter)
  4. space_util       = 1 - free-floor ratio
  5. vastu            = 1 - vastu compliance

NSGA-II gives a Pareto front of genuinely different trade-off layouts
("max Vastu", "max space", "balanced") rather than a single argmax.
"""
from __future__ import annotations

import random
from dataclasses import dataclass, field
from typing import Callable

import numpy as np

from app.domain import FurnitureItem, RoomLayout
from app.modules.constraints.model import ProblemSpec
from app.modules.design_rules import engine as rules
from app.modules.vastu import kb as vastu_kb

ObjectiveFunc = Callable[[RoomLayout], float]


@dataclass(eq=False)
class Individual:
    genes: np.ndarray
    objectives: np.ndarray = field(default_factory=lambda: np.zeros(5))
    rank: int = 0
    crowding: float = 0.0


class LayoutOptimizer:
    def __init__(
        self,
        layout: RoomLayout,
        spec: ProblemSpec,
        population: int = 120,
        generations: int = 120,
        seed: int | None = None,
        top_k: int = 6,
    ):
        self.layout = layout
        self.spec = spec
        self.population = population
        self.generations = generations
        self.top_k = top_k
        if seed is not None:
            random.seed(seed)
            np.random.seed(seed)

        self.movables = [f for f in layout.furniture if f.movable]
        self.n_genes = len(self.movables) * 3

    # ------------------------------------------------------------ decode/repair
    def _decode(self, genes: np.ndarray) -> RoomLayout:
        layout = self.layout
        new_items: list[FurnitureItem] = []
        mov_idx = 0
        for f in layout.furniture:
            item = f.copy()
            if f.movable:
                x = float(np.clip(genes[mov_idx * 3], 0.0, 1.0))
                y = float(np.clip(genes[mov_idx * 3 + 1], 0.0, 1.0))
                angle = 90.0 if genes[mov_idx * 3 + 2] > 0.5 else 0.0
                item.angle = angle
                if angle == 90.0:
                    item.width, item.height = f.height, f.width
                item.x = x
                item.y = y
                mov_idx += 1
            new_items.append(item)
        cand = RoomLayout(
            geometry=layout.geometry,
            furniture=new_items,
            intent=layout.intent,
            vastu_strictness=layout.vastu_strictness,
        )
        self._repair(cand)
        return cand

    def _repair(self, cand: RoomLayout) -> None:
        for f in cand.furniture:
            if not f.movable:
                continue
            f.x = float(np.clip(f.x, 0.0, 1.0 - f.width))
            f.y = float(np.clip(f.y, 0.0, 1.0 - f.height))
        # iterative push-apart
        for _ in range(30):
            moved = False
            items = cand.furniture
            for i in range(len(items)):
                for j in range(i + 1, len(items)):
                    a, b = items[i], items[j]
                    if not a.movable and not b.movable:
                        continue
                    if not rules.items_overlap(a, b):
                        continue
                    ax, ay = a.center
                    bx, by = b.center
                    dx, dy = bx - ax, by - ay
                    if dx == 0 and dy == 0:
                        dx, dy = 0.05, 0.0
                    norm = (dx * dx + dy * dy) ** 0.5
                    push = 0.015
                    ux, uy = dx / norm, dy / norm
                    if a.movable:
                        a.x = float(np.clip(a.x + ux * push, 0.0, 1.0 - a.width))
                        a.y = float(np.clip(a.y + uy * push, 0.0, 1.0 - a.height))
                    if b.movable:
                        b.x = float(np.clip(b.x - ux * push, 0.0, 1.0 - b.width))
                        b.y = float(np.clip(b.y - uy * push, 0.0, 1.0 - b.height))
                    moved = True
            if not moved:
                break

    # ------------------------------------------------------------ objectives
    def _objectives(self, cand: RoomLayout) -> np.ndarray:
        viol = rules.total_overlap(cand) + rules.containment_violations(cand)
        functionality = 0.6 * rules.corridor_score(cand) + 0.4 * rules.adjacency_score(cand)
        aesthetics = 0.7 * rules.balance_score(cand) + 0.3 * rules.clutter_score(cand)
        space_util = max(0.0, 1.0 - min(
            sum(f.width * f.height for f in cand.furniture if f.movable), 1.0
        ))
        vastu_score, _ = vastu_kb.evaluate_layout(cand, cand.intent)
        return np.array(
            [
                viol,
                1.0 - functionality,
                1.0 - aesthetics,
                1.0 - space_util,
                1.0 - vastu_score,
            ]
        )

    # ------------------------------------------------------------ NSGA-II core
    @staticmethod
    def _non_dominated_sort(pop: list[Individual]) -> list[list[Individual]]:
        fronts: list[list[Individual]] = []
        remaining = list(pop)
        while remaining:
            front: list[Individual] = []
            for ind in remaining:
                dominated = False
                for other in remaining:
                    if other is ind:
                        continue
                    if np.all(other.objectives <= ind.objectives) and np.any(
                        other.objectives < ind.objectives
                    ):
                        dominated = True
                        break
                if not dominated:
                    front.append(ind)
            for ind in front:
                remaining.remove(ind)
            fronts.append(front)
            if not remaining:
                break
        return fronts

    @staticmethod
    def _assign_rank_crowding(pop: list[Individual], fronts: list[list[Individual]]) -> None:
        n_obj = len(pop[0].objectives) if pop else 0
        for rank, front in enumerate(fronts):
            for ind in front:
                ind.rank = rank
                ind.crowding = 0.0
            if len(front) <= 2:
                for ind in front:
                    ind.crowding = float("inf")
                continue
            for m in range(n_obj):
                front.sort(key=lambda x: x.objectives[m])
                front[0].crowding = float("inf")
                front[-1].crowding = float("inf")
                span = front[-1].objectives[m] - front[0].objectives[m]
                if span == 0:
                    continue
                for k in range(1, len(front) - 1):
                    front[k].crowding += (front[k + 1].objectives[m] - front[k - 1].objectives[m]) / span

    def _select(self, pop: list[Individual]) -> Individual:
        a, b = random.sample(pop, 2)
        if a.rank != b.rank:
            return a if a.rank < b.rank else b
        return a if a.crowding > b.crowding else b

    def _crossover(self, p1: np.ndarray, p2: np.ndarray) -> np.ndarray:
        child = np.empty_like(p1)
        for i in range(len(p1)):
            if random.random() < 0.5:
                child[i] = p1[i]
            else:
                child[i] = p2[i]
        return child

    def _mutate(self, genes: np.ndarray) -> np.ndarray:
        out = genes.copy()
        for i in range(0, len(out), 3):
            if random.random() < 0.25:
                out[i] += np.random.normal(0, 0.06)
            if random.random() < 0.25:
                out[i + 1] += np.random.normal(0, 0.06)
            if random.random() < 0.15:
                out[i + 2] = 1.0 - out[i + 2]
        return out

    def optimize(self) -> tuple[list[RoomLayout], list[float]]:
        """Return (diverse top-k candidate layouts, scalar ranks)."""
        if not self.movables:
            cand = RoomLayout(
                geometry=self.layout.geometry,
                furniture=[f.copy() for f in self.layout.furniture],
                intent=self.layout.intent,
                vastu_strictness=self.layout.vastu_strictness,
            )
            self._repair(cand)
            return [cand], [0.0]

        pop: list[Individual] = []
        baseline = np.array(
            [v for f in self.layout.furniture if f.movable for v in (f.x, f.y, 1.0 if f.angle == 90 else 0.0)]
        )
        for i in range(self.population):
            if i == 0:
                genes = baseline.copy()
            else:
                genes = np.array([random.uniform(0, 1) for _ in range(self.n_genes)])
            ind = Individual(genes)
            ind.objectives = self._objectives(self._decode(genes))
            pop.append(ind)

        best_history: list[float] = []
        for _ in range(self.generations):
            fronts = self._non_dominated_sort(pop)
            self._assign_rank_crowding(pop, fronts)
            best_history.append(float(fronts[0][0].objectives.sum()))

            offspring: list[Individual] = []
            while len(offspring) < self.population:
                p1 = self._select(pop)
                p2 = self._select(pop)
                child_genes = self._mutate(self._crossover(p1.genes, p2.genes))
                child = Individual(child_genes)
                child.objectives = self._objectives(self._decode(child_genes))
                offspring.append(child)

            combined = pop + offspring
            fronts = self._non_dominated_sort(combined)
            self._assign_rank_crowding(combined, fronts)
            pop = []
            for front in fronts:
                if len(pop) + len(front) <= self.population:
                    pop.extend(front)
                else:
                    front.sort(key=lambda x: x.crowding, reverse=True)
                    pop.extend(front[: self.population - len(pop)])
                    break

        # rank survivors by weighted scalar
        w = {
            "feasibility": 10.0,
            "functionality": 1.0,
            "aesthetics": 0.8,
            "space_util": 0.7,
            "vastu": self.spec.weight_of("vastu"),
        }
        wsum = sum(w.values()) or 1.0

        def scalar(ind: Individual) -> float:
            return sum(o * w_i for o, w_i in zip(ind.objectives, [w["feasibility"], w["functionality"], w["aesthetics"], w["space_util"], w["vastu"]])) / wsum

        pop.sort(key=scalar)
        results: list[RoomLayout] = []
        seen: set[tuple[float, float]] = set()
        for ind in pop:
            cand = self._decode(ind.genes)
            key = (round(cand.furniture[0].x, 3), round(cand.furniture[0].y, 3)) if cand.furniture else (0, 0)
            if key in seen:
                continue
            seen.add(key)
            results.append(cand)
            if len(results) >= self.top_k:
                break
        ranks = [scalar(Individual(self._genes_of(r))) for r in results]
        return results, ranks

    def _genes_of(self, cand: RoomLayout) -> np.ndarray:
        return np.array(
            [v for f in cand.furniture if f.movable for v in (f.x, f.y, 1.0 if f.angle == 90 else 0.0)]
        )
