# Table Definition Syntax

DataJoint's declarative table definition language.

## Basic Structure

```python
@schema
class TableName(dj.Manual):
    definition = """
    # Table comment
    primary_attr1 : type    # comment
    primary_attr2 : type    # comment
    ---
    secondary_attr1 : type  # comment
    secondary_attr2 = default : type  # comment with default
    """
```

## Grammar

```
definition     = [comment] pk_section "---" secondary_section
pk_section     = attribute_line*
secondary_section = attribute_line*

attribute_line = [foreign_key | attribute]
foreign_key    = "->" [modifiers] table_reference [rename]
modifiers      = "[" modifier ("," modifier)* "]"
modifier       = "nullable" | "unique"
attribute      = [default "="] name ":" type [# comment]

default        = NULL | literal | CURRENT_TIMESTAMP
type           = core_type | codec_type | native_type
core_type      = int32 | float64 | varchar(n) | ...
codec_type     = "<" name ["@" [store]] ">"
```

## Singleton Tables

!!! version-added "New in 2.1"

    Singleton tables were introduced in DataJoint 2.1.

The primary key section may be empty. A table declared that way is a **singleton**: it holds at
most one row, which is what you want for global configuration, pipeline-wide parameters, or a
single summary. Start the definition with the `---` separator and declare only secondary
attributes.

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

`insert1` takes no key, a second insert raises `DuplicateError`, `fetch1()` returns the row, and
`heading.primary_key` is `[]`. Internally the table carries a hidden `_singleton` attribute as
its key, which is excluded from the heading, from `fetch()` results, and from join matching.

See [Table Declaration](specs/table-declaration.md#25-singleton-tables-empty-primary-keys) for
the full behavior.

### References to singleton tables

!!! version-added "New in 2.4"

    Foreign keys to singleton tables were added in DataJoint 2.4.

A reference to a singleton table is declared among the secondary attributes, below `---`, and is
written plainly as `-> Settings`. A singleton table's primary key is empty, so a reference to it
adds nothing to the child's primary key, and every row of the child references the one row.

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


Run.insert1({"run_id": 1})  # needs the Settings row; nothing to name
```

The reference cannot be in the primary key, `[nullable]` or `[unique]`, or a projection, and a
table references a given singleton table once. Inserts and fetches leave the reference out.
See [References to singleton tables](specs/table-declaration.md#references-to-singleton-tables)
for the rules and the reasons for them.

## Foreign Keys

```python
-> ParentTable                    # Inherit all PK attributes
-> ParentTable.proj(new='old')    # Rename attributes
-> [nullable] ParentTable         # Optional reference (secondary only)
-> [unique] ParentTable           # One-to-one constraint
-> [nullable, unique] ParentTable # Optional one-to-one
```

### Modifiers

| Modifier | Effect | Position |
|----------|--------|----------|
| `[nullable]` | FK attributes can be NULL | Secondary only; not allowed for a reference to a singleton table |
| `[unique]` | Creates UNIQUE INDEX on FK | Primary or secondary; not allowed for a reference to a singleton table |
| `[nullable, unique]` | Optional one-to-one | Secondary only |

**Note:** Multiple rows can have NULL in a `[nullable, unique]` FK because SQL's UNIQUE constraint does not consider NULLs equal.

## Attribute Types

### Core Types

```python
mouse_id : int32                  # 32-bit integer
weight : float64                  # 64-bit float
name : varchar(100)               # Variable string up to 100 chars
is_active : bool                  # Boolean
created : datetime                # Date and time
data : json                       # JSON document
```

### Codec Types

```python
image : <blob>                    # Serialized Python object (in DB)
large_array : <blob@>             # Serialized Python object (external)
config_file : <attach>            # File attachment (in DB)
data_file : <attach@archive>      # File attachment (named store)
zarr_data : <object@>             # Path-addressed folder
raw_path : <filepath@raw>         # Portable file reference
```

## Defaults

```python
status = "pending" : varchar(20)  # String default
count = 0 : int32                 # Numeric default
notes = '' : varchar(1000)        # Empty string default (preferred for strings)
stage = '' : enum('', 'draft', 'reviewed', 'released')  # Empty-string member (preferred for enums)
created = CURRENT_TIMESTAMP : datetime  # Auto-timestamp
ratio = NULL : float64            # Nullable (only NULL can be default)
```

**Nullable attributes:** An attribute is nullable if and only if its default is `NULL`.
DataJoint does not allow other defaults for nullable attributes—this prevents ambiguity
about whether an attribute is optional.

**For an optional `varchar`, `char`, or `enum` attribute (one with a default), use `''` rather
than `NULL` as the default, unless missing must be told apart from empty.** A non-empty default
such as `"pending"` is fine too. DataJoint never supplies `''` on its own; an attribute gets the
default its definition declares. Passing `None` for an attribute that is not nullable inserts its
declared default, so `None` for `notes` above stores `''`, not `NULL`. Where missing and empty
mean the same thing, an attribute that allows both `NULL` and `''` stores one fact two ways, and
every query and every `make()` that reads it has to test for both: the restriction
`Table & "notes = ''"` misses the `NULL` rows, and `Table & "notes IS NULL"` misses the empty
ones. For an `enum`, add `''` to its values and default to it; the database rejects a default of
`''` that is not among the values when the table is declared. A required string has no default,
so an insert that omits it, or passes `None` for it, fails.

Use `varchar` for free text and keep `char(n)` for fixed-width codes. On PostgreSQL, a `char(n)`
column pads shorter values with spaces (`''` reads back as `n` spaces, `'ab'` in `char(3)` as
`'ab '`), while MySQL does not. Equality and `IN` restrictions match on both backends; `LIKE`
patterns, other expressions on the column, and comparisons on fetched values do not.

Declare a string or enum `NULL` only when the distinction carries information: `NULL` means the
value is missing (not yet entered, not recorded), and `''` means it is known to be empty. The
definition allows both values:

```python
consent_note = NULL : varchar(255)   # NULL: not yet reviewed; '': reviewed, nothing to note
```

and the code that reads the attribute tests for each one separately:

```python
not_reviewed = Consent & "consent_note IS NULL"
nothing_to_note = Consent & {"consent_note": ""}
```

## Comments

```python
# Table-level comment (first line)
mouse_id : int32    # Inline attribute comment
```

## Indexes

```python
definition = """
    ...
    ---
    ...
    INDEX (attr1)                 # Single-column index
    INDEX (attr1, attr2)          # Composite index
    UNIQUE INDEX (email)          # Unique constraint
    """
```

## Complete Example

```python
@schema
class Session(dj.Manual):
    definition = """
    # Experimental session
    -> Subject
    session_idx : int32           # Session number for this subject
    ---
    session_date : date           # Date of session
    -> [nullable] Experimenter    # Optional experimenter
    -> [unique] Protocol          # Each protocol used at most once per session
    notes = '' : varchar(1000)    # Session notes
    start_time : datetime         # Session start
    duration : float64            # Duration in minutes
    INDEX (session_date)
    """
```

## Validation

DataJoint validates definitions at declaration time:

- Attribute names must be valid identifiers
- Types must be recognized
- Foreign key references must exist
- No circular dependencies allowed

## See Also

- [Primary Keys](specs/primary-keys.md) — Key determination rules
- [Type System](specs/type-system.md) — Type architecture
- [Codec API](specs/codec-api.md) — Custom types
