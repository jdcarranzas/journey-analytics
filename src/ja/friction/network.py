"""Red de páginas (spec 04 §8): centralidad y comunidades sobre las transiciones de un grupo.

Grafo dirigido con las aristas de `edges` que tienen al menos `min_edge_transitions` transiciones, que son su peso:

- `pagerank` ponderado por transiciones; `betweenness` normalizada, por número de saltos (sin peso).
- `in_strength` / `out_strength`: transiciones que entran / salen; `in_degree` / `out_degree`: páginas distintas.
- `community`: modularidad voraz (`greedy_modularity_communities`, sin azar), numeradas desde 1 por su página de menor
  nombre.

Los nodos del grafo son posiciones en la lista ordenada de páginas, no nombres: el orden de un `set` de textos cambia
entre procesos (hash con semilla) y podría cambiar los desempates de networkx.
"""

from __future__ import annotations

from typing import Any, cast

import networkx as nx
import polars as pl

DECIMALS = 10
NETWORK_SCHEMA = {
    "state": pl.String, "pagerank": pl.Float64, "betweenness": pl.Float64, "in_strength": pl.Int64,
    "out_strength": pl.Int64, "in_degree": pl.Int64, "out_degree": pl.Int64, "community": pl.Int64,
}  # fmt: skip


def network(edge_table: pl.DataFrame, min_transitions: int) -> pl.DataFrame:
    """Una fila por página con alguna arista sobre el umbral."""
    links = edge_table.filter(pl.col("transitions") >= min_transitions).sort("src", "dst")
    pages = sorted({*links["src"], *links["dst"]})
    if not pages:
        return pl.DataFrame(schema=NETWORK_SCHEMA)
    index = {p: i for i, p in enumerate(pages)}
    graph = cast(Any, nx.DiGraph())
    graph.add_nodes_from(range(len(pages)))
    for src, dst, n in links.select("src", "dst", "transitions").iter_rows():
        graph.add_edge(index[src], index[dst], weight=n)
    rank: dict[int, float] = nx.pagerank(graph, weight="weight", tol=1e-12, max_iter=1000)
    between: dict[int, float] = nx.betweenness_centrality(graph)
    community = communities(graph)
    rows = [
        (p, round(rank[i], DECIMALS), round(between[i], DECIMALS), graph.in_degree(i, weight="weight"),
         graph.out_degree(i, weight="weight"), graph.in_degree(i), graph.out_degree(i), community[i])
        for i, p in enumerate(pages)
    ]  # fmt: skip
    return pl.DataFrame(rows, schema=NETWORK_SCHEMA, orient="row")


def communities(graph: Any) -> dict[int, int]:
    """Nodo → número de comunidad (1, 2, …), en el orden de su nodo menor."""
    found = cast(list[set[int]], nx.algorithms.community.greedy_modularity_communities(graph, weight="weight"))
    return {node: k for k, group in enumerate(sorted(found, key=min), start=1) for node in group}


def with_reciprocal(edge_table: pl.DataFrame, min_transitions: int) -> pl.DataFrame:
    """Agrega `is_reciprocal`: A → B y B → A tienen las dos al menos `min_transitions` transiciones."""
    strong = edge_table.filter(pl.col("transitions") >= min_transitions).select("src", "dst")
    back = strong.select(pl.col("dst").alias("src"), pl.col("src").alias("dst"))
    both = strong.join(back, on=["src", "dst"], how="semi").with_columns(pl.lit(True).alias("is_reciprocal"))
    return (
        edge_table.join(both, on=["src", "dst"], how="left")
        .with_columns(pl.col("is_reciprocal").fill_null(False))
        .sort("src", "dst")
    )
