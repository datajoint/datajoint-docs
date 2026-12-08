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
- the collector process never pauses longer than the settle time between a lock check and the end of the delete call that follows it ([The settle time](#the-settle-time)).

Deleting rows never deletes their files. `delete()`, `delete_quick()`, `drop()` and `insert(replace=True)` leave the old files in place. Apart from the cleanup of a staged insert that fails before its row is inserted, collection is the only way managed files are removed.

## Scope

```python
gc = dj.gc.GarbageCollector(schema_a, schema_b, store="main")
```

- A collector works on one store (`None` or `""` is the default store) and the schemas given, which must share one connection.
- Every managed path embeds its schema name, so a collector lists, labels and deletes only its own schemas' files.
- Files under a former `hash_prefix` or `schema_prefix`, and objects under a `partition_pattern`, are not listed and so never collected in 2.4.
- On DuckDB, `mark()`, `purge()` and `restore()` raise `DataJointError` in 2.4; dry runs and `status()` work.

## Orphans

### Sections and units

| Section | Written by | Path | Unit |
|---|---|---|---|
| Hash-addressed | `<hash@>`, external `<blob@>` and `<attach@>`, codecs that chain to them | `{hash_prefix}/{schema}/[{f1}/{f2}/]{hash}` | the file |
| Schema-addressed | `<object@>`, `<npy@>`, any schema-addressed codec | `{schema_prefix}/{schema}/{table}/{key attr=val}/…/{field}_{token}[.ext]` | the object root: the first path component below the primary-key folders, with its `.manifest.json` if any |
| Filepath | `<filepath@>` | anywhere else | never collected, except as described under the root-level layout |

A hash file's name is the hash of its contents, so rows that store identical bytes in one schema share one file, and a later insert of the same contents reuses it. A schema-addressed path carries a random token drawn on every write, so ordinary inserts never reuse one; a folder-valued object (for example Zarr) is one unit.

A unit is an **orphan** when no reference covers any of its files. A reference covers a path equal to it, any path under it, and the `.manifest.json` beside it. Hash-section listing keeps only 26-character lowercase Base32 names.

**Temporary files.** A local-store write goes through a hidden `.<16 hex digits>.tmp` file beside its destination. Such a file is never labeled. Once its modification time is older than the grace period, `mark()` deletes it and counts it in `temp_files_removed`. *Race:* a younger one may belong to a write still running.

**Root-level layout** (`schema_prefix: ""`). Objects then sit directly under `{schema}/`, beside `<filepath@>` files and files from pre-2.0 DataJoint. Hash and filepath references also count as covering; files directly under `{schema}/` and pre-2.0 names (32 hex digits) are never orphans; a schema that still has pre-2.0 `~external_*` tables is skipped and reported in `skipped_schemas`.

### References

**Every schema is read.** `insert(query_expression)` copies stored metadata on the server, and an `<object>` value can be given as metadata with a `path`, so a row in schema B can point to a file of schema A. The scan therefore reads every DataJoint schema on the server. `reference_schemas=[...]` narrows it, with a warning. References from schemas the scan does not read, or from another database server, are invisible: a store referenced that way must not be collected.

**Every store-backed column is read**, hidden (`_`-prefixed) attributes included, as raw stored values. Each value goes to its codec's `referenced_paths(value)`, which returns `(path, store)` pairs, returns nothing for `NULL`, and raises for a value it cannot parse.

**Stores are matched by location, not name.** A reference counts when its store name resolves, through the current configuration, to the collector's store location (protocol, endpoint host, bucket and location; for local stores, the resolved path). A store name that is not configured is a scan error. A reference with no store name covers its path in every store.

**One snapshot.** The scan runs in one read-only transaction at `REPEATABLE READ` (on MySQL, `START TRANSACTION WITH CONSISTENT SNAPSHOT, READ ONLY`), and lists schemas and tables inside it. *Race:* a row moved from one table to another during a scan that reads the tables at different moments is missed.

**Scan errors block changes.** Any error while listing, reading a heading or a column, parsing a value, resolving a store, or walking the store is recorded in `scan_errors`, and `mark()` and `purge()` then raise and change nothing. *Race:* purge would treat files referenced from the unread rows as orphans. Mark is blocked only so that its report and labels come from complete scans.

## Labels

A label is a row in the hidden table `~gc_mark` of the schema named by the unit's path, so the path alone says where its label lives.

| Column | Type | Meaning |
|---|---|---|
| `path_hash` | 32 hex characters, primary key | MD5 of `path` |
| `path` | text | the hash file, or the object root |
| `marked_at` | 64-bit integer | database clock when the label was set |
| `claimed` | boolean | set by purge just before it deletes the unit's files |
| `size` | 64-bit integer | bytes in the unit when labeled |

A labeled unit stays readable. Labels carry no store: two stores that hold the same path in one schema share its label and its lock. Writes to either store clear it, and only the holder of the unit lock removes a claimed label, so sharing a label never makes a deletion unsafe.

`~gc_mark` is created with the schema's `~lineage` table, and by the collector for a schema that lacks it. A write always sends its read and clear, and treats a missing table (MySQL error 1146, PostgreSQL 42P01) as no label: a label set later in a new table is younger than the write and the grace period covers it. A client may cache that `~gc_mark` exists, never that it is missing. *Race:* a write that skips the clear on a cached answer reuses a unit labeled before it started.

All times are read from the database server as integer seconds since the Unix epoch (`UNIX_TIMESTAMP()`, `EXTRACT(EPOCH FROM clock_timestamp())`).

## Protocol

### The unit lock

Purge and the writes that reuse a unit exclude each other with a database lock named after the unit's path:

- MySQL: `GET_LOCK('dj_gc:<path_hash>', timeout)`, released with `RELEASE_LOCK`.
- PostgreSQL: a session advisory lock whose key is the first 16 hex digits of `path_hash` read as a signed 64-bit integer.

On PostgreSQL, two paths whose keys collide only wait for each other. The lock belongs to the session, so the server releases it when a client crashes. Statements that take, check or act under a unit lock run with automatic reconnection off. *Race:* a silent reconnect drops the lock while the client carries on as if it held it.

The collector's session sets an idle limit of twice the settle time (MySQL `wait_timeout`, PostgreSQL `idle_session_timeout`), so a collector host that disappears without closing its connection releases its locks within that time instead of hours later.

### The settle time

The **settle time** is 5 minutes. Every delete call purge sends must end within the settle time of the lock check before it, through the store client's timeouts and retries, with the deadline counted from the check.

*Race:* the server releases the lock of a collector whose session is lost, while that collector may still have a delete call in flight. A claimed label is the sign of such a purge. Whoever takes the lock of a claimed unit waits the settle time, still holding the lock, before touching the unit's files or removing the claim, so the stray delete has landed by then.

### Mark

`mark()` raises `DataJointError` if called while the connection has a transaction open. It lists the hash and schema sections of each collector schema, scans references, and deletes old temporary files. Then, for each orphan unit, it takes the unit lock without waiting (skipping the unit if it is held), inserts the label in one statement committed at once, with `marked_at` read in that statement (`INSERT IGNORE`, `ON CONFLICT DO NOTHING`, so a unit already labeled keeps its `marked_at`), and releases the lock. It deletes no unit. *Race:* a label not yet committed is invisible to a PostgreSQL clear, so without the lock a write that starts after `marked_at` could clear before the label commits, remove nothing, and have its unit purged before it commits.

A label is only a candidate: purge decides from its own scan, and removes the label of every unit that scan finds referenced. To clear wrong labels before any purge acts on them, including a purge that still runs with the configuration that produced them, use [`restore()`](#restore).

### Grace period

**No write takes longer than the grace period**, measured from the start of the transaction that writes the row (for a write outside a transaction, from its first clear or upload) to its commit. This covers staged inserts, large folder uploads, every upload inside a long `make()`, and copies made inside a long transaction.

*Race:* a file uploaded by a transaction that has not committed is unreferenced in every scan until that commit.

### Purge

`purge(dry_run=False)` raises `DataJointError` if called while the connection has a transaction open (*Race:* the claim must commit before any file is deleted), then:

1. Reads the database clock, `now`.
2. Scans references in a snapshot started after step 1, and ends the snapshot. Steps 3 to 5 run with each statement committed at once and seeing the latest committed data. *Race:* a scan started earlier can miss a row committed by a write that the grace period covers; a re-read in step 4.2 from the scan's snapshot misses a write's clear.
3. Deletes the unclaimed label of every referenced unit.
4. For each unreferenced unit whose label has `marked_at ≤ now − grace_seconds`:
   1. Takes the unit lock without waiting, and skips the unit if it is held.
   2. Reads the label again and skips the unit unless it still exists with `marked_at ≤ now − grace_seconds`. *Race:* a write may have cleared the label after the scan.
   3. If the label is already claimed, waits the settle time. Otherwise sets `claimed`, committed. *Race:* a stopped purge can leave a folder partly deleted, and a claimed label is how a later insert learns it.
   4. Deletes the unit's files, a folder's manifest last. Before each delete call it checks the lock with one statement on the locking session, which fails if the session is gone, and stops the run if it fails. *Race:* after a lost session, only one delete call may still be in flight, which the settle time covers. A file already missing counts as deleted.
   5. Deletes the label and releases the lock.

A delete call that the store refuses or that times out releases the lock and leaves the label claimed. *Race:* a timed-out request can still reach the store after a retry succeeds, so the next purge or write must wait the settle time. The failure is counted in `errors`, listed in `delete_errors`, and retried by the next run. Purge leaves empty folders in place.

**Why purge is safe.** Take a row `R` that references unit `U`, and that the scan does not see.

- If `R`'s transaction started before `U`'s label was set, it committed by `marked_at + grace ≤ now`, before the scan started, so the scan sees `R`.
- Otherwise `R`'s transaction started after `marked_at`. Mark sets and commits the label while holding the unit lock, and every clear takes that lock, so a clear made after `R` started comes after the label's commit and sees it. If `R` uploads, reuses or copies `U` through one of the [writes that reuse a unit](#writes-that-reuse-a-unit), that write clears the label under the unit lock first. A clear before purge took the lock leaves purge no label to act on. A clear after it finds `U` deleted, and the write uploads `U` again or raises. If a later mark run labeled `U` again, its new `marked_at` is later than `R`'s start, and the first case applies.
- On MySQL, a copy `R` holds read locks on its source rows until it commits, so the scan sees the source row.

### Writes that reuse a unit

**Hash-addressed values.** `put_hash` writes in these steps:

1. Takes the unit lock, waiting up to three times the settle time, then fails.
2. Reads the path's label.
3. If the label is claimed, waits the settle time.
4. Deletes the label.
5. Releases the lock.
6. Checks whether the file exists, and uploads it if it does not.

*Race:* purge decides from a scan that cannot see this write's row; without the clear, purge would delete the file after the write found it. Without the lock, purge could delete it between the write's clear and its check.

**The clearing connection.** Steps 1 to 5 run on a second database session that the same `dj.Connection` opens on first need, with the same credentials, each statement committed at once. *Race:* the cleared label must be visible to purge before the lock is released, while the insert's own transaction may stay open for hours. A rollback of the insert leaves the unit unlabeled; the next mark run labels it again with a later `marked_at`. Any error on this connection fails the write.

`Table` passes the connection to codecs in `context`, `put_hash` raises without one, and `<hash>` raises when the context names no schema. `<blob@>`, `<attach@>`, `update1` and `insert(replace=True)` reach the same steps. A codec writes hash contents only through `put_hash`, and builds schema-addressed paths only through `build_object_path`. *Race:* a codec that checks for a hash file on its own reuses a labeled file without clearing the label.

**`<object>` values given as metadata with a `path`** (the route staged inserts use). The insert takes the unit lock as above and reads the label. It raises, leaving the label in place, if the label is claimed. Otherwise it deletes the label, releases the lock, and raises if the object does not exist. *Race:* a stopped purge can leave a folder partly deleted, and a finished purge leaves nothing; either way the row would point to missing files. A path under a partition pattern is never labeled, so its clear is skipped.

**`insert(query_expression)`** copies references on the server from rows that exist when it runs. *Race:* a row `S` whose file was labeled while `S` was still being written is copied by a long transaction, `S` is then deleted, and purge runs before the copy commits; no scan sees either row. When the target has store-backed columns:

- On PostgreSQL, the copy returns the copied store-backed values (`RETURNING`), and each unit they reference is then cleared and checked as for an `<object>` metadata insert. The clear can target another schema's `~gc_mark`.
- On MySQL, InnoDB holds shared locks on the source rows until the copy's transaction ends, at `REPEATABLE READ`, the default. A copy raises if the session runs at `READ COMMITTED`, where InnoDB takes no such locks.

Schema-addressed values written by ordinary inserts need no step: each encode draws a new path.

### Restore

`restore()` undoes a mark run that labeled the wrong files, for example one run with a wrong store configuration or a narrowed `reference_schemas`. It clears the wrong labels at once, so that no purge acts on them, including a scheduled purge that still runs with the configuration that produced them. A purge with the corrected configuration also removes the labels of units its scan finds referenced, but files referenced only from outside the scanned schemas need `restore()`. It clears labels: all labels in the collector's schemas, or only those of the schemas or unit paths given. `paths` are unit paths, as `mark(verbose=True)` logs them. `schemas` outside the collector's schemas, and `paths` that are not unit paths in them, raise `DataJointError`. A schema without `~gc_mark` has no labels, and restore does not create the table. It raises `DataJointError` if called while the connection has a transaction open, and runs each statement committed at once. For each label it:

1. Takes the unit lock, waiting up to three times the settle time; if the wait fails, counts the unit in `errors` and moves on.
2. Reads the label again, and skips the unit if it is gone.
3. If the label is claimed and the unit is a hash-addressed file, waits the settle time. If the label is claimed and the unit is a schema-addressed object root, leaves the label in place, counts the unit in `claimed`, releases the lock and moves on: the next purge finishes the deletion.
4. Deletes the label and releases the lock.

A unit counted in `errors` keeps its label, and running restore again retries it. A mark run that overlaps a restore can label a restored unit again.

A claimed label means a purge stopped while deleting the unit, so the unit may be partly or wholly deleted. A hash-addressed file can be restored, because a later write of the same contents uploads it again. A partly deleted folder cannot be put back, and its manifest, deleted last, would make it look present; so restore leaves a claimed object root's label in place and the next purge finishes the deletion. With `verbose=True`, each such path is logged. Labels carry no store, so restore clears a path's label for every store that holds it. Clearing a label only delays collection: a restored unit that is still unreferenced is labeled again by the next mark run, with a new `marked_at`, and purged one grace period after that.

### One database server

Locks and labels hold only on the server that grants them, and a replica can lag. The collector and every writer must reach the same primary server, directly or through a pool that keeps a session on one server connection. The scan treats a connection to a replica as a scan error (`pg_is_in_recovery()`; `@@global.read_only` or `@@innodb_read_only`). A cluster that accepts writes on several servers cannot be detected and is not supported.

### Crashes

No phase needs a resume step.

- A mark run that stops leaves only valid labels.
- A purge that stops leaves at most one claimed label per run. The next purge finishes it after the settle time; a hash write waits the settle time, clears it and uploads the file if it is gone; an `<object>` metadata insert or a copy of it raises; `restore()` leaves it in place ([Restore](#restore)).
- A write or a restore run that stops after clearing a label leaves the unit unlabeled; the next mark run labels it again.

## Configuration

| Key | Default | Meaning |
|---|---|---|
| `gc.grace_seconds` | `604800` (7 days) | Default grace period for `purge()` and `collect()`, and the age at which a temporary file counts as abandoned. Environment variable `DJ_GC_GRACE_SECONDS`. |

## API

`dj.gc.GarbageCollector(*schemas, store=None, config=None, reference_schemas=None)`. `collect()`, `mark()` and `purge()` default to `dry_run=True`, which runs the full scan and reports without changing anything. `restore()` also defaults to `dry_run=True`, which counts the labels it would clear.

| Method | Changes |
|---|---|
| `collect(dry_run=True, verbose=False, *, grace_seconds=None)` | with `dry_run=False`: `mark()` then `purge(grace_seconds)` |
| `mark(dry_run=True, verbose=False)` | labels orphan units, deletes old temporary files |
| `purge(dry_run=True, verbose=False, *, grace_seconds=None)` | unlabels referenced units, deletes expired unreferenced ones |
| `restore(dry_run=True, verbose=False, *, schemas=None, paths=None)` | clears labels: all in the collector's schemas, or those of the given schemas (a subset of the collector's) or unit paths |
| `status()` | none; reads labels only |

`grace_seconds=None` uses `gc.grace_seconds`; `0` is accepted with a warning. The constructor raises if the store's filesystem lacks `walk`, `exists`, `size` or `info`, or single-file deletion.

The report keeps the keys of 2.3 `collect()`; `deleted`, `bytes_freed`, `hash_paths_deleted` and `schema_paths_deleted` count purged files. New keys: `marked`, `marked_bytes`, `temp_files_removed`, `unmarked`, `skipped_locked`, `missing`, `delete_errors`, `pending`, `pending_bytes`, `claimed`, `oldest_mark`, `next_purge_at`. `status()` returns `pending`, `pending_bytes`, `claimed`, `oldest_mark` and `next_purge_at`, plus a per-schema list. `restore()` returns `restored`, `restored_bytes`, `claimed` (claimed object roots left for purge to finish), `errors` and `dry_run`.

`hash_references()`, `schema_references()` and `filepath_references()` keep their signatures and follow the reference rules above. `delete_schema_path()` is deprecated, since it deletes without labeling.

!!! note "Upgrading"
    A scheduled `collect(dry_run=False)` keeps working, but frees space one grace period later than before. Upgrade every client that writes to the store's schemas before the first purge, and upgrade or stop any collection job still running on 2.3. Versioned buckets, soft-delete retention and object locks can delay or refuse freeing space.

## Storage requirements

Collection lists, inspects and deletes files; it never moves, copies or rewrites them and needs no conditional request. It uses `walk`, `size` or `info`, `exists`, and single-file deletion; `modified` is optional and enables the removal of temporary files. Store clients must end a delete call within the settle time of the lock check before it.

## Orphaned jobs tables

`dj.gc.collect_jobs_tables(*schemas, dry_run=True)` drops jobs tables (`~~name`) whose Compute (Computed) or Ingest (Imported) table no longer exists ([datajoint-python#1644](https://github.com/datajoint/datajoint-python/issues/1644)). It needs no labels, because a jobs table holds only scheduling state that `populate()` rebuilds. It returns `{"orphaned", "dropped", "errors", "dry_run"}`.

## Required tests

- A reference model of orphans and units, checked on every backend, including a row copied into another schema whose file survives collection of the source schema.
- Store matching by location: two names for one location, a renamed store, an unconfigured name, an empty name.
- A hash write against purge on MySQL and PostgreSQL at every interleaving: clear before purge takes the lock, while purge holds it, after it releases it, and (on MySQL) after the scan but before purge takes the lock. The committed row's file exists in each case.
- A write against mark on PostgreSQL: the write clears while mark is labeling the unit, then starts its transaction; purge never deletes the unit before the write commits.
- A purge stopped after claiming, and a purge whose session is killed during a delete call: a hash write waits the settle time and its file exists afterwards, also when a second hash write of the same contents follows and the first is killed during its wait; an `<object>` metadata insert raises.
- A delete call that times out: the label stays claimed and the next hash write waits the settle time.
- A label shared by two stores and claimed by one: a purge of the other store leaves it claimed.
- A clear on the clearing connection, then the insert rolls back: the next mark run labels the file again, and it is never purged while referenced.
- A copy inside a long transaction, its source row deleted, and a purge before the copy commits, on MySQL and PostgreSQL: the file survives, or the copy raises. On PostgreSQL, a copy from an outer join succeeds.
- `restore()` against purge: a restore that waits for the lock while purge deletes a unit finds the label gone and skips it; a restore of a claimed hash label waits the settle time before clearing it, and a restore of a claimed object-root label leaves it, counts it in `claimed`, and the next purge deletes the object; the next purge deletes no restored unit, and the next mark run labels an unreferenced one again with a later `marked_at`.
- `restore()` with `dry_run=True` changes nothing; with `schemas` or `paths` it clears only those labels; a schema or path outside the collector's schemas raises; a schema without `~gc_mark` reports no labels and gets no table.
- A scan through a replica is a scan error; a phase inside an open transaction raises; young temporary files survive.

## See Also

- [Clean Up Object Storage](../../how-to/garbage-collection.md)
- [Object Store Configuration](object-store-configuration.md)
- [Storage Adapter API](storage-adapter-api.md)
- [Codec API](codec-api.md)
- [Data Integrity](../../explanation/data-integrity.md)
