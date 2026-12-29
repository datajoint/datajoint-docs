# Clean Up Object Storage

Reclaim object-store space taken by files that no table row references any more.

Deleting rows never deletes their files. `delete()`, `delete_quick()` and `drop()`
leave the old files in the store, because a file may still be in use: identical
contents stored by several rows share one hash-addressed file, and a write running at the
same time may be about to reference it. Garbage collection finds
the files that nothing references and removes them safely.

The rules this guide relies on are stated in the
[Garbage Collection Specification](../reference/specs/garbage-collection.md).

!!! version-added "New in 2.4"
    Collection runs in two phases. **Mark** labels each unreferenced file as deleted,
    in place, and deletes nothing. **Purge** deletes a labeled file only once its label
    is older than the grace period (7 days by default) and a second scan confirms that
    nothing references it. A file stays readable while it is labeled, and an insert
    that brings the same contents removes the label. Through 2.3, `collect(dry_run=False)`
    deleted unreferenced files in the same pass that found them, which could delete a
    file that a concurrent insert was about to reference.

## Before You Start

Collection is safe under these conditions. Check them before the first purge.

- **Every client runs DataJoint 2.4 or later.** This covers every process that writes
  to the collected schemas (including `populate()` workers) and every process that
  collects the store. Upgrade or stop any collection job still running on 2.3: a 2.3
  `collect(dry_run=False)` still deletes in a single pass.
- **One primary database server.** The collector and every writer must reach the same
  primary server, directly or through a connection pool that keeps each session on one
  server connection. A connection to a read replica is reported as a scan error. A
  cluster that accepts writes on several servers is not supported.
- **No write outlasts the grace period.** Measure a write from the start of its
  transaction to its commit. A long `make()` call, a staged insert, or a large folder
  upload all count. Set the grace period above the longest one (see
  [Set the Grace Period](#set-the-grace-period)).
- **The collector stays responsive.** A collector process must not stall for longer
  than the settle time (5 minutes) while it deletes. Run it on a host that is not
  suspended or heavily overloaded. Each delete call must end within that time: for
  `s3`, `gcs` and `azure` stores the collector sets the client's timeouts and retries to
  fit; for stores served by a plugin, set the store client's own timeouts; for a local store
  on a network mount, mount it so that a delete fails rather than hangs. The settle time is fixed and has no
  setting.
- **The collector reads every reference.** The scan must reach every schema whose rows
  reference files in the store. A store referenced from another database server must
  not be collected.

See [Guarantee](../reference/specs/garbage-collection.md#guarantee) for the exact
statement.

!!! note "Versioned buckets"
    Object versioning, soft-delete retention and object locks on a bucket can delay
    freeing space or refuse deletion. Collection deletes the current version of each
    file; the bucket's own rules decide when the space is released.

## Preview With a Dry Run

A collector works on one store and the schemas you pass:

```python
import datajoint as dj

collector = dj.gc.GarbageCollector(schema_raw, schema_processed)  # default store
archive = dj.gc.GarbageCollector(schema_raw, store="archive")    # a named store
```

`collect()`, `mark()` and `purge()` all default to `dry_run=True`: they run the full scan
and report, and change nothing. `collect(dry_run=True)` also works inside a transaction;
`mark()`, `purge()` and `restore()` raise there, even in a dry run.

```python
stats = collector.collect()  # dry_run=True

orphaned = stats["hash_paths_orphaned"] + stats["schema_paths_orphaned"]
orphaned_bytes = stats["hash_paths_orphaned_bytes"] + stats["schema_paths_orphaned_bytes"]
print(f"{orphaned} unreferenced items, {orphaned_bytes / 1e6:.1f} MB")
print(f"{stats['pending']} items already labeled, {stats['pending_bytes'] / 1e6:.1f} MB")

if stats["scan_errors"]:
    print("Scan errors; mark and purge would refuse to run:", stats["scan_errors"])
```

In a dry run, `marked` counts the unreferenced items that have no label yet, and
`unmarked` the labels of items that are referenced again. `deleted` and `bytes_freed`
stay 0: a dry run does not count what purge would delete. `pending` and
`next_purge_at` show what is labeled and when the oldest unclaimed label reaches the
grace period. The `*_paths_referenced` counts cover only references to files of the
collector's schemas.

Pass `verbose=True` to log each item as it is processed.

## Collect

`collect(dry_run=False)` runs `mark()` and then `purge()`:

```python
stats = collector.collect(dry_run=False)
print(f"Labeled {stats['marked']} items ({stats['marked_bytes'] / 1e6:.1f} MB)")
print(f"Deleted {stats['deleted']} items, freed {stats['bytes_freed'] / 1e6:.1f} MB")
```

A file labeled by this run is not deleted by it (unless `grace_seconds=0`). It is deleted by the first run that
comes after the label is older than the grace period, if nothing references it then.
The first runs after upgrading therefore free no space; space starts to free one grace
period later.

You can also run the phases on their own, for example to inspect the labels before any
deletion:

```python
collector.mark(dry_run=False)   # label unreferenced items; deletes nothing
collector.status()              # see what is labeled
collector.purge(dry_run=False)  # delete labeled items older than the grace period
```

What each phase does:

| Phase | Changes |
|---|---|
| `mark()` | Labels unreferenced items. Deletes leftover temporary files from interrupted local writes once they are older than `gc.grace_seconds`. |
| `purge()` | Removes the label of every item that is referenced again. Deletes unreferenced items whose label is older than the grace period. |
| `restore()` | Removes labels, to undo a mark run (see [Undo a Mark Run](#undo-a-mark-run)). |

An item is a hash-addressed file, or a whole schema-addressed object: a single file or
a folder object such as a Zarr array, with its `.manifest.json`. A folder object is
labeled and deleted as one unit.

Purge leaves empty folders in place.

## Check Status

`status()` reads the labels and changes nothing. It does not scan references, so it is
quick:

```python
s = collector.status()
print(f"{s['pending']} labeled items, {s['pending_bytes'] / 1e6:.1f} MB")
print(f"Oldest label: {s['oldest_mark']}; next deletion possible at {s['next_purge_at']}")  # epoch seconds
print(f"Interrupted deletions: {s['claimed']}")
```

Times are seconds since the Unix epoch, read from the database clock, and `None` when
nothing is labeled. `status()` also returns, under `schemas`, a list with the same
figures per schema (except `next_purge_at`).

## Set the Grace Period

The grace period is how long a label must exist before purge may delete the item. The
default is 7 days, set in the configuration:

```python
dj.config["gc.grace_seconds"] = 14 * 24 * 3600  # 14 days
```

or with the environment variable `DJ_GC_GRACE_SECONDS`. A single run can override it:

```python
collector.collect(dry_run=False, grace_seconds=3 * 24 * 3600)
collector.purge(dry_run=False, grace_seconds=3 * 24 * 3600)
```

Choose a period longer than the longest write in your pipeline, with room to notice a
wrong configuration before anything is deleted. A long period costs only storage:
labeled items stay readable. `grace_seconds=0` is accepted with a warning; use it only
in tests, where no other client writes.

## Keep a Labeled Item

An item in use that gets labeled needs no action. Purge checks references again before
it deletes anything, and it removes the label of every item that a row references by
then. To keep an item that no row references yet, insert a row that references it
before the grace period ends:

- **Hash-addressed values** (`<blob@>`, `<attach@>`, `<hash@>`): inserting the same
  contents again reuses the file and removes its label.
- **Schema-addressed objects** (`<object@>`): insert the object as metadata with its
  `path`, the route staged inserts use. The insert removes the label, and raises if the
  object was already deleted or its deletion had started.
- **`<npy@>` arrays** cannot be referenced again: inserting the array again writes a
  new file. If you need the labeled file, copy it out of the store before the grace
  period ends.

Anything you want to keep outside DataJoint, copy out of the store before the grace
period ends.

!!! version-changed "Changed in 2.4"
    `delete_schema_path()` is deprecated, because it deletes a file without labeling it
    first. Remove files through `collect()` or `purge()` instead of deleting them
    directly from the store.

## Undo a Mark Run

If a mark run labeled the wrong files, for example because the collector's store
configuration was wrong or `reference_schemas` left out a schema, `restore()` clears
those labels at once, so that no purge acts on them before you fix the cause. A purge
with the corrected configuration would also remove the labels of items its scan now
finds referenced, but a scheduled purge that still runs with the wrong configuration
would delete them once the grace period ends.

1. Pause any scheduled `collect()`, `mark()` or `purge()` job, and fix its
   configuration. A mark run that overlaps the restore can label the items again.
2. Clear the labels before the grace period ends:

    ```python
    report = collector.restore()  # dry_run=True: counts the labels it would clear
    print(report["restored"], report["restored_bytes"])

    collector.restore(dry_run=False)                          # every label in the collector's schemas
    collector.restore(dry_run=False, schemas=[schema_raw])    # only one schema's labels
    collector.restore(dry_run=False, paths=[path1, path2])    # only these items, as mark(verbose=True) logs them
    ```

3. Call `status()` to confirm that the labels are gone, then resume the job.

`restore()` returns `restored`, `restored_bytes`, `claimed`, `errors` and `dry_run`. It
waits for any purge that is deleting the same item. An item counted in `errors` keeps
its label; run `restore()` again to retry it. An item counted in `claimed` is a
schema-addressed object whose deletion had already started; restore leaves its label,
and the next purge deletes any of its files left (pass `verbose=True` to log those
items). Once none are left, the label stays: an insert that references that object
raises, since its files are gone. A
hash-addressed file whose deletion had started is restored, and the next insert of the
same contents uploads it again.
Clearing a label only delays collection: an item that is still unreferenced is labeled
again by the next mark run and deleted one grace period later.

## Schedule Collection

Run collection as a scheduled job, more often than the grace period, so that labels
reach their age and get purged regularly. Once a day suits the 7-day default:

```python
# Daily job
import logging
import datajoint as dj
from myproject import schema1, schema2, schema3

stats = dj.gc.GarbageCollector(schema1, schema2, schema3).collect(dry_run=False)

if stats["errors"]:
    logging.warning(
        "GC: %d delete errors, retried next run: %s",
        stats["errors"], stats["delete_errors"],
    )
logging.info(
    "GC: labeled %d, deleted %d, freed %.1f MB, %d still pending",
    stats["marked"], stats["deleted"], stats["bytes_freed"] / 1e6, stats["pending"],
)
```

A scheduled job written for 2.3 that calls `collect(dry_run=False)` keeps working once
it runs on 2.4, and becomes safe without code changes. It frees space one grace period later than
before.

Collectors need no coordination with each other or with writers. Two collectors on the
same store, or a collector and a running pipeline, never act on the same item at the
same time: a collector skips an item another process is using, and a write waits for an
item a collector is deleting. A
run that stops partway, for any reason, needs no recovery step: the next run deletes
any files it left. An object whose deletion stopped after its last file keeps its
label (see [Handle Delete Errors](#handle-delete-errors)).

<a id="scan-before-collecting"></a>

## Handle Scan Errors

When the scan cannot read everything it needs, it records the problem in
`scan_errors`, and `mark(dry_run=False)` and `purge(dry_run=False)` raise `DataJointError` and change nothing. A
purge from an incomplete scan could delete items that the unread rows reference. Run a
dry run to see the list, fix the cause, and run again.

| Cause | Fix |
|---|---|
| A row names a store that is not in the configuration | Add that store to the collector's configuration, with the same location the writers use |
| A stored value cannot be parsed by its codec | Install the codec plugin the table uses; fix or delete the row |
| The connection reaches a read replica | Connect the collector to the primary server |
| On MySQL, the collector cannot read the whole server (`the reference scan cannot read every schema on the server`) | Run the collector on a connection that can read the whole server. Access to each schema one by one is not enough, and `reference_schemas` does not avoid this error |
| The store cannot be listed | Check the store's credentials and network access |

**Which schemas are read.** The scan reads references from every DataJoint schema on
the server, not only the collected ones. Rows can point to files of another
schema, for example after `insert()` copies rows between schemas. You can narrow the
scan with `reference_schemas`:

```python
collector = dj.gc.GarbageCollector(
    schema_raw,
    reference_schemas=[schema_raw, schema_processed],
)
```

This emits a warning. Use it only when you know that no other schema references the
store's files: an item referenced only from an unread schema is deleted.

!!! version-changed "Changed in 2.4"
    Through 2.3, collection read references only from the schemas passed to the
    collector, so a file referenced only from another schema could be listed as
    unreferenced. In 2.4 the scan reads every DataJoint schema on the server.

**Stores are matched by location.** A reference counts when its store name resolves, in
the collector's configuration, to the same location as the collected store (protocol,
endpoint host, bucket and location; for a local store, the resolved path). Two store names for one location count together. Make
sure the collector's configuration resolves every store name the writers use. Name
the other stores that hold files of the collected schemas under the same prefixes too:
purge leaves the label of an item that another configured store holds, so that store's
collection keeps its schedule.

## Handle Delete Errors

A deletion that the store refuses is counted in `errors` and listed in
`delete_errors`. The item keeps its label, and the next run retries it. Whether the
label is also marked as an interrupted deletion (`claimed` in `status()`) depends on how
many files the item has:

- **One file**, such as a hash-addressed file: when the store refuses with Python's
  `PermissionError`, as `file` and `s3` stores do, the label is not marked. The next run
  and any write of the same contents go ahead without waiting. `gcs` and `azure` stores
  report a refusal as another error, which marks the label.
- **Several files**, such as a folder object: some files may already be gone, so the
  label is marked. The next run waits the settle time before it retries, and an insert
  that references the object raises.

Any other failed delete call, such as one cut off by a network error, also marks the
label, whatever the number of files. A write that brings the same contents then waits the
settle time and uploads the file again if it is gone.

A delete call that is still running after the settle time is reported as an error and
its label is marked too, but only once it ends: until then purge keeps the item locked,
so the delete cannot land after a write has found the file. A delete call that never
returns stalls the run, and writes of that item wait 15 minutes (three times the settle
time) for it and then fail. If the collector loses its database connection while it
deletes, purge raises and the run stops; the next run deletes any of the item's files
left.

An expired label of an item that has no file left in the store, such as one left by a
purge that stopped after its last delete, is counted in `missing`. Unless another store
in the collector's configuration holds the item, purge removes an unclaimed label, and
the label of a hash-addressed file whose deletion had started (after the settle time).
The label of a schema-addressed object whose deletion had started stays, because a
store this collector does not know may still hold part of the object: an insert that
references the object keeps raising. Each such label is counted in `claimed` and in
`missing` on every run, and purge logs a warning for it; it is left out of
`oldest_mark` and `next_purge_at`. Once no store holds the object, the row can be
deleted from the schema's `~gc_mark` table.

If the errors persist, check the store's settings and credentials:

```python
spec = dj.config.get_store_spec("mystore")
```

## Clean Up Orphaned Jobs Tables

Dropping a Compute (`dj.Computed`) or Ingest (`dj.Imported`) table with DataJoint before 2.4 could
leave its jobs table (`~~name`) behind. A separate helper drops those:

```python
report = dj.gc.collect_jobs_tables(schema1, schema2)  # dry_run=True
print(report["orphaned"])

report = dj.gc.collect_jobs_tables(schema1, schema2, dry_run=False)
print(report["dropped"], report["errors"])
```

A jobs table holds only scheduling state, which `populate()` rebuilds, so this helper
needs no grace period. See
[Orphaned jobs tables](../reference/specs/garbage-collection.md#orphaned-jobs-tables).

## What Is Not Collected

- **`<filepath@>` files.** These are user-managed and never collected (except as
  described under [Root-Level Layout](#root-level-layout)).
- **Files under a former `hash_prefix` or `schema_prefix`.** After you change a prefix,
  files under the old one are not listed.
- **Objects under a `partition_pattern`.** Partitioned paths are not collected in 2.4.
- **Schema-addressed objects of a schema whose name contains `=`.** Such a name cannot be
  told apart from a partition folder; the schema is reported in `skipped_schemas`. Its
  hash-addressed files are collected. From 2.4, DataJoint refuses to create a schema whose
  name contains `=` or `/`; existing ones still load.
- **Schema-addressed objects written by 2.3.0 and earlier at root-level `{schema}/`
  paths**, unless the store's `schema_prefix` is `""` (see
  [Root-Level Layout](#root-level-layout)).
- **DuckDB.** On DuckDB, `mark()`, `purge()` and `restore()` raise `DataJointError` in 2.4,
  even in a dry run. `status()` reads labels only.

## How Storage Addressing Works

Every managed path embeds its schema name, so a collector lists, labels and deletes
only the files of the schemas you pass. Its labels live in each schema's hidden
`~gc_mark` table.

### Hash-Addressed (`<blob@>`, `<attach@>`, `<hash@>`)

```
{hash_prefix}/                     # store setting, default: _hash/
  {schema}/
    ab/
      cd/
        abcdefghij...  # Base32-encoded hash of the contents
```

- A file's name is the hash of its contents, so rows of one schema that store identical
  bytes share one file, and a later insert of the same contents reuses it.
- The file is deleted only when no row references it.

### Schema-Addressed (`<object@>`, `<npy@>`)

```
{schema_prefix}/                   # store setting, default: _schema/
  {schema}/
    {table}/
      {primary_key_values}/
        {attribute}_{token}.npy         # single-file object
        {attribute}_{token}.zarr/       # folder object (many files)
        {attribute}_{token}.zarr.manifest.json
```

- Every write draws a new random token, so an update leaves the earlier version
  unreferenced; collection reclaims it.
- A stored file is in use if it is a referenced path, lies under a referenced folder
  object, or is its `.manifest.json`. A folder object in use is never partly collected.

### Root-Level Layout

With `schema_prefix: ""`, objects sit directly under `{schema}/`, next to files migrated
from pre-2.0 DataJoint and possibly `<filepath@>` files. In this layout only:

- A file that a hash reference (such as a migrated `<blob@>` or `<attach@>` value) or a
  `<filepath@>` reference points to counts as referenced.
- A file named as pre-2.0 DataJoint named blobs and attachments (32 hex digits, optionally followed by `.` and a name) is never
  collected.
- A file directly under `{schema}/`, with no subfolder, is never collected.
- The section of a schema that still has pre-2.0 `~external_*` tables is skipped, and
  the report names it under `skipped_schemas`.

See [Migrate to 2.0](migrate-to-v20.md).

## Troubleshooting

### "At least one schema must be provided"

```python
# Wrong: no schemas
dj.gc.GarbageCollector()

# Right: schemas go in the constructor
dj.gc.GarbageCollector(my_schema).collect()
```

### Storage not decreasing

- Labels have not reached the grace period yet. Check `status()["next_purge_at"]`.
- `mark()` or `purge()` raised because of scan errors. See
  [Handle Scan Errors](#handle-scan-errors).
- The files are of a kind that is not collected. See
  [What Is Not Collected](#what-is-not-collected).
- The bucket keeps old versions or applies retention rules.

### Mark, purge or restore raises inside a transaction

`mark()`, `purge()` and `restore()` raise `DataJointError` when the connection has a transaction open,
even in a dry run. Run them outside `with connection.transaction:` blocks and outside
`make()`. `collect(dry_run=True)` works inside a transaction.

## See Also

- [Garbage Collection Specification](../reference/specs/garbage-collection.md) — the rules
- [Manage Large Data](manage-large-data.md) — Storage patterns and streaming
- [Configure Object Storage](configure-storage.md) — Storage setup
- [Delete Data](delete-data.md) — Row deletion with cascades
