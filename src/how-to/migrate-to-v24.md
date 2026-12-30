# Migrate to 2.4

Move a pipeline that runs on DataJoint 2.3.7 to 2.4.

Existing tables and stored files need no conversion, except the jobs tables, which you drop and
declare again. The rest of the work is in the environment, the configuration, and the code: 2.4 changes
some defaults, removes some calls, and changes what some queries and deletes return.

This page covers the changes that most pipelines meet, in the order to work through them. The
[2.4.0 release notes](https://github.com/datajoint/datajoint-python/releases/tag/v2.4.0) hold the
complete list, with the reasons and the issue numbers.

!!! warning "Some results change without an error"

    `delete()` can remove more rows than before, and some queries return more rows. Work through
    [Step 5](#step-5-fix-the-silent-changes) before you run 2.4 on data that you cannot restore.

!!! note "Upgrading from 0.x?"

    Follow [Migrate to 2.x](migrate-to-v20.md) first, then this page.

**Not ready yet?** Pin the version, so that an upgrade does not reach your pipeline by accident:

```bash
pip install "datajoint<2.4"
```

## Step 1: Check the versions

| Component | 2.3.7 | 2.4 |
| --------- | ----- | --- |
| **Python** | 3.10+ | **3.11 to 3.15** |
| **PostgreSQL** | 15+ | **16+** |
| **MySQL** | 8.0.13+ | **8.0.18+** |

```bash
python --version
```

```sql
SELECT VERSION();
```

PostgreSQL 16 is the first version with the `ANY_VALUE` function, which `aggr()` now uses. DataJoint
2.4 warns when it connects to an older server, and some queries then fail or run slowly. Upgrade the
server first.

[Back up the database](backup-restore.md) before you go on, and prepare a test database to work
through the steps below.

## Step 2: Install with the driver for your database

`pip install datajoint` no longer installs a database driver. Name the one you need, in a new
environment:

```bash
# PostgreSQL
pip install --upgrade "datajoint[postgres]"

# MySQL
pip install --upgrade "datajoint[mysql]"
```

Make the same change in requirements files, Dockerfiles, and environment files. Without the driver,
connecting raises `DataJointError` with the command that installs it.

If you use codec packages, upgrade them too. These are the first versions that work with 2.4:

| Package | Version |
| ------- | ------- |
| `dj-zarr-codecs` | 0.1.0 |
| `dj-photon-codecs` | 0.1.0 |
| `dj-figpack-codecs` | 0.3.0 |
| `dj-png-codecs` | 0.1.0 |
| `dj-plotly-codecs` | 0.1.0 |

## Step 3: Set the backend

The default backend is now PostgreSQL, on port 5432. It was MySQL, on port 3306. Set the backend
explicitly, whichever you use. You can do this while still on 2.3.7.

In `datajoint.json`:

```json
{
  "database": {
    "backend": "mysql"
  }
}
```

Or in the environment:

```bash
export DJ_BACKEND=mysql
```

For PostgreSQL, write `postgresql`. The port follows the backend unless you set it.

Then check what DataJoint read:

```python
import datajoint as dj

print(dj.config.database.backend, dj.config.database.port)
```

With no backend set, 2.4 refuses to connect to port 3306. Any other failed connection raises
`DataJointError` with a hint, instead of the error of the database driver. If your code catches
`pymysql.err.OperationalError` or `psycopg2.OperationalError` to try again, it needs the backend set.

## Step 4: Run your code with warnings shown

Python hides many deprecation warnings by default. Run your scripts and tests against the test
database with all warnings shown:

```bash
python -W default my_pipeline.py
```

In a notebook, run this first:

```python
import warnings

warnings.simplefilter("default")
```

[Step 7](#step-7-act-on-the-warnings) explains the warnings that 2.4 adds. Warnings do not reveal the
silent changes, so continue with Step 5 even if you see none.

## How to use the search patterns

Each item below gives a pattern to search for. Use it with `grep` in the folder that holds your code:

```bash
grep -rnE '\.delete\(' --include='*.py' --include='*.ipynb' .
```

The patterns find candidates, not errors. Read each match and decide.

The examples use tables `Subject`, `Rig`, `Session` with its part `Session.Trial`, `Study` with its
part `Study.Member`, `Recording`, and `RigLog`, which records the rig of each session. `Session`
references `Subject` in its primary key, and `Rig` below the `---` line, where it can be NULL. `key`
is a dict that selects one session.

## Step 5: Fix the silent changes

These give a different result without an error or a warning.

### Deletes include masters

**Search for:** `\.delete\(`

**In 2.4:** the result changes silently. A delete that reaches a part row now also deletes its master
row, with all other parts of that master and everything that depends on them. Before, such a delete
raised `DataJointError`. If `Study.Member` references `Subject`, deleting a subject deletes every
study that includes it.

Preview a delete to see what it reaches, or keep the refusal with `part_integrity="enforce"`:

```python
# Before
(Subject & key).delete()

# After
print((Subject & key).cascade().counts())  # what the delete would remove
(Subject & key).delete(part_integrity="enforce")  # refuse, as in 2.3
```

Always pass `part_integrity` by name. It used to be the first argument of `delete()` on a part. The
first argument is now `transaction`, so the old call also deletes the masters:

```python
# Before
(Session.Trial & key).delete("ignore")

# After
(Session.Trial & key).delete(part_integrity="ignore")
```

### `delete()` returns a dict

**Search for:** `= .*\.delete\(|if .*\.delete\(|return .*\.delete\(`

**In 2.4:** the result changes silently. `delete()` returns the number of rows deleted from each
table. Before, it returned the number deleted from the table itself. A dict with entries is always
true, even if every count is 0.

```python
# Before
n_deleted = (Session & key).delete()

# After
n_deleted = (Session & key).delete()[Session.full_table_name]
```

### Dropping a part

**Search for:** `\.drop\(`

**In 2.4:** a part can be dropped like any other table, and `drop()` has no `part_integrity`. Passed by
name, it raises `DataJointError`. Passed by position, it silently counts as `prompt`, so an unattended
script stops at a question.

```python
# Before
Session.Trial.drop("ignore")

# After
Session.Trial.drop()
```

Dropping a table also drops every table that references it, now including parts of other masters. Read
the list that `drop()` shows before you confirm. The jobs table of an Ingest or Compute table is
dropped with it, so save the job records you need first.

### Excluding rows by a key

**Search for:** ` - (dict\(|\{|key\b)|dj\.Not\(`

**In 2.4:** the result changes silently. `T - key` excludes only the rows that match all attributes of
the dict. Before, only the first attribute was negated: the rows had to differ from the dict in the
first attribute and match it in the others.

```python
# Before
others = Session - {"subject_id": 1, "session_idx": 1}  # only index 1, of other subjects

# After
others = Session - {"subject_id": 1, "session_idx": 1}  # every session but this one
```

The expression now does what it says, so most code needs no change. Remove any code that worked around
the missing rows. The same applies to `T - dj.AndList([...])` and `T & dj.Not({...})`.

!!! warning

    Check every delete of such an expression, such as `(Session - key).delete()`. It now deletes more
    rows.

### Excluding rows by another table

**Search for:** ` - [A-Z(]`

**In 2.4:** the result changes silently when an attribute that both tables share can be NULL. A NULL
matches nothing, so the row stays in the result. Before, one session without a rig made
`Rig - Session` return nothing.

This gives the correct rows without a change. The exception is an insert of the rows that are still
missing, which can now raise `DuplicateError`. Compare by primary key only:

```python
# Before
RigLog.insert(Session.proj("rig") - RigLog)

# After
RigLog.insert(Session.proj("rig") - RigLog.proj())
```

### JSON values

**Search for:** `[{,] *["'][A-Za-z_]+\.[A-Za-z0-9_.]+["'] *:`

**In 2.4:** the result changes silently on MySQL. On PostgreSQL, these restrictions raised an error
before. A number matches only a JSON number, and `True` or `False` match only a JSON boolean. Before,
`True` matched `1` but not `true`, and `64` also matched the string `"64"`.

Restrict by the type that the JSON document holds:

```python
# Before
Rig & {"settings.calibrated": True}  # stored as 1
Rig & {"settings.gain": 64}  # stored as "64"

# After
Rig & {"settings.calibrated": 1}
Rig & {"settings.gain": "64"}  # also matches the number 64
```

### `dj.U` and NULL

**Search for:** `dj\.U\(`

**In 2.4:** the result changes silently. `dj.U("nickname") & Subject` and
`dj.U("nickname").aggr(Subject, ...)` leave out rows whose `nickname` is NULL. Before, these rows
formed one more group.

```python
# Before
counts = dj.U("nickname").aggr(Subject, n="count(*)")

# After
counts = dj.U("nickname").aggr(Subject, n="count(*)")
unnamed = dj.U().aggr(Subject & "nickname IS NULL", n="count(*)")  # if you need them
```

### Backslashes on PostgreSQL

**Search for:** `\\\\`

**In 2.4:** the result changes silently on PostgreSQL. A dict restriction by a string that holds a
backslash finds the row with that string. Before, it found nothing. MySQL is unchanged. If you doubled
the backslashes to work around this, remove the extra ones, in restrictions and in stored values:

```python
# Before
Subject & {"species": "a\\\\b"}

# After
Subject & {"species": "a\\b"}
```

### Fetching `<npy@>` columns

**Search for:** `to_arrays\(|\.fetch\(`

**In 2.4:** the result changes silently. A fetched `<npy@>` column is an array of references, which
read their files when you use them. Before, the files were read at once, and arrays of equal shape were
stacked into one array. `<blob>` and `<blob@>` columns are unchanged.

```python
# Before
traces = Recording.to_arrays("trace")

# After
import numpy as np

traces = np.stack([ref.load() for ref in Recording.to_arrays("trace")])
```

### Garbage collection takes two runs

**Search for:** `\.collect\(`

**In 2.4:** the result changes silently. `collect(dry_run=False)` labels the unreferenced files and
deletes only those labeled longer ago than the grace period, 7 days by default. The first run deletes
nothing. A scheduled call needs no change, but frees storage one grace period later.

```python
# Before
dj.gc.GarbageCollector(schema, store="main").collect(dry_run=False)

# After
gc = dj.gc.GarbageCollector(schema, store="main")
gc.collect(dry_run=False)  # run this on a schedule
print(gc.status())  # what is labeled, and when it can be deleted
```

!!! warning

    Upgrade every program that writes to the store before you collect garbage with 2.4. Earlier
    versions do not remove the label of a file that they use again, so the file could be deleted.

### Taking tables out of a diagram

**Search for:** `Diagram\(.*\) *-`

**In 2.4:** the result changes silently when you subtract a table or a diagram. Subtraction removes
rows and keeps every table. Subtracting a number raises an error, see
[Diagram calls](#diagram-calls).

```python
# Before
diagram = dj.Diagram(schema) - Session

# After
diagram = dj.Diagram(schema).remove(Session)  # with its parts
```

### Comparing tier names

**Search for:** `__name__.*(Manual|Imported|Computed)`

**In 2.4:** the result changes silently. `dj.Manual`, `dj.Imported`, and `dj.Computed` are now names
for the classes `dj.Entry`, `dj.Ingest`, and `dj.Compute`, so `dj.Manual.__name__` is `"Entry"`.

```python
# Before
is_manual = Subject.__bases__[0].__name__ == "Manual"

# After
is_manual = Subject.tier == "Entry"
```

You do not have to rename the tiers in your own tables. The old names keep working.

## Step 6: Replace what now raises an error

### Jobs tables

**Search for:** `reserve_jobs|\.jobs\b`

**In 2.4:** using a jobs table that an earlier version declared raises `DataJointError`. The attributes
of jobs tables now start with an underscore, so that the primary key of your table can have an attribute
named `status`, `user`, or `pid`. Drop the jobs tables of each existing schema and declare them again:

```python
# After
for jobs in schema.jobs:
    jobs.drop()
schema.declare_jobs()
```

Stop all workers first, those on 2.3 included. Your data is not affected: the next
`populate(reserve_jobs=True)` or `jobs.refresh()` fills the jobs tables again. What is lost is the
record of past errors, completed jobs, and ignored jobs. Ignored jobs would run again, so carry them
over:

```python
ignored = {
    jobs.full_table_name: (jobs & "status = 'ignore'").keys()
    for jobs in schema.jobs
    if "status" in jobs.heading.secondary_attributes  # not if your key has an attribute named status
}

for jobs in schema.jobs:
    jobs.drop()
schema.declare_jobs()

for jobs in schema.jobs:
    for key in ignored.get(jobs.full_table_name, []):
        jobs.ignore(key)
```

`declare_jobs()` also declares the jobs tables that do not exist yet. In 2.4 they are declared together
with their Ingest or Compute tables, not on first use.

Then add the underscore wherever your code names these attributes. `status` is now `_status`, and the
same holds for `priority`, `created_time`, `scheduled_time`, `reserved_time`, `completed_time`,
`duration`, `error_message`, `error_stack`, `user`, `host`, `pid`, `connection_id`, and `version`:

```python
# Before
SessionStats.jobs.errors.to_arrays("error_message")
SessionStats.jobs & {"status": "error"}

# After
SessionStats.jobs.errors.to_arrays("_error_message")
SessionStats.jobs & {"_status": "error"}
```

In a jobs table these attributes are visible, so you do not need `unhide()`.

!!! warning

    A dict restriction by an old name is ignored without an error, so
    `(SessionStats.jobs & {"status": "error"}).delete()` would delete every job. Use the properties
    `jobs.errors`, `jobs.pending`, and `jobs.ignored`, which have not changed.

### `insert(replace=True)`

**Search for:** `replace *= *True`

**In 2.4:** raises `DataJointError`. Delete the row and insert it again, in one transaction:

```python
# Before
Rig.insert1(row, replace=True)

# After
with dj.conn().transaction:
    (Rig & {"rig": row["rig"]}).delete_quick()
    Rig.insert1(row)
```

`delete_quick()` raises `IntegrityError` if other rows reference the deleted one. To correct a value
that is not in the primary key, use [`update1()`](update-data.md) instead.

### Table methods on a projection

**Search for:** `proj\([^)]*\)\)*\.(delete|drop|insert|insert1|alter|describe|full_table_name)`

**In 2.4:** raises `AttributeError`. `proj()` always returns a query, never a table. Call the method on
the table or on a restriction of it:

```python
# Before
(Session & key).proj().delete()

# After
(Session & key).delete()
```

### Copying rows with stored files

**Search for:** `\.insert\([A-Z(]`

**In 2.4:** raises `DataJointError` if the query fills an attribute that is kept in object storage,
such as `<blob@>`, `<attach@>`, `<npy@>`, or `<object@>`. Before, the two rows shared one file. Insert
fetched rows, so that each row gets its own file. Load `<npy@>` values first:

```python
# Before
RecordingCopy.insert(Recording & key)

# After
RecordingCopy.insert(dict(row, trace=row["trace"].load()) for row in Recording & key)
```

For `<blob@>` and `<attach@>`, `RecordingCopy.insert(row for row in Recording & key)` is enough.

If you copied such rows with 2.3, name the schemas that hold the copies when you collect garbage in the
schema of the originals: `dj.gc.GarbageCollector(schema, store="main", reference_schemas=[copy_schema])`.

### Attributes that the table does not have

**Search for:** `\.insert\(|except KeyError`

**In 2.4:** an insert raises `DataJointError` if any row names an unknown attribute. Before, only the
first row was checked, with a `KeyError`, and unknown names in later rows were dropped. Correct the
names, or skip them on purpose:

```python
# Before
Rig.insert(rows)  # the second row has an extra key

# After
Rig.insert(rows, ignore_extra_fields=True)
```

### Database errors caught inside a transaction

**Search for:** `except .*(DuplicateError|IntegrityError|DataJointError)`

**In 2.4:** raises `DataJointError` on PostgreSQL and DuckDB. After a failed statement, they undo the
whole transaction. Before, the block ended without an error although nothing was saved. This applies to
every `make()`, which runs in a transaction. MySQL is unchanged.

```python
# Before
with dj.conn().transaction:
    try:
        Rig.insert1(row)
    except dj.errors.DuplicateError:
        pass

# After
with dj.conn().transaction:
    Rig.insert1(row, skip_duplicates=True)
```

If such code ran on PostgreSQL with 2.3, check its tables: some rows may be missing.

### Diagram calls

**Search for:** `Diagram\.(cascade|trace)\(|\.restrict\(|Diagram\(.*\) *[-+] *[0-9]|add_parts`

**In 2.4:** raises an error that names the replacement.

```python
# Before
affected = dj.Diagram.cascade(Session & key)
sources = dj.Diagram.trace(Session & key)
neighbors = dj.Diagram(Session) + 1

# After
affected = (Session & key).cascade()
sources = (Session & key).trace()
neighbors = dj.Diagram.expand(dj.Diagram(Session), "down", max_steps=1)
```

For `- n`, write `"up"`. `cascade()` and `trace()` now include whole masters with all their parts;
pass `part_integrity="enforce"` or `"ignore"` to change that. A diagram is no longer a networkx graph:
use `diagram.tables`, `Session.parents()`, and `Session.children()`. `add_parts()` is gone and raises
`AttributeError`. Delete the call: parts are always shown with their master.

### Your own codecs

**Search for:** `def (encode|decode)\(`

**In 2.4:** a codec without the `context` argument raises `TypeError` on insert and fetch. `key` now
holds only the primary key values. The names of the schema, table, and field are in `context`:

```python
# Before
class Upper(dj.Codec):
    name = "upper"

    def get_dtype(self, is_store):
        return "varchar(80)"

    def encode(self, value, *, key=None, store_name=None):
        return f"{key['_field']}:{value.upper()}"

    def decode(self, stored, *, key=None):
        return stored

# After
class Upper(dj.Codec):
    name = "upper"

    def get_dtype(self, is_store):
        return "varchar(80)"

    def encode(self, value, *, key=None, context=None, store_name=None):
        return f"{context['field']}:{value.upper()}"

    def decode(self, stored, *, key=None, context=None):
        return stored
```

The new form also works on 2.3.4 and later. For a codec that writes to a store, also read the
[release notes](https://github.com/datajoint/datajoint-python/releases/tag/v2.4.0) on `config` and
`connection`.

### Restricting by `dj.U`

**Search for:** `[&-] *dj\.U\(`

**In 2.4:** raises `DataJointError`. Before, `query & dj.U(...)` returned all rows, and
`query - dj.U(...)` returned none. Put `dj.U` first to get the distinct values:

```python
# Before
Session & dj.U("quality")

# After
dj.U("quality") & Session
```

### Hidden attributes

**Search for:** `["']_job_|proj\(_|, *_[a-z]+ *=`

**In 2.4:** a dict restriction or an `order_by` that names a hidden attribute raises `DataJointError`.
Before, the restriction was ignored and every row returned. Make the attribute visible first:

```python
# Before
SessionStats & {"_job_version": "a1b2c3d"}

# After
SessionStats.unhide("_job_version") & {"_job_version": "a1b2c3d"}
```

`_job_version` and the other `_job_` attributes exist only in tables declared with
`dj.config.jobs.add_job_metadata = True`. `proj()` and `aggr()` also refuse new names that start with an
underscore.

### Definitions that are now refused

**Search for:** `definition *=`, or declare your schemas in an empty test database, which finds them all.

**In 2.4:** raises `DataJointError` when the table is declared. Existing tables keep working, but the
same code no longer builds a new database. These are the common cases.

Two foreign keys bring an attribute with the same name from unrelated tables. Here `Probe` and
`Stimulus` each define their own `channel`. Rename one:

```python
# Before
@schema
class Pairing(dj.Manual):
    definition = """
    -> Probe
    -> Stimulus
    """

# After
@schema
class Pairing(dj.Entry):
    definition = """
    -> Probe
    -> Stimulus.proj(stim_channel="channel")
    """
```

In an existing table of this kind, one column holds both attributes. Declare a new table and copy the
rows.

An Ingest or Compute table adds its own attribute to the primary key. Put the rows for one key in a
part:

```python
# Before
@schema
class Peaks(dj.Computed):
    definition = """
    -> Session
    peak : int32
    ---
    height : float64
    """

    def make(self, key):
        self.insert({**key, "peak": i, "height": h} for i, h in enumerate([0.5, 0.7]))

# After
@schema
class Peaks(dj.Compute):
    definition = """
    -> Session
    """

    class Peak(dj.Part):
        definition = """
        -> master
        peak : int32
        ---
        height : float64
        """

    def make(self, key):
        self.insert1(key)
        self.Peak.insert({**key, "peak": i, "height": h} for i, h in enumerate([0.5, 0.7]))
```

A part has no reference to its master. Add `-> master`:

```python
# Before
@schema
class Protocol(dj.Manual):
    definition = """
    protocol : varchar(16)
    """

    class Step(dj.Part):
        definition = """
        protocol : varchar(16)
        step : int32
        """

# After
@schema
class Protocol(dj.Entry):
    definition = """
    protocol : varchar(16)
    """

    class Step(dj.Part):
        definition = """
        -> master
        step : int32
        """
```

A part references its master twice, or references a table that depends on its master. Store the link in
a separate table:

```python
# Before
@schema
class Experiment(dj.Manual):
    definition = """
    experiment : int32
    """

    class Link(dj.Part):
        definition = """
        -> master
        -> master.proj(other_experiment="experiment")
        """

# After
@schema
class Experiment(dj.Entry):
    definition = """
    experiment : int32
    """

@schema
class ExperimentLink(dj.Entry):
    definition = """
    -> Experiment
    -> Experiment.proj(other_experiment="experiment")
    """
```

!!! warning "Existing parts that reference a table that depends on their master"

    With such a part in the database, `delete()` on its master and `dj.Diagram(schema)` raise an error,
    whatever `part_integrity` is. Save the rows of the part, drop it, for example with
    `Experiment.Link.drop()`, and store the link in a separate table.

A primary-key attribute has a constant default. Remove the default and give the value in each insert:

```python
# Before
definition = """
probe_id=1 : int32
"""

# After
definition = """
probe_id : int32
"""
```

## Step 7: Act on the warnings

These calls work in 2.4 with a warning. A later release will refuse them.

### Overriding `key_source`

**Search for:** `key_source`

**In 2.4:** a `DeprecationWarning`. Declare `key_scope`, a condition on the default key source, which is
the join of the tables referenced from the primary key:

```python
# Before
@schema
class GoodStats(dj.Computed):
    definition = """
    -> Session
    ---
    n_trials : int32
    """

    key_source = Session & "quality = 'good'"

    def make(self, key):
        self.insert1({**key, "n_trials": len(Session.Trial & key)})

# After
@schema
class GoodStats(dj.Compute):
    definition = """
    -> Session
    ---
    n_trials : int32
    """

    key_scope = Session & "quality = 'good'"

    def make(self, key):
        self.insert1({**key, "n_trials": len(Session.Trial & key)})
```

If the override changes the attributes of the key, redesign the table: take its primary key from
foreign keys, and store the rows computed for one key in a part.

### Inserting into a part outside `make()`

**Search for:** `\.[A-Z][A-Za-z]*\.insert1?\(`

**In 2.4:** a `FutureWarning`, if the master is an Ingest or Compute table. Insert the part rows in the
`make()` of the master, or state that the exception is intended:

```python
# Before
SessionStats.Outlier.insert1(outlier)

# After
SessionStats.Outlier.insert1(outlier, allow_direct_insert=True)
```

### Union of unrelated tables

**Search for:** `[A-Za-z)] \+ [A-Z(]`

**In 2.4:** a `FutureWarning`, when a primary-key attribute does not come from the same original table
in both operands. Unrelated rows with equal values are merged. Make both tables reference one common
parent table, or combine the results in Python:

```python
# Before
channels = (Probe + Stimulus).to_dicts()

# After
channels = [dict(row, source="probe") for row in Probe] + [dict(row, source="stimulus") for row in Stimulus]
```

### `database_prefix`

**Search for:** `database_prefix|DJ_DATABASE_PREFIX`

**In 2.4:** a warning that the setting will be removed in 2.5. DataJoint does not add it to schema
names. Remove it from your configuration, and give each project its own PostgreSQL database, selected
with `database.name`, or its own MySQL server.

## Step 8: Check the upgraded pipeline

1. **Declare everything in an empty test database.** Import all your schema modules with the
   configuration pointing to it. This finds every definition that 2.4 refuses.

2. **Check the version and the connection** in the upgraded environment:

    ```python
    import datajoint as dj

    print(dj.__version__)
    print(dj.config.database.backend, dj.config.database.port)
    dj.conn()
    ```

3. **Drop the jobs tables and declare them again** in every existing schema, with all workers stopped.
   To keep ignored jobs, see [Jobs tables](#jobs-tables):

    ```python
    for name in ["lab", "acquisition"]:  # your schemas
        schema = dj.Schema(name)
        for jobs in schema.jobs:
            jobs.drop()
        schema.declare_jobs()
    ```

4. **Preview your routine deletes** and compare the counts with what you expect:

    ```python
    print((Subject & key).cascade().counts())
    ```

5. **Compare the number of keys left to compute** with the number under 2.3.7, for each Ingest and
   Compute table. A difference points to a `key_source`, `T - key`, or `dj.U` expression that changed:

    ```python
    remaining, total = SessionStats.progress()
    ```

6. **Report on garbage before collecting it.** Without `dry_run=False`, nothing changes:

    ```python
    dj.gc.GarbageCollector(schema, store="main").collect()
    ```

    Collect only when every program that writes to the store runs 2.4.

7. **Upgrade the workers** that run `populate()`, then remove the `datajoint<2.4` pins.

## See also

- [2.4.0 release notes](https://github.com/datajoint/datajoint-python/releases/tag/v2.4.0): the
  complete list of changes
- [Installation](installation.md): drivers and other optional dependencies
- [Configure Database](configure-database.md): all connection settings
- [Delete Data](delete-data.md): cascading deletes and confirmation
- [Run Computations](run-computations.md): `populate()` and key sources
- [Clean Up Storage](garbage-collection.md): garbage collection
