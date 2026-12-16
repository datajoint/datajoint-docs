# In-Memory Backend Specification

!!! version-added "New in 2.4"
    The in-memory backend is introduced in DataJoint 2.4 ([#1795](https://github.com/datajoint/datajoint-python/issues/1795)).

DataJoint 2.4 adds a third database backend, built on the [DuckDB](https://duckdb.org) engine. It
runs inside the Python process: the database is held in memory, needs no server, no network, and
no credentials, and is gone when the connection closes. It is selected with
`database.backend = "duckdb"`.

From DataJoint's point of view it is one more backend beside MySQL and PostgreSQL. Schemas,
tables, queries, inserts, deletes, and `populate()` work through the same API. This page states
how to install and configure it, how long its data lives, and where it differs from the other
backends because of the engine.

## 1. Purpose

The in-memory backend is meant for work that needs a database but not a server:

- **Tests.** A test suite declares, inserts, populates, and deletes without a database container.
- **Tutorials and examples.** A whole pipeline runs in a notebook with one setting.
- **Local work.** A small pipeline, or a slice of one, is tried out on a laptop.

It is not meant to hold data that must outlive the process, or a pipeline that several people or
processes work on at once. Those belong on MySQL or PostgreSQL.

## 2. Installation

DuckDB is an optional dependency, installed as an extra like the server drivers:

```bash
pip install "datajoint[duckdb]"
```

| Rule | Detail |
|------|--------|
| Extra | `duckdb` in `[project.optional-dependencies]`, also included in the `test` extra. A plain `pip install datajoint` does not install DuckDB. |
| Version floor | `duckdb>=2.0.0` in both extras (DuckDB 2.0 requires Python 3.11 or later, as DataJoint 2.4 does) |
| Python | 3.11 or later. DuckDB 2.0 does not support Python 3.10, so on 3.10 the extra installs nothing and opening a connection raises the missing-package error. |
| Operating systems | DuckDB's binary wheels cover Linux (glibc 2.28 or later), macOS 10.15 or later, and Windows, on x86-64 and arm64. Elsewhere pip builds DuckDB from source, which needs a compiler. |
| Import | `import datajoint` does not import DuckDB. The adapter imports it when the first in-memory connection opens. |
| Missing package | Opening a connection without DuckDB installed raises `DataJointError`, naming the extra to install. |
| conda-forge | `python-duckdb` is an optional dependency of the `datajoint` package; install it next to `datajoint` to use the backend. |

## 3. Configuration

```python
import datajoint as dj

dj.config["database.backend"] = "duckdb"
conn = dj.conn()
```

Or through the environment:

```bash
export DJ_BACKEND=duckdb
```

| Setting | With `backend = "duckdb"` |
|---------|---------------------------|
| `database.backend` (`DJ_BACKEND`) | `"duckdb"` selects the in-memory backend |
| `database.host`, `database.port`, `database.user`, `database.password`, `database.use_tls` | Not used. Values from the configuration file or the environment are ignored, so one configuration file serves every backend. |
| `database.name` | Not used. Schema names are not namespaced in memory. |
| `database.reconnect` | Not used; a closed in-memory database cannot be reopened ([section 4](#4-lifetime)). |
| `database.duckdb.memory_limit` (`DJ_DUCKDB_MEMORY_LIMIT`) | DuckDB's memory limit: a positive number and a unit, in DuckDB's spelling (`"4GB"`, `"4G"`, `"512MiB"`, `"2 gigabytes"`), or a share of the machine's memory up to `"100%"`. Default: DuckDB's own, 80% of the machine's memory. |
| `database.duckdb.threads` (`DJ_DUCKDB_THREADS`) | Number of DuckDB worker threads, a positive integer. Default: DuckDB's own, one per CPU core. |
| `database.duckdb.temp_directory` (`DJ_DUCKDB_TEMP_DIRECTORY`) | Directory where data larger than memory spills ([section 6.6](#66-one-process)). Default: DuckDB's own, `.tmp` in the current working directory. |
| `database.create_tables`, `safemode`, `stores`, `query_cache`, `jobs.*`, and every other setting | Apply as on the other backends |

The `database.duckdb.*` settings are read once, when the connection opens, and then locked
([section 6.9](#69-sql-reaches-only-the-database)). Changing them later affects only connections
opened afterwards. They are validated like every other setting: a value of the wrong form, such
as `"4"`, `"-1GB"`, `"150%"`, or `threads = 0`, raises pydantic's `ValidationError` when it is
assigned, or when `import datajoint` reads it from the environment. A well-formed value that
DuckDB still refuses raises `DataJointError` when the connection opens. A memory limit too small
for the work at hand is accepted, and the statement that runs out of memory raises
`DataJointError`, naming the setting. The other backends ignore these settings.

With the `duckdb` backend, a server argument passed explicitly raises `DataJointError`, because
an argument that has no effect is a mistake. `dj.conn()` takes `host`, `user`, `password`, and
`use_tls`; `dj.Instance()` and `dj.Connection()` also take `port`. `dj.conn()` has no `port`
parameter, so passing `port` to it raises Python's `TypeError` on every backend.

In [thread-safe mode](thread-safe-mode.md), `dj.Instance(backend="duckdb")` creates a private
configuration and its own in-memory database, without credentials.

## 4. Lifetime

- **One connection, one database.** Each in-memory connection opens its own DuckDB database in
  memory. Nothing is written to a database file. Two connections in one process never share data.
- **Close discards everything.** `conn.close()`, the end of a `with` block, and process exit
  discard every schema, table, and row of the database.
- **No reconnection.** A closed in-memory database cannot be reopened. A query on a closed
  connection raises `DataJointError`.
- **`dj.conn(reset=True)`** closes the global connection and opens a new, empty database. Schema
  and table objects bound to the old connection raise the error above.

## 5. What works as on the other backends

- Schema creation, `dj.list_schemas()`, `Schema.list_tables()`, virtual schemas, and
  `spawn_missing_classes()`.
- Table declaration with the same definition syntax, core types, codecs, defaults, primary keys,
  foreign keys (with their attribute inheritance, nullable and unique modifiers, and supporting
  indexes), secondary indexes, and hidden attributes.
- Every query operator: restriction, anti-restriction, projection, join, aggregation, union, and
  `dj.Top`; every fetch format.
- `insert`, `insert1`, `update1`, `delete`, `delete_quick`, `drop`, `drop_quick`, and
  `Schema.drop`, including cascading deletes, `part_integrity`, and `safemode` prompts.
  `Table.alter()` is the exception ([section 6.8](#68-no-alter)).
- Diagrams: `dj.Diagram`, `dj.Diagram.expand()`, and its shorthands `Table.cascade()` and
  `Table.trace()`.
- `populate()` with `key_source`, `key_scope`, `make()` in its single and three-part forms,
  `self.upstream`, `reserve_jobs`, the jobs tables, `progress()`, and hidden job metadata.
- Transactions through `conn.transaction`.
- The query cache, by the same rules as on the other backends.
- Object stores, as configured ([section 6.7](#67-object-stores)).

## 6. Differences and limitations

Each difference below follows from the DuckDB engine or from the database living inside one
process.

### 6.1 Types

| Core type | DuckDB type | Note |
|-----------|-------------|------|
| `int8` | `TINYINT` | |
| `int16` | `SMALLINT` | |
| `int32` | `INTEGER` | |
| `int64` | `BIGINT` | |
| `float32` | `FLOAT` | |
| `float64` | `DOUBLE` | |
| `decimal(n,f)` | `DECIMAL(n,f)` | `n` at most 38; a larger `n` raises `DataJointError` at declaration |
| `bool` | `BOOLEAN` | Fetched as Python `bool` |
| `char(n)`, `varchar(n)` | `VARCHAR` with a `CHECK` on the length | DuckDB ignores declared lengths, so DataJoint adds the check; a longer value raises, as on the other backends. `char(n)` values are not padded. |
| `date` | `DATE` | |
| `datetime`, `datetime(n)` | `TIMESTAMP` | Microsecond precision at most, so `n` is at most 6. A bare `datetime` keeps microseconds, as on PostgreSQL. For `datetime(n)`, DataJoint rounds inserted values to `n` fractional digits, as the servers do; DuckDB would truncate them. |
| `json` | `JSON` | |
| `uuid` | `UUID` | |
| `bytes` | `BLOB` | |
| `enum(...)` | `ENUM(...)` | |

- `auto_increment` is provided with a DuckDB sequence; values start at 1 for each table.
- `= CURRENT_TIMESTAMP` defaults use the local clock, as a timestamp without time zone.
- Native types are passed to DuckDB as written, as on the other backends; a type DuckDB does not
  have raises at declaration.

### 6.2 Foreign keys

DuckDB's own foreign keys cannot provide what DataJoint's foreign keys mean: DuckDB refuses a
foreign key to a table in another schema, and refuses to delete a referenced row even after the
rows that reference it were deleted earlier in the same transaction, which a cascading delete
does. So DataJoint does not declare engine foreign keys in memory. It records each foreign key in a
hidden table of the database and checks it itself:

- `insert`, `insert1`, and `update1` raise `IntegrityError` when a row refers to a parent row that
  does not exist. A row whose foreign-key attributes include a NULL is not checked, as on the
  other backends.
- `insert(..., replace=True)`, an exceptional operation for correcting a row, behaves the same
  on every backend in 2.4: it overwrites only the row with the same primary key, and an attribute
  the insert leaves out takes its default. It raises `IntegrityError` when rows of other tables
  refer to that row, and `DuplicateError` when one call repeats a primary key or when a new row
  matches a different row on a unique index ([Data Manipulation](data-manipulation.md#24-handling-duplicates)).
  It raises `DataJointError` when a row leaves out a primary-key attribute. A missing
  primary-key attribute, or a primary key repeated in a list of rows, is refused before anything
  is written, so an open transaction stays usable.
- `delete()` cascades to every table in the database that refers to the deleted rows, as on the
  other backends. Each `DELETE` statement of the cascade is checked against the recorded foreign
  keys before it runs: if rows elsewhere in the database still refer to the rows it would remove,
  it raises `IntegrityError` and the transaction of the delete is rolled back, so a cascade never
  leaves a row whose parent is gone.
- The dependency graph behind diagrams, the delete cascade, and `populate` order is read from
  these records, where the servers read it from the engine's catalog.
- `delete_quick()`, `drop_quick()`, and `Schema.drop()` raise `IntegrityError` when a row or table
  elsewhere in the database refers to what they would remove.

!!! version-changed "Changed in 2.4"
    `insert(replace=True)` changed on MySQL and PostgreSQL in the same release
    ([#1803](https://github.com/datajoint/datajoint-python/pull/1803)).

    - **MySQL: a breaking change.** Before 2.4, MySQL ran `REPLACE INTO`. It silently deleted any
      other row that the new row matched on a unique index, and when one call repeated a primary
      key it kept the last row. Both cases now raise `DuplicateError`, and nothing is written.
    - **PostgreSQL: a fix.** Before 2.4, `replace=True` failed with an SQL syntax error
      ([#1780](https://github.com/datajoint/datajoint-python/issues/1780)). It now works, with
      the rules above.

Primary keys, unique indexes, `NOT NULL`, and enum value lists are DuckDB constraints. A raw SQL
write through `conn.query()` bypasses DataJoint's foreign-key checks.

### 6.3 Names

- DuckDB treats names as case-insensitive, even when quoted. Two schemas whose names differ only
  by case cannot coexist; creating the second raises `DataJointError`. Table names cannot collide
  this way, because DataJoint always derives them in lowercase.
- The schema names `main`, `temp`, `memory`, `system`, `information_schema`, and `pg_catalog` are
  refused, without regard to case. DuckDB uses them for its own catalogs, and DataJoint keeps its
  foreign-key records in `main`.
- Full table names are written with double quotes, as on PostgreSQL: `"schema"."table"`.

### 6.4 Query behavior

| Behavior | MySQL | PostgreSQL | In memory |
|----------|-------|------------|-----------|
| String comparison | Server collation; MySQL 8's default ignores case and accents | Byte equality under the usual locales | Byte equality: `'A'` and `'a'` differ |
| NULLs in ascending order | First | Last | Last |
| NULLs in descending order | Last | First | Last |
| `7 / 2` | `3.5000` (decimal) | `3` | `3.5` (float) |
| JSON equality | By value | By value | As text, including key order and spacing: `{"a": 1, "b": 2}` and `{"b": 2, "a": 1}` differ |

The NULL ordering and the result of `7 / 2` in memory are DuckDB's defaults. DataJoint does not
set them, so they follow DuckDB if a later DuckDB release changes them.

SQL text in restriction strings and in `proj` and `aggr` expressions runs in DuckDB's SQL
dialect. Functions that exist only on MySQL or only on PostgreSQL fail in memory. DataJoint
translates the same functions it translates between the servers (`GROUP_CONCAT` and
`STRING_AGG`). Dictionary restrictions and JSON path restrictions behave the same on every
backend.

### 6.5 Transactions

- A connection has one transaction at a time, as on the other backends. Declarations and drops
  inside a transaction are undone by a rollback.
- DuckDB has no savepoints.
- A statement that fails on a constraint, such as a duplicate key, aborts the whole transaction,
  as on PostgreSQL; it must be rolled back. MySQL rolls back only the failed statement. A failed
  foreign-key check ([section 6.2](#62-foreign-keys)) runs before the write and leaves the
  transaction usable.
- `insert(..., replace=True)` deletes the rows it overwrites and then inserts. Inside a
  transaction on MySQL and PostgreSQL, a savepoint undoes both when the insert is refused, and
  the transaction stays usable. Without savepoints, an insert refused by a constraint, such as a
  unique index, aborts the in-memory transaction, which must be rolled back; one refused by a
  foreign-key check leaves it usable.

### 6.6 One process

- The database exists only in the process that opened it. Other processes cannot connect to it.
- `populate(processes=n)` with any `n` other than 1 raises `DataJointError`, because worker
  processes cannot reach the database. This includes `processes=None` and `processes=0`, which
  mean one process per CPU. `reserve_jobs=True` works within the process.
- As with the other backends, one connection must not be used from several threads at once. Use
  one `dj.Instance` per thread; each holds a separate database.
- DuckDB gives each database its own worker threads and a memory limit of 80% of the machine's
  memory by default. Data larger than memory spills to DuckDB's temporary directory, `.tmp` in the
  current working directory, which is removed when the connection closes. Spilling fails when that
  directory cannot be written, such as a read-only working directory. `database.duckdb.memory_limit`,
  `database.duckdb.threads`, and `database.duckdb.temp_directory` change these
  ([section 3](#3-configuration)).

### 6.7 Object stores

Store-backed codecs (`<blob@>`, `<attach@>`, `<hash@>`, `<object@>`, `<npy@>`) and
`<filepath@store>` use the stores configured in `dj.config`, as on the other backends. The
database's rows end when the connection closes; files written to a store do not. Use a store
directory set aside for in-memory work, so that files left by closed databases are not mixed with
a pipeline's files.

### 6.8 No `alter()`

`Table.alter()` is not available on the in-memory backend: it raises `DataJointError` for every
change. An in-memory schema is meant for quick, short-lived work, so a schema is revised by
declaring it again: drop it, or open a new connection, and declare the tables with their new
definitions.

### 6.9 SQL reaches only the database

When it opens a database, DataJoint turns off DuckDB's access to files (including database
files), URLs, and extensions, applies the `database.duckdb.*` settings, and then locks DuckDB's settings. SQL text in a restriction or expression can read only the
tables of the database, as on a server. DataJoint also refuses SQL text that holds more than one
statement, so a restriction string cannot carry a second statement, as the MySQL driver refuses
it.

### 6.10 Identity fields

An in-memory database has no user, host, or database name. Hidden `_prov` values
([Entry Provenance](boundary-provenance.md)) therefore carry no agent entry, and the jobs table
records an empty user and connection ID 0.

## 7. Errors

| Error class | Raised when |
|-------------|-------------|
| `DataJointError` | DuckDB is not installed; a server argument is passed explicitly; the connection was closed; a name collides by case or is reserved; a type is refused at declaration; DuckDB refuses a `database.duckdb.*` setting when the connection opens; a statement runs out of memory; `populate(processes=n)` with `n` other than 1; `alter()` is called; SQL text holds more than one statement; `insert(replace=True)` is given a row without a primary-key attribute |
| `DuplicateError` | A primary key or unique index already holds the value; `insert(replace=True)` repeats a primary key in one call, or a new row matches a different row on a unique index |
| `IntegrityError` | A row refers to a missing parent row; `insert(replace=True)` would overwrite a row that others refer to; a `DELETE` of a cascading delete would remove rows that others still refer to; `delete_quick`, `drop_quick`, or `Schema.drop` would remove rows or tables that others refer to |
| `MissingTableError`, `UnknownAttributeError`, `MissingAttributeError`, `QuerySyntaxError` | As on the other backends |

DuckDB's own exceptions are translated into these classes. `AccessError` and
`LostConnectionError` are never raised: an in-memory database has no privileges and no network
connection.

## 8. Example

```python
import datajoint as dj

dj.config["database.backend"] = "duckdb"

schema = dj.Schema("tutorial")


@schema
class Subject(dj.Entry):
    definition = """
    subject_id : int32
    ---
    species : varchar(32)
    """


@schema
class Session(dj.Entry):
    definition = """
    -> Subject
    session : int16
    ---
    session_date : date
    """


@schema
class SessionCount(dj.Compute):
    definition = """
    -> Subject
    ---
    n_sessions : int32
    """

    def make(self, key):
        self.insert1({**key, "n_sessions": len(Session & key)})


Subject.insert1({"subject_id": 1, "species": "mouse"})
Session.insert1({"subject_id": 1, "session": 1, "session_date": "2026-01-05"})
SessionCount.populate()
assert (SessionCount & {"subject_id": 1}).fetch1("n_sessions") == 1

dj.conn().close()  # the database and everything in it are gone
```

## See Also

- [Database Backends](database-backends.md) — MySQL, PostgreSQL, and DuckDB
- [Type System](type-system.md) — Core types and codecs
- [Table Declaration](table-declaration.md) — Definition syntax and foreign-key indexes
- [Data Manipulation](data-manipulation.md) — Insert, update, delete
- [AutoPopulate](autopopulate.md) — `populate()` and `make()`
- [Thread-Safe Mode](thread-safe-mode.md) — `dj.Instance`
- [Object Store Configuration](object-store-configuration.md) — Stores
