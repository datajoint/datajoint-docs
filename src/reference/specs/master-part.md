# Master-Part Relationships Specification

!!! tip "Looking for a task-oriented guide?"
    See [Master-Part Tables](../../how-to/master-part.ipynb/) for step-by-step examples.

## Overview

Master-Part relationships model compositional data where a master entity contains multiple detail records. Part tables provide a way to store variable-length, structured data associated with each master entity while maintaining strict referential integrity.

---

## 1. Definition

### 1.1 Master Table

Any table class (`Lookup`, `Entry`, `Ingest`, `Compute`) can serve as a master:

```python
@schema
class Session(dj.Entry):
    definition = """
    subject_id : varchar(16)
    session_idx : int16
    ---
    session_date : date
    """
```

### 1.2 Part Table

Part tables are nested classes inheriting from `dj.Part`:

```python
@schema
class Session(dj.Entry):
    definition = """
    subject_id : varchar(16)
    session_idx : int16
    ---
    session_date : date
    """

    class Trial(dj.Part):
        definition = """
        -> master
        trial_idx : int32
        ---
        stimulus : varchar(32)
        response : varchar(32)
        """
```

### 1.3 SQL Naming

| Python | SQL Table Name |
|--------|----------------|
| `Session` | `schema`.`session` |
| `Session.Trial` | `schema`.`session__trial` |

Part tables use double underscore (`__`) separator in SQL.

### 1.4 Master Reference

Within a Part definition, reference the master using:

```python
-> master        # lowercase keyword (preferred)
-> Session       # explicit class name
```

The `-> master` reference:

- Copies the master's primary key into the part: into its primary key when declared above `---`, as is usual, or as secondary attributes when declared below it ([§1.5](#15-belonging-to-the-master))
- Creates foreign key constraint to master
- Enforces ON DELETE RESTRICT (by default)

### 1.5 Belonging to the Master

A part must reference its master through a **required foreign key**: a foreign key that is not nullable, to the master, or to another part of the same master that references the master this way. The foreign key may be in the part's primary key or among its secondary attributes, and may rename attributes, as `-> master.proj(m_id="session_idx")`. This is the only requirement for a part to belong to its master. A part whose references to its master, directly or through other parts, are all nullable, or that has none, is refused at declaration with `DataJointError`, before any table is created ([#1619](https://github.com/datajoint/datajoint-python/issues/1619)).

The foreign keys from the part to its master lead, directly or through other parts, to exactly one master row for each part row: the part's **chain of required foreign keys**. Each link of the chain may be in the primary key or among the secondary attributes. When every link lies in the primary key, the part carries the master's key in its own attributes. When the chain passes through a part that holds the master's key among its secondary attributes, such as `Segment` below, a part beyond it holds no attribute of the master's key: it reaches its master row by joining along the chain. A master row and the part rows whose chain leads to it form one **entity instance**: they are inserted together and deleted together, and membership, cascades, and `part_integrity` follow the chain either way.

A part may have any number of references inside its group, to its master and to other parts of the same master, as long as every chain of foreign keys from the part to its master leads to one and only one entry of the master. Each entry of the master is independent of the other entries: a part row may refer only to rows of its own entity instance, never to another row of its master table or to a part row of another instance. A master and its parts sit at the same level, so this is the same rule as the one against a table referencing itself.

DataJoint checks this by inspecting the definitions when the part is declared, never row by row. Every reference of the part inside its group must reach the same row of the same member of the group through the same attributes of the part; when the definitions do not show this, the declaration is refused. A part with a single reference inside its group always passes: it follows one chain and may reference any part of its master, including one like `Segment` below, which holds the master's key only among its secondary attributes. Several references pass when they agree: `-> master` beside `-> Session.Trial` is accepted, because both name the session through `subject_id` and `session_idx`. A part that references the master directly cannot also reference `Segment`: the segment's session is named by its secondary attributes, which a foreign key cannot copy, so nothing in the definitions keeps the two sessions the same. A second, renamed reference to the master (`-> master.proj(other_session="session_idx")`), a renamed reference to a sibling part that can point into another instance, and two references to the master that map its key onto different attributes are refused too. Each is refused at declaration with a `DataJointError` that states the principle and names the references that could reach different entries of the master. The check looks only at the part being declared: a part declared before 2.4 that reaches the master by two routes is not checked when a new part references it or a part below it. Such schemas are left to review; declare the older part again. Attributes that no reference inside the group brings open no chain: a part below `Segment` may hold an attribute of its own named like the master's key. To relate an entity instance to another row of its master table, declare the relation in a table downstream of the master. The [Diagram specification](diagram.md#schema-rules-at-declaration) states the rule exactly.

A master and its parts form a **group**, which acts as one node in the schema's graph. The groups must not depend on each other in a cycle, just as tables must not depend on each other through foreign keys in a cycle. A part may reference its master, another part of the same master, or a table that does not depend on its master. A part that references a table downstream of its own master, or two masters whose parts reference each other's masters, would form a cycle, and the declaration raises `DataJointError` naming the part, the referenced table, and the cycle ([Schema rules](diagram.md#schema-rules-at-declaration)).

The usual form puts `-> master` in the part's primary key. A part can also have a primary key of its own and reference its master through a required secondary foreign key:

```python
@schema
class Session(dj.Entry):
    definition = """
    subject_id : varchar(16)
    session_idx : int16
    """

    class Trial(dj.Part):          # -> master in the primary key
        definition = """
        -> master
        trial_idx : int32
        """

    class Lick(dj.Part):           # through Trial, a part of the same master
        definition = """
        -> Session.Trial
        lick_idx : int32
        """

    class Segment(dj.Part):        # its own primary key; -> master is secondary
        definition = """
        segment_id : uuid
        ---
        -> master
        onset : float64
        """
```

Each `Segment` row belongs to the session that its secondary attributes `subject_id` and `session_idx` name. Deleting the session deletes its segments, and deleting a segment with the default `part_integrity="cascade"` deletes its session, with all its parts. Another part of `Session` can reference `Segment`: its rows then hold `segment_id` and no attribute of the session's key, and belong to the session of their segment, through the chain. Changing a part's secondary foreign key to its master with `update1()` moves the row to another entity instance: it is a deliberate exception to compositional integrity, like the others listed in [§4.4](#44-breaking-integrity-ignore).

!!! version-changed "Changed in 2.4"
    A part with no required foreign key to its master is refused at declaration, and so is a part whose foreign keys to its master or to other parts of the same master can reach another entity instance ([#1619](https://github.com/datajoint/datajoint-python/issues/1619)). Through 2.3 both were accepted. Schemas created before 2.4 are expected to comply with these rules; the library does not check them at run time ([Schemas created before 2.4](diagram.md#invalid-schemas-created-before-24)).

!!! version-changed "Fixed in 2.4"
    Earlier versions did not check that groups form no cycle, and accepted by mistake a part whose reference closes one ([#1619](https://github.com/datajoint/datajoint-python/issues/1619)). 2.4 refuses it at declaration. Schemas created before 2.4 are expected to comply; the library does not check them at run time ([Schemas created before 2.4](diagram.md#invalid-schemas-created-before-24)).

### 1.6 In Diagrams

`dj.Diagram` draws a master and its parts in one shaded, unlabeled group, and names each part without its master's prefix inside it (`Trial`, not `Session.Trial`). See [Master-Part Grouping](diagram.md#master-part-grouping) in the Diagram specification.

---

## 2. Integrity Constraints

### 2.1 Compositional Integrity

Master-Part relationships enforce **compositional integrity**:

1. **Existence**: Parts cannot exist without their master
2. **Cohesion**: Parts are deleted with their master; dropping a master drops its parts
3. **Atomicity**: Master and parts form a logical unit
4. **Transitive completeness**: a dependency on the master is a dependency on all of its parts

For Compute and Ingest tables, a master and its parts are inserted
atomically: `populate()` wraps each `make()` call in a transaction, so the
master and all of its parts commit together or not at all. For Entry
master-part sets this atomicity is a convention rather than an enforced
guarantee — insert the master and its parts within a single transaction
(`with schema.connection.transaction:`) to preserve it. Deletion cascades in either
case: deleting a master also deletes its parts.

Because a populated master therefore reaches a complete composite, downstream
tables *typically* reference the master alone and rely on the whole composite
being present. A foreign key to a specific part is still legal — and common in
practice — but is often unnecessary when the composite as a whole is what
matters.

### 2.2 Foreign Key Behavior

Part tables have implicit foreign key to master:

```sql
FOREIGN KEY (master_pk) REFERENCES master_table (master_pk)
ON UPDATE CASCADE
ON DELETE RESTRICT
```

The `ON DELETE RESTRICT` prevents orphaned parts at the database level.

---

## 3. Insert Operations

### 3.1 Master-First Insertion

Master must exist before inserting parts:

```python
# Insert master
Session.insert1({
    'subject_id': 'M001',
    'session_idx': 1,
    'session_date': '2026-01-08'
})

# Insert parts
Session.Trial.insert([
    {'subject_id': 'M001', 'session_idx': 1, 'trial_idx': 1, 'stimulus': 'A', 'response': 'left'},
    {'subject_id': 'M001', 'session_idx': 1, 'trial_idx': 2, 'stimulus': 'B', 'response': 'right'},
])
```

### 3.2 Atomic Insertion

For atomic master+parts insertion, use transactions:

```python
with schema.connection.transaction:
    Session.insert1(master_data)
    Session.Trial.insert(trials_data)
```

### 3.3 Compute Tables with Parts

In `make()` methods, use `self.insert1()` for master and `self.PartName.insert()` for parts:

```python
class ProcessedSession(dj.Compute):
    definition = """
    -> Session
    ---
    n_trials : int32
    """

    class TrialResult(dj.Part):
        definition = """
        -> master
        -> Session.Trial
        ---
        score : float32
        """

    def make(self, key):
        trials = (Session.Trial & key).fetch()
        results = process(trials)

        self.insert1({**key, 'n_trials': len(trials)})
        self.TrialResult.insert(results)
```

#### Parts carry new dimensions

An auto-populated master introduces new dimensions only through its parts. A `Compute` or `Ingest` table's primary key comes entirely from its dependencies, because `populate()` calls `make()` once per key of its key source. When one `make()` call produces several results that each need an identifier, that identifier goes in a part table, and the master row records the call as a whole.

The master row is also what records that the computation ran. A computation that yields zero items still inserts its master row, with no part rows. If the items were stored in the master table itself, a call that yields none would leave no row, and its key would be computed again on every `populate()`.

A part's key does one of two things:

- **It adds an attribute**, a new dimension, as `blob_idx` does below. The part is underlined in the diagram, and the edge from its master is thin.
- **It adds no attribute of its own**, because it has one row per row of another table, as `Spectrum` below has one row per `Scan`. The edge from that table is thick, and the part is not underlined.

```python
@schema
class Detection(dj.Compute):
    definition = """
    -> Image
    ---
    num_blobs : int32
    """

    class Blob(dj.Part):
        definition = """
        -> master
        blob_idx : int32      # a new dimension within the detection
        ---
        x : float32
        y : float32
        """


@schema
class Analysis(dj.Compute):
    definition = """
    -> Recording
    """

    class Spectrum(dj.Part):
        definition = """
        -> master
        -> Recording.Scan     # one spectrum per scan of the recording
        ---
        power : <blob>
        """
```

See [Entity Integrity](../../explanation/entity-integrity.md#autopopulated-tables-introduce-dimensions-only-through-part-tables) for the rule and its reasoning.

---

## 4. Delete Operations

### 4.1 Cascade from Master

Deleting from master cascades to parts:

```python
# Deletes session AND all its trials
(Session & {'subject_id': 'M001', 'session_idx': 1}).delete()
```

### 4.2 Part Integrity Parameter

`part_integrity` decides how a delete treats master-part groups. It applies to the delete of every table, not only of Part tables, since a cascade from any table can reach part rows:

```python
def delete(self, part_integrity: str = "cascade", ...) -> dict[str, int]
```

| Value | Behavior |
|-------|----------|
| `"cascade"` | (default) Also delete masters when parts are deleted, with all their parts: whole entity instances |
| `"enforce"` | Error if parts would be deleted without masters |
| `"ignore"` | Follow foreign keys only, and allow deleting parts without their masters. Breaks entity integrity on purpose: can split entity instances, and building the cascade logs a warning when it does; never leaves a row that references a deleted one |

!!! version-changed "Changed in 2.4"
    `delete()` defaults to `part_integrity="cascade"`, for every table, Part tables included. Through 2.3.7, it defaulted to `"enforce"`, and a delete that reached part rows without their master rows raised. From 2.4, such a delete removes the whole entity instances ([§4.5](#45-cascade-to-master-cascade)). Pass `part_integrity="enforce"` to keep the 2.3.7 refusal ([§4.3](#43-refusing-a-split-enforce)). `seed.delete()` deletes exactly what `seed.cascade()` previews.

### 4.3 Refusing a Split (enforce)

`Part.delete()` is the delete of any table: `(Session.Trial & cond).delete(part_integrity=m)` is `(Session.Trial & cond).cascade(part_integrity=m).delete()`. With `"enforce"`, the cascade from part rows holds them without their master rows, since a master is never downstream of its own parts, so it raises before anything is deleted, unless the restriction selects no rows:

```python
Session.Trial.delete(part_integrity="enforce")
# DataJointError: Attempt to delete part table `lab`.`session__trial` before its
# master `lab`.`session`: 3 master row(s) would be kept while losing part rows.
# Delete from the master first, or use part_integrity='ignore' or 'cascade'.
```

A delete that starts at another table can also reach a Part table through the cascade. If it would delete part rows whose master rows it does not also delete, building the cascade raises the same error, so `delete()` raises before anything is deleted, and so does the `Table.cascade()` preview ([Cascade](cascade.md#part_integrity-modes)):

```python
# Suppose Session.Trial also declared `-> Stimulus`.
# Deleting a stimulus reaches its trials, but not their sessions:
(Stimulus & {'stimulus_id': 3}).delete(part_integrity="enforce")
# DataJointError: Attempt to delete part table `lab`.`session__trial` before its
# master `lab`.`session`: ...
```

Going down, a master row always brings all its part rows, so a part row without its master row is the only split a cascade can make, and the only one `"enforce"` checks.

!!! version-changed "Changed in 2.3.7"
    This check compares rows and runs before deleting, in `delete()` and in the cascade preview (`Diagram.cascade()` in 2.3.7, `Table.cascade()` from 2.4). Through 2.3.6, it ran after the deletes and compared tables, so a cascade that also deleted other rows of the master table was not caught.

!!! version-changed "Changed in 2.4"
    `Part.delete()` with `"enforce"` no longer raises its own error before any traversal. Through 2.3.7, it raised "Cannot delete from a Part directly", also for a restriction that selects no rows; from 2.4 the cascade raises the error above whenever the restriction selects a part row. The check runs again inside the delete's transaction, so a part row inserted concurrently cannot turn the delete into a split.

### 4.4 Breaking Integrity (ignore)

```python
# Delete trial 1 of every session; the sessions keep their other trials
(Session.Trial & {'trial_idx': 1}).delete(part_integrity="ignore")
```

`"ignore"` breaks entity integrity on purpose: a master row can stay with only some, or none, of its part rows. Use it only when you intend to split a master from its parts, for example to remove a few invalid part rows from an entity you keep. Like inserting directly into an auto-populated table with `allow_direct_insert=True`, changing a row with `update1()`, including a part's secondary foreign key to its master, which moves the row to another entity instance ([§1.5](#15-belonging-to-the-master)), or `delete_quick()` on a part table, it bypasses the pipeline's integrity rules: each such delete is a deliberate exception, for the pipeline's overall QA process to review ([Data Manipulation](data-manipulation.md#41-delete-method)).

When the delete does split an entity instance, building its cascade logs a warning, before any row is deleted, naming each part table it splits, its master table, and the number of master rows concerned. The delete itself does not warn again ([The `"ignore"` warning](diagram.md#the-ignore-warning)).

The delete is `seed.cascade(part_integrity="ignore").delete()`: the cascade follows foreign keys only, so it leaves no row that references a deleted one, but it does not keep master-part groups whole.

!!! version-changed "Changed in 2.4"
    A cascade built with `"ignore"` can be deleted by its own `delete()`. Through 2.3.7, no diagram could be deleted.

### 4.5 Cascade to Master (cascade)

```python
# Delete parts AND their masters
(Session.Trial & condition).delete(part_integrity="cascade")
```

**Behavior:** The restricted part rows identify their master rows, through the part's foreign keys to its master ([§1.5](#15-belonging-to-the-master)), and those masters join the delete. Every part row of those masters is then deleted with them, so the entire entity instance (master plus all its part rows) is deleted, not just the originally restricted part rows. A master joins only if at least one of its part rows was reached.

A master is never itself a part ([§7.4](#74-avoiding-deep-nesting)), so the step does not continue upward. From 2.4, each master's group is handled once, in one pass over the diagram: every foreign key inside a group stays inside one entity instance. The [Cascade Specification](cascade.md#part_integrity-modes) gives the exact rows.

### 4.6 Behavior Matrix

| Operation | Result |
|-----------|--------|
| `Master.delete()` | Deletes master + all parts |
| `Part.delete()` | Deletes parts + masters, with all their parts (default, `"cascade"`) |
| `Part.delete(part_integrity="enforce")` | Error, unless the restriction selects no rows |
| `Part.delete(part_integrity="ignore")` | Deletes parts only |

---

## 5. Drop Operations

Drop is a schema operation: it removes tables, with their definitions and all their rows. It takes no `part_integrity` argument: drop no longer checks part integrity, and `drop(part_integrity=...)` raises `DataJointError` saying so, before anything is dropped. Dropping a table drops every table that references it, directly or through other tables, and the master-part groups follow from that rule.

### 5.1 Drop Master

Dropping a master table also drops all its part tables, since every part references its master:

```python
Session.drop()  # Drops Session AND Session.Trial
```

### 5.2 Drop Part

A part table can be dropped like any other table. `Part.drop()` drops the part and every table that references it:

```python
Session.Trial.drop()  # Drops Session.Trial and the tables that reference it; Session stays
```

The master stays, and so do its other parts that do not reference the dropped part; a sibling part that references it is dropped with it. Each master row loses its rows in that part: the group loses a part, which is a change of the schema, not a split of entity instances. A part of another master that references the dropped table is dropped alone, in the same way, and its own group loses a part. With `safemode` on, `drop()` asks for confirmation, as for any table.

Dropping a part of an auto-populated (Ingest or Compute) master is allowed. Drop is a deliberate schema change, done with its own review. The master rows were computed together with the dropped part rows, so the stored results should be recomputed: delete the master rows and populate them again, or drop the master too.

!!! version-changed "Changed in 2.4"
    `drop()` and `Part.drop()` take no `part_integrity` argument, and raise `DataJointError` when one is passed. Through 2.3.7, `drop()` raised when the tables it would drop included a part without its master, such as a dependent part of another master, and `Part.drop()` raised, unless called with `part_integrity="ignore"`.

### 5.3 Schema Drop

Dropping schema drops all tables including masters and parts:

```python
schema.drop(prompt=False)
```

---

## 6. Query Operations

### 6.1 Accessing Parts

```python
# From master class
Session.Trial

# From master instance
session = Session()
session.Trial
```

### 6.2 Joining Master and Parts

```python
# All trials with session info
Session * Session.Trial

# Filtered
(Session & {'subject_id': 'M001'}) * Session.Trial
```

### 6.3 Aggregating Parts

```python
# Count trials per session
Session.aggr(Session.Trial, n_trials='count(trial_idx)')

# Statistics
Session.aggr(
    Session.Trial,
    n_trials='count(trial_idx)',
    n_correct='sum(response = stimulus)'
)
```

---

## 7. Best Practices

### 7.1 When to Use Part Tables

**Good use cases:**

- Trials within sessions
- Electrodes within probes
- Cells within imaging fields
- Frames within videos
- Rows within files

**Avoid when:**

- Parts have independent meaning (use regular FK instead)
- Need to query parts without master context
- Parts reference multiple masters

### 7.2 Naming Conventions

```python
class Master(dj.Entry):
    class Detail(dj.Part):      # Singular, descriptive
        ...
    class Items(dj.Part):       # Or plural for collections
        ...
```

### 7.3 Part Primary Keys

Include minimal additional keys beyond master reference:

```python
class Session(dj.Entry):
    definition = """
    session_id : int64
    ---
    ...
    """

    class Trial(dj.Part):
        definition = """
        -> master
        trial_idx : int32      # Only trial-specific key
        ---
        ...
        """
```

### 7.4 Avoiding Deep Nesting

Part tables cannot have their own parts. For hierarchical data:

```python
# Instead of nested parts, use separate tables with FKs
@schema
class Session(dj.Entry):
    definition = """..."""
    class Trial(dj.Part):
        definition = """..."""

@schema
class TrialEvent(dj.Entry):  # Not a Part, but references Trial
    definition = """
    -> Session.Trial
    event_idx : int16
    ---
    event_time : float32
    """
```

---

## 8. Implementation Reference

| File | Purpose |
|------|---------|
| `user_tables.py` | Part class definition |
| `table.py` | delete() with part_integrity |
| `schemas.py` | Part table decoration |
| `declare.py` | Part table SQL generation |

---

## 9. Error Messages

| Error | Cause | Solution |
|-------|-------|----------|
| "Attempt to delete part table ... before its master ..." | With part_integrity="enforce", a cascade, from a part table or any other table, reaches part rows without their master rows. Raised while the cascade (`Table.cascade()`) is built, so `delete()` raises before anything is deleted. Through 2.3.7, `Part.delete()` raised "Cannot delete from a Part directly" instead | Delete from the master, or drop part_integrity="enforce": the default, "cascade", deletes the whole instances ("ignore" splits them) |
| "part_integrity="enforce": the expansion holds rows of the master ... without all of their part rows ..." | With part_integrity="enforce", `expand(seed, "up")` or `Table.trace()` reaches master rows without all of their part rows | Use part_integrity="cascade", the default of `Table.trace()` |
