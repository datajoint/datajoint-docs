# DataJoint Data Manipulation Specification

## Overview

This document specifies data manipulation operations in the DataJoint Library: insert, update, and delete. These operations maintain referential integrity across the pipeline while supporting the **workflow normalization** paradigm.

## 1. Workflow Normalization Philosophy

### 1.1 Insert and Delete as Primary Operations

DataJoint pipelines are designed around **insert** and **delete** as the primary data manipulation operations:

```
Insert: Add complete entities (rows) to tables
Delete: Remove entities and all dependent data (cascading)
```

This design maintains referential integrity at the **entity level**—each row represents a complete, self-consistent unit of data.

### 1.2 Updates as Surgical Corrections

**Updates are intentionally limited** to the `update1()` method, which modifies a single row at a time. This is by design:

- Updates bypass the normal workflow
- They can create inconsistencies with derived data
- They should be used sparingly for **corrective operations**

**Appropriate uses of update1():**

- Fixing data entry errors
- Correcting metadata after the fact
- Administrative annotations

**Inappropriate uses:**

- Regular workflow operations
- Batch modifications
- Anything that should trigger recomputation

### 1.3 The Recomputation Pattern

When source data changes, the correct pattern is:

```python
# 1. Delete the incorrect data (cascades to all derived tables)
(SourceTable & {"key": value}).delete()

# 2. Insert the corrected data
SourceTable.insert1(corrected_row)

# 3. Recompute derived tables
DerivedTable.populate()
```

This ensures all derived data remains consistent with its sources.

---

## 2. Insert Operations

### 2.1 `insert()` Method

**Signature:**
```python
def insert(
    self,
    rows,
    replace=False,
    skip_duplicates=False,
    ignore_extra_fields=False,
    allow_direct_insert=None,
    chunk_size=None,
)
```

**Parameters:**

| Parameter | Type | Default | Description |
|-----------|------|---------|-------------|
| `rows` | iterable | — | Data to insert |
| `replace` | bool | `False` | Overwrite the stored row with the same primary key; an exceptional correction ([Handling Duplicates](#24-handling-duplicates)) |
| `skip_duplicates` | bool | `False` | Silently skip duplicate keys |
| `ignore_extra_fields` | bool | `False` | Ignore fields not in table |
| `allow_direct_insert` | bool | `None` | Allow insert into auto-populated tables |
| `chunk_size` | int | `None` | Insert in batches of this size |

### 2.2 Accepted Input Formats

| Format | Example |
|--------|---------|
| List of dicts | `[{"id": 1, "name": "Alice"}, ...]` |
| pandas DataFrame | `pd.DataFrame({"id": [1, 2], "name": ["A", "B"]})` |
| polars DataFrame | `pl.DataFrame({"id": [1, 2], "name": ["A", "B"]})` |
| numpy structured array | `np.array([(1, "A")], dtype=[("id", int), ("name", "U10")])` |
| QueryExpression | `OtherTable.proj(...)` (INSERT...SELECT) |
| Path to CSV | `Path("data.csv")` |

### 2.3 Basic Usage

```python
# Single row
Subject.insert1({"subject_id": 1, "name": "Mouse001", "dob": "2024-01-15"})

# Multiple rows
Subject.insert([
    {"subject_id": 1, "name": "Mouse001", "dob": "2024-01-15"},
    {"subject_id": 2, "name": "Mouse002", "dob": "2024-01-16"},
])

# From DataFrame
df = pd.DataFrame({"subject_id": [1, 2], "name": ["M1", "M2"], "dob": ["2024-01-15", "2024-01-16"]})
Subject.insert(df)

# From query (INSERT...SELECT)
ActiveSubjects.insert(Subject & "status = 'active'")
```

### 2.4 Handling Duplicates

```python
# Error on duplicate (default)
Subject.insert1({"subject_id": 1, ...})  # Raises DuplicateError if exists

# Skip duplicates silently
Subject.insert(rows, skip_duplicates=True)

# Replace existing rows
Subject.insert(rows, replace=True)
```

**Difference between skip and replace:**

- `skip_duplicates`: Keeps existing row unchanged
- `replace`: Overwrites existing row with new values

**Replace is a correction, not a normal write.** Like `update1()` ([1.2](#12-updates-as-surgical-corrections)), `insert(..., replace=True)` is an exceptional operation for correcting a row that is known to be wrong. Normal workflows insert new rows, and delete and insert again to change what is stored ([1.3](#13-the-recomputation-pattern)). Replace overwrites only the stored row whose primary key equals the new row's; an attribute the new row leaves out takes its default. It never removes or changes any other row. It is refused:

- when rows of other tables reference the stored row, with `IntegrityError`: rows that depend on it would no longer match it. Delete it, with what depends on it, and insert it again;
- when one call holds two rows with the same primary key, with `DuplicateError`;
- when a new row matches a different stored row on a unique index, with `DuplicateError`.

The behavior is the same on every backend.

!!! version-changed "Changed in 2.4"
    Through 2.3.7, on MySQL, a primary key given twice in one call stored the last of its rows, and a new row that matched a different stored row on a unique index deleted that row. Both now raise `DuplicateError`, and nothing is inserted. On PostgreSQL, `replace=True` failed with a syntax error.

### 2.5 Extra Fields

```python
# Error on extra fields (default)
Subject.insert1({"subject_id": 1, "unknown_field": "x"})  # Raises error

# Ignore extra fields
Subject.insert1({"subject_id": 1, "unknown_field": "x"}, ignore_extra_fields=True)
```

### 2.6 Auto-Populated Tables

Compute and Ingest tables (`dj.Computed` and `dj.Imported`) normally only accept inserts from their `make()` method:

```python
# Raises DataJointError by default
ComputeTable.insert1({"key": 1, "result": 42})

# Explicit override
ComputeTable.insert1({"key": 1, "result": 42}, allow_direct_insert=True)
```

### 2.7 Chunked Insertion

For large datasets, insert in batches:

```python
# Insert 10,000 rows at a time
Subject.insert(large_dataset, chunk_size=10000)
```

Each chunk is a separate transaction. If interrupted, completed chunks persist.

### 2.8 `insert1()` Method

Convenience wrapper for single-row inserts:

```python
def insert1(self, row, **kwargs)
```

Equivalent to `insert((row,), **kwargs)`.

### 2.9 Staged Insert for Large Objects

For multi-file `<object@>` payloads written incrementally (Zarr arrays from a stream, HDF5 files, ad-hoc file collections), use staged insert to write directly to object storage. The lifecycle, path and metadata contracts, atomicity model, and concurrency rules are specified in detail in [Staged Insert Specification](staged-insert.md).

```python
with table.staged_insert1 as staged:
    # 1. Set primary key first — the canonical object path depends on it
    staged.rec["session_id"] = 123

    # 2. Get a write handle for the <object@> field
    store = staged.store("raw_data", ".zarr")

    # 3. Write incrementally
    z = zarr.open(store, mode="w", shape=..., chunks=..., dtype="uint16")
    for i in range(n):
        z[i] = next_frame()

    # 4. Set any remaining non-object attributes
    staged.rec["n_frames"] = n

# On clean exit: framework computes metadata for raw_data, row is inserted
# On exception: staged object is removed, no row is inserted
```

---

## 3. Update Operations

### 3.1 `update1()` Method

**Signature:**
```python
def update1(self, row: dict) -> None
```

**Parameters:**

- `row`: Dictionary containing all primary key values plus attributes to update

### 3.2 Basic Usage

```python
# Update a single attribute
Subject.update1({"subject_id": 1, "name": "NewName"})

# Update multiple attributes
Subject.update1({
    "subject_id": 1,
    "name": "NewName",
    "notes": "Updated on 2024-01-15"
})
```

### 3.3 Requirements

1. **Complete primary key**: All PK attributes must be provided
2. **Exactly one match**: Must match exactly one existing row
3. **No restrictions**: Cannot call on restricted table

```python
# Error: incomplete primary key
Subject.update1({"name": "NewName"})

# Error: row doesn't exist
Subject.update1({"subject_id": 999, "name": "Ghost"})

# Error: cannot update restricted table
(Subject & "subject_id > 10").update1({...})
```

### 3.4 Resetting to Default

Setting an attribute to `None` resets it to its default value:

```python
# Reset 'notes' to its default (NULL if nullable)
Subject.update1({"subject_id": 1, "notes": None})
```

### 3.5 When to Use Updates

**Appropriate:**
```python
# Fix a typo in metadata
Subject.update1({"subject_id": 1, "name": "Mouse001"})  # Was "Mous001"

# Add a note to an existing record
Session.update1({"session_id": 5, "notes": "Excluded from analysis"})
```

**Inappropriate (use delete + insert + populate instead):**
```python
# DON'T: Update source data that affects computed results
Trial.update1({"trial_id": 1, "stimulus": "new_stim"})  # Compute tables now stale!

# DO: Delete and recompute
(Trial & {"trial_id": 1}).delete()  # Cascades to computed tables
Trial.insert1({"trial_id": 1, "stimulus": "new_stim"})
ComputeResults.populate()
```

**On a part table:** a part may reference its master through a secondary foreign key, as in `segment_id : uuid` followed by `---` and `-> master` ([Master-Part](master-part.md#15-belonging-to-the-master)). `update1()` can change such a foreign key, or a secondary foreign key to another part of the same master, and so move the row to another entity instance: the part row leaves one master's set of parts and joins another's. The rows of other parts that reach the master through that row, because they reference it and not the master directly, move with it. A part row that references both that row and the master directly stays with its master, and then references a row of another entity instance; the library does not check this at run time ([Schema rules](diagram.md#schema-rules-at-declaration)). Like `part_integrity="ignore"` on a delete ([4](#4-delete-operations)), this bypasses compositional integrity, and is a deliberate exception for the pipeline's overall QA process to review. To move a member from one entity to another, delete both entities and insert them again.

### 3.6 Why No Bulk Update?

DataJoint intentionally does not provide `update()` for multiple rows:

1. **Consistency**: Bulk updates easily create inconsistencies with derived data
2. **Auditability**: Single-row updates are explicit and traceable
3. **Workflow**: The insert/delete pattern maintains referential integrity

If you need to update many rows, iterate explicitly:

```python
for key in (Subject & condition).keys():
    Subject.update1({**key, "status": "archived"})
```

---

## 4. Delete Operations

### 4.1 `delete()` Method

**Signature:**
```python
def delete(
    self,
    transaction: bool = True,
    prompt: bool | None = None,
    part_integrity: str = "cascade",
    verify: dict | None = None,
) -> dict[str, int]
```

**Parameters:**

| Parameter | Type | Default | Description |
|-----------|------|---------|-------------|
| `transaction` | bool | `True` | Wrap in atomic transaction |
| `prompt` | bool | `None` | Prompt for confirmation (default: config setting) |
| `part_integrity` | str | `"cascade"` | Master-part integrity policy (see below). Through 2.3.7, the default was `"enforce"` |
| `verify` | dict | `None` | New in 2.4. A `dict` of expected row counts per table; the delete rolls back and raises if it removes a different number of rows from any table (Section 9.5). `True` raises before the delete starts, since `delete()` has no earlier `counts()` of its own |

**`part_integrity` values:**

| Value | Behavior |
|-------|----------|
| `"cascade"` | (default) Also delete masters when parts are deleted, with all their parts: whole entity instances |
| `"enforce"` | Error if parts would be deleted without masters |
| `"ignore"` | Allow deleting parts without masters: breaks entity integrity on purpose; building the cascade logs a warning when it splits an entity instance (foreign keys still hold) |

!!! version-changed "Changed in 2.4"
    `delete()` defaults to `part_integrity="cascade"`, the default of `Table.cascade()`, so `restricted.delete()` deletes exactly what `restricted.cascade()` previews. Through 2.3.7, it defaulted to `"enforce"`, and a delete that reached part rows without their master rows raised; from 2.4, it deletes the whole entity instances. Pass `part_integrity="enforce"` to keep the 2.3.7 refusal.

`"ignore"` breaks entity integrity on purpose. Use it only when you intend to split a master from its parts ([Master-Part](master-part.md#44-breaking-integrity-ignore)). It belongs with the other operations on this page that bypass the pipeline's integrity rules: inserting directly into an auto-populated table with `allow_direct_insert=True` ([2.6](#26-auto-populated-tables)), `update1()` ([3](#3-update-operations)), which can also move a part row to another entity instance ([3.5](#35-when-to-use-updates)), and `delete_quick()` on a part table ([4.7](#47-delete_quick-method)). Each is a deliberate exception to those rules, for the pipeline's overall QA process to review. When the cascade of a delete with `"ignore"` splits an entity instance, building it logs a warning naming the part tables and their masters, before any row is deleted; the delete does not warn again ([The `"ignore"` warning](diagram.md#the-ignore-warning)).

**Returns:** The number of rows deleted from each table the delete deleted from, as a `dict` keyed by full table name, the same value `Diagram.delete()` returns ([Deleting a diagram](diagram.md#deleting-a-diagram)). The table's own count is `result[Table.full_table_name]`.

!!! version-changed "Changed in 2.4"
    `delete()` returns the counts of every table it deleted from, the tables the cascade reached included. Through 2.3.7, it returned the number of rows deleted from its own table only.

### 4.2 Cascade Behavior

Delete automatically cascades to all dependent tables:

```python
# Deleting a subject deletes all their sessions, trials, and computed results
(Subject & {"subject_id": 1}).delete()
```

**Cascade order:**

1. Identify all tables with foreign keys referencing target
2. Recursively delete matching rows in child tables
3. Delete rows in target table

!!! version-added "New in 2.2"
    `Table.delete()` now uses graph-driven cascade internally via `dj.Diagram`. User-facing behavior is unchanged — the same parameters and return values apply. For direct control over the cascade (preview, multi-schema operations), use the [Diagram operational methods](diagram.md#operational-methods).

### 4.3 Basic Usage

```python
# Delete specific rows
(Subject & {"subject_id": 1}).delete()

# Delete matching a condition
(Session & "session_date < '2024-01-01'").delete()

# Delete all rows (use with caution!)
Subject.delete()
```

### 4.4 Safe Mode

`prompt` defaults to `dj.config['safemode']`, which is on by default; this is unchanged
in 2.4. With `prompt=True`, `delete()` logs the row count of each affected table, runs
the cascade's DELETEs inside its transaction, and then, if any rows matched, asks:

```text
Commit deletes? [yes, No]:
```

Answering `yes` commits. Answering `no`, or pressing Enter, rolls everything back.
Any other answer repeats the question.

The transaction stays open while the question waits, so other users' writes and schema
changes on the affected tables may wait too, and reads can queue behind a waiting schema
change. On a shared server, an unanswered prompt can stall other users, so the prompt suits
a delete that someone is there to answer. With the default
`transaction=True`, `prompt=True` inside an ongoing transaction raises `DataJointError`.

From 2.4, the row counts are computed inside the transaction too; through 2.3.7, they
were logged before it opened. The confirmation stays available, as before, through
`prompt=True` or safemode. For unattended or scripted deletes, the recommended dry run is
a separate preview before the delete, followed by `delete(verify=..., prompt=False)`,
which asks nothing and rolls back if the counts no longer hold (Section 9.5;
[Deleting a diagram](diagram.md#deleting-a-diagram)).

### 4.5 Transaction Control

```python
# Atomic delete (default) - all or nothing
(Subject & condition).delete(transaction=True)

# Non-transactional (for nested transactions)
(Subject & condition).delete(transaction=False)
```

With `transaction=False`, `delete()` asks no confirmation, even with `prompt=True`. Each
`DELETE` takes effect as it runs, and `delete()` does not roll it back; an enclosing
transaction, if any, decides whether the deletes are committed.

### 4.6 Part Table Constraints

A delete from a part table also deletes the parts' masters, with all their parts (by default):

```python
# Delete parts AND cascade up to delete master (the default, "cascade")
Session.Recording.delete()

# Error: cannot delete part without master
Session.Recording.delete(part_integrity="enforce")

# Split master-part integrity on purpose (logs a warning)
Session.Recording.delete(part_integrity="ignore")
```

**`part_integrity` parameter:**

| Value | Behavior |
|-------|----------|
| `"cascade"` | (default) Also delete masters when parts are deleted (maintains integrity) |
| `"enforce"` | Error if parts would be deleted without masters |
| `"ignore"` | Allow deleting parts without masters: breaks entity integrity on purpose; building the cascade logs a warning when it splits an entity instance (foreign keys still hold) |

### 4.7 `delete_quick()` Method

Fast delete without cascade or confirmation:

```python
def delete_quick(self, get_count: bool = False) -> int | None
```

**Use cases:**

- Internal cleanup
- Tables with no dependents
- When you've already handled dependencies

**Behavior:**

- No cascade to child tables
- No user confirmation
- Fails on FK constraint violation

```python
# Quick delete (fails if has dependents)
(TempTable & condition).delete_quick()

# Get count of deleted rows
n = (TempTable & condition).delete_quick(get_count=True)
```

---

## 5. Validation

### 5.1 `validate()` Method

Pre-validate rows before insertion:

```python
def validate(self, rows, *, ignore_extra_fields=False) -> ValidationResult
```

**Returns:** `ValidationResult` with:

- `is_valid`: Boolean indicating all rows passed
- `errors`: List of (row_idx, field_name, error_message)
- `rows_checked`: Number of rows validated

### 5.2 Usage

```python
result = Subject.validate(rows)

if result:
    Subject.insert(rows)
else:
    print(result.summary())
    # Row 3, field 'dob': Invalid date format
    # Row 7, field 'subject_id': Missing required field
```

### 5.3 Validations Performed

| Check | Description |
|-------|-------------|
| Field existence | All fields must exist in table |
| NULL constraints | Required fields must have values |
| Primary key completeness | All PK fields must be present |
| UUID format | Valid UUID string or object |
| JSON serializability | JSON fields must be serializable |
| Codec validation | Custom type validation via codecs |

### 5.4 Limitations

These constraints are only checked at database level:

- Foreign key references
- Unique constraints (beyond PK)
- Custom CHECK constraints

---

## 6. Part Tables

### 6.1 Inserting into Part Tables

Part tables are inserted via their master:

```python
@schema
class Session(dj.Entry):
    definition = """
    session_id : int
    ---
    date : date
    """

    class Recording(dj.Part):
        definition = """
        -> master
        recording_id : int
        ---
        duration : float
        """

# Insert master with parts
Session.insert1({"session_id": 1, "date": "2024-01-15"})
Session.Recording.insert([
    {"session_id": 1, "recording_id": 1, "duration": 60.0},
    {"session_id": 1, "recording_id": 2, "duration": 45.5},
])
```

### 6.2 Deleting with Part Tables

Deleting master cascades to parts:

```python
# Deletes session AND all its recordings
(Session & {"session_id": 1}).delete()
```

Deleting parts also deletes their masters, with all their parts (by default):

```python
# Cascade up to also delete master (the default, "cascade")
Session.Recording.delete()

# Error: parts without their master
Session.Recording.delete(part_integrity="enforce")

# Split master-part integrity on purpose (logs a warning)
Session.Recording.delete(part_integrity="ignore")
```

---

## 7. Transaction Handling

### 7.1 Implicit Transactions

Single operations are atomic:

```python
Subject.insert1(row)  # Atomic
Subject.update1(row)  # Atomic
Subject.delete()      # Atomic (by default)
```

### 7.2 Explicit Transactions

For multi-table operations:

```python
with schema.connection.transaction:
    Parent.insert1(parent_row)
    Child.insert(child_rows)
    # Commits on successful exit
    # Rolls back on exception
```

### 7.3 Chunked Inserts and Transactions

With `chunk_size`, each chunk is a separate transaction:

```python
# Each chunk of 1000 rows commits independently
Subject.insert(large_dataset, chunk_size=1000)
```

If interrupted, completed chunks persist.

---

## 8. Error Handling

### 8.1 Common Errors

| Error | Cause | Resolution |
|-------|-------|------------|
| `DuplicateError` | Primary key already exists | Use `skip_duplicates=True`; to correct a stored row, `replace=True` ([Handling Duplicates](#24-handling-duplicates)) |
| `IntegrityError` | Foreign key constraint violated | Insert parent rows first |
| `MissingAttributeError` | Required field not provided | Include all required fields |
| `UnknownAttributeError` | Field not in table | Use `ignore_extra_fields=True` or fix field name |
| `DataJointError` | Various validation failures | Check error message for details |

### 8.2 Error Recovery Pattern

```python
try:
    Subject.insert(rows)
except dj.errors.DuplicateError as e:
    # Handle specific duplicate
    print(f"Duplicate: {e}")
except dj.errors.IntegrityError as e:
    # Missing parent reference
    print(f"Missing parent: {e}")
except dj.DataJointError as e:
    # Other DataJoint errors
    print(f"Error: {e}")
```

---

## 9. Best Practices

### 9.1 Prefer Insert/Delete Over Update

```python
# Good: Delete and reinsert
(Trial & key).delete()
Trial.insert1(corrected_trial)
DerivedTable.populate()

# Avoid: Update that creates stale derived data
Trial.update1({**key, "value": new_value})  # Derived tables now inconsistent!
```

### 9.2 Validate Before Insert

```python
result = Subject.validate(rows)
if not result:
    raise ValueError(result.summary())
Subject.insert(rows)
```

### 9.3 Use Transactions for Related Inserts

```python
with schema.connection.transaction:
    session_key = Session.insert1(session_data, skip_duplicates=True)
    Session.Recording.insert(recordings)
    Session.Stimulus.insert(stimuli)
```

### 9.4 Batch Inserts for Performance

```python
# Good: Single insert call
Subject.insert(all_rows)

# Avoid: Loop of insert1 calls
for row in all_rows:
    Subject.insert1(row)  # Slow!
```

### 9.5 Deletion in Production

The confirmation prompt holds the transaction open while it waits (Section 4.4). For a
delete that runs unattended, preview it as a separate step instead: build the cascade,
inspect it, then delete it without the prompt, verifying that the delete removes the
rows per table that the preview counted:

```python
restricted = Subject & condition
cascade = restricted.cascade()
counts = cascade.counts()  # preview
cascade.delete(verify=True, prompt=False)
```

With `verify=True`, `cascade.delete()` compares the number of rows it deletes from each
table with the cascade's last `counts()`; if any differ, for example because rows were
inserted in between, it rolls back the whole delete and raises `DataJointError` naming
those tables. `restricted.delete(verify=counts, prompt=False)` does the same with the
`dict` that `cascade.counts()` returned.

`Table.delete()` and `Table.cascade()` both default to `part_integrity="cascade"`.
Deleting with `restricted.delete()` after the preview deletes the same rows when both get
the same `part_integrity`, as they do by default, unless the data change in between. With `"ignore"`, building
the cascade logs the warning when it splits an entity instance, so the preview logs it,
and so does `restricted.delete()`, which builds its own cascade; `cascade.delete()` does
not log it again. `restricted.delete(part_integrity=m)` is exactly
`restricted.cascade(part_integrity=m).delete()`. With
`part_integrity="enforce"`, building the cascade raises `DataJointError` when it would
delete a part row whose master row is not also deleted, so the preview raises, and
`delete()` raises before any row is deleted, as through 2.3.7. From 2.4, `delete()` also
runs the check again inside its transaction. Through 2.3.6, the check ran only in
`delete()`, after the deletes, and compared tables rather than rows.

See [Delete Data](../../how-to/delete-data.md#interactive-and-production-deletes).

---

## 10. Quick Reference

| Operation | Method | Cascades | Transaction | Typical Use |
|-----------|--------|----------|-------------|-------------|
| Insert one | `insert1()` | — | Implicit | Adding single entity |
| Insert many | `insert()` | — | Per-chunk | Bulk data loading |
| Insert large object | `staged_insert1` | — | On exit | Zarr, HDF5 files |
| Update one | `update1()` | — | Implicit | Surgical corrections |
| Delete | `delete()` | Yes | Optional | Removing entities |
| Delete quick | `delete_quick()` | No | No | Internal cleanup |
| Validate | `validate()` | — | — | Pre-insert check |
