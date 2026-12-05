# Master-Part Relationships Specification

!!! tip "Looking for a task-oriented guide?"
    See [Master-Part Tables](../../how-to/master-part.ipynb/) for step-by-step examples.

## Overview

Master-Part relationships model compositional data where a master entity contains multiple detail records. Part tables provide a way to store variable-length, structured data associated with each master entity while maintaining strict referential integrity.

---

## 1. Definition

### 1.1 Master Table

Any table class (`Manual`, `Lookup`, `Imported`, `Computed`) can serve as a master:

```python
@schema
class Session(dj.Manual):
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
class Session(dj.Manual):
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

- Automatically inherits master's primary key
- Creates foreign key constraint to master
- Enforces ON DELETE RESTRICT (by default)

### 1.5 Ownership

A part must reference its master **in its primary key**, directly (`-> master`, possibly renamed, as `-> master.proj(m_id="session_idx")`) or through another part of the same master that does. The master then **owns** the part. A part that references its master only through a secondary or nullable foreign key, or not at all, is refused at declaration with `DataJointError`, before any table is created.

The part's attributes that carry the master's key are its **owning attributes**. A master row and the part rows whose owning attributes equal its key form one **entity instance**: they are inserted together and deleted together. When a part references its master in its primary key more than once, an owning chain with no renamed reference (`-> master`, or a reference to a part owned that way) decides the owning attributes. The [Diagram specification](diagram.md#owned-parts-and-entity-instances) gives the full rule, and the references a part may make to other rows of its own master or of a sibling part.

```python
@schema
class Session(dj.Manual):
    definition = """
    subject_id : varchar(16)
    session_idx : int16
    """

    class Trial(dj.Part):          # owned: -> master in the primary key
        definition = """
        -> master
        trial_idx : int32
        """

    class Lick(dj.Part):           # owned through Trial, an owned part
        definition = """
        -> Session.Trial
        lick_idx : int32
        """
```

!!! version-changed "Changed in 2.4"
    A part that its master does not own is refused at declaration. Through 2.3 it was accepted. One declared earlier still loads, with a warning, and behaves as a plain table: deleting it with `part_integrity="cascade"` does not delete its master, and `"enforce"` never excludes on its account.

### 1.6 In Diagrams

`dj.Diagram` draws a master and its parts in one shaded, unlabeled group, and names each part without its master's prefix inside it (`Trial`, not `Session.Trial`). See [Master-Part Grouping](diagram.md#master-part-grouping) in the Diagram specification.

---

## 2. Integrity Constraints

### 2.1 Compositional Integrity

Master-Part relationships enforce **compositional integrity**:

1. **Existence**: Parts cannot exist without their master
2. **Cohesion**: Parts should be deleted/dropped with their master
3. **Atomicity**: Master and parts form a logical unit
4. **Transitive completeness**: a dependency on the master is a dependency on all of its parts

For Computed and Imported tables, a master and its parts are inserted
atomically: `populate()` wraps each `make()` call in a transaction, so the
master and all of its parts commit together or not at all. For Manual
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

### 3.3 Computed Tables with Parts

In `make()` methods, use `self.insert1()` for master and `self.PartName.insert()` for parts:

```python
class ProcessedSession(dj.Computed):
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

An auto-populated master introduces new dimensions only through its parts. A `Computed` or `Imported` table's primary key comes entirely from its dependencies, because `populate()` calls `make()` once per key of its key source. When one `make()` call produces several results that each need an identifier, that identifier goes in a part table, and the master row records the call as a whole.

The master row is also what records that the computation ran. A computation that yields zero items still inserts its master row, with no part rows. If the items were stored in the master table itself, a call that yields none would leave no row, and its key would be computed again on every `populate()`.

A part's key does one of two things:

- **It adds an attribute**, a new dimension, as `blob_idx` does below. The part is underlined in the diagram, and the edge from its master is thin.
- **It adds no attribute of its own**, because it has one row per row of another table, as `Spectrum` below has one row per `Scan`. The edge from that table is thick, and the part is not underlined.

```python
@schema
class Detection(dj.Computed):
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
class Analysis(dj.Computed):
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

Direct deletion from Part tables is controlled by `part_integrity`:

```python
def delete(self, part_integrity: str = "enforce", ...) -> int
```

| Value | Behavior |
|-------|----------|
| `"enforce"` | (default) Error if parts deleted without masters |
| `"ignore"` | Allow deleting parts without masters (breaks integrity) |
| `"cascade"` | Also delete masters when parts are deleted |

### 4.3 Default Behavior (enforce)

```python
# Error: Cannot delete from Part directly
Session.Trial.delete()
# DataJointError: Cannot delete from a Part directly.
# Delete from master instead, or use part_integrity='ignore'
# to break integrity, or part_integrity='cascade' to also delete master.
```

A delete that starts at another table can also reach a Part table through the cascade. If it would delete part rows whose master rows it does not also delete, `delete()` raises an error before anything is deleted. The `dj.Diagram.cascade()` preview does not raise: it holds the reached part rows, excludes the rest of their masters' instances, and is then not closed downward, so its own `delete()` raises the same way ([Cascade](cascade.md#part_integrity-modes)):

```python
# Suppose Session.Trial also declared `-> Stimulus`.
# Deleting a stimulus reaches its trials, but not their sessions:
(Stimulus & {'stimulus_id': 3}).delete()
# DataJointError: Cannot delete with part_integrity="enforce": the delete reaches
# rows of the part table ... without their master rows in ...
```

!!! version-changed "Changed in 2.3.7"
    This check compares rows and runs before deleting. Through 2.3.6, it ran after the deletes and compared tables, so a cascade that also deleted other rows of the master table was not caught.

!!! version-changed "Changed in 2.4"
    `dj.Diagram.cascade()` with `"enforce"` no longer raises while it is built; the error comes from `delete()`, of the table or of the diagram. Through 2.3.7, the preview raised "Attempt to delete part table ... before its master ...".

### 4.4 Breaking Integrity (ignore)

```python
# Allow direct part deletion (master retains incomplete parts)
(Session.Trial & {'trial_idx': 1}).delete(part_integrity="ignore")
```

**Use cases:**

- Removing specific invalid trials
- Partial data cleanup
- Testing/debugging

**Warning:** This leaves masters with incomplete part data.

### 4.5 Cascade to Master (cascade)

```python
# Delete parts AND their masters
(Session.Trial & condition).delete(part_integrity="cascade")
```

**Behavior:** The restricted part rows identify their master rows, through the part's owning attributes ([§1.5](#15-ownership)), and those masters join the delete. Every part row of those masters is then deleted with them, so the entire entity instance (master plus all its part rows) is deleted, not just the originally restricted part rows. A master joins only if at least one of its part rows was reached.

A master is never itself a part ([§7.4](#74-avoiding-deep-nesting)), so the step does not continue upward. From 2.4, each master's group is handled once, in one pass over the diagram. Groups whose parts reference other entity instances of the same master are repeated until no new master rows are added ([iterating groups](diagram.md#iterating-groups)). The [Cascade Specification](cascade.md#part_integrity-modes) gives the exact rows.

### 4.6 Behavior Matrix

| Operation | Result |
|-----------|--------|
| `Master.delete()` | Deletes master + all parts |
| `Part.delete()` | Error (default) |
| `Part.delete(part_integrity="ignore")` | Deletes parts only |
| `Part.delete(part_integrity="cascade")` | Deletes parts + masters |

---

## 5. Drop Operations

### 5.1 Drop Master

Dropping a master table also drops all its part tables:

```python
Session.drop()  # Drops Session AND Session.Trial
```

### 5.2 Drop Part Directly

Part tables cannot be dropped directly by default:

```python
Session.Trial.drop()
# DataJointError: Cannot drop a Part directly. Drop master instead,
# or use part_integrity='ignore' to force.

# Override with part_integrity="ignore"
Session.Trial.drop(part_integrity="ignore")
```

**Note:** `part_integrity="cascade"` is not supported for drop (too destructive).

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
class Master(dj.Manual):
    class Detail(dj.Part):      # Singular, descriptive
        ...
    class Items(dj.Part):       # Or plural for collections
        ...
```

### 7.3 Part Primary Keys

Include minimal additional keys beyond master reference:

```python
class Session(dj.Manual):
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
class Session(dj.Manual):
    definition = """..."""
    class Trial(dj.Part):
        definition = """..."""

@schema
class TrialEvent(dj.Manual):  # Not a Part, but references Trial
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
| "Cannot delete from Part directly" | Called Part.delete() with part_integrity="enforce" | Delete from master, or use part_integrity="ignore" or "cascade" |
| "Cannot drop Part directly" | Called Part.drop() with part_integrity="enforce" | Drop master table, or use part_integrity="ignore" |
| "Cannot delete with part_integrity="enforce": the delete reaches rows of the part table ..." from `Table.delete()`, or "This diagram cannot be deleted ... part_integrity="enforce" and reaches rows of the part table ..." from a diagram's `delete()` (through 2.3.7, "Attempt to delete part table ... before its master ...") | A cascade would delete part rows without their master rows (raised before anything is deleted; from 2.4 the `dj.Diagram.cascade()` preview does not raise) | Delete from the master, or use part_integrity="cascade" |
