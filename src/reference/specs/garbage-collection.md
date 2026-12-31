# Garbage Collection Specification

This document specifies how DataJoint reclaims object-store files that no table row references any more. Collection labels an unreferenced file as deleted, in place, and deletes it only after a grace period and a second check. An insert that brings the same contents removes the label. Collection never moves or copies a file.

For the task-oriented guide, see [Clean Up Object Storage](../../how-to/garbage-collection.md). For store layout and prefixes, see [Object Store Configuration](object-store-configuration.md). For the adapter contract, see [Storage Adapter API](storage-adapter-api.md).

!!! version-added "New in 2.4"
    Two-phase collection replaces single-pass deletion. Through 2.3, `collect(dry_run=False)` deleted orphans in the same pass that found them, which could delete a file that a concurrent insert was about to reference. Tracking: [datajoint-python#1478](https://github.com/datajoint/datajoint-python/issues/1478), [datajoint-python#1445](https://github.com/datajoint/datajoint-python/issues/1445).

## Guarantee

Throughout this page, each *Race:* note names the failure that the rule before it prevents.

Garbage collection never deletes a file that a committed row references, or that a row being written at the time will reference once it commits. This holds when:

- no write takes longer than the grace period ([Grace period](#grace-period));
- the scan reads every row that references the store's files ([References](#references));
- every client that writes to the store's schemas, or collects the store, runs DataJoint 2.4 or later;
- the collector and every writer reach the same primary database server ([One database server](#one-database-server));
- every delete call that purge sends ends within the settle time of the lock check before it ([The settle time](#the-settle-time));
- the collector process never pauses longer than the settle time between a lock check and the end of the delete call that follows it ([The settle time](#the-settle-time)).

Deleting rows never deletes their files. `delete()`, `delete_quick()` and `drop()` leave the old files in place. Apart from the cleanup of a staged insert that fails before its row is inserted, collection is the only way managed files are removed.

## Scope

```python
gc = dj.gc.GarbageCollector(schema_a, schema_b, store="main")
```

- A collector works on one store (`None` or `""` is the default store) and the schemas given, which must share one connection.
- Every managed path embeds its schema name, so a collector lists, labels and deletes only its own schemas' files.
- Files under a former `hash_prefix` or `schema_prefix`, and objects under a `partition_pattern`, are not listed and so never collected in 2.4.
- The schema-addressed files of an existing schema whose name contains `=` are not listed either; new schemas with such names are refused ([Sections and units](#sections-and-units)).
- On an in-memory database (DuckDB), the constructor raises `DataJointError`, and writes keep no labels: collection would delete files that schemas on a database server still use.

## Orphans

### Sections and units

| Section | Written by | Path | Unit |
|---|---|---|---|
| Hash-addressed | `<hash@>`, external `<blob@>` and `<attach@>`, codecs that chain to them | `{hash_prefix}/{schema}/[{f1}/{f2}/]{hash}` | the file |
| Schema-addressed | `<object@>`, `<npy@>`, any schema-addressed codec | `{schema_prefix}/{schema}/{table}/{key attr=val}/…/{field}_{token}[.ext]` | the object root: the first path component below the primary-key folders, with its `.manifest.json` if any |
| Filepath | `<filepath@>` | anywhere else | never collected, except as described under the root-level layout |

A hash file's name is the hash of its contents, so rows that store identical bytes in one schema share one file, and a later insert of the same contents reuses it. A schema-addressed path carries a random token drawn on every write, so ordinary inserts never reuse one; a folder-valued object (for example Zarr) is one unit.

A unit is an **orphan** when no reference covers any of its files. A reference covers a path equal to it, any path under it, and the `.manifest.json` beside it. Hash-section listing keeps only 26-character lowercase Base32 names.

**Temporary files.** A local-store write goes through a hidden `.<16 hex digits>.tmp` file beside its destination. Such a file is never labeled. If the store client reports modification times, `mark()` deletes such a file once its modification time is older than `gc.grace_seconds` (a `grace_seconds` argument to `collect()` does not change this) and counts it in `temp_files_removed`. *Race:* a younger one may belong to a write still running. The cutoff compares the database clock with the file's modification time, which the store sets. `gc.grace_seconds` may be `0`; then `mark()` can delete the temporary file of a write still running. `mark()` gives no warning for this: only `purge()` and `collect()` warn, about a grace period of `0` for labels.

**Root-level layout** (`schema_prefix: ""`). Objects then sit directly under `{schema}/`, beside `<filepath@>` files and files from pre-2.0 DataJoint. Hash and filepath references also count as covering; files directly under `{schema}/` and pre-2.0 names (32 hex digits, optionally followed by `.` and a name) are never orphans; a schema that still has pre-2.0 `~external_*` tables is skipped and reported in `skipped_schemas`.

**Schema names that contain `=`.** Objects under a `partition_pattern` are stored at `{schema_prefix}/{attr=val}/…/{schema}/…`, so a path component right after `schema_prefix` that contains `=` is read as a partition folder. Table names cannot contain `=` (they come from CamelCase class names). From 2.4, `dj.Schema` and `create_parallel_schema` refuse to create a schema whose name contains `=` or `/` and raise `DataJointError`: every managed path embeds the schema name, and a `/` would split it into folders. MySQL and PostgreSQL accept both characters in a quoted schema name, and earlier releases created such schemas; they still load. An existing schema's schema-addressed section cannot be told apart from a partition folder, so the collector does not list it, reports the schema in `skipped_schemas` and logs a warning, and writes find no label to clear there. Its hash-addressed section holds no partition folders and is collected as any other, except when `hash_prefix` and `schema_prefix` are both empty, where the two sections share the same folders and the hash section is skipped too. *Race:* a label set on such a path would never be cleared by an `<object>` metadata insert that reuses it.

### References

**The collected schemas are read.** Every managed path names its schema, and an insert stores its files under the schema of its own table, so the rows that point to a schema's files are normally in that schema. The scan reads the collector's schemas. Three cases put a reference elsewhere: rows copied from another schema by `insert(query_expression)` before 2.4, which [raises from 2.4](data-manipulation.md) when such a query would fill an attribute kept in object storage; rows copied by the functions of `datajoint.migrate`; and an `<object>` value given as metadata with the `path` of another schema's file. `reference_schemas=[...]` names further schemas to read; their own files are not collected. A file referenced only from a schema that is not read, or from another database server, is an orphan to the scan and is deleted.

**Each schema must be read in full.** A schema that the connection cannot read in full is a scan error. MySQL's catalog leaves out the columns a connection cannot read, so their references would be missed without an error. The collector therefore checks each schema before the scan: `the connection cannot read every table of the schema, so the scan could miss references; files are kept.` PostgreSQL's catalog lists every column, and reading an unreadable table fails.

**Every store-backed column is read**, hidden (`_`-prefixed) attributes included, as raw stored values. The scan finds the columns in the catalog: every column of the schemas read whose comment records a codec type. Each value goes to its codec's `referenced_paths(value)`, which returns `(path, store)` pairs, returns nothing for `NULL`, and raises for a value it cannot parse. A column whose codec is not registered in the collector's process is read when its SQL type can hold store metadata (`json`, `jsonb`), and its values then raise; a column of another type (for example a pre-2.0 adapted attribute in a `longblob`) cannot reference the store and is skipped.

**Stores are matched by location, not name.** A reference counts when its store name resolves, through the current configuration, to the collector's store location (protocol, endpoint host, bucket or container, location, and the account, project or volume where the store sets one; for local stores, the resolved path). A store name that is not configured is a scan error. A reference with no store name covers its path in every store.

**One snapshot.** The scan runs in one read-only transaction at `REPEATABLE READ` (on MySQL, `START TRANSACTION WITH CONSISTENT SNAPSHOT, READ ONLY`), and lists schemas and tables inside it. *Race:* a row moved from one table to another during a scan that reads the tables at different moments is missed.

**Scan errors block changes.** Any error while listing the store-backed columns, reading a column, parsing a value, resolving a store name, or listing or sizing the store's files is recorded in `scan_errors`, as are a connection to a replica ([One database server](#one-database-server)) and a `reference_schemas` name that does not exist. `mark(dry_run=False)` and `purge(dry_run=False)` then raise and change nothing; a dry run reports the errors. *Race:* purge would treat files referenced from the unread rows as orphans. Mark is blocked only so that its report and labels come from complete scans.

## Labels

A label is a row in the hidden table `~gc_mark` of the schema named by the unit's path, so the path alone says where its label lives.

| Column | SQL type | Meaning |
|---|---|---|
| `path_hash` | `CHAR(32)`, primary key | MD5 of `path`, as 32 hex digits |
| `path` | `TEXT` | the hash file, or the object root |
| `marked_at` | `BIGINT` | database clock when the label was set |
| `claimed` | `BOOLEAN NOT NULL DEFAULT FALSE` | set by purge just before it deletes the unit's files |
| `size` | `BIGINT` | bytes in the unit when labeled |

Every column is `NOT NULL`.

A labeled unit stays readable. Labels carry no store: two stores that hold the same path in one schema share its label and its lock. Writes to either store clear it, and only the holder of the unit lock removes a claimed label. Among the stores in the collector's configuration, sharing a label never makes a deletion unsafe. A purge that finds a claimed unit with files in its own store deletes them and removes the label, so a claim set by a purge of a store it is not configured with ends there too.

`~gc_mark` is created with the schema's `~lineage` table, and by `mark(dry_run=False)` for a schema that lacks it when it finds an orphan unit there. A schema created before 2.4 may lack it. In a schema not yet known to have the table, a write first asks the catalog whether it exists (MySQL `information_schema.TABLES`, PostgreSQL `to_regclass`), one extra statement until the table is seen, and treats a missing table as no label: a label set later in a new table is younger than the write and the grace period covers it. A client may cache only that `~gc_mark` exists, never that it is missing; a cached table that turns out to be missing (the schema was dropped and declared again) counts as no label and is asked about again on the next write. *Race:* a write that skips the read on a cached answer that the table is missing reuses a unit labeled before it started.

All times are read from the database server as integer seconds since the Unix epoch (`UNIX_TIMESTAMP()`, `EXTRACT(EPOCH FROM clock_timestamp())`).

## Protocol

### The unit lock

Purge and the writes that reuse a unit exclude each other with a database lock named after the unit's path:

- MySQL: `GET_LOCK('dj_gc:<path_hash>', timeout)`, released with `RELEASE_LOCK`.
- PostgreSQL: a session advisory lock whose key is the first 16 hex digits of `path_hash` read as a signed 64-bit integer.

On PostgreSQL, two paths whose keys collide only wait for each other. The lock belongs to the session, so the server releases it when a client crashes. Statements that take, check or act under a unit lock run with automatic reconnection off. *Race:* a silent reconnect drops the lock while the client carries on as if it held it.

Once the scan and the store listing are done, before it takes its first unit lock (for `restore()`, which does not scan, at the start of its run), the collector's session sets an idle limit of twice the settle time (MySQL `wait_timeout`, PostgreSQL `idle_session_timeout`; an error in setting it stops that phase before it changes anything; in `collect()`, an error in the purge phase leaves the labels its mark phase set, as any purge error does), so a collector host that disappears without closing its connection releases its locks within that time instead of hours later.

### The settle time

The **settle time** is fixed at 5 minutes; there is no setting for it. Every delete call purge sends must end within the settle time of the lock check before it, through the store client's timeouts and retries, with the deadline counted from the check. For the `s3`, `gcs` and `azure` protocols the collector sets its client's timeouts and retries to fit; for other protocols the store client's own settings must, and for a `file` store the filesystem must not hang on a delete ([Storage Adapter API](storage-adapter-api.md#filesystem-operations-for-garbage-collection)). A credential refresh that a client makes before a request is bounded by its own settings, not by the collector's.

Purge holds the unit lock until each delete call ends, however long it takes ([Purge](#purge)), so the settle time matters only once the collector's session is lost. *Race:* the server releases the lock of a collector whose session is lost, while that collector may still have a delete call in flight. A claimed label is the sign of such a purge. Whoever takes the lock of a claimed unit waits the settle time, still holding the lock, before touching the unit's files or removing the claim, so the stray delete has landed by then.

### Mark

`mark()` raises `DataJointError` if called while the connection has a transaction open, also in a dry run. It scans references, lists the hash and schema sections of each collector schema, and deletes old temporary files. Then, for each orphan unit, it takes the unit lock without waiting (skipping the unit if it is held), inserts the label in one statement committed at once, with `marked_at` read in that statement (`INSERT IGNORE`, `ON CONFLICT DO NOTHING`, so a unit already labeled keeps its `marked_at`), and releases the lock. It deletes no unit. *Race:* a label not yet committed is invisible to a PostgreSQL clear, so without the lock a write that starts after `marked_at` could clear before the label commits, remove nothing, and have its unit purged before it commits.

A label is only a candidate: purge decides from its own scan, and removes the label of every unit that scan finds referenced. To clear wrong labels before any purge acts on them, including a purge that still runs with the configuration that produced them, use [`restore()`](#restore).

### Grace period

**No write takes longer than the grace period**, measured from the start of the transaction that writes the row (for a write outside a transaction, from its first clear or upload) to its commit. This covers staged inserts, large folder uploads, every upload inside a long `make()`, and `<object>` metadata inserts inside a long transaction.

*Race:* a file uploaded by a transaction that has not committed is unreferenced in every scan until that commit.

### Purge

`purge()` raises `DataJointError` if called while the connection has a transaction open, also in a dry run (*Race:* the claim must commit before any file is deleted). `purge(dry_run=False)` then:

1. Reads the database clock, `now`.
2. Scans references in a snapshot started after step 1, and ends the snapshot. Steps 3 to 5 run with each statement committed at once and seeing the latest committed data. *Race:* a scan started earlier can miss a row committed by a write that the grace period covers; a re-read in step 4.2 from the scan's snapshot misses a write's clear.
3. Deletes the unclaimed label of every referenced unit. A claimed label of a referenced unit stays, and `status()` counts it in `claimed`. For a hash-addressed file, a later write of the same contents or `restore()` clears it after waiting the settle time. For an object root it stays, as under [Labels with no files](#purge).
4. For each unreferenced unit whose label has `marked_at ≤ now − grace_seconds`:
   1. Takes the unit lock without waiting, and skips the unit if it is held.
   2. Reads the label again and skips the unit unless it still exists with `marked_at ≤ now − grace_seconds`. *Race:* a write may have cleared the label after the scan.
   3. If the label is already claimed, waits the settle time. Otherwise sets `claimed`, committed. *Race:* a stopped purge can leave a folder partly deleted, and a claimed label is how a later insert learns it. If the label is gone by then (step 3 of a purge of another store that references the unit removed it after the re-read), purge skips the unit and logs it; no report key counts it. *Race:* deleting with no claim recorded would leave a later write no sign of a delete still in flight.
   4. Deletes the unit's files, a folder's manifest last. Before each delete call it checks the lock with one statement on the locking session, which fails if the session is gone. *Race:* after a lost session, only one delete call may still be in flight, which the settle time covers. A file already missing counts as deleted.
   5. Deletes the label and releases the lock.

**Lost session.** If the collector's session is lost while purge works on a unit (the lock check fails, or any statement on the session fails because the session is gone), purge raises `DataJointError` and the run stops. The label stays claimed if the claim was set. A delete call still running at that moment keeps running in its worker thread. The server releases the lock, and a write can take it, wait the settle time on the claimed label and find the file. A delete call that does not end within the settle time of the lock check before it can still land after that; the guarantee does not cover it ([The settle time](#the-settle-time)).

**Failed delete calls.** A delete call that fails ends the unit: purge counts it in `errors`, lists it in `delete_errors` and releases the lock, and the next run retries it. The label stays claimed, with one exception: when the store refuses, with a `PermissionError`, to delete the only file of a unit that no earlier purge partly deleted, purge keeps the label but sets `claimed` back to `FALSE`. No delete can still land then, so the next purge or write of that unit does not wait the settle time. A refused delete in a unit with several files leaves the label claimed, because the unit may be partly deleted. A delete call still running at the settle time after the lock check is also reported as an error and leaves the label claimed, but only once the call ends: until then purge keeps the unit lock, and keeps its session alive with a statement every quarter of the settle time. *Race:* a timed-out request can still reach the store after the client gives up, so while the session lasts the lock is never released while a delete may land, and the next purge or write of a claimed unit still waits the settle time. A delete call that never returns therefore stalls the run; writes of that unit wait three times the settle time for the lock and then fail, and `restore()` counts the unit in `errors`. Purge leaves empty folders in place.

**Labels with no files.** An unreferenced label at least `grace_seconds` old whose unit has no file in this store is counted in `missing`. It is what a purge leaves when it stops after its last delete call, or a label that a mark run of another store set, since labels carry no store. Purge takes the unit lock without waiting (counting the unit in `skipped_locked` if it is held) and reads the label again. It leaves the label in place if another store in the collector's configuration, at another location and with prefixes that place the path in the same schema, holds the unit or cannot be checked: that store's purge acts on it. Otherwise it removes an unclaimed label, and a claimed label of a hash-addressed file after waiting the settle time; a later write of the same contents uploads the file again. It never removes the claimed label of an object root: such a label stays, counted in `claimed` by `status()`, and an `<object>` metadata insert of that path raises. *Race:* a store configured only in other processes cannot be checked, and it may hold the folder partly deleted; removing the claim would let a metadata insert reference it. Such a label is left by a purge that stopped after the root's last delete call. It stays until it is deleted by hand from `~gc_mark` once no store holds the root; every purge counts it in `missing` and logs a warning, and `status()` counts it in `claimed` and leaves it out of `oldest_mark` and `next_purge_at`.

**Why purge is safe.** Take a row `R`, in a schema the scan reads, that references unit `U` and that the scan does not see.

- If `R`'s transaction started before `U`'s label was set, it committed by `marked_at + grace ≤ now`, before the scan started, so the scan sees `R`.
- Otherwise `R`'s transaction started after `marked_at`. Mark sets and commits the label while holding the unit lock, and every clear takes that lock, so a clear made after `R` started comes after the label's commit and sees it. If `R` uploads, reuses or copies `U` through one of the [writes that reuse a unit](#writes-that-reuse-a-unit), that write clears the label under the unit lock first. A clear before purge took the lock leaves purge no label to act on. A clear after it finds `U` deleted, and the write uploads `U` again or raises. If a later mark run labeled `U` again, its new `marked_at` is later than `R`'s start, and the first case applies.
- On MySQL, a copy `R` holds read locks on its source rows until it commits, so the scan sees the source row.

### Writes that reuse a unit

**Hash-addressed values.** `put_hash` writes in these steps:

1. Takes the unit lock, waiting up to three times the settle time, then fails.
2. Reads the path's label (after the catalog check for `~gc_mark` described under [Labels](#labels)).
3. If the label is claimed, waits the settle time.
4. Deletes the label, if there is one.
5. Releases the lock.
6. Checks whether the file exists, and uploads it if it does not.

*Race:* purge decides from a scan that cannot see this write's row; without the clear, purge would delete the file after the write found it. Without the lock, purge could delete it between the write's clear and its check.

**The clearing connection.** Steps 1 to 5 run on a second database session that the same `dj.Connection` opens on first need, with the same credentials, each statement committed at once. *Race:* the cleared label must be visible to purge before the lock is released, while the insert's own transaction may stay open for hours. A rollback of the insert leaves the unit unlabeled; the next mark run labels it again with a later `marked_at`. If the server has ended the idle clearing session, the write opens a new one once before it takes the lock; no lock was held, so this is safe. Any other error on this connection fails the write.

`Table` passes the connection to codecs in `context`, `put_hash` raises without one, and `<hash>` raises when the context names no schema. `<blob@>`, `<attach@>` and `update1` reach the same steps. A codec writes hash contents only through `put_hash`, and builds schema-addressed paths only through `build_object_path`. *Race:* a codec that checks for a hash file on its own reuses a labeled file without clearing the label.

**`<object>` values given as metadata with a `path`** (the route staged inserts use). The insert takes the unit lock as above and reads the label. It raises, leaving the label in place, if the label is claimed. Otherwise it deletes the label, releases the lock, and raises if the object does not exist; a folder exists while its manifest, or at least one file under it, does. A path inside a folder object clears the label of its object root. *Race:* a stopped purge can leave a folder partly deleted, and a finished purge leaves nothing; either way the row would point to missing files. A path under a partition pattern, or in the schema-addressed section of a schema whose name contains `=`, is never labeled, so its clear is skipped. The claim is what tells this insert that a deletion was interrupted, so purge removes the claim of an object root only right after it deletes the root's remaining files in its own store, or when the store refuses to delete the root's only file ([Failed delete calls](#purge)); the claim of a root with no files left stays ([Labels with no files](#purge)).

**`insert(query_expression)`** copies references on the server from rows that exist when it runs. The scan of a schema reads all of its rows, so rows of one schema can share a file. A query that selects from a table of another schema raises, and inserts nothing, when it would fill a hash-addressed or schema-addressed attribute; a table used only in a restriction does not count. A table of another schema named in hand-written SQL, or read through a database view, is not detected.

*Race:* a row `S` whose file was labeled while `S` was still being written is copied by a long transaction, `S` is then deleted, and purge runs before the copy commits; no scan sees either row. When the copied columns include hash-addressed or schema-addressed values (`<filepath@>` columns are never collected and need no step):

- On PostgreSQL, the copy returns the copied hash- and schema-addressed values (`RETURNING`), and each unit they reference is then cleared and checked as for an `<object>` metadata insert. A copy made outside a transaction runs in one of its own. If a clear or check fails, the copy is undone and raises, also inside a transaction that the caller goes on to commit.
- On MySQL, InnoDB holds shared locks on the source rows until the copy's transaction ends, at `REPEATABLE READ` (the default) or `SERIALIZABLE`. A copy raises at `READ COMMITTED` or `READ UNCOMMITTED`, where InnoDB takes no such locks. Inside a transaction, the level is read from the server's record of the current transaction (`performance_schema.events_transactions_current`), or from the session's level when that record cannot be read. A copy made outside a transaction reads the session's level and runs in a transaction of its own, started at that level. *Race:* a `SET TRANSACTION ISOLATION LEVEL` for the next transaction only does not show in the session's level, and would otherwise apply to the copy unchecked.

Schema-addressed values written by ordinary inserts need no step: each encode draws a new path.

### Restore

`restore()` undoes a mark run that labeled the wrong files, for example one run with a wrong store configuration or without a schema that `reference_schemas` should have named. It clears the wrong labels at once, so that no purge acts on them, including a scheduled purge that still runs with the configuration that produced them. A purge with the corrected configuration also removes the labels of units its scan finds referenced, but files referenced only from outside the scanned schemas need `restore()`. It clears labels: all labels in the collector's schemas, or only those of the schemas or unit paths given. `paths` are unit paths, as `mark(verbose=True)` logs them. `schemas` outside the collector's schemas, and `paths` that are not unit paths in them, raise `DataJointError`. A schema without `~gc_mark` has no labels, and restore does not create the table. It raises `DataJointError` if called while the connection has a transaction open, also in a dry run, and runs each statement committed at once. For each label it:

1. Takes the unit lock, waiting up to three times the settle time; if the wait fails, counts the unit in `errors` and moves on.
2. Reads the label again, and skips the unit if it is gone.
3. If the label is claimed and the unit is a hash-addressed file, waits the settle time. If the label is claimed and the unit is a schema-addressed object root, leaves the label in place, counts the unit in `claimed`, releases the lock and moves on: the next purge deletes any of its files left.
4. Deletes the label and releases the lock.

A unit counted in `errors` keeps its label, and running restore again retries it. A mark run that overlaps a restore can label a restored unit again.

A claimed label means a purge stopped while deleting the unit, so the unit may be partly or wholly deleted. A hash-addressed file can be restored, because a later write of the same contents uploads it again. A partly deleted folder cannot be put back, and its manifest, deleted last, would make it look present; so restore leaves a claimed object root's label in place, and the next purge deletes any of its files left. With `verbose=True`, each such path is logged. Labels carry no store, so restore clears a path's label for every store that holds it. Clearing a label only delays collection: a restored unit that is still unreferenced is labeled again by the next mark run, with a new `marked_at`, and purged one grace period after that.

### One database server

Locks and labels hold only on the server that keeps them, and a replica can lag. The collector and every writer must reach the same primary server, directly or through a pool that keeps a session on one server connection. The scan treats a connection to a replica as a scan error (`pg_is_in_recovery()`; `@@global.read_only` or `@@innodb_read_only`). A cluster that accepts writes on several servers cannot be detected and is not supported.

### Crashes

No phase needs a resume step.

- A mark run that stops leaves only valid labels.
- A purge that stops leaves at most one claimed label per run. The next purge finishes it after the settle time. If no file of the unit is left, it removes the label of a hash-addressed file after the settle time and keeps the label of an object root ([Labels with no files](#purge)); a hash write waits the settle time, clears it and uploads the file if it is gone; an `<object>` metadata insert of it raises, and so does a copy of it on PostgreSQL; `restore()` leaves it in place ([Restore](#restore)).
- A write or a restore run that stops after clearing a label leaves the unit unlabeled; the next mark run labels it again.

## Configuration

| Key | Default | Meaning |
|---|---|---|
| `gc.grace_seconds` | `604800` (7 days) | Default grace period for `purge()` and `collect()`, and the age at which a temporary file counts as abandoned. Environment variable `DJ_GC_GRACE_SECONDS`. Read from the collector's configuration. |

The settle time (5 minutes) is fixed and has no setting.

## API

`dj.gc.GarbageCollector(*schemas, store=None, config=None, reference_schemas=None)`. `config` defaults to the connection's configuration. The constructor raises `DataJointError` if no schema is given, the schemas use different connections, the store is not configured, or the store's filesystem lacks `ls`, `exists`, `size` or `info`, single-file deletion (`rm_file`), or `isdir`. `reference_schemas` takes schema objects or names, in addition to `schemas`.

| Method | Changes |
|---|---|
| `collect(dry_run=True, verbose=False, *, grace_seconds=None)` | with `dry_run=False`: `mark()` then `purge(grace_seconds)` |
| `mark(dry_run=True, verbose=False)` | labels orphan units, deletes old temporary files |
| `purge(dry_run=True, verbose=False, *, grace_seconds=None)` | unlabels referenced units, deletes expired unreferenced ones |
| `restore(dry_run=True, verbose=False, *, schemas=None, paths=None)` | clears labels: all in the collector's schemas, or those of the given schemas (a subset of the collector's, as objects or names) or unit paths |
| `status()` | none; reads labels only |

`grace_seconds=None` uses `gc.grace_seconds`; `0` is accepted with a warning, and a negative value raises. `verbose=True` logs each column scanned, each unit labeled, each file deleted and each label cleared.

**Dry runs.** With `dry_run=True` (the default), `collect()`, `mark()` and `purge()` run the full scan and report without changing anything, and `restore()` counts the labels it would clear. `mark()`, `purge()` and `restore()` raise `DataJointError` when the connection has a transaction open, also in a dry run; `collect(dry_run=True)` does not, since it runs on its own session and changes nothing. In a dry run the counts mean:

- `marked`, `marked_bytes`: orphan units that have no label yet, whether or not their locks are free.
- `temp_files_removed`: temporary files older than `gc.grace_seconds`, on stores whose client reports modification times.
- `unmarked`: unclaimed labels of units the scan finds referenced.
- `missing`: unreferenced labels at least `grace_seconds` old whose unit has no file in this store, before any check of other stores.
- `deleted`, `bytes_freed`, `hash_paths_deleted`, `schema_paths_deleted`, `skipped_locked`: 0. A dry run does not count what purge would delete.
- `pending`, `pending_bytes`, `claimed`, `oldest_mark`, `next_purge_at`: the labels as they stand.
- `restore()`: `claimed` counts claimed labels of object roots, and `restored` and `restored_bytes` count every other label it would clear.

**Reports.** The scan keys of 2.3 `collect()` come in every report of `mark()`, `purge()` and `collect()`: `hash_paths_referenced`, `hash_paths_stored`, `hash_paths_orphaned`, `hash_paths_orphaned_bytes`, `orphaned_hash_paths`, the same five for `schema_paths`, `scan_errors` and `skipped_schemas`. `*_paths_referenced` counts the referenced paths in this store that lie in the sections of the collector's schemas, not references to other schemas' files. `orphaned_hash_paths` lists orphan hash files; `orphaned_schema_paths` lists every file of each orphan object root, and `schema_paths_orphaned` counts those files.

| Method | Further keys |
|---|---|
| `mark()` | `marked`, `marked_bytes` (units newly labeled), `temp_files_removed`, `skipped_locked`, `errors` (temporary files that could not be deleted), `dry_run` |
| `purge()` | `deleted`, `bytes_freed`, `hash_paths_deleted`, `schema_paths_deleted` (purged files), `unmarked`, `skipped_locked`, `missing`, `errors`, `delete_errors`, `dry_run`, and the `status()` keys after the run except `schemas`, with `next_purge_at` counted from the run's grace period |
| `collect()` | the keys of `purge()` and `marked`, `marked_bytes`, `temp_files_removed`. With `dry_run=False` the scan keys are those of the mark scan, and `errors` and `skipped_locked` add both phases. |
| `status()` | `pending`, `pending_bytes`, `claimed`, `oldest_mark`, `next_purge_at`, and `schemas`, a list with `schema`, `pending`, `pending_bytes`, `claimed` and `oldest_mark` per schema. Times are database-clock seconds since the Unix epoch, `None` without labels; `oldest_mark` and `next_purge_at` cover unclaimed labels; `next_purge_at` is `oldest_mark` plus `gc.grace_seconds`. |
| `restore()` | `restored`, `restored_bytes`, `claimed` (claimed object roots left in place), `errors`, `dry_run` |

`hash_references(verbose=False)`, `schema_references(verbose=False)` and `filepath_references(verbose=False)` keep their signatures and follow the reference rules above: each returns the referenced paths in the collector's store, from every schema the scan reads, and records failures in the scan errors. `list_hash_paths(schema_name)` and `list_schema_paths(schema_name)` return `{path: size}` for one schema's section. `delete_schema_path()` is deprecated, since it deletes without labeling.

!!! note "Upgrading"
    A scheduled `collect(dry_run=False)` keeps working, but frees space one grace period later than before. Upgrade every client that writes to the store's schemas before the first purge, and upgrade or stop any collection job still running on 2.3. Versioned buckets, soft-delete retention and object locks can delay or refuse freeing space.

## Storage requirements

Collection lists, inspects and deletes files; it never moves, copies or rewrites them and needs no conditional request. It uses `ls`, `size` or `info`, `exists`, `isdir`, and single-file deletion (`rm_file`); `modified` is optional and enables the removal of temporary files. Store clients must end a delete call within the settle time of the lock check before it; the collector sets this up for the `s3`, `gcs` and `azure` protocols.

## Orphaned jobs tables

`dj.gc.collect_jobs_tables(*schemas, dry_run=True)` drops jobs tables (`~~name`) whose Compute (`dj.Computed`) or Ingest (`dj.Imported`) table no longer exists ([datajoint-python#1644](https://github.com/datajoint/datajoint-python/issues/1644)). It needs no labels, because a jobs table holds only scheduling state that `populate()` rebuilds. It returns `{"orphaned", "dropped", "errors", "dry_run"}`.

## Required tests

- A reference model of orphans and units, checked on every backend, including a row in another schema whose file survives collection of the source schema when `reference_schemas` names that schema.
- Store matching by location: two names for one location, a renamed store, an unconfigured name, an empty name.
- A hash write against purge on MySQL and PostgreSQL at every interleaving: clear before purge takes the lock, while purge holds it, after it releases it, and (on MySQL) after the scan but before purge takes the lock. The committed row's file exists in each case.
- A write against mark on PostgreSQL: the write clears while mark is labeling the unit, then starts its transaction; purge never deletes the unit before the write commits.
- A purge stopped after claiming, and a purge whose session is killed during a delete call: a hash write waits the settle time and its file exists afterwards, also when a second hash write of the same contents follows and the first is killed during its wait; an `<object>` metadata insert raises.
- A delete call that runs past the settle time and then lands: purge holds the lock until it ends, the label stays claimed, and the next hash write waits the settle time, and its file exists afterwards.
- A label with no file in the collector's store: purge leaves it while another configured store holds the unit, claimed or not. Otherwise it removes an unclaimed label and a claimed hash-file label (after the settle time), and keeps a claimed object-root label, after which an `<object>` metadata insert of the path raises.
- A claim that finds the label already removed by a purge of another store: purge deletes nothing.
- A label shared by two stores and claimed by one: a purge of the other store leaves it claimed.
- A clear on the clearing connection, then the insert rolls back: the next mark run labels the file again, and it is never purged while referenced.
- An `insert(query_expression)` that selects from another schema and would fill an attribute kept in object storage raises and inserts nothing. Within one schema it copies the rows, and a shared file survives until no row references it.
- A copy inside a long transaction, its source row deleted, and a purge before the copy commits, on MySQL and PostgreSQL: the file survives, or the copy raises. On PostgreSQL, a copy from an outer join succeeds, and a copy that raises inside a transaction leaves no rows when the caller commits.
- On MySQL, a user with access to the collected schema alone can collect it. A schema read in part, collected or named in `reference_schemas`, is a scan error, and no file is deleted.
- `restore()` against purge: a restore that waits for the lock while purge deletes a unit finds the label gone and skips it; a restore of a claimed hash label waits the settle time before clearing it, and a restore of a claimed object-root label leaves it, counts it in `claimed`, and the next purge deletes any of its files left; the next purge deletes no restored unit, and the next mark run labels an unreferenced one again with a later `marked_at`.
- `restore()` with `dry_run=True` changes nothing; with `schemas` or `paths` it clears only those labels; a schema or path outside the collector's schemas raises; a schema without `~gc_mark` reports no labels and gets no table.
- A scan through a replica is a scan error; `mark()`, `purge()` and `restore()` inside an open transaction raise; young temporary files survive.
- A hash write into a schema without `~gc_mark` reads no missing table; a copy on MySQL at `READ COMMITTED` raises, also when the level was set for that transaction only, and a copy outside a transaction runs at the level it checked.

## See Also

- [Clean Up Object Storage](../../how-to/garbage-collection.md)
- [Object Store Configuration](object-store-configuration.md)
- [Storage Adapter API](storage-adapter-api.md)
- [Codec API](codec-api.md)
- [Data Integrity](../../explanation/data-integrity.md)
