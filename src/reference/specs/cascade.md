# Cascade Specification

A cascade starts at a restricted **seed** table and deletes, together with the seed's rows, every row that depends on them, in one transaction and in an order the database accepts. `Diagram.cascade(seed, part_integrity)` is an alias of `Diagram.expand(seed, "down", part_integrity=part_integrity)`: the rows it selects are defined once, in the [Diagram specification](diagram.md#closures), and computed by the rules in [Computation](diagram.md#computation). This page specifies how `Table.delete()`, its preview `Diagram.cascade()`, and `Diagram.delete()` use those rows.

For the user-facing entry points, see [Delete Data](../../how-to/delete-data.md). For dependent concepts, see [Master-Part](master-part.md), [Diagram](diagram.md), and [Data Manipulation](data-manipulation.md).

## Entry points

- `Table.delete(part_integrity=...)` deletes the rows.
- `Diagram.cascade(table_expr, part_integrity=...)` holds the same rows without deleting them, for `counts()`, iteration, `d[T]`, and display.
- `Diagram.delete()` deletes the rows of a diagram that is [closed downward](diagram.md#closed-downward): a cascade with `"cascade"`, a cascade with `"enforce"` that [excluded](diagram.md#enforce-excludes-instead-of-lifting) nothing, or a `+` or `*` of such cascades. It raises `DataJointError` for any other diagram, including a cascade with `"enforce"` that excluded part of an entity instance, a cascade with `"ignore"`, a trace, and a schema diagram, and does not fall back to checking the rows ([Deleting a diagram](diagram.md#deleting-a-diagram)).

For one seed with `"cascade"` or `"enforce"`, all three compute the same rows from the same plan; only the last step differs. `Table.delete()` then deletes the same rows as `Diagram.cascade(self, part_integrity).delete()`, and raises the same errors, except that `Part.delete()` with `"enforce"` raises its own error, "Cannot delete from a Part directly", before any traversal ([Master-Part](master-part.md)). With `"ignore"`, `Table.delete()` deletes `D1(S)` itself, and `Diagram.delete()` raises, because a diagram built with `"ignore"` is not closed downward.

## Dependency graph

DataJoint loads its foreign-key structure into a directed acyclic graph (`Connection.dependencies`, a `networkx.MultiDiGraph`, so that parallel foreign keys, including renamed ones, are each their own edge). The graph encodes:

| Element | Encodes |
|---|---|
| **Node** | A table, named by its fully-qualified SQL identifier (e.g. ``` `schema`.`table_name` ```). The graph stores the table's primary key set as node data. |
| **Edge `parent -> child`** | A foreign key from `child` to `parent`. Edge data: `attr_map` (dict mapping the child's foreign-key columns to the parent's referenced columns), `aliased` (true if any column was renamed), `primary` (true if the foreign key is in the child's primary key), and, from 2.4, `nullable` (true if any of the child's foreign-key columns is nullable). |
| **Parallel edges** | A child can reference the same parent through more than one foreign key, for example through two renamed (`.proj()`) references. Each is its own edge with its own data. |
| **Groups** (from 2.4) | Each master and the parts it [owns](diagram.md#owned-parts-and-entity-instances), with each part's owning attributes, and whether the group is [iterating](diagram.md#iterating-groups). Through 2.3.7, a part was grouped with its master by its table name. |

`Diagram.cascade()` first calls `dependencies.load_all_downstream()`, which adds every schema that references a loaded schema through foreign keys, including schemas the current process has not activated ([X1](traversal-shapes.md#x1-unloaded-downstream-schema)).

## part_integrity modes

`S` is the set of rows the seed selects. `D(S)` is the downward closure of `S`: the smallest set that contains `S` and, with each of its rows, the rows that reference it and its whole entity instance. `D1(S)` is the closure under referencing rows alone, with no entity-instance step ([definitions](diagram.md#closures)).

| `part_integrity` | Deletes |
|---|---|
| `"cascade"` | `D(S)`. Whichever member of a master's group the cascade reaches, the whole entity instance goes: a reached row of an owned part lifts to its master, and the master brings all its owned part rows. |
| `"ignore"` | `D1(S)`. Masters and parts are treated as plain tables, so a part row can be deleted while its master and sibling part rows stay. The caller is responsible for the consequences. |
| `"enforce"` (default) | `D1(S)`, if it contains the master row of every owned part row in it. Otherwise nothing: the cascade [excludes](diagram.md#enforce-excludes-instead-of-lifting) the rest of each entity instance it would have lifted, is not closed downward, and `Table.delete()` and `Diagram.delete()` raise `DataJointError` **before deleting anything**, naming the part tables and their masters. Building and previewing the cascade do not raise. |

By [T7](diagram.md#derived-results), `enforce` deletes exactly when `D1(S) = D(S)`, that is, when the entity-instance step would add nothing; in that case `"enforce"` and `"cascade"` delete the same rows. `"cascade"` and `"enforce"` never split an entity instance.

As previews, `"enforce"` and `"ignore"` hold the same rows, `D1(S)`, for every seed. They differ in whether the diagram is closed downward: with `"enforce"` it is when `D1(S) = D(S)`, and with `"ignore"` it never is. So `Table.delete(part_integrity="enforce")` refuses where `Table.delete(part_integrity="ignore")` deletes `D1(S)` and splits instances.

`part_integrity` accepts only `"enforce"`, `"ignore"`, or `"cascade"`; any other value raises `ValueError`.

!!! version-changed "Changed in 2.3.7"
    Through 2.3.6, the `"enforce"` check ran after the deletes and compared tables, not rows: it raised an error when part rows were deleted from a Part table but no rows were deleted from its Master table. A cascade that removed part rows of one master row while also removing other rows of the master table passed the check and left the first master row without some of its parts. With `transaction=False`, rows were already deleted when the error was raised. The preview did not run the check. From 2.3.7, the check compares rows, runs before any row is deleted, and runs in the preview too.

!!! version-changed "Changed in 2.4"
    - Parts belong to a master's group by ownership rather than by table name ([#1619](https://github.com/datajoint/datajoint-python/issues/1619)).
    - A group whose references can leave the entity instance is closed by a local fixpoint, so a chain of instances is deleted whole ([G3](traversal-shapes.md#g3-a-second-renamed-foreign-key-to-its-own-master), [G4](traversal-shapes.md#g4-renamed-sibling-foreign-key-chained-across-three-instances), [G8](traversal-shapes.md#g8-owning-chains-that-disagree)).
    - Only literal keys are copied from a parent to a child. 2.3.7 also copies a string condition across an unrenamed foreign key in the child's primary key that carries every attribute the condition names; from 2.4 it crosses by restriction, with the same rows.
    - The preview is symbolic. Through 2.3.7, `cascade()` read the keys of every lifted master and of every seed restricted by a subquery while it was built; from 2.4 the delete [materializes](#delete-time-materialization) them inside its transaction.
    - `Diagram.cascade()` is an alias of `Diagram.expand(seed, "down", part_integrity=...)`, and `Diagram.delete()` is new: it deletes a diagram that is closed downward, such as a cascade with `"cascade"`, a cascade with `"enforce"` that excluded nothing, or a `+` or `*` of such cascades, and raises for any other diagram. Through 2.3.7, only `Table.delete()` deleted rows, and `prune()` raised on a cascade.
    - With `"enforce"`, `Diagram.cascade()` no longer raises. Where the cascade would lift a part row to its master, it excludes that master's instance and is not closed downward, so `delete()` raises instead. Through 2.3.7, `Diagram.cascade()` raised `DataJointError` ("Attempt to delete part table ... before its master ...") while it was built. `Table.delete()` raises before deleting anything, as through 2.3.7, with a message that names the excluded masters.

    Kept from 2.3.5 and 2.3.7:

    - with `"cascade"`, a master joins the delete only if one of its part rows did ([#1591](https://github.com/datajoint/datajoint-python/issues/1591); [G1](traversal-shapes.md#g1-part-to-master-lift)), and a part-of-part chain with renamed attributes lifts to its master ([#1429](https://github.com/datajoint/datajoint-python/issues/1429); [G7](traversal-shapes.md#g7-owned-part-of-part-with-renamed-attributes));
    - a condition is not copied across a nullable or renamed foreign key ([#1590](https://github.com/datajoint/datajoint-python/issues/1590); [S3](traversal-shapes.md#s3-nullable-foreign-key-sharing-a-primary-key-column), [S7](traversal-shapes.md#s7-diamond-reached-through-a-secondary-foreign-key));
    - a `dj.Top` seed is replaced by the keys it selects ([#1589](https://github.com/datajoint/datajoint-python/issues/1589), [#1784](https://github.com/datajoint/datajoint-python/issues/1784); [K4](traversal-shapes.md#k4-djtop-seed));
    - a seed restricted by another query, including one of its descendants, deletes the rows it selects ([#1610](https://github.com/datajoint/datajoint-python/issues/1610); [K1](traversal-shapes.md#k1-seed-restricted-by-a-descendant)).

**Parts the master does not own.** The entity-instance step applies to the parts a master owns: a part whose primary key references the master, directly or through another owned part, possibly under renamed attributes. From 2.4, a part that does neither is refused at declaration ([schema rules](diagram.md#schema-rules-at-declaration)). Such a part declared earlier loads with a warning and is a plain table in every mode: with `"cascade"` it does not bring its master into the delete, and `"enforce"` never excludes on its account ([G6](traversal-shapes.md#g6-a-part-its-master-does-not-own)).

## Preview

`Diagram.cascade(...)` is symbolic. It holds restrictions, not rows, and reads nothing from the database until `counts()`, iteration, or `d[T]` evaluates them, with two exceptions: the master keys of an [iterating group](diagram.md#iterating-groups) are read while the diagram is built, and so are the keys of a `dj.Top` seed. With `"enforce"`, building the preview also reads the keys that decide whether it [excluded](diagram.md#enforce-excludes-instead-of-lifting) part of an entity instance: the reached rows of each owned part table that is the seed or that the cascade reaches through a reference other than its owning chain, and the keys of the master rows the cascade holds, none when the master table is not one of its nodes. It does not raise; if it excluded anything, it is not closed downward, and its `delete()` raises.

!!! version-changed "Changed in 2.4"
    Through 2.3.7, the preview also read, while it was built, the keys of every lifted master and of every seed restricted by a subquery. From 2.4 only the delete materializes them.

Its nodes are every table the cascade can reach, including tables with zero matching rows. `prune()` removes them only from a copy, which is not closed downward and cannot be deleted: a table empty when the preview is built can gain rows before the delete runs. The counts of a preview equal the counts the delete then removes, unless the data change in between.

## Delete execution

`Table.delete()` and `Diagram.delete()` run these steps inside one transaction:

1. **Plan.** `Table.delete()` builds the `down` plan for the seed, as for the preview, inside the transaction; with `"enforce"`, building it decides whether it is closed downward. `Diagram.delete()` uses the diagram's own plan, the combined plan for a `+` or `*`, and reads the closed-downward flag the diagram carries; it decides nothing again from the rows. If the diagram is not closed downward, raise before any DELETE.
2. **Materialize.** Replace the restrictions that would read an already-emptied table by the keys they select (next section). For each `"enforce"` cascade, this includes the keys of the master rows it holds of each master whose parts the verification compares; a master that is not one of its nodes holds none.
3. **Verify.** For each `"enforce"` cascade, on its own, run again the comparison that decided its flag: each row of an owned part table it compared must have its master row among the master rows that same cascade holds, the materialized keys, and must hold no part rows when the master is not one of its nodes. Rows that another operand of `+` or `*` holds do not count. It confirms, against the rows inside the transaction, the decision made when the cascade was built; a part row inserted since can make it fail. If it fails, roll back and raise before any DELETE. It runs only on diagrams that are closed downward and never makes another diagram deletable.
4. **Delete.** Delete table by table in reverse topological order: leaves first, the seed's table and other ancestors last.
5. **Commit**, or roll back on any error.

```mermaid
flowchart TB
    A[seed] --> B[plan: D or D1, symbolic]
    B --> K{closed downward?}
    K -- no --> E[raise, nothing deleted]
    K -- yes --> F[materialize lifted masters, seeds that read tables, and the masters each enforce cascade compares]
    F --> C{holds an enforce cascade?}
    C -- yes --> D{each enforce cascade: every compared part row's master still held by it?}
    D -- no --> R[roll back and raise, nothing deleted]
    D -- yes --> G
    C -- no --> G[DELETE in reverse topological order]
    G --> H[commit]
```

When `delete()` asks for confirmation, it shows the per-table counts inside the transaction and asks before committing.

## Delete-time materialization

A delete has a constraint that the preview does not: a table's restriction must not read a table that is deleted before it, or the table itself.

`Table.delete()` deletes in reverse topological order, so every downstream table is emptied before the tables it depends on. A restriction that still read a downstream table when its own DELETE ran would match nothing, and the rows it should delete would stay. This happens when the seed is restricted by one of its descendants ([K1](traversal-shapes.md#k1-seed-restricted-by-a-descendant)) or by its own table ([K2](traversal-shapes.md#k2-self-referencing-seed)), and for every part-to-master lift, since a part is deleted before its master.

Before the first DELETE, the engine therefore materializes each node whose own terms read a table deleted no later than the node: every lifted master, and every seed whose restriction reads a table through a subquery or a query expression. For each `"enforce"` cascade, it also materializes the master rows that cascade holds of every master whose parts the verification compares, so that the verification and the part DELETEs use the same master keys ([Concurrency](#concurrency)). Terms inherited from a parent are safe, because the parent is deleted after its children. Materialized keys are held on the database server where it allows, and otherwise applied in chunks. The full rule is in [Materialization at delete time](diagram.md#materialization-at-delete-time).

The rule follows from the delete order and applies on every backend. MySQL also rejects a DELETE whose subquery reads the table being deleted (error 1093), and PostgreSQL permits it; materializing first avoids both the stranded rows and the error.

## Concurrency

With `"cascade"` and `"enforce"`, each owned part is deleted as the re-expansion of its master's restriction, not by the terms it reached on its own. That restriction is materialized when it holds a lift, or when the verification of an `"enforce"` cascade compares the master's parts; a master reached only from its parents stays symbolic, and its parents still hold their rows. A part row that another session inserts during the delete is therefore deleted only together with its master. If its master is not being deleted, the row stays; if it references a row that is being deleted, that row's DELETE fails on its foreign key (`ON DELETE RESTRICT`). If its master is being deleted and the part DELETE has already run, the master's DELETE fails on the part's foreign key. Either way the transaction rolls back, and no entity instance is split ([Concurrency](diagram.md#concurrency)).

A foreign-key error during a cascade reports two likely causes: a row inserted concurrently, or a downstream table the connection cannot see.

## Worked example: a seed restricted by a descendant

With the [K1](traversal-shapes.md#k1-seed-restricted-by-a-descendant) schema, the seed `Subject & (Session & "quality = 0")` selects subjects 1 and 2.

1. **Plan.** `Subject` holds the seed. `Session` holds `Session & R(Subject).proj()`, and so on down: `Trial` and `Flag`.
2. **Materialize.** The seed reads `Session`, which is deleted before `Subject`, so it is replaced by the keys of subjects 1 and 2. The other restrictions are inherited from parents and stay symbolic.
3. **Delete.** `Trial`, `Flag`, and `Session` rows of subjects 1 and 2 are deleted first, then `Subject` rows 1 and 2.

Without step 2, the DELETE on `Subject` would run after the sessions of quality 0 were gone, match nothing, and leave subjects 1 and 2 in place ([#1496](https://github.com/datajoint/datajoint-python/issues/1496)).

The [Traversal Shape Catalog](traversal-shapes.md) gives the rows for the other shapes: lifts ([G1](traversal-shapes.md#g1-part-to-master-lift)), part-of-part chains ([G2](traversal-shapes.md#g2-part-of-part-with-two-chains)), a second reference to the master ([G3](traversal-shapes.md#g3-a-second-renamed-foreign-key-to-its-own-master)), chained instances ([G4](traversal-shapes.md#g4-renamed-sibling-foreign-key-chained-across-three-instances)), and merge tables ([G5](traversal-shapes.md#g5-merge-table)).

## Limitations

- **Materialization cost.** A delete holds the keys of every lifted master, of every seed that reads a table, and, with `"enforce"`, of the master rows held for every master whose parts the verification compares: one key per selected row. A preview holds none.
- **Iterating groups.** The master keys of an iterating group are read while the diagram is built, once per round of the local fixpoint.
- **Enforce cost.** With `part_integrity="enforce"`, building the cascade runs one query for each owned Part table it reaches, comparing the reached part rows with the reached master rows, to decide whether it excluded anything. A Part table reached only through its owning chain from its master, and not seeded, is skipped, because its reached rows all belong to reached master rows. Every other owned Part table it reaches is compared, and, for a delete, its master's keys are materialized and compared again inside the transaction. Cascade **preview** pays the cost of the first comparison. With `"ignore"`, which holds the same rows, building the cascade reads nothing.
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
