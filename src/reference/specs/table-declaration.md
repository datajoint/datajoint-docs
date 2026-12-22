# DataJoint Table Declaration Specification

## Overview

This document specifies the table declaration mechanism in the DataJoint Library. Table declarations define the schema structure using a domain-specific language (DSL) embedded in Python class definitions.

## 1. Table Class Structure

### 1.1 Basic Declaration Pattern

```python
@schema
class TableName(dj.Manual):
    definition = """
    # table comment
    primary_attr : int32
    ---
    secondary_attr : float64
    """
```

### 1.2 Table Tiers

| Tier | Base Class | Table Prefix | Purpose |
|------|------------|--------------|---------|
| Manual | `dj.Manual` | (none) | Data inserted at runtime from outside the pipeline (users, instruments, entry scripts); quality assured by the data-management process |
| Lookup | `dj.Lookup` | `#` | Reference data defined in the schema via `contents`; quality assured by code review |
| Imported | `dj.Imported` | `_` | Populated by `make()` from an external source |
| Computed | `dj.Computed` | `__` | Derived from other tables |
| Part | `dj.Part` | `master__` | Detail records of master table |

### 1.3 Class Naming Rules

- **Format**: Strict CamelCase (e.g., `MyTable`, `SessionAnalysis`)
- **Pattern**: `^[A-Z][A-Za-z0-9]*$`
- **Conversion**: CamelCase to snake_case for SQL table name
- **Examples**:
  - `SessionTrial` -> `session_trial`
  - `ProcessedEMG` -> `processed_emg`

### 1.4 Table Name Constraints

- **Maximum length**: 64 characters (MySQL limit)
- **Final name**: prefix + snake_case(class_name)
- **Validation**: Checked at declaration time

---

## 2. Definition String Grammar

### 2.1 Overall Structure

```
[table_comment]
primary_key_section
---
secondary_section
```

### 2.2 Table Comment (Optional)

```
# Free-form description of the table purpose
```

- Must be first non-empty line if present
- Starts with `#`
- Cannot start with `#:`
- Stored in MySQL table COMMENT

### 2.3 Primary Key Separator

```
---
```

- Three or more dashes
- Separates primary key attributes (above) from secondary attributes (below)
- Required if table has secondary attributes

### 2.4 Line Types

Each non-empty, non-comment line is one of:

1. **Attribute definition**
2. **Foreign key reference**
3. **Index declaration**

### 2.5 Singleton Tables (Empty Primary Keys)

!!! version-added "New in 2.1"

    Singleton tables were introduced in DataJoint 2.1.

A **singleton table** can hold at most one row. It is declared with no attributes in the primary key section:

```python
@schema
class Config(dj.Lookup):
    definition = """
    # Global configuration
    ---
    setting1 : varchar(100)
    setting2 : int32
    """
```

**Behavior:**

| Operation | Result |
|-----------|--------|
| Insert | Works without specifying a key |
| Second insert | Raises `DuplicateError` |
| `fetch1()` | Returns the single row |
| `heading.primary_key` | Returns `[]` (empty) |
| `-> Singleton` below `---` in another table (2.4+) | Every row references the one row; inserts need not name it |

**Use cases:**

- Global configuration settings
- Pipeline parameters
- Summary statistics
- State tracking

**Implementation:**

Internally, singleton tables use a hidden `_singleton` attribute of type `bool` as the primary key. This attribute is:

- Automatically created and populated
- Excluded from `heading.attributes`
- Excluded from `fetch()` results
- Excluded from join matching

#### References to singleton tables

!!! version-added "New in 2.4"

    Foreign keys to singleton tables were added in DataJoint 2.4.

**Rules.** A table references a singleton table with a plain `-> Singleton` among its secondary
attributes, below `---`:

```python
@schema
class Settings(dj.Lookup):
    definition = """
    # analysis settings shared by every run
    ---
    threshold : float64
    """


@schema
class Run(dj.Entry):
    definition = """
    run_id : int32
    ---
    -> Settings
    note = "" : varchar(255)
    """
```

Every other form raises `DataJointError` when the table is declared, with a message that gives
the reason and the alternative:

| Declaration | Refused because |
|-------------|-----------------|
| `-> Settings` above `---` | The singleton's primary key is empty, so the reference would add nothing to the key |
| `-> [nullable] Settings` | Every row must reference the singleton's one row |
| `-> [unique] Settings` | The child could hold only one row; such a table is declared with an empty primary key instead |
| `-> Settings.proj(...)`, with or without arguments | The primary key is empty, so there is nothing to rename |
| `-> Settings` twice in one definition | The second reference would be the same as the first |
| A reference whose hidden attribute is already taken | See **Storage** below |

The same rule holds for a part table of a singleton master: `-> master` is declared below
`---`. A part belongs to its master through a chain of required (not nullable) foreign keys,
to the master directly or through other parts of the same master, each in the part's primary
key or among its secondary attributes. A part need not include the master's key in its own
primary key. So a part of a singleton master is an ordinary part: its required `-> master` is a
secondary attribute, and it declares a primary key of its own:

```python
@schema
class Settings(dj.Lookup):
    definition = """
    ---
    threshold : float64
    """

    class Channel(dj.Part):
        definition = """
        channel : int32
        ---
        -> master
        gain : float64
        """
```

Parts are inserted, deleted, and dropped with their master, as for any master.

A table meant to hold one row that depends on a singleton is itself declared with an empty
primary key, and lists the reference below `---`:

```python
@schema
class Calibration(dj.Lookup):
    definition = """
    ---
    -> Settings
    gain : float64
    """
```

Other tables reference `Calibration` by the same rule.

**Reasons.** A singleton table's primary key is empty, so it contributes no attributes to a
child's primary key: a reference in the key would not change the identity of any row, while
forcing special cases for inserts, fetches, keys, and populate. The reference is therefore a
secondary attribute, and it is never inherited by tables below the child, as no secondary
attribute is.

Every row of the child references the singleton's one row. That is why `[nullable]` and
`[unique]` are refused, and why restriction and deletion need no special cases:

- A restriction by the singleton matches no attributes, so it keeps all rows or none:
  `Run & Settings` is all of `Run` when `Settings` has its row and empty otherwise, and
  `Run - Settings` is the reverse. `Run * Settings` adds the settings to every run.
- Deleting the singleton's row deletes every row that references it, and the rows below those,
  and the cascade preview counts them. Dropping the singleton table drops the tables that
  reference it.

An optional dependency on the settings is modeled with a separate table keyed by the child,
which references the singleton, or by deciding in `make()` whether to use the settings.

**Storage.** Each reference is stored in its own hidden attribute, named after the referenced
table without its tier prefix (`-> Settings` gives `_settings`), of type `bool`, `NOT NULL`,
with the default `true`, and a foreign key to the singleton's hidden `_singleton`. Inserts never
name it; the default fills it, so an insert fails with an integrity error, which names the
singleton table, until the singleton has its row. The attribute is left out of the heading's
attribute names, the primary key, fetch results, `keys()`, and join matching. Per-table
attributes keep the references separate: a table that references two singleton tables has two
hidden attributes, each with its own foreign key. Every row references both singleton rows, so
deleting either singleton's row deletes all of the child's rows. Two singleton tables whose names
give the same hidden attribute, such as tables named `Settings` in two schemas, cannot both be
referenced from one table. A singleton table whose name gives one of the hidden attributes
DataJoint declares itself (`_singleton`, `_job_start_time`, `_job_duration`, `_job_version`,
`_prov`), such as a table named `Singleton` or `JobVersion`, cannot be referenced; rename it.
`describe()` writes the reference as `-> Settings` below `---`, never the hidden attribute, so
`alter()` works on the child.

**Auto-populated tables.** A reference below `---` is not part of the key source, so `populate()`
does not wait for the singleton's row: without it, each `make()` fails when it inserts. Fill the
singleton when the pipeline is deployed, for example as the contents of a `dj.Lookup` table,
before anything is populated.

**Aggregation.** An aggregation grouped by a singleton table,
`Settings.aggr(Run, n="count(run_id)")`, has one row when the singleton table has its row and
none otherwise. `dj.U().aggr(...)` still treats the whole input as one group, even an empty one.

### 2.6 Foreign-Key Indexes

DataJoint guarantees that a foreign key's referencing (child) columns are
indexed, so foreign-key joins, cascade deletes, and the parent-existence check
are index-supported on every backend, with the one exception noted below.

- On **MySQL/InnoDB** the index is created implicitly as part of enforcing the
  constraint; DataJoint declares nothing.
- On **PostgreSQL**, which does not index foreign-key columns automatically,
  DataJoint emits the index itself.

The exception is a reference to a singleton table (§2.5): DataJoint emits no
index for its hidden attribute, such as `_settings`, so on PostgreSQL it has
none, while on MySQL InnoDB still creates one implicitly. The attribute holds
the same value in every row, so an index would not narrow any lookup, and leaving
it out costs nothing.

The emitted index is **coverage-aware**: it is skipped when the foreign-key
columns are already a left-prefix of an existing index — the table's primary key,
a declared `index(...)`/`unique index(...)`, or a wider foreign-key index — since
that index already serves the lookups. So a *leading* primary foreign key adds no
index, while a *secondary* foreign key or one in a *non-leading* position of a
composite primary key gets its own. A `unique` foreign key always carries its
`UNIQUE INDEX` on both backends. (Index lifecycle on foreign-key drop / `alter()`
is out of scope of declaration; see the schema-changes specification.)

---

## 3. Attribute Definition

### 3.1 Syntax

```
attribute_name [= default_value] : type [# comment]
```

### 3.2 Components

| Component | Required | Description |
|-----------|----------|-------------|
| `attribute_name` | Yes | Identifier for the column |
| `default_value` | No | Default value (before colon) |
| `type` | Yes | Data type specification |
| `comment` | No | Documentation (after `#`) |

### 3.3 Attribute Name Rules

- **Pattern**: `^[a-z_][a-z0-9_]*$`
- **Start**: Lowercase letter or underscore
- **Contains**: Lowercase letters, digits, underscores
- **Convention**: snake_case

### 3.4 Hidden Attributes

Attributes with names starting with an underscore (`_`) are **hidden**. The hidden-attribute mechanism is reserved for **platform-managed** columns — bookkeeping that DataJoint itself adds to support the data pipeline — and is intentionally not exposed for user-defined attributes. Attempting to declare an attribute name with a leading underscore raises:

```text
DataJointError: Attribute name in line "_hidden: bool" starts with an underscore.
Names with leading underscore are reserved for platform-managed columns
(e.g. _job_start_time, _singleton). Use a regular attribute name; if you
need to control visibility at the call site, use proj().
```

**Platform-managed hidden attributes** are added automatically when DataJoint declares certain table types. Users do not write these in the definition; the framework writes them in the same DataJoint notation and compiles them through the same path, once the user's lines are parsed.

| Hidden attribute | Added to | Purpose |
|------------------|----------|---------|
| `_job_start_time` | `Computed`, `Imported` | Wall-clock start of the populate call |
| `_job_duration` | `Computed`, `Imported` | Elapsed seconds for the populate call |
| `_job_version` | `Computed`, `Imported` | Library version that produced the row |
| `_prov` | `Manual` | [Extrinsic provenance](boundary-provenance.md) for a row that entered from outside |
| `_singleton` | Tables with an empty primary key | Implementation detail of the singleton pattern |
| `_<table>` (for example `_settings`) | Tables that reference a singleton table | Stores the reference; see [References to singleton tables](#references-to-singleton-tables) |

Part tables receive none of them, and neither do DataJoint's own system tables — the job queue and the lineage registry — because each slot is granted by matching its tier, not by excluding the others' prefixes.

DataJoint internals write these values; `insert` and `update1` reject them. `_job_*` is written by raw `UPDATE` after `make()` returns, `_prov` on the insert path, `_singleton` by its default. They are filtered out of every public API surface so they don't clutter joins, fetches, or displays.

**Behavior.** The filter is implemented in `Heading.attributes`, which all visible code paths consume; raw SQL strings bypass it.

| Context | Hidden attributes |
|---------|-------------------|
| `heading.attributes`, `heading.names`, `heading.primary_key` | Excluded |
| `heading._attributes` (internal) | Included |
| Table display / `repr` / `_repr_html_` | Excluded |
| `fetch()`, `fetch1()`, `to_dicts()`, `to_pandas()` (default) | Excluded |
| `fetch("_name")` / `fetch1("_name")` (explicit) | Rejected (`Attribute not found`) — use raw SQL via `conn.query(...)` |
| `proj("_name")` (explicit) | Rejected (same reason) |
| Natural-join namesake matching | Excluded |
| Dict restriction `Table & {"_name": value}` | Silently ignored |
| String restriction `Table & "_name = ..."` | Included (passes to SQL) |
| `Top(order_by="_name")` | Allowed (passes through to SQL `ORDER BY`; no heading validation) |
| `insert()`, `insert1()` | Rejected — ``KeyError("`_name` is not in the table heading")`` |
| `update1()` | Rejected — ``DataJointError("Attribute `_name` not found.")`` |
| `insert(..., ignore_extra_fields=True)` | Silently dropped (key not written) |
| `describe()` / reverse-engineered definition | Excluded |
| `unique index (..., _name)` | Allowed |

**Why users can't declare them.** Allowing user-defined hidden attributes would expose a feature with no public-API write path (`insert`/`update1` reject the keys; `ignore_extra_fields=True` drops them silently), no `describe()` round-trip (the regenerated definition would be missing the column), and silent filtering on dict restrictions. The cases users typically reach for hidden attributes — most commonly an index-backing derived column — are better served by a regular attribute.

**Inspecting platform-managed hidden columns:**

```python
# Default fetch — hidden columns excluded
results = MyTable.to_dicts()

# To inspect platform-managed hidden columns, query raw SQL.
# The public API (fetch / proj) intentionally rejects them.
conn = MyTable.connection
rows = conn.query(
    f"SELECT _job_start_time, _job_duration, _job_version "
    f"FROM {MyTable.full_table_name}"
).fetchall()

# String restriction works (passes through to SQL)
MyTable & "_job_start_time > '2024-01-01'"

# Dict restriction is silently dropped — does NOT filter
MyTable & {'_job_start_time': some_date}   # ⚠ ignored
```

A supported accessor is planned for 2.4, covering the job-metadata attributes
and `_prov` together
([datajoint-python#1562](https://github.com/datajoint/datajoint-python/issues/1562)).
Until then, raw SQL is the only way to read one back.

**Use a regular attribute instead.** When you want a column that's part of the schema-level contract (backing an index, storing a derived value, etc.) but isn't featured in default displays, declare it as a regular attribute and use `proj()` at the call site if you want to omit it from a particular query result. For example, a hash column backing a unique index:

```python
@schema
class TaskParams(dj.Manual):
    definition = """
    task_id : int32
    ---
    tool : varchar(32)
    params : json
    params_hash : varchar(32)
    unique index (tool, params_hash)
    """

# Inserts work directly:
TaskParams.insert1({'task_id': 1, 'tool': 't', 'params': {...}, 'params_hash': h})

# Dict restrictions work:
TaskParams & {'params_hash': h}

# Hide from a specific result set with proj() if needed:
TaskParams.proj('tool', 'params').fetch()
```

### 3.5 Examples

```python
definition = """
# Experimental session with subject and timing info
session_id : int32                          # auto-assigned
---
subject_name : varchar(100)                 # subject identifier
trial_number = 1 : int32                    # default to 1
score = null : float32                      # nullable
timestamp = CURRENT_TIMESTAMP : datetime    # auto-timestamp
notes = '' : varchar(4000)                  # empty default
"""
```

---

## 4. Type System

### 4.1 Core Types

Scientist-friendly type names with guaranteed semantics:

| Type | SQL Mapping | Size | Description |
|------|-------------|------|-------------|
| `int8` | `tinyint` | 1 byte | 8-bit signed integer |
| `int16` | `tinyint unsigned` | 1 byte | 8-bit unsigned integer |
| `int16` | `smallint` | 2 bytes | 16-bit signed integer |
| `int32` | `smallint unsigned` | 2 bytes | 16-bit unsigned integer |
| `int32` | `int` | 4 bytes | 32-bit signed integer |
| `int64` | `int unsigned` | 4 bytes | 32-bit unsigned integer |
| `int64` | `bigint` | 8 bytes | 64-bit signed integer |
| `int64` | `bigint unsigned` | 8 bytes | 64-bit unsigned integer |
| `float32` | `float` | 4 bytes | 32-bit IEEE 754 float |
| `float64` | `double` | 8 bytes | 64-bit IEEE 754 float |
| `bool` | `tinyint` | 1 byte | Boolean (0 or 1) |
| `uuid` | `binary(16)` | 16 bytes | UUID stored as binary |
| `bytes` | `longblob` | Variable | Binary data (up to 4GB) |

### 4.2 String Types

| Type | SQL Mapping | Description |
|------|-------------|-------------|
| `char(N)` | `char(N)` | Fixed-length string |
| `varchar(N)` | `varchar(N)` | Variable-length string (max N) |
| `enum('a','b',...)` | `enum(...)` | Enumerated values |

### 4.3 Temporal Types

| Type | SQL Mapping | Description |
|------|-------------|-------------|
| `date` | `date` | Date (YYYY-MM-DD) |
| `datetime` | `datetime` | Date and time |
| `datetime(N)` | `datetime(N)` | With fractional seconds (0-6) |

### 4.4 Other Types

| Type | SQL Mapping | Description |
|------|-------------|-------------|
| `json` | `json` | JSON document |
| `decimal(P,S)` | `decimal(P,S)` | Fixed-point decimal |

### 4.5 Native SQL Types (Passthrough)

These SQL types are accepted but generate a warning recommending core types:

- Integer variants: `tinyint`, `smallint`, `mediumint`, `bigint`, `integer`, `serial`
- Float variants: `float`, `double`, `real` (with size specifiers)
- Text variants: `tinytext`, `mediumtext`, `longtext`
- Blob variants: `tinyblob`, `smallblob`, `mediumblob`, `longblob`
- Temporal: `time`, `timestamp`, `year`
- Numeric: `numeric(P,S)`

### 4.6 Codec Types

Format: `<codec_name>` or `<codec_name@store>`

| Codec | In-table dtype | In-store dtype | Purpose |
|-------|---------------|----------------|---------|
| `<blob>` | `bytes` | `<hash>` | Serialized Python objects |
| `<hash>` | N/A (in-store only) | `json` | Hash-addressed deduped storage |
| `<attach>` | `bytes` | `<hash>` | File attachments with filename |
| `<filepath>` | N/A (in-store only) | `json` | Reference to managed file |
| `<object>` | N/A (in-store only) | `json` | Object storage (Zarr, HDF5) |

In-store storage syntax:

- `<blob@>` - default store
- `<blob@store_name>` - named store

### 4.7 Type Reconstruction

Core types and codecs are stored in the SQL COMMENT field for reconstruction:

```sql
COMMENT ':float32:user comment here'
COMMENT ':<blob@store>:user comment'
```

---

## 5. Default Values

### 5.1 Syntax

```
attribute_name = default_value : type
```

### 5.2 Literal Types

| Value | Meaning | SQL |
|-------|---------|-----|
| `null` | Nullable attribute | `DEFAULT NULL` |
| `CURRENT_TIMESTAMP` | Server timestamp | `DEFAULT CURRENT_TIMESTAMP` |
| `"string"` or `'string'` | String literal | `DEFAULT "string"` |
| `123` | Numeric literal | `DEFAULT 123` |
| `true`/`false` | Boolean | `DEFAULT 1`/`DEFAULT 0` |

### 5.3 Constant Literals

These values are used without quotes in SQL:

- `NULL`
- `CURRENT_TIMESTAMP`

### 5.4 Nullable Attributes

```
score = null : float32
```

- The special default `null` (case-insensitive) makes the attribute nullable
- Nullable attributes can be omitted from INSERT
- Primary key attributes CANNOT be nullable

### 5.5 Blob/JSON Default Restrictions

Blob and JSON attributes can only have `null` as default:

```python
# Valid
data = null : <blob>

# Invalid - raises DataJointError
data = '' : <blob>
```

---

## 6. Foreign Key References

### 6.1 Syntax

```
-> [options] ReferencedTable
```

### 6.2 Options

| Option | Effect |
|--------|--------|
| `nullable` | All inherited attributes become nullable |
| `unique` | Creates UNIQUE INDEX on FK attributes |

Options are comma-separated in brackets:
```
-> [nullable, unique] ParentTable
```

### 6.3 Attribute Inheritance

Foreign keys automatically inherit all primary key attributes from the referenced table:

```python
# Parent
class Subject(dj.Manual):
    definition = """
    subject_id : int32
    ---
    name : varchar(100)
    """

# Child - inherits subject_id
class Session(dj.Manual):
    definition = """
    -> Subject
    session_id : int32
    ---
    session_date : date
    """
```

### 6.4 Position Rules

| Position | Effect |
|----------|--------|
| Before `---` | FK attributes become part of primary key |
| After `---` | FK attributes are secondary |

A reference to a singleton table is allowed only after `---`; see
[References to singleton tables](#references-to-singleton-tables).

### 6.5 Nullable Foreign Keys

```
-> [nullable] OptionalParent
```

- Only allowed after `---` (secondary)
- Primary key FKs cannot be nullable
- Creates optional relationship
- Not allowed for a reference to a singleton table; see
  [References to singleton tables](#references-to-singleton-tables)

### 6.6 Unique Foreign Keys

```
-> [unique] ParentTable
```

- Creates UNIQUE INDEX on inherited attributes
- Enforces one-to-one relationship from child perspective
- Not allowed for a reference to a singleton table; see
  [References to singleton tables](#references-to-singleton-tables)

### 6.7 Nullable Unique Foreign Keys

```
-> [nullable, unique] ParentTable
```

- Combines nullable and unique constraints
- Multiple rows **can** have NULL values (SQL standard: NULLs are not considered equal in UNIQUE constraints)
- At most one row per non-NULL parent reference
- Use case: optional one-to-one relationships where the child may not reference any parent

### 6.8 Projections in Foreign Keys

```
-> Parent.proj(new_name='original_name')
```

- Reference same table multiple times with different attribute names
- Useful for self-referential or multi-reference patterns
- Not allowed for a reference to a singleton table, whose empty primary key has nothing to
  rename; see [References to singleton tables](#references-to-singleton-tables)

### 6.8 Referential Actions

All foreign keys use:

- `ON UPDATE CASCADE` - Parent key changes propagate
- `ON DELETE RESTRICT` - Cannot delete parent with children

### 6.9 Lineage Tracking

Foreign key relationships are recorded in the `~lineage` table:

```python
{
    'child_attr': ('parent_schema.parent_table', 'parent_attr')
}
```

Used for semantic attribute matching in queries.

---

## 7. Index Declarations

### 7.1 Syntax

```
index(attr1, attr2, ...)
unique index(attr1, attr2, ...)
```

### 7.2 Examples

```python
definition = """
# User contact information
user_id : int32
---
first_name : varchar(50)
last_name : varchar(50)
email : varchar(100)
index(last_name, first_name)
unique index(email)
"""
```

### 7.3 Computed Expressions

Indexes can include SQL expressions:

```
index(last_name, (YEAR(birth_date)))
```

### 7.4 Limitations

- Cannot be altered after table creation (via `table.alter()`)
- Must reference existing attributes

---

## 8. Part Tables

### 8.1 Declaration

```python
@schema
class Master(dj.Manual):
    definition = """
    master_id : int32
    """

    class Detail(dj.Part):
        definition = """
        -> master
        detail_id : int32
        ---
        value : float32
        """
```

### 8.2 Naming

- SQL name: `master_table__part_name`
- Example: `experiment__trial`

### 8.3 Master Reference

Within Part definition, use:

- `-> master` (lowercase keyword)
- `-> MasterClassName` (class name)

### 8.4 Constraints

- A part must reference its master through a required (not nullable) foreign key, in its primary key or among its secondary attributes, directly or through another part of the same master that does
- Cannot delete Part records directly (use master)
- Cannot drop Part table directly (use master)
- `-> master` copies the master's primary key into the part: into its primary key when declared above `---`, as is usual, or as secondary attributes when declared below it. A part of a singleton master declares `-> master` below `---` and a primary key of its own (see
  [References to singleton tables](#references-to-singleton-tables))

---

## 9. Auto-Populated Tables

### 9.1 Classes

- `dj.Imported` - Data from external sources
- `dj.Computed` - Derived from other DataJoint tables

### 9.2 Primary Key Constraint

All primary key attributes must come from foreign key references.

**Valid:**
```python
class Analysis(dj.Computed):
    definition = """
    -> Session
    -> Parameter
    ---
    result : float64
    """
```

**Invalid** (by default):
```python
class Analysis(dj.Computed):
    definition = """
    -> Session
    analysis_id : int32    # ERROR: non-FK primary key
    ---
    result : float64
    """
```

**Override:**
```python
dj.config['jobs.allow_new_pk_fields_in_computed_tables'] = True
```

### 9.3 Job Metadata

When `config['jobs.add_job_metadata'] = True`, auto-populated tables receive:

| Column | Type | Description |
|--------|------|-------------|
| `_job_start_time` | `datetime(3)` | Job start timestamp |
| `_job_duration` | `float32` | Duration in seconds |
| `_job_version` | `varchar(64)` | Code version |

---

## 10. Validation

### 10.1 Parse-Time Checks

| Check | Error |
|-------|-------|
| Unknown type | `DataJointError: Unsupported attribute type` |
| Invalid attribute name | `DataJointError: Declaration error` |
| Comment starts with `:` | `DataJointError: comment must not start with colon` |
| Non-null blob default | `DataJointError: default value for blob can only be NULL` |

### 10.2 Declaration-Time Checks

| Check | Error |
|-------|-------|
| Table name > 64 chars | `DataJointError: Table name exceeds max length` |
| No primary key | `DataJointError: Table must have a primary key` |
| Nullable primary key attr | `DataJointError: Primary key attributes cannot be nullable` |
| Invalid CamelCase | `DataJointError: Invalid table name` |
| FK resolution failure | `DataJointError: Foreign key reference could not be resolved` |

### 10.3 Insert-Time Validation

The `table.validate()` method checks:

- Required fields present
- NULL constraints satisfied
- Primary key completeness
- Codec validation (if defined)
- UUID format
- JSON serializability

---

## 11. SQL Generation

### 11.1 CREATE TABLE Template

```sql
CREATE TABLE `schema`.`table_name` (
    `attr1` TYPE1 NOT NULL COMMENT "...",
    `attr2` TYPE2 DEFAULT NULL COMMENT "...",
    PRIMARY KEY (`pk1`, `pk2`),
    FOREIGN KEY (`fk_attr`) REFERENCES `parent` (`pk`)
        ON UPDATE CASCADE ON DELETE RESTRICT,
    INDEX (`idx_attr`),
    UNIQUE INDEX (`uniq_attr`)
) ENGINE=InnoDB COMMENT="table comment"
```

### 11.2 Type Comment Encoding

Core types and codecs are preserved in comments:

```sql
`value` float NOT NULL COMMENT ":float32:measurement value"
`data` longblob DEFAULT NULL COMMENT ":<blob>:serialized data"
`archive` json DEFAULT NULL COMMENT ":<blob@cold>:in-store data"
```

---

## 12. Implementation Files

| File | Purpose |
|------|---------|
| `declare.py` | Definition parsing, SQL generation |
| `heading.py` | Attribute metadata, type reconstruction |
| `table.py` | Base Table class, declaration interface |
| `user_tables.py` | Tier classes (Manual, Computed, etc.) |
| `schemas.py` | Schema binding, table decoration |
| `codecs.py` | Codec registry and resolution |
| `lineage.py` | Attribute lineage tracking |

---

## 13. Future Considerations

Potential improvements identified for the declaration system:

1. **Better error messages** with suggestions and context
2. **Import-time validation** via `__init_subclass__`
3. **Parser alternatives** (regex-based for simpler grammar)
4. **SQL dialect abstraction** for multi-database support
5. **Extended constraints** (CHECK, custom validation)
6. **Migration support** for schema evolution
7. **Definition caching** for performance
8. **IDE tooling** support via structured intermediate representation
