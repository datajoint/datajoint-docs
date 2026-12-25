# Insert Data

Add data to DataJoint tables.

## Single Row

```python
Subject.insert1({
    'subject_id': 'M001',
    'species': 'Mus musculus',
    'date_of_birth': '2026-01-15',
    'sex': 'M'
})
```

## Multiple Rows

```python
Subject.insert([
    {'subject_id': 'M001', 'species': 'Mus musculus', 'date_of_birth': '2026-01-15', 'sex': 'M'},
    {'subject_id': 'M002', 'species': 'Mus musculus', 'date_of_birth': '2026-02-01', 'sex': 'F'},
    {'subject_id': 'M003', 'species': 'Mus musculus', 'date_of_birth': '2026-02-15', 'sex': 'M'},
])
```

## From pandas DataFrame

```python
import pandas as pd

df = pd.DataFrame({
    'subject_id': ['M004', 'M005'],
    'species': ['Mus musculus', 'Mus musculus'],
    'date_of_birth': ['2026-03-01', '2026-03-15'],
    'sex': ['F', 'M']
})

Subject.insert(df)
```

## Handle Duplicates

```python
# Skip rows with existing primary keys
Subject.insert(rows, skip_duplicates=True)

# To correct a stored row, delete it and insert the new one, in one transaction
with schema.connection.transaction:
    (Subject & key).delete_quick()
    Subject.insert1(row)
```

`delete_quick()` refuses a row that other rows reference; to correct such a row, delete it
together with what depends on it, using `delete()`, and insert again. Inside a transaction,
preview with `(Subject & key).cascade().counts()`, then call
`(Subject & key).delete(prompt=False)`.

## Ignore Extra Fields

```python
# Ignore fields not in the table definition
Subject.insert(rows, ignore_extra_fields=True)
```

## What Not to Insert

The sections above target **Manual** tables — the tier whose rows are inserted
directly, from outside the DataJoint pipeline (whether entered by hand through a
form or GUI, or loaded by an automated entry script). Other tiers get their
rows a different way, and inserting into them directly breaks reproducibility:

- **Computed and Imported tables** — their rows are produced only by `make()`
  through [`populate()`](run-computations.md); a direct insert is rejected at
  runtime. To change a result, delete and recompute rather than editing it by
  hand. See the [`make()` reproducibility contract](../reference/specs/autopopulate.md#43-the-make-reproducibility-contract).
- **Lookup tables** — their rows live in the table's `contents` in the
  definition code, versioned and redeployed through your normal review process,
  not inserted at runtime. If you find yourself inserting into a "Lookup" table
  from application code, make it a `dj.Manual` table instead. See
  [Manual or Lookup?](define-tables.md#manual-or-lookup).

Two more rules keep inserts consistent:

- **Insert parents before children.** A foreign key requires the referenced
  parent row to exist first, so insert upstream tables before the tables that
  depend on them.
- **Don't open a transaction inside `make()`.** `populate()` already wraps each
  `make()` call in a transaction, so its inserts are atomic; the
  `with schema.connection.transaction:` pattern shown next is for grouping inserts in
  **Manual** code — never inside `make()`. See
  [the computation model](../explanation/computation-model.md#3-dont-open-a-transaction-inside-make).

## Master-Part Tables

Use a transaction to maintain compositional integrity:

```python
with schema.connection.transaction:
    Session.insert1({
        'subject_id': 'M001',
        'session_idx': 1,
        'session_date': '2026-01-20'
    })
    Session.Trial.insert([
        {'subject_id': 'M001', 'session_idx': 1, 'trial_idx': 1, 'outcome': 'hit', 'reaction_time': 0.35},
        {'subject_id': 'M001', 'session_idx': 1, 'trial_idx': 2, 'outcome': 'miss', 'reaction_time': 0.82},
    ])
```

## Insert from Query

```python
# Copy data from another table or query result
NewTable.insert(OldTable & 'condition')

# With projection
NewTable.insert(OldTable.proj('attr1', 'attr2', new_name='old_name'))
```

## Validate Before Insert

```python
result = Subject.validate(rows)

if result:
    Subject.insert(rows)
else:
    print("Validation errors:")
    for error in result.errors:
        print(f"  {error}")
```

## Insert with Blobs

```python
import numpy as np

data = np.random.randn(100, 100)

ImageData.insert1({
    'image_id': 1,
    'pixel_data': data  # Automatically serialized
})
```

For multi-GB arrays, Zarr stores, HDF5 files, or any object too large to hold in memory before insert, use [Staged Insert](staged-insert.md) instead — it writes directly to object storage and commits the row atomically.

## Insert Options Summary

| Option | Default | Description |
|--------|---------|-------------|
| `skip_duplicates` | `False` | Skip rows with existing keys |
| `ignore_extra_fields` | `False` | Ignore unknown fields |

## Best Practices

### Batch inserts for performance

```python
# Good: Single insert call
Subject.insert(all_rows)

# Slow: Loop of insert1 calls
for row in all_rows:
    Subject.insert1(row)
```

### Use transactions for related inserts

```python
with schema.connection.transaction:
    Parent.insert1(parent_row)
    Child.insert(child_rows)
```

### Validate before bulk inserts

```python
if Subject.validate(rows):
    Subject.insert(rows)
```

## See Also

- [Staged Insert](staged-insert.md) — Atomic insert for large objects written directly to object storage
- [Master-Part Tables](master-part.ipynb) — Atomic insertion of master and parts
- [Define Tables](define-tables.md) — Table definition syntax
- [Delete Data](delete-data.md) — Removing data from tables
- [Update Data](update-data.md) — Correcting or replacing existing rows
- [Run Computations](run-computations.md) — Populating computed tables via `make()`
