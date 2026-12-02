# What's New in DataJoint Library 2.3

DataJoint 2.3 adds a first-class **upstream read surface** — `Diagram.trace` and `self.upstream` — which make "a computed row derives only from its declared upstream inputs" easy to follow inside `make()` and easy to query afterward. It also ships the **SparkAdapter Codec Protocol** for typed rendering to Spark-native types, **`dj.deploy.set_replica_identity`** for PostgreSQL change-data-capture, and a **cascade fix** for Part-of-Part and renamed-foreign-key chains.

Later releases on the line added **redesigned diagram rendering** on the DataJoint brand palette, with a light/dark [`display.diagram_theme`](../reference/configuration.md#display-settings) setting, **S3 stores that resolve an ambient AWS identity** instead of requiring static keys, and **extrinsic provenance at the pipeline's entry points** — a hidden `_prov` attribute the framework records on every row arriving from outside. 2.3.5 fixes **cascade deletes that removed rows outside the delete**, and a restricted distributed `populate` that removed other workers' jobs. 2.3.6 is a **security release**.

> **Upgrading from 2.0, 2.1, or 2.2?** No API breaks — every feature on the 2.3 line is additive.
> Two fixes in 2.3.3 do, however, reject input that previously passed silently: a misspelled native
> type is now caught at declaration, and inserting a NumPy array into a **native** `blob` attribute
> now raises. Both cases were already broken — the first produced invalid DDL at the server, the
> second stored the array's text representation — so anything affected was losing data rather than
> working. See [Changes in 2.3.3](#changes-in-233). The security fixes in 2.3.6 also refuse some
> input and settings that earlier releases accepted. See [Changes in 2.3.6](#changes-in-236).

## Changes in 2.3.6

2.3.6 is a security release on the 2.3 line: it fixes five security issues, described in the [security advisories](https://github.com/datajoint/datajoint-python/security/advisories), and every earlier release has at least one of them. If you are upgrading from **2.3.5**:

- **`<filepath@>` paths must stay inside their store.** A path with a `..` part, or an absolute path outside a `file` store's `location`, now raises `DataJointError` on insert.
    - Rows already stored this way, such as some migrated from 0.14, can still be fetched. Reading or downloading the fetched value raises `DataJointError`.
    - An absolute path inside the store's `location` is now saved relative to the store. The fetched `.path` is that relative path, not the string you inserted.
    - The check compares paths as written. It does not resolve symbolic links.
    - A path in a reserved section is now recognized in any letter case and after a leading `./`. For example, `_HASH/x` and `./_hash/x` raise `ValueError`.
    - To accept paths outside the store, set `dj.config.allow_filepath_outside_store = True` or the environment variable `DJ_ALLOW_FILEPATH_OUTSIDE_STORE=true`. This turns the check off for every `<filepath@>` value, so use it only with data you trust.

    See [Paths outside the store](../how-to/configure-storage.md#paths-outside-the-store).

- **Attachments and objects are saved only inside the download folder.**
    - A stored attachment name that is empty, `.` or `..`, or that contains `/`, `\` or a NUL character (character code 0), raises `DataJointError` on fetch, and nothing is written.
    - On Windows, a name containing `:` is also refused. For example, an attachment named `12:00.txt` that was inserted from Linux or macOS cannot be fetched on Windows. Fetch such attachments on Linux or macOS.
    - If the download folder already holds a different file, a folder or a symbolic link with the attachment's name, the attachment is saved under the next free name (`name_1.ext`, `name_2.ext`, ...). DataJoint never writes through a symbolic link.
    - An `<object@>` path with a `..` part is refused.
    - Downloading an `<object@>` folder checks every file in it before anything is written. Downloaded files keep the same layout as before.

    See [Use Object Storage](../how-to/use-object-storage.md#attachments).

- **`use_tls` settings now take effect as documented.** TLS is the encryption of the connection to the database server.
    - `use_tls=True` or a `use_tls` dict now requires TLS. If the server does not offer TLS, the connection fails before the user name and password are sent. On MySQL, 2.3.5 could connect without encryption.
    - The default, `use_tls=None`, uses TLS whenever the server offers it. It connects without TLS only when the server does not offer TLS or, on PostgreSQL, does not accept TLS connections from this client. A failed TLS setup or a failed login is no longer retried without TLS. If TLS cannot be set up with an older server, set `use_tls=False`.
    - `use_tls=False` now turns TLS off. Before, the setting did not reach the database driver, so the connection could use TLS anyway. A server that accepts only encrypted connections now refuses the connection. Remove `use_tls=False`, or set `use_tls=True`.
    - On PostgreSQL, the `ca`, `cert`, `key` and `password` keys of a `use_tls` dict are now used. With `ca`, the server's certificate and host name are verified.
    - `dj.Instance` and `dj.Connection` now read `database.use_tls` (or `DJ_USE_TLS`) when `use_tls` is not given, as `dj.conn()` already did.
    - `dj.conn(use_tls=True)` or `dj.conn(use_tls={...})` now reconnects an existing connection with that setting, unless the connection already meets it. Before, the argument was ignored.

    See [TLS configuration](../how-to/configure-database.md#tls-configuration).

- **Restriction values are checked and always quoted.**
    - A value in a dict, record-array or DataFrame restriction must be a string, number, boolean, `None`, date, `datetime`, `datetime.time`, `Decimal`, list, a UUID (for a `uuid` attribute), or a dict (for a JSON path). Other values now raise `DataJointError`. Before, they were written into the query unquoted, and most of them did not give a correct query.
    - Values to convert first include bytes, `numpy.datetime64` (convert to `datetime.datetime`), 0-d NumPy arrays (use `.item()`), `datetime.timedelta` (PyMySQL returns it for MySQL `time` columns), tuples, NaN and infinity. If pandas converted a DataFrame's date columns to `datetime64`, use `df.astype(object)`.
    - The return type in a JSON attribute key (`attr.path:type`) must be a standard type, such as an integer, floating-point, decimal, character, date or JSON type. Other types raise `DataJointError`. You can write such a condition as an SQL string restriction instead.
    - A key that starts with an attribute name but is not a valid JSON path, such as `params.bad path`, raises `DataJointError`. Keys that name no attribute are still ignored.
    - List values, and dict values given for a JSON path, are written as quoted text and compared by their exact text. Before, a list of strings produced invalid SQL. On MySQL, a dict for a JSON path whose strings contain a double quote or a backslash can now match rows it did not match before.
    - Values stay inside their quotes whatever the server's string settings, such as MySQL's `NO_BACKSLASH_ESCAPES`. This change by itself does not change which rows match under default settings.

    See [Query Operators](../reference/operators.md).

- **Foreign-key references are read as table names and never run as Python code.** This applies when a table is declared and in `alter()`.
    - The supported forms are `Parent`, `module.Parent` and `Master.Part`, each optionally in parentheses or followed by `()`, and `.proj()` with string arguments, such as `Parent.proj(new_id='parent_id')`.
    - Other forms raise a `DataJointError` that lists the supported forms: a variable, `...` or `**dict` passed to `.proj()`; a call to any other method or function; a string with an `r`, `u` or `f` prefix; a string split into adjacent parts, such as `'a' 'b'`; a name that begins with two underscores. Rewrite such references in a supported form.
    - If the error says a name is not defined, make sure the parent table's class is defined or imported in the module where the table is declared. For `alter()`, you can instead pass that namespace with `context=`.
    - In `describe()` output, line breaks in names, comments, default values, types and index columns become spaces, and a backslash or double quote in a column name of a projected reference is escaped.

    See [Foreign keys](../reference/definition-syntax.md#foreign-keys).

- **Compressed blobs are checked against their recorded size.** A compressed blob whose data expands beyond the recorded size in its header is refused before it is fully expanded. A corrupt compressed blob raises `DataJointError` instead of `zlib.error`, so code that caught `zlib.error` should catch `DataJointError`. This does not limit the memory a valid blob can use. See [Errors](../reference/errors.md).

- **Configuration files on shared hosts (Linux and macOS).** The search for `datajoint.json` and the secrets directory now skips, with a logged warning, a file or folder that another user (not root) owns in a folder that every user can write, such as `/tmp`. Files in a shared group folder are still loaded. A configuration file, secret file or secrets folder that is used and that every user can write produces a warning. The new environment variable `DJ_CONFIG_FILE` names the configuration file to load, with no search. On Windows, the search is unchanged. See [Configuration on shared hosts](../how-to/manage-secrets.md#configuration-on-shared-hosts).

- **Each user has their own cache for memory-mapped arrays.** Arrays from remote stores opened with `mmap_mode` are now cached in `<tempdir>/datajoint_mmap_<uid>`, which only you can read. `<tempdir>` is the system's temporary folder, such as `/tmp`, and `<uid>` is your numeric user ID. The first such load after upgrading downloads each array again. The old shared folder `<tempdir>/datajoint_mmap` is no longer used and can be deleted. On Windows, the cache stays in `<tempdir>/datajoint_mmap`, inside each user's own temporary folder. See [Memory mapping](../how-to/use-npy-codec.md#memory-mapping).

- **PyMySQL 1.1.1 or later is required**, up from 0.7.2, because of a security issue in earlier PyMySQL releases (CVE-2024-36039).

Upgrade with `pip install --upgrade "datajoint>=2.3.6"`. The conda-forge package follows within about an hour of PyPI. Releases before 2.0, including 0.14, are no longer supported and will not receive a fix. To move to 2.x, see the [Migration Guide](../how-to/migrate-to-v20.md).

> **Citation:** Yatsenko D, Nguyen TT. *DataJoint 2.0: A Computational Substrate for Agentic Scientific Workflows.* arXiv:2602.16585. 2026. [doi:10.48550/arXiv.2602.16585](https://doi.org/10.48550/arXiv.2602.16585)

## Changes in 2.3.5

2.3.5 is a patch release on the 2.3 line, and it is recommended for every 2.3 deployment: several of its fixes stop operations from removing data they should have kept. If you are upgrading from **2.3.4**:

- **Cascade deletes remove only the rows they reach.** In three cases, a delete removed rows outside the cascade, without an error:
    - `(T & dj.Top(n)).delete()` ignored the `Top` and deleted every row matching the other conditions, together with their descendants. `delete_quick()` did the same. The delete now starts from the rows the `Top` selects ([#1589](https://github.com/datajoint/datajoint-python/issues/1589)).
    - A child table whose nullable foreign key shares a primary-key column with the parent lost the rows whose foreign key is NULL, although those rows reference nothing. In a diamond, a child reached through a secondary foreign key could instead be missed, and the delete failed with a misleading "unloaded schema" error. The cascade now copies a parent's condition to a child only when the foreign key carries every attribute the condition names, without renaming, and lies in the child's primary key. Otherwise it restricts the child by the restricted parent ([#1590](https://github.com/datajoint/datajoint-python/issues/1590)).
    - With `part_integrity="cascade"`, deleting part rows deleted masters that had no matching part rows, and everything downstream of them. A master now joins the cascade only if one of its part rows did ([#1591](https://github.com/datajoint/datajoint-python/issues/1591)).

    `dj.Diagram.cascade(...).counts()` previews the corrected set. On earlier releases, restrict a delete by the primary keys it should remove: `(T & (T & cond).keys()).delete()`.

- **On PostgreSQL, dropping a table no longer drops other tables' columns.** An enum attribute is declared with a PostgreSQL enum type named by its values, so tables whose enum attributes have the same values share one type. Dropping a table dropped its enum types with `CASCADE`, which also dropped every other column of that type, with its data. Every jobs table has the same `status` enum, so dropping one jobs table removed `status` from all the others in the schema. An enum type is now dropped only when no column uses it ([#1630](https://github.com/datajoint/datajoint-python/issues/1630)).
- **`alter()` keeps an attribute's values when it renames it.** A comment that opens with `{old_name}` renames that attribute. For a core-type attribute (`float32`, `int32`, and the like), `alter()` missed the marker and dropped the old attribute before adding the new one: on MySQL every value became `0.0`, or NULL for a nullable attribute; on PostgreSQL a nullable attribute lost its values. MySQL now renames with `CHANGE`. PostgreSQL refuses the rename before changing anything; renaming there comes in 2.4 ([#1631](https://github.com/datajoint/datajoint-python/issues/1631)). See [Alter Tables](../how-to/alter-tables.md).
- **A restricted `populate(reserve_jobs=True)` keeps other workers' jobs.** `populate(*restrictions, reserve_jobs=True)` refreshed the jobs table against the restricted `key_source`, so every job outside the restriction looked obsolete. Reservations held by other workers and error records were deleted once they were older than `stale_timeout`. Cleanup now checks keys against the full `key_source`; the restrictions only limit which jobs are added. Success and error records of rows that were deleted upstream are now removed on every refresh instead of lingering for up to `stale_timeout` ([#1594](https://github.com/datajoint/datajoint-python/issues/1594); part of [#1577](https://github.com/datajoint/datajoint-python/issues/1577)). See [Distributed Computing](../how-to/distributed-computing.md).
- **Jobs record `completed_time` to the millisecond.** `reserved_time` was recorded with milliseconds but `completed_time` was truncated to the second on MySQL, so a job finishing within the second it was reserved appeared to complete before it started. Both are now taken from the server clock at the column's precision ([#1600](https://github.com/datajoint/datajoint-python/issues/1600)).
- **`alter()` resolves foreign keys in the table's own module.** Called from another module (a migration script, or a notebook that imports the pipeline), `Table.alter()` looked up foreign-key references in the caller's namespace and failed with `Foreign key reference ... could not be resolved`. It now uses the namespace the table was declared in, as `Part.alter()` already did. Pass `context=` to override ([#1602](https://github.com/datajoint/datajoint-python/issues/1602)). See [Alter Tables](../how-to/alter-tables.md).
- **MySQL column-level privilege errors raise `AccessError`.** MySQL error 1143 (SELECT denied on a column) came through as a raw `pymysql` error, while the table-level 1142 already became `dj.errors.AccessError`. Both now raise `AccessError`, as on PostgreSQL ([#1586](https://github.com/datajoint/datajoint-python/issues/1586)).
- **Python 3.15 support.** `requires-python` now spans `>=3.10,<3.16`, and CI runs the suite on 3.15. On Python 3.15 only, `deepdiff` is held below 9 until its dependencies publish 3.15 wheels. DataJoint uses it only to check that a three-part `make` reads the same data twice, which behaves the same on 8.6.

## Changes in 2.3.4

2.3.4 is a patch release on the 2.3 line. If you are upgrading from **2.3.3**:

- **Rows that enter the pipeline record where they came from.** A `Manual` table can carry a hidden `_prov` attribute, declared when a deployment enables `provenance.capture` and filled on insert. Inside a pipeline provenance is structural — a computed row cannot exist without its declared upstream, so the foreign-key graph is the lineage — but at the boundary that runs out, and until now each pipeline invented its own record of external origin. `_prov` gives the boundary one shape, so that "which rows have no recorded origin" is a query rather than an audit. **No author writes it:** `insert()` takes no provenance argument, and the content comes from deployment configuration (`provenance.source`), from the connection (user, host, database, time, code version), and — for an insert running inside a `make()` — from the ingesting table and key. That last source is what makes the [fan-out ingestion pattern](../how-to/write-entry-rows-from-make.md#fan-out-ingestion) traceable without a foreign key. A field the operator can set is weaker evidence than one the system sets, which is the point for an audit; anything an author wants to record deliberately belongs in the data model as a visible attribute, where queries can reach it. A table declared before capture was enabled has no column and records nothing until `dj.deploy.add_prov_column` adds it. See [Extrinsic Provenance at Entry Tables](../reference/specs/boundary-provenance.md), [Record Data Origin](../how-to/record-data-origin.md) and [#1547](https://github.com/datajoint/datajoint-python/issues/1547).
- **New settings: `provenance.capture` and `provenance.source`.** Capture defaults to **off**, like `jobs.add_job_metadata` and for the same reason: it changes the DDL of every `Manual` table declared afterwards, so upgrading to 2.3.4 leaves an unchanged schema declaring exactly what it declared under 2.3.3. `provenance.source` names the external system a process draws from, set per deployment through `DJ_PROVENANCE_SOURCE`, the config file, or the secrets directory rather than in pipeline code. See [Configuration](../reference/configuration.md#provenance-settings).
- **Three tiers gain a second name.** `dj.Entry`, `dj.Ingest` and `dj.Compute` join `dj.Manual`, `dj.Imported` and `dj.Computed`. Each pair is one class rather than a subclass, so a table declared either way is identical — same SQL prefix, same tier detection, same `describe()` and diagram — and both names are permanent, with no deprecation and nothing to migrate. `dj.Lookup` and `dj.Part` are unchanged. The documentation keeps the original names for now; adopting the new ones as primary is slated for 2.4 ([#1546](https://github.com/datajoint/datajoint-python/issues/1546)). See [Relational Workflow Model](../explanation/relational-workflow-model.md) and [#1546](https://github.com/datajoint/datajoint-python/issues/1546).
- **Every platform-managed column goes through the DataJoint type system.** `_job_start_time`, `_job_duration`, `_job_version`, `_prov` and `_singleton` are declared in DataJoint notation and compiled by the same path as a user attribute, so each backend's mapping comes from one place. This fixes two PostgreSQL defects: `_job_start_time` was declared as a bare `timestamp` and so took microsecond precision where MySQL got `datetime(3)` ([#1566](https://github.com/datajoint/datajoint-python/issues/1566)), and `migrate.add_job_metadata_columns` built its `ALTER` with backtick-quoted identifiers, which is a syntax error there — the retrofit had never run on PostgreSQL. Existing tables are untouched; only new declarations and retrofits change. See [#1567](https://github.com/datajoint/datajoint-python/issues/1567).
- **Codecs receive connection context explicitly.** `encode()` and `decode()` now take a `context` argument carrying `schema`, `table`, `field` and `config`, so `key` means what it means everywhere else in DataJoint — the primary key. Passing the calling connection's `config` matters: `_build_path` and `_get_backend` fall back to the global `dj.config` without it, which in a process holding connections for several users belongs to none of them and resolves a different store silently rather than raising. Two third-party codecs hit exactly that, both following the `SchemaCodec` docstring, which is updated here. **Nothing breaks:** DataJoint passes `context` only to codecs whose signature declares it, the pre-2.3.4 underscore keys are still populated in `key`, and `_extract_context(key)` still accepts one argument — it warns only when it falls back to those keys. Codecs written before 2.3.4 keep working unchanged; `key` reverting to primary-key-only, and `config` becoming required, wait for 2.4. See [Custom Codecs](../tutorials/advanced/custom-codecs.ipynb) and [#1550](https://github.com/datajoint/datajoint-python/issues/1550).

## Changes in 2.3.3

2.3.3 is a patch release on the 2.3 line. If you are upgrading from **2.3.2**:

- **S3 stores work without static credentials.** `access_key` and `secret_key` are now optional in an `s3` store spec — omit both and the AWS credential chain resolves an ambient identity (EC2 instance profile, IRSA, ECS task role, SSO), matching how the `gcs` and `azure` protocols already behaved. This is what lets a pipeline run under an assumed role with no long-lived keys in its configuration. Setting exactly one of the two is now rejected at validation with a clear message, rather than failing later inside the AWS client as a partial credential. See [Configure Storage](../how-to/configure-storage.md) and [#1537](https://github.com/datajoint/datajoint-python/issues/1537).
- **Redesigned diagram rendering.** `dj.Diagram` output adopts the DataJoint brand palette: Manual and Lookup stay rectangles, Imported and Computed stay ovals, and each tier now carries its brand fill — Manual green, Lookup grey, Imported blue, Computed orange. Renamed foreign keys render as amber edges. Edge thickness now encodes **cardinality** rather than the master-part relationship, which it conflated before. See [Read Diagrams](../how-to/read-diagrams.ipynb) and [#1532](https://github.com/datajoint/datajoint-python/issues/1532).
- **New setting: `display.diagram_theme`.** Choose `auto` (the default — one SVG that follows the viewer's light or dark mode), `light`, or `dark`. Settable as `dj.config.display.diagram_theme` or via `DJ_DIAGRAM_THEME`. See [Configuration](../reference/configuration.md#display-settings).
- **Diagrams render when a table cannot be resolved.** A diagram containing a node that maps to no Python class — a table declared by another project, or one whose module is not imported — now draws that node with its raw table name instead of raising. This came up on PostgreSQL, where schema qualification made unresolved nodes more common. See [#1535](https://github.com/datajoint/datajoint-python/issues/1535).
- **Braces in comments no longer break declaration.** A `{...}` sequence anywhere in a table or attribute comment — `payload : json  # {data, config} payload` — crashed `declare` with an opaque `KeyError`. Comments and `enum` values now pass through verbatim. The same defect was live on `Table.alter`, which additionally lost the declared type of any attribute it added; a table altered on PostgreSQL could become permanently un-alterable as a result. `alter()` now preserves type metadata, so `describe()` keeps round-tripping, and `ADD`/`DROP` work on PostgreSQL. See [datajoint-python#1548](https://github.com/datajoint/datajoint-python/pull/1548).
- **Attribute types are validated at declaration and insert.** Four related gaps closed. A misspelled native type (`int24`, `intbanana`) is now rejected with `Unsupported attribute type` instead of being passed to the server as invalid DDL. `decimal(M,D) unsigned` is accepted again — it was rejected in 2.x while the equivalent `numeric(M,D) unsigned` passed. A bare `blob` is accepted alongside `tinyblob`/`longblob`. And inserting a NumPy array into a **native** `blob` attribute now raises instead of silently storing the array's text representation; use a `<blob>` codec attribute to store arrays. See [#1527](https://github.com/datajoint/datajoint-python/issues/1527), [#1528](https://github.com/datajoint/datajoint-python/issues/1528), [#1529](https://github.com/datajoint/datajoint-python/issues/1529) and [#1530](https://github.com/datajoint/datajoint-python/issues/1530).
- **File-protocol stores are safe on Windows.** Paths in `file://` store URLs are now built with POSIX separators on every platform. Previously a Windows backslash in a stored path did not match the forward-slash form used during reference discovery, so `gc.collect()` could classify live files as orphans and delete them. Windows is now covered by CI. See [Clean Up Object Storage](../how-to/garbage-collection.md) and [#1520](https://github.com/datajoint/datajoint-python/issues/1520).
- **Foreign-key columns are indexed on PostgreSQL.** Table declaration emitted an index for unique foreign keys only, leaving ordinary ones unindexed and making joins and cascading deletes scan. Non-unique foreign-key columns are now indexed, skipping any already covered by an existing index. Existing tables are unaffected until redeclared. See [#1512](https://github.com/datajoint/datajoint-python/issues/1512).
- **Custom codecs must resolve stores against the calling connection.** The `SchemaCodec` example previously omitted `config=` when calling `_build_path` and `_get_backend`, so a codec written from it resolved its store against the module-level `dj.config` rather than the connection actually in use — reading the wrong store, or failing validation, in any process holding more than one connection. The example now threads `key["_config"]` through both, as the built-in `object` and `npy` codecs already did. If you maintain a codec, check both call sites. This threading is scheduled to be replaced by an explicit `context=` parameter in 2.3.4 — see [#1550](https://github.com/datajoint/datajoint-python/issues/1550) — so the underscore key will keep working with a deprecation warning rather than changing under you. See [Custom Codecs](../tutorials/advanced/custom-codecs.ipynb).

## Changes in 2.3.2

2.3.2 is a patch release on the 2.3 line. If you are upgrading from **2.3.1**:

- **Uncaught exceptions show full tracebacks again.** Importing `datajoint` no longer installs a process-wide `sys.excepthook`. Previously any uncaught exception in the process — DataJoint-related or not — was reduced to a single opaque `[ERROR]: Uncaught exception` line with no type, message, or traceback; now Python's default handler prints the full traceback to stderr. The log formatter also renders exception and stack info correctly. See [#1516](https://github.com/datajoint/datajoint-python/issues/1516).
- **`populate(reserve_jobs=True)` works with `uuid`-derived primary keys.** Auto-populating a `Computed`/`Imported` table whose primary key derives from a `uuid` attribute no longer crashes with `Unsupported attribute type binary(16)` when its jobs table is first created. See [#1515](https://github.com/datajoint/datajoint-python/issues/1515).
- **Safer garbage collection.** `gc.collect()` no longer acts on a partial store listing, closing a path where an interrupted or incomplete storage enumeration could misclassify live files as orphans. See [Clean Up Object Storage](../how-to/garbage-collection.md).
- **Clearer diagram notation for renamed foreign keys.** A renamed (aliased) foreign key now renders as a distinctly colored **orange edge** — with a hover tooltip listing the renamed columns (e.g. `spouse1 ← person_id`) — instead of the small orange **alias dot** used previously. Orange layers on top of the existing line styles (solid/dashed for primary/secondary, thick for one-to-one), so the foreign-key kind stays legible. Internally the dependency graph is now an `nx.MultiDiGraph` with parallel edges rather than alias nodes; behavior is unchanged. See [Read Diagrams](../how-to/read-diagrams.ipynb).
- **Version derived from the release tag.** The package version now comes from the git tag (via `hatch-vcs`), so a git install of a tagged commit (`pip install "git+https://github.com/datajoint/datajoint-python.git@v2.3.2"`) and `pip show datajoint` both report `2.3.2` — previously such an install could report the prior release. Running from an uninstalled source tree now reports `0.0.0+unknown`; use `pip install -e .` for development.

## Changes in 2.3.1

2.3.1 is a patch release on the 2.3 line. If you are upgrading from **2.3.0**:

- **`strict_provenance` removed.** The opt-in `dj.config["strict_provenance"]` runtime guardrail that shipped in 2.3.0 has been retired. Comprehensively checking the `make()` read/write contract across every access path is a code-inspection problem rather than a runtime one, so it is validated at review or deploy time rather than by an in-process flag. The flag was off by default with no known adoption, so existing pipelines are unaffected. The ergonomic read surface — `Diagram.trace` and `self.upstream` — is unchanged, and the rules are documented as the [make() reproducibility contract](../reference/specs/autopopulate.md#43-the-make-reproducibility-contract).
- **Python 3.14 support.** `requires-python` now spans `>=3.10,<3.15`; CI exercises both ends of the range (3.10 and 3.14).
- **Cascade multi-part-master fix.** `Table.delete(part_integrity="cascade")` now restricts the master from *every* restricted Part, closing a silent-integrity path where two Parts of the same Master reached through different foreign-key paths could leave the Master with rows that should have been deleted. See [Cascade Specification](../reference/specs/cascade.md).
- **Garbage-collection fix.** `gc.collect()` now discovers codec-referenced files correctly, closing a path where live custom-codec and schema-addressed object-store files (`<object@>`, `<npy@>`) could be misclassified as orphans and deleted. See [Clean Up Object Storage](../how-to/garbage-collection.md).

## Overview

A computed row is reproducible only when `make(self, key)` reads only from its declared upstream dependencies and writes only to `self` (and its Parts). DataJoint 2.3 makes that read/write boundary easy to follow — and the resulting data lineage easy to query — with two features designed as a unit:

1. **`Diagram.trace()`** constructs the upstream view as a first-class query object.
2. **`self.upstream`** exposes that view ergonomically inside `make()`.

## Upstream Trace and `self.upstream`

### `Diagram.trace()` — the upstream mirror of `cascade`

`Diagram.cascade()` walks **downstream** and answers *"what is affected if these rows are deleted?"* `Diagram.trace()` walks **upstream** and answers *"what contributed to these rows?"* — reusing the same dependency graph and (inverted) propagation rules.

```python
key = {"subject_id": 1, "session_id": 5, "scan_id": 2}
trace = dj.Diagram.trace(Summary & key)

trace[Session].fetch1("session_date")   # ancestor, pre-restricted to what fed this Summary
trace[Scan].fetch1("scan_id")

trace.counts()   # per-table row counts under the seed's restriction, keyed by full table name
```

`trace[T]` returns the ancestor pre-restricted through the FK join path (a `FreeTable`, so every query operator and the fetch API apply). Renamed foreign keys are reversed automatically, and convergence is **OR** — an ancestor is included if it's reachable through *any* FK path. Requesting a table that isn't an ancestor raises `DataJointError`.

### `self.upstream` — pre-restricted ancestor access inside `make()`

Before each `make()` call, the framework sets `self.upstream = Diagram.trace(self & key)`. Indexing it gives you each declared ancestor already restricted to the rows that contributed to the current `key` — no boilerplate:

```python
class Spectrum(dj.Computed):
    definition = "-> Recording"

    def make(self, key):
        rate = self.upstream[Recording].fetch1("sampling_rate")
        samples = self.upstream[Recording].to_arrays("signal")
        self.insert1({**key, "spectrum": compute_spectrum(samples, rate)})
```

Construction is lazy — the SQL fires only when you access an ancestor and fetch. Outside `make()`, accessing `self.upstream` raises a clear error. It's a pure ergonomic win over `(Recording & key).fetch1(...)`, and it keeps the read inside the declared upstream — which is what makes the result reproducible. See the [make() reproducibility contract](../reference/specs/autopopulate.md#43-the-make-reproducibility-contract) for the full rule set.

### Adopting `self.upstream` incrementally

1. Upgrade to 2.3 — the new APIs are available; existing code is unaffected.
2. Use `self.upstream` in new `make()` implementations.
3. Migrate existing `make()` reads from `(Upstream & key).fetch(...)` to `self.upstream[Upstream].fetch(...)` — no semantic change, but the read is now visibly confined to the declared upstream.

## SparkAdapter Codec Protocol

DataJoint's `<blob@>` codec stores arbitrary Python values as serialized binary — general, but opaque to consumers that need typed access at query time (Spark SQL, Delta Sharing, BI tools). The **SparkAdapter** Protocol is the minimum framework-side contract that lets a codec declare its decoded values can be expressed as Spark-native types (primitives, lists, dicts, and nested combinations):

- It's a small, opt-in `@runtime_checkable` `Protocol` — no inheritance, no abstract-method burden on existing codecs.
- Generic codecs (`<blob@>`, `<hash@>`) remain non-adapting by design; typed codecs (`<float_array@>`, `<image_2d@>`, and future shapes) opt in.
- The downstream driver is Databricks Linked Delta Tables (the "silver layer"), where every column must render to a Spark-native type to be queryable.

See the [SparkAdapter Codec Protocol Specification](../reference/specs/spark-adapter.md) and the [explainer](../explanation/spark-adapters.md).

## PostgreSQL CDC: `dj.deploy.set_replica_identity`

2.3 adds a new `datajoint.deploy` module for idempotent, re-runnable operations that configure an existing schema for its deployment environment. Its first member configures PostgreSQL `REPLICA IDENTITY` — required by logical-replication / CDC consumers (e.g., Databricks Lakehouse Sync) that need the full pre-image of updated and deleted rows:

```python
from datajoint import deploy

# Preview
deploy.set_replica_identity(my_schema, mode="full", dry_run=True)
# {'tables_analyzed': 12, 'tables_modified': 0, 'ddl': ['ALTER TABLE "ms"."t1" REPLICA IDENTITY FULL', ...]}

# Apply (schema-wide or a single table)
deploy.set_replica_identity(my_schema, mode="full", dry_run=False)
```

It is PostgreSQL-only (raising a clear error on other backends), idempotent at the storage layer, and deliberately a **deployment concern** rather than a schema-definition one. See the [Deployment Operations Specification](../reference/specs/deploy-operations.md) and [PostgreSQL CDC and Replica Identity](../explanation/postgresql-cdc-replication.md).

## Cascade Fix: Part-of-Part and Renamed-FK Chains

`part_integrity="cascade"` now correctly propagates a Part's restriction up to its Master through **renamed foreign keys** and **Part-of-Part chains**, and materializes the master restriction to avoid MySQL's self-referential-subquery error (1093) on the subsequent downstream cascade. This is the same upward-propagation machinery that `Diagram.trace` builds on. See the [Cascade Specification](../reference/specs/cascade.md).

## Redesigned Diagrams

`dj.Diagram` output was restyled onto the DataJoint brand palette, and one notation rule that
had been conflating two different things was corrected.

**Tier is shape *and* color.** Manual and Lookup are rectangles, Imported and Computed are
ovals — unchanged — and each tier now carries its brand fill: Manual green, Lookup grey,
Imported blue, Computed orange. A Part keeps a neutral box rather than its master's tier shape,
so it stays a distinct, selectable node.

**Line weight now encodes cardinality, and only cardinality.** It is binary: a **thick** edge is
a one-to-one dependency, where the foreign key fills the child's entire primary key; a **thin**
edge is one-to-many, where the child adds primary-key attributes of its own. Previously weight
also tried to signal the master-part relationship, which made the two unreadable together. The
rule is rename-safe — what matters is whether the foreign key covers the child's whole primary
key, not whether the attribute names match, so a renamed foreign key can still be one-to-one.

**Renamed foreign keys are amber.** A renamed (aliased) foreign key is drawn in amber `#C77D3A`
— distinct from the orange Computed tier — layered on top of the ordinary line styles, so
solid/dashed and thick/thin still read normally. Hover the edge in the SVG for the column
renames (e.g. `spouse1 ← person_id`).

**Themes.** The new `display.diagram_theme` setting takes `auto`, `light`, or `dark`:

```python
dj.config.display.diagram_theme = "dark"

# or per-diagram
with dj.config.override(display__diagram_theme="light"):
    dj.Diagram(schema)
```

`auto` — the default — emits a **single** SVG that adapts to the viewer's light or dark mode
through an embedded `prefers-color-scheme` block, so the same file works in both. It also reads
`DJ_DIAGRAM_THEME`.

Diagrams no longer fail on a node they cannot resolve to a Python class — a table declared by
another project, or one whose module is not imported, is drawn with its raw table name instead
of raising.

See [Read Diagrams](../how-to/read-diagrams.ipynb) for the full notation and the
[Diagram Specification](../reference/specs/diagram.md) for the exact palette and rules.

## Other Fixes

- **`~lineage` self-heals** — missing `~lineage` rows are detected and repaired on every `@schema` decoration.
- **Staged inserts** — object metadata shape now converges with `ObjectCodec.encode`.
- **Garbage collection** — the docs now note that GC is single-pass and best-effort; see [Clean Up Object Storage](../how-to/garbage-collection.md).

## See Also

- [Upstream Trace Specification](../reference/specs/trace.md) — `Diagram.trace` and `self.upstream` in full
- [SparkAdapter Codec Protocol](../reference/specs/spark-adapter.md) — typed rendering to Spark-native types
- [Deployment Operations](../reference/specs/deploy-operations.md) — the `dj.deploy` module
- [Cascade Specification](../reference/specs/cascade.md) — propagation rules shared with `trace`
- [Read Diagrams](../how-to/read-diagrams.ipynb) — diagram notation, tiers, edges and themes
- [Diagram Specification](../reference/specs/diagram.md) — the brand palette and the cardinality rule
- [What's New in 2.2](whats-new-22.md) — Previous release
- [Release Notes (2.3.x)](https://github.com/datajoint/datajoint-python/releases) — GitHub changelog
