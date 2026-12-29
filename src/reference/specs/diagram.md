# Diagram Specification

Selections of rows across the dependency graph: how they are built, combined, deleted, and drawn.

## Overview

A `dj.Diagram` is a set of tables from the dependency graph, each holding a set of rows. It is the object DataJoint uses for any operation that spans more than one table:

- **Delete.** `Table.delete()` builds the diagram of everything that depends on the rows to delete, and deletes it in one transaction. A diagram that is [closed downward](#closed-downward) can be deleted as a whole.
- **Lineage.** The rows a row depends on form a diagram that is [closed upward](#closed-upward); `make()` reads its inputs from the tables upstream of its own, through `self.upstream`.
- **Export and impact analysis.** The rows that depend on a selection, together with everything those rows depend on, form a self-contained diagram that can be counted, read, or exported.
- **Drawing.** Any diagram can be drawn as a graph of its tables and foreign keys, in Graphviz (SVG, PNG) or Mermaid.

Diagrams are values. `dj.Diagram.expand()` builds one from a seed, either a restricted table or another diagram, by following foreign keys downward or upward. A table on its own counts as a restricted table: `T` is `T & True`. `+`, `*`, and `-` combine diagrams table by table, by union, intersection, and difference of their rows. Each diagram records whether it is closed downward or closed upward, and that record, not a check of the rows, decides what it can be used for. A diagram does not otherwise need to satisfy referential integrity: it can hold any rows, and it can always be drawn, counted, and read.

## Design Principles

1. **One object for multi-table operations.** Delete, lineage, export, and drawing all work on diagrams.
2. **Diagrams are values.** A diagram is a set of tables, each holding rows; it keeps no direction, and `+`, `*`, `-` combine diagrams table by table.
3. **One traversal.** `expand(seed, "down" | "up")` is the only way to follow foreign keys. `Table.cascade()` and `Table.trace()` are shorthands for it on a table, and the [Traversal specification](#traversal-specification) defines it once, in terms of rows.
4. **Entities stay whole.** A master row and its part rows are one entity. A diagram never holds a part without its master ([Parts come with their master](#whole-groups)), and `part_integrity` says what an expansion does when foreign keys alone would split an entity's rows.
5. **Guarantees come from how a diagram is built.** Closed downward and closed upward are tracked properties, never inferred by reading rows.
6. **Minimal queries.** Restrictions stay subqueries of the smallest depth the construction allows. They are materialized only where a delete needs it.
7. **Drawing.** Table tiers are shown by shape and color, with configurable layout direction and schema grouping. Drawing-only choices, such as [collapsing](#collapsing-schemas) a schema, are display preferences: they never change a diagram's tables, rows, closure, counts, delete, or export.

---

## API Reference

### Constructor

```python
dj.Diagram(source, context=None)
```

| Parameter | Type | Default | Description |
|-----------|------|---------|-------------|
| `source` | Restricted table (a table alone is `T & True`), Diagram, Schema, module | — | Source to visualize |
| `context` | dict | None | Namespace for class name resolution |

A restricted table, such as `Session & key`, `Session - Flag`, or a chain of restrictions such as `Session & key & "quality > 0"`, gives a diagram whose node `Session` holds the rows the restriction selects. A table on its own is the restricted table `Session & True`, and gives the node `Session` with all its rows. It is the same as the seed of an expansion: `dj.Diagram.expand(dj.Diagram(Session & key), "down")` is `dj.Diagram.expand(Session & key, "down")`, which is `(Session & key).cascade()`. The diagram includes the table's whole master-part group ([Parts come with their master](#whole-groups)): for a master, its parts; for a part, its master and its sibling parts. Those other tables hold no rows: the rows are those of the one table, and the diagram is not expanded. So `dj.Diagram(Session.Trial & key)` has the nodes `Session`, `Session.Trial`, and `Session`'s other parts, and only `Session.Trial`'s node holds rows. A table that belongs to no group gives a diagram of one node. A dict that names none of the table's attributes selects all rows, as in any restriction, with no warning ([Seeds](#seeds)). An unhidden table, or an unhidden restricted table, counts as a restricted table ([Seeds](#seeds)). Any other query expression raises `DataJointError` as a source: a projection, a join, an aggregation, a union, or a `dj.U` expression. Such expressions can appear inside the restriction, as in `Session & (Subject * Flag)`. The error message points to restricting the table itself, such as `Session & (Subject & cond)` instead of `(Session * Subject) & cond`, and `Session & cond` instead of `Session.proj(...) & cond`.

!!! version-changed "Changed in 2.4"
    - `dj.Diagram(Session & key)` holds the rows of `Session` that the restriction selects, and `d + (Session & key)` adds those rows to `Session`'s node. Through 2.3.7, both dropped the restriction and added the whole table.
    - A projection is refused as a source and as a seed. Through 2.3.7, `Diagram.cascade()` and `Diagram.trace()` accepted a projection of one table, with or without renamed attributes, as a seed.
    - `dj.Diagram(T)` includes `T`'s whole master-part group, so a master is drawn with its parts and a part with its master. Through 2.3.7, it included `T` alone.

### Layout Direction

!!! version-added "New in 2.1"
    Configurable layout direction was added in DataJoint 2.1.

Layout direction is controlled via configuration:

```python
# Check current direction
dj.config.display.diagram_direction  # "TB" or "LR"

# Set globally
dj.config.display.diagram_direction = "LR"

# Override temporarily
with dj.config.override(display__diagram_direction="LR"):
    dj.Diagram(schema).draw()
```

| Value | Description |
|-------|-------------|
| `"TB"` | Top to bottom (default) |
| `"LR"` | Left to right |

### Class Method

```python
dj.Diagram.from_sequence(sequence)
```

Create a combined diagram from multiple sources. Equivalent to `Diagram(a) + Diagram(b) + ...`.

---

## Operators

A diagram is a value: a set of nodes, which are tables, and for each node the set of rows it holds. A table that is not a node of the diagram holds no rows. A part is never a node without its master ([Parts come with their master](#whole-groups)). Every node of `dj.Diagram(schema)` holds all rows of its table, and so does `Table`'s node in `dj.Diagram(Table)`; the other tables of `Table`'s group are nodes that hold no rows. [`expand()`](#operational-methods) and its shorthands, `Table.cascade()` and `Table.trace()`, build diagrams whose nodes hold the rows the expansion reaches, which can be all rows of a table or some of them.

Diagrams support set algebra for combining and filtering. Each operator applies to every diagram, however it was built:

| Operator | Nodes of the result | Rows of each node | Example |
|----------|---------------------|-------------------|---------|
| `diag + Table` | Adds `Table` and the rest of its group, the same as `diag + dj.Diagram(Table)` | `Table`'s node holds all rows, also if it was already a node that held fewer (the OR rule of `+`) | `dj.Diagram(Mouse) + Session` |
| `diag + (Table & cond)` | Adds `Table` and the rest of its group, the same as `diag + dj.Diagram(Table & cond)` | `Table`'s node holds the rows it already held, if any, or the rows `cond` selects (OR) | `dj.Diagram(Mouse) + (Session & key)` |
| `diag - Table` | The nodes of `diag`, the same as `diag - dj.Diagram(Table)` | `Table`'s node, if `diag` has one, holds no rows; the others keep theirs | `dj.Diagram(schema) - Session` |
| `diag - (Table & cond)` | The nodes of `diag`, the same as `diag - dj.Diagram(Table & cond)` | `Table`'s node keeps the rows it held that `cond` does not select (AND NOT); the others keep theirs | `(Session & key).cascade() - (Trial & cond)` |
| `diag1 + diag2` | Union: the nodes of either | Union: the rows either operand's node holds (OR) | `dj.Diagram(Mouse) + dj.Diagram(Session)` |
| `diag1 * diag2` | Intersection: the nodes of both | Intersection: the rows both operands' nodes hold (AND) | `dj.Diagram(schema1) * dj.Diagram(schema2)` |
| `diag1 - diag2` | The nodes of `diag1` | Difference: the rows `diag1`'s node holds and `diag2`'s node does not (AND NOT) | `dj.Diagram(schema) - dj.Diagram(Lookup)` |
| `diag.remove(X)` | The nodes of `diag` without the whole groups of the tables of `X`, a table, a schema, a module, or another diagram ([`remove()`](#remove)) | The removed tables hold no rows and are not drawn; the others keep theirs. No data is deleted | `dj.Diagram(schema).remove(Session)` |

The operators are `+` (union), `*` (intersection), and `-` (difference). In `d + X` and `d - X`, `X` is anything the [constructor](#constructor) accepts, and `d + X` is `d + dj.Diagram(X)`, `d - X` is `d - dj.Diagram(X)`. Any other query expression raises in both, as it does in the constructor. A number is never an operand: `d + x` and `d - x` raise `DataJointError` for any number `x`, `True` and `False` included. The forms `d + n` and `d - n` for an integer `n` are removed in 2.4. For `n` of at least 0, the message names the replacement, `dj.Diagram.expand(d, "down", max_steps=n)` or `dj.Diagram.expand(d, "up", max_steps=n)`; for any other number, a negative integer included, it says that the operation is not defined ([Removed in 2.4: `d + n` and `d - n`](#removed-in-24-d-n-and-d-n)).

For diagrams whose nodes hold all rows, such as schema diagrams, `+` and `*` combine the tables shown, and `-` keeps the tables of its left operand, leaving the tables it shares with its right operand with no rows. `-` acts on rows only and never removes a node; `*` keeps only the tables of both operands; [`remove()`](#remove) and [`prune()`](#prune) take tables out of one diagram, and neither deletes data. For diagrams built by `expand()`, `+`, `*`, and `-` combine the rows table by table ([Union and intersection](#union-and-intersection), [Difference](#difference)), and the results that can be deleted are listed under [Closed downward](#closed-downward).

### Parts come with their master {#whole-groups}

A master and its parts form the master's **group** ([Parts and entity instances](#parts-and-entity-instances)). A table that belongs to no group is a group of its own. A diagram never holds a part without its master: drawing shows a part only inside its master's group ([Master-Part Grouping](#master-part-grouping)). A master may be a node without some of its parts, after [`prune()`](#prune), which is how parts are hidden from a diagram. The rule concerns tables, not rows: a table can be a node and hold no rows.

Every way of building a diagram brings whole groups, and every way of changing one keeps the rule:

- **The constructor.** `dj.Diagram(T)` and `dj.Diagram(T & cond)` include `T`'s whole group; only `T`'s node holds rows ([Constructor](#constructor)). A schema or a module holds whole groups, because a part is declared in its master's schema.
- **`+`.** `d + T` and `d + (T & cond)` add `T`'s whole group; the rows are added only to `T`'s node, by the OR rule, and the other tables of the group keep the rows they held, or hold none. `d1 + d2` takes the tables of either operand, so each part comes with its master.
- **`*` and `-`** need nothing extra. When every part of `d1` and of `d2` comes with its master, a part that both hold has its master in both, so `d1 * d2`, which keeps the tables of both, keeps that master too. `d1 - d2` keeps the tables of `d1`.
- **[`remove()`](#remove)** always removes whole groups, never a master or a part on its own.
- **[`prune()`](#prune)** removes every table that holds no rows, except a master one of whose parts holds rows. It is the one operation that takes a part out without its master, and the way to hide the parts that hold no rows.
- **[`collapse()`](#collapsing-schemas)** changes the drawing only: it folds each schema, with the groups in it, into one node, and never changes which tables or groups the diagram holds.
- **Expansions** take each group whole, in every `part_integrity` mode and with or without `max_steps` ([node set](#the-table-level-node-set)). A table added only to complete a group holds the rows the expansion reaches in it, possibly none.

### Common Patterns

```python
# Show a table with its immediate parents and children
dj.Diagram.expand(MyTable, "down", max_steps=1) + dj.Diagram.expand(MyTable, "up", max_steps=1)

# Show entire schema
dj.Diagram(schema)

# Show everything downstream of a source
dj.Diagram.expand(SourceTable, "down")

# Show the ancestry of a computed table
dj.Diagram.expand(ComputeTable, "up")
```

**Note:** Order matters. `dj.Diagram.expand(dj.Diagram.expand(MyTable, "down", max_steps=1), "up", max_steps=1)` may differ from `dj.Diagram.expand(dj.Diagram.expand(MyTable, "up", max_steps=1), "down", max_steps=1)`, and both may differ from the one-step neighborhood `dj.Diagram.expand(MyTable, "down", max_steps=1) + dj.Diagram.expand(MyTable, "up", max_steps=1)`, which holds the rows within one step of `MyTable`'s rows, down or up ([Bounded expansions](#bounded-expansions-max_steps)).

!!! version-changed "Changed in 2.4"
    - `d1 + d2` and `d1 * d2` combine the rows of each node, with OR and with AND. Through 2.3.7, both combined only the nodes, and the result kept the left operand's restrictions and dropped the right operand's. See [Union and intersection](#union-and-intersection).
    - `d + Table` makes `Table`'s node hold all its rows. Through 2.3.7, a node that `d` already held kept its restriction.
    - `d1 - d2` removes rows, node by node, and never removes a node: each node of `d1` stays and keeps the rows that `d2`'s node does not hold. `d - Table` keeps `Table` as a node that holds no rows, and `d - (Table & cond)` removes the rows `cond` selects from `Table`'s node. Through 2.3.7, `d1 - d2` removed every node of `d2` whatever rows it held, and `d - (Table & cond)` dropped the restriction and removed the whole node. So the 2.3.7 idiom `dj.Diagram(schema) - Session` no longer takes `Session` out of the diagram; to take it out, write `dj.Diagram(schema).remove(Session)` ([`remove()`](#remove)). See [Difference](#difference).
    - `d + n` and `d - n` for an integer `n` are removed, and raise `DataJointError`; for `n` of at least 0, the message gives the replacement. Through 2.3.7, `d + n` added the tables within `n` levels downstream and `d - n` those within `n` levels upstream. Use `dj.Diagram.expand(d, "down", max_steps=n)` and `dj.Diagram.expand(d, "up", max_steps=n)`. See [Removed in 2.4: `d + n` and `d - n`](#removed-in-24-d-n-and-d-n).

### Collapsing Schemas

!!! version-added "New in 2.1"
    The `collapse()` method was added in DataJoint 2.1.

```python
diag.collapse()
```

Returns a copy of the diagram marked to be drawn collapsed: each of its schemas appears as a single node showing the table count. `collapse()` is purely a display preference. It never changes the diagram's tables, its master-part groups, or its rows, whether it is closed downward or closed upward, its `counts()`, what its `delete()` removes, or what an export of it carries. It is the place for choices that affect drawing only. To hide parts that hold no rows, use [`prune()`](#prune) ([Parts come with their master](#whole-groups)).

```python
# Show schema1 expanded, schema2 as a single collapsed node
dj.Diagram(schema1) + dj.Diagram(schema2).collapse()
```

**"Expanded wins" rule:** When diagrams are combined, a collapse mark combines by "expanded wins": if a node appears in both a collapsed and non-collapsed diagram, it stays expanded. This allows you to show specific tables from a schema while collapsing the rest.

```python
# Subject is expanded, rest of analysis schema is collapsed
dj.Diagram(Subject) + dj.Diagram(analysis).collapse()
```

---

## Operational Methods

!!! version-added "New in 2.2"
    Operational methods (`Diagram.cascade()`, `restrict`, `counts`, `prune`) were added in DataJoint 2.2. `restrict` is removed in 2.4 ([Removed in 2.4: `restrict()`](#removed-in-24-restrict)), and so is `Diagram.cascade()`, with `Diagram.trace()` ([Removed in 2.4: `Diagram.cascade()` and `Diagram.trace()`](#removed-in-24-diagramcascade-and-diagramtrace)).

!!! version-added "New in 2.4"
    `Diagram.expand()` is the one traversal; `Table.cascade()` and `Table.trace()` are its shorthands on a table. Its rows are defined in the [Traversal specification](#traversal-specification) below.

A diagram can compute, for a restricted table, the rows a delete must remove, the rows a `make()` may read, or the rows an export must carry. The methods in this section compute and inspect those rows without changing any data, except [`delete()`](#deleting-a-diagram). `Table.delete()` uses them internally and carries out the change. `Table.drop()` is a schema operation: it drops its table and the table's descendants in the table-level foreign-key graph, leaves first, and adds no other table of their groups ([Master-Part: Drop](master-part.md#5-drop-operations)). Drop no longer checks part integrity: `drop()` takes no `part_integrity` argument, and `drop(part_integrity=...)` raises `DataJointError` saying so, before anything is dropped.

### `Diagram.expand()`

```python
dj.Diagram.expand(seed, direction, part_integrity="cascade", max_steps=None)
```

| Parameter | Type | Default | Description |
|-----------|------|---------|-------------|
| `seed` | Restricted table or Diagram | — | A restricted table (see [Seeds](#seeds)), where a table alone is `T & True`, or another diagram, whose every node's rows are seeds ([Diagram seeds](#diagram-seeds)) |
| `direction` | str | — (required) | `"down"` or `"up"`. There is no default, because the two directions select very different rows. `"both"` raises `DataJointError`, with a message that names the nested call, as shown below the table of directions. |
| `part_integrity` | str | `"cascade"` | How the expansion treats a master and its parts, in every direction: `"cascade"`, `"enforce"`, or `"ignore"` ([`part_integrity` in each direction](#part_integrity-in-each-direction)). Any other value raises `ValueError`. |
| `max_steps` | int or None | `None` | The largest number of steps from the seed: a row is included when some path from a seed row reaches it in at most `max_steps` steps ([Bounded expansions](#bounded-expansions-max_steps)). `None` gives the full closure. Any value other than `None` or an integer of at least 0 raises `ValueError`. |

**Returns:** a `Diagram` whose nodes are the tables the expansion can reach, each holding the rows of that table in the expansion.

`expand` is called on the class only, with the seed as its first argument. To expand a diagram `d`, pass it as the seed: `dj.Diagram.expand(d, direction, ...)`. Calling `expand` on a diagram, as in `d.expand("down")`, raises `DataJointError`, with a message that points to `dj.Diagram.expand(d, ...)`. Two expansions in turn are written as nested calls, as in `dj.Diagram.expand(dj.Diagram.expand(T, "up", max_steps=1), "down", max_steps=1)`.

`expand()` is a constructor. The direction decides which rows it collects, and the diagram it returns keeps no direction: like any diagram, it is a set of nodes each holding rows, and every [operator](#operators) applies to it. Besides its nodes and rows, the diagram keeps what is listed under [What a diagram carries](#what-a-diagram-carries), including whether it is [closed downward](#closed-downward), which decides whether it can be deleted. Every `expand(seed, "down")` with `max_steps=None` that returns, in every `part_integrity` mode and from every seed, returns a diagram that is closed downward. An expansion with `max_steps` is never closed downward or closed upward.

| `direction` | Rows, with `"cascade"` | Used for |
|---|---|---|
| `"down"` | `D(S)`: the seed rows and every row that depends on them | delete, impact analysis |
| `"up"` | `U(S)`: the seed rows and every row they depend on | the inputs of `make()`, lineage |

`S` is the set of rows the seed selects. `D` and `U` are defined under [Closures](#closures).

An export needs the rows that depend on the seed together with everything those rows depend on: `U(D(S))`, a region around the seed that stands on its own ([Export](#export)). It is two expansions, written as nested calls:

```python
dj.Diagram.expand(dj.Diagram.expand(seed, "down"), "up")
```

There is no direction `"both"`. `dj.Diagram.expand(seed, "both")` raises `DataJointError`, with a message that names the nested call:

```
DataJointError: expand() takes direction "down" or "up". For the rows that depend on
the seed together with everything they depend on, write
dj.Diagram.expand(dj.Diagram.expand(seed, "down"), "up").
```

The rows within one step of the seed, down or up, are `dj.Diagram.expand(seed, "down", max_steps=1) + dj.Diagram.expand(seed, "up", max_steps=1)` ([Bounded expansions](#bounded-expansions-max_steps)).

#### Diagram seeds

A diagram can be the seed. Then `S` is the set of all rows its nodes hold, and every node's rows are seeds: a node that holds all rows of its table contributes all of them. The expansion is one expansion of `S`. By additivity ([T2](#derived-results)), its rows are the union of the expansions of each node's rows taken alone, so the result does not depend on how the seed's rows are spread over its nodes. The `"enforce"` and `"ignore"` comparisons are made once, on the rows of the whole expansion. The seed diagram's rows enter the expansion as the restrictions that define them: the seed diagram's [plan](#the-plan) becomes the seed terms of the new plan, so its restrictions stay symbolic, and the [materialization rule](#materialization-at-delete-time) applies to them as to every other restriction, for example to a master lifted in the seed diagram, or to the keys of a `dj.Top` seed read when the seed diagram was built. The result also keeps the seed diagram's [collapse](#collapsing-schemas) marks. The seed diagram's other state, such as whether it is closed downward and its last `counts()`, does not carry over: whether the result is closed downward depends only on the call.

- `dj.Diagram.expand(dj.Diagram(schema), "down")` holds every row of the schema and every row, in any loaded schema, that depends on one of them.
- `dj.Diagram.expand(d, "down")` with `max_steps=None` is closed downward whatever `d` is. It closes `d` again after an operation that lost the property: for a `Table` other than the seed's own table, `dj.Diagram.expand(seed.cascade() - Table, "down")` holds the cascade's rows again, `Table`'s included, and can be deleted.
- A restricted table as the seed, a table alone included (`T` is `T & True`), is the same as the diagram the [constructor](#constructor) builds from it, whose only node that holds rows is the table's own: `dj.Diagram.expand(dj.Diagram(Session & key), "down")` is `dj.Diagram.expand(Session & key, "down")`, which is `(Session & key).cascade()`.
- `Table.cascade()` and `Table.trace()` take only their own table as the seed, restricted or not. To expand from a diagram, call `dj.Diagram.expand(d, ...)`.

#### Bounded expansions: `max_steps`

A **step** follows one foreign key: from a row to a child row that references it, for `"down"`, or to a parent row it references, for `"up"`. `max_steps` is a distance from the seed, not a budget shared by the whole expansion: with `max_steps=n`, a row is included when some path from a seed row reaches it in at most `n` steps. Each path is counted on its own, and the rows of all of them are taken together. So every row one step from the seed is reached with `max_steps=1`: a seed row with two parents reaches both of them going up, as a recording reaches its session and its implant in [B1](traversal-shapes.md#b1-bounded-expansions-on-a-diamond). `max_steps=0` gives the seed.

**Foreign keys cost no step between the members of an entity instance.** The members of an [entity instance](#parts-and-entity-instances) are a master row and its part rows. Every foreign key inside a group, from a part to its master or to another part of the same master, is **free**: it costs no step, in every `part_integrity` mode, and in either direction. The [schema rules](#schema-rules-at-declaration) require each such foreign key to give the part its one anchor, in the same anchor attributes, so the two rows it connects belong to one instance, whatever rows the tables hold. Such are `-> master` ([G1](traversal-shapes.md#g1-part-to-master-lift)), a part's foreign key to the part it belongs through ([G7](traversal-shapes.md#g7-part-of-part-with-renamed-attributes)), and a foreign key from one part to a sibling part ([G2](traversal-shapes.md#g2-part-of-part-with-two-chains)). Every other foreign key is a step like any other, such as a part's reference to a table outside its group.

- **With `"cascade"`,** reaching any row of an entity instance brings the whole instance within the same step: a part row reached brings its master row and the master's other part rows, and a master row reached brings its part rows. The seed's instances are completed the same way, also with `max_steps=0`, and the remaining steps continue from the whole instance. So every bounded result holds whole entity instances.
- **With `"enforce"` and `"ignore"`,** only foreign keys are followed, and the free foreign keys are followed only in the direction of travel: going down, from a master row to its part rows (and from a part row to the part rows that reference it inside the instance); going up, from a part row to its master row (and the part rows on its chain of required foreign keys). So, going down, a master row held, by the seed or reached at the last step, always comes with all its part rows, and going up, a part row held always comes with its master row. What the bound cannot complete is the same as for the closure in that direction: going down, a part row reached through a reference from outside its group, without its master row; going up, a master row without its other part rows. The comparison of `"enforce"` and `"ignore"` is made once, on the final bounded rows, and tests both kinds of split: `"enforce"` raises on a split, and `"ignore"` warns ([`part_integrity` in each direction](#part_integrity-in-each-direction); [B2](traversal-shapes.md#b2-a-bounded-expansion-through-a-group)). A bounded `"enforce"` expansion that does not raise can hold fewer rows than the bounded `"cascade"` one: T7 concerns the closures only.

The formal definition is under [Bounded closures](#bounded-closures). A bounded expansion is a picture of the neighborhood of its seed, for drawing, browsing, and reports. It is never closed downward, even when its steps happen to reach every row the unbounded expansion would, so its `delete()` raises ([Closed downward](#closed-downward)). Its nodes are the tables within `n` steps of the seed's tables ([node set](#the-table-level-node-set)).

**The one-step neighborhood is not one step down and then one step up.** Take tables `Subject`, `Session` (child of `Subject`), `Implant` (child of `Subject`), and `Recording` (child of both `Session` and `Implant`), as in [S6](traversal-shapes.md#s6-diamond-with-a-shared-key).

```python
# Rows within one step of the seed, down or up: Session, its children
# (Recording), and its parents (Subject): nodes Session, Recording, Subject.
dj.Diagram.expand(Session, "down", max_steps=1) + dj.Diagram.expand(Session, "up", max_steps=1)

# Down one step, then up one step from everything reached: also the other
# parents of the children: nodes Session, Recording, Subject, Implant.
# The 2.4 replacement for 2.3.7's dj.Diagram(Session) + 1 - 1.
dj.Diagram.expand(dj.Diagram.expand(Session, "down", max_steps=1), "up", max_steps=1)
```

In the first, each expansion counts its step from the seed, and `Implant` is one step down to `Recording` and one step up from it: two steps from the seed, beyond the bound. In the second, each call has its own bound, counted from its own seed, so the up step of the outer call starts from the recordings the inner call reached. With a restricted seed, the rows differ the same way: [B1](traversal-shapes.md#b1-bounded-expansions-on-a-diamond) gives them. Without `max_steps`, the nested call holds `U(D(S))`, and the sum holds `D(S) ∪ U(S)`, which leaves out the other parents of the descendants ([Closures](#closures)).

!!! version-added "New in 2.4"
    `max_steps` and diagram seeds.

#### `part_integrity` in each direction

A master row and its part rows are one entity instance ([parts and entity instances](#parts-and-entity-instances)). Following foreign keys alone can reach some rows of an instance and not others. `part_integrity` says what the expansion does then. The expansion decides it, in every direction, for every use of its rows: a delete, an export, or a lineage report.

| `part_integrity` | Expand down (`Table.cascade()`) | Expand up (`Table.trace()`) | `delete()` |
|---|---|---|---|
| `"cascade"` (default of `expand()`, `Table.cascade()`, `Table.trace()`, and `Table.delete()`) | `D(S)`. Silent | `U(S)`, including the parts of every master reached. Silent | Deletes `D(S)`. Silent |
| `"enforce"` | `D1(S)`. Raises on a part row without its master row; otherwise equals `D(S)` | `U1(S)`. Raises on a master row without all its part rows; otherwise equals `U(S)` | A split cannot reach `delete()`. Checked again inside the transaction; rolls back and raises on a split made by a concurrent insert |
| `"ignore"` | `D1(S)`. [Warns](#the-ignore-warning) if it holds a part row without its master row | `U1(S)`. Warns if it holds a master row without all its part rows | Deletes `D1(S)`. No further warning |

- Only downward expansions without `max_steps` can be deleted ([Closed downward](#closed-downward)).
- The table gives the expansions without `max_steps`. A bounded expansion with `"enforce"` or `"ignore"` makes one comparison, on its final rows, and tests both kinds of split ([Bounded expansions](#bounded-expansions-max_steps)).
- Reading a diagram, by `counts()`, iteration, or `d[T]`, never warns about or raises on entity integrity: the expansion has already decided it.
- `Table.delete(part_integrity=m)` is exactly `self.cascade(part_integrity=m).delete()`, with the same default, `"cascade"`, so its error or warning comes from building that cascade, and `seed.delete()` deletes exactly the rows `seed.cascade()` holds.

`"cascade"` is the mode for deletes, impact analysis, and exports: every row it holds comes with its whole entity instance, so a delete removes whole entities, and an impact report or an export shows them whole. `"enforce"` is the strict check you ask for, when a delete or an expansion must not widen to master rows you did not select. `"ignore"` is the deliberate break described below.

`D1` and `U1` are the closures under foreign keys alone ([Closures](#closures)). `"cascade"` adds whole entity instances, so it never splits one. `"enforce"` and `"ignore"` follow foreign keys only, and make the same comparison at build: `"enforce"` raises when it finds a split, and `"ignore"` warns. Without `max_steps`, the two checks of `"enforce"` are the only ways an instance can be split in each direction:

- **Down**, a master row always brings all its part rows, because every part row references its master through its chain of required foreign keys. So the only possible split is a part row without its master row.
- **Up**, `"enforce"` raises if a master row is held without all its part rows, or a part row without its master row and all its sibling part rows. Following foreign keys upward from a part row always reaches its master row, through the same chain, so the effective condition is a master row held without all its part rows.

By [T7](#derived-results), an `"enforce"` expansion that does not raise holds the same rows as `"cascade"`. Its nodes can still differ: the `D1` and `U1` node sets follow foreign keys only and then take each group they reach whole ([node set](#the-table-level-node-set)), so a table outside those groups that `"cascade"` reaches only through a group step, such as a child of a master that only a part of it led to, is not a node with `"enforce"`, and `d[T]` raises for it. With `"ignore"`, the expansion can split entity instances, on purpose.

!!! warning "`part_integrity="ignore"` breaks entity integrity on purpose"
    `"ignore"` is the deliberate instruction to break the rules of entity integrity and lineage. An expansion with `"ignore"` can hold part of an entity instance: downward, a part row without its master row; upward, a master row without some of its part rows. Deleting a downward one splits the instance in the database: it removes part rows while their master row and its other part rows stay. Rows read upward, for an export or a lineage report, may not be whole entities. Use `"ignore"` only when you intend such a split, for example to remove a few invalid part rows from an entity you keep. It belongs with the other operations that bypass the pipeline's integrity rules: inserting directly into an auto-populated table with [`allow_direct_insert=True`](data-manipulation.md#26-auto-populated-tables), changing a row in place with [`update1()`](data-manipulation.md#31-update1-method), which can also move a part row to another entity instance by changing its foreign key to its master where that foreign key is not in the primary key ([Data Manipulation](data-manipulation.md#35-when-to-use-updates)), and [`delete_quick()`](data-manipulation.md#47-delete_quick-method) on a part table. Each is a deliberate exception to those rules, for the pipeline's overall QA process to review. An expansion with `"ignore"` whose rows split an instance logs a [warning](#the-ignore-warning) while it is built.

The comparison of `"enforce"` and `"ignore"` depends on the rows, so `expand()` reads, while it builds the diagram, the keys it needs:

- **Down**, for each part table that is the seed or that the expansion reaches through a foreign key that is not [free](#bounded-expansions-max_steps), that is, one from outside its group, it compares the part rows it holds with the master rows it holds: those of the master's node, which holds none when foreign keys alone do not reach the master table, as in [G1](traversal-shapes.md#g1-part-to-master-lift) and [G5](traversal-shapes.md#g5-merge-table). A part table reached only through free foreign keys is not compared: each of its rows belongs to the instance of a row it references, a master row the expansion holds or a part row whose table is compared or reached the same way.
- **Up**, for each master table it holds rows of, it compares, for each part, the part rows of the master rows it holds with the part rows it holds. A part table that foreign keys alone do not reach, because it is not an ancestor of the seed's table, is a node only because its group is, and holds no rows, so a held master row with rows in that part makes the check fail, as in [G5](traversal-shapes.md#g5-merge-table).

With `"enforce"`, building the diagram raises if a comparison finds a split; with `"ignore"`, it logs the warning below. Every part row's master row, and every master row's part rows, exist in the database; what decides is whether the expansion holds them. A delete runs the downward check of `"enforce"` again inside its transaction ([Deleting a diagram](#deleting-a-diagram)).

Downward, the message is the one 2.3.7 raised:

```
DataJointError: Attempt to delete part table `lab`.`session__trial` before its master
`lab`.`session`: 1 master row(s) would be kept while losing part rows. Delete from
the master first, or use part_integrity='ignore' or 'cascade'.
```

Upward, it names the master and the part table whose rows the expansion does not hold:

```
DataJointError: part_integrity="enforce": the expansion holds rows of the master
`lab`.`session` (1 row) without all of their part rows in `lab`.`session__trial`.
Use part_integrity="cascade" to include whole entity instances, or "ignore" to
follow foreign keys only.
```

The count is written in the singular for one row and in the plural otherwise.

##### The `"ignore"` warning

An expansion with `"ignore"` logs a warning, while it is built, when, and only when, its rows split an entity instance. It decides by the comparison `"enforce"` makes, above: downward, a part row the expansion holds without its master row; upward, a master row it holds without all its part rows. When the comparison finds no split, the expansion logs nothing. The warning names each part table, its master table, and the number of master rows concerned:

```
WARNING: part_integrity="ignore": the expansion holds rows of the part table
`lab`.`session__trial` without their master rows in `lab`.`session` (1 master row).
```

```
WARNING: part_integrity="ignore": the expansion holds rows of the master
`lab`.`session` (1 row) without all of their part rows in `lab`.`session__trial`.
```

Each count is written in the singular for one row and in the plural otherwise.

- **Where it is decided.** In `expand()`, and so in `Table.cascade()` and `Table.trace()`, for every use of the rows: a delete, an export, or a lineage report. The warning reports what the rows are, before anything uses them.
- **Cost.** Building an expansion with `"ignore"` runs the comparison of `"enforce"`: downward, one query per part table that is the seed or that the expansion reaches through a foreign key that is not free; upward, one query per part of each master table it holds rows of. The common downward case, a seed at a master or at a table whose parts are reached only through free foreign keys, runs none. Upward there is no such case: a trace that passes through a master with parts usually holds it without some of its part rows, so an `"ignore"` trace through such a master usually warns, as an `"enforce"` one usually raises ([`Table.trace()`](#tabletrace)). Each query counts the distinct master keys concerned. The comparison materializes nothing and changes nothing the diagram holds: the rows are `D1(S)` or `U1(S)`, with or without a warning.
- **What does not warn.** Reading the diagram, by `counts()`, iteration, `d[T]`, or display, never warns. Nor does `delete()`: the expansion that built the diagram has already warned, so `Table.delete(part_integrity="ignore")` warns once, while it builds `self.cascade(part_integrity="ignore")` inside its transaction, before any row is deleted. Each build warns: a preview built separately and a `Table.delete()` on the same seed are two builds, and each logs the warning; deleting the preview by its own `delete()` logs it once. A `+`, `*`, or `-` does not compare again or warn: each operand warned, or raised, when it was built ([Union and intersection](#union-and-intersection), [Difference](#difference)).
- **When it is read.** The warning reflects the database when the diagram was built. A delete with `"ignore"` does not compare again inside its transaction: `"ignore"` already permits a split, so a part row inserted since the build can be deleted without its master row, and no warning reports it ([Concurrency](#concurrency)).

**Nested expansions.** Nesting two expansions gives `U(D(S))`: `dj.Diagram.expand(dj.Diagram.expand(S, "down"), "up")`. Each of the two is an expansion of its own, built and compared on its own rows. With `"ignore"` in the inner call, it warns on its own split, a part row it holds without its master row, also when the outer call brings that master row and its other part rows and the rows returned are whole.

!!! version-changed "Changed in 2.4"
    - `part_integrity` applies in every direction. Through 2.3.7, `expand()` did not exist and `Diagram.trace()` took no `part_integrity`; a trace then included a master's parts only when they lay on a foreign-key path to the seed, which none of the three modes reproduces ([`Table.trace()`](#tabletrace)).
    - An expansion with `"ignore"` warns when its rows split an entity instance. Through 2.3.7, `"ignore"` never warned.

```python
# Every row that depends on subject 1, by table
dj.Diagram.expand(Subject & {"subject_id": 1}, "down").counts()

# Everything a selected session was derived from
dj.Diagram.expand(Session & {"subject_id": 1, "session_id": 2}, "up")[Subject]
```

### `Table.cascade()` {#tablecascade}

```python
(Table & cond).cascade(part_integrity="cascade", max_steps=None)
```

The shorthand for `dj.Diagram.expand(self, "down", part_integrity=part_integrity, max_steps=max_steps)`, with the same defaults. It is a method of `Table`, so a table and a restricted table have it: `T & cond`, `T - cond`, and a chain of restrictions are still instances of `T`'s class, and a table alone is `T & True`. A join, a projection, an aggregation, a union, or a `dj.U` expression has no `cascade()`. To expand a diagram, call `dj.Diagram.expand(d, "down")`.

Without `max_steps`, it is the preview of `self.delete(part_integrity=...)`, which has the same default: the preview of a plain `(T & cond).delete()` is a plain `(T & cond).cascade()`. It loads every schema downstream of the seed and holds the rows the delete would remove. In every mode, the diagram it returns is closed downward and can be [deleted](#deleting-a-diagram) itself, and `self.delete(part_integrity=m, ...)` is exactly `self.cascade(part_integrity=m).delete(...)`. With `max_steps`, it is a [bounded expansion](#bounded-expansions-max_steps), which is not closed downward and cannot be deleted.

| Parameter | Type | Default | Description |
|-----------|------|---------|-------------|
| `part_integrity` | str | `"cascade"` | Master-part integrity policy |
| `max_steps` | int or None | `None` | The largest number of steps from the seed ([Bounded expansions](#bounded-expansions-max_steps)). `None` gives the full closure |

| `part_integrity` | Rows | Splits an entity instance |
|---|---|---|
| `"cascade"` (default) | `D(S)`, the same rows as `dj.Diagram.expand(self, "down")` | Never |
| `"enforce"` | `D1(S)`, which then equals `D(S)`. Raises `DataJointError` while the diagram is built if `D1(S)` holds a part row without its master row | Never |
| `"ignore"` | `D1(S)`: the rows reached through foreign keys alone. Logs a [warning](#the-ignore-warning) while the diagram is built if `D1(S)` holds a part row without its master row | Can: a part row without its master row and its other part rows |

`part_integrity` accepts only `"enforce"`, `"ignore"`, or `"cascade"`; any other value raises `ValueError`. The modes are defined under [`part_integrity` in each direction](#part_integrity-in-each-direction), and the [Cascade Specification](cascade.md) covers the delete itself.

!!! version-changed "Changed in 2.3.7"
    `Diagram.cascade()` checks `part_integrity="enforce"` itself. Through 2.3.6, the preview never raised this error; only `Table.delete()` checked, after deleting.

!!! version-changed "Changed in 2.4"
    - `Table.cascade()` is new. It replaces `Diagram.cascade()`, which is removed ([Removed in 2.4: `Diagram.cascade()` and `Diagram.trace()`](#removed-in-24-diagramcascade-and-diagramtrace)). Through 2.3.7, `Diagram.cascade(seed)` had its own propagation.
    - `Table.cascade()` and `Table.delete()` default to `part_integrity="cascade"`, the same default as `expand()`. Through 2.3.7, `Diagram.cascade()` and `Table.delete()` defaulted to `"enforce"`. Pass `part_integrity="enforce"` to keep the 2.3.7 refusal ([Delete](#delete)).
    - Every cascade can be deleted by its own `delete()`, including one built with `"ignore"`. Through 2.3.7, a diagram could not be deleted.
    - The preview is symbolic. Through 2.3.7, `Diagram.cascade()` read the keys of every lifted master, and of every seed restricted by a subquery, while it was built. From 2.4 it reads rows while it is built only for `dj.Top` seeds and, with `"enforce"` or `"ignore"`, the keys its comparison reads; a delete [materializes](#materialization-at-delete-time) what it needs inside its transaction.

    Kept from 2.3.7: with `"enforce"`, building the cascade raises, with the same message, when the cascade reaches a part row without its master row.

    Kept from 2.3.5: with `"cascade"`, a master joins the delete only if one of its part rows did ([#1591](https://github.com/datajoint/datajoint-python/issues/1591)).

```python
# Preview the impact of a delete across all loaded schemas, then delete
d = (Session & {"subject_id": 1}).cascade()
d.counts()
d.delete()
```

### `Table.trace()` {#tabletrace}

```python
(Table & cond).trace(part_integrity="cascade", max_steps=None)
```

The shorthand for `dj.Diagram.expand(self, "up", part_integrity=part_integrity, max_steps=max_steps)`, with the same defaults: the rows the seed depends on, `U(S)`. Like `cascade()`, it is a method of `Table`, so only a table and a restricted table have it; to trace from a diagram, call `dj.Diagram.expand(d, "up")`. It loads every schema upstream of the seed. A trace is not closed downward, so its `delete()` raises. The [Upstream Trace Specification](trace.md) covers its use and `self.upstream`, which helps a `make()` query the tables upstream of its own.

With `"enforce"`, a trace raises whenever it reaches a master row without reaching all its part rows by foreign keys, which is the usual case for a trace that passes through a master with parts; with `"ignore"`, it holds `U1(S)`, which can leave out part rows of the masters it holds, and [warns](#the-ignore-warning) when it does ([`part_integrity` in each direction](#part_integrity-in-each-direction)).

```python
trace = (MyChild & key).trace()
trace[Session].fetch1("session_date")
```

!!! version-changed "Changed in 2.4"
    - `Table.trace()` is new, and takes `part_integrity` and `max_steps`. It replaces `Diagram.trace()`, which is removed ([Removed in 2.4: `Diagram.cascade()` and `Diagram.trace()`](#removed-in-24-diagramcascade-and-diagramtrace)). Through 2.3.7, `Diagram.trace(seed)` had its own propagation and no `part_integrity`.
    - A trace includes all parts of every master it reaches, and the ancestors of those parts ([#1481](https://github.com/datajoint/datajoint-python/issues/1481)). In 2.3 it included a part only if the part lay on a foreign-key path to the seed.

### Indexing: `d[T]`

```python
d[Session]                  # a Table class or instance
d["Session"]                # a class name, or a full table name
```

Returns table `T` restricted to the rows its node holds, on any diagram:

- for a class or an instance, an instance of that class, `Session() & condition`, so the class's methods and part-table attributes keep working;
- for a string, the user's class when the diagram's context resolves the name, and otherwise a `FreeTable`.

The condition names exactly `T`'s primary key, so the result can be restricted further, fetched, or used as a new seed. A node that the engine compiles with no restriction ([Nodes that hold all rows](#nodes-that-hold-all-rows)) returns `T()`, all its rows. Indexing raises `DataJointError` if `T` is not a node of the diagram. A node can hold zero rows; indexing it returns an empty expression.

!!! version-changed "Changed in 2.4"
    A class key returns an instance of the user's class, `T() & condition`. Through 2.3.7, it returned a `FreeTable`, and indexing worked only on diagrams returned by `Diagram.trace()`.

### `counts()`

```python
diag.counts()
```

Returns the number of rows each node holds, without modifying data, on any diagram. A node that holds all rows counts all rows of its table. All nodes are counted in one transaction, which reads one snapshot of the database, so the counts agree with each other. When the connection already has a transaction open, such as inside `make()` or in a caller's transaction before `delete(transaction=False)`, `counts()` opens no transaction of its own: it reads inside the open one, and the counts agree with each other only as far as that transaction reads one snapshot. MySQL's default isolation level, REPEATABLE READ, reads one snapshot; PostgreSQL's default, READ COMMITTED, does not. The diagram keeps the result of its last `counts()`, which [`delete(verify=True)`](#deleting-a-diagram) compares with the rows it deletes.

**Returns:** `dict[str, int]` — full table name to row count, with one entry for every node. Nodes with no rows map to 0.

```python
counts = (Session & {"subject_id": 1}).cascade().counts()
# {'`lab`.`session`': 3, '`lab`.`trial`': 45, '`lab`.`processed_data`': 45}
```

!!! version-changed "Changed in 2.4"
    - All nodes are counted in one transaction, against one snapshot. Through 2.3.7, `counts()` ran one query per node and opened no transaction of its own, so, outside a transaction that read one snapshot, each count could see a different state.
    - `counts()` applies to every diagram and counts every node. Through 2.3.7, it raised on a diagram with no restriction, such as `dj.Diagram(schema)`, and left out the nodes that held no restriction, such as those added by `+ n`, `+ Table`, or the right operand of `+`.

### `remove()`

```python
diag.remove(X)
```

Takes whole master-part groups out of the diagram. A removed table is no longer a node: it holds no rows, and it is not drawn. The other nodes keep their rows.

- `X` is anything `+` and the [constructor](#constructor) accept as whole tables: a table with no restriction (`T & True` is `T` itself); a schema or a module; or another diagram, whatever rows it holds.
- `remove()` always removes whole groups, never a master or a part on its own ([Parts come with their master](#whole-groups)): it removes the group of every table of `X`. `d.remove(Session)` removes `Session` and all its parts, and `d.remove(Session.Trial)` removes `Session.Trial`, its master `Session`, and `Session`'s other parts. A schema or a module already holds whole groups; for a diagram, `remove()` removes the whole group of each of its tables.
- A table with a restriction that is not `True`, such as `T & cond` or `T - cond`, raises `DataJointError`: `remove()` acts on whole tables. To take some rows out of a node, use the difference, `d - (T & cond)` ([Difference](#difference)).
- An `X` that shares no table with `diag`, such as a table that is not a node of `diag`, removes nothing. It does not raise: the result is a valid diagram with the same tables and rows.

`remove()` changes only the diagram. It never deletes data: the rows of a removed table stay in the database, and the diagram no longer includes them.

**Returns:** a new `Diagram` without the removed groups. When it removes any table, the result is neither [closed downward](#closed-downward) nor [closed upward](#closed-upward), so its `delete()` raises, with a message that names `remove()`: a delete must keep every table it can reach.

A `remove()` that removes no table keeps whether the diagram is closed downward and closed upward. Whether a table was removed is known from the two sets of tables, without reading rows, so this keeps closure a property of how the diagram was built ([Design Principles](#design-principles)).

`d + T` adds a removed table back, with all its rows, together with its group, as for any table that is not a node of `d`; `d + (T & cond)` adds it back with the rows `cond` selects ([Operators](#operators)). The other tables of the group come back holding no rows.

```python
# The schema without Session and its parts: they are not drawn, and no data is deleted
dj.Diagram(schema).remove(Session)

# Everything downstream of Subject, without the tables of the analysis schema
dj.Diagram.expand(Subject, "down").remove(dj.Diagram(analysis))
```

!!! version-added "New in 2.4"
    `remove()`. Through 2.3.7, `dj.Diagram(schema) - Session` took `Session` out of the diagram. From 2.4, `-` removes rows and never removes a node ([Difference](#difference)), so the same view is `dj.Diagram(schema).remove(Session)`.

### `prune()`

```python
diag.prune()
```

Removes every node that holds no rows, empty parts included, so that a pruned diagram shows only the parts that hold rows. A master that holds no rows stays when one of its parts holds rows, because a part is never a node without its master ([Parts come with their master](#whole-groups)). This is how parts are hidden: `dj.Diagram(T)` and `+` bring `T`'s whole group, and `prune()` removes the parts that hold no rows. Unlike [`remove()`](#remove), `prune()` can take a part out without its master. `prune()` queries the database for the counts; no table or data is modified. A node that holds all rows counts zero when its table is empty. `-` removes rows, never nodes ([Difference](#difference)); `*` keeps only the tables of both operands; `remove()` and `prune()` take tables out of one diagram.

**Returns:** a new `Diagram` without the empty nodes. The result is never [closed downward](#closed-downward) nor [closed upward](#closed-upward), even when `prune()` removes nothing, because which tables it removes depends on the rows it counts, and closure is a property of how a diagram is built, never of its rows ([Design Principles](#design-principles)). So its `delete()` raises: a delete must keep every table it can reach, because a table that is empty when the diagram is built can gain rows before the delete runs.

!!! version-changed "Changed in 2.4"
    - `prune()` applies to every diagram, including expanded ones, and a pruned diagram cannot be deleted. Through 2.3.7, it raised on any diagram returned by `Diagram.cascade()` or `Diagram.trace()`.
    - `prune()` keeps a master that holds no rows when one of its parts holds rows. Through 2.3.7, it removed such a master and left its parts.

```python
# Export region around one subject, without empty tables
region = dj.Diagram.expand(dj.Diagram.expand(Subject & {"subject_id": 1}, "down"), "up").prune()
region.counts()
region             # display the region
```

### Iteration

Diagrams support iteration in topological order:

| Method | Order | Use Case |
|--------|-------|----------|
| `for ft in diagram` | Parents first | Data export, inspection |
| `for ft in reversed(diagram)` | Leaves first | Cascade delete |

Each iteration yields a `FreeTable` restricted to the node's rows, once for each node. The order keeps each part right after its master ([T8](#derived-results)).

`Table.delete()` uses `reversed(diagram)` internally to make changes in an order the database accepts. `Table.drop()` uses the same order on the tables it drops, which are its table's descendants in the foreign-key graph, not a diagram's whole groups: a dependent part of another master is dropped without its master ([Master-Part: Drop](master-part.md#5-drop-operations)).

### `restrict()`, removed

`Diagram.restrict()` is removed in 2.4; use `Diagram.expand()`. See [Removed in 2.4: `restrict()`](#removed-in-24-restrict) for the migration.

### Unloaded schemas

`expand()`, and so `Table.cascade()` and `Table.trace()`, first load every schema reachable through foreign keys in the direction of travel, including schemas the current process has not activated ([X1](traversal-shapes.md#x1-unloaded-downstream-schema)). An expansion with `max_steps` loads only the schemas its steps can reach. A table the connection cannot see, for lack of privileges, cannot be loaded. If a delete then fails with a foreign-key error, DataJoint names the two likely causes: a downstream table the connection cannot see, or a row inserted concurrently.

---

## Traversal specification

!!! version-added "New in 2.4"
    This section is the normative definition of `Diagram.expand()`, its shorthands `Table.cascade()` and `Table.trace()`, and `self.upstream`, whose keyed reads are upward expansions. The test suite checks the engine against an executable copy of these definitions, and the [Traversal Shape Catalog](traversal-shapes.md) works through one example per schema shape.

The definitions are about rows. The computation is about tables and restrictions, and must select the same rows.

The definitions assume that the schema does not change while a diagram is built and used: no table is declared, dropped, or altered in between. A diagram is read against the foreign keys that exist when it is built.

A diagram's rows need not satisfy P1 or P2 below. A diagram may hold a row without the rows it references or the rows that reference it, and a part row without its master row; it can still be drawn, counted, iterated, and read. Consistency is guaranteed only by the two properties a diagram tracks: a diagram [closed downward](#closed-downward) holds every row that references a row in it, which is what `delete()` requires, and a diagram [closed upward](#closed-upward) holds every row that a row in it references. An operation that could break either property does not refuse; its result does not carry the property. A bounded expansion carries neither: it stops after `max_steps` steps, so it can leave out rows that the property requires, even when its steps happen to reach all of them.

### Base principles

- **P1, referential integrity.** Every foreign-key value names an existing parent row.
- **P2, compositional integrity.** A master row and its part rows are one entity. They are inserted together and deleted together.
- **P3, reproducibility.** `make(key)` reads only rows that the row it computes depends on.
- **P4, minimality.** An operation touches no row it does not have to.

### Rows and relations

#### Foreign-key references

A foreign key `e` of a child table `C` references a parent table `P`. Its attribute map `attr_map_e` pairs attributes of `C` with the primary-key attributes of `P`; the names differ when the declaration renames them with `.proj()`. For a row `c` of `C`, `ref_e(c)` is the row of `P` whose primary key equals `c`'s values on those attributes. By P1, that row exists.

A foreign key is **in the primary key** when all its attributes are primary-key attributes of the child, wherever the reference is declared. It is **renamed** when any pair in `attr_map_e` has two different names, and **nullable** when any of its attributes in `C` is nullable.

**Parallel foreign keys.** Two foreign keys between the same pair of tables are separate references, each with its own `attr_map` ([S5](traversal-shapes.md#s5-parallel-foreign-keys)).

#### Nullable references

If any of `c`'s attributes in `e` is NULL, `ref_e(c)` is undefined: `c` references nothing through `e`. This is SQL's MATCH SIMPLE rule, which both supported backends apply: a foreign key with a NULL column is not checked. Foreign keys can share columns ([S3](traversal-shapes.md#s3-nullable-foreign-key-sharing-a-primary-key-column)), so a row can have some columns of a foreign key set and others NULL. Such a row still references nothing through that foreign key.

So a nullable reference left NULL contributes no parent upstream, and deleting rows of the parent table never reaches the row through it. A nullable reference that is set is an ordinary reference in both directions: deleting its parent row deletes the row. DataJoint never sets a reference to NULL to keep a row whose parent is deleted.

#### Parts and entity instances

A part belongs to its master through a **chain of required foreign keys**: a foreign key of the part that is not nullable and references the master, or references another part of the same master that belongs to it in the same way. Each foreign key in the chain may be in the part's primary key or among its secondary attributes, and may rename attributes. A foreign key that is not nullable is never NULL, so every row of the part references one row at each link of the chain, and reaches exactly one master row. A master and its parts form the master's **group**. Every part has such a chain: a part without one is refused at declaration ([Schema rules](#schema-rules-at-declaration)).

Each member of a group has an **anchor**, a member of the same group, and **anchor attributes**: the attributes of the member that hold the anchor's primary key. The anchor of the master is the master itself, with its primary key. For a part, each foreign key to its master or to another part of the same master gives an anchor:

- a foreign key to a member `Q` whose anchor attributes all lie in `Q`'s primary key gives `Q`'s anchor, with the attributes of the part that the foreign key pairs with `Q`'s anchor attributes. For `-> master`, these are the master's own key attributes, in the part's primary key or not; for `-> master.proj(m_id="master_id")`, the attribute `m_id`; for a foreign key to another part that carries the master's key in its primary key, the attributes that it pairs with them ([G7](traversal-shapes.md#g7-part-of-part-with-renamed-attributes));
- a foreign key to a part `Q` that holds its anchor's key among its secondary attributes, such as `Session.Segment` in [G9](traversal-shapes.md#g9-part-with-its-own-primary-key), gives `Q` itself as the anchor, with the attributes of the part that the foreign key pairs with `Q`'s primary key. A foreign key copies only the primary key of the table it references, so it cannot carry `Q`'s secondary attributes; the part reaches its master through `Q`'s row.

In every part, every foreign key to its master, or to another part of the same master, gives the same anchor and the same anchor attributes ([Schema rules](#schema-rules-at-declaration)). So every part has exactly one anchor. The part's **route** to its master is the chain of foreign keys that the anchors give, one per anchor, and a part follows it to reach its master. A part whose anchor is the master **carries the master's key** in its anchor attributes. A part whose anchor is another part holds no attribute of the master's key of its own: it reaches its master by joining along its chain, through its anchor's row, not by reading the master's key from its own rows. Two rows connected by a foreign key on a part's route reach the same master row, so every foreign key inside a group connects rows of one entity instance.

Parts declared before 2.4 may have a foreign key inside their group that is off their route. One such part references its master directly and also a part whose anchor is a part, such as `Session.Segment` in [G9](traversal-shapes.md#g9-part-with-its-own-primary-key): its anchor is the master, and the foreign key to the other part is off its route. Nothing keeps that foreign key inside the part row's own entity instance, and 2.4 refuses such a part at declaration. For a part declared earlier, `"cascade"` follows each part's route only: its expansion does not hold a row that a foreign key off the route connects to another instance, and a delete that would leave such a row referencing a deleted row is refused by that foreign key and rolls back. `"enforce"` and `"ignore"` follow a foreign key off the route as a step, like a foreign key to a table outside the group.

For a row `r` of a part:

- `master(r)` is the master row that `r` reaches by following its route: the row of its anchor whose primary key equals `r`'s anchor attributes, or, when that anchor is a part, that row's own `master(·)`;
- `inst(r)`, the **entity instance** of `r`, is `master(r)` together with every row of every part of the same master that reaches the same master row.

For a master row `m`, `inst(m)` is `m` together with the part rows that reach `m`. For any other row `r`, `inst(r) = {r}`. Entity instances never overlap: each part row reaches exactly one master row.

#### Row relations

For a row `r`:

- `child(r) = {c : ref_e(c) = r for some foreign key e}` — the rows that reference `r`;
- `parent(r) = {ref_e(r) : e a foreign key of r's table, ref_e(r) defined}` — the rows `r` references;
- `inst(r)` — its entity instance, above;
- `down(r) = child(r) ∪ inst(r)`;
- `up(r) = parent(r) ∪ inst(r)`.

`up` is exactly the converse of `down`: `y ∈ down(x)` if and only if `x ∈ up(y)`. `parent` is the converse of `child`, and sharing an entity instance is symmetric.

### Closures

A set of rows `X` is:

- **closed downward** if, with each of its rows `r`, it contains `child(r)`: it is closed under foreign keys, followed from parent to child;
- **closed upward** if, with each `r`, it contains `parent(r)`;
- **entity-closed** if, with each `r`, it contains `inst(r)`: it holds every entity instance it touches whole.

Closed downward is about referential integrity alone. Entity integrity is the separate property of being entity-closed, which the `part_integrity` mode of an expansion decides.

Let `S` be the set of rows the seed selects. Then:

- the **downward closure** `D(S)` is the smallest set that contains `S` and is closed downward and entity-closed;
- the **upward closure** `U(S)` is the smallest set that contains `S` and is closed upward and entity-closed;
- `D1(S)` is the smallest set closed downward that contains `S`: it follows foreign keys alone, with no entity-instance step;
- `U1(S)` is the smallest set closed upward that contains `S`.

Each exists, because an intersection of sets with any of these properties has the same properties. Each is computed by starting from `S` and adding `down` (or `up`, `child`, or `parent`) neighbors until nothing new appears; in mathematical terms it is the *least fixed point* of that step. Every closure here is finite because the database is.

| Call | Rows |
|---|---|
| `expand(seed, "down")` | `D(S)` |
| `expand(seed, "up")` | `U(S)` |
| `expand(expand(seed, "down"), "up")` | `U(D(S))`, the upward closure of the downward closure |

These are the rows with `part_integrity="cascade"`, the default of `expand()`. With `"ignore"`, the rows of an expansion are `D1(S)` and `U1(S)`, and the expansion warns when they split an entity instance, which is exactly when they differ from the rows with `"cascade"`. With `"enforce"`, they are the same, and the expansion raises exactly when they differ from the rows with `"cascade"` ([`part_integrity` in each direction](#part_integrity-in-each-direction), T7). A nested call is two expansions, each with its own mode, compared on its own rows: with `"ignore"` in both, it holds `U1(D1(S))`.

**Why an export takes `U(D(S))`.** An export region must stand on its own: every foreign key in it must resolve inside it, and every entity instance in it must be whole. `U(D(S))` is the smallest such region that contains everything that depends on `S` (T6). The other two combinations fail:

- `D(U(S))` adds every descendant of every ancestor. For a seed under a shared lookup table, that is most of the database.
- `D(S) ∪ U(S)` misses the other parents of the descendants. In [S5](traversal-shapes.md#s5-parallel-foreign-keys), exporting neuron 1 this way would carry synapse (3, 1) without neuron 3.

#### Bounded closures

`max_steps=n` stops the closures after `n` steps. For a set of rows `X`, write `inst(X)`, `child(X)`, and `parent(X)` for the union of `inst(r)`, `child(r)`, and `parent(r)` over the rows `r` of `X`. With `"cascade"`:

```
D⁰(S) = inst(S)          Dᵏ⁺¹(S) = Dᵏ(S) ∪ inst(child(Dᵏ(S)))
U⁰(S) = inst(S)          Uᵏ⁺¹(S) = Uᵏ(S) ∪ inst(parent(Uᵏ(S)))
```

With `"enforce"` and `"ignore"`, the [free foreign keys](#bounded-expansions-max_steps) are followed at no cost, but only in the direction of travel. A foreign key is free when it lies inside a group, from a part to its master or to another part of the same master, and gives the part's anchor; by the [schema rules](#schema-rules-at-declaration), it connects only members of one entity instance. A foreign key off a part's route ([Parts and entity instances](#parts-and-entity-instances)) is not free: it is a step like a foreign key to a table outside the group. The test is made once for each foreign key, not for each row. For a set of rows `X`, `in↓(X)` is `X` together with every row reached from it by following free foreign keys from parent to child, as often as they lead; `in↑(X)` is the same from child to parent. For a master row `m`, `in↓({m}) = inst(m)`, because every part row is reached from its master along its chain of required foreign keys, each of which is free, and no free foreign key leaves the instance ([Parts and entity instances](#parts-and-entity-instances)); for a part row `r`, `in↑({r})` holds `master(r)` and the part rows `r` references inside its instance, such as those on its chain, but not the sibling part rows that `r` does not reference. Then:

```
D1⁰(S) = in↓(S)          D1ᵏ⁺¹(S) = D1ᵏ(S) ∪ in↓(child(D1ᵏ(S)))
U1⁰(S) = in↑(S)          U1ᵏ⁺¹(S) = U1ᵏ(S) ∪ in↑(parent(U1ᵏ(S)))
```

`Dⁿ(S)` holds exactly the rows reached from `S` by a path of at most `n` `child` steps, each step followed by completing the instance of the row it reaches; `D1ⁿ(S)` holds the rows reached by at most `n` `child` steps, each followed by the free steps down inside the instance. The free foreign keys cost nothing in either kind. Every other foreign key is a step like any other, such as a part's reference to a table outside its group. Each `Dⁿ(S)` and `D1ⁿ(S)` is the set of rows at a distance of at most `n` from `S`, and likewise upward. The sequences grow with `k` and reach their closures: `D(S)` is the union of all `Dᵏ(S)`, and likewise for `U`, `D1`, and `U1`, since a set closed downward is also closed under `in↓`, and a set closed upward under `in↑`. Because entity instances never overlap, each `Dᵏ(S)` and `Uᵏ(S)` is entity-closed. Each `D1ᵏ(S)` holds all the part rows of every master row in it, and each `U1ᵏ(S)` the master row of every part row in it, so the only splits a bounded `"enforce"` or `"ignore"` expansion can hold are those of the closure in the same direction.

| Call | Rows, with `"cascade"` | Rows, with `"enforce"` or `"ignore"` |
|---|---|---|
| `expand(seed, "down", max_steps=n)` | `Dⁿ(S)` | `D1ⁿ(S)` |
| `expand(seed, "up", max_steps=n)` | `Uⁿ(S)` | `U1ⁿ(S)` |

The bounded expansions are extensive and monotone, like the closures (T1), and additive (T2), but not idempotent: expanding a bounded result again takes further steps. `dj.Diagram.expand(dj.Diagram.expand(d, "down", max_steps=1), "up", max_steps=1)` is `U¹(D¹(S))`: each call counts its steps from its own seed, so it allows one step down and then one step up, and includes the other parents of the children. The one-step neighborhood, `dj.Diagram.expand(d, "down", max_steps=1) + dj.Diagram.expand(d, "up", max_steps=1)`, is `D¹(S) ∪ U¹(S)`: the rows within one step of `S`, down or up. In general, `Dⁿ(S) ∪ Uⁿ(S) ⊆ Uⁿ(Dⁿ(S))`, and the two can differ for every `n ≥ 1`; without a bound, the nested call is `U(D(S))`.

### Operations

#### Delete

`Table.delete(part_integrity=m)` is exactly `self.cascade(part_integrity=m).delete()`, in every mode, and the two have the same default, `"cascade"`. So `seed.delete()` deletes exactly the rows that `seed.cascade()` previews, whole entity instances included: `(Session.Trial & key).delete()` deletes the sessions of the selected trials, with all their trials and everything that depends on them. To refuse a delete that would widen to master rows the seed did not select, pass `part_integrity="enforce"`. `Table.delete()` builds the cascade, and deletes its rows in **one transaction**. A diagram that is [closed downward](#closed-downward), such as any cascade, a `+` or `*` of cascades, or a cascade minus a trace, is deleted by its own [`delete()`](#deleting-a-diagram).

| `part_integrity` | Deletes |
|---|---|
| `"cascade"` (default) | `D(S)` |
| `"enforce"` | `D1(S)`, if it is **lift-closed**: it contains `master(r)` for every part row `r` in it. It then equals `D(S)`. Otherwise building the cascade raises, and nothing is deleted. |
| `"ignore"` | `D1(S)`. A part row can be deleted while its master and sibling part rows stay. |

By T7, `"enforce"` deletes `D(S)` when the entity-instance step would add nothing to `D1(S)`, and refuses otherwise. `"cascade"` and `"enforce"` therefore never split an entity instance, also when other sessions insert rows during the delete ([Concurrency](#concurrency)). `"ignore"` can, and is meant only for splitting instances on purpose ([`part_integrity` in each direction](#part_integrity-in-each-direction)). In every mode the rows deleted are closed downward, so no remaining row references a deleted one (T4).

The delete decides nothing about entity integrity that the cascade has not already decided. With `"enforce"`, a split raises while the cascade is built; with `"ignore"`, the cascade [warns](#the-ignore-warning) while it is built, when `D1(S)` differs from `D(S)`, and the delete does not warn again.

**Preview.** A delete can be previewed as a separate step: build the cascade, inspect it with `counts()`, iteration, or `d[T]`, and then delete it, or delete the same seed with `Table.delete()` and the same `part_integrity`, which builds the cascade again, and with `"ignore"` warns again. For a delete that runs unattended, this separate step, followed by `delete(verify=True, prompt=False)`, is the recommended dry run. With `prompt=True`, whose default comes from `dj.config["safemode"]`, the delete also shows a preview inside its transaction and asks before it commits ([Deleting a diagram](#deleting-a-diagram)).

!!! version-changed "Changed in 2.4"
    `Table.delete()` and `Part.delete()` default to `part_integrity="cascade"`. Through 2.3.7, they defaulted to `"enforce"`, and refused a delete that reached part rows without their master rows. From 2.4, such a delete removes the whole entity instances: `(Session.Trial & key).delete()` deletes the selected trials' sessions, all their trials, and everything that depends on them. Pass `part_integrity="enforce"` to keep the 2.3.7 refusal. A preview with `seed.cascade().counts()`, and `delete(verify=...)`, show and check what a delete removes before it commits.

#### Trace

`seed.trace()`, which is `dj.Diagram.expand(seed, "up")`, selects `U(S)`; with `part_integrity="ignore"`, `U1(S)`.

#### Export

`dj.Diagram.expand(dj.Diagram.expand(seed, "down"), "up")` selects `U(D(S))`: the downward closure of the seed's rows, then the upward closure of that ([Why an export takes `U(D(S))`](#closures)).

#### `self.upstream`

`self.upstream` helps a `make()` write correct queries against the tables upstream of its own. It is a property of every auto-populated table. It holds tables, not rows: it never checks whether a key or a row lies upstream of anything, and reads nothing from the database when it is indexed. A query it returns is evaluated lazily, like any other query expression. For the edge cases of keyed reads, see [Reading Upstream Rows in Depth](../../explanation/upstream-keyed-reads.md).

**The cone.** The **cone** `C` of an auto-populated table `T` is a set of tables:

- every table upstream of `T` or of any of `T`'s parts, through any foreign key, in the primary key or among the secondary attributes, renamed or not, transitively;
- with every master in `C`, its whole group, the master and all its parts, and every table upstream of those parts.

`T` and its own parts are not in `C`. This is the `up` [node set](#the-table-level-node-set) of `T`'s group, without the group itself: the ancestors of `T`'s group in the [graph of groups](#derived-results), each group taken whole. `self.upstream` is a diagram whose nodes are the tables of `C`, with no restrictions. It depends only on the schema, not on a key, so it is built on first access, by loading the schemas upstream of `T`, and works anywhere: inside `make()`, in each phase of a [tripartite `make()`](autopopulate.md#45-tripartite-make-pattern), and outside `make()`, such as at the prompt, to try the queries a `make()` will issue.

##### Indexing forms

| Form | Returns |
|---|---|
| `self.upstream[X]` | `X`, with no restriction |
| `self.upstream[X, key]` | the rows of `X` that the rows `key` names, through the foreign keys of `T` and of its parts, depend on: the rows of `X` in their upward expansion |

`X` may be:

- **a table class**, such as `Session`, or a table object with no restriction, such as `Session()`. A restricted table, such as `Session & key`, is refused with `DataJointError`: the restriction comes from `key`;
- **an attribute name**, a `str` such as `"session_date"`. It names the one table of `C` where that attribute originates: the table that declares it itself, not one that inherits it through a foreign key. The table is found from the attribute lineage that the library records ([Semantic Matching](semantic-matching.md)). For an attribute without a lineage record, such as a secondary attribute that no foreign key supplies, or any attribute of a schema without lineage records, it is the table whose heading has the attribute and none of whose foreign keys supplies it. When no table of `C` declares the attribute, the call raises `DataJointError` that says so. When more than one does, it raises `DataJointError` that lists them.

The result is an instance of the user's class for `X` when that class can be found, and otherwise a `FreeTable`. It is a query expression like any other: every fetch method works on it (`fetch1()`, `fetch()`, `to_dicts()`, `to_arrays()`, `to_pandas()`, `keys()`, iteration, `len()`), and so does every query operator. Neither form assumes one row, and neither raises for an empty result: `self.upstream[X, key]` selects whatever rows `key` reaches, possibly none, and a fetch reports an empty result as it does for any query.

Both forms raise `DataJointError` for `T` and its parts, which `make()` writes, and for a table outside `C`.

##### Keyed reads

`key` is a `dict`, usually the key passed to `make()`. It may be extended with values of `T`'s secondary foreign-key attributes, or with values of attributes of one of `T`'s parts, such as the value `make()` chose for a secondary reference. It may also be narrowed to the attributes of one foreign key ([Several routes to one table](#several-routes-to-one-table)).

**Definition.** The **references** of `T` are its foreign keys, in the primary key or among the secondary attributes, renamed or not, and the foreign keys of `T`'s parts, other than those to `T` and to other parts of `T`. Let `e1, e2, …` be the references whose attributes `key` gives in full, each with a value other than `None`. Each `ei` leads from `T` or one of its parts to a table `Pi`, and `ki` is the dict on `Pi` that pairs `Pi`'s attributes with the values `key` gives for `ei`, through the foreign key's attribute map, renamed references included. Then

```python
self.upstream[X, key] == (
    dj.Diagram.expand(P1 & k1, "up") + dj.Diagram.expand(P2 & k2, "up") + ...
)[X]
```

In words: take the rows that `key` names through the references it gives, and return the rows of `X` among those rows and the rows they depend on. A reference with an attribute that `key` leaves out, or gives as `None`, adds no term. An attribute of `key` that belongs to no reference it gives restricts nothing: with `{"session_id": 5, "trial_id": 3}`, the read of `Session.Trial` holds every trial of session 5. To narrow a result further, restrict it, as in [Reading within the contract](#reading-within-the-contract).

**Computation.** By additivity ([T2](#derived-results)), the sum is one upward expansion of the union of the seeds, and that is how the library computes it: one [diagram seed](#diagram-seeds) with a node for each referenced table, restricted to the dicts of the references to it, and one call to `dj.Diagram.expand(seed, "up")`, with its default `part_integrity="cascade"`. Every rule of the upward expansion applies unchanged: [R1, up](#up-from-a-child-to-a-parent) across foreign keys, renamed or not; the [master lift and re-expansion](#r2-the-master-lift) inside the group of an upstream master, so entity instances are taken whole and a part of an upstream master, or a table that only such a part references, is read with the key like any other table of `C`; and the [computation](#computation) of the restrictions as subqueries. So a keyed read agrees with the upward expansion by construction. Building the expansion reads no rows, so indexing reads nothing from the database.

**Errors.** A keyed read raises `DataJointError` only for reasons that depend on the schema and on which attributes `key` gives, never on the rows:

- `X` is `T` or one of its parts, or a table outside `C`, as for `self.upstream[X]`;
- `key` gives no reference in full: the error names each reference of `T` and of its parts, and its attributes;
- `X` is in `C` but not in the expansion of the references that `key` gives: the error names the references that `key` gives, the references whose expansion would reach `X` with the attributes `key` lacks, such as the secondary reference that `make()` chose and did not add to `key`, and the call to write, such as `self.upstream[X, {**key, "model_name": ...}]`.

A read whose references name no existing row, or whose expansion holds no row of `X`, returns an empty result.

##### Several routes to one table

When `T` references a table through two foreign keys, such as `-> Session.proj(pre_session="session_id")` and `-> Session.proj(post_session="session_id")`, the key of `make()` gives both, and a keyed read holds the union: `self.upstream[Session, key]` holds both sessions, and `self.upstream[Animal, key]` the animals of both. To read one, pass a key with only the attributes of that reference:

```python
pre = self.upstream[Session, {"pre_session": key["pre_session"]}].fetch1()
pre_animal = self.upstream[Animal, {"pre_session": key["pre_session"]}].fetch1()
```

Both readings stay within the row's upstream: the union holds what the row depends on through both references, and the narrowed read what it depends on through one.

The two readings diverge whenever two references that `key` gives reach one table by routes that do not carry the same attribute values. Two references to the same table are one such case. Two more arise in practice:

- **A renamed reference to a table that another reference also reaches.** With `-> Session` and `-> Subject.proj(control_id="subject_id")` in `T`'s primary key, where `Session`'s primary key references `Subject`, `self.upstream[Subject, key]` holds the session's subject and the control. The session's subject is read with `{"subject_id": key["subject_id"], "session_id": key["session_id"]}`, and the control with `{"control_id": key["control_id"]}`.
- **A direct reference beside a route through a secondary reference.** With `T` referencing `Session` and, through a secondary attribute, `Rig`, where each session references its own rig through a secondary attribute, a key extended with the chosen `rig_id` reads both rigs. The chosen rig is read with `{"rig_id": key["rig_id"]}`, and the session's rig with `{"session_id": key["session_id"]}`.

In every case each row of the union is in the row's lineage, and a key narrowed to the attributes of one reference reads that reference alone. Routes that carry the same attribute values through primary keys, such as a diamond, reach the same rows, and two parts of an upstream master that reference the same table give the rows of the whole entity instance, which the row depends on as a whole. When a table above `T`, rather than `T` itself, references a table twice, no narrowed key separates the two references, since a key names only `T`'s references: a keyed read holds the rows of both, and `make()` selects one by restricting the result with a value it has read, such as `self.upstream[Animal, key] & {"animal_id": pair["animal_a"]}`.

A keyed read does not check its result against the values in `key`. When `T` references a table both directly and through another referenced table, and the two references share no attribute, the database does not tie them together, and the routes can reach different rows: with `T` referencing `Subject` in its primary key and, through a secondary attribute, a `Session` keyed by `session_id` alone that references its own subject, a row of `T` may name subject 1 and a session of subject 2. The keyed read then holds both subjects, in `T`'s `make()` when the key is extended with the chosen session, and in every table below `T`, because both are in the lineage the row records. A design that references a table both directly and through a descendant without a shared attribute can record contradictory lineage; design review catches it by asking for the shared attribute, such as `Session` keyed by `-> Subject`. To read the subject that `key` names, restrict by it: `self.upstream[Subject, key] & {"subject_id": key["subject_id"]}`.

##### Examples

**A secondary reference upstream.** A session references its animal through a secondary attribute:

```python
@schema
class Animal(dj.Entry):
    definition = """
    animal_id : int32
    ---
    species : varchar(32)
    """

@schema
class Session(dj.Entry):
    definition = """
    session_id : int32
    ---
    -> Animal
    session_date : date
    """

@schema
class Activity(dj.Compute):
    definition = """
    -> Session
    ---
    level : float64
    """
```

In `Activity.make(key)`, `key` is `{"session_id": 5}`. `Animal & key` restricts by no attribute of `Animal`, so it selects every animal. `self.upstream[Animal, key]` is `dj.Diagram.expand(Session & {"session_id": 5}, "up")[Animal]`: session 5 and the animal it references, compiled as `Animal & (Session & {"session_id": 5}).proj("animal_id")`. `self.upstream["species", key]` names the same table, and selects the same row.

**Entity instances upstream.** Sessions follow protocols, a protocol's steps use devices, and a session's trials are parts of the session:

```python
@schema
class Device(dj.Lookup):
    definition = """
    device_id : int16
    ---
    model : varchar(32)
    """

@schema
class Protocol(dj.Lookup):
    definition = """
    protocol_id : int16
    ---
    description : varchar(255)
    """

    class Step(dj.Part):
        definition = """
        -> master
        step : int16
        ---
        -> Device
        duration : float32
        """

@schema
class Session(dj.Entry):
    definition = """
    session_id : int32
    ---
    -> Protocol
    session_date : date
    """

    class Trial(dj.Part):
        definition = """
        -> master
        trial_id : int16
        ---
        stimulus : varchar(32)
        """

@schema
class SessionSummary(dj.Compute):
    definition = """
    -> Session
    ---
    n_trials : int32
    n_devices : int32
    """
```

In `SessionSummary.make(key)`, `key` is `{"session_id": 5}`, and the seed is `Session & {"session_id": 5}`:

- `self.upstream[Session.Trial, key]`: the expansion takes the entity instance of session 5 whole, so it holds every trial of session 5, `Session.Trial & {"session_id": 5}`.
- `self.upstream[Device, key]`: session 5 references its protocol through a secondary attribute; the expansion takes that protocol's entity instance whole, with all its steps, and the devices those steps reference: `Device & (Protocol.Step & (Session & {"session_id": 5}).proj("protocol_id")).proj("device_id")`. `Device` is reached only through a part of an upstream master, and is read with the key like any other table of `C`.

If `Protocol` had a second part, `Calibration`, that also references `Device`, `self.upstream[Device, key]` would hold the devices of the protocol's steps and of its calibrations: the protocol's entity instance is one whole, and the session depends on all of it. To read the devices of the steps alone, restrict by the steps: `self.upstream[Device, key] & self.upstream[Protocol.Step, key].proj("device_id")`.

##### Reading within the contract

`self.upstream` makes the reads of a `make()` easy to write and to inspect; it does not check them. A `make()` reads only from its row's upstream cone ([contract rule 3](autopopulate.md#43-the-make-reproducibility-contract)) when its code meets these conditions:

1. Every table it reads is read through an expression that `self.upstream[X, key]` returned, with `key` the key of the call, possibly extended with the values the new row or its parts store in their secondary foreign keys, or narrowed to the attributes of some of its references. Such expressions may be combined with each other by the query operators, and restricted by dicts, by lists of dicts, and by strings that name only their own attributes and literal values. A table that `self.upstream[X]` returned without a key is read only restricted by such an expression. No other table, restricted table, or query expression is read: not `T` or its parts, not `T.key_source`, not `self.upstream[X]` alone, and no SQL sent through the connection.
2. A value stored in a secondary foreign key is computed, copied from a row already read, or chosen among rows already read; reading above it uses that stored value in `key`.
3. It deletes no row of a table upstream of `T` ([contract rule 6](autopopulate.md#43-the-make-reproducibility-contract)).

**Vanished parents.** If a row that the key references through a foreign key of `T`'s primary key no longer exists when `make()` runs, because another session deleted it after the key was reserved, `populate()` skips the job: it records no error, and the job does not get the `ignore` status ([Stale and orphaned jobs](autopopulate.md#124-stale-and-orphaned-jobs)). In a tripartite `make()`, this check is made again before the second run of `make_fetch`. It is a check of `populate()`, not of `self.upstream`.

!!! version-changed "Changed in 2.4"
    Through 2.3.7, `self.upstream` was `Diagram.trace(self & key)`, available only inside `make()`: it was built from the foreign keys of the primary key only, and `self.upstream[X]` came with the key already applied, because the engine copied the key's condition upward, which is not sound in general (see [R1, up](#up-from-a-child-to-a-parent)). In 2.4, `self.upstream` is the cone of `T` as a set of tables, secondary dependencies and the parts of upstream masters included, and does not depend on the key. `self.upstream[X]` returns `X` without restriction; code that read `self.upstream[X].fetch1()` reads `self.upstream[X, key].fetch1()`. A keyed read is the upward expansion of the rows that the key names through the foreign keys of `T` and of its parts, so it reaches every table of the cone above those references, the parts of upstream masters and the tables above them included.

### Derived results

Each result below follows from the definitions and is checked by the test suite.

**T1, closure.** `D`, `U`, `D1`, and `U1` are *extensive* (`X(S) ⊇ S`), *monotone* (`A ⊆ B` implies `X(A) ⊆ X(B)`), and *idempotent* (`X(X(S)) = X(S)`).

Every closure under a relation has these properties: the result contains `S` by construction, a larger starting set reaches at least the same rows, and a set that is already closed gains nothing from closing it again.

**T2, additivity.** `X(A ∪ B) = X(A) ∪ X(B)` for `X` = `D`, `U`, `D1`, `U1`, and for their compositions, such as `U(D(·))`, and for each of their [bounded](#bounded-closures) forms with the same `n`.

Each step adds the neighbors of a single row, so a row is in `X(S)` exactly when a chain of steps leads to it from one row of `S`, and that is the case for `A ∪ B` exactly when it is the case for `A` or for `B`; a bound on the length of the chain changes nothing in this argument. For the composition, `U(D(A ∪ B)) = U(D(A) ∪ D(B)) = U(D(A)) ∪ U(D(B))`. So several seeds give the union of their expansions: the traversal never intersects the rows that reach a table along different paths, `expand(a, "down") + expand(b, "down")` holds `D(S_a ∪ S_b)`, and the expansion of a [diagram seed](#diagram-seeds) is the union of the expansions of its nodes' rows.

**T3, duality.** `y ∈ D({x})` if and only if `x ∈ U({y})`.

A chain of `down` steps from `x` to `y`, read backwards, is a chain of `up` steps from `y` to `x`, because `up` is the converse of `down`. So deleting `x` deletes exactly the rows whose upstream contains `x`. Because a delete lifts part rows to their master, a trace must include the parts of an ancestor master, and their ancestors ([#1481](https://github.com/datajoint/datajoint-python/issues/1481); [G5](traversal-shapes.md#g5-merge-table)). `D1` and `U1` are likewise dual: `y ∈ D1({x})` if and only if `x ∈ U1({y})`, since `parent` is the converse of `child`.

**T4, delete safety.** If the database satisfies P1, removing a set closed downward keeps P1, and removing an entity-closed set removes each entity instance either whole or not at all (P2). `D(S)` has both properties, and is the smallest superset of `S` that does (P4).

A set closed downward contains every child of every row in it, so no remaining row references a removed one; an entity-closed set contains the entity instance of every row in it, so no instance is split. Conversely, a removed set `X ⊇ S` that keeps P1 must contain the children of its rows, and one that keeps instances whole must contain their instances, so such an `X` contains `D(S)`. `D1(S)`, the rows of `"ignore"`, is closed downward, so removing it keeps P1; it need not be entity-closed, so removing it can split an instance.

**T5, read boundary.** `U(S)` stands on its own: every foreign key of its rows resolves inside it, and every entity instance in it is whole. It is the smallest superset of `S` with that property, and so the set of rows `S` depends on (P3).

The argument is T4's with `parent` in place of `child`. `U1(S)`, the rows of a trace with `"ignore"`, is closed upward, so every foreign key of its rows resolves inside it, but it can hold a master row without some of its parts.

**T6, the export region.** `U(D(S))`, the rows of `dj.Diagram.expand(dj.Diagram.expand(seed, "down"), "up")`, contains `D(S)` and is closed upward and entity-closed, so it stands on its own. It is the smallest set with these properties that contains `D(S)`. As a function of `S`, `U(D(·))` is extensive and monotone but not idempotent.

`U(D(S))` is `U` of `D(S)`, so T5 applies to it with `D(S)` as the seed. For non-idempotence, take a table `A` with two child tables `B` and `C`, and a row `a` with one child `b` in `B` and one child `c` in `C`. With `S = {b}`, `U(D(S)) = U({b}) = {a, b}`, and `U(D({a, b})) = U({a, b, c}) = {a, b, c}`: the second application picks up `a`'s other descendant.

**T7, enforce.** A set closed downward is entity-closed if and only if it is **lift-closed**: it contains `master(r)` for every part row `r` in it. A set closed upward is entity-closed if and only if it is **part-complete**: it contains every part row of every master row in it. Hence `D1(S) = D(S)` if and only if `D1(S)` is lift-closed, and `U1(S) = U(S)` if and only if `U1(S)` is part-complete.

Every row of a part can be reached from its master row by `child` steps along its route, the chain of required foreign keys that its anchors give: each foreign key on the route is not nullable, so it is never NULL, and it leads to the row of the part's anchor, which reaches the same master row, so it stays in the same entity instance. This uses only that the route is not nullable: whether its foreign keys lie in the primary key does not matter. Read backwards, the same chain reaches the master row from the part row by `parent` steps.

- Down: a set closed downward holds, with each master row, all its part rows, by the chain. If it also holds the master of each of its part rows, it holds the whole instance of each of its rows. `D1(S)` is then closed downward and entity-closed, so it contains `D(S)`; it is contained in `D(S)`, so it equals it.
- Up: a set closed upward holds, with each part row, its master row, by the chain read backwards. If it also holds all part rows of each of its master rows, it holds the whole instance of each of its rows, and `U1(S) = U(S)` by the same argument.

Conversely, an entity-closed set is lift-closed and part-complete. So an `"enforce"` expansion raises exactly when its rows are not entity-closed, and otherwise holds the rows of `"cascade"`. In a nested call, each expansion applies this to its own rows: if neither raises, `D1(S) = D(S)` and then `U1(D(S)) = U(D(S))`, but the inner one can raise although the outer one would make its rows entity-closed. For example, in [G1](traversal-shapes.md#g1-part-to-master-lift), the seed `Session.Trial & {"session_id": 3}` gives `D1 = {trial (3, 1)}`, a part row without its master, so the inner `"enforce"` expansion down raises, although `U1` of it, trial (3, 1) and session 3, is the whole instance. A part row held without its master row is the only split possible downward, and a master row held without all its part rows the only split possible upward, which is why each check of `"enforce"` looks only for that one.

**T8, ordering.** `topo_sort` succeeds if and only if the graph of groups `Q` is acyclic. The **graph of groups** `Q` is the table-level foreign-key graph with each master and its parts merged into a single node. In every schema that follows the declaration rules, `Q` is acyclic ([Schema rules](#schema-rules-at-declaration)), and the library assumes every schema does: it does not check schemas at run time. Because `Q` is acyclic over all tables, the order of all loaded tables, restricted to the tables an operation reaches, is a valid order for that operation, so whether an operation sorts every loaded table or only those it reaches is an implementation choice, not a requirement. Sorting only the tables an operation reaches is recommended: the operation then depends only on the tables it touches.

`topo_sort` keeps each part right after its master, so it sorts the table graph after adding, for each part, an edge from each of the part's parents outside its group to its master. The master reaches each part along its chain of required foreign keys, so a cycle in `Q` becomes a cycle in that graph. Conversely, a cycle in that graph cannot stay inside one group, because foreign keys between tables never form a cycle, so it maps to a cycle in `Q`.

**T9, combination.** If `A` and `B` are closed downward, so are `A ∪ B` and `A ∩ B`. The same holds for sets closed upward, and for entity-closed sets.

Take a row `x` of `A ∩ B` and a row `y` in `child(x)`. `A` is closed downward, so `y ∈ A`; `B` is too, so `y ∈ B`; so `y ∈ A ∩ B`. For `A ∪ B`, `x` is in `A` or in `B`, and `y` is in the same one. The argument is the same with `parent` or `inst` in place of `child`. Hence, for diagrams:

- `a.cascade() + b.cascade()` holds `D(S_a) ∪ D(S_b)`, which is `D(S_a ∪ S_b)` by T2: the rows a delete of both seeds removes.
- `a.cascade() * b.cascade()` holds `D(S_a) ∩ D(S_b)`, the rows that depend on both seeds. It is closed downward and entity-closed, so removing it keeps P1 and P2 (T4).
- An `"enforce"` cascade that did not raise holds `D(S)` (T7), and combines like a `"cascade"` one. An `"ignore"` cascade holds `D1(S)`, which is closed downward but need not be entity-closed: a `+` or `*` that includes it is closed downward, and can be deleted, but can split an instance.

**T10, difference.** If `A` is closed downward and `B` is closed upward, then `A \ B` is closed downward. Likewise, if `A` is closed upward and `B` is closed downward, then `A \ B` is closed upward. If `A` and `B` are both entity-closed, so is `A \ B`. If `A` is entity-closed and `B` is closed upward, every entity instance that `A \ B` holds only in part is split the same way: `A \ B` holds some of its part rows, and `B` holds its master row.

Take a row `x` of `A \ B` and a row `y` in `child(x)`. `A` is closed downward, so `y ∈ A`. If `y` were in `B`, then `x`, a parent of `y`, would be in `B` too, because `B` is closed upward; it is not, so `y ∈ A \ B`. The second statement is the same argument with `parent` and `child` exchanged. Entity instances never overlap, so an entity-closed set is a union of whole instances, and the difference of two such sets is one too. For the last statement, take a master row `m` of `A \ B`. `A` holds all its part rows. If `B` held one of them, it would hold `m` as well, because following foreign keys upward from a part row reaches its master row along its chain of required foreign keys; so `A \ B` holds `m` with all its part rows. A part row `p` of `A \ B` whose master row is not in `B` is then held with its master row, and so with its whole instance. What remains is a part row whose master row `B` holds.

The condition on `B` in the first statement cannot be dropped: a set closed downward minus a set that is only closed downward need not be closed downward. In the K schema, `D({subject 1})` minus `D({session (1, 2)})` holds subject 1 without its session (1, 2) ([K8](traversal-shapes.md#k8-diagram-difference), rows 2 and 3). And the third statement needs `B` entity-closed, not only closed upward: a set closed upward that is not entity-closed, such as `U1(S)` with a master row and not all its part rows, can split an instance, because the difference keeps the part rows `B` does not hold and loses their master row. Hence, for diagrams:

- `a.cascade() - b.trace()` holds `D(S_a) \ U(S_b)`: what depends on `S_a`, except what `S_b` depends on. It is closed downward and entity-closed, so removing it keeps P1 and P2 (T4).
- `a.cascade() - b.cascade()` and `a.cascade() - dj.Diagram(T & cond)` need not be closed downward, and are not tracked as closed downward.
- `a.cascade() - b.trace(part_integrity="ignore")` is closed downward, and can split an instance: it can hold a part row whose master row the trace holds.
- In general, a diagram tracked as closed downward or closed upward is built by `+`, `*`, and `-` from unbounded expansions only, since no other diagram is closed in either direction. Every `"cascade"` or `"enforce"` expansion holds whole instances, and so does an `"ignore"` expansion that does not warn when it is built (T7); unions, intersections, and differences of such sets hold whole instances too (T9 and the third statement). So such a diagram can split an instance only when some expansion in it, on either side of `-` and at any depth, was built with `"ignore"` and warned. That need not be a trace: a `"cascade"` trace minus a downward `"ignore"` cascade that warned is closed upward and can hold a master row without some of its part rows, and a cascade minus that difference can split the instance ([Closed downward](#closed-downward)).

These results assume that both operands are evaluated against the same database state. For the most part they are: `counts()`, `d[T]`, and `delete()` evaluate the restrictions of both operands together, `d[T]` in one query and `counts()` and `delete()` in one transaction. The exceptions are the keys read while a diagram is built: those of `dj.Top` seeds and the keys the check of `"enforce"` compares. They reflect the database when each operand was built. A change in between, such as a row inserted into such a group, can leave the rows short of closed downward when `delete()` runs, as it can for a single cascade; such a delete fails on a foreign key, and the transaction rolls back ([Concurrency](#concurrency)). The check of `"enforce"` is run again inside the delete's transaction ([Deleting a diagram](#deleting-a-diagram)).

### Schema rules at declaration

Every DataJoint schema, in every version, must obey two rules of acyclicity:

- **Foreign keys form no cycle.** No table depends on itself through foreign keys.
- **Master-part groups form no cycle.** Treat each master and its parts as one node, the graph of groups `Q` ([T8](#derived-results)). The groups must not depend on each other in a cycle: no group depends on itself.

A schema that breaks either rule is invalid. The second rule is what lets DataJoint keep each master and its parts together in every order it uses to delete, drop, or trace (T8).

The declaration of a part table is checked before any table is created. Three rules apply. The first two say how a part belongs to its master; the third keeps the graph of groups acyclic.

1. **A part references its master through required foreign keys.** A part must have a foreign key that is not nullable to its master, or to another part of the same master that meets this rule, in its primary key or among its secondary attributes, possibly under renamed attributes. Following such foreign keys from the part leads to its master: the part's [chain of required foreign keys](#parts-and-entity-instances). This is the only requirement for a part to belong to its master. A part whose references to its master, directly or through other parts, are all nullable, or that has none, is refused with `DataJointError` ([#1619](https://github.com/datajoint/datajoint-python/issues/1619); [G6](traversal-shapes.md#g6-a-part-with-no-required-foreign-key-to-its-master)).
2. **Every chain leads to one and only one entry of the master.** A part may have any number of foreign keys inside its group, to its master and to other parts of the same master, required or nullable, in its primary key or among its secondary attributes, as long as every chain of foreign keys from the part to its master leads to one and only one entry of the master. Each entry of the master is independent of the others: a part row may refer only to rows of its own entity instance, never to another row of its master table or to a part row of another instance. This is the rule against a table referencing itself, one level up: a master and its parts sit at the same level, as one node of the graph of groups, so an instance that refers to another instance of its own group is a group referencing itself.

    DataJoint checks the rule by inspecting the definitions when the part is declared, never row by row: nothing is checked at insert or at any other time. What it checks is exact. Each foreign key `e` from the part to its master, or to another part of the same master, gives the part an anchor and anchor attributes ([Parts and entity instances](#parts-and-entity-instances)). Every such foreign key must give the same anchor and the same anchor attributes: every reference inside the group reaches the same row of the same anchor through the same attributes of the part. A foreign key copies the whole primary key of the row it references, so the rows that a part row references through these foreign keys all name one anchor row, and the anchor, declared under the same rule, reaches one master row. When the definitions do not show this, the declaration is refused, even if the rows a schema would hold might never disagree.

    A part with one foreign key inside its group always passes: it follows a single chain, and may reference any other part of its master, whatever chain that part follows, including a part that holds the master's key only among its secondary attributes, such as `Session.Segment` in [G9](traversal-shapes.md#g9-part-with-its-own-primary-key), and then reaches the master through that part's row. Several foreign keys pass when they agree: `-> master` beside a reference to a part that carries the master's key in its primary key; references to two parts that both name the same segment through `segment_id`; two rows of one part that carries the master's key, under different names for the part's own key; or two branches that meet again at the same part through the same attributes. So a part has exactly one route to its master, and every foreign key inside a group connects two rows that reach the same master row.

    Rule 2 concerns foreign keys inside the group only. An attribute of the part that no such foreign key brings opens no chain, so a part may hold an attribute of its own, or one brought by a foreign key to a table outside the group, named like an attribute of the master's key: the traversal follows the attributes that each foreign key pairs, not attribute names. A part's foreign keys to other tables, including parts of other masters, are ordinary foreign keys, which rule 3 governs. A declaration that breaks rule 2 is refused with a `DataJointError` that states the principle and names the part and the two references that could reach different entries of the master, with the attributes through which each reaches it ([X3](traversal-shapes.md#x3-part-references-that-leave-the-entity-instance-refused-at-declaration)). This refuses:
    - a second, renamed foreign key to the master, which points to another row of the master table, such as `-> master.proj(other_session="session_id")` beside `-> master` ([G3](traversal-shapes.md#g3-a-second-renamed-foreign-key-to-its-own-master));
    - a renamed foreign key to a sibling part, which can point into another instance, such as `-> Run.Step.proj(prev_run="run_id", prev_step="step_id")` ([G4](traversal-shapes.md#g4-renamed-sibling-foreign-key-chained-across-three-instances));
    - two chains to the master that map its key onto different attributes, such as `-> master` and `-> master.proj(ref_session="session_id")`, both in the primary key ([G8](traversal-shapes.md#g8-two-chains-to-the-master-that-disagree)).
    - a direct reference to the master beside a reference to a part that holds the master's key among its secondary attributes, such as `-> master` and `-> master.Segment` in one part ([G9](traversal-shapes.md#g9-part-with-its-own-primary-key));
    - references to two parts whose anchors differ, such as `-> master.Label` and `-> master.Segment`, where `Label` holds `segment_id` among its secondary attributes ([G9](traversal-shapes.md#g9-part-with-its-own-primary-key)).

    The check looks only at the part being declared. A part declared before 2.4 that reaches the master by two routes, such as one with `-> master` and `-> master.Segment`, is not checked when a new part references it or a part below it: finding it would mean walking the older parts on every declaration. Such schemas are left to review: declare the older part again so that all of its references reach the same entry of the master.
3. **The graph of groups stays acyclic.** A part may reference its master, another part of the same master, or a table that does not depend on its master, with groups taken whole. A reference to any other table would make the group its own ancestor, and the declaration is refused with a `DataJointError` that names the part, the referenced table, and the cycle ([#1619](https://github.com/datajoint/datajoint-python/issues/1619); [X2](traversal-shapes.md#x2-group-cycle-refused-at-declaration)). Two masters whose parts reference each other's masters form such a cycle too. To find the ancestors of the referenced table, the check follows foreign keys upward through every schema on the server, as [X1](traversal-shapes.md#x1-unloaded-downstream-schema) does downward, not only the schemas the process has activated.

The message for rule 2 states the principle and names the two references that could reach different entries of the master, with the attributes through which each reaches it:

```
DataJointError: Part `lab`.`session__link` cannot reference its master `lab`.`session`
through `-> master.proj(other_session="session_id")`: this reference and `-> master`
could reach different entries of the master. `-> master.proj(other_session="session_id")`
reaches the master through other_session -> session_id; `-> master` reaches it through
session_id. Every chain of foreign keys from a part to its master must lead to one and
only one entry of the master. Each entry of the master is independent of the others ...
```

After the principle, the message gives the fixes. A part that references its master directly cannot also reference a part that holds the master's key among its secondary attributes: it references that part alone, which reaches the master along its chain. To relate one entry of the master to another, declare the reference in a table downstream of the master.

To relate an entity instance to another row of its master table, such as a session compared with a reference session, declare the relation in a table downstream of the master, not in a part: a table with `-> Session` and `-> Session.proj(ref_session="session_id")` in its primary key relates two sessions, each its own instance.

!!! version-changed "Fixed in 2.4"
    Earlier versions did not check the third rule ([#1619](https://github.com/datajoint/datajoint-python/issues/1619)); 2.4 refuses the declaration.

Checking part declarations is enough to keep these rules. A new table that is not a part is referenced by no table when it is declared, and a new master has no parts or descendants yet, so neither can close a cycle; `alter()` does not change foreign keys. Only a new part, which joins its master's group, can make an existing group depend on itself, or add a foreign key inside a group.

!!! version-changed "Changed in 2.4"
    The chain of required foreign keys decides which parts belong to a master's group, and the foreign keys inside a group must stay inside one entity instance ([#1619](https://github.com/datajoint/datajoint-python/issues/1619)). In 2.3, every part was grouped with its master by its table name, and every part was accepted, including one with no required foreign key to its master and one whose foreign keys reach other rows of its master table or other instances. 2.4 refuses such parts at declaration.

#### Auto-populated tables

An auto-populated table, Ingest or Compute (`dj.Imported` or `dj.Computed`), takes every attribute of its primary key from foreign keys: a primary-key attribute that does not come from a foreign key is refused at declaration with `DataJointError`, unless `dj.config.jobs.allow_new_pk_fields_in_computed_tables` is set. Existing tables with such attributes still load: the rule is checked only when a table is declared. The table must also have at least one foreign key in its primary key. A declaration without one is refused with `DataJointError`, before any table is created, also when primary-key attributes of its own are allowed ([AutoPopulate §1.3](autopopulate.md#13-primary-key-constraint)). Its key source and its jobs table take their primary key from the attributes that the foreign keys of its primary key bring, so the jobs table of every auto-populated table can be declared, and a table whose jobs table cannot be declared is refused. Its `make()` therefore always has at least one parent row named by its key, and [`self.upstream[X, key]`](#selfupstream) always has a foreign key whose attributes the key gives.

#### Schemas created before 2.4 {#invalid-schemas-created-before-24}

Schemas created before 2.4 are expected to comply with these rules; the library does not check them at run time.

One violation shows when an expansion reaches it. A part declared before 2.4 with a second, renamed foreign key to its master ([G3](traversal-shapes.md#g3-a-second-renamed-foreign-key-to-its-own-master)) has two routes to its master, so the master of its rows is not defined. Only an expansion with `"cascade"` raises for it: one that reaches such a part raises `DataJointError` naming the part and the foreign key, while it is built and before anything is deleted, because it cannot lift the part's rows to their master. An expansion with `"enforce"` or `"ignore"` follows foreign keys only, and does not raise for such a part.

### Computation

The engine computes the rows above as restrictions on tables, without reading the rows, except where noted. In the formulas below, a projection `.proj(...)` keeps only the attributes it lists, renamed as shown, so no other attribute of the source takes part in the match. `R(T)` is the restriction a node `T` holds.

#### The table-level node set

The nodes of an expanded diagram are the tables that can hold rows of the expansion, whether or not they do for this seed:

- `down`: the seed's node in the [graph of groups](#derived-results) `Q` (its group, or the seed's table if it belongs to none) and that node's descendants in `Q`, each group taken whole: its master and all its parts. So they include the master of every part reached through a foreign key, and that master's descendants, such as `Review` in [G1](traversal-shapes.md#g1-part-to-master-lift) and `Report` in [G7](traversal-shapes.md#g7-part-of-part-with-renamed-attributes);
- `up`: the seed's node in `Q` and its ancestors in `Q`, each group taken whole, so they include the parts of every ancestor master and the ancestors of those parts;
- `D1` and `U1` (`expand()`, `Table.cascade()`, or `Table.trace()`, with `"enforce"` or `"ignore"`): the seed's table and its descendants, or its ancestors, in the table-level foreign-key graph, with each group among them taken whole. Unlike the `down` and `up` sets, they take no group step to continue from the tables a group adds: a table added only to complete a group is a node, but the tables beyond it are not, such as the descendants of a master that a downward expansion reached only through a part, or the ancestors of a sibling part that an upward one did not reach;
- with `max_steps=n`, the same sets cut off at `n` steps: the tables reached from the seed's tables by a path of at most `n` foreign keys in the table-level graph, followed as the bounded closures follow them. The foreign keys inside a group cost no step: those from a part to its master or to another part of the same master ([Bounded expansions](#bounded-expansions-max_steps)). With `"cascade"`, each reached group is added whole; with `"enforce"` and `"ignore"`, those foreign keys are followed in the direction of travel only, from a master to its parts going down and from a part to its master going up, and each reached group is then taken whole as a set of tables.

Every node set takes whole groups ([Parts come with their master](#whole-groups)); a table added only to complete a group holds the rows the expansion reaches in it, possibly none. For a [diagram seed](#diagram-seeds), the node set is the seed's own nodes together with the node sets of those of its nodes whose restriction is not `False`. A table the seed holds only to complete a group, with no rows, adds no node set of its own: `dj.Diagram(Session.Trial & key)` as a seed gives the node set of `Session.Trial & key`, not that of `Session`, so the constructor's diagram and the restricted table give the same expansion, nodes included. So the nodes of `dj.Diagram.expand(dj.Diagram.expand(seed, "down"), "up")` are the `up` node sets of the `down` expansion's nodes that can hold rows. A node may hold zero rows.

#### Restrictions are conditions

Every node's restriction `R(T)` is a condition on the rows of `T`: the node holds the rows of `T` for which it is true. There is no separate case for a table with no restriction: such a table is `T & True`. A table that no edge of the expansion reaches holds no rows: its restriction is `False`.

Each time the expansion reaches a node, it builds a **term** for it, from the restriction of the node it comes from, by the edge it follows. The terms of one node are combined with OR. The engine then simplifies the restriction by Boolean algebra alone:

- `q OR True` is `True`, and `q OR False` is `q`;
- `q AND True` is `q`, and `q AND False` is `False`;
- `(True) IS NOT TRUE` is `False`, and `(False) IS NOT TRUE` is `True`.

A node whose restriction simplifies to `True` **holds all rows**: it is compiled with no condition, and its DELETE is `DELETE FROM T`, with no `WHERE`. A node whose restriction simplifies to `False` holds no rows. The simplification reads the terms, never the rows: a condition that happens to select every row, such as the string `"1=1"`, is not `True`, and stays a condition. [Restrictions that simplify to True](#nodes-that-hold-all-rows) works through what follows.

**What a condition reads.** Whether a term can be passed unchanged from one table to another depends on the attributes of the row it reads. For a structured condition, they are known exactly from the headings:

- a dict reads the attributes of the table that it names. Names that are not attributes of the table are ignored, as in any restriction ([Query Algebra §2.4](query-algebra.md#24-dictionary-conditions)), so a dict that names none of them reads nothing and is `True` ([K6](traversal-shapes.md#k6-unrestricted-seed)). For an unhidden seed, `T.unhide(...) & cond`, the table's attributes are those of the seed's heading, including the attributes it unhides ([Hidden Attributes](https://docs.datajoint.com/reference/specs/hidden-attributes/)). An unhidden attribute other than `_singleton` lies outside the primary key, so a seed condition on it is never passed down unchanged and is crossed as a subquery. A list of dicts reads the attributes that any of them reads;
- an `AndList` reads the attributes that any of its members reads, and `dj.Not(c)` those that `c` reads;
- a condition that reads nothing is `True` or `False` by the [restriction rules](query-algebra.md#22-condition-types): the Boolean `True` and an empty `AndList` are `True`; the Boolean `False` and an empty list, an OR of no conditions, are `False`, and select no rows ([K5](traversal-shapes.md#k5-empty-seeds)); `dj.Not` of one is the other;
- a restriction by a query expression, `T & Q` or `T - Q`, reads the attributes that `T` shares with `Q`: the attributes it matches on;
- the keys that replace a `dj.Top` seed read the table's primary key;
- each term that an edge builds reads the attributes given for it below.

A combination of conditions reads what any of its parts reads. A string condition is not parsed for the attributes it reads, so what it reads is unknown, and so is what any combination that contains one reads ([#1697](https://github.com/datajoint/datajoint-python/issues/1697)).

**The terms.** In the table below, `r` is the restriction of the node the edge comes from. For a foreign key `e` from a child `C` to a parent `P`, `e_C` stands for the attributes of `e` in `C`, and `key(P)` for the primary-key attributes of `P` that `attr_map_e` pairs with them, in the same order. For a part `Pi` of a master `M`, `a1, a2, …` are the attributes of `Pi` that carry `M`'s key ([Parts and entity instances](#parts-and-entity-instances)).

| Edge | Term it adds to the node it reaches | When `r` is `True` |
|---|---|---|
| A seed `T & c`, or a node of a [seed diagram](#diagram-seeds) | `c` | `True`: a table as the seed, or a node of `dj.Diagram(Table)` |
| Down, across a required foreign key `e`, when `r` reads only attributes of `P`'s primary key | `r`, passed unchanged, each attribute renamed to its name in `C` through `attr_map_e` | `True` |
| Down, across a required foreign key `e`, when `r` reads another attribute of `P`, or what it reads is unknown | `e_C IN (SELECT key(P) FROM P WHERE r)` | Does not arise: `True` reads nothing, and is passed |
| Down, across a nullable foreign key `e` | `e_C IN (SELECT key(P) FROM P WHERE r)` | `e_C IN (SELECT key(P) FROM P)`: the rows of `C` whose attributes of `e` are all set |
| Up, across a foreign key `e`, from `C` to `P` | `key(P) IN (SELECT e_C FROM C WHERE r)`, or the shorter form under [Up](#up-from-a-child-to-a-parent) | `key(P) IN (SELECT e_C FROM C)`: the rows of `P` that some row of `C` references |
| Lift, from a part `Pi` to its master `M` (`"cascade"`) | `key(M) IN (SELECT a1, a2, … FROM Pi WHERE r)` | `key(M) IN (SELECT a1, a2, … FROM Pi)`: the master rows with a row in `Pi` |
| Re-expansion, from a master `M` to each part `Pi` (`"cascade"`) | `r` passed unchanged onto `a1, a2, …`, when `r` reads only attributes of `M`'s primary key; otherwise `(a1, a2, …) IN (SELECT key(M) FROM M WHERE r)` | `True` |
| Several edges reaching one node | `t1 OR t2 OR …`, for their terms `t1, t2, …` | `True` when any term is `True` |
| `d1 + d2`, node by node | `r1 OR r2` | `True` when either is `True` |
| `d1 * d2`, node by node | `r1 AND r2` | The other operand's restriction when one is `True`; `False` when either is `False` |
| `d1 - d2`, node by node | `r1 AND (r2) IS NOT TRUE` | `False` when `r2` is `True`; `(r2) IS NOT TRUE` when `r1` is `True`; `r1` when `d2` has no node for the table (`r2` is `False`) |

The term passed down across `e` reads the attributes of `e_C` that `r` reads in `P`, renamed; a subquery down across `e` reads `e_C`; an upward term and a lift read the primary key of the node they reach; and a re-expansion reads `a1, a2, …`.

The edges are the same in every construction: an unbounded expansion, a [bounded](#bounded-expansions-max_steps) one, which builds its terms step by step ([The plan](#the-plan)), and a diagram combined by an operator. With `"cascade"`, a downward expansion uses the downward edges, the lift, and the re-expansion; an upward expansion uses the upward edges, the lift, and the re-expansion. With `"enforce"` and `"ignore"`, there is no lift and no re-expansion: only foreign keys are followed, in the direction of travel. The foreign keys inside a group are crossed like any others, each by R1, from the table it references or to it. Across a part's foreign key to the master itself, the downward term passes the master's restriction when it reads only the master's primary key, as the re-expansion does, and the upward term is the same as the lift; across a foreign key from a part to another part, as in [G2](traversal-shapes.md#g2-part-of-part-with-two-chains), the terms are built to and from that other part.

#### R1, the edge rule

R1 crosses one foreign key, down from a parent to a child or up from a child to a parent. The two directions are built differently: going down, a restriction that reads only the parent's primary key is passed; going up, nothing is passed.

##### Down: from a parent to a child

Each time a downward expansion reaches a new node, it builds the node's restriction from those of its parents. If a parent that it references through a required foreign key holds all rows, the node holds all rows. If its parents are restricted, their restrictions are adapted to the node, passed unchanged, renamed, or wrapped in a subquery, and combined with OR. With `"cascade"`, a part is the one exception to how its own terms are used: they go into the lift to its master, and the part's restriction is the re-expansion of its master's ([R2](#r2-the-master-lift), [One pass](#one-pass-over-the-graph-of-groups)), so a part holds all rows only when its master does.

Crossing a foreign key `e` down, from a parent `P` with restriction `r` to a child `C`, selects the rows of `C` that reference, through `e`, a row of `P` for which `r` is true. The term takes one of two forms.

**Passed.** When `e` is required and `r` reads only attributes of `P`'s primary key, `r` is passed to `C` unchanged, with each attribute renamed to its name in `C` through `attr_map_e`. Through `e`, `C` inherits `P`'s entire primary key, renamed as `e` renames it, so each row of `C` holds the key of the row of `P` that it references, and, because `e` is required, it references one. `r` is therefore true on a row of `C` exactly when it is true on the parent row that row references. This holds whether `e` is renamed or not, and whether it lies in `C`'s primary key or among its secondary attributes ([S2](traversal-shapes.md#s2-secondary-foreign-key), [S4](traversal-shapes.md#s4-renamed-foreign-key)). Attributes are paired through `attr_map_e`, never by name: a dict is passed with the names it applied in `P`, renamed, and a name that `P` lacks but `C` has is not applied in `C`; a restriction by a query expression keeps the attributes it matched in `P`, renamed, and does not match on other attributes that `C` shares with the query. In the [plan](#the-plan), the passed term is the parent's restriction referred to by its handle under the renaming, not a copy of its SQL.

**Subquery.** Otherwise the term is

```
e_C IN (SELECT key(P) FROM P WHERE r)
```

the rows of `C` whose attributes of `e` hold the key of a row of `P` for which `r` is true. The term takes this form in three cases:

- **`r` reads an attribute outside `P`'s primary key,** which `C` does not inherit through `e`.
- **What `r` reads is unknown,** because it is, or contains, a string condition. The engine does not parse a string for the attributes it reads ([#1697](https://github.com/datajoint/datajoint-python/issues/1697)), so a string condition is never passed.
- **`e` is nullable,** whatever `r` reads. A row of `C` with a NULL in any attribute of `e` references nothing through `e` ([Nullable references](#nullable-references)), and `IN` never matches a value with a NULL in it, so the subquery never selects such a row, which a passed condition, such as `True`, could select. From a parent that holds all rows, the term is `e_C IN (SELECT key(P) FROM P)`, which, by P1, selects the rows of `C` whose attributes of `e` are all set ([S3](traversal-shapes.md#s3-nullable-foreign-key-sharing-a-primary-key-column)).

**Several parents.** When several edges reach a child, from different parents, through [parallel foreign keys](#foreign-key-references) from one parent, or from a seed as well, its restriction is the OR of their terms: a row is reached when any of its references leads to a reached row. A required foreign key from a parent that holds all rows contributes `True`, which absorbs the other terms; with `"cascade"`, for a part, that `True` is absorbed in the lift instead, as above.

**Depth.** A passed term adds no subquery; a subquery adds one level. The term built across `e` reads only attributes of `e` in `C`, so the next step down, from `C` to its child through a required foreign key, passes `C`'s restriction when those attributes lie in `C`'s primary key: a term that is itself a subquery passes unchanged, like any other. A restriction that is the OR of several terms passes to the next child only when every term passes; otherwise it is wrapped as a whole. So in a downward expansion, the subqueries nest one level deeper only:

- at a condition, such as a seed, that reads attributes outside its table's primary key, or whose attributes are unknown;
- at the step after a foreign key not all of whose attributes lie in the child's primary key: the term reads secondary attributes of the child, which its own children do not inherit;
- at a nullable foreign key, and at the step after it;
- at a lift from a part to its master, with `"cascade"` ([R2](#r2-the-master-lift)), the only upward step in a downward expansion. The lift reads only the master's primary key, so the master's children take it unchanged.

Depth does not grow with the length of a path. A seed condition on the primary key reaches every descendant along foreign keys in primary keys unchanged, and a subquery made at one step reaches every descendant below it along such foreign keys with no further nesting.

!!! version-changed "Changed in 2.4"
    A condition is passed from a parent to a child whenever the foreign key is required and the condition reads only attributes of the parent's primary key, across a renamed foreign key too, renamed, and across a secondary one. Through 2.3.7, a restriction was copied unchanged only across an unrenamed foreign key in the child's primary key, when every attribute it named was an attribute of the foreign key, and crossed by restriction otherwise. A string condition is never passed, as in 2.3.7, which stopped copying a restriction whose attributes were found by parsing a string ([#1757](https://github.com/datajoint/datajoint-python/issues/1757)).

    Kept from 2.3.5 and 2.3.7: through 2.3.4, the engine copied the compiled SQL predicate of any condition whose attributes were among the foreign key's, which deleted rows outside the cascade ([#1590](https://github.com/datajoint/datajoint-python/issues/1590), [#1591](https://github.com/datajoint/datajoint-python/issues/1591)). 2.3.5 limited copying, and 2.3.7 replaced seeds restricted by a subquery or by `dj.Top` with the keys they select ([#1610](https://github.com/datajoint/datajoint-python/issues/1610), [#1784](https://github.com/datajoint/datajoint-python/issues/1784)).

##### Up: from a child to a parent

An upward expansion collects every row that affects a selected row: the rows it references, and theirs. Crossing a foreign key `e` up, from a child `C` with restriction `r` to its parent `P`, selects the rows of `P` that some row of `C` for which `r` is true references through `e`:

```
key(P) IN (SELECT e_C FROM C WHERE r)
```

A row of `C` with a NULL in an attribute of `e` references nothing through `e`, and `IN` never matches it, so a nullable foreign key needs nothing more. When several selected nodes reference `P`, or one node references it through parallel foreign keys, `P`'s restriction is the OR of their terms. A restriction `t1 OR t2` on `C` can be crossed whole, `key(P) IN (SELECT e_C FROM C WHERE t1 OR t2)`, or term by term: the parents referenced by the rows that meet `t1 OR t2` are those referenced by the rows that meet `t1`, together with those referenced by the rows that meet `t2`. Only a term that skips `C`, below, needs to be crossed on its own; the terms that read from `C` are crossed together, as one subquery over their OR, so the number of terms does not grow with the number of paths. Identical terms are kept once.

**Nothing is passed upward, and no upward term is `True`.** A condition on `C` describes rows of `C`. Passed to `P`, even when it reads only attributes of `e`, it would select rows of `P` that no selected row of `C` references. With the K schema, `Session & {"subject_id": 4}` selects no session, so its upward closure is empty, while `Subject & {"subject_id": 4}`, the same dict renamed onto `Subject`, selects subject 4 ([K5](traversal-shapes.md#k5-empty-seeds)). For the same reason, `r = True` on `C` gives `key(P) IN (SELECT e_C FROM C)`, the rows of `P` that some row of `C` references, and not `True`: `dj.Diagram.expand(Session, "up")` restricts `Subject` to subjects 1, 2, and 3, without subject 4, which has no sessions ([K6](traversal-shapes.md#k6-unrestricted-seed)).

**Keeping the depth small.** Some terms on a node `X` have the form `key(X) IN (SELECT c FROM Y WHERE s)`, in which every value of `c` with all its attributes set is the key of an existing row of `X`. Such a term **names rows of `X`**. Every upward term and every lift names rows of the node it reaches, because by P1 the foreign-key values of a row name an existing row; a lift does so also when a downward expansion built it, and that expansion is the [diagram seed](#diagram-seeds) of an upward one. So do the keys the engine reads from `X` itself: the keys that replace a `dj.Top` seed, and keys [materialized](#materialization-at-delete-time) for a delete. A key that comes from the seed, such as a dict or the result of `.keys()`, does not: the engine cannot tell it from a key written by hand, which may name no row ([K5](traversal-shapes.md#k5-empty-seeds)).

From a term that names rows of `X`, a step up across a foreign key `f` of `X` every attribute of which lies in `X`'s primary key skips `X`. The term on `X`'s parent `Q` reads the key of `Q` straight from `Y`:

```
key(Q) IN (SELECT c_f FROM Y WHERE s)
```

where `c_f` are the attributes of `c` paired with the attributes of `f` in `X`. This is exact: each selected row of `Y` leads to the row `x` of `X` whose key is its value of `c`, which exists, and the row of `Q` that `x` references has, as its key, `x`'s values on the attributes of `f`, which are among the attributes of `x`'s key, and so among the values of `c`. When the term on `X` was built across a nullable foreign key, the subquery also requires every attribute of `c` to be set: a row of `Y` with some of them NULL references no row of `X`, though the attributes in `c_f` alone may be set ([S3](traversal-shapes.md#s3-nullable-foreign-key-sharing-a-primary-key-column)). That requirement becomes part of `s`, so every later skip from the term on `Q` keeps it. Along a path of foreign keys in primary keys, each table holds its ancestors' keys in its own primary key, so each ancestor's term reads the ancestor's key, renamed, straight from the lowest restricted node, and skips every table in between.

Every other step reads from `X`, one level deeper: `key(Q) IN (SELECT f_X FROM X WHERE t)`, for the OR `t` of the terms of `X`'s restriction that do not skip `X`. That is the case for a step across a foreign key not every attribute of which lies in `X`'s primary key, whose secondary attributes no term on `X` carries, and for the first step up from a term that does not name rows of `X`: a seed condition, a term of a seed diagram that a downward expansion passed or built as a subquery, or the re-expansion of a master onto its parts, which reads the master's key in the part and not the part's own key.

| Step up, from a node `X` to its parent `Q` across `f` | Term on `Q` | When `X`'s restriction is `True` |
|---|---|---|
| From terms of `X` that do not name rows of `X`: a seed condition, a term of a seed diagram that a downward expansion passed or built as a subquery, a re-expanded part | `key(Q) IN (SELECT f_X FROM X WHERE t)`, for the OR `t` of those terms | `key(Q) IN (SELECT f_X FROM X)` |
| From a term `key(X) IN (SELECT c FROM Y WHERE s)` that names rows of `X`, when every attribute of `f` lies in `X`'s primary key | `key(Q) IN (SELECT c_f FROM Y WHERE s)`: `X` is skipped; when the term on `X` was built across a nullable foreign key, `s` also requires every attribute of `c` to be set, and keeps that requirement for later skips | Does not arise |
| From any terms of `X`, when not every attribute of `f` lies in `X`'s primary key, nullable or not | `key(Q) IN (SELECT f_X FROM X WHERE t)`, for the OR `t` of `X`'s terms | `key(Q) IN (SELECT f_X FROM X)` |
| Lift, from a part `Pi` to its master `M` (`"cascade"`) | As a step across the chain: from a term that names rows of `Pi`, it skips `Pi` when `a1, a2, …` lie in `Pi`'s primary key; otherwise it reads from `Pi`, `key(M) IN (SELECT a1, a2, … FROM Pi WHERE t)` | `key(M) IN (SELECT a1, a2, … FROM Pi)` |
| Re-expansion, from `M` to each part `Pi` (`"cascade"`) | `R(M)` passed onto `a1, a2, …` when it reads only `M`'s primary key, as every upward term on `M` does; otherwise `(a1, a2, …) IN (SELECT key(M) FROM M WHERE R(M))` | `True` |
| Several selected nodes referencing `Q` | The OR of their terms | Not `True`: only another term of `Q`, such as a seed that holds all rows, can make `Q`'s restriction `True` |

So in an upward expansion, the subqueries nest one level deeper only at the first step up from each term that does not name rows, and at each step across a foreign key not every attribute of which lies in the primary key of the table it starts from, never along a path of foreign keys in primary keys.

**Entity instances.** With `"cascade"`, a part `Pi` reached upward lifts to its master, `key(M) IN (SELECT a1, a2, … FROM Pi WHERE r)` ([R2](#r2-the-master-lift)), and every part of `M` then takes `M`'s restriction by re-expansion. That restriction reads only `M`'s primary key, unless `M` holds a seed condition on other attributes, so it passes unchanged onto `a1, a2, …`, with no further nesting. With `"enforce"` and `"ignore"`, there is no lift and no re-expansion: only foreign keys are followed, and `"enforce"` compares the rows afterward ([`part_integrity` in each direction](#part_integrity-in-each-direction)).

**Diagram seeds.** An upward expansion of a [diagram seed](#diagram-seeds) starts from the seed diagram's nodes, with their restrictions as its seed terms `r`. So the outer call of `dj.Diagram.expand(dj.Diagram.expand(S, "down"), "up")` starts from the nodes of the inner one, with their downward restrictions.

**Reading, not deleting.** An upward expansion is never deleted itself: it is not closed downward. Its restrictions are read by `counts()`, iteration, `d[T]`, and an export, which materialize nothing. They are materialized only for a delete of a difference `d1 - d2` in which the upward expansion is `d2`, by the rule under [Materialization at delete time](#materialization-at-delete-time).

##### Worked examples: K, S7, and G1

In the K schema ([Seed shapes](traversal-shapes.md#seed-shapes)), `Session` and `Trial` reference their parents through foreign keys in their primary keys, and `Flag` references `Subject` through a nullable secondary foreign key. The depth is the number of nested subqueries in each term.

`dj.Diagram.expand(Subject & {"species": "mouse"}, "down")`:

| Node | Restriction | Depth | Why |
|---|---|---|---|
| `Subject` | `species = 'mouse'` | 0 | The seed |
| `Session` | `subject_id IN (SELECT subject_id FROM Subject WHERE species = 'mouse')` | 1 | `species` is not in `Subject`'s primary key |
| `Trial` | The same term, on `Trial`'s `subject_id` | 1 | `Session`'s term reads `subject_id`, which is in `Session`'s primary key, so it passes |
| `Flag` | `subject_id IN (SELECT subject_id FROM Subject WHERE species = 'mouse')` | 1 | A nullable foreign key |

It holds subjects 1 and 3, sessions (1, 1), (1, 2), and (3, 1), their trials, and flags 1 and 2. With the seed `Subject & {"subject_id": 1}` instead, `Session` and `Trial` both take `subject_id = 1`, passed, with depth 0, and `Flag` takes `subject_id IN (SELECT subject_id FROM Subject WHERE subject_id = 1)`. With the seed `Subject`, `Subject`, `Session`, and `Trial` hold all rows, and `Flag` is `subject_id IN (SELECT subject_id FROM Subject)`, flags 1 and 2.

`dj.Diagram.expand(Trial & {"subject_id": 1, "session_id": 2, "trial_id": 1}, "up")`:

| Node | Restriction | Depth | Why |
|---|---|---|---|
| `Trial` | the seed dict | 0 | The seed |
| `Session` | `(subject_id, session_id) IN (SELECT subject_id, session_id FROM Trial WHERE <seed>)` | 1 | The first step up from the seed |
| `Subject` | `subject_id IN (SELECT subject_id FROM Trial WHERE <seed>)` | 1 | `Session`'s term names rows of `Session`, and its foreign key to `Subject` lies in its primary key, so `Session` is skipped |

A secondary foreign key adds a level going up. In [S7](traversal-shapes.md#s7-diamond-reached-through-a-secondary-foreign-key), from the seed `Session & {"lab_id": 2, "session_id": 1}`, `Rig` takes `rig_id IN (SELECT rig_id FROM Session WHERE <seed>)` and `Lab` the OR of `lab_id IN (SELECT lab_id FROM Session WHERE <seed>)`, depth 1, and `lab_id IN (SELECT lab_id FROM Rig WHERE rig_id IN (SELECT rig_id FROM Session WHERE <seed>))`, depth 2, because `Rig`'s `lab_id` is a secondary attribute. Going down from `Lab & {"lab_id": 1}`, `Rig` takes `lab_id = 1`, passed, and `Session` the OR of `lab_id = 1`, passed from `Lab`, and `rig_id IN (SELECT rig_id FROM Rig WHERE lab_id = 1)`, because `Rig`'s term reads a secondary attribute of `Rig`; the second term reaches session (2, 1).

A lift adds one level, which the master's descendants inherit unchanged. In [G1](traversal-shapes.md#g1-part-to-master-lift), from `Session.Trial & {"trial_id": 2}` down, `Session` takes the lift `session_id IN (SELECT session_id FROM Session.Trial WHERE trial_id = 2)`, depth 1; `Session.Trial` takes it by re-expansion, and `Review` across its foreign key in the primary key, both passed, at depth 1.

#### R2, the master lift

For a master `M` and a part `Pi` whose anchor attributes `a1, a2, …` carry `M`'s key attributes `m1, m2, …` ([Parts and entity instances](#parts-and-entity-instances)):

- **lift:** `(m1, m2, …) IN (SELECT a1, a2, … FROM Pi WHERE r)`, for the restriction `r` that reaches `Pi`, which is `M & R(Pi).proj(m1="a1", m2="a2", …)`: the masters of the restricted part rows. For a part that references its master as `-> master`, the attributes are the master's own key attributes, in the part's primary key or not.
- **re-expand:** `R(M)` passed onto `a1, a2, …` when it reads only attributes of `M`'s primary key, and otherwise `(a1, a2, …) IN (SELECT m1, m2, … FROM M WHERE R(M))`, which is `Pi & R(M).proj(a1="m1", a2="m2", …)`: every part row of the restricted masters. Each part row holds, in `a1, a2, …`, the key of the master row it reaches through its chain of required foreign keys, which exists, so the passed form is exact, whether those attributes lie in the part's primary key or not.

A part whose anchor is the master holds the attributes that carry its master's key, so its lift is one step, with no walk along the foreign keys between parts ([G2](traversal-shapes.md#g2-part-of-part-with-two-chains), [G7](traversal-shapes.md#g7-part-of-part-with-renamed-attributes)). A part whose anchor is another part `Q`, because `Q` holds the master's key only among its secondary attributes, is lifted to `Q` first, by the same two forms with `Q`'s primary key in place of `M`'s, and then from `Q` to its own anchor, one step per anchor, until the master; its re-expansion follows the same anchors down ([G9](traversal-shapes.md#g9-part-with-its-own-primary-key)). The lift follows the part's route only, so it leads to exactly one master row; a foreign key off the route ([Parts and entity instances](#parts-and-entity-instances)) is not used to lift. The lift is existential: a master joins only if at least one of its part rows did ([G1](traversal-shapes.md#g1-part-to-master-lift)). It is an upward term, so it is never `True`, also when `r` is.

#### One pass over the graph of groups

Because `Q` is acyclic (T8), the engine visits each node of `Q` once: in topological order for `down`, and in reverse order for `up`.

- A **plain table** `T` gets `R(T)` = its seed term OR the R1 term from each neighbor on the incoming side (its parents for `down`, its children for `up`), simplified ([Restrictions are conditions](#restrictions-are-conditions)). A term that is `True` absorbs the others.
- A **group** with master `M` gets `R(M)` = the seed term on `M` OR the R1 terms into `M` OR the lift of each part's terms, which are the seed term on the part OR the R1 terms into the part. Then each part `Pi` gets the re-expansion of `R(M)`, and only that: the terms that reach a part go into the lift. No row is lost: each part row that one of the part's own terms selects has its master in the lift, so the re-expansion selects it. So a part holds all rows exactly when its master does ([Restrictions that simplify to True](#nodes-that-hold-all-rows)).

`up` is the same pass with every edge reversed. Each group is exact in one step: every foreign key inside it connects rows of one entity instance ([Schema rules](#schema-rules-at-declaration)), so steps inside the group never leave the entity instances already in `R(M)`. The pass as a whole is exact because every neighbor on the incoming side is final before it is used.

For a [diagram seed](#diagram-seeds), the pass is seeded, table by table, with the seed diagram's restrictions, so `dj.Diagram.expand(dj.Diagram.expand(S, "down"), "up")` is the `up` pass seeded with the `down` pass's restrictions (T2).

With `"enforce"` or `"ignore"`, there is no group step: the pass visits the table-level foreign-key graph, which is acyclic, once in topological order (reverse order for `up`), and there is no entity-instance step: the terms of every table, master or part, are built by R1 alone. A table of a reached group that the pass does not reach is a node with no terms, which holds no rows ([node set](#the-table-level-node-set)). The comparison of `"enforce"` and `"ignore"` then reads the rows the pass produced, to raise or to warn ([`part_integrity` in each direction](#part_integrity-in-each-direction)).

**The `"enforce"` plan at delete time.** For a delete, once the check of a downward `"enforce"` expansion has passed, its plan is rewritten for each group with a part table the check compares: every part table of the group that the expansion reaches, compared or reached only through free foreign keys, is deleted as `Reexpand(R(M))` of its master `M`, from the master keys [materialized](#materialization-at-delete-time) for the check, instead of by the R1 terms that reached it. When foreign keys alone do not reach the master table, so that its node holds no rows, the check has passed only because the expansion holds no rows of the compared parts, and so none of the parts reached from them through free foreign keys; the DELETEs of the group's parts are dropped. By T7 the rewritten plan selects the same rows as the pass: going down, the expansion holds every part row of each master row it holds, through the free foreign keys from the master, and, the check having passed, each part row it holds has its master row among those it holds. It differs only when rows change during the delete, which is what the rewrite is for ([Concurrency](#concurrency)). A part reached only through free foreign keys is rewritten too, because its R1 terms can simplify to `True` while its master is restricted: with `dj.Diagram(Session.Trial) + (Session & cond)`, a part of `Session` that references `Session.Trial` takes `True` from it, and compiled with no restriction it would also delete a row that another session inserts, during the delete, into a new instance that the delete keeps. With `"ignore"`, nothing is rewritten.

#### Seeds

- A seed is one of two kinds: a restricted table, or another diagram, whose nodes each hold rows ([Diagram seeds](#diagram-seeds), [K7](traversal-shapes.md#k7-diagram-seeds)). A table on its own is a restricted table: `T` is `T & True`. A restricted table is a table with one or more restrictions, `T & cond`, `T - cond`, or a chain of them, such as `(T & cond_a) - cond_b`. Write the parentheses: Python's `-` binds more tightly than `&`, so `T & cond_a - cond_b` is `T & (cond_a - cond_b)`. The restriction may use other tables, for example a subquery on a descendant ([K1](traversal-shapes.md#k1-seed-restricted-by-a-descendant)) or on the seed's own table ([K2](traversal-shapes.md#k2-self-referencing-seed)). An unhidden table, `T.unhide(...)`, or an unhidden restricted table, `T.unhide(...) & cond`, counts as a restricted table of `T` ([Hidden Attributes](https://docs.datajoint.com/reference/specs/hidden-attributes/)).
- A seed other than a diagram is an instance of the table's class, and the only such instances are a table, a restriction of one, and an unhidden copy, with its restrictions. A projection is never a seed: from 2.4 `proj()` returns a plain query expression, never an instance of the table's class ([Query Algebra §3.8](query-algebra.md#38-what-a-projection-returns)), so it has no `cascade()` or `trace()`, and `dj.Diagram.expand()` and the [constructor](#constructor) refuse it.
- Any other query expression is refused as a seed with `DataJointError`: a projection, with or without renamed attributes, a join, an aggregation, a union, or a `dj.U` expression. Each can appear inside the restriction, as in `Session & (dj.U("subject_id") & ...)`. The message points to restricting the table itself: `Session & cond` instead of `Session.proj(...) & cond`, and `Session & (Subject & cond)` instead of `(Session * Subject) & cond` ([K3](traversal-shapes.md#k3-seed-kinds-give-the-same-rows)).
- A `dj.Top` seed is first replaced by the primary keys it selects ([K4](traversal-shapes.md#k4-djtop-seed)).
- A dict that names none of the attributes of the seed's heading means all rows, as in any restriction ([Query Algebra §2.4](query-algebra.md#24-dictionary-conditions)). As a seed, and in the constructor `dj.Diagram(T & ...)`, which builds the same node, it raises no warning: restricting by a key that holds attributes of other tables is common and intended ([K6](traversal-shapes.md#k6-unrestricted-seed)).
- The seed's rows are the rows the database selects for the seed expression: the engine builds the seed's node from the seed expression's own SQL, not by applying its conditions again to another copy of the table, and it does not rewrite the seed's conditions. A complement such as `Session - Flag` selects what its compiled form selects ([K3](traversal-shapes.md#k3-seed-kinds-give-the-same-rows)).
- Literal keys and live conditions give the same rows ([K3](traversal-shapes.md#k3-seed-kinds-give-the-same-rows)).

!!! version-changed "Changed in 2.4"
    A projection is refused as a seed. Through 2.3.7, a projection of one table that needed no subquery was an instance of the table's class, and `Diagram.cascade()` and `Diagram.trace()` accepted it, with or without renamed attributes, and used the rows of that table it selected. Restrict the table instead: `Session & cond` selects the same rows as `Session.proj() & cond`.

#### The plan

The engine first builds a **plan**: an intermediate form, not SQL. Its nodes are `Seed` (for a [diagram seed](#diagram-seeds), the seed diagram's own plan, whose restrictions are referred to by their handles and not copied), `Cross(foreign key, direction)` for R1, which records whether its term is passed or a subquery, and, going up, which node it skips, `Lift(part)` and `Reexpand(part)` for R2, `Union`, and `Intersect`. `Union` and `Intersect` also combine, node by node, the restrictions of two diagrams under `+` and `*`, and `Difference` combines them under `-`: the left operand's restriction AND `(r) IS NOT TRUE`, for the right operand's restriction `r` ([Difference](#difference)). Each table's restriction is defined once, and other nodes refer to it by a handle, a passed term under its foreign key's renaming; the plan holds no second copy of it. The SQL of a statement writes out each restriction where it is used ([Materialization at delete time](#materialization-at-delete-time)). The plan holds the terms of each node with the Boolean simplifications applied, so a node whose restriction is `True` is known from the plan. The plan compiles to SQL for the database, and it can also be evaluated against rows held in memory, which is how the test suite compares it with the definitions above.

**Bounded expansions** need one more node, `Steps(k)`: the handle of a table's restriction after `k` steps. The one pass over the graph of groups does not apply, because a table can be reached along paths of different lengths, and a row is included when its shortest path from the seed is within the bound. The plan is unrolled instead, for `k` from 1 to `n`: the restriction of `T` after `k` steps is the `Union` of its restriction after `k − 1` steps and the `Cross` of each foreign key that costs a step from its neighbors' restrictions after `k − 1` steps, each term built by R1 as in an unbounded expansion, passed or as a subquery. The foreign keys that cost no step are then followed within the same `k`: under `"cascade"`, by the group step (`Lift`, then `Reexpand`) applied to the new terms, in which a part's own terms after `k` steps, its seed term and its `Cross` terms, feed the lift, and the part's restriction after `k` steps is the `Reexpand` of its master's, as in the one pass; under `"enforce"` and `"ignore"`, by `Cross` along the free foreign keys, those that connect members of one entity instance, in the direction of travel, repeated within each group in its topological order until no new term appears, as `in↓` and `in↑` follow them as often as they lead; one pass suffices, because the foreign keys inside a group form no cycle. After 0 steps it is the seed, with the same free steps applied.

#### Restrictions that simplify to True {#nodes-that-hold-all-rows}

A node **holds all rows** exactly when its restriction simplifies to `True` ([Restrictions are conditions](#restrictions-are-conditions)). The engine decides it from the plan and the foreign keys, by Boolean algebra on the terms, never by reading rows, and compiles such a node with no restriction: no condition, no subquery, nothing to [materialize](#materialization-at-delete-time), and its DELETE is `DELETE FROM T` with no `WHERE`. This is how the engine compiles the rows, not a different set of rows: evaluated, the diagram holds the same rows either way. A node whose restriction does not simplify to `True` keeps it, also when it happens to select every row. During a delete, a node compiled with no restriction also deletes rows that other sessions insert, as a live restriction over nodes that hold all rows would select them too.

**Where `True` comes from.** By the [table of terms](#restrictions-are-conditions), only these give `True`:

- a seed that is a table, which is `T & True`: every node of `dj.Diagram(schema)` and `dj.Diagram(Table)`, and a table as a seed, which counts as `dj.Diagram(Table)`. The node of `dj.Diagram(Table & cond)` has the restriction `cond`, which is `True` only when `cond` is, such as a dict that names none of the table's attributes;
- a step down across a required foreign key from a node that holds all rows: the passed term is `True`;
- the re-expansion of a master that holds all rows onto its parts;
- `d1 + d2` when either operand's node holds all rows, and `d1 * d2` when both do;
- `d1 - d2` when `d1`'s node holds all rows and `d2` has no node for the table.

No other edge gives `True`, whatever `r` is: not a nullable foreign key, an upward step, a lift, or a string condition. A restriction combined with OR is `True` as soon as one of its terms is.

**What follows.** Each case below follows from the construction; none is a rule of its own.

- **All rows propagate down along required foreign keys.** In `dj.Diagram.expand(T, "down")`, every plain table and every master reached from `T` through required foreign keys holds all rows, whether a foreign key is renamed or not, in the primary key or not, and whatever the table's other parents, reached or not, restricted or not: its restriction is an OR that contains `True`. Of parallel foreign keys from such a parent, one that is required is enough. Every part of a master that holds all rows holds all rows, by the re-expansion. With `"cascade"`, a part reached from `T` whose master does not hold all rows does not: its terms go into the lift, below.
- **A nullable foreign key does not.** Its term is a subquery, `e_C IN (SELECT key(P) FROM P WHERE r)`, also when `r` is `True`, and then it selects the rows of `C` whose attributes of `e` are all set, not `True`. The child holds all rows only when another of its terms is `True`, such as a required foreign key from another node that holds all rows.
- **A master reached by a lift, with `"cascade"`, keeps a restriction.** The lift `key(M) IN (SELECT a1, a2, … FROM Pi WHERE r)` is an upward term, and is not `True` even when `r` is: it selects the master rows that have at least one part row in the expansion, and the schema cannot say that every master row has part rows. A master holds all rows only when another of its terms is `True`, as a seed node or as a child reached from a node that holds all rows through a required foreign key; then all its parts hold all rows too.
- **Parts follow their master.** With `"cascade"`, a part's restriction is the re-expansion of its master's restriction, and the terms that reach the part go into the lift. The re-expansion is `True` exactly when `R(M)` is, so a part holds all rows exactly when its master does. A part whose master is restricted keeps the re-expansion, also when its own term is `True`, as for a part that references a node that holds all rows through a required foreign key: that term goes into the lift, which is not `True`. With `"enforce"`, the same holds for every part table of a group whose parts the check compares, which a delete takes as the re-expansion of its master's materialized keys ([The `"enforce"` plan at delete time](#one-pass-over-the-graph-of-groups)). With `"ignore"`, there is no entity-instance step, and each master's and part's own terms decide. Compiled with no restriction, a part of a restricted master would also delete a part row that another session inserts during the delete together with its new master, while the master's DELETE, restricted to the materialized keys, keeps that master: the entity instance would be split ([Concurrency](#concurrency)).
- **The children of a restricted node stay restricted.** A term from a restricted parent is its restriction passed, or a subquery over it, and neither is `True` when the restriction is not. So a node keeps a restriction when every term that reaches it comes from a restricted node or across a nullable foreign key. This includes the nodes reached only through a part that follows its restricted master.
- **Up, nothing becomes `True`.** No upward term is `True`, so a parent of a node that holds all rows keeps a restriction: the expansion reaches only the parent rows that some child row references, and the schema cannot say that every parent row is referenced. With `"cascade"`, the parts of a master that holds all rows hold all rows, by the re-expansion; a master reached from its parts keeps a restriction, as going down. For a [diagram seed](#diagram-seeds), such as a downward expansion in a nested call, a node that holds all rows in the seed diagram holds all rows in the result, since its restriction is an OR that contains its seed term, `True`, and a node reached only upward keeps a restriction.
- **Bounded expansions** build the same terms step by step: a plain table or a master one step from a node that holds all rows, through a required foreign key, holds all rows from that step on; with `"cascade"`, a part reached that way holds all rows only when its master does.
- **Operators**, node by node, as in the table of terms: in `d1 + d2`, a node holds all rows when either operand's node does; in `d1 * d2`, when both do, and when one does, the node takes the other's restriction; in `d1 - d2`, a node holds no rows when `d2`'s node holds all rows, holds all rows when `d1`'s node does and `d2` has no node for the table, and otherwise, when `d1`'s node holds all rows, has the restriction `(r2) IS NOT TRUE` alone ([Difference](#difference)). A copy, `d.collapse()`, `remove()`, and `prune()` keep the restriction of each node they keep, and a [diagram seed](#diagram-seeds) passes its restrictions to the seed terms of the new expansion.

**Examples.** In the K schema ([K7](traversal-shapes.md#k7-diagram-seeds)), `dj.Diagram.expand(Subject, "down")` compiles `Subject`, `Session`, and `Trial` with no restriction: `Session` references `Subject`, and `Trial` references `Session`, through required foreign keys. `Flag` references `Subject` through a nullable foreign key, so it is compiled as `subject_id IN (SELECT subject_id FROM Subject)`, which selects flags 1 and 2. Upward, `dj.Diagram.expand(Flag, "up")` holds all rows of `Flag` and restricts `Subject` to `subject_id IN (SELECT subject_id FROM Flag)`, subjects 1 and 3, and `dj.Diagram.expand(Session, "up")` restricts `Subject` to subjects 1, 2, and 3, without subject 4, which has no sessions ([K6](traversal-shapes.md#k6-unrestricted-seed)). In [G1](traversal-shapes.md#g1-part-to-master-lift), `dj.Diagram.expand(Session, "down")` compiles `Session`, `Session.Trial`, and `Review` with no restriction. `dj.Diagram.expand(Session.Trial, "down")` compiles `Session` as the lift `session_id IN (SELECT session_id FROM Session.Trial)`, and `Session.Trial` and `Review` with that term, passed: in the catalog's rows every session has a trial, so all rows are reached, but the schema does not guarantee it. In [S6](traversal-shapes.md#s6-diamond-with-a-shared-key), `dj.Diagram.expand(dj.Diagram(Session) + (Implant & {"subject_id": 1, "implant_id": 1}), "down")` compiles `Recording` with no restriction, although its other parent, `Implant`, holds only implant (1, 1): `Recording` references `Session` through a required foreign key, so one of its terms is `True`.

#### Materialization at delete time

The restrictions an expansion introduces stay symbolic. Each node's restriction is a condition, a term passed from a parent or a subquery over the restrictions of other nodes, or `True`, which compiles to nothing. It is defined once in the [plan](#the-plan). In SQL, it is written in the `WHERE` clause of each statement that reads or deletes the node's rows: a condition on the table's own columns directly, and a subquery as `(…) IN (SELECT … FROM P WHERE …)`, with the restriction of `P` written inside it. Nothing is read into keys unless a delete needs it. Operations that read a diagram without changing data, such as `counts()`, iteration, `d[T]`, or an export of its rows, materialize nothing, also on a diagram that is closed downward. Iteration, `d[T]`, `counts()`, and an export run a query per node, or a few; an operation that must see every node in one state, such as `counts()` or an export, runs its queries inside one transaction that reads one snapshot (`START TRANSACTION WITH CONSISTENT SNAPSHOT` on MySQL, `REPEATABLE READ` on PostgreSQL). Inside a transaction that is already open, it opens none and reads in the open one, at that transaction's isolation level ([`counts()`](#counts)).

**How a DELETE applies a restriction.** Each node's DELETE is `DELETE FROM T WHERE <condition>`, or `DELETE FROM T` for a node whose restriction simplifies to `True` ([Restrictions that simplify to True](#nodes-that-hold-all-rows)), with the node's restriction applied directly as the condition on the rows of `T`, not as `pk IN (SELECT pk FROM T …)`. A term that simplifies to `True` reads no table. A condition on the columns of the row being deleted, such as a seed's `quality = 0`, or a dict passed from a parent onto the foreign-key columns, reads no other row. The tables a restriction **reads** are those in its subqueries: the tables of the restrictions it refers to, and any table named in a condition, including the node's own table when a subquery names it.

A delete runs bottom up: table by table, in reverse topological order, leaves first, children before parents. Each restriction is evaluated when its own DELETE runs, after every table later in the topological order has been deleted from. If it reads one of those tables, it can select rows other than those the diagram holds.

**The rule.** A restriction that uses any table that is not upstream of its node is materialized before the first DELETE. A restriction that uses only tables upstream of its node stays a subquery, because the delete runs bottom up: those tables are deleted after the node, and still hold their rows when its DELETE runs.

Stated exactly: before the first DELETE, inside the delete's transaction, the engine **materializes** every node restriction that reads, directly or through restrictions it refers to that are not themselves materialized, a table that is not a proper ancestor of the node's table in the foreign-key graph. Upstream means a proper ancestor: the node's own table is not upstream of it, nor are its descendants, nor tables that are neither its ancestors nor its descendants. Materializing replaces the restriction by the keys it selects, before anything is deleted. Every topological order puts a table after its ancestors, so a restriction that reads only proper ancestors sees them unchanged when its DELETE runs. The engine applies the rule in topological order, parents first; a reference to a restriction already materialized reads its keys, which no DELETE changes. A term passed from a parent is such a reference: it reads what the parent's restriction reads, and, when that restriction is materialized, its keys, under the foreign key's renaming.

Not upstream is not the same as downstream. With the K schema, `(Session - Flag).cascade() + (Flag & {"flag_id": 1}).cascade()` holds sessions (2, 1) and (2, 2), and flag 1. `Flag` is neither an ancestor nor a descendant of `Session`, and one valid order deletes `Flag` first. Live, `Session - Flag` would then also select the sessions of subject 1, whose flag is gone, and `Trial`, which inherits from `Session`, would select their trials too: both would be deleted, with no foreign-key error to stop them. The rule materializes `Session`'s restriction, because it reads `Flag`, which is not upstream of `Session`; it does so also in the cascade of `Session - Flag` alone, which does not delete from `Flag` ([K3](traversal-shapes.md#k3-seed-kinds-give-the-same-rows)).

A condition given as a string that contains a subquery is materialized whatever it reads, because the engine does not parse the tables that raw SQL names. It detects such a condition by the word `SELECT` outside quoted literals and identifiers, as 2.3.7 does.

The cases that follow from the rule:

- **Master lifts.** With `"cascade"`, a master's restriction includes the lift of its parts' restrictions ([R2](#r2-the-master-lift)), and a part is deleted before its master. Every lifted master whose restriction does not simplify to `True` is materialized. Its parts are deleted as the re-expansion of the materialized master keys, which reads only the master, and stays symbolic.
- **Seeds and conditions that read tables other than ancestors.** A seed restricted by one of its descendants, such as `Subject & (Session & "quality = 0")`, would match nothing once those sessions are deleted, and its rows would stay behind ([K1](traversal-shapes.md#k1-seed-restricted-by-a-descendant), [#1496](https://github.com/datajoint/datajoint-python/issues/1496)). An anti-restriction by a descendant fails the other way: `Subject - (Session & "quality = 0")` compiles to `NOT EXISTS`, and once rows of `Session` are deleted, it selects more subjects than the diagram holds, which the DELETE would remove too ([K1](traversal-shapes.md#k1-seed-restricted-by-a-descendant)). A condition on a table that is neither ancestor nor descendant fails the same ways when the delete deletes from that table first, as in the example above; when it does not, materializing it changes no row the delete removes. The same holds for such a condition in any operand of `+`, `*`, or `-`.
- **Self-referencing restrictions.** A restriction whose subquery reads its own table, such as the seed of [K2](traversal-shapes.md#k2-self-referencing-seed). MySQL refuses a DELETE whose condition has a subquery on the table being deleted (error 1093). PostgreSQL evaluates the subquery against the statement's snapshot, where it is stable; the engine materializes it on both backends, for one behavior.
- **String conditions with a subquery**, as above.
- **Differences.** The restriction of a node of `d1 - d2` is `d1`'s restriction AND `(r2) IS NOT TRUE`, for `d2`'s restriction `r2` of that node ([Difference](#difference)), so it reads every table that `r2` reads, and the rule applies to it as to any other restriction. A `d2` that is a trace is seeded below most of the nodes it removes rows from, so most of its restrictions read descendants of their nodes, and the rule materializes them; the restriction of the trace's seed table, when it tests only that table's own columns, reads no other table and stays symbolic. Left symbolic, such a term fails in the direction that deletes too much: once the rows it reads are deleted, `d2`'s restriction selects fewer rows, so the difference selects more, and the DELETE removes rows that `d2` holds. In the K schema, `Subject.cascade() - (Subject & (Session & "quality = 0")).trace()` holds subjects 3 and 4, and all sessions, trials, and flags. Every session is deleted before `Subject`; evaluated live after that, the trace's condition would select no subject, and the DELETE on `Subject` would remove subjects 1 and 2 as well. Materialized, the restriction of `Subject` keeps the keys of subjects 3 and 4 ([K8](traversal-shapes.md#k8-diagram-difference)).

**In addition, for `"enforce"`.** This requirement does not follow from the rule: the masters of an `"enforce"` expansion are not lifted, so their restrictions read only their parents, and the rule would keep them symbolic. For each downward `"enforce"` expansion, for every master whose parts its check compares, the engine also materializes the master rows the expansion holds, so that the check run again inside the transaction and the rewritten part DELETEs ([The `"enforce"` plan at delete time](#one-pass-over-the-graph-of-groups)) use one set of master keys. A master that is not one of the expansion's nodes holds no rows and has nothing to materialize. Nor has a master that [holds all rows](#nodes-that-hold-all-rows): the check compares its parts with all its rows, and the parts it compares are compiled with no restriction.

Every other restriction stays symbolic: those inherited through R1 from parents, passed or as subqueries, including a master reached only through R1 with `"cascade"` or `"ignore"`, and the re-expansions of masters already materialized.

An upward expansion is never deleted itself, because it is not closed downward, and its restrictions are read only, for `counts()`, iteration, `d[T]`, or an export, which materialize nothing. They are materialized only when the upward expansion is the right operand of a difference that is deleted, as under **Differences** above.

**Keys read when the diagram is built.** The keys that replace a `dj.Top` seed are read while the diagram is built, and reflect the database at that time (T9). The diagram holds them as literal keys. A delete sends them to the server as bound parameter values, like materialized keys.

**Where the keys are held.** Materialized keys are read into the client, inside the delete's transaction, and held in memory. Each DELETE that uses them sends them back to the server as bound parameter values, never as literal text in the SQL, in batches when the set is large. The delete creates no temporary tables, so it needs no privilege beyond `SELECT` and `DELETE`, as through 2.3.7, and no setting of the server's binary logging. Holding the keys in temporary tables on the server is a possible later option ([#1798](https://github.com/datajoint/datajoint-python/issues/1798)).

The rows deleted are the rows the preview holds, unless the data change in between.

#### Concurrency

- With `"cascade"`, each part is deleted as the re-expansion of its master's restriction, never by the terms it reached on its own. With `"enforce"`, each part table the check compares is deleted as the re-expansion of its master's materialized keys ([The `"enforce"` plan at delete time](#one-pass-over-the-graph-of-groups)), and so is every other part of the same group that the expansion reaches. The master's restriction is materialized when it holds a lift (`"cascade"`) or when the check compares its parts (`"enforce"`); otherwise it inherits its terms from parents that are deleted after it. This holds also for a part all of whose rows are reached: it is compiled with no restriction only when its master [holds all rows](#nodes-that-hold-all-rows). So a part row that another session inserts during the delete is deleted only together with its master:
    - if the part row's master is not being deleted, the row stays; if it references a row that is being deleted, that row's DELETE fails on its foreign key (`ON DELETE RESTRICT`);
    - if its master is being deleted and the part DELETE has already run, the master's DELETE fails on the part's foreign key.

    Either way the transaction rolls back, and no entity instance is split.
- With `"ignore"`, there is no entity-instance step: each master and part is deleted by the terms that reached it, so a part row inserted during the delete can be deleted without its master, as `"ignore"` allows. The delete runs no comparison for `"ignore"`: the [warning](#the-ignore-warning) was decided when the cascade was built, and a part row inserted since then is not reported. `"ignore"` already permits a split, so the delete does not compare again.
- The check of `"enforce"` runs when the expansion is built, and again inside the delete's transaction, before any DELETE: each part row the expansion holds, of each part table the check compares, must have its master row among the materialized master keys of the same expansion. A part row committed since the diagram was built can make it fail; `delete()` then rolls back, deletes nothing, and raises the error the expansion would raise. The check reads the rows its transaction sees when it runs. A part row committed after that read is not seen by the check; the first rule catches it instead, and the delete rolls back with a foreign-key error rather than the check's error. Either way, a concurrent insert cannot turn an `"enforce"` delete into a split.
- The foreign-key error message names concurrent inserts and tables the connection cannot see as the likely causes.
- With `verify`, a row committed since the counts were taken that the delete's restrictions select changes the number of rows deleted from its table; the delete then rolls back and raises, in every mode ([Deleting a diagram](#deleting-a-diagram)).

#### Implementation note

!!! note "Not normative"
    This note describes how the engine holds a diagram. The definitions above are normative; this is one way to meet them.

The schema does not change during diagram operations ([Traversal specification](#traversal-specification)), so every diagram on a connection shares one graph: the tables of the loaded schemas and their foreign keys. A diagram does not hold a graph of its own. It holds one mapping from full table name to restriction condition. Its keys are the tables in the diagram, its nodes; the value is the node's restriction, `True` for a node that holds all rows. A table that is not a key holds no rows. The conditions refer to the [plan](#the-plan)'s definitions by handle, so removing a key never removes a definition that another key's condition refers to. Besides the mapping, a diagram keeps the rest of [what it carries](#what-a-diagram-carries): the closure flags with their reason, the plan, the collapse marks, and the last `counts()`.

The operators and methods act on the mapping:

- `remove(X)` deletes the keys of the whole groups of `X`'s tables, and keeps the closure flags when it deletes no key ([`remove()`](#remove)); otherwise it clears them;
- `d1 + d2` takes the keys of either, with the OR of the two conditions for a key in both;
- `d1 * d2` keeps the keys in both, with the AND of the two conditions;
- `d1 - d2` keeps the keys of `d1`, with `r1 AND (r2) IS NOT TRUE` for a key also in `d2`; other keys keep `r1`;
- `prune()` deletes the keys of the nodes that hold no rows, except a master one of whose parts holds rows, and clears the closure flags;
- drawing draws exactly the keys, with the foreign keys between them from the shared graph, subject to the collapse marks and master-part grouping.

Every operation that adds keys adds whole groups, and only `prune()` deletes a part's key without its master's, so a part is never a key without its master ([Parts come with their master](#whole-groups)).

Loading a schema during an expansion, such as a downstream schema the process had not activated ([Unloaded schemas](#unloaded-schemas)), adds its tables to the shared graph. Diagrams built earlier do not have them as keys, so they hold no rows of them. Combining two diagrams built on different connections raises `DataJointError`.

The read-only property `d.tables` lists the keys, the tables in the diagram.

### Expanded diagrams

A diagram returned by `expand()`, `Table.cascade()`, or `Table.trace()` is an **expanded diagram**. `seed.cascade(part_integrity="cascade", max_steps=None)` is `dj.Diagram.expand(seed, "down", part_integrity=part_integrity, max_steps=max_steps)`, with the same defaults, so `seed.cascade()` is `dj.Diagram.expand(seed, "down")`, and `seed.trace()` is `dj.Diagram.expand(seed, "up")`. `Diagram.cascade()` and `Diagram.trace()` are removed ([Removed in 2.4: `Diagram.cascade()` and `Diagram.trace()`](#removed-in-24-diagramcascade-and-diagramtrace)). `d + n` and `d - n`, the bounded expansions of 2.3.7, are removed; use `dj.Diagram.expand(d, "down", max_steps=n)` and `dj.Diagram.expand(d, "up", max_steps=n)` ([Removed in 2.4: `d + n` and `d - n`](#removed-in-24-d-n-and-d-n)).

The direction is an argument of the construction only. The diagram that `expand()` returns is a [value](#operators) like any other: a set of nodes, each holding rows. It keeps no direction, and no operator depends on one. Its nodes are the [table-level node set](#the-table-level-node-set) of the seed's tables, within `max_steps` when it is given, and a node may hold zero rows.

The rules below hold for every diagram, whether `expand()` returned it, an operator combined it from others, or it was built from a schema or a table:

- **`d[T]`** returns the user's class restricted to `T`'s rows, `T() & condition`, and raises `DataJointError` if `T` is not a node ([Indexing](#indexing-dt)).
- **`counts()`** counts every node in one transaction, against one snapshot, and **iteration** yields every node once, in topological order.
- **Copying** a diagram, `dj.Diagram(d)`, keeps everything it carries.
- **Operators** apply as defined under [Operators](#operators); `+`, `*`, and `-` are defined below.
- **`remove()`** and **`prune()`** apply: `remove()` takes out whole groups, and `prune()` the nodes that hold no rows. Their results are not closed downward or upward; for a `remove()` that removes nothing, see [`remove()`](#remove).

#### What a diagram carries

A diagram's nodes are the tables it includes, which the read-only `d.tables` lists. A part is never among them without its master ([Parts come with their master](#whole-groups)). A table that is not among them, such as one that [`remove()`](#remove) or [`prune()`](#prune) took out, holds no rows and is not drawn; `d + T` adds it back. Two diagrams with the same nodes and the same rows draw, count, and index the same. Besides its nodes and rows, a diagram carries:

- whether it is [closed downward](#closed-downward), which decides whether `delete()` may run, and, when it is not, the construction or operator that lost the property, for the error message of `delete()`;
- whether it is [closed upward](#closed-upward), which decides whether it can be subtracted from a diagram that is closed downward with a result that is still closed downward;
- its [plan](#the-plan): the seeds and steps its rows come from, with the `part_integrity` mode of each expansion in it. `delete()` uses it to materialize keys and to run the check of each `"enforce"` expansion again ([Deleting a diagram](#deleting-a-diagram)), and the engine reads from it which nodes [hold all rows](#nodes-that-hold-all-rows), to compile them with no restriction;
- the [collapse](#collapsing-schemas) marks, a display preference that affects drawing only: they never change the tables, the rows, closure, `counts()`, `delete()`, or an export.

`+`, `*`, and `-` combine all of these: the result is closed downward and closed upward by the rules below, its plan holds the plans of both operands, each kept as its own term with its mode, and its collapse marks follow the "expanded wins" rule (for `-`, those of the left operand). The diagram as a whole carries no `part_integrity` mode. Two diagrams with the same nodes and rows can still differ in whether `delete()` runs.

#### Union and intersection

For two diagrams `d1` and `d2`, built in any way:

- **`d1 + d2`** has the nodes of either. A node of both holds the rows that either operand's node holds: its restriction is the OR of the two. A node of only one operand keeps that operand's rows.
- **`d1 * d2`** has the nodes of both. Each holds the rows that both operands' nodes hold: its restriction is the AND of the two.

Put another way, for every table `T`, the rows of `T` in `d1 + d2` are the union of its rows in `d1` and in `d2`, and in `d1 * d2` their intersection, counting a table that is not a node as holding no rows.

A node that holds all rows of its table changes nothing in `*` and absorbs the other operand's rows in `+`. For example, `dj.Diagram(schema) * dj.Diagram.expand(dj.Diagram.expand(seed, "down"), "up")` keeps the tables of `schema` that the expansion reaches, with the expansion's rows.

```python
# Rows that depend on subject 1 or on session 5 of subject 2: closed downward
d = (Subject & {"subject_id": 1}).cascade() + (
    Session & {"subject_id": 2, "session_id": 5}
).cascade()
d.counts()
d.delete()

# Rows that depend on both a mouse subject and a 2024 session: closed downward
mouse_2024 = (Subject & {"species": "mouse"}).cascade() * (
    Session & "session_date >= '2024-01-01'"
).cascade()

# Inputs of one result together with its impact: a diagram like any other,
# not closed downward. It does not stand on its own (see Closures);
# for an export, use
# dj.Diagram.expand(dj.Diagram.expand(Segmentation & key, "down"), "up").
impact_and_inputs = (Segmentation & key).trace() + (Segmentation & key).cascade()
```

#### Difference

For two diagrams `d1` and `d2`, built in any way, **`d1 - d2`** has the nodes of `d1`, every one of them. `-` acts on rows only and never removes a node. For every table `T`, the rows of `T` in `d1 - d2` are the rows of `T` in `d1` that are not rows of `T` in `d2`, counting a table that is not a node as holding no rows: the restriction of `T`'s node is `d1`'s restriction AND NOT `d2`'s. So:

- a node of `d1` that is not a node of `d2` keeps `d1`'s rows;
- a node of both keeps the rows of `d1` that `d2`'s node does not hold. It stays a node, also when it is left with no rows, as it is when `d2`'s node holds every row that `d1`'s does;
- a node of `d2` only is ignored.

The result depends only on the rows of the two operands, not on how they were built. In particular, it does not matter whether `d2`'s node holds all rows of its table or some of them: a node that `d2` holds with all rows of its table is left with no rows, and stays a node, like any other node left with no rows. [`remove()`](#remove) and [`prune()`](#prune) drop nodes: `d1.remove(d2)` takes out every table of `d2`, whatever rows it holds there, and `(d1 - d2).prune()` drops every node that holds no rows, including those of other tables that happen to be empty, except a master one of whose parts holds rows.

**Rows are removed by membership.** A row of `d1`'s node is removed exactly when `d2`'s node holds the same row, so a NULL in a column that `d2`'s condition tests can neither keep nor remove a row unexpectedly. This differs from the anti-restriction of a table, which negates the text of its condition: on a row where the condition is NULL, the negation is NULL too, not true, and the row is dropped. With the K schema, after inserting `Flag` (3; NULL), `Flag - "subject_id = 1"` returns flag 2 only, because `NOT (subject_id = 1)` is NULL on flag 3, while `dj.Diagram(Flag) - (Flag & "subject_id = 1")` holds flags 2 and 3 ([K8](traversal-shapes.md#k8-diagram-difference)). So `dj.Diagram(T) - (T & c)` can hold more rows than `dj.Diagram(T - c)` when `c` tests a nullable column.

**How the difference is applied.** The restriction of each node of `d1 - d2` is `d1`'s restriction AND `(r2) IS NOT TRUE`, where `r2` is `d2`'s restriction of that node, applied as a condition on the rows of the table, as a DELETE applies a restriction ([Materialization at delete time](#materialization-at-delete-time)). `r2` is true on exactly the rows `d2` holds, and false or NULL on every other row, so `(r2) IS NOT TRUE` keeps exactly the rows `d2` does not hold, on both backends. It reads only the tables `r2` reads, and no second copy of the node's table. The engine does not use `NOT (r2)`: a term of `r2` such as `subject_id IN (SELECT subject_id FROM flag)` is NULL, not false, for a subject that no flag references once some flag's `subject_id` is NULL, so `NOT (r2)` would drop rows that `d2` does not hold.

**Tables and restricted tables.** `d - X`, for a table or a restricted table `X`, is `d - dj.Diagram(X)`, so only `X`'s table changes: `d - (T & cond)` removes from `T`'s node the rows `cond` selects, and `d - T` removes all of `T`'s rows and keeps `T` as a node that holds no rows. A condition that selects every row does the same: `d - (T & True)` and `d - (T & "1=1")` leave `T`'s node with no rows, like `d - T`, and `d - (T & False)` changes nothing. A chain such as `d - ((T & cond_a) - cond_b)` removes the rows the chain selects.

**No number operand.** `-` is only the difference. `d - x` raises `DataJointError` for any number `x`; for an integer `n` of at least 0, the message names the replacement, `dj.Diagram.expand(d, "up", max_steps=n)` ([Removed in 2.4: `d + n` and `d - n`](#removed-in-24-d-n-and-d-n)). Through 2.3.7, `d - n` was a bounded expansion upstream, unrelated to `d - T` although the two looked alike.

**Identities.** For any diagrams `d`, `d1`, `d2`, and `d3`, these hold for nodes and rows alike, except where noted:

- `d - d` holds no rows.
- `(d1 - d2) - d3` is `d1 - (d2 + d3)`.
- `(d1 + d2) - d3` is `(d1 - d3) + (d2 - d3)`.
- `d1 - (d2 * d3)` is `(d1 - d2) + (d1 - d3)`.
- `(d1 * d2) - d3` is `d1 * (d2 - d3)`.
- `d1 - (d1 - d2)` holds the rows of `d1 * d2`. Its nodes can differ: it keeps, with no rows, each node of `d1` that is not a node of `d2`.

Each follows from the same identity on sets of rows, table by table, and, for the nodes, from the node rules: `+` takes the nodes of either operand, `*` those of both, and `-` those of its left operand. `-` is neither commutative nor associative: `d1 - (d2 - d3)` holds the rows of `(d1 - d2) + (d1 * d3)`, not those of `(d1 - d2) - d3`.

`counts()`, iteration, `d[T]`, display, and an export of rows apply to `d1 - d2` as to any diagram. Whether it can be deleted is decided under [Closed downward](#closed-downward): it can when `d1` is closed downward and `d2` is [closed upward](#closed-upward).

```python
# Everything that depends on subject 1, except what trial (1, 2, 1) depends on:
# closed downward, so it can be deleted
d = (Subject & {"subject_id": 1}).cascade() - (
    Trial & {"subject_id": 1, "session_id": 2, "trial_id": 1}
).trace()
d.counts()
d.delete()

# A cascade with some rows taken out of one table: not closed downward
d = (Subject & {"subject_id": 1}).cascade() - (Session & {"session_id": 2})
```

!!! version-changed "Changed in 2.4"
    `d1 - d2` is the difference of rows, node by node, and `d - (T & cond)` removes the rows `cond` selects. `-` never removes a node. Through 2.3.7, `d1 - d2` removed every node of `d2`, whatever rows it held, `d - (T & cond)` removed `T`'s whole node, and `d - Table` raised `KeyError` when `Table` was not a node of `d`; from 2.4 that changes nothing.

    So the nodes of `d1` that `d2` holds stay, with the rows `d2` does not hold, where 2.3.7 removed them. The 2.3.7 idiom `dj.Diagram(schema) - Session` no longer takes `Session` out of the diagram: it keeps `Session` as a node that holds no rows. To take it out, write `dj.Diagram(schema).remove(Session)` ([`remove()`](#remove)). Likewise, `dj.Diagram(schema) - dj.Diagram(Lookup)` keeps `Lookup` as a node with no rows, and `dj.Diagram(schema) - (Session & key).trace()` keeps every node the trace reaches, with the rows the trace does not hold.

#### Closed downward

For a set of rows, closed downward is the property defined under [Closures](#closures): closed under foreign keys, followed from parent to child. For a diagram, it is a property of how the diagram was built: a diagram is **closed downward** when it was built by one of the constructions marked "Yes" in the table below, or combined from such diagrams by `+` and `*`, or is the difference `d1 - d2` of such a diagram `d1` and a diagram `d2` that is [closed upward](#closed-upward). The rows of such a diagram form a set closed downward (by the definitions of `D` and `D1`, T9, and T10, with the build-time keys noted under T9), so by T4 it can be deleted without leaving a row that references a deleted one.

Closed downward says nothing about entity instances. Whether a delete keeps them whole is decided by the `part_integrity` mode of each expansion: `"cascade"` and `"enforce"` never split an instance, and `"ignore"` can split one on purpose, which the expansion reports with a [warning](#the-ignore-warning) when it is built ([`part_integrity` in each direction](#part_integrity-in-each-direction)). Sets that are entity-closed are also closed under union, intersection, and difference (T9, T10), so `+`, `*`, and `-` of expansions built with `"cascade"` or `"enforce"` are entity-closed as well.

The property is tracked, not checked. A diagram carries it from its construction, and each operator decides whether its result carries it, from its operands alone, without reading rows:

| Diagram | Closed downward |
|---|---|
| `expand(seed, "down")` with any seed, a diagram included, and `seed.cascade()` on a table, each with `max_steps=None` and any `part_integrity` | Yes. With `"enforce"`, an expansion that would split an instance raises instead of returning a diagram |
| `d1 + d2` and `d1 * d2` | When both operands are (T9) |
| `d1 - d2` | When `d1` is closed downward and `d2` is [closed upward](#closed-upward) (T10) |
| `dj.Diagram(d)`, a copy, and `d.collapse()` | When `d` is |
| `expand(seed, "up")`, also with a downward expansion as the seed, and `seed.trace()` | No |
| `dj.Diagram(schema)`, `dj.Diagram(Table)`, `dj.Diagram(Table & cond)`, `Diagram.from_sequence(...)`, and other diagrams built by the constructor | No |
| Bounded expansions, `expand(seed, direction, max_steps=n)` in every direction, also when the steps happen to reach every row the closure would | No |
| `d + Table`, `d - Table`, `d - (Table & cond)`, `d.remove(X)` that removes a table, and `prune()` | No. `dj.Diagram(Table)` and `dj.Diagram(Table & cond)` are neither closed downward nor tracked as closed upward, whatever rows they hold, so neither `+` nor `-` with them keeps the property. `remove()` and `prune()` do not keep it, for the reasons given under [`remove()`](#remove) and [`prune()`](#prune). A `remove()` that removes no table keeps it ([`remove()`](#remove)) |

A `+` or `*` that includes any diagram not closed downward is not closed downward, and so is a difference whose left operand is not closed downward or whose right operand is not closed upward. A diagram built in any other way is not closed downward, and cannot be deleted, even if its rows happen to form a set closed downward.

`+`, `*`, and `-` combine the property and keep each operand's mode in the plan. Cascades built with different `part_integrity` modes combine like any others: the result is closed downward when both operands are. A combination that includes an `"ignore"` cascade can be deleted and can split an instance, as that cascade alone can.

Each operand raised or warned when it was built. `+`, `*`, and `-` compare nothing again and do not warn, and neither does deleting the result; only the check of `"enforce"` runs again, inside the delete's transaction, for each `"enforce"` operand on its own ([Deleting a diagram](#deleting-a-diagram)). A warning from an `"ignore"` operand can therefore report a split that the combination does not make: in a `+`, another operand can hold the master row too.

**Deleting a difference.** `d1 - d2`, with `d1` closed downward and `d2` closed upward, can be deleted: it deletes what `d1` holds except what `d2` holds, and by T10 no row that stays references a deleted one. For example, `(Session & s).cascade() - (Keep & k).trace()` deletes what depends on the selected sessions, except the rows that the kept rows depend on. Whether it keeps entity instances whole again follows from the modes of its operands (T10):

- When `d1` and `d2` are built with `"cascade"` or `"enforce"`, and combined only by `+`, `*`, and `-`, both are entity-closed, and so is the difference: the delete removes whole instances.
- A split is possible only when some expansion in `d1` or `d2`, at any depth, was built with `"ignore"` and warned when it was built (T10). In `d2`, that is an upward expansion with `"ignore"`, which can hold a master row without all its part rows, or a downward `"ignore"` cascade subtracted inside `d2`, which can leave `d2` holding a master row without some of its part rows. Either way the difference can hold part rows whose master row `d2` holds: the delete removes those part rows and keeps their master row. This is the split a downward `"ignore"` cascade can make, and the expansion that allowed it warned when it was built. `delete()` accepts such a diagram, as it accepts every diagram that is closed downward.

In the schema of [G1](traversal-shapes.md#g1-part-to-master-lift), `(Session & {"session_id": 1}).cascade()` holds session 1, trials (1, 1) and (1, 2), and review (1, 1). Less `(Session.Trial & {"trial_id": 2}).trace()`, which holds both trials and session 1, it holds review (1, 1) alone. Less the same trace with `part_integrity="ignore"`, which holds trial (1, 2) and session 1 and warns, it holds trial (1, 1) and review (1, 1): deleting it removes trial (1, 1) and keeps session 1 with trial (1, 2). With `part_integrity="enforce"`, building the trace raises. The same split arises with no `"ignore"` trace: `(Session.Trial & {"trial_id": 2}).trace() - (Session.Trial & {"session_id": 1, "trial_id": 1}).cascade(part_integrity="ignore")` holds session 1 and trial (1, 2), and its cascade, trial (1, 1) alone, warned when it was built. It is closed upward, and the cascade of session 1 less it holds trial (1, 1) and review (1, 1) again, which is closed downward: deleting it keeps session 1 with trial (1, 2).

#### Closed upward

A diagram is **closed upward** when it was built by one of the constructions marked "Yes" below, or combined from such diagrams as the table says. Its rows then form a set closed upward ([Closures](#closures)): with each row, the rows it references. Like closed downward, the property is tracked from how the diagram was built, and never checked by reading rows. It decides one thing: whether a difference `d1 - d2`, with `d1` closed downward, is closed downward too (T10).

| Diagram | Closed upward |
|---|---|
| `expand(seed, "up")` with any seed, a diagram included, such as the downward expansion in `dj.Diagram.expand(dj.Diagram.expand(seed, "down"), "up")`, and `seed.trace()` on a table, each with `max_steps=None` and any `part_integrity` | Yes. With `"enforce"`, an expansion that would split an instance raises instead of returning a diagram |
| `d1 + d2` and `d1 * d2` | When both operands are (T9) |
| `d1 - d2` | When `d1` is closed upward and `d2` is closed downward (T10) |
| `dj.Diagram(d)`, a copy, and `d.collapse()` | When `d` is |
| Every other diagram: downward expansions, bounded expansions, diagrams built by the constructor, `d + Table`, `d - Table`, `d.remove(X)` that removes a table, and `prune()` | No. A `remove()` that removes no table keeps it ([`remove()`](#remove)) |

#### Deleting a diagram

```python
d.delete(transaction=True, prompt=None, verify=False)
```

Deletes the rows the diagram holds, in one transaction, by the steps of `Table.delete()`: materialize, check `"enforce"` again, delete table by table with leaves first, verify the counts if asked, and commit ([Delete execution](cascade.md#delete-execution)). `transaction` and `prompt` mean what they mean for `Table.delete()`. Returns the number of rows deleted from each table, as a `dict` like `counts()`.

**Preview as a separate step.** The preview can be a separate step, before `delete()`: build the diagram, inspect it with `counts()`, iteration, or `d[T]`, and then delete it. `counts()` opens a transaction only while it counts, and iteration and `d[T]` open none, so the preview holds no locks afterward, so the rows can change before the delete runs; the delete removes the rows its restrictions select when it runs, and the check of `"enforce"` runs again then. With `verify=True`, the delete also compares the number of rows it removes from each table with the preview's counts, and rolls back if any differ. This is the recommended dry run for a delete that runs unattended, such as one in a script:

```python
d = (Session & {"subject_id": 1}).cascade()
c = d.counts()                        # the preview: rows per table
...                                   # inspect c, or d[T]
d.delete(verify=True, prompt=False)   # rolls back unless the counts still hold
```

**Preview inside the delete.** With `prompt=True`, `delete()` also shows a preview inside its transaction: it shows the number of rows to delete from each table, runs the DELETEs, and then asks whether to commit, and rolls back unless the answer is yes. The transaction stays open while it waits, so other sessions' writes to the affected tables may wait too. `prompt=None`, the default, takes its value from `dj.config["safemode"]`, which is on by default, so a delete asks unless it gets `prompt=False` or safemode is off. With `prompt=False`, `delete()` computes no preview of its own: it deletes and commits as soon as the deletes, and the comparison of `verify`, finish. Through 2.3.7, `Table.delete()` asked the same question, with one difference: it built the cascade and logged the counts before opening its transaction, and only the DELETEs and the question were inside it.

**Verifying the counts.** `verify` checks, inside the delete's transaction, that the delete removes the number of rows from each table that the caller expects:

| `verify` | Expected counts |
|---|---|
| `False` (default) | None; nothing is compared. |
| `True` | The result of the diagram's last `counts()`. If `counts()` was never called on the diagram, `delete()` raises `DataJointError` as an argument check, before its transaction opens. |
| a `dict` of counts | The given counts, keyed by full table name as `counts()` returns them. |

After the DELETEs and before the commit, `delete()` compares, table by table, the number of rows it deleted with the expected count; a table missing from either side counts as zero. If any count differs, `delete()` rolls back the entire delete transaction and raises `DataJointError` naming each table whose count differs, with the expected and the deleted count. Only counts are compared, never keys: a delete that removes other rows than the preview saw, in the same number per table, passes. The counts a diagram keeps are those of its own last `counts()`: a copy, `dj.Diagram(d)`, keeps them, and a `+`, `*`, or `-` result has none until its own `counts()` is called. With `prompt=True`, the counts are compared before the question is asked; the counts that `prompt=True` shows inside the delete are not kept, and do not replace the diagram's last `counts()`, which is what `verify=True` compares with. With `transaction=False`, the comparison still runs and raises, but the delete cannot roll back on its own; an enclosing transaction, if any, decides.

`verify` does not replace the check of `"enforce"`, which runs again inside the transaction whatever `verify` is: the check compares keys, and so catches a part row whose master row is not deleted even when the counts match. A row inserted concurrently that the delete's restrictions select is caught by `verify` too, since it changes a count ([Concurrency](#concurrency)).

A `dj.Top` seed's keys are read when the diagram is built ([Materialization at delete time](#materialization-at-delete-time)). `Diagram.delete()` uses those keys, so the seed's count matches the preview's unless some of those rows were deleted in between. `Table.delete()` builds its cascade inside its transaction and reads a `dj.Top` seed's keys again; the number of rows the seed selects is set by its limit whenever the table holds that many, so a different selection at the seed passes `verify`, and only the counts of downstream tables can show it.

`Table.delete(verify=...)` takes only a `dict` of counts, such as the `counts()` of a preview built with `seed.cascade(part_integrity=m)` and the same `m`. It builds its own cascade inside its transaction and has no earlier `counts()` of its own, so `verify=True` raises `DataJointError` as an argument check, before the transaction opens or the cascade is built, as `self.cascade(part_integrity=m).delete(verify=True)` does.

`delete()` raises `DataJointError`, and deletes nothing, unless the diagram is closed downward. It does not fall back to checking the rows instead.

**The `"enforce"` check, again.** Each `"enforce"` expansion in the diagram ran its check when it was built, and did not raise. Inside the transaction, after materializing, `delete()` runs that check again for each such expansion on its own, against its own rows: every row of each part table the check compares must have its master row among the master rows that same expansion holds, read as materialized keys; when the master table is not one of the expansion's nodes, the expansion must hold no rows of that part. Rows that another operand of `+`, `*`, or `-` holds, or removes, do not count, so the check fails when building that expansion again, at that point in the transaction, would raise. This applies to every `"enforce"` expansion in the plan, also to an upward one on the right of `-`, whose check is the upward one: every master row it holds must still come with all its part rows. Without that check, a part row inserted since the build of an `"enforce"` trace `d2`, whose master row `d2` holds, would be held by `d1` and not by `d2`, and the delete of `d1 - d2` would remove it and keep its master row. A part row inserted by another session since the diagram was built can make it fail; `delete()` then rolls back, deletes nothing, and raises the error the expansion raises ([`part_integrity` in each direction](#part_integrity-in-each-direction)). The check never makes a diagram deletable: it runs only on diagrams that are closed downward, and can only refuse.

When the diagram is not closed downward, the message names the operation that made it so, when the diagram records one, says how to build a diagram that can be deleted, and points to this section. For example:

```
DataJointError: This diagram cannot be deleted: it is not closed downward, because
it was built by expand(..., "up"). Deleting it could leave rows that reference
deleted rows. Build a diagram to delete with seed.cascade() or
dj.Diagram.expand(seed, "down"), combine such diagrams with + and *, and
subtract from them only diagrams that are closed upward, such as traces.
See "Deleting a diagram" in the Diagram specification.
```

For a diagram from `remove()` or `prune()`, the message names that method as the reason, for example "because it was built by remove(), which takes tables out of the diagram". For a bounded expansion, the message names `max_steps` as the reason, for example "because it was built by expand() with max_steps=2, and a bounded expansion is never closed downward", and says that the same call without `max_steps` can be deleted. For a union or an intersection, the message names the reason of each operand that is not closed downward, left first; for a difference, it says which operand lacks which property: a left operand that is not closed downward, or a right operand that is not closed upward, such as a restricted table.

`Table.delete(part_integrity=m)` is exactly `self.cascade(part_integrity=m).delete()`, in every mode, with no special case: it deletes the same rows and raises the same errors. It also returns the same value: the number of rows deleted from each table it deleted from, as a `dict` keyed by full table name, like `counts()`. Through 2.3.7, `Table.delete()` returned the number of rows deleted from its own table only. With `"enforce"`, a delete whose cascade would split an instance raises while the cascade is built, before anything is deleted, with the message of the expansion, as through 2.3.7. With `"ignore"`, it deletes `D1(S)`; building the cascade logs the [`"ignore"` warning](#the-ignore-warning) if that splits an instance, and the delete does not warn again. `Part.delete()` is the same, with the same default, `"cascade"`, which deletes the whole entity instances of the selected part rows; with `"enforce"`, the cascade from part rows always holds a part row without its master row, since a master is never downstream of its own parts, so it raises unless the seed selects no rows.

!!! version-added "New in 2.4"
    `Diagram.delete()`, the tracking of whether a diagram is closed downward, and the `verify` argument of `Diagram.delete()` and `Table.delete()`.

!!! version-changed "Changed in 2.4"
    Through 2.3.7:

    - `d1 + d2` and `d1 * d2` combined only the nodes; the result kept the left operand's restrictions and dropped the right operand's;
    - `d[T]` worked only on diagrams returned by `Diagram.trace()`, and returned a `FreeTable` for a class key;
    - `counts()` ran one query per node;
    - `prune()` raised on diagrams returned by `Diagram.trace()` as well as `Diagram.cascade()`;
    - `counts()` raised on a diagram with no restriction and left out nodes with no restriction;
    - `d + Table` kept the restriction of a node `d` already held;
    - `d1 - d2` removed every node of `d2`, so `dj.Diagram(schema) - Session` took `Session` out of the diagram; from 2.4, `-` never removes a node ([Difference](#difference)), and `dj.Diagram(schema).remove(Session)` takes it out ([`remove()`](#remove));
    - a diagram could not be deleted; only `Table.delete()` deleted rows;
    - `Table.delete()` built the cascade, and ran the `"enforce"` check, before opening its transaction, and did not run the check again;
    - `Table.delete()`, by default (`prompt` from `dj.config["safemode"]`, unchanged in 2.4), logged the per-table counts before opening its transaction, then ran the DELETEs and asked whether to commit with the transaction open; from 2.4 the counts are computed inside the transaction too;
    - `Part.delete()` with `"enforce"` raised "Cannot delete from a Part directly" before any traversal, also for a seed that selects no rows;
    - `Table.delete()` and `Part.delete()` defaulted to `part_integrity="enforce"`; from 2.4 they default to `"cascade"` ([Delete](#delete)).

    Kept from 2.3.7: with `part_integrity="enforce"`, building the cascade raises when the cascade reaches a part row without its master row, and `Table.delete()` raises the same error before deleting anything.

### Removed in 2.4: `restrict()`

!!! version-deprecated "Removed in 2.4"
    `Diagram.restrict()`; use `Diagram.expand()`.

`Diagram.restrict()` is removed in 2.4, with no deprecation period: it saw little use, and 2.4 is a breaking release. The method no longer exists, so calling it raises `AttributeError`.

| Method | 2.3 | 2.4 |
|---|---|---|
| `Diagram.restrict(expr)` | Propagates downstream, AND where restrictions meet | Removed |
| `Diagram.cascade(seed, part_integrity)` | Its own propagation | Removed; `seed.cascade()` or `dj.Diagram.expand(seed, "down")` ([below](#removed-in-24-diagramcascade-and-diagramtrace)) |
| `Diagram.trace(seed)` | Its own propagation, no `part_integrity` | Removed; `seed.trace()` or `dj.Diagram.expand(seed, "up")` |
| `Diagram.expand(seed, direction, part_integrity, max_steps)` | — | New |

`restrict()` intersected the conditions that reached a table (AND), which can split an entity instance, keeping a master with only some of its parts ([#1501](https://github.com/datajoint/datajoint-python/issues/1501)). It also kept every other table of the diagram, ancestors and unrelated tables included, with all their rows. `expand` takes unions instead, so its results are larger: they hold everything the seed reaches, and never part of an instance. Its nodes are the seed's table and the tables reachable from it in the chosen direction.

| Use of `restrict` | Replacement |
|---|---|
| One condition, for export | `dj.Diagram.expand(dj.Diagram.expand(Session & cond, "down"), "up")` |
| One condition, for impact or delete | `(Session & cond).cascade()`, which is `dj.Diagram.expand(Session & cond, "down")` |
| One condition, with the rows it depends on | `(Session & cond).trace()`, which is `dj.Diagram.expand(Session & cond, "up")` |
| Several conditions that share a descendant | Seed the descendant with all of them, e.g. `dj.Diagram.expand(dj.Diagram.expand(Session & (Subject & cond_a) & cond_b, "down"), "up")` |
| Chained calls from several seeds, AND where they meet | `dj.Diagram.expand(seed_a, "down") * dj.Diagram.expand(seed_b, "down")`, or the recipe below |
| `dj.Diagram(schema).restrict(seed)`, limited to one schema | `dj.Diagram(schema) * dj.Diagram.expand(seed, "down")` |
| `restrict(seed)` followed by `prune()` | `dj.Diagram.expand(seed, "down").prune()`, which keeps only the tables the seed reaches (the ancestors and unrelated tables that `restrict()` kept are left out) |

For example, the chained calls

```python
# 2.3
restricted = (
    dj.Diagram(schema)
    .restrict(Subject & {"species": "mouse"})
    .restrict(Session & "session_date > '2024-01-01'")
)
```

become

```python
# 2.4: rows that depend on both seeds, closed downward
restricted = dj.Diagram.expand(Subject & {"species": "mouse"}, "down") * dj.Diagram.expand(
    Session & "session_date > '2024-01-01'", "down"
)
```

`dj.Diagram.expand(seed_a, "down") * dj.Diagram.expand(seed_b, "down")` holds the rows that depend on both seeds, and is closed downward ([T9](#derived-results)), so it can be deleted. It differs from `restrict()` in the tables only one seed reaches, which it leaves out, and in the tables neither reaches, which are not its nodes.

To keep the tables only one seed reaches, intersect, table by table, the rows that separate `down` expansions reach:

```python
seeds = [Subject & {"species": "mouse"}, Session & "session_date > '2024-01-01'"]
carved = {}
for diagram in (dj.Diagram.expand(seed, "down") for seed in seeds):
    for table in diagram:  # restricted FreeTable, parents first
        name = table.full_table_name
        carved[name] = carved[name] & table.proj() if name in carved else table
```

Each `carved[name]` holds the rows that every seed reaching that table reaches. Unlike `restrict`, a single seed's paths combine by union. The result is not closed: it can split an entity instance and need not stand on its own, so use it for inspection, and seed a common descendant for export.

The [Traversal Shape Catalog](traversal-shapes.md) gives the exact rows for each schema shape the specification distinguishes.

### Removed in 2.4: `d + n` and `d - n`

!!! version-deprecated "Removed in 2.4"
    `d + n` and `d - n` for an integer `n`; use `dj.Diagram.expand(d, "down", max_steps=n)` and `dj.Diagram.expand(d, "up", max_steps=n)`.

`d + n` and `d - n` for an integer `n` are removed in 2.4, with no deprecation period, like `restrict()`. Through 2.3.7, `d + n` added the tables within `n` levels downstream, and `d - n` the tables within `n` levels upstream. In 2.4, both raise `DataJointError`, and for `n` of at least 0 the message names the `expand()` call that replaces it, with the caller's `n` and direction. The library cannot know the caller's variable name, so the message shows a placeholder for the diagram, for example:

```text
Diagram + 2 is removed in DataJoint 2.4. Use dj.Diagram.expand(<diagram>, "down", max_steps=2).
Diagram - 1 is removed in DataJoint 2.4. Use dj.Diagram.expand(<diagram>, "up", max_steps=1).
```

Any other number, including a negative integer, `True`, and `False`, also raises `DataJointError`, with no replacement to name: `Diagram + 1.5 is not defined: a number is never an operand of a diagram operator. + is the union, * the intersection, and - the difference of two diagrams.` Numbers are never operands of diagram operators: `+` is the union, `*` the intersection, and `-` the difference, and `d + Table`, `d - Table`, `d - (Table & cond)`, and the operators between two diagrams are unchanged by the removal.

| 2.3.7 | 2.4 |
|---|---|
| `dj.Diagram(T) + n` | `dj.Diagram.expand(T, "down", max_steps=n)` |
| `dj.Diagram(T) - n` | `dj.Diagram.expand(T, "up", max_steps=n)` |
| `d + n`, for a diagram `d` | `dj.Diagram.expand(d, "down", max_steps=n)` |
| `d - n`, for a diagram `d` | `dj.Diagram.expand(d, "up", max_steps=n)` |
| `dj.Diagram(T) - 1 + 1` | `dj.Diagram.expand(dj.Diagram.expand(T, "up", max_steps=1), "down", max_steps=1)` |
| `dj.Diagram(T) + 1 - 1` | `dj.Diagram.expand(dj.Diagram.expand(T, "down", max_steps=1), "up", max_steps=1)`, which is not the one-step neighborhood (below) |
| `dj.Diagram(T) + 100`, for everything downstream | `dj.Diagram.expand(T, "down")` |

A table `T` can be passed to `expand` directly as the seed: `dj.Diagram.expand(T, ...)` and `dj.Diagram.expand(dj.Diagram(T), ...)` are the same.

The one-step neighborhood, `dj.Diagram.expand(T, "down", max_steps=1) + dj.Diagram.expand(T, "up", max_steps=1)`, is the view of a table with its parents and children. It is not the replacement for 2.3.7's `dj.Diagram(T) + 1 - 1`: it holds the rows within one step of `T`'s rows, down or up, and so leaves out the other parents of `T`'s children. The nested chain in the table counts each step from its own seed, so its up step starts from the children it reached and includes their other parents ([Bounded expansions](#bounded-expansions-max_steps)).

!!! version-changed "Changed in 2.4"
    The replacements are bounded expansions, computed with the default `part_integrity="cascade"`, and their results differ from what 2.3.7's `d + n` and `d - n` drew. Through 2.3.7, they added the tables within `n` levels, each holding all its rows, or drawn with no restriction; a table that was already a node kept its rows; a master or a part entered only as one more level, as a parent or a child like any other table, and no group was completed within a level; on a diagram returned by `Diagram.cascade()` or `Diagram.trace()`, only the tables it had reached could be added; `d + 0` and `d - 0` returned a copy; and a negative `n` was ignored. With `expand()`:

    - **Tables.** With `"cascade"`, each group that the seed holds or that a step reaches is completed at no cost: the master and the sibling parts of each part, and the parts of each master. The remaining steps then continue from the whole group. For a plain seed, such as `T` or `dj.Diagram(schema)`, the tables shown are the same as 2.3.7's when the seed holds no master or part and no step before the last reaches one. Otherwise the expansion adds the members of each completed group, and the tables within the remaining steps of them. For example, if a child of `T` is the part `P` of the master `M`, and `M` has another child `X`, then `dj.Diagram.expand(T, "down", max_steps=2)` shows `M`, `P`'s sibling parts, and `X`; 2.3.7's `dj.Diagram(T) + 2` showed none of them, since `M` is a parent of `P`, not a child. Upward, the expansion adds the parts of each master reached, and, with a further step, the other parents of those parts.
    - **Rows.** Every table holds the rows reached from all of the seed's rows, so a table that the seed already held can gain rows. With the tables of [S6](traversal-shapes.md#s6-diamond-with-a-shared-key), `dj.Diagram.expand((Recording & {"subject_id": 1, "session_id": 2, "implant_id": 2}).trace(), "down", max_steps=1)` holds sessions (1, 1) and (1, 2) and implants (1, 1) and (1, 2), reached from subject 1; 2.3.7's `+ 1` on the trace kept only (1, 2) in `Session` and `Implant`. An added table holds only the rows reached, which differs from all rows for a restricted seed. For a plain seed, the rows differ in two ways: downward, a child row whose foreign key to the seed's tables is NULL is not reached; upward, a parent row that no row of the seed references is not reached, such as a subject with no sessions in `dj.Diagram.expand(Session, "up", max_steps=1)`.
    - **Arguments.** `max_steps` must be `None` or an integer of at least 0 ([`expand()`](#diagramexpand)). `max_steps=0` completes the groups of the seed's rows, so it can add masters and parts, where 2.3.7's `d + 0` and `d - 0` returned a copy.

### Removed in 2.4: `Diagram.cascade()` and `Diagram.trace()` {#removed-in-24-diagramcascade-and-diagramtrace}

!!! version-deprecated "Removed in 2.4"
    `Diagram.cascade()` and `Diagram.trace()`; use `dj.Diagram.expand(seed, "down", ...)` and `dj.Diagram.expand(seed, "up", ...)`, or, on a table, `Table.cascade()` and `Table.trace()`.

`Diagram.cascade()` and `Diagram.trace()` are removed in 2.4, with no deprecation period, like `restrict()` and `d ± n`. `dj.Diagram.expand(seed, "down" | "up")` is the one way to follow foreign keys ([Design Principles](#design-principles)), and a second name for each direction on `Diagram` would only repeat it. Calling either raises `DataJointError`, and the message names the replacement, for example:

```text
Diagram.cascade() is removed in DataJoint 2.4. Use dj.Diagram.expand(<seed>, "down", ...),
or <table>.cascade(...) on a table or a restricted table.
Diagram.trace() is removed in DataJoint 2.4. Use dj.Diagram.expand(<seed>, "up", ...),
or <table>.trace(...) on a table or a restricted table.
```

The message for `Diagram.cascade()` also says that the default changed:

```text
The default part_integrity is now "cascade" (it was "enforce"): a cascade that reaches
part rows deletes their whole entity instances. Pass part_integrity="enforce" to refuse
such a cascade, as Diagram.cascade() did by default.
```

On a table, the same expansions remain as shorthands: [`Table.cascade()`](#tablecascade) is `dj.Diagram.expand(self, "down", ...)` and [`Table.trace()`](#tabletrace) is `dj.Diagram.expand(self, "up", ...)`, each with `part_integrity="cascade"` and `max_steps=None` by default. They are methods of `Table`, so a table and a restricted table have them, and a join, a projection, or a diagram does not; for a diagram seed, call `dj.Diagram.expand()`. `Table.delete(part_integrity=m, ...)` is exactly `self.cascade(part_integrity=m).delete(...)`.

| 2.3.7 | 2.4 |
|---|---|
| `dj.Diagram.cascade(T & c)` | `(T & c).cascade(part_integrity="enforce")`, which refuses what the 2.3.7 default refused; or `(T & c).cascade()`, whole entity instances |
| `dj.Diagram.cascade(T & c, part_integrity=m)` | `(T & c).cascade(part_integrity=m)`, or `dj.Diagram.expand(T & c, "down", part_integrity=m)` |
| `dj.Diagram.cascade(T & c).counts()`, then `(T & c).delete()` | `(T & c).cascade().counts()`, then `(T & c).delete()`, or the preview's own `.delete()` |
| `dj.Diagram.trace(T & c)` | `(T & c).trace()`, or `dj.Diagram.expand(T & c, "up")` |

!!! version-changed "Changed in 2.4"
    The default mode changes with the name. Through 2.3.7, `Diagram.cascade()` defaulted to `part_integrity="enforce"`, and raised on a cascade that reached a part row without its master row. `Table.cascade()`, like `expand()` and `Table.delete()`, defaults to `part_integrity="cascade"`, and takes the whole entity instances. Pass `part_integrity="enforce"` for the 2.3.7 refusal. `Diagram.trace()` took no `part_integrity`; `Table.trace()` defaults to `"cascade"`, and its rows differ from 2.3.7's in the parts of the masters it reaches ([`Table.trace()`](#tabletrace)).

---

## Output Methods

### Graphviz Output

| Method | Returns | Description |
|--------|---------|-------------|
| `make_svg()` | `IPython.SVG` | SVG for Jupyter display |
| `make_png()` | `BytesIO` | PNG image bytes |
| `make_image()` | `ndarray` | NumPy array (matplotlib) |
| `make_dot()` | `pydot.Dot` | Graphviz DOT object |

### Mermaid Output

!!! version-added "New in 2.1"
    Mermaid output was added in DataJoint 2.1.

```python
make_mermaid() -> str
```

Generates [Mermaid](https://mermaid.js.org/) flowchart syntax for embedding in Markdown, GitHub, or web documentation. Tables are grouped into subgraphs by schema.

### Display Methods

| Method | Description |
|--------|-------------|
| `draw()` | Display with matplotlib |
| `_repr_svg_()` | Jupyter notebook auto-display |

### File Output

```python
save(filename, format=None)
```

| Parameter | Type | Description |
|-----------|------|-------------|
| `filename` | str | Output file path |
| `format` | str | `"png"`, `"svg"`, or `"mermaid"`. Inferred from extension if None. |

**Supported extensions:** `.png`, `.svg`, `.mmd`, `.mermaid`

---

## Visual Encoding

### Table Tiers

Each table tier has a distinct visual style:

| Tier | Shape | Fill | Stroke | Text |
|------|-------|------|--------|------|
| **Entry** (`dj.Manual`) | rounded box | green `#E8F0E9` | `#3E7A52` | `#28513A` |
| **Lookup** | rounded box | gray `#F0F0F1` | `#808285` | `#5A5C5F` |
| **Ingest** (`dj.Imported`) | ellipse | blue `#E0F4FC` | `#00A0DF` | `#00537A` |
| **Compute** (`dj.Computed`) | ellipse | orange `#FFEDE5` | `#FF5113` | `#B23200` |
| **Part** | rounded box (smaller, muted) | white `#FFFFFF` | `#B9BBBE` | `#55585C` |

The dark theme derives by rule (same hue per tier, fills inverted toward navy-tinted
darks, text brightened to WCAG AA); the adaptive SVG embeds both via a
`prefers-color-scheme` block.

### Edge Styles

| Style | Meaning |
|-------|---------|
| Solid line | Primary foreign key (in the child's primary key) |
| Dashed line | Secondary foreign key (below the `---`) |
| Thick line | **1:1** dependency — the foreign key constitutes the child's *entire* primary key |
| Thin line | **Multi-valued** dependency — the child has primary-key attributes beyond those the foreign key contributes |
| Amber line | Renamed foreign key (via `.proj()`) — amber `#C77D3A`, distinct from the orange **Compute** tier above; hover the edge for the column-rename tooltip |

**Line weight encodes cardinality, and only cardinality — it is binary.** A
thick edge is a one-to-one dependency: the parent's key fills the child's entire
primary key. A thin edge is one-to-many: the child adds primary-key attributes of
its own — whether newly declared (e.g. `scan_number`) or inherited from *another*
foreign key (a key composed from two parents). This is rename-safe: what matters
is whether the foreign key covers the child's whole primary key, not whether the
attribute names match, so a **renamed** foreign key can still be 1:1 (thick).

Master-part is **not** a weight. A part almost always adds a key attribute, so a
master→part edge is **thin** under this same rule. The weight rule is the same
fact as the [underline rule](#node-labels) viewed from the edge: a table that
introduces a new key attribute is exactly a table whose incoming dependency is
multi-valued.

### Node Labels

- **Underlined**: Table introduces new primary key attributes
- **Plain**: Table inherits all primary key attributes from parents

---

## Schema Grouping

!!! version-added "New in 2.1"
    Automatic schema grouping was added in DataJoint 2.1.

Tables are automatically grouped into visual clusters by their database schema. The cluster label shows the Python module name when available (following the DataJoint convention of one module per schema), otherwise the database schema name.

```python
# Multi-schema diagram - tables automatically grouped
combined = dj.Diagram(schema1) + dj.Diagram(schema2)
combined.draw()

# Save with grouping
combined.save("pipeline.svg")
```

This is useful when visualizing multi-schema pipelines to see which tables belong to which module.

---

## Master-Part Grouping

!!! version-added "New in 2.3"
    Master-part grouping was added with the 2.3 diagram notation.

A master and its parts are one entity: a master row and its part rows are inserted together and deleted together ([Master-Part](master-part.md)). The diagram draws them as one group.

- **Grouping.** Within its schema's cluster, a master and its parts are enclosed in a nested, unlabeled cluster with a light fill (`#F3F5F8` in the light theme, `#2A313D` in the dark theme) and no border. Edges are drawn over it.
- **Part labels.** Inside the group, a part shows its own name only (`Scan`, not `Acquisition.Scan`), because the group carries the membership. A part is never drawn without its master, because a diagram never holds a part without its master ([Parts come with their master](#whole-groups)).
- **Membership.** The group holds the master's parts, each of which references the master through a [chain of required foreign keys](#parts-and-entity-instances): the same group that delete and trace use.
- **Layout.** The master and its parts share a rank, so the direction of the layout reads as derivation and the other direction as containment. A part that references a sibling part is left off that rank, so the chain inside the group descends.
- **Edges.** A master-to-part edge follows the ordinary [weight rule](#edge-styles). A part almost always adds a key attribute, so the edge is thin, and the part is underlined when it introduces a dimension.

In this schema, `Acquisition` has two parts, and `Field` references its sibling `Scan`:

```python
@schema
class Session(dj.Entry):
    definition = """
    session_id : int32
    """


@schema
class Acquisition(dj.Ingest):
    definition = """
    -> Session
    """

    class Scan(dj.Part):
        definition = """
        -> master
        scan_id : int16
        """

    class Field(dj.Part):
        definition = """
        -> Acquisition.Scan
        field_id : int16
        """
```

`make_mermaid()` nests the group in an inner subgraph:

```mermaid
flowchart TB
    classDef manual fill:#E8F0E9,stroke:#3E7A52,color:#28513A
    classDef imported fill:#E0F4FC,stroke:#00A0DF,color:#00537A
    classDef part fill:#FFFFFF,stroke:#B9BBBE,color:#55585C

    subgraph imaging["imaging"]
        subgraph entity_Acquisition[" "]
            Acquisition([Acquisition]):::imported
            Acquisition_Scan[Scan]:::part
            Acquisition_Field[Field]:::part
        end
        Session[Session]:::manual
    end

    Session --> Acquisition
    Acquisition --> Acquisition_Scan
    Acquisition_Scan --> Acquisition_Field
    linkStyle 0 stroke:#171C39,stroke-width:2px
    linkStyle 1 stroke:#171C39,stroke-width:1px
    linkStyle 2 stroke:#171C39,stroke-width:1px
```

`Session` → `Acquisition` is thick, because `Acquisition`'s primary key is `Session`'s. Both edges inside the group are thin, because each part adds a key attribute. Mermaid has no shared rank, so the Graphviz layout differs: there, `Acquisition` and `Scan` share a rank, and `Field` sits below `Scan`.

The group is the drawn form of the [entity instance](#parts-and-entity-instances) that traversal uses: a delete with `part_integrity="cascade"` removes the whole group's rows for each reached master, and a trace that reaches a master reads its parts too.

---

## Examples

### Basic Usage

```python
import datajoint as dj

# Diagram from a single table
dj.Diagram(Mouse)

# Diagram from entire schema
dj.Diagram(schema)

# Diagram from module
dj.Diagram(my_pipeline_module)
```

### Layout Direction

```python
# Horizontal layout using config override
with dj.config.override(display__diagram_direction="LR"):
    dj.Diagram(schema).draw()

# Or set globally
dj.config.display.diagram_direction = "LR"
dj.Diagram(schema).save("pipeline.svg")
```

### Saving Diagrams

```python
diag = dj.Diagram(schema)

# Save as SVG
diag.save("pipeline.svg")

# Save as PNG
diag.save("pipeline.png")

# Save as Mermaid
diag.save("pipeline.mmd")

# Explicit format
diag.save("output.txt", format="mermaid")
```

### Mermaid Output

```python
print(dj.Diagram(schema).make_mermaid())
```

Output:
```mermaid
flowchart LR
    classDef manual fill:#E8F0E9,stroke:#3E7A52,color:#28513A
    classDef lookup fill:#F0F0F1,stroke:#808285,color:#5A5C5F
    classDef computed fill:#FFEDE5,stroke:#FF5113,color:#B23200
    classDef imported fill:#E0F4FC,stroke:#00A0DF,color:#00537A
    classDef part fill:#FFFFFF,stroke:#B9BBBE,color:#55585C

    subgraph my_pipeline["my_pipeline"]
        Mouse[Mouse]:::manual
        Session[Session]:::manual
        Neuron([Neuron]):::computed
    end
    Mouse --> Session
    Session --> Neuron
    linkStyle 0 stroke:#171C39,stroke-width:1px
    linkStyle 1 stroke:#171C39,stroke-width:2px
```

### Combining Diagrams

```python
# Union of schemas
combined = dj.Diagram(schema1) + dj.Diagram(schema2)

# Intersection
common = dj.Diagram(schema1) * dj.Diagram(schema2)

# Difference: every table of schema1 stays; Session holds no rows
rest = dj.Diagram(schema1) - Session

# Take Session and its parts out of the diagram; no data is deleted
rest = dj.Diagram(schema1).remove(Session)

# Remove the tables that hold no rows, such as tables that are empty
populated = dj.Diagram(schema1).prune()

# From sequence
combined = dj.Diagram.from_sequence([schema1, schema2, schema3])
```

---

## Dependencies

Operational methods (`Diagram.expand()`, `counts()`, `remove()`, `prune()`, and `Table.cascade()` and `Table.trace()`, which call `expand()`) use `networkx`, which is always installed as a core dependency.

Diagram **visualization** additionally requires:

- **Graphviz** — the `dot` executable. The default notebook display, `_repr_svg_()`, goes through
  `make_svg()` → `make_dot()` → pydot → `dot`, so this is the path nearly all usage hits. `pydot`
  ships with DataJoint, but Graphviz itself is a system package that `pip` cannot install
  (`brew install graphviz`, `sudo apt-get install graphviz`). Without it, rendering raises
  `FileNotFoundError` — see
  [Installation → Troubleshooting](../../how-to/installation.md#djdiagram-raises-filenotfounderror).
- **matplotlib** — only for `Diagram.draw()`, a separate `make_image()` path that most usage never
  touches: `pip install datajoint[viz]`.

Operational methods remain available regardless.

---

## See Also

- [How to Read Diagrams](../../how-to/read-diagrams.ipynb)
- [Traversal Shape Catalog](traversal-shapes.md) — Worked examples of `expand`, one per schema shape
- [Cascade Specification](cascade.md) — Deleting the rows of a downward expansion
- [Upstream Trace Specification](trace.md) — The upstream case of `expand` and `self.upstream`
- [Master-Part](master-part.md) — Master-part groups
- [Delete Data](../../how-to/delete-data.md) — Cascade inspection and delete workflow
- [What's New in 2.2](../../about/whats-new-22.md) — Motivation and design
- [Data Manipulation](data-manipulation.md) — Insert, update, delete specification
- [Query Algebra](query-algebra.md)
- [Table Declaration](table-declaration.md)
