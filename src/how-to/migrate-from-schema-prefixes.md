# Move a Project Off Schema-Name Prefixes

Some pipelines share one database server among several projects by starting every schema name
with the project's name, such as `myproject_subject` and `myproject_ephys`. This guide moves
such a project to a place of its own, with plain schema names such as `subject` and `ephys`:

- on **PostgreSQL**, a database of its own on the server, selected with `database.name`;
- on **MySQL**, a server of its own.

!!! version-deprecated "Deprecated in 2.4"
    Separating projects by schema-name prefixes is no longer recommended. Schema names written
    with a prefix still work in 2.4, but from 2.5 the documentation no longer covers them. The
    `database.database_prefix` setting, already deprecated and not applied to schema names, will be
    removed in 2.5.

## Why Move

A prefix is part of every schema name, so the project's name ends up in the code, in every
foreign key between the project's schemas, and in the lineage records that DataJoint keeps for
each schema. Renaming, splitting or moving the project then means renaming its schemas. A
database or server per project keeps the project's name out of the schema names: the code
names `subject`, and the configuration says which project it belongs to.

## Before You Start

- **Choose the destination.** On PostgreSQL, create a database for the project on the server. On
  MySQL, set up a server for the project: MySQL has no level between the server and the schema
  that could hold one project's schemas.
- **Keep linked projects together.** A foreign key cannot reach into another PostgreSQL
  database or another server. If tables of one project reference tables of another, move them as
  one project.
- **Give each project its own object store.** Each project has one pipeline code repository, one
  database, and one object store. With plain schema names, two projects that both have a
  `subject` schema write under the same `_hash/subject/` and `_schema/subject/` folders, and
  garbage collection for one project removes the files there that its own rows do not refer to,
  including the other project's files. If projects on the shared server wrote to one store
  `location`, give each project its own `location` (or bucket) in its store settings; step 1
  covers moving the files.
  See [Configure Object Storage](configure-storage.md).
- **On PostgreSQL, upgrade to DataJoint 2.4 first.** Step 3 runs `schema.rebuild_lineage()`,
  which works on PostgreSQL from 2.4.
- **Stop the pipeline.** Before you copy the schemas, stop every `populate()` worker and every
  notebook or script that inserts data, and keep them stopped until the checks in step 4 pass. A
  worker left on the old configuration keeps writing to the old schemas without an error, and
  those rows never reach the new database.
- **Back up** the project's schemas and stores; see [Backup and Restore](backup-restore.md).

## Step 1: Move the Schemas

Copy each schema of the project to the new database or server with the database's own backup
and restore tools, giving each schema its name without the prefix. Copy every table in the
schema, including DataJoint's hidden tables, whose names start with `~`.

### PostgreSQL

Dump all of the project's schemas together, with one `-n` for each schema, and restore the dump
into the project's new, empty database:

```bash
pg_dump -h db.example.com -U user -Fc \
    -n myproject_subject -n myproject_session -n myproject_ephys \
    -f myproject.dump shared_db

pg_restore -h db.example.com -U user --no-owner --exit-on-error -d myproject myproject.dump
```

With `--no-owner`, the restored tables belong to the account that runs the restore. Without it,
the restore can stop partway if other accounts created some of the tables.

Then connect to the new database, for example with `psql -h db.example.com -U user -d myproject`,
and rename each schema:

```sql
ALTER SCHEMA "myproject_subject" RENAME TO "subject";
ALTER SCHEMA "myproject_session" RENAME TO "session";
ALTER SCHEMA "myproject_ephys" RENAME TO "ephys";
```

Foreign keys, `enum` types and jobs tables follow the rename, so the dump needs no editing. The
lineage records do not: they are text that still names the old schemas until
[step 3](#step-3-rebuild-lineage).

### MySQL

Foreign keys between schemas name the parent schema in the dump, as in
`REFERENCES myproject_subject.subject`. These references must use the new names too, so that
`ephys` refers to `subject`, not to `myproject_subject`.

### Stored Files

Each row records the path of its file relative to the store's `location`, and a read joins that
path to the store's current bucket and `location`. If the project keeps its store `location`,
the files stay where they are and read as before. If the project moves to a new `location` or
bucket, copy its files there first, keeping the same paths under the new `location`, and only
then change the store settings. Otherwise the moved schemas cannot read the files written before
the move. When several projects shared one `location`, one of them can keep it while the others
copy their files to new ones.

The files to copy are in the folders named after the project's old schemas. For the schema
`myproject_subject`, with the default store settings, they are:

- `_hash/myproject_subject/`, for `<blob@>` and `<attach@>`;
- `_schema/myproject_subject/`, for `<object@>` and `<npy@>`;
- `myproject_subject/` at the top of the store, for objects written by DataJoint 2.3.0 and
  earlier.

If the store sets a `partition_pattern`, the last two folders are inside the partition folders:
`_schema/subject_id=1/myproject_subject/`, or `subject_id=1/myproject_subject/` for DataJoint
2.3.0 and earlier.

Keep the old folder names, because the rows record them. Also copy the files that the project's
`<filepath@>` attributes refer to; the project chose where those are. Folders named after other
projects' schemas stay behind.

Garbage collection of a moved schema looks only under the new schema name, so it does not
reclaim files written under the old name.

## Step 2: Update the Code

Remove the prefix from every schema name in the code, and point the configuration at the
project's database or server.

Before:

```python
import datajoint as dj

subject_schema = dj.Schema('myproject_subject')
session_schema = dj.Schema('myproject_session')
ephys_schema = dj.Schema('myproject_ephys')
```

After:

```python
import datajoint as dj

subject_schema = dj.Schema('subject')
session_schema = dj.Schema('session')
ephys_schema = dj.Schema('ephys')
```

On PostgreSQL, name the project's database in `datajoint.json`:

```json
{
  "database": {
    "backend": "postgresql",
    "host": "db.example.com",
    "name": "myproject"
  }
}
```

On MySQL, set `database.host` to the project's server.

Also update other places that name schemas, such as `dj.virtual_schema('myproject_ephys')`
calls, notebooks and scripts, and remove any `database.database_prefix` or
`DJ_DATABASE_PREFIX` setting.

## Step 3: Rebuild Lineage

For each primary-key attribute and each attribute brought in by a foreign key, DataJoint records the table where the attribute was first defined, such as
`myproject_subject.subject.subject_id`. Joins and restrictions use these records to decide
which attributes to match. The records include the schema name, so after the move they still
name the old schemas.

Run `schema.rebuild_lineage()` on every schema of the project. Start with the upstream schemas,
the ones that other schemas refer to, because a schema's lineage is built from the lineage of the
schemas it refers to:

```python
import datajoint as dj

subject_schema = dj.Schema('subject')
session_schema = dj.Schema('session')
ephys_schema = dj.Schema('ephys')

# Upstream schemas first: session refers to subject, ephys refers to session
for schema in (subject_schema, session_schema, ephys_schema):
    schema.rebuild_lineage()
```

Then restart the Python kernel, or start a new Python process, so that the pipeline reads the new
records when it is imported again.

!!! note "PostgreSQL needs DataJoint 2.4"
    On PostgreSQL, `rebuild_lineage()` works from DataJoint 2.4. On earlier releases it fails and
    can leave the schema without lineage records, so upgrade before you run it.

See [Semantic Matching](../explanation/semantic-matching.md) for what lineage is and how
joins use it.

## Step 4: Check the Pipeline

Import the pipeline in the new Python process and check three things.

**Queries.** Run the joins and restrictions that the pipeline relies on. A join that fails with
an error about an attribute's lineage or foreign keys points to a schema whose lineage was not
rebuilt, or was rebuilt before its upstream schemas; rebuild it again and restart. For example:

```python
len(Session * Recording)
len(Session & Recording)
```

**Populate.** Run `populate()` on the computed tables. It should compute only what was missing
before the move:

```python
Recording.populate()
```

**Cascade preview.** Preview a delete without running it. The preview should list tables in
all of the project's schemas, under the new names:

```python
(Subject & {'subject_id': 1}).cascade().counts()
# {'"subject"."subject"': 1, '"session"."session"': 1, '"ephys"."__recording"': 1}
```

This is the output on PostgreSQL. On MySQL, the table names are quoted with backticks instead of
double quotes.

See [Inspecting Cascade Before Deleting](delete-data.md#inspecting-cascade-before-deleting).

When the checks pass, restart the pipeline's workers with the new configuration. Remove the old
schemas from the shared server once you no longer need them as a fallback. Until then, if the
old and the moved schemas use the same store `location`, they refer to the same files: do not
delete rows from the old schemas or run garbage collection on them, because that would remove
files the moved project still reads.

## See Also

- [Configure Database Connection](configure-database.md#separate-projects) — `database.name`
- [Deploy to Production](deploy-production.md#give-each-project-its-own-database) — Project
  separation in production
- [Configuration Reference](../reference/configuration.md#database-settings) — All database
  settings
