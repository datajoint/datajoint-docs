# Cascade Specification

A cascade starts at a restricted **seed** table and deletes, together with the seed's rows, every row that depends on them, in one transaction and in an order the database accepts. `Diagram.cascade(seed, part_integrity)` is an alias of `Diagram.expand(seed, "down", part_integrity=part_integrity)`: the rows it selects are defined once, in the [Diagram specification](diagram.md#closures), and computed by the rules in [Computation](diagram.md#computation). This page specifies how `Table.delete()`, its preview `Diagram.cascade()`, and `Diagram.delete()` use those rows.

For the user-facing entry points, see [Delete Data](../../how-to/delete-data.md). For dependent concepts, see [Master-Part](master-part.md), [Diagram](diagram.md), and [Data Manipulation](data-manipulation.md).

## Entry points

- `Table.delete(part_integrity=...)` deletes the rows.
- `Diagram.cascade(table_expr, part_integrity=...)` holds the same rows without deleting them, for `counts()`, iteration, `d[T]`, and display.
- `Diagram.delete()` deletes the rows of a diagram that is [closed downward](diagram.md#closed-downward): any cascade, in any `part_integrity` mode, a `+` or `*` of cascades, or a cascade minus a diagram that is [closed upward](diagram.md#closed-upward), such as a trace ([Difference](diagram.md#difference)). It raises `DataJointError` for any other diagram, such as a trace or a schema diagram, and does not fall back to checking the rows ([Deleting a diagram](diagram.md#deleting-a-diagram)).

All three compute the same rows from the same plan; only the last step differs. `Table.delete(part_integrity=m)` is exactly `Diagram.cascade(self, part_integrity=m).delete()`, in every mode and for `Part.delete()` as well: it deletes the same rows and raises the same errors.

## Dependency graph

DataJoint loads its foreign-key structure into a directed acyclic graph (`Connection.dependencies`, a `networkx.MultiDiGraph`, so that parallel foreign keys, including renamed ones, are each their own edge). The graph encodes:

| Element | Encodes |
|---|---|
| **Node** | A table, named by its fully-qualified SQL identifier (e.g. ``` `schema`.`table_name` ```). The graph stores the table's primary key set as node data. |
| **Edge `parent -> child`** | A foreign key from `child` to `parent`. Edge data: `attr_map` (dict mapping the child's foreign-key columns to the parent's referenced columns), `aliased` (true if any column was renamed), `primary` (true if the foreign key is in the child's primary key), and, from 2.4, `nullable` (true if any of the child's foreign-key columns is nullable). |
| **Parallel edges** | A child can reference the same parent through more than one foreign key, for example through two renamed (`.proj()`) references. Each is its own edge with its own data. |
| **Groups** (from 2.4) | Each master and its parts, each part with its [chain of required foreign keys](diagram.md#parts-and-entity-instances) to the master and the attributes that carry the master's key, and, for a [group declared before 2.4 that 2.4 refuses](diagram.md#parts-declared-before-24-that-24-refuses), the foreign keys inside it that leave the entity instance. Through 2.3.7, a part was grouped with its master by its table name. |

`Diagram.cascade()` first calls `dependencies.load_all_downstream()`, which adds every schema that references a loaded schema through foreign keys, including schemas the current process has not activated ([X1](traversal-shapes.md#x1-unloaded-downstream-schema)).

## part_integrity modes

`S` is the set of rows the seed selects. `D(S)` is the downward closure of `S`: the smallest set that contains `S` and, with each of its rows, the rows that reference it and its whole entity instance. `D1(S)` is the closure under referencing rows alone, with no entity-instance step ([definitions](diagram.md#closures)).

Entity integrity is decided while the cascade is built, by `expand()`, as for every other use of its rows; the delete only carries out a diagram that is closed downward ([`part_integrity` in each direction](diagram.md#part_integrity-in-each-direction) has the table for every direction).

| `part_integrity` | Building the cascade | `delete()` |
|---|---|---|
| `"cascade"` (default of `Table.delete()`, `Diagram.cascade()`, and `expand()`) | `D(S)`, silent. Whichever member of a master's group the cascade reaches, the whole entity instance goes: a reached part row lifts to its master, and the master brings all its part rows. | Deletes `D(S)`, silent. |
| `"enforce"` | `D1(S)`, following foreign keys only, if it contains the master row of every part row in it; it then equals `D(S)`. Otherwise building the cascade raises `DataJointError`, naming a part table and its master, so `Diagram.cascade()` raises while it is built, and `Table.delete()` raises **before deleting anything**. | A split cannot reach the delete. The check runs again inside the transaction; on a split made by a concurrent insert, the delete rolls back and raises. |
| `"ignore"` | `D1(S)`, following foreign keys only. Masters and parts are treated as plain tables. Building the cascade logs a [warning](diagram.md#the-ignore-warning) when `D1(S)` holds a part row without its master row, and is silent otherwise. | Deletes `D1(S)`: a part row can be deleted while its master and sibling part rows stay. No further warning. |

By [T7](diagram.md#derived-results), `"enforce"` deletes exactly when `D1(S) = D(S)`, that is, when the entity-instance step would add nothing; in that case `"enforce"` and `"cascade"` delete the same rows. Going down, a master row always brings all its part rows, because they reference it, so the only split a cascade can make is a part row without its master row, and that is what `"enforce"` checks. `"cascade"` and `"enforce"` never split an entity instance.

`"cascade"` is the default of every entry point, and the mode for deletes, impact analysis, and exports: `seed.delete()` deletes exactly the rows that `Diagram.cascade(seed)` previews, whole entity instances included. A delete that reaches part rows deletes their masters, the masters' other part rows, and everything that depends on them. Pass `part_integrity="enforce"` to refuse such a delete instead, as `Table.delete()` did by default through 2.3.7.

In every mode, the cascade is closed under foreign keys, so the delete never leaves a row that references a deleted one, and the diagram can be deleted by its own `delete()`. Entity integrity is the mode's job: `"ignore"` is the only mode that can split an instance.

!!! warning "`part_integrity="ignore"` breaks entity integrity on purpose"
    A delete with `"ignore"` can remove part rows while their master row and its other part rows stay. Delete with `"ignore"` only when you intend to split a master from its parts, for example to remove a few invalid part rows from an entity you keep. It belongs with the other operations that bypass the pipeline's integrity rules: inserting directly into an auto-populated table with [`allow_direct_insert=True`](data-manipulation.md#26-auto-populated-tables), changing a row in place with [`update1()`](data-manipulation.md#31-update1-method), which can also move a part row to another entity instance by changing its foreign key to its master where that foreign key is not in the primary key ([Data Manipulation](data-manipulation.md#35-when-to-use-updates)), and [`delete_quick()`](data-manipulation.md#47-delete_quick-method) on a part table. Each is a deliberate exception to those rules, for the pipeline's overall QA process to review. When a cascade with `"ignore"` does split an instance, that is, when `D1(S)` differs from `D(S)`, building it logs a warning, naming each part table it splits and its master ([The `"ignore"` warning](diagram.md#the-ignore-warning)). The warning comes from building the cascade, so a preview shows it, before any row is deleted. Reading the cascade, and deleting it by its own `delete()`, do not warn again; `Table.delete()` builds its own cascade, so it warns even after a separate preview of the same seed.

`part_integrity` accepts only `"enforce"`, `"ignore"`, or `"cascade"`; any other value raises `ValueError`.

!!! version-changed "Changed in 2.3.7"
    Through 2.3.6, the `"enforce"` check ran after the deletes and compared tables, not rows: it raised an error when part rows were deleted from a Part table but no rows were deleted from its Master table. A cascade that removed part rows of one master row while also removing other rows of the master table passed the check and left the first master row without some of its parts. With `transaction=False`, rows were already deleted when the error was raised. The preview did not run the check. From 2.3.7, the check compares rows, runs before any row is deleted, and runs in the preview too.

!!! version-changed "Changed in 2.4"
    - Parts belong to a master's group by their chain of required foreign keys to it rather than by table name ([#1619](https://github.com/datajoint/datajoint-python/issues/1619)).
    - Every foreign key inside a group stays inside one entity instance, so each group is deleted in one pass. A part whose foreign keys can reach another instance is refused at declaration; one declared earlier is closed by a local fixpoint, so a chain of instances is deleted whole ([G3](traversal-shapes.md#g3-a-second-renamed-foreign-key-to-its-own-master), [G4](traversal-shapes.md#g4-renamed-sibling-foreign-key-chained-across-three-instances), [G8](traversal-shapes.md#g8-two-chains-to-the-master-that-disagree); [Parts declared before 2.4 that 2.4 refuses](diagram.md#parts-declared-before-24-that-24-refuses)).
    - A condition is passed from a parent to a child, renamed through the foreign key, whenever the foreign key is required and the condition reads only attributes of the parent's primary key; otherwise the child is restricted by a subquery over the parent. A string condition is never passed, nor is any condition across a nullable foreign key ([Down: from a parent to a child](diagram.md#down-from-a-parent-to-a-child)). Through 2.3.7, a restriction was copied unchanged only across an unrenamed foreign key in the child's primary key, when every attribute it named was an attribute of the foreign key. Either way, a delete selects the same rows.
    - The preview is symbolic. Through 2.3.7, `cascade()` read the keys of every lifted master and of every seed restricted by a subquery while it was built; from 2.4 the delete [materializes](#delete-time-materialization) what it needs inside its transaction, on the database server.
    - `Diagram.cascade()` is an alias of `Diagram.expand(seed, "down", part_integrity=...)`, and `Diagram.delete()` is new: it deletes a diagram that is closed downward, which every cascade is, in every mode, and so is a `+` or `*` of cascades, and a cascade minus a trace; it raises for any other diagram. Through 2.3.7, only `Table.delete()` deleted rows, and `prune()` raised on a cascade.
    - `Table.delete()` builds the cascade inside its transaction, and runs the `"enforce"` check again there against materialized master keys. Through 2.3.7, it built the cascade, and ran the check, before opening the transaction.
    - With `"ignore"`, building the cascade warns when it splits an entity instance. Through 2.3.7, `"ignore"` never warned.
    - With `prompt=True`, the delete computes its preview, the per-table counts, inside its transaction ([Preview](#preview)). Through 2.3.7, `Table.delete()` logged the counts before opening its transaction; only the DELETEs and the question whether to commit were inside it. `prompt` still defaults to `dj.config["safemode"]`, which is on by default.
    - `Table.delete()` and `Diagram.delete()` take `verify`: the delete compares the number of rows it deleted from each table with the expected counts, and rolls back on any difference ([Delete execution](#delete-execution)).
    - `Table.delete()` and `Part.delete()` default to `part_integrity="cascade"`, like `Diagram.cascade()`, so a plain `seed.delete()` deletes exactly what a plain `Diagram.cascade(seed)` previews. Through 2.3.7, both defaulted to `"enforce"`, and a delete that reached part rows without their master rows raised. From 2.4, it deletes the whole entity instances: `(Session.Trial & key).delete()` deletes the selected trials' sessions, all their trials, and what depends on them. Pass `part_integrity="enforce"` to keep the 2.3.7 refusal; preview with `Diagram.cascade(seed).counts()`, and delete with `verify`, to see and check what is deleted.
    - `Part.delete(part_integrity=m)` is `Diagram.cascade(self, part_integrity=m).delete()`, like any table's. Through 2.3.7, with `"enforce"` it raised "Cannot delete from a Part directly" before any traversal, also for a seed that selects no rows; from 2.4 the cascade raises, with the message below, whenever the seed selects a part row.

    Kept from 2.3.5 and 2.3.7:

    - with `"enforce"`, `Diagram.cascade()` raises `DataJointError` while it is built, and `Table.delete()` before deleting anything, when the cascade reaches a part row without its master row: "Attempt to delete part table ... before its master ...: N master row(s) would be kept while losing part rows";

    - with `"cascade"`, a master joins the delete only if one of its part rows did ([#1591](https://github.com/datajoint/datajoint-python/issues/1591); [G1](traversal-shapes.md#g1-part-to-master-lift)), and a part-of-part chain with renamed attributes lifts to its master ([#1429](https://github.com/datajoint/datajoint-python/issues/1429); [G7](traversal-shapes.md#g7-part-of-part-with-renamed-attributes));
    - a condition is never passed to a child across a nullable foreign key, by attribute name across a renamed one, or when it reads an attribute the child does not inherit through the foreign key, such as a secondary attribute of the parent ([#1590](https://github.com/datajoint/datajoint-python/issues/1590); [S3](traversal-shapes.md#s3-nullable-foreign-key-sharing-a-primary-key-column), [S4](traversal-shapes.md#s4-renamed-foreign-key), [S7](traversal-shapes.md#s7-diamond-reached-through-a-secondary-foreign-key));
    - a `dj.Top` seed is replaced by the keys it selects ([#1589](https://github.com/datajoint/datajoint-python/issues/1589), [#1784](https://github.com/datajoint/datajoint-python/issues/1784); [K4](traversal-shapes.md#k4-djtop-seed));
    - a seed restricted by another query, including one of its descendants, deletes the rows it selects ([#1610](https://github.com/datajoint/datajoint-python/issues/1610); [K1](traversal-shapes.md#k1-seed-restricted-by-a-descendant)).

**Parts with no required foreign key to their master.** The entity-instance step applies to the parts that reference their master through a chain of required foreign keys: a foreign key that is not nullable to the master, or to another part of the same master that does, in the primary key or not, possibly under renamed attributes. From 2.4, a part with no such chain is refused at declaration, and so is a part whose foreign keys inside its group can reach another instance ([schema rules](diagram.md#schema-rules-at-declaration); [#1619](https://github.com/datajoint/datajoint-python/issues/1619)). A part with no such chain declared earlier loads with a warning and is a plain table for the rows in every mode, though it is still ordered with its master's group: with `"cascade"` it does not bring its master into the delete, and `"enforce"` never raises on its account ([G6](traversal-shapes.md#g6-a-part-its-master-does-not-own)).

**Cycles of groups.** In every DataJoint schema, master-part groups, each master taken with its parts, do not depend on each other in a cycle ([schema rules](diagram.md#schema-rules-at-declaration)), so a cascade can always delete each group in one place in its order. Earlier versions accepted a part whose reference closes such a cycle, by mistake; 2.4 refuses it at declaration ([#1619](https://github.com/datajoint/datajoint-python/issues/1619); [X2](traversal-shapes.md#x2-group-cycle-refused-at-declaration)). On a schema created earlier with such a cycle, a cascade whose tables contain the cycle raises `DataJointError` naming it, other cascades work, and dropping the part that closes the cycle repairs the schema ([Invalid schemas created before 2.4](diagram.md#invalid-schemas-created-before-24)).

## Preview

`Diagram.cascade(...)` is symbolic. It holds restrictions, not rows, and reads nothing from the database until `counts()`, iteration, or `d[T]` evaluates them, with two exceptions: the keys of a `dj.Top` seed are read while the diagram is built, and so, with `"cascade"`, are the master keys of a [group declared before 2.4 that 2.4 refuses](diagram.md#parts-declared-before-24-that-24-refuses). With `"enforce"` or `"ignore"`, building the preview also runs [their comparison](diagram.md#part_integrity-in-each-direction): it compares the reached rows of each part table that is the seed or that the cascade reaches through a foreign key from outside its group with the master rows the cascade holds, none when the master table is not one of its nodes. If a part row's master row is not among them, `"enforce"` raises and `"ignore"` logs its warning.

**The preview as a separate step.** A delete can be previewed before it runs, outside its transaction: build the cascade, inspect it with `counts()`, iteration, or `d[T]`, and then delete it, by its own `delete()` or by `Table.delete()` on the same seed with the same `part_integrity`. This is the recommended dry run for a delete that runs unattended, such as one in a script. Delete with `verify=True`, so that the delete rolls back if it removes a different number of rows from any table than the preview counted, and with `prompt=False`, so that it asks nothing:

```python
cascade = dj.Diagram.cascade(Session & {"subject_id": 1})
cascade.counts()                            # the preview
cascade.delete(verify=True, prompt=False)   # a separate step, checked against the preview
```

**The preview inside the delete.** With `prompt=True`, the delete also shows a preview inside its transaction: the per-table counts, then the DELETEs, then a question whether to commit, with the transaction held open until it is answered ([Delete execution](#delete-execution)). `prompt` defaults to `dj.config["safemode"]`, which is on by default, so a delete asks before it commits unless it gets `prompt=False` or safemode is off.

!!! version-changed "Changed in 2.4"
    Through 2.3.7, the preview also read, while it was built, the keys of every lifted master and of every seed restricted by a subquery. From 2.4 only the delete materializes them.

Its nodes are every table the cascade can reach, including tables with zero matching rows. `prune()` and `remove()` take tables out only of a copy, which is not closed downward and cannot be deleted, and delete no data. `remove()` is refused because a delete must keep every table it can reach; `prune()`, because a table empty when the preview is built can gain rows before the delete runs. The counts of a preview equal the counts the delete then removes, unless the data change in between.

## Delete execution

`Table.delete()` and `Diagram.delete()` run these steps inside one transaction. Before the transaction opens, they check `verify`: with `verify=True`, the delete raises when there are no counts to compare with, `Diagram.delete()` when `counts()` was never called on the diagram, and `Table.delete()` always, before it builds its cascade.

1. **Plan.** `Table.delete()` builds the cascade for the seed, as for the preview, inside the transaction; with `"enforce"`, building it runs the check, and raises before any DELETE if it fails; with `"ignore"`, building it logs the [warning](diagram.md#the-ignore-warning) if it splits an instance, there, before any DELETE. `Diagram.delete()` uses the diagram's own plan, the combined plan for a `+`, `*`, or `-`, and reads the closed-downward flag the diagram carries; if the diagram is not closed downward, it raises before any DELETE.
2. **Materialize.** Replace every restriction that uses a table not upstream of its own table by the keys it selects, in a temporary table on the server, and, for each `"enforce"` cascade, the master rows its check compares (next section).
3. **Check again.** For each `"enforce"` cascade in the plan, on its own, run its check again: each row of a part table the check compares must have its master row among the master rows that same cascade holds, the materialized keys, and the cascade must hold no rows of the part when the master is not one of its nodes. Rows that another operand of `+`, `*`, or `-` holds do not count. An `"enforce"` trace on the right of `-` runs its upward check again: every master row it holds must still come with all its part rows. A part row inserted since the cascade was built can make it fail; then roll back and raise before any DELETE. Nothing is compared for `"ignore"`: its [warning](diagram.md#the-ignore-warning) came from building the cascade, and the delete does not warn again.
4. **Delete.** With `prompt=True`, first show the per-table counts. Then delete table by table in reverse topological order: leaves first, the seed's table and other ancestors last. With `"cascade"`, parts are deleted as the re-expansion of their master's keys; with `"enforce"`, so is each part table the check compares ([The `"enforce"` plan at delete time](diagram.md#one-pass-over-the-graph-of-groups)).
5. **Verify.** With `verify`, compare the number of rows deleted from each table with its expected count: the diagram's last `counts()` for `verify=True`, or the given `dict` of counts. A table missing from either side counts as zero. If any count differs, roll back the whole delete and raise `DataJointError` naming each table whose count differs. Only counts are compared, never keys.
6. **Commit**, or roll back on any error. With `prompt=True`, the delete first asks whether to commit, with the transaction open, and rolls back unless the answer is yes. With `transaction=False`, the delete asks nothing, even with `prompt=True`, and neither commits nor rolls back: an enclosing transaction, if any, decides.

```mermaid
flowchart TB
    A[seed] --> B[build the cascade: D or D1, symbolic; enforce raises on a split, ignore warns]
    B --> P[preview, a separate step: counts, iteration; reads only]
    P --> K{closed downward?}
    K -- no --> E[raise, nothing deleted]
    K -- yes --> VT{verify=True without counts?}
    VT -- yes --> E
    VT -- no --> F[materialize restrictions that use tables not upstream]
    F --> C{holds an enforce cascade?}
    C -- yes --> D{each enforce cascade: every compared part row's master still held by it?}
    D -- no --> R[roll back and raise, nothing deleted]
    D -- yes --> S
    C -- no --> S{prompt?}
    S -- yes --> SC[show per-table counts] --> G
    S -- no --> G[DELETE in reverse topological order]
    G --> V{verify?}
    V -- yes --> VC{rows deleted per table equal the expected counts?}
    VC -- no --> R
    V -- no --> M{prompt, and transaction=True?}
    VC -- yes --> M
    M -- no --> T{transaction=False?}
    T -- no --> H[commit]
    T -- yes --> TE[leave commit or rollback to the enclosing transaction]
    M -- yes --> Q{commit?}
    Q -- yes --> H
    Q -- no --> N[roll back]
```

With `prompt=False`, the delete computes no preview of its own and asks nothing: it commits as soon as the DELETEs, and the comparison of `verify`, finish. With `prompt=True`, it shows the per-table counts inside its transaction and asks before committing; the transaction, and the locks it holds, stay open until the question is answered. `verify` and `prompt` combine: the counts are compared before the question is asked, so a delete whose counts differ rolls back without asking.

## Delete-time materialization

The restrictions of a cascade stay symbolic: each is a condition, passed from a parent or a subquery over the restrictions of other tables, or `True` for a table that holds all rows, and nothing is materialized unless a delete needs it ([Restrictions are conditions](diagram.md#restrictions-are-conditions)). Operations that only read the cascade, such as `counts()`, iteration, or an export of its rows, materialize nothing.

A delete runs bottom up: it deletes in reverse topological order, leaves first, children before parents. Each table's DELETE applies its restriction directly as the condition on that table's rows, and the restriction is evaluated when that DELETE runs. If it reads a table deleted earlier, or its own table, the earlier DELETE changes what it selects.

**The rule.** A restriction that uses any table that is not upstream of its node is materialized before the first DELETE, inside the transaction: replaced by the keys it selects, held in a temporary table on the database server. Upstream means a proper ancestor, so such a table is the node's own table, one of its descendants, or a table that is neither ancestor nor descendant, which a `+`, `*`, or `-` may delete first. A restriction that uses only tables upstream of its node stays a subquery, because the delete runs bottom up and deletes those tables after the node. A string condition that contains a subquery is materialized whatever it reads. Materialized keys are never read into the client and sent back as `IN` lists. The cases that follow from the rule:

- **Master lifts**, with `"cascade"`: a master restricted by its parts, which are deleted before it.
- **Seeds or conditions that read tables other than ancestors.** A seed restricted by a descendant ([K1](traversal-shapes.md#k1-seed-restricted-by-a-descendant)) would match nothing and leave its rows in place. An anti-restriction by such a table would select more rows once that table's rows are deleted, since `NOT EXISTS` then finds nothing, and delete rows the cascade does not hold. In `dj.Diagram.cascade(Session - Flag) + dj.Diagram.cascade(Flag & {"flag_id": 1})`, `Flag` is a sibling of `Session` and may be deleted first ([K3](traversal-shapes.md#k3-seed-kinds-give-the-same-rows)).
- **Self-referencing restrictions**, such as the seed of [K2](traversal-shapes.md#k2-self-referencing-seed).
- **The rows a difference keeps.** In `d1 - d2`, a node's restriction is `d1`'s less the rows of `d2`'s, so it reads the tables `d2`'s restriction reads. When `d2` is a trace, most of those are descendants of the node, which the delete deletes first; left live, `d2` would select fewer rows and the DELETE would remove rows `d2` holds ([K8](traversal-shapes.md#k8-diagram-difference)).

One requirement is added, not derived from the rule: for each `"enforce"` cascade, the master rows it holds, for every master whose parts its check compares, are materialized, so that the check run again and the part DELETEs use the same master keys ([Concurrency](#concurrency)).

Terms inherited from a parent through a foreign key stay symbolic: the parent is deleted after its children, and its own restriction is either symbolic over its ancestors or already materialized. The full rule, and what the temporary tables need on each backend, are in [Materialization at delete time](diagram.md#materialization-at-delete-time).

On MySQL, materializing a self-referencing restriction also avoids error 1093, the refusal of a DELETE whose condition has a subquery on the table being deleted. PostgreSQL evaluates such a subquery against the statement's snapshot, so it would be stable there; the engine materializes it on both backends, for one behavior.

## Concurrency

With `"cascade"` and `"enforce"`, each part is deleted as the re-expansion of its master's restriction, not by the terms it reached on its own; with `"enforce"`, the delete rewrites the plan this way after the check passes. That restriction is materialized when it holds a lift, or when the check of an `"enforce"` cascade compares the master's parts; a master reached only from its parents stays symbolic, and its parents still hold their rows. A part row that another session inserts during the delete is therefore deleted only together with its master. If its master is not being deleted, the row stays; if it references a row that is being deleted, that row's DELETE fails on its foreign key (`ON DELETE RESTRICT`). If its master is being deleted and the part DELETE has already run, the master's DELETE fails on the part's foreign key. Either way the transaction rolls back, and no entity instance is split ([Concurrency](diagram.md#concurrency)). With `"enforce"`, the check run again inside the transaction also catches a part row committed since the cascade was built, and rolls back with the check's error; a part row committed after the check reads is caught by the foreign keys instead, as above. With `verify`, a row inserted since the counts were taken that the delete's restrictions select changes the number of rows deleted from its table, and the delete rolls back and raises. With `"ignore"`, parts are plain tables, and a part row inserted during the delete can be deleted without its master. The delete does not compare again: the [`"ignore"` warning](diagram.md#the-ignore-warning) was decided when the cascade was built, and `"ignore"` already permits a split, so a part row committed since then is not reported.

A foreign-key error during a cascade reports two likely causes: a row inserted concurrently, or a downstream table the connection cannot see.

## Worked example: a seed restricted by a descendant

With the [K1](traversal-shapes.md#k1-seed-restricted-by-a-descendant) schema, the seed `Subject & (Session & "quality = 0")` selects subjects 1 and 2.

1. **Plan.** `Subject` holds the seed. `Session` holds `Session & R(Subject).proj()`, and so on down: `Trial` and `Flag`.
2. **Materialize.** The seed reads `Session`, which is deleted before `Subject`, so it is replaced by the keys of subjects 1 and 2. The other restrictions are inherited from parents and stay symbolic.
3. **Delete.** `Trial`, `Flag`, and `Session` rows of subjects 1 and 2 are deleted first, then `Subject` rows 1 and 2.

Without step 2, the DELETE on `Subject` would run after the sessions of quality 0 were gone, match nothing, and leave subjects 1 and 2 in place ([#1496](https://github.com/datajoint/datajoint-python/issues/1496)).

The [Traversal Shape Catalog](traversal-shapes.md) gives the rows for the other shapes: lifts ([G1](traversal-shapes.md#g1-part-to-master-lift)), part-of-part chains ([G2](traversal-shapes.md#g2-part-of-part-with-two-chains)), merge tables ([G5](traversal-shapes.md#g5-merge-table)), a part with its own primary key ([G9](traversal-shapes.md#g9-part-with-its-own-primary-key)), and, for parts declared before 2.4 that 2.4 refuses, a second reference to the master ([G3](traversal-shapes.md#g3-a-second-renamed-foreign-key-to-its-own-master)) and chained instances ([G4](traversal-shapes.md#g4-renamed-sibling-foreign-key-chained-across-three-instances)).

## Limitations

- **Materialization cost.** A delete holds, in temporary tables on the server, one key per selected row of every restriction the rule materializes. A preview holds none.
- **Temporary-table privilege.** A delete that materializes anything creates temporary tables, so the connection needs `CREATE TEMPORARY TABLES` on MySQL, or `TEMP` on PostgreSQL, which `PUBLIC` has by default. Through 2.3.7, a delete needed only `SELECT` and `DELETE` ([Materialization at delete time](diagram.md#materialization-at-delete-time)).
- **Groups declared before 2.4 that 2.4 refuses.** With `"cascade"`, the master keys of such a group are read while the diagram is built, once per round of its local fixpoint ([Parts declared before 2.4 that 2.4 refuses](diagram.md#parts-declared-before-24-that-24-refuses)). No group declared in 2.4 needs this.
- **Enforce cost.** With `part_integrity="enforce"`, building the cascade runs one query for each Part table it reaches, comparing the reached part rows with the reached master rows. A Part table reached only through the [free foreign keys](diagram.md#bounded-expansions-max_steps) of its group, and not seeded, is skipped, because its reached rows belong to the instances of rows the check already covers. Every other Part table it reaches is compared, and, for a delete, its master's keys are materialized and compared again inside the transaction. Cascade **preview** pays the cost of the first comparison.
- **Ignore warning cost.** Building a cascade with `"ignore"` runs the first comparison of `"enforce"`, to decide whether to warn (upward costs are in [The `"ignore"` warning](diagram.md#the-ignore-warning)): one query per Part table it reaches that `"enforce"` would compare, and none in the common case, a seed at a master or at a table whose parts are reached only through free foreign keys. It materializes nothing, and the delete runs no comparison for `"ignore"`.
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
