# Delete Data

Remove data safely with proper cascade handling.

## Basic Delete

Delete rows matching a restriction:

```python
# Delete specific subject
(Subject & {'subject_id': 'M001'}).delete()

# Delete with condition
(Session & "session_date < '2024-01-01'").delete()
```

## Cascade Behavior

Deleting a row automatically cascades to all dependent tables:

```python
# Deletes subject AND all their sessions AND all trials
(Subject & {'subject_id': 'M001'}).delete()
```

This maintains referential integrity—no orphaned records remain.

## Interactive and Production Deletes

The `prompt` parameter controls whether `delete()` asks for confirmation:

```python
# Uses dj.config['safemode'] setting (default behavior)
(Subject & key).delete()

# Explicitly skip confirmation
(Subject & key).delete(prompt=False)

# Explicitly require confirmation
(Subject & key).delete(prompt=True)
```

### Confirmation Prompt for Development

With `prompt=True`, `delete()` logs the row count of each affected table, opens a
transaction, runs the whole cascade inside it, and then, if any rows matched, asks
whether to commit.
Answering `yes` commits. Answering `no`, or pressing Enter, rolls everything back.
Any other answer repeats the question:

```text
[2026-01-15 10:30:00] `lab`.`subject` (1 tuples)
[2026-01-15 10:30:00] `lab`.`session` (5 tuples)
[2026-01-15 10:30:00] `lab`.`trial` (127 tuples)
[2026-01-15 10:30:00] Deleting 127 rows from `lab`.`trial`
[2026-01-15 10:30:00] Deleting 5 rows from `lab`.`session`
[2026-01-15 10:30:00] Deleting 1 rows from `lab`.`subject`
Commit deletes? [yes, No]:
```

This mode is meant for prototyping and development, where you watch the delete
happen and can back out of it.

!!! warning "The prompt waits inside an open transaction"
    When the question appears, the deletes have already run and the transaction stays
    open until someone answers. While it waits, other users' writes and schema changes
    on the affected tables may wait too, and reads can queue behind a waiting schema
    change such as `ALTER TABLE`. On a shared server, an unanswered prompt can stall
    other users. Through 2.3.6, pressing Ctrl-C at the prompt leaves the transaction
    open; from 2.3.7, it rolls the deletes back.

### Production Deletes

In production, decide what to delete before the delete runs. Preview the delete,
then run it with `prompt=False`, passing the counts of the preview:

```python
restricted = Session & {'subject_id': 'M001'}

# 1. Preview: reads the rows to delete, deletes nothing
counts = restricted.cascade().counts()
# {'`lab`.`session`': 3, '`lab`.`trial`': 45, '`lab`.`processed_data`': 45}

# 2. After reviewing the counts, delete without the prompt
restricted.delete(prompt=False, verify=counts)
```

With `verify=counts`, the delete compares the number of rows it deletes from each table
with the counts of the preview. If any count differs, because rows were added or deleted
in between, the delete rolls back and raises a `DataJointError`.

If you pass `part_integrity` to `delete()`, pass the same value to `cascade()`, so that
the preview covers the same rows. With `part_integrity="enforce"`, a cascade that would
delete a part row without also deleting its master row raises a `DataJointError`
("Attempt to delete part table ... before its master ..."). The preview raises the same
error, so `cascade(part_integrity="enforce")` tells you before you call `delete()`, and
`delete()` refuses before it deletes anything.

!!! version-changed "Changed in 2.4"
    `dj.Diagram.cascade()` is removed and raises a `DataJointError`. Preview a delete with
    `(Table & restriction).cascade()`. The default `part_integrity` of `delete()` is now
    `"cascade"` (it was `"enforce"`), and `cascade()` uses the same default: a delete that reaches part rows
    deletes their master rows and the masters' other part rows too. Pass
    `part_integrity="enforce"` to refuse such a delete instead. The `verify` argument of
    `delete()` is new in 2.4.

!!! version-changed "Changed in 2.3.7"
    Through 2.3.6, the `part_integrity` check ran only in `delete()`, after the deletes,
    and compared tables rather than rows: it raised an error only when rows were deleted
    from a part table and none from its master table. A cascade that also deleted other
    rows of the master table could commit part rows deleted without their master, and
    with `transaction=False` the rows were already deleted when the error was raised.
    The preview did not run the check.

`delete(prompt=False)` runs the cascade in a transaction and commits as soon as the
deletes finish. The preview and the delete are separate steps, so rows can change between
them. Without `verify`, the delete removes whatever matches the restriction when it runs.
[Inspecting Cascade Before Deleting](#inspecting-cascade-before-deleting) shows the
counts and a diagram of the affected tables, and how to iterate the cascade to see the
rows themselves. See [Deploy to Production](deploy-production.md) for turning off
`safemode` in production processes.

## Safe Mode Configuration

Control the default prompting behavior:

```python
import datajoint as dj

# Check current setting
print(dj.config['safemode'])

# Disable prompts globally (production processes)
dj.config['safemode'] = False

# Re-enable prompts
dj.config['safemode'] = True
```

Or temporarily override:

```python
with dj.config.override(safemode=False):
    (Subject & restriction).delete()
```

## Transaction Handling

Deletes are atomic—all cascading deletes succeed or none do:

```python
# All-or-nothing delete (default)
(Subject & restriction).delete(transaction=True)
```

Within an existing transaction:

```python
with schema.connection.transaction:
    (Table1 & key1).delete(transaction=False)
    (Table2 & key2).delete(transaction=False)
    Table3.insert(rows)
```

With `transaction=False`, `delete()` asks no confirmation, even with `prompt=True`.
Each `DELETE` takes effect as it runs, and `delete()` does not roll it back. Inside
your own transaction, as above, that transaction commits or rolls back the deletes.

`delete(prompt=False)` inside an open transaction also joins that transaction. With
`prompt=True` (the default while `safemode` is on) and the default `transaction=True`,
`delete()` raises a `DataJointError` inside an open transaction, because it cannot hold
its own transaction open for the prompt.

## Part Tables

A master row and its part rows form one entity, and a delete keeps the entity whole by
default. Deleting part rows also deletes their master rows and the masters' other part
rows:

```python
# Deletes the trials, their sessions, and the other trials of those sessions
(Session.Trial & key).delete()

# Usually clearer: delete from the master (cascades to parts)
(Session & key).delete()
```

Use `part_integrity` to control this behavior:

```python
# Refuse: raises DataJointError if part rows would be deleted without their masters
(Session.Trial & key).delete(part_integrity="enforce")

# Allow deleting part rows alone (breaks master-part integrity; logs a warning)
(Session.Trial & key).delete(part_integrity="ignore")
```

| Policy | Behavior |
|--------|----------|
| `"cascade"` | (default) Also delete the master rows and their other part rows |
| `"enforce"` | Error if part rows would be deleted without their master rows |
| `"ignore"` | Allow deleting part rows without their master rows |

## Quick Delete

Delete without cascade (fails if dependent rows exist):

```python
# Only works if no dependent tables have matching rows
(Subject & key).delete_quick()
```

## Delete Patterns

### By Primary Key

```python
(Session & {'subject_id': 'M001', 'session_idx': 1}).delete()
```

### By Condition

```python
(Trial & "outcome = 'miss'").delete()
```

### By Restriction with Another Query

```python
# Delete trials from sessions before 2024
old_sessions = Session & "session_date < '2024-01-01'"
(Trial & old_sessions).delete()
```

### All Rows

```python
# Delete everything in table (and dependents)
MyTable.delete()
```

## The Recomputation Pattern

When source data needs correction, use **delete → insert → populate**:

```python
key = {'subject_id': 'M001', 'session_idx': 1}

# 1. Delete cascades to computed tables
(Session & key).delete(prompt=False)

# 2. Reinsert with corrected data
with schema.connection.transaction:
    Session.insert1({**key, 'session_date': '2024-01-08', 'duration': 40.0})
    Session.Trial.insert(corrected_trials)

# 3. Recompute derived data
SessionAnalysis.populate()
```

This ensures all derived data remains consistent with source data.

## Return Value

`delete()` returns the number of rows deleted from each table, by full table name: the
table itself and every table the cascade reached:

```python
counts = (Subject & restriction).delete(prompt=False)
print(f"Deleted {counts[Subject.full_table_name]} subjects")
```

!!! version-changed "Changed in 2.4"
    Through 2.3, `delete()` returned only the number of rows deleted from the table itself.

## Inspecting Cascade Before Deleting

!!! version-changed "Changed in 2.4"
    Cascade inspection was added in DataJoint 2.2 as `dj.Diagram.cascade()`. In 2.4 it is
    `(Table & restriction).cascade()`, which returns a `dj.Diagram`.

`delete(prompt=True)` logs the affected tables and row counts, but it asks for confirmation only after running the deletes inside an open transaction (see [Interactive and Production Deletes](#interactive-and-production-deletes)). To preview a delete without running it, to work across schemas, or to visualize the dependency graph, call `cascade()` on the restricted table:

```python
restricted = Session & {'subject_id': 'M001'}

# 1. Preview: see affected tables and row counts (across all loaded schemas)
cascade = restricted.cascade()
counts = cascade.counts()
# {'`lab`.`session`': 3, '`lab`.`trial`': 45, '`lab`.`processed_data`': 45}

# 2. Visualize the cascade subgraph (in Jupyter)
cascade

# 3. See the rows: each item is a table restricted to the rows to be deleted
for table in cascade:
    print(table.full_table_name, len(table))
    print(table.head(5))  # first rows; table.keys() returns all primary keys

# 4. Delete the rows of the preview, if the counts still hold
cascade.delete(prompt=False, verify=True)
```

`cascade.delete(verify=True)` deletes the rows the preview holds and compares the number
deleted from each table with the preview's last `counts()`; if any count differs, it rolls
back and raises. `restricted.delete(prompt=False, verify=counts)` does the same.

If you delete with a non-default `part_integrity`, pass the same value to `cascade()`.
With `part_integrity="enforce"`, the preview raises the same error as `delete()` when the
cascade would delete part rows without their master rows (see
[Production Deletes](#production-deletes)).

### When to Use

- **Preview blast radius**: Understand what a cascade delete will affect before committing
- **Multi-schema inspection**: Build a diagram spanning multiple schemas to visualize cascade impact
- **Programmatic control**: Use `counts()` return values to make decisions in automated workflows

For simple single-table deletes, `(Table & restriction).delete()` remains the simplest approach. The diagram API is for when you need more visibility before executing.

## Reclaiming Object Storage

Deleting rows removes their database records, but for tables with in-store types
(`<blob@>`, `<attach@>`, `<object@>`, `<npy@>`) the stored objects remain — by
design (hash-addressed storage is deduplicated, and immediate deletion is unsafe
under concurrency). Those orphaned objects are reclaimed separately by
[garbage collection](garbage-collection.md); run it periodically to free storage
after large deletes.

## See Also

- [Clean Up Object Storage](garbage-collection.md) — reclaim stored objects orphaned by deletes
- [Diagram Specification](../reference/specs/diagram.md) — Full reference for diagram operations
- [Master-Part Tables](master-part.ipynb) — Compositional data patterns
- [Model Relationships](model-relationships.ipynb) — Foreign key patterns
- [Insert Data](insert-data.md) — Adding data to tables
- [Update Data](update-data.md) — Correcting or replacing existing rows
- [Run Computations](run-computations.md) — Recomputing after changes
