# Cascade Specification

A cascade starts at a restricted **seed** table and deletes, together with the seed's rows, every row that depends on them, in one transaction and in an order the database accepts. It is the `down` case of `Diagram.expand`: the rows it selects are defined once, in the [Diagram specification](diagram.md#closures), and computed by the rules in [Computation](diagram.md#computation). This page specifies how `Table.delete()` and its preview, `Diagram.cascade()`, use those rows.

For the user-facing entry points, see [Delete Data](../../how-to/delete-data.md). For dependent concepts, see [Master-Part](master-part.md), [Diagram](diagram.md), and [Data Manipulation](data-manipulation.md).

## Entry points

- `Table.delete(part_integrity=...)` deletes the rows.
- `Diagram.cascade(table_expr, part_integrity=...)` holds the same rows without deleting them, for `counts()`, iteration, `d[T]`, and display.

Both compute the same rows from the same plan and run the same `part_integrity` check; only the last step differs.

## Dependency graph

DataJoint loads its foreign-key structure into a directed acyclic graph (`Connection.dependencies`, a `networkx.MultiDiGraph`, so that parallel foreign keys, including renamed ones, are each their own edge). The graph encodes:

| Element | Encodes |
|---|---|
| **Node** | A table, named by its fully-qualified SQL identifier (e.g. ``` `schema`.`table_name` ```). The graph stores the table's primary key set as node data. |
| **Edge `parent -> child`** | A foreign key from `child` to `parent`. Edge data: `attr_map` (dict mapping the child's foreign-key columns to the parent's referenced columns), `aliased` (true if any column was renamed), `primary` (true if the foreign key is in the child's primary key), `nullable` (true if any of the child's foreign-key columns is nullable). |
| **Parallel edges** | A child can reference the same parent through more than one foreign key, for example through two renamed (`.proj()`) references. Each is its own edge with its own data. |
| **Groups** | Each master and the parts it [owns](diagram.md#owned-parts-and-entity-instances), with each part's owning attributes, and whether the group is [iterating](diagram.md#iterating-groups). |

`Diagram.cascade()` first calls `dependencies.load_all_downstream()`, which adds every schema that references a loaded schema through foreign keys, including schemas the current process has not activated ([X1](traversal-shapes.md#x1-unloaded-downstream-schema)).

## part_integrity modes

`S` is the set of rows the seed selects. `D(S)` is the downward closure of `S`: the smallest set that contains `S` and, with each of its rows, the rows that reference it and its whole entity instance. `D1(S)` is the closure under referencing rows alone, with no entity-instance step ([definitions](diagram.md#closures)).

| `part_integrity` | Deletes |
|---|---|
| `"cascade"` | `D(S)`. Whichever member of a master's group the cascade reaches, the whole entity instance goes: a reached row of an owned part lifts to its master, and the master brings all its owned part rows. |
| `"ignore"` | `D1(S)`. Masters and parts are treated as plain tables, so a part row can be deleted while its master and sibling part rows stay. The caller is responsible for the consequences. |
| `"enforce"` (default) | `D1(S)`, if it contains the master row of every owned part row in it. Otherwise `Diagram.cascade()` and `delete()` raise `DataJointError` ("Attempt to delete part table ... before its master ...") **before deleting anything**. |

By [T7](diagram.md#derived-results), `enforce` deletes exactly when `D1(S) = D(S)`, that is, when the entity-instance step would add nothing; in that case `"enforce"` and `"cascade"` delete the same rows. `"cascade"` and `"enforce"` never split an entity instance.

`part_integrity` accepts only `"enforce"`, `"ignore"`, or `"cascade"`; any other value raises `ValueError`.

!!! version-changed "Changed in 2.3.7"
    Through 2.3.6, the `"enforce"` check ran after the deletes and compared tables, not rows: it raised an error when part rows were deleted from a Part table but no rows were deleted from its Master table. A cascade that removed part rows of one master row while also removing other rows of the master table passed the check and left the first master row without some of its parts. With `transaction=False`, rows were already deleted when the error was raised. The preview did not run the check. From 2.3.7, the check compares rows, runs before any row is deleted, and runs in the preview too.

!!! version-changed "Changed in 2.4"
    - With `"cascade"`, a master joins the delete only if one of its part rows did. In 2.3 the part's condition was copied to the master, which could delete masters that had no matching part row ([#1591](https://github.com/datajoint/datajoint-python/issues/1591); [G1](traversal-shapes.md#g1-part-to-master-lift)).
    - Only literal keys are copied from a parent to a child. A copied condition across a nullable foreign key could delete rows whose foreign key references nothing, and in a diamond it could miss rows ([#1590](https://github.com/datajoint/datajoint-python/issues/1590); [S3](traversal-shapes.md#s3-nullable-foreign-key-sharing-a-primary-key-column), [S7](traversal-shapes.md#s7-diamond-reached-through-a-secondary-foreign-key)).
    - Parts belong to a master's group by ownership rather than by table name ([#1619](https://github.com/datajoint/datajoint-python/issues/1619)). A part-of-part chain with renamed attributes lifts to its master ([G7](traversal-shapes.md#g7-owned-part-of-part-with-renamed-attributes)).
    - A group whose references can leave the entity instance is closed by a local fixpoint, so a chain of instances is deleted whole ([G3](traversal-shapes.md#g3-a-second-renamed-foreign-key-to-its-own-master), [G4](traversal-shapes.md#g4-renamed-sibling-foreign-key-chained-across-three-instances)).
    - A `dj.Top` seed was ignored ([#1589](https://github.com/datajoint/datajoint-python/issues/1589); [K4](traversal-shapes.md#k4-djtop-seed)).
    - A seed restricted by one of its descendants was silently not deleted ([#1496](https://github.com/datajoint/datajoint-python/issues/1496); [K1](traversal-shapes.md#k1-seed-restricted-by-a-descendant)).

**Parts the master does not own.** The entity-instance step applies to the parts a master owns: a part whose primary key references the master, directly or through another owned part, possibly under renamed attributes. From 2.4, a part that does neither is refused at declaration ([schema rules](diagram.md#schema-rules-at-declaration)). Such a part declared earlier loads with a warning and is a plain table in every mode: with `"cascade"` it does not bring its master into the delete, and the `"enforce"` check skips it ([G6](traversal-shapes.md#g6-a-part-its-master-does-not-own)).

## Preview

`Diagram.cascade(...)` is symbolic. It holds restrictions, not rows, and reads nothing from the database until `counts()`, iteration, or `d[T]` evaluates them, with two exceptions: the master keys of an [iterating group](diagram.md#iterating-groups) are read while the diagram is built, and so are the keys of a `dj.Top` seed. With `"enforce"`, the preview runs the same check as `delete()` and raises the same error.

Its nodes are every table the cascade can reach, including tables with zero matching rows, and `prune()` refuses to remove them: a table empty when the preview is built can gain rows before the delete runs. The counts of a preview equal the counts the delete then removes, unless the data change in between.

## Delete execution

`Table.delete()` runs these steps inside one transaction:

1. **Plan.** Build the `down` plan for the seed, as for the preview.
2. **Check.** With `"enforce"`, check that `D1(S)` contains the master row of each of its owned part rows. If not, raise before any DELETE.
3. **Materialize.** Replace the restrictions that would read an already-emptied table by the keys they select (next section).
4. **Delete.** Delete table by table in reverse topological order: leaves first, the seed's table and other ancestors last.
5. **Commit**, or roll back on any error.

```mermaid
flowchart TB
    A[seed] --> B[plan: D or D1, symbolic]
    B --> C{part_integrity = enforce?}
    C -- yes --> D{D1 holds every owned part row's master?}
    D -- no --> E[raise, nothing deleted]
    D -- yes --> F
    C -- no --> F[materialize lifted masters and seeds that read tables]
    F --> G[DELETE in reverse topological order]
    G --> H[commit]
```

When `delete()` asks for confirmation, it shows the per-table counts inside the transaction and asks before committing.

## Delete-time materialization

A delete has a constraint that the preview does not: a table's restriction must not read a table that is deleted before it, or the table itself.

`Table.delete()` deletes in reverse topological order, so every downstream table is emptied before the tables it depends on. A restriction that still read a downstream table when its own DELETE ran would match nothing, and the rows it should delete would stay. This happens when the seed is restricted by one of its descendants ([K1](traversal-shapes.md#k1-seed-restricted-by-a-descendant)) or by its own table ([K2](traversal-shapes.md#k2-self-referencing-seed)), and for every part-to-master lift, since a part is deleted before its master.

Before the first DELETE, the engine therefore materializes each node whose own terms read a table deleted no later than the node: every lifted master, and every seed whose restriction reads a table through a subquery or a query expression. Terms inherited from a parent are safe, because the parent is deleted after its children. Materialized keys are held on the database server where it allows, and otherwise applied in chunks. The full rule is in [Materialization at delete time](diagram.md#materialization-at-delete-time).

In 2.3, a delete seed whose conditions contain a subquery fails or deletes nothing ([#1610](https://github.com/datajoint/datajoint-python/issues/1610)); the workaround is to restrict by its keys, `(T & (T & cond).keys()).delete()`. In 2.4 such seeds are materialized, and so is every lift.

The rule follows from the delete order and applies on every backend. MySQL also rejects a DELETE whose subquery reads the table being deleted (error 1093), and PostgreSQL permits it; materializing first avoids both the stranded rows and the error.

## Concurrency

Part rows are deleted as the re-expansion of their materialized master keys. If another session inserts a part row for one of those masters after the part DELETE, the master's DELETE fails on the part's foreign key (`ON DELETE RESTRICT`), the transaction rolls back, and no part row is left without its master. A foreign-key error during a cascade reports two likely causes: a row inserted concurrently, or a downstream table the connection cannot see.

## Worked example: a seed restricted by a descendant

With the [K1](traversal-shapes.md#k1-seed-restricted-by-a-descendant) schema, the seed `Subject & (Session & "quality = 0")` selects subjects 1 and 2.

1. **Plan.** `Subject` holds the seed. `Session` holds `Session & R(Subject).proj()`, and so on down: `Trial` and `Flag`.
2. **Materialize.** The seed reads `Session`, which is deleted before `Subject`, so it is replaced by the keys of subjects 1 and 2. The other restrictions are inherited from parents and stay symbolic.
3. **Delete.** `Trial`, `Flag`, and `Session` rows of subjects 1 and 2 are deleted first, then `Subject` rows 1 and 2.

Without step 2, the DELETE on `Subject` would run after the sessions of quality 0 were gone, match nothing, and leave subjects 1 and 2 in place ([#1496](https://github.com/datajoint/datajoint-python/issues/1496)).

The [Traversal Shape Catalog](traversal-shapes.md) gives the rows for the other shapes: lifts ([G1](traversal-shapes.md#g1-part-to-master-lift)), part-of-part chains ([G2](traversal-shapes.md#g2-part-of-part-with-two-chains)), a second reference to the master ([G3](traversal-shapes.md#g3-a-second-renamed-foreign-key-to-its-own-master)), chained instances ([G4](traversal-shapes.md#g4-renamed-sibling-foreign-key-chained-across-three-instances)), and merge tables ([G5](traversal-shapes.md#g5-merge-table)).

## Limitations

- **Materialization cost.** A delete holds the keys of every lifted master and of every seed that reads a table, one key per selected row. A preview holds none.
- **Iterating groups.** The master keys of an iterating group are read while the diagram is built, once per round of the local fixpoint.
- **Enforce check cost.** With `part_integrity="enforce"`, the cascade runs one query for each owned Part table it reaches, comparing the reached part rows with the reached master rows. A Part table (other than the seed) reached only through its own `-> master` reference, not renamed, is skipped, because its reached rows all belong to reached master rows. A Part table with a renamed reference to its Master is checked. Cascade **preview** pays the same cost as an actual delete.
- **Zero-row nodes.** A table the cascade can reach but whose restriction selects nothing appears with a count of 0 in `counts()` and in iteration. This is by design.

## What is not part of this specification

- **`Diagram.trace()`**: the `up` case of the same traversal; see the [Upstream Trace Specification](trace.md).
- **Custom propagation rules**: not supported. The edge rule and the master lift cover every case the foreign-key graph can produce.

## References

- Source: `src/datajoint/diagram.py` (`Diagram.expand`, `Diagram.cascade`), `src/datajoint/dependencies.py` (dependency graph, ownership, `topo_sort`).
- Issues: [#1429](https://github.com/datajoint/datajoint-python/issues/1429) (part-to-master lift with renamed foreign keys and part-of-part chains), [#1496](https://github.com/datajoint/datajoint-python/issues/1496) (delete-time materialization), [#1589](https://github.com/datajoint/datajoint-python/issues/1589), [#1590](https://github.com/datajoint/datajoint-python/issues/1590), [#1591](https://github.com/datajoint/datajoint-python/issues/1591) (rows deleted outside the cascade), [#1619](https://github.com/datajoint/datajoint-python/issues/1619) (ownership and group cycles).
- [Diagram Specification](diagram.md#traversal-specification) — the definitions of `D`, `D1`, and the computation.
- [Traversal Shape Catalog](traversal-shapes.md) — worked examples.
- [Master-Part Specification](master-part.md) — the master-part contract.
- [Data Manipulation Specification](data-manipulation.md) — `delete()` and `delete_quick()`.
