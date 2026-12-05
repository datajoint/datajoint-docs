# Diagram Specification

Schema visualization as directed acyclic graphs, and traversal of the rows they connect.

## Overview

`dj.Diagram` visualizes DataJoint schemas as directed graphs showing tables and their foreign key relationships. It provides multiple output formats including SVG, PNG, and Mermaid syntax. It also computes, for a restricted table, the rows that depend on it or that it depends on: the rows a delete must remove, the inputs of a `make()`, or a self-contained export.

## Design Principles

1. **Multiple output formats**: Graphviz (SVG/PNG) and Mermaid for different use cases
2. **Graph algebra**: A diagram is a set of tables, each holding a set of rows; set operators combine diagrams table by table
3. **Visual encoding**: Table tiers distinguished by shape and color
4. **Flexible layout**: Configurable direction and schema grouping
5. **One traversal**: `cascade` and `trace` are aliases of `expand` downward and upward (`cascade` with its own `part_integrity` default), defined once in the [Traversal specification](#traversal-specification)

---

## API Reference

### Constructor

```python
dj.Diagram(source, context=None)
```

| Parameter | Type | Default | Description |
|-----------|------|---------|-------------|
| `source` | Table, Schema, module | — | Source to visualize |
| `context` | dict | None | Namespace for class name resolution |

A restricted table expression, such as `Session & key`, raises `DataJointError` as a source, and so does a projection or any other query expression: a diagram built this way holds all rows of each table, so the restriction would be dropped without notice. To build a diagram from restricted rows, use [`expand()`](#diagramexpand-class-method).

!!! version-changed "Changed in 2.4"
    Through 2.3.7, `dj.Diagram(Session & key)` and `d + (Session & key)` ignored the restriction and added the whole table.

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

A diagram is a value: a set of nodes, which are tables, and for each node the set of rows it holds. A table that is not a node of the diagram holds no rows. A node with no restriction holds all rows of its table; every node of `dj.Diagram(schema)` or `dj.Diagram(Table)` is such a node. [`expand()`, `cascade()`, and `trace()`](#operational-methods) build diagrams whose nodes hold restricted rows.

Diagrams support set algebra for combining and filtering. Each operator applies to every diagram, however it was built:

| Operator | Nodes of the result | Rows of each node | Example |
|----------|---------------------|-------------------|---------|
| `diag + n` | Adds the tables up to `n` levels downstream (children) in the dependency graph of the loaded schemas | An added node holds all rows; a table that is already a node keeps its rows | `dj.Diagram(Mouse) + 2` |
| `diag - n` | Adds the tables up to `n` levels upstream (parents) in the dependency graph of the loaded schemas | An added node holds all rows; a table that is already a node keeps its rows | `dj.Diagram(Neuron) - 2` |
| `diag + Table` | Adds `Table`, the same as `diag + dj.Diagram(Table)` | `Table`'s node holds all rows, also if it was already a node that held fewer (the OR rule of `+`) | `dj.Diagram(Mouse) + Session` |
| `diag - Table` | Removes `Table` | The others keep theirs | `dj.Diagram(schema) - Session` |
| `diag1 + diag2` | Union: the nodes of either | Union: the rows either operand's node holds (OR) | `dj.Diagram(Mouse) + dj.Diagram(Session)` |
| `diag1 * diag2` | Intersection: the nodes of both | Intersection: the rows both operands' nodes hold (AND) | `dj.Diagram(schema1) * dj.Diagram(schema2)` |
| `diag1 - diag2` | Removes the nodes of `diag2` | The others keep `diag1`'s rows | `dj.Diagram(schema) - dj.Diagram(Lookup)` |

So `d + n` is `d + dj.Diagram(the tables within n levels that are not yet nodes)`: unlike `d + Table`, it never widens a node `d` already has. In `d + Table` and `d - Table`, a restricted table expression raises `DataJointError`, as it does in the [constructor](#constructor).

For diagrams whose nodes hold all rows, such as schema diagrams, the row columns change nothing: the operators combine the tables shown. For diagrams built by `expand()`, `+` and `*` combine the rows table by table ([Union and intersection](#union-and-intersection)), and the results that can be deleted are listed under [Closed downward](#closed-downward).

### Common Patterns

```python
# Show table with immediate parents and children
dj.Diagram(MyTable) + 1 - 1

# Show entire schema
dj.Diagram(schema)

# Show all tables downstream of a source
dj.Diagram(SourceTable) + 10

# Show ancestry of a computed table
dj.Diagram(ComputedTable) - 10
```

**Note:** Order matters. `diagram + 1 - 1` may differ from `diagram - 1 + 1`.

!!! version-changed "Changed in 2.4"
    - `d1 + d2` and `d1 * d2` combine the rows of each node, with OR and with AND. Through 2.3.7, both combined only the nodes, and the result kept the left operand's restrictions and dropped the right operand's. See [Union and intersection](#union-and-intersection).
    - `d + Table` makes `Table`'s node hold all its rows. Through 2.3.7, a node that `d` already held kept its restriction, as it still does for `d + n`.
    - `d + n` and `d - n` add tables from the dependency graph of the loaded schemas, on every diagram. Through 2.3.7, a diagram returned by `cascade()` or `trace()` kept only the tables it reached, so `d + n` and `d - n` could not add others to it.

### Collapsing Schemas

!!! version-added "New in 2.1"
    The `collapse()` method was added in DataJoint 2.1.

```python
diag.collapse()
```

Mark a diagram for collapsing when combined with other diagrams. Collapsed schemas appear as single nodes showing the table count.

```python
# Show schema1 expanded, schema2 as a single collapsed node
dj.Diagram(schema1) + dj.Diagram(schema2).collapse()
```

**"Expanded wins" rule:** If a node appears in both a collapsed and non-collapsed diagram, it stays expanded. This allows you to show specific tables from a schema while collapsing the rest.

```python
# Subject is expanded, rest of analysis schema is collapsed
dj.Diagram(Subject) + dj.Diagram(analysis).collapse()
```

---

## Operational Methods

!!! version-added "New in 2.2"
    Operational methods (`Diagram.cascade()`, `restrict`, `counts`, `prune`) were added in DataJoint 2.2.

!!! version-added "New in 2.4"
    `Diagram.expand()` is the one traversal behind `cascade()` and `trace()`. Its rows are defined in the [Traversal specification](#traversal-specification) below.

A diagram can compute, for a restricted table, the rows a delete must remove, the rows a `make()` may read, or the rows an export must carry. The methods in this section compute and inspect those rows without changing any data, except [`delete()`](#deleting-a-diagram). `Table.delete()` and `Table.drop()` use them internally and carry out the change.

### `Diagram.expand()` (class method)

```python
dj.Diagram.expand(seed, direction, part_integrity="cascade")
```

| Parameter | Type | Default | Description |
|-----------|------|---------|-------------|
| `seed` | QueryExpression | — | One table with any restriction (see [Seeds](#seeds)) |
| `direction` | str | — (required) | `"down"`, `"up"`, or `"both"`. There is no default, because the three directions select very different rows. |
| `part_integrity` | str | `"cascade"` | Master-part policy for `"down"`, as in [`cascade()`](#diagramcascade-class-method). `"up"` and `"both"` always take whole entity instances and accept only `"cascade"`; any other value raises `ValueError`. |

**Returns:** a `Diagram` whose nodes are the tables the expansion can reach, each holding the rows of that table in the expansion.

`expand()` is a constructor. The direction decides which rows it collects, and the diagram it returns keeps no direction: like any diagram, it is a set of nodes each holding rows, and every [operator](#operators) applies to it. Besides its nodes and rows, the diagram keeps what is listed under [What a diagram carries](#what-a-diagram-carries), including whether it is [closed downward](#closed-downward), which decides whether it can be deleted. `expand(seed, "down")` with `part_integrity="cascade"` returns a diagram that is closed downward; with `"enforce"`, it returns one that is closed downward unless the expansion [excluded](#enforce-excludes-instead-of-lifting) part of an entity instance.

| `direction` | Rows | Used for |
|---|---|---|
| `"down"` | `D(S)`: the seed rows and every row that depends on them | delete, impact analysis |
| `"up"` | `U(S)`: the seed rows and every row they depend on | the inputs of `make()`, lineage |
| `"both"` | `U(D(S))`: a region around the seed that stands on its own | export |

`S` is the set of rows the seed selects. `D`, `U`, and `U(D(S))` are defined under [Closures](#closures).

```python
# Every row that depends on subject 1, by table
dj.Diagram.expand(Subject & {"subject_id": 1}, "down").counts()

# Everything a selected session was derived from
dj.Diagram.expand(Session & {"subject_id": 1, "session_id": 2}, "up")[Subject]
```

### `Diagram.cascade()` (class method)

```python
dj.Diagram.cascade(table_expr, part_integrity="enforce")
```

An alias of `expand(table_expr, "down", part_integrity=part_integrity)`, with `"enforce"` as its default. It is the preview of `(table_expr).delete(part_integrity=...)`: it loads every schema downstream of the seed and holds the rows the delete would remove. With `"cascade"`, the diagram it returns is closed downward and can be [deleted](#deleting-a-diagram) itself; with `"enforce"`, it can be deleted unless it excluded part of an entity instance.

| Parameter | Type | Default | Description |
|-----------|------|---------|-------------|
| `table_expr` | QueryExpression | — | The seed, e.g. `Session & {"subject_id": 1}` |
| `part_integrity` | str | `"enforce"` | Master-part integrity policy |

| `part_integrity` | Rows | Closed downward |
|---|---|---|
| `"cascade"` | `D(S)`, the same rows as `expand(table_expr, "down")` | Yes |
| `"enforce"` (default) | `D1(S)`: the rows reached through foreign keys alone, without lifting a part row to its master | Yes if the expansion excluded nothing, that is, if `D1(S) = D(S)`; otherwise no, and the diagram is a preview only |
| `"ignore"` | `D1(S)`, the same rows as `"enforce"` | No: the diagram is a preview only. `Table.delete(part_integrity="ignore")` deletes these rows, and the diagram's own `delete()` raises |

Neither `"enforce"` nor `"ignore"` raises while the diagram is built or previewed. `part_integrity` accepts only `"enforce"`, `"ignore"`, or `"cascade"`; any other value raises `ValueError`. The [Cascade Specification](cascade.md) covers the delete itself.

#### `enforce` excludes instead of lifting

Where `"cascade"` reaches a row of an owned part and lifts it to its master, taking the master's whole entity instance, `"enforce"` does not lift. It keeps the part row and **excludes** what the lift would have added: the master row, its other part rows, and the rows that depend on them. The excluded rows are `D(S) \ D1(S)`. They are empty exactly when `D1(S)` holds the master row of each owned part row in it ([T7](#derived-results)), and then the diagram holds the same rows as with `"cascade"`. Its nodes can still differ: the `D1` node set has no group step, so a master table that `"cascade"` adds as a node only through a lift, and the tables below it that it reaches only that way, are not nodes with `"enforce"`. With nothing excluded they hold no rows under `"cascade"`, so the rows agree, but `d[Master]` raises on the `"enforce"` diagram, and its `counts()` and iteration leave out the zero-row entries that the `"cascade"` diagram shows.

If the expansion excluded anything, the diagram is not closed downward, and its `delete()` raises `DataJointError` before deleting anything. The message names each part table and the master whose instance was excluded, with the number of master rows, and suggests `part_integrity="cascade"` or a delete from the master. Whether anything was excluded depends on the rows, so `expand()` reads, while it builds the diagram, the keys it needs to decide. For each owned part table that is the seed or that it reaches through a reference other than its owning chain, it compares the part rows it holds with the master rows it holds: the master rows of the master's node, or none when the master table is not one of its nodes, as in [G1](traversal-shapes.md#g1-part-to-master-lift) and [G5](traversal-shapes.md#g5-merge-table). Every part row's master exists in the database, by its foreign key; what decides is whether the diagram holds it. A part table it reaches only through its owning chain from its master is not compared, because its rows all belong to master rows it holds. `delete()` verifies the decision again inside its transaction ([Deleting a diagram](#deleting-a-diagram)).

!!! version-changed "Changed in 2.3.7"
    `Diagram.cascade()` checks `part_integrity="enforce"` itself. Through 2.3.6, the preview never raised this error; only `Table.delete()` checked, after deleting.

!!! version-changed "Changed in 2.4"
    - `cascade()` is an alias of `expand(table_expr, "down", part_integrity=...)`. Through 2.3.7, it had its own propagation.
    - With `"enforce"`, `cascade()` and `expand()` never raise: a cascade that would lift a part row to its master excludes that master's instance, and the diagram is then not closed downward, so its `delete()` raises. Through 2.3.7, `cascade()` raised `DataJointError` ("Attempt to delete part table ... before its master ...") while the diagram was built. `Table.delete(part_integrity="enforce")` still raises before deleting anything.
    - The `"enforce"` decision applies only to [owned parts](#owned-parts-and-entity-instances).
    - The preview is symbolic. Through 2.3.7, `cascade()` read the keys of every lifted master, and of every seed restricted by a subquery, while it was built. From 2.4 it reads rows while it is built only for [iterating groups](#iterating-groups), `dj.Top` seeds, and, with `"enforce"`, the keys that decide whether it excluded anything; a delete [materializes](#materialization-at-delete-time) the rest inside its transaction.

    Kept from 2.3.5: with `"cascade"`, a master joins the delete only if one of its part rows did ([#1591](https://github.com/datajoint/datajoint-python/issues/1591)).

```python
# Preview the impact of a delete across all loaded schemas
dj.Diagram.cascade(Session & {"subject_id": 1}).counts()
```

### `Diagram.trace()` (class method)

```python
dj.Diagram.trace(table_expr)
```

An alias of `expand(table_expr, "up")`: the rows `table_expr` depends on, `U(S)`. It loads every schema upstream of the seed. A trace is not closed downward, so its `delete()` raises. The [Upstream Trace Specification](trace.md) covers its use and `self.upstream`, the per-`make()` read surface built on the same traversal.

```python
trace = dj.Diagram.trace(MyChild & key)
trace[Session].fetch1("session_date")
```

!!! version-changed "Changed in 2.4"
    - `trace()` is an alias of `expand(table_expr, "up")`. Through 2.3.7, it had its own propagation.
    - A trace includes all parts of every master it reaches, and the ancestors of those parts ([#1481](https://github.com/datajoint/datajoint-python/issues/1481)). In 2.3 it included a part only if the part lay on a foreign-key path to the seed.

### Indexing: `d[T]`

```python
d[Session]                  # a Table class or instance
d["Session"]                # a class name, or a full table name
```

Returns table `T` restricted to the rows its node holds, on any diagram:

- for a class or an instance, an instance of that class, `Session() & condition`, so the class's methods and part-table attributes keep working;
- for a string, the user's class when the diagram's context resolves the name, and otherwise a `FreeTable`.

The condition names exactly `T`'s primary key, so the result can be restricted further, fetched, or used as a new seed. A node with no restriction returns `T()`, all its rows. Indexing raises `DataJointError` if `T` is not a node of the diagram. A node can hold zero rows; indexing it returns an empty expression.

!!! version-changed "Changed in 2.4"
    A class key returns an instance of the user's class, `T() & condition`. Through 2.3.7, it returned a `FreeTable`, and indexing worked only on diagrams returned by `trace()`.

### `counts()`

```python
diag.counts()
```

Returns the number of rows each node holds, without modifying data, on any diagram. A node with no restriction counts all rows of its table. All nodes are counted in one query.

**Returns:** `dict[str, int]` — full table name to row count, with one entry for every node. Nodes with no rows map to 0.

On a diagram restricted with the deprecated `restrict()`, `counts()` keeps its 2.3.7 behavior and counts only the restricted tables.

```python
counts = dj.Diagram.cascade(Session & {"subject_id": 1}).counts()
# {'`lab`.`session`': 3, '`lab`.`trial`': 45, '`lab`.`processed_data`': 45}
```

!!! version-changed "Changed in 2.4"
    - All nodes are counted in one query. Through 2.3.7, `counts()` ran one query per node.
    - `counts()` applies to every diagram and counts every node. Through 2.3.7, it raised on a diagram with no restriction, such as `dj.Diagram(schema)`, and left out the nodes that held no restriction, such as those added by `+ n`, `+ Table`, or the right operand of `+`.

### `prune()`

```python
diag.prune()
```

Removes the nodes that hold zero rows from the diagram. No table or data is modified; `prune()` queries the database for the counts. A node with no restriction is removed when its table is empty. After the deprecated `restrict()`, it removes the tables whose restricted query selects no rows; the underlying graph is kept, so later `restrict()` calls can still seed at any table of the diagram.

**Returns:** a new `Diagram` without the empty nodes. The result is not [closed downward](#closed-downward), so its `delete()` raises: a delete must keep every table it can reach, because a table that is empty when the diagram is built can gain rows before the delete runs.

!!! version-changed "Changed in 2.4"
    `prune()` applies to every diagram, including those returned by `cascade()` and `trace()`, and a pruned diagram cannot be deleted. Through 2.3.7, it raised on any diagram returned by `cascade()` or `trace()`.

```python
# Export region around one subject, without empty tables
region = dj.Diagram.expand(Subject & {"subject_id": 1}, "both").prune()
region.counts()
region             # display the region
```

### Iteration

Diagrams support iteration in topological order:

| Method | Order | Use Case |
|--------|-------|----------|
| `for ft in diagram` | Parents first | Data export, inspection |
| `for ft in reversed(diagram)` | Leaves first | Cascade delete, drop |

Each iteration yields a `FreeTable` restricted to the node's rows, once for each node. The order keeps each owned part right after its master ([T8](#derived-results)).

`Table.delete()` and `Table.drop()` use `reversed(diagram)` internally to make changes in an order the database accepts.

### `restrict()`

!!! version-deprecated "Deprecated in 2.4, removed in 3.0"
    `Diagram.restrict()` emits a `DeprecationWarning`. Its behavior is frozen, apart from the one change noted under its constraints. Use `Diagram.expand()`; see [Retiring `restrict`](#retiring-restrict) for the migration.

```python
diag.restrict(table_expr)
```

Restricts a full diagram for export: the restriction propagates downstream, and where several restricted ancestors meet, a row is kept only if it matches all of them (AND). The full diagram is preserved, including ancestors and unrelated tables, so `restrict()` can be chained from other seeds.

| Parameter | Type | Default | Description |
|-----------|------|---------|-------------|
| `table_expr` | QueryExpression | — | A restricted table expression |

**Returns:** a new `Diagram` with the restriction applied. The graph is not trimmed.

**Constraints:**

- Chainable: each call adds the conditions of another seed, and the conditions that meet at a table combine with AND.
- Cannot be called on a diagram whose nodes hold rows from `cascade()`, `trace()`, or `expand()`, directly or through `+` and `*`.
- The result is not [closed downward](#closed-downward), so its `delete()` raises.
- `table_expr.full_table_name` must be a node of the diagram.

!!! version-changed "Changed in 2.4"
    Apart from the warning, the one change is the second constraint: it now covers a diagram that holds rows of an expansion through `+` or `*`, such as `dj.Diagram(schema) + dj.Diagram.cascade(seed)`. Through 2.3.7, `+` dropped the right operand's restrictions, so `restrict()` accepted that diagram.

```python
# Chain restrictions from two seeds (AND where they meet)
restricted = (
    dj.Diagram(schema)
    .restrict(Subject & {"species": "mouse"})
    .restrict(Session & "session_date > '2024-01-01'")
)
```

### Unloaded schemas

`expand()`, `cascade()`, and `trace()` first load every schema reachable through foreign keys in the direction of travel, including schemas the current process has not activated ([X1](traversal-shapes.md#x1-unloaded-downstream-schema)). For `"both"`, the schemas downstream of the seed are loaded first, and then the schemas upstream of every table they hold. A table the connection cannot see, for lack of privileges, cannot be loaded. If a delete then fails with a foreign-key error, DataJoint names the two likely causes: a downstream table the connection cannot see, or a row inserted concurrently.

---

## Traversal specification

!!! version-added "New in 2.4"
    This section is the normative definition of `Diagram.expand()`, `cascade()`, `trace()`, and `self.upstream`. The test suite checks the engine against an executable copy of these definitions, and the [Traversal Shape Catalog](traversal-shapes.md) works through one example per schema shape.

The definitions are about rows. The computation is about tables and restrictions, and must select the same rows.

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

#### Owned parts and entity instances

A part is **owned** by its master if a foreign key in the part's primary key references the master, or references an owned part of the same master. The references may rename attributes. A foreign key in the primary key cannot be NULL, so every row of an owned part references a row at each step of this **owning chain**. A master and its owned parts form the master's **group**.

The **owning attributes** of an owned part are the part's attributes that its owning chain maps onto the master's primary key:

- for `-> master` in the primary key, the master's own key attributes;
- for `-> master.proj(m_id="master_id")`, the attribute `m_id`;
- for a reference to an owned part, the attributes that the reference maps onto that part's owning attributes ([G7](traversal-shapes.md#g7-owned-part-of-part-with-renamed-attributes)).

A part can have several owning chains, and they can map the master's key onto different attributes. Its owning attributes then come from:

1. an owning chain with no renamed reference in it, which maps the master's key onto the master's own attribute names: `-> master`, or a reference to an owned part that is itself owned this way, if it has one;
2. otherwise, the owning reference whose attributes come first in the part's heading, which follows the order of the definition.

Owning chains of the first kind all map the master's key onto the same attributes, so they never disagree with each other.

The other owning chains remain ordinary references. They make the group an [iterating group](#iterating-groups).

For a row `r` of an owned part:

- `master(r)` is the master row whose primary key equals `r`'s owning attributes;
- `inst(r)`, the **entity instance** of `r`, is `master(r)` together with every row of every owned part of the same master whose owning attributes have the same values.

For a master row `m`, `inst(m)` is `m` together with the rows of its owned parts whose owning attributes equal `m`'s key. For any other row `r`, `inst(r) = {r}`. Entity instances never overlap: each owned part row belongs to exactly one.

A part that is not owned is refused at declaration (see [Schema rules](#schema-rules-at-declaration)). One declared before 2.4 loads with a warning and is a plain table in traversal, in `topo_sort`, and for `"enforce"`, which never excludes on its account: it has no master and no entity instance ([G6](traversal-shapes.md#g6-a-part-its-master-does-not-own)).

#### Row relations

For a row `r`:

- `child(r) = {c : ref_e(c) = r for some foreign key e}` — the rows that reference `r`;
- `parent(r) = {ref_e(r) : e a foreign key of r's table, ref_e(r) defined}` — the rows `r` references;
- `inst(r)` — its entity instance, above;
- `down(r) = child(r) ∪ inst(r)`;
- `up(r) = parent(r) ∪ inst(r)`.

`up` is exactly the converse of `down`: `y ∈ down(x)` if and only if `x ∈ up(y)`. `parent` is the converse of `child`, and sharing an entity instance is symmetric.

### Closures

A set of rows `X` is **closed downward** if, with each of its rows `r`, it contains `child(r)` and `inst(r)`. It is **closed upward** if, with each `r`, it contains `parent(r)` and `inst(r)`.

Let `S` be the set of rows the seed selects. Then:

- the **downward closure** `D(S)` is the smallest set closed downward that contains `S`;
- the **upward closure** `U(S)` is the smallest set closed upward that contains `S`;
- `D1(S)` is the smallest set that contains `S` and, with each of its rows, all of `child(r)`, with no entity-instance step.

Each exists, because an intersection of sets closed downward (or upward) is closed downward (or upward). Each is computed by starting from `S` and adding `down` (or `up`, or `child`) neighbors until nothing new appears; in mathematical terms it is the *least fixed point* of that step. Every closure here is finite because the database is.

| Call | Rows |
|---|---|
| `expand(seed, "down")` | `D(S)` |
| `expand(seed, "up")` | `U(S)` |
| `expand(seed, "both")` | `U(D(S))`, the upward closure of the downward closure |

**Why `both` is `U(D(S))`.** An export region must stand on its own: every foreign key in it must resolve inside it, and every entity instance in it must be whole. `U(D(S))` is the smallest such region that contains everything that depends on `S` (T6). The other two combinations fail:

- `D(U(S))` adds every descendant of every ancestor. For a seed under a shared lookup table, that is most of the database.
- `D(S) ∪ U(S)` misses the other parents of the descendants. In [S5](traversal-shapes.md#s5-parallel-foreign-keys), exporting neuron 1 this way would carry synapse (3, 1) without neuron 3.

### Operations

#### Delete

`Table.delete()` removes `D(S)` in **one transaction**, or, with `part_integrity="ignore"`, `D1(S)`; with `"enforce"`, it removes `D(S)` or, when that would split an entity instance, nothing. Its preview, `Diagram.cascade()` with the same `part_integrity`, holds the rows it removes, except when an `"enforce"` delete refuses: the preview then holds `D1(S)` and is not closed downward, and the delete removes nothing. A diagram that is [closed downward](#closed-downward), such as a cascade with `"cascade"`, a cascade with `"enforce"` that excluded nothing, or a `+` or `*` of such cascades, is deleted by its own [`delete()`](#deleting-a-diagram).

| `part_integrity` | Deletes |
|---|---|
| `"cascade"` | `D(S)` |
| `"ignore"` | `D1(S)`. A part row can be deleted while its master and sibling part rows stay. |
| `"enforce"` (default) | `D1(S)`, if it is **lift-closed**: it contains `master(r)` for every owned part row `r` in it. Otherwise the expansion [excluded](#enforce-excludes-instead-of-lifting) the rest of an entity instance, the diagram is not closed downward, and `Diagram.delete()` and `Table.delete()` raise before deleting anything, naming a part table and its master. Building and previewing the diagram do not raise. |

By T7, `enforce` deletes `D(S)` when the entity-instance step would add nothing to `D1(S)`, and refuses otherwise. `"cascade"` and `"enforce"` therefore never split an entity instance, also when other sessions insert rows during the delete ([Concurrency](#concurrency)); `"ignore"` can, and the caller is responsible for the consequences.

**`"enforce"` and `"ignore"` hold the same rows.** Both expand by `child` steps alone, so both hold `D1(S)` for every seed and every database state; `"enforce"` excludes exactly the rows `D(S) \ D1(S)` that `"ignore"` also leaves out. They differ in what the diagram carries and in what building it costs: a cascade with `"enforce"` is closed downward when `D1(S) = D(S)`, which it decides by reading rows while it is built ([Limitations](cascade.md#limitations)), and a cascade with `"ignore"` reads nothing and is never closed downward. So they differ as deletes, and as previews only in that cost: `Table.delete(part_integrity="enforce")` refuses when `D1(S) ≠ D(S)`, and `Table.delete(part_integrity="ignore")` deletes `D1(S)` regardless. When `D1(S) = D(S)`, all three modes hold the same rows.

#### Trace

`Diagram.trace(seed)` selects `U(S)`.

#### Export

`expand(seed, "both")` selects `U(D(S))`.

#### `self.upstream`

`make(key)` runs before the row for `key` is inserted, so `self & key` selects nothing, and `U(∅) = ∅`. `self.upstream` therefore starts from the rows the new row will reference through its primary key. For a table `T` and a key `k`, let `S_k` be, for each foreign key `e` in `T`'s primary key, the row of its parent `P_e` whose primary key equals `k`'s values renamed through `attr_map_e`. These rows are known before `make()` runs, and by the key source they exist. Then

```
self.upstream = U(S_k)
```

the upward closure of the primary-key parents' rows. By T2 it is the union of `expand(P_e & relabel_e(k), "up")` over those foreign keys. It includes the parts of every ancestor master and the tables reached through those parts ([G5](traversal-shapes.md#g5-merge-table)), and the whole entity instance of a parent row that is a part row.

`self.upstream[X]` is defined for every table `X` in the table-level reach of `U(S_k)`: the upward [node set](#the-table-level-node-set) of the parents' tables. Other tables raise `DataJointError`, including:

- `T`'s own table and parts, which `make()` writes and does not read;
- tables reached only through `T`'s secondary foreign keys, or through its parts' references to tables other than `T` and its parts, and the tables above them. These are *made references*: `make()` chooses their values. Such a table is read by its declared key, `(X & {...}).fetch1()`, and the row it returns is the row the new row references. The error message says so.

!!! version-changed "Changed in 2.4"
    In 2.3, `self.upstream` was `Diagram.trace(self & key)`. It returned the parents only because the engine copied the key's condition upward, which is not sound for other seeds (see [R1](#r1-the-edge-rule)). In 2.4 it also serves the parts of ancestor masters and the tables reached through them.

### Derived results

Each result below follows from the definitions and is checked by the test suite.

**T1, closure.** `D`, `U`, and `D1` are *extensive* (`X(S) ⊇ S`), *monotone* (`A ⊆ B` implies `X(A) ⊆ X(B)`), and *idempotent* (`X(X(S)) = X(S)`).

Every closure under a relation has these properties: the result contains `S` by construction, a larger starting set reaches at least the same rows, and a set that is already closed gains nothing from closing it again.

**T2, additivity.** `X(A ∪ B) = X(A) ∪ X(B)` for `X` = `D`, `U`, `D1`, and for `both`.

Each step adds the neighbors of a single row, so a row is in `X(S)` exactly when a chain of steps leads to it from one row of `S`, and that is the case for `A ∪ B` exactly when it is the case for `A` or for `B`. For `both`, `U(D(A ∪ B)) = U(D(A) ∪ D(B)) = U(D(A)) ∪ U(D(B))`. So several seeds give the union of their expansions: the traversal never intersects the rows that reach a table along different paths, `expand(a, "down") + expand(b, "down")` holds `D(S_a ∪ S_b)`, and `self.upstream` is a union over the parents.

**T3, duality.** `y ∈ D({x})` if and only if `x ∈ U({y})`.

A chain of `down` steps from `x` to `y`, read backwards, is a chain of `up` steps from `y` to `x`, because `up` is the converse of `down`. So deleting `x` deletes exactly the rows whose upstream contains `x`. Because a delete lifts part rows to their master, a trace must include the parts of an ancestor master, and their ancestors ([#1481](https://github.com/datajoint/datajoint-python/issues/1481); [G5](traversal-shapes.md#g5-merge-table)). `ignore`'s `D1` is likewise dual to a trace without the entity-instance step.

**T4, delete safety.** If the database satisfies P1, removing `D(S)` keeps P1 and removes each entity instance either whole or not at all (P2). `D(S)` is the smallest superset of `S` with both properties (P4).

`D(S)` contains every child of every row in it, so no remaining row references a removed one; and it contains the entity instance of every row in it, so no instance is split. The same argument holds for any set closed downward: removing it keeps P1 and P2. Conversely, a removed set `X ⊇ S` that keeps P1 must contain the children of its rows, and one that keeps instances whole must contain their instances. Such an `X` is closed downward and so contains `D(S)`.

**T5, read boundary.** `U(S)` stands on its own: every foreign key of its rows resolves inside it, and every entity instance in it is whole. It is the smallest superset of `S` with that property, and so the set of rows `S` depends on (P3).

The argument is T4's with `parent` in place of `child`.

**T6, `both`.** `U(D(S))` contains `D(S)` and is closed upward, so it stands on its own. It is the smallest set with these properties that contains `D(S)`. `both` is extensive and monotone but not idempotent.

`U(D(S))` is `U` of `D(S)`, so T5 applies to it with `D(S)` as the seed. For non-idempotence, take a table `A` with two child tables `B` and `C`, and a row `a` with one child `b` in `B` and one child `c` in `C`. With `S = {b}`, `both(S) = U({b}) = {a, b}`, and `both({a, b}) = U({a, b, c}) = {a, b, c}`: the second application picks up `a`'s other descendant.

**T7, enforce.** `D1(S)` is lift-closed if and only if `D1(S) = D(S)`. More generally, a set closed under `child` is closed downward if and only if it is lift-closed.

Every row of an owned part can be reached from its master row by `child` steps along the owning chain its owning attributes come from: each reference in that chain lies in a primary key, so it is never NULL, and it maps owning attributes onto owning attributes, so it stays in the same entity instance. So if a set closed under `child`, such as `D1(S)`, contains the master of each of its part rows, it contains the whole instance of each of its rows and is closed downward; for `D1(S)`, it then contains `D(S)`, and so equals it. Conversely, a set closed downward is closed under `inst`, so it is lift-closed. So a cascade with `"enforce"` excludes nothing exactly when `D1(S)` is lift-closed, and then holds `D(S)`.

**T8, ordering.** `topo_sort` succeeds if and only if the graph of groups `Q` is acyclic. The **graph of groups** `Q` is the table-level foreign-key graph with each master and its owned parts merged into a single node; a part that is not owned stays a node of its own.

`topo_sort` keeps each owned part right after its master, so it sorts the table graph after adding, for each owned part, an edge from each of the part's parents outside its group to its master. The master reaches each owned part along its owning chain, so a cycle in `Q` becomes a cycle in that graph. Conversely, a cycle in that graph cannot stay inside one group, because foreign keys between tables never form a cycle, so it maps to a cycle in `Q`.

**T9, combination.** If `A` and `B` are closed downward, so are `A ∪ B` and `A ∩ B`. The same holds for sets closed upward.

Take a row `x` of `A ∩ B` and a row `y` in `down(x)`. `A` is closed downward, so `y ∈ A`; `B` is too, so `y ∈ B`; so `y ∈ A ∩ B`. For `A ∪ B`, `x` is in `A` or in `B`, and `y` is in the same one. The argument for sets closed upward is the same with `up` in place of `down`. Hence, for diagrams that are closed downward:

- `cascade(a) + cascade(b)` holds `D(S_a) ∪ D(S_b)`, which is `D(S_a ∪ S_b)` by T2: the rows a delete of both seeds removes.
- `cascade(a) * cascade(b)` holds `D(S_a) ∩ D(S_b)`, the rows that depend on both seeds. It is closed downward, so removing it keeps P1 and P2 (T4).
- A cascade with `"enforce"` is closed downward only when it excluded nothing. It then holds `D1(S) = D(S)` (T7), and combines like a cascade with `"cascade"`.

These results assume that both operands are evaluated against the same database state. For the most part they are: `counts()`, `d[T]`, and `delete()` evaluate the restrictions of both operands together, in one query or one transaction. The exceptions are the keys read while a diagram is built: those of `dj.Top` seeds and the master keys of [iterating groups](#iterating-groups). They reflect the database when each operand was built, so a change in between, such as a row inserted into an iterating group's chain, can leave the combined rows short of closed downward when `delete()` runs, as it can for a single cascade. Such a delete fails on a foreign key, and the transaction rolls back ([Concurrency](#concurrency)). The decision of a cascade with `"enforce"` that it excluded nothing also reflects the database when it was built, so `delete()` runs the same comparison again inside its transaction, for that cascade on its own ([Deleting a diagram](#deleting-a-diagram)).

`D1(S)`, the rows of a cascade with `"enforce"` or `"ignore"`, is closed under `child` but need not be closed under `inst`: it can hold a part row without its master. It is closed downward exactly when it is lift-closed (T7). With `"enforce"`, the library decides this when it builds the diagram, and the diagram is closed downward when the answer is yes. With `"ignore"`, it does not decide, so a diagram built with `"ignore"` is not [closed downward](#closed-downward) as a diagram, and neither is a combination that includes it.

### Schema rules at declaration

The declaration of a part table is checked before any table is created. Two rules apply.

1. **A part must be owned.** It must reference its master in its primary key, directly or through owned sibling parts, possibly under renamed attributes. A part that references its master only through a secondary or nullable foreign key, or not at all, or only through a part that is not owned, is refused with `DataJointError` ([G6](traversal-shapes.md#g6-a-part-its-master-does-not-own)).
2. **The graph of groups stays acyclic.** An owned part may reference its master, an owned part of the same master, or a table that does not depend on its master, with groups taken whole. A reference to any other table would make the group its own ancestor, and the declaration is refused with a message that names the part, the parent, and the cycle ([#1619](https://github.com/datajoint/datajoint-python/issues/1619); [X2](traversal-shapes.md#x2-group-cycle-refused-at-declaration)).

The following are **allowed**, and make the group an [iterating group](#iterating-groups):

- a part's second reference to its own master, renamed, which points to another row of the master table, such as `-> master.proj(other_session="session_id")` ([G3](traversal-shapes.md#g3-a-second-renamed-foreign-key-to-its-own-master));
- a renamed reference from one part to a sibling part that points into another entity instance ([G4](traversal-shapes.md#g4-renamed-sibling-foreign-key-chained-across-three-instances));
- owning chains that map the master's key onto different attributes of the part. The [tie-break](#owned-parts-and-entity-instances) chooses the owning attributes.

Tables declared before 2.4 that break a rule are not refused when they load:

- a part that is not owned loads with a warning, once per table and process, and is traversed as a plain table;
- a schema whose graph of groups has a cycle loads with a warning. `expand()`, `cascade()`, `trace()`, `delete()`, and `drop()` raise `DataJointError`, naming the cycle, only when the tables they reach include it. `schema.drop()` is a drop of every table in the schema and raises the same way. Drawing the diagram and listing the schema's tables do not raise: they order the tables of the cycle by name.

!!! version-changed "Changed in 2.4"
    Ownership decides which parts belong to a master's group ([#1619](https://github.com/datajoint/datajoint-python/issues/1619)). In 2.3, every part was grouped with its master by its table name, and a part that its master does not own was accepted. A part its master does not own, declared before 2.4, no longer brings its master into a delete with `part_integrity="cascade"`, and `"enforce"` never excludes on its account.

### Computation

The engine computes the rows above as restrictions on tables, without reading the rows, except where noted. In the formulas below, a projection `.proj(...)` keeps only the attributes it lists, renamed as shown, so no other attribute of the source takes part in the match. `R(T)` is the restriction a node `T` holds.

#### The table-level node set

The nodes of an expanded diagram are the tables that can hold rows of the expansion, whether or not they do for this seed:

- `down`: the seed's node in the [graph of groups](#derived-results) `Q` (its group, or the seed's table if it belongs to none) and that node's descendants in `Q`, each group taken whole: its master and all its owned parts. So they include the master of every owned part reached through a foreign key, and that master's descendants, such as `Review` in [G1](traversal-shapes.md#g1-part-to-master-lift) and `Report` in [G7](traversal-shapes.md#g7-owned-part-of-part-with-renamed-attributes);
- `up`: the seed's node in `Q` and its ancestors in `Q`, each group taken whole, so they include the parts of every ancestor master and the ancestors of those parts;
- `both`: the `up` node set of the `down` node set;
- `D1` (`expand(seed, "down")` or `cascade()`, with `"enforce"` or `"ignore"`): the `down` node set without the group step.

A node may hold zero rows.

#### R1, the edge rule

**Down.** Crossing a foreign key `e` from a restricted parent `P` to the child `C`, the child is restricted by the restricted parent, projected onto `P`'s primary key, with each key attribute renamed to its name in `C` through `attr_map_e`:

```
C & R(P).proj(<P's key attributes, renamed to their names in C>)
```

This is a row-value match on `e`'s attributes, so a child row with a NULL in any of them matches nothing, which is the MATCH SIMPLE rule.

**The copy shortcut.** A term of `R(P)` that is **literal keys** (a dict, a list of dicts, or the result of `.keys()`) may instead be applied to `C` unchanged, but only when every name in every key is an attribute of `e`, `e` is not renamed, and `e` is not nullable. Then each child row holds the same values under the same names as the parent row it references, and it references one, so the copied keys select exactly the children. A string condition or a query expression always crosses by restriction: it can name attributes the child holds for other reasons, or match on more attributes in the child than in the parent. [S3](traversal-shapes.md#s3-nullable-foreign-key-sharing-a-primary-key-column) shows the nullable case, [S4](traversal-shapes.md#s4-renamed-foreign-key) the renamed case, and [S7](traversal-shapes.md#s7-diamond-reached-through-a-secondary-foreign-key) a key on an attribute the child holds through a different parent.

!!! version-changed "Changed in 2.4"
    Only literal keys are copied. 2.3.7 also copies a string condition, such as `"subject_id = 2"`, across an unrenamed foreign key in the child's primary key that carries every attribute the condition names; from 2.4 such a condition crosses by restriction and selects the same rows.

    Kept from 2.3.5 and 2.3.7: through 2.3.4, the engine copied the compiled SQL predicate of any condition whose attributes were among the foreign key's, which deleted rows outside the cascade ([#1590](https://github.com/datajoint/datajoint-python/issues/1590), [#1591](https://github.com/datajoint/datajoint-python/issues/1591)). 2.3.5 limited copying as above, and 2.3.7 replaced seeds restricted by a subquery or by `dj.Top` with the keys they select ([#1610](https://github.com/datajoint/datajoint-python/issues/1610), [#1784](https://github.com/datajoint/datajoint-python/issues/1784)).

**Parallel foreign keys** combine with OR: a child row is reached if any of its foreign keys references a restricted row.

**Up.** Crossing `e` from a restricted child `C` to the parent `P` is always the restriction

```
P & R(C).proj(<e's attributes in C, renamed to their names in P>)
```

This selects the parent rows referenced by at least one restricted child row, and no parent through a child row whose `e` has a NULL column. A condition on the child is never copied to the parent: it describes child rows, and copied to the parent it would select parents that no restricted child references ([S2](traversal-shapes.md#s2-secondary-foreign-key), [S3](traversal-shapes.md#s3-nullable-foreign-key-sharing-a-primary-key-column)).

The one shortcut upward applies to keys the engine read from the child table itself, while building or running the traversal: the keys that replace a `dj.Top` seed, the master keys read for an [iterating group](#iterating-groups), and keys [materialized](#materialization-at-delete-time) for a delete. Such keys that include every attribute of `e` may be relabeled through `attr_map_e`: they name existing child rows, so the relabeled keys name exactly the referenced parents. Every key that comes from the seed crosses upward by restriction, including the result of `.keys()`: the engine cannot tell it from a key dict written by hand, which may name rows that do not exist ([K5](traversal-shapes.md#k5-empty-seeds)).

#### R2, the master lift

For a master `M` and an owned part `Pi` with owning attributes `o1, o2, …` that map onto `M`'s key attributes `m1, m2, …`:

- **lift:** `M & R(Pi).proj(m1="o1", m2="o2", …)` — the masters of the restricted part rows. For a part owned through `-> master`, the owning attributes are the master's own key attributes, and this is `M & R(Pi).proj(m1, m2, …)`, projected onto them.
- **re-expand:** `Pi & R(M).proj(o1="m1", o2="m2", …)` — every part row of the restricted masters.

Every owned part row holds its owning attributes, so the lift is one step, with no walk along the foreign keys between parts ([G2](traversal-shapes.md#g2-part-of-part-with-two-chains), [G7](traversal-shapes.md#g7-owned-part-of-part-with-renamed-attributes)). The lift uses the owning attributes only; a part's other references to its master are crossed by R1 ([G3](traversal-shapes.md#g3-a-second-renamed-foreign-key-to-its-own-master)). The lift is existential: a master joins only if at least one of its part rows did ([G1](traversal-shapes.md#g1-part-to-master-lift)).

#### One pass over the graph of groups

Because `Q` is acyclic (T8), the engine visits each node of `Q` once: in topological order for `down`, and in reverse order for `up`.

- A **plain table** `T` gets `R(T)` = its seed ∪ R1 from each restricted neighbor on the incoming side (its parents for `down`, its children for `up`).
- A **group** with master `M` gets `R(M)` = the seed on `M` ∪ R1 into `M` ∪ the lift of (R1 into each part ∪ the seed on each part). Then each part `Pi` gets the re-expansion of `R(M)`.

`up` is the same pass with every edge reversed. A group that is not iterating is exact in one step: every foreign key inside it maps owning attributes onto owning attributes, so steps inside the group never leave the entity instances already in `R(M)`. The pass as a whole is exact because every neighbor on the incoming side is final before it is used.

`both` is the `up` pass seeded, table by table, with the `down` pass's restrictions (T2).

#### Iterating groups

A group is **iterating** when some foreign key between two of its tables does not map the referencing table's owning attributes onto the referenced table's owning attributes (for the master, its primary key). Such a reference can leave the entity instance: it links one instance of the group to another. The engine detects it from `attr_map` when the dependency graph loads. The cases are the three allowed by the [schema rules](#schema-rules-at-declaration):

- in [G3](traversal-shapes.md#g3-a-second-renamed-foreign-key-to-its-own-master), a part references another row of its own master through `other_session`;
- in [G4](traversal-shapes.md#g4-renamed-sibling-foreign-key-chained-across-three-instances), a `Carry` row of run 2 references a `Step` row of run 1 through `prev_run`, which is not an owning attribute of `Carry`;
- a part with a second owning chain that maps the master's key onto attributes other than its owning attributes.

An iterating group is closed by a **local fixpoint**: the engine repeats the group step, crossing the group's internal references by R1 and lifting and re-expanding, until the master keys stop growing. The rows are the same as the definitions give; only the number of steps differs. To know when to stop, the engine reads the group's master keys when the diagram is built. Apart from the keys of a `dj.Top` seed ([Seeds](#seeds)), this is the only step of a traversal that reads rows before a delete, and it happens only for iterating groups. Every other group takes the one exact pass.

#### Seeds

- A seed is one table with any restriction. The restriction may use other tables, for example a subquery on a descendant ([K1](traversal-shapes.md#k1-seed-restricted-by-a-descendant)) or on the seed's own table ([K2](traversal-shapes.md#k2-self-referencing-seed)).
- A projection of one restricted table, with or without renamed attributes, is accepted and stands for the rows of that table it selects. Joins, aggregations, unions, and `dj.U` expressions are refused as seeds; they can appear inside the restriction.
- A `dj.Top` seed is first replaced by the primary keys it selects ([K4](traversal-shapes.md#k4-djtop-seed)).
- A dict that names none of the table's attributes means all rows, as in any restriction ([Query Algebra §2.4](query-algebra.md#24-dictionary-conditions)). As a seed, it raises a warning ([K6](traversal-shapes.md#k6-unrestricted-seed)).
- The seed's rows are the rows the database selects for the seed expression: the engine builds the seed's node from the seed expression's own SQL, not by applying its conditions again to another copy of the table, and it does not rewrite the seed's conditions. A complement such as `Session - Flag` selects what its compiled form selects ([K3](traversal-shapes.md#k3-seed-kinds-give-the-same-rows)).
- Literal keys and live conditions give the same rows ([K3](traversal-shapes.md#k3-seed-kinds-give-the-same-rows)).

#### The plan

The engine first builds a **plan**: an intermediate form, not SQL. Its nodes are `Seed`, `Cross(foreign key, direction)` for R1, `Lift(part)` and `Reexpand(part)` for R2, `Union`, `GroupStep`, the local fixpoint of an iterating group, and `Intersect`. `Union` and `Intersect` also combine, node by node, the restrictions of two diagrams under `+` and `*`. Each table's restriction is defined once, and other nodes refer to it by a handle; compiled SQL is not copied from one restriction into another. The plan compiles to SQL for the database, and it can also be evaluated against rows held in memory, which is how the test suite compares it with the definitions above.

#### Materialization at delete time

Traversal and preview (`counts()`, iteration, `d[T]`) stay symbolic, apart from iterating groups and `dj.Top` seeds. A delete needs more, because it deletes table by table, leaves first: a restriction that reads a table emptied earlier in the same delete would match nothing, and its rows would stay behind ([#1496](https://github.com/datajoint/datajoint-python/issues/1496)).

Before the first DELETE, inside the delete's transaction, the engine therefore **materializes** each node whose own terms read a table deleted no later than the node itself, replacing its restriction by the keys it selects:

- every lifted master, because a part is deleted before its master;
- every seed whose restriction reads another table or its own table, through a subquery or a query expression ([K1](traversal-shapes.md#k1-seed-restricted-by-a-descendant), [K2](traversal-shapes.md#k2-self-referencing-seed));
- for each expansion with `part_integrity="enforce"`, the master rows it holds of every master whose parts the [verification](#deleting-a-diagram) compares, that is, owned parts that are the seed or that the expansion reaches through a reference other than their owning chain. A master that is not one of the expansion's nodes holds no rows and has nothing to materialize. The verification then compares the expansion's part rows with these keys, and those parts are deleted as the re-expansion of their master's restriction, which these keys are part of ([Concurrency](#concurrency)).

The terms a node inherits through R1 from a parent are safe: the parent is deleted after its children, so it still holds its rows. A master reached only through R1 therefore stays symbolic. Materialized keys are held on the database server where it allows, and otherwise applied in chunks. The rows deleted are the rows the preview holds, unless the data change in between.

#### Concurrency

- With `"cascade"` and `"enforce"`, each owned part is deleted as the re-expansion of its master's restriction, never by the terms it reached on its own. That restriction is materialized when it holds a lift (`"cascade"`) or when the verification of an `"enforce"` expansion compares the master's parts; otherwise it inherits its terms from parents that are deleted after it. So a part row that another session inserts during the delete is deleted only together with its master:
    - if the part row's master is not being deleted, the row stays; if it references a row that is being deleted, that row's DELETE fails on its foreign key (`ON DELETE RESTRICT`);
    - if its master is being deleted and the part DELETE has already run, the master's DELETE fails on the part's foreign key.

    Either way the transaction rolls back, and no entity instance is split.
- The foreign-key error message names concurrent inserts and tables the connection cannot see as the likely causes.
- For each `"enforce"` expansion it holds, `delete()` verifies before any DELETE, against the materialized master keys, that the expansion still holds the master row of each owned part row it compared ([Deleting a diagram](#deleting-a-diagram)). A part row inserted since the diagram was built can make it fail; `delete()` then rolls back and raises. When it passes, the rows are closed downward at that moment, by T7; the rule above keeps them so until the commit.

### Expanded diagrams

A diagram returned by `expand()`, `cascade()`, or `trace()` is an **expanded diagram**. `cascade(seed, part_integrity="enforce")` is an alias of `expand(seed, "down", part_integrity=part_integrity)` with its own default, so `cascade(seed)` is `expand(seed, "down", part_integrity="enforce")`, not `expand(seed, "down")`. `trace(seed)` is an alias of `expand(seed, "up")`.

The direction is an argument of the construction only. The diagram that `expand()` returns is a [value](#operators) like any other: a set of nodes, each holding rows. It keeps no direction, and no operator depends on one. Its nodes are the [table-level node set](#the-table-level-node-set) of the seed's table, and a node may hold zero rows.

The rules below hold for every diagram, whether `expand()` returned it, an operator combined it from others, or it was built from a schema or a table:

- **`d[T]`** returns the user's class restricted to `T`'s rows, `T() & condition`, and raises `DataJointError` if `T` is not a node ([Indexing](#indexing-dt)).
- **`counts()`** counts every node in one query, and **iteration** yields every node once, in topological order.
- **Copying** a diagram, `dj.Diagram(d)`, keeps everything it carries.
- **Operators** apply as defined under [Operators](#operators); `+` and `*` are defined below.
- **`prune()`** applies, and its result is not closed downward.

#### What a diagram carries

Two diagrams with the same nodes and the same rows draw, count, and index the same. Besides its nodes and rows, a diagram carries:

- whether it is [closed downward](#closed-downward), which decides whether `delete()` may run, and, when it is not, the reason, for the error message of `delete()`: the construction or operator that lost the property, and, for an `"enforce"` expansion that excluded part of an entity instance, each part table and master and the number of master rows excluded;
- its [plan](#the-plan): the seeds and steps its rows come from. `delete()` uses it to materialize keys and to find, for each `"enforce"` expansion in it, the owned part tables to [verify](#deleting-a-diagram): those the expansion compared when it was built, which the plan shows as a part restriction that is not a re-expansion of its master's. `restrict()` uses it to refuse a diagram whose rows come from an expansion;
- the [collapse](#collapsing-schemas) marks, which affect drawing only.

A diagram carries no `part_integrity` mode: `"enforce"` affects only the rows an expansion holds and whether it is closed downward. `+` and `*` combine all three: the result is closed downward by the rules below, with the reasons of the operands that are not, its plan holds the plans of both operands, each kept as its own term, and its collapse marks follow the "expanded wins" rule. So two diagrams with the same nodes and rows can still differ in whether `delete()` runs.

#### Union and intersection

For two diagrams `d1` and `d2`, built in any way:

- **`d1 + d2`** has the nodes of either. A node of both holds the rows that either operand's node holds: its restriction is the OR of the two. A node of only one operand keeps that operand's rows.
- **`d1 * d2`** has the nodes of both. Each holds the rows that both operands' nodes hold: its restriction is the AND of the two.

Put another way, for every table `T`, the rows of `T` in `d1 + d2` are the union of its rows in `d1` and in `d2`, and in `d1 * d2` their intersection, counting a table that is not a node as holding no rows.

A node with no restriction holds all rows, so it changes nothing in `*` and absorbs the other operand's rows in `+`. For example, `dj.Diagram(schema) * dj.Diagram.expand(seed, "both")` keeps the tables of `schema` that the expansion reaches, with the expansion's rows.

```python
# Rows that depend on subject 1 or on session 5 of subject 2: closed downward
d = dj.Diagram.cascade(Subject & {"subject_id": 1}) + dj.Diagram.cascade(
    Session & {"subject_id": 2, "session_id": 5}
)
d.counts()
d.delete()

# Rows that depend on both a mouse subject and a 2024 session: closed downward
mouse_2024 = dj.Diagram.cascade(Subject & {"species": "mouse"}) * dj.Diagram.cascade(
    Session & "session_date >= '2024-01-01'"
)

# Inputs of one result together with its impact: a diagram like any other,
# not closed downward. It does not stand on its own (see Closures);
# for an export, use dj.Diagram.expand(Segmentation & key, "both").
impact_and_inputs = dj.Diagram.trace(Segmentation & key) + dj.Diagram.cascade(
    Segmentation & key
)
```

#### Closed downward

For a set of rows, closed downward is the property defined under [Closures](#closures). For a diagram, it is a property of how the diagram was built: a diagram is **closed downward** when it was built by one of the constructions marked "Yes" in the table below, or combined from such diagrams by `+` and `*`. The rows of such a diagram form a set closed downward (by the definition of `D`, T7, and T9, with the build-time keys noted under T9), so by T4 it can be deleted without leaving a row that references a deleted one and without splitting an entity instance.

The property is tracked, not checked. A diagram carries it from its construction, and each operator decides whether its result carries it, from its operands alone, without reading rows. The one construction that reads rows to decide is an expansion with `"enforce"`, which is closed downward only if it [excluded](#enforce-excludes-instead-of-lifting) nothing:

| Diagram | Closed downward |
|---|---|
| `expand(seed, "down")` with `part_integrity="cascade"` (the default) | Yes |
| `cascade(seed, part_integrity="cascade")` | Yes |
| `expand(seed, "down", part_integrity="enforce")` and `cascade(seed)` with `"enforce"` (its default) | Yes if the expansion excluded nothing (`D1(S) = D(S)`, T7); otherwise no |
| `d1 + d2` and `d1 * d2` | When both operands are (T9) |
| `dj.Diagram(d)`, a copy, and `d.collapse()` | When `d` is |
| `expand(seed, "down", part_integrity="ignore")` and `cascade(seed, part_integrity="ignore")` | No |
| `expand(seed, "up")`, `expand(seed, "both")`, and `trace(seed)` | No |
| `dj.Diagram(schema)`, `dj.Diagram(Table)`, `Diagram.from_sequence(...)`, and other diagrams whose nodes hold all rows | No |
| `d + n`, `d - n`, `d + Table`, `d - Table`, `d1 - d2`, `prune()`, and `restrict()` | No |

A combination that includes any diagram not closed downward is not closed downward. A diagram built in any other way is not closed downward, and cannot be deleted, even if its rows happen to form a set closed downward. So `cascade(a) + cascade(b, part_integrity="cascade")` cannot be deleted when the cascade from `a` excluded part of an instance, even if the cascade from `b` holds the excluded rows: build the deletable diagram with `"cascade"` for `a` as well.

`+` and `*` carry no `part_integrity` mode: of what decides whether `delete()` runs, they combine only this property. Cascades built with different `part_integrity` modes combine like any others: the result is closed downward when both operands are, and its `delete()` runs no check per seed or per mode.

#### Deleting a diagram

```python
d.delete(transaction=True, prompt=None)
```

Deletes the rows the diagram holds, in one transaction, by the steps of `Table.delete()`: materialize, verify, delete table by table with leaves first, and commit ([Delete execution](cascade.md#delete-execution)). `transaction` and `prompt` mean what they mean for `Table.delete()`. Returns the number of rows deleted from each table, as a `dict` like `counts()`.

`delete()` raises `DataJointError`, and deletes nothing, unless the diagram is closed downward. It does not fall back to checking the rows instead.

**Verification.** When a diagram that is closed downward holds rows of an `"enforce"` expansion, that expansion excluded nothing when it was built. Inside the transaction, after materializing, `delete()` runs the same comparison again for each such expansion on its own, against its own rows: every row of each owned part table it compared must have its master row among the master rows that same expansion holds, read as materialized keys. When the master table is not one of the expansion's nodes, the expansion holds no master rows, so it must hold no rows of that part. Rows that another operand of `+` or `*` holds do not count. So the verification fails exactly when building that expansion again, inside the transaction, would exclude something and make it not closed downward. A part row inserted by another session since the diagram was built can make it fail, and then `delete()` rolls back, deletes nothing, and raises `DataJointError` naming the part table and its master. Passing it, the rows of each `"enforce"` expansion are closed under `child` and lift-closed, so closed downward (T7); the other operands' rows are closed downward by their construction, and so are the union and intersection (T9). The verification is not a fallback: it confirms the flag of each `"enforce"` expansion against the rows inside the transaction, it runs only on diagrams that are already closed downward, it can only refuse, and it never makes another diagram deletable.

The message names the operation that made the diagram not closed downward, when the diagram records one, says how to build a diagram that can be deleted, and points to this section. For example:

```
DataJointError: This diagram cannot be deleted: it is not closed downward, because
it was built by trace(). Deleting it could leave rows that reference deleted rows
or split a master from its parts. Build a diagram to delete with
dj.Diagram.expand(seed, "down") or dj.Diagram.cascade(seed, part_integrity="cascade"),
and combine such diagrams only with + and *. To delete with part_integrity="ignore", use
Table.delete(part_integrity="ignore"). See "Deleting a diagram" in the Diagram
specification.
```

For a cascade with `"enforce"` that excluded part of an entity instance, the message names what was excluded:

```
DataJointError: This diagram cannot be deleted: it is not closed downward, because
it was built with part_integrity="enforce" and reaches rows of the part table
`lab`.`session__trial` without their master rows in `lab`.`session` (1 master row).
Deleting it would split those masters from their parts. Delete from the master, or
build the diagram with part_integrity="cascade" to delete the masters with their
parts. See "Deleting a diagram" in the Diagram specification.
```

For a combination, the message names each operand's reason, in the order of the operands. The wording of these messages is not final.

`Table.delete(part_integrity="cascade")` and `Table.delete(part_integrity="enforce")` delete the same rows as `Diagram.cascade(self, part_integrity).delete()`, and refuse in the same cases: with `"enforce"`, a delete whose cascade excluded part of an entity instance raises before deleting anything, as it did through 2.3.7. `Table.delete()` builds no diagram the user sees, so its message names the delete rather than a diagram:

```
DataJointError: Cannot delete with part_integrity="enforce": the delete reaches rows
of the part table `lab`.`session__trial` without their master rows in `lab`.`session`
(1 master row), and would split those masters from their parts. Delete from the
master, or pass part_integrity="cascade" to delete the masters with their parts.
``` The one difference is `Part.delete()` with `"enforce"`, which raises its own error, "Cannot delete from a Part directly", before any traversal ([Master-Part](master-part.md)). With `"ignore"`, `Table.delete()` deletes `D1(S)` itself: a diagram built with `"ignore"` is not closed downward and cannot be deleted.

!!! version-added "New in 2.4"
    `Diagram.delete()`, and the tracking of whether a diagram is closed downward.

!!! version-changed "Changed in 2.4"
    Through 2.3.7:

    - `d1 + d2` and `d1 * d2` combined only the nodes; the result kept the left operand's restrictions and dropped the right operand's;
    - `d[T]` worked only on diagrams returned by `trace()`, and returned a `FreeTable` for a class key;
    - `counts()` ran one query per node;
    - `prune()` raised on diagrams returned by `trace()` as well as `cascade()`;
    - `counts()` raised on a diagram with no restriction and left out nodes with no restriction;
    - `d + Table` kept the restriction of a node `d` already held;
    - a diagram could not be deleted; only `Table.delete()` deleted rows;
    - with `part_integrity="enforce"`, `Diagram.cascade()` raised while it was built when the cascade would lift a part row to its master. From 2.4 it excludes that master's instance and is not closed downward.

### Retiring `restrict`

| Method | 2.3 | 2.4 | 3.0 |
|---|---|---|---|
| `Diagram.restrict(expr)` | Propagates downstream, AND where restrictions meet | `DeprecationWarning`; behavior frozen | Removed |
| `Diagram.cascade(expr, part_integrity)` | Its own propagation | Alias of `expand(expr, "down", part_integrity=part_integrity)` | Unchanged |
| `Diagram.trace(expr)` | Its own propagation | Alias of `expand(expr, "up")` | Unchanged |
| `Diagram.expand(expr, direction)` | — | New | Unchanged |

`restrict()` intersected the conditions that reached a table (AND), which can split an entity instance, keeping a master with only some of its parts ([#1501](https://github.com/datajoint/datajoint-python/issues/1501)). `expand` takes unions instead, so its results are larger: they hold everything the seed reaches, and never part of an instance.

| Use of `restrict` | Replacement |
|---|---|
| One condition, for export | `dj.Diagram.expand(Session & cond, "both")` |
| One condition, for impact | `dj.Diagram.expand(Session & cond, "down")` |
| Several conditions that share a descendant | Seed the descendant with all of them, e.g. `dj.Diagram.expand(Session & (Subject & cond_a) & cond_b, "both")` |
| Per-table AND across several seeds | The recipe below |

The recipe intersects, table by table, the rows that separate `down` expansions reach:

```python
seeds = [Subject & {"species": "mouse"}, Session & "session_date > '2024-01-01'"]
carved = {}
for diagram in (dj.Diagram.expand(seed, "down") for seed in seeds):
    for table in diagram:  # restricted FreeTable, parents first
        name = table.full_table_name
        carved[name] = carved[name] & table.proj() if name in carved else table
```

Each `carved[name]` holds the rows that every seed reaching that table reaches. Unlike `restrict`, a single seed's paths combine by union. The result is not closed: it can split an entity instance and need not stand on its own, so use it for inspection, and seed a common descendant for export.

`dj.Diagram.expand(seed_a, "down") * dj.Diagram.expand(seed_b, "down")` is close to this recipe and is closed downward ([T9](#derived-results)): it holds the rows that depend on both seeds. It differs in the tables only one seed reaches, which it leaves out.

The [Traversal Shape Catalog](traversal-shapes.md) gives the exact rows for each schema shape the specification distinguishes.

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
| **Manual** | rounded box | green `#E8F0E9` | `#3E7A52` | `#28513A` |
| **Lookup** | rounded box | gray `#F0F0F1` | `#808285` | `#5A5C5F` |
| **Imported** | ellipse | blue `#E0F4FC` | `#00A0DF` | `#00537A` |
| **Computed** | ellipse | orange `#FFEDE5` | `#FF5113` | `#B23200` |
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
| Amber line | Renamed foreign key (via `.proj()`) — amber `#C77D3A`, distinct from the orange **Computed** tier above; hover the edge for the column-rename tooltip |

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

- **Grouping.** Within its schema's cluster, a master and its parts that the diagram shows are enclosed in a nested, unlabeled cluster with a light fill (`#F3F5F8` in the light theme, `#2A313D` in the dark theme) and no border. Edges are drawn over it.
- **Part labels.** Inside the group, a part shows its own name only (`Scan`, not `Acquisition.Scan`), because the group carries the membership. A part shown without its master is labeled `Master.Part`.
- **Ownership.** The group holds the parts the master [owns](#owned-parts-and-entity-instances), the same group that delete and trace use. From 2.4, a part its master does not own, declared before 2.4, is drawn outside the group and labeled `Master.Part` ([G6](traversal-shapes.md#g6-a-part-its-master-does-not-own)).
- **Layout.** The master and its parts share a rank, so the direction of the layout reads as derivation and the other direction as containment. A part that references a sibling part is left off that rank, so the chain inside the group descends.
- **Edges.** A master-to-part edge follows the ordinary [weight rule](#edge-styles). A part almost always adds a key attribute, so the edge is thin, and the part is underlined when it introduces a dimension.

In this schema, `Acquisition` has two parts, and `Field` references its sibling `Scan`:

```python
@schema
class Session(dj.Manual):
    definition = """
    session_id : int32
    """


@schema
class Acquisition(dj.Imported):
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

The group is the drawn form of the [entity instance](#owned-parts-and-entity-instances) that traversal uses: a delete with `part_integrity="cascade"` removes the whole group's rows for each reached master, and a trace that reaches a master reads its parts too.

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
    classDef manual fill:#E7F3EC,stroke:#2F7D5B,color:#1B5138
    classDef lookup fill:#F2F4F7,stroke:#A9B1BD,color:#495261
    classDef computed fill:#FBEAEC,stroke:#B23A48,color:#7C2430
    classDef imported fill:#E2ECFA,stroke:#2A5FA5,color:#123A6D
    classDef part fill:#FFFFFF,stroke:#9AA6B8,color:#46536B

    subgraph my_pipeline["my_pipeline"]
        Mouse[Mouse]:::manual
        Session[Session]:::manual
        Neuron([Neuron]):::computed
    end
    Mouse --> Session
    Session --> Neuron
    linkStyle 0 stroke:#3A424F,stroke-width:1px
    linkStyle 1 stroke:#3A424F,stroke-width:2px
```

### Combining Diagrams

```python
# Union of schemas
combined = dj.Diagram(schema1) + dj.Diagram(schema2)

# Intersection
common = dj.Diagram(schema1) * dj.Diagram(schema2)

# From sequence
combined = dj.Diagram.from_sequence([schema1, schema2, schema3])
```

---

## Dependencies

Operational methods (`expand`, `cascade`, `trace`, `counts`, `prune`) use `networkx`, which is always installed as a core dependency.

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
