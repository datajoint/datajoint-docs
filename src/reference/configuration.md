# Configuration Reference

DataJoint configuration options and settings.

> **Example:** See [lcms-demo](https://github.com/datajoint/lcms-demo) for a complete project with configuration files.

## Configuration Sources

Configuration is loaded in priority order:

1. **Environment variables** (highest priority)
2. **Config file** (`datajoint.json`)
3. **Secrets directory** (`.secrets/`)
4. **Defaults** (lowest priority)

An environment variable takes precedence over `datajoint.json` for every setting that has one,
when the variable is set to a non-empty value. A variable set to an empty string, such as `DJ_HOST=`,
leaves the file's value in place; for a setting that takes a number or `true`/`false`, such as
`DJ_PORT` or `DJ_SAFEMODE`, an empty value is an error at import. The tables below name each
setting's variable.

!!! version-changed "Changed in 2.3.7"
    Before 2.3.7, an environment variable took precedence over `datajoint.json` only for some
    settings. For `database.reconnect` (`DJ_RECONNECT`), `database.use_tls` (`DJ_USE_TLS`),
    `jobs.*` (`DJ_JOBS_*`), `provenance.*` (`DJ_PROVENANCE_*`), `safemode` (`DJ_SAFEMODE`),
    `query_cache` (`DJ_QUERY_CACHE`), `download_path` (`DJ_DOWNLOAD_PATH`), `ignore_config_file`
    (`DJ_IGNORE_CONFIG_FILE`) and `allow_filepath_outside_store`
    (`DJ_ALLOW_FILEPATH_OUTSIDE_STORE`), a value in `datajoint.json` replaced the environment
    variable. Now the environment variable wins for these too. A deployment that relied on the
    file to override one of these variables should unset the variable.

### Configuration File Search

When `datajoint` is imported, it looks for configuration files in this order:

1. If `DJ_IGNORE_CONFIG_FILE=true`, no file is read. Only environment variables and defaults apply.
2. If `DJ_CONFIG_FILE` is set, that file is loaded and no search is made *(new in 2.3.6)*. A relative path is resolved against the working directory, and `~` is expanded. If the file does not exist, `import datajoint` raises `FileNotFoundError`.
3. Otherwise, DataJoint looks for `datajoint.json` in the working directory, then in each parent directory. The search stops at the first `datajoint.json`, at a directory that holds `.git` or `.hg`, or at the root of the file system.
4. The secrets directory is `.secrets/` next to the configuration file. If there is none, DataJoint uses `/run/secrets/datajoint/` when it exists.

`dj.config.load(path)` loads a file explicitly at any time.

!!! version-changed "Changed in 2.3.6"
    On Linux and macOS, the search skips, with a logged warning, a configuration file, secrets
    directory or secret file that another user (not root) owns and that sits in a directory every
    user can write, such as `/tmp`. Files in a shared group directory are still loaded. A file or
    directory that is used and that every user can write produces a warning. A file named by
    `DJ_CONFIG_FILE` or passed to `dj.config.load()` is loaded without the ownership check. The
    `.secrets/` directory next to a `DJ_CONFIG_FILE` file is still checked. On Windows, the search has no ownership check.
    See [Configuration on Shared Hosts](../how-to/manage-secrets.md#configuration-on-shared-hosts).

!!! version-changed "Changed in 2.3.7"
    A skipped file or directory also issues a Python `UserWarning`, so a logging setup that hides
    warnings no longer hides it. A file that another user owns, used from a directory that not every
    user can write (such as a shared group directory), is logged at info level with its path and the
    owner's user ID. Ownership is compared with the effective user ID. The configuration file found
    at import is logged at debug level (`Loading configuration from <path>`), so `import datajoint`
    prints nothing at the default level; set `DJ_LOG_LEVEL=debug` to see which file was loaded.

## Database Settings

| Setting | Environment | Default | Description |
| --------- | ------------- | --------- | ------------- |
| `database.backend` | `DJ_BACKEND` | `mysql` | Database backend: `mysql` or `postgresql` *(new in 2.1)* |
| `database.host` | `DJ_HOST` | `localhost` | Database server hostname |
| `database.port` | `DJ_PORT` | `3306`/`5432` | Database server port (auto-detects from backend) |
| `database.user` | `DJ_USER` | — | Database username (required) |
| `database.password` | `DJ_PASS` | — | Database password (required) |
| `database.name` | `DJ_DATABASE_NAME` | `None` | PostgreSQL database to connect to. Give each project its own database; see [Separate Projects](../how-to/configure-database.md#separate-projects). Defaults to `"postgres"` if not set. Not used with MySQL, where each project gets its own server *(new in 2.2.1)* |
| `database.reconnect` | `DJ_RECONNECT` | `True` | Auto-reconnect on connection loss |
| `database.use_tls` | `DJ_USE_TLS` | `None` | TLS encryption: unset (`None`) uses TLS when the server offers it, `true` requires it, `false` turns it off. A dict with certificate options is passed in code. See [TLS Configuration](../how-to/configure-database.md#tls-configuration) *(env var new in 2.1)* |
| `database.database_prefix` | `DJ_DATABASE_PREFIX` | `""` | *Deprecated; will be removed in 2.5.* Not applied to schema names. Separate projects with `database.name` on PostgreSQL or a server per project on MySQL; see [Move a Project Off Schema-Name Prefixes](../how-to/migrate-from-schema-prefixes.md) |
| `database.create_tables` | `DJ_CREATE_TABLES` | `True` | Default for `Schema(create_tables=)`. Set `False` for production mode |

## Connection Settings

| Setting | Default | Description |
|---------|---------|-------------|
| `connection.init_function` | `None` | SQL function to run on connect |
| `connection.charset` | `""` | Character set (pymysql default) |

## Stores Configuration

Unified storage configuration for all in-store types (`<blob@>`, `<attach@>`, `<filepath@>`, `<object@>`, `<npy@>`).

**Default stores:**

DataJoint uses two default settings to reflect the architectural distinction between integrated and reference storage:

| Setting | Default | Description |
|---------|---------|-------------|
| `stores.default` | — | Default store for integrated storage (`<blob@>`, `<attach@>`, `<object@>`, `<npy@>`) |
| `stores.filepath_default` | — | Default store for filepath references (`<filepath@>`) — often different from `stores.default` |

**Why separate defaults?** Hash and schema-addressed storage are integrated into the Object-Augmented Schema (OAS)—DataJoint manages paths, lifecycle, and integrity. Filepath storage is user-managed references to existing files—DataJoint only stores the path. These are architecturally distinct and often use different storage locations.

**Common settings (all protocols):**

| Setting | Required | Description |
| --------- | ---------- | ------------- |
| `stores.<name>.protocol` | Yes | Storage protocol: `file`, `s3`, `gcs`, `azure` |
| `stores.<name>.location` | Yes | Base path or prefix (includes project context) |
| `stores.<name>.hash_prefix` | No | Path prefix for hash-addressed section (default: `"_hash"`) |
| `stores.<name>.schema_prefix` | No | Path prefix for schema-addressed section (default: `"_schema"`) |
| `stores.<name>.filepath_prefix` | No | Required path prefix for filepath section, or `null` for unrestricted (default: `null`) |
| `stores.<name>.subfolding` | No | Directory nesting for hash-addressed storage, e.g., `[2, 2]` (default: no subfolding) |
| `stores.<name>.partition_pattern` | No | Path partitioning for schema-addressed storage, e.g., `"subject_id/session_date"` (default: no partitioning) |
| `stores.<name>.token_length` | No | Random token length for schema-addressed filenames (default: `8`) |

**Storage sections:**

Each store is divided into sections defined by prefix configuration. The `*_prefix` parameters set the path prefix for each storage section:

- **`hash_prefix`**: Defines the hash-addressed section for `<blob@>` and `<attach@>` (default: `"_hash"`)
- **`schema_prefix`**: Defines the schema-addressed section for `<object@>` and `<npy@>` (default: `"_schema"`)
- **`filepath_prefix`**: Optionally restricts the filepath section for `<filepath@>` (default: `null` = unrestricted)

Prefixes must be mutually exclusive (no prefix can be a parent/child of another). This allows mapping DataJoint to existing storage layouts:

```json
{
  "stores": {
    "legacy": {
      "protocol": "file",
      "location": "/data/existing_storage",
      "hash_prefix": "content_addressed",      // Path prefix for hash section
      "schema_prefix": "structured_data",       // Path prefix for schema section
      "filepath_prefix": "raw_files"            // Path prefix for filepath section
    }
  }
}
```

**S3-specific settings:**

| Setting | Required | Description |
| --------- | ---------- | ------------- |
| `stores.<name>.endpoint` | Yes | S3 endpoint URL (e.g., `s3.amazonaws.com`) |
| `stores.<name>.bucket` | Yes | Bucket name |
| `stores.<name>.access_key` | Yes | S3 access key ID |
| `stores.<name>.secret_key` | Yes | S3 secret access key |
| `stores.<name>.secure` | No | Use HTTPS (default: `True`) |

**GCS-specific settings:**

| Setting | Required | Description |
| --------- | ---------- | ------------- |
| `stores.<name>.bucket` | Yes | GCS bucket name |
| `stores.<name>.token` | Yes | Authentication token path |
| `stores.<name>.project` | No | GCS project ID |

**Azure-specific settings:**

| Setting | Required | Description |
| --------- | ---------- | ------------- |
| `stores.<name>.container` | Yes | Azure container name |
| `stores.<name>.account_name` | Yes | Storage account name |
| `stores.<name>.account_key` | Yes | Storage account key |
| `stores.<name>.connection_string` | No | Alternative to account_name + account_key |

**How storage methods use stores:**

- **Hash-addressed** (`<blob@>`, `<attach@>`): `{location}/{hash_prefix}/{schema}/{hash}` with optional subfolding
- **Schema-addressed** (`<object@>`, `<npy@>`): `{location}/{schema_prefix}/{partition}/{schema}/{table}/{key}/{field}_{token}{ext}` with optional partitioning
- **Filepath** (`<filepath@>`): `{location}/{filepath_prefix}/{user_path}` (user-managed, cannot use hash or schema prefixes)

All storage methods share the same stores and default store. DataJoint reserves the configured `hash_prefix` and `schema_prefix` sections for managed storage; `<filepath@>` references can use any other paths (unless `filepath_prefix` is configured to restrict them).

**Path structure examples:**

Without partitioning:
```
{location}/_hash/{schema}/ab/cd/abcd1234...                    # hash-addressed with subfolding
{location}/_schema/{schema}/{table}/{key}/data_x8f2a9b1.zarr   # schema-addressed, no partitioning
```

With `partition_pattern: "subject_id/session_date"`:
```
{location}/_schema/subject_id=042/session_date=2024-01-15/{schema}/{table}/{remaining_key}/data_x8f2a9b1.zarr
```

If table lacks partition attributes, it follows normal path structure.

**Credentials should be stored in secrets:**

```
.secrets/
├── stores.main.access_key
├── stores.main.secret_key
├── stores.archive.access_key
├── stores.archive.secret_key
└── stores.uc.token            # any stores.<name>.<attr> file (new in 2.2.4)
```

!!! version-added "New in 2.2.4"
    Any `stores.<name>.<attr>` file is loaded, not only `access_key` / `secret_key`. This supports plugin-registered adapters with arbitrary field names (e.g. a Bearer `token`). See [Storage Adapter API](specs/storage-adapter-api.md).

## Jobs Settings

| Setting | Environment | Default | Description |
| --------- | ------------- | --------- | ------------- |
| `jobs.auto_refresh` | `DJ_JOBS_AUTO_REFRESH` | `True` | Auto-refresh job queue on populate |
| `jobs.keep_completed` | `DJ_JOBS_KEEP_COMPLETED` | `False` | Retain success records in jobs table |
| `jobs.stale_timeout` | `DJ_JOBS_STALE_TIMEOUT` | `3600` | Seconds before stale job cleanup |
| `jobs.default_priority` | `DJ_JOBS_DEFAULT_PRIORITY` | `5` | Default priority (0-255, lower = more urgent) |
| `jobs.version_method` | `DJ_JOBS_VERSION_METHOD` | `None` | Version tracking: `git`, `none`, or `None` (disabled) |
| `jobs.add_job_metadata` | `DJ_JOBS_ADD_JOB_METADATA` | `False` | Add hidden metadata to computed tables |
| `jobs.allow_new_pk_fields_in_computed_tables` | `DJ_JOBS_ALLOW_NEW_PK_FIELDS_IN_COMPUTED_TABLES` | `False` | Allow non-FK primary key fields |

## Blob Settings

| Setting | Environment | Default | Description |
| --------- | ------------- | --------- | ------------- |
| `blob.max_decompressed_size` | `DJ_BLOB_MAX_DECOMPRESSED_SIZE` | `None` | Largest uncompressed size, in bytes, of a compressed blob that is read. `None`: no limit *(new in 2.3.7)* |

A compressed blob records its uncompressed size. When `blob.max_decompressed_size` is set, a
`<blob>`, `<blob@>` or `<blob@store>` value whose recorded size exceeds it raises
`DataJointError` on fetch, before anything is decompressed. Uncompressed blobs are not checked:
they are already in memory. The limit is unset by default, so nothing changes unless a deployment
sets it. A deployment that reads blobs written by others can set it to bound the memory one blob
can take:

```bash
export DJ_BLOB_MAX_DECOMPRESSED_SIZE=2147483648  # 2 GiB
```

## Provenance Settings

| Setting | Environment | Default | Description |
| --------- | ------------- | --------- | ------------- |
| `provenance.capture` | `DJ_PROVENANCE_CAPTURE` | `False` | Declare the hidden `_prov` attribute on Manual tables and fill it on insert *(new in 2.3.4)* |
| `provenance.source` | `DJ_PROVENANCE_SOURCE` | `{}` | External source identity recorded on every row this process enters *(new in 2.3.4)* |

`provenance.source` is a JSON object naming the system this process draws from,
set per deployment rather than in pipeline code:

```bash
export DJ_PROVENANCE_SOURCE='{"system": "PyRat", "endpoint": "https://pyrat.example.org/api/v2"}'
```

See [Extrinsic Provenance at Entry Tables](specs/boundary-provenance.md) for what is
recorded and [Record Data Origin](../how-to/record-data-origin.md) for the task-oriented guide.

## Display Settings

| Setting | Environment | Default | Description |
| --------- | ------------- | --------- | ------------- |
| `display.limit` | — | `12` | Max rows to display |
| `display.width` | — | `14` | Column width |
| `display.show_tuple_count` | — | `True` | Show row count in output |
| `display.diagram_direction` | `DJ_DIAGRAM_DIRECTION` | `LR` | Diagram layout: `LR` (left-right) or `TB` (top-bottom) *(new in 2.1)* |
| `display.diagram_theme` | `DJ_DIAGRAM_THEME` | `auto` | Diagram color theme: `auto` (one SVG that follows the viewer's light or dark mode), `light`, or `dark` *(new in 2.3.3)* |
| `display.diagram_fontname` | `DJ_DIAGRAM_FONTNAME` | `Helvetica` | Typeface of node and schema labels in Graphviz diagrams. Graphviz sizes nodes with the face it finds on the rendering machine, so set it only where the face is installed. Mermaid output names no typeface *(new in 2.3.7)* |

## Top-Level Settings

| Setting | Environment | Default | Description |
| --------- | ------------- | --------- | ------------- |
| `loglevel` | `DJ_LOG_LEVEL` | `INFO` | Log level: `DEBUG`, `INFO`, `WARNING`, `ERROR`, `CRITICAL`, in any case (`error` is accepted from 2.3.7). A `loglevel` in `datajoint.json` applies from import on *(from 2.3.7)* |
| `safemode` | `DJ_SAFEMODE` | `True` | Require confirmation for destructive operations |
| `query_cache` | `DJ_QUERY_CACHE` | `None` | Path for query result cache |
| `download_path` | `DJ_DOWNLOAD_PATH` | `.` | Download location for attachments/filepaths |
| `allow_filepath_outside_store` | `DJ_ALLOW_FILEPATH_OUTSIDE_STORE` | `False` | Accept `<filepath@>` paths that lead outside their store. Use only with trusted data; see [Paths outside the store](../how-to/configure-storage.md#paths-outside-the-store). *(new in 2.3.6)* |
| `stores` | `DJ_STORES` | `{}` | JSON-encoded `stores` dict. Replaces the `stores` block from `datajoint.json`. *(new in 2.2.4)* |
| `ignore_config_file` | `DJ_IGNORE_CONFIG_FILE` | `False` | Skip `datajoint.json` and the secrets directory. *(new in 2.2.3)* |
| — | `DJ_CONFIG_FILE` | — | Path of the configuration file to load, with no search. See [Configuration File Search](#configuration-file-search). *(new in 2.3.6)* |

!!! version-changed "Changed in 2.3.7"
    A `loglevel` set in `datajoint.json` now takes effect at import. Before, the logger was reset to
    `DJ_LOG_LEVEL`, or to `INFO` when that was unset, after the file had been read, so
    `dj.config.loglevel` could read `WARNING` while `INFO` records were still printed.
    `DJ_LOG_LEVEL` still takes precedence over the file.

## Example Configuration

### datajoint.json (Non-sensitive settings)

```json
{
    "database.host": "mysql.example.com",
    "database.port": 3306,
    "stores": {
        "default": "main",
        "filepath_default": "raw_data",
        "main": {
            "protocol": "s3",
            "endpoint": "s3.amazonaws.com",
            "bucket": "datajoint-bucket",
            "location": "neuroscience-lab/production",
            "partition_pattern": "subject_id/session_date",
            "token_length": 8
        },
        "archive": {
            "protocol": "s3",
            "endpoint": "s3.amazonaws.com",
            "bucket": "archive-bucket",
            "location": "neuroscience-lab/long-term",
            "subfolding": [2, 2]
        },
        "raw_data": {
            "protocol": "file",
            "location": "/mnt/acquisition",
            "filepath_prefix": "recordings"
        }
    },
    "jobs": {
        "add_job_metadata": true
    }
}
```

### .secrets/ (Credentials - never commit!)

```
.secrets/
├── database.user                      # analyst
├── database.password                  # dbpass123
├── stores.main.access_key             # AKIAIOSFODNN7EXAMPLE
├── stores.main.secret_key             # wJalrXUtnFEMI/K7MDENG...
├── stores.archive.access_key          # AKIAIOSFODNN8EXAMPLE
└── stores.archive.secret_key          # xKbmsYVuoGFNJ/L8NEOH...
```

Add `.secrets/` to `.gitignore`:

```bash
echo ".secrets/" >> .gitignore
```

### Environment Variables (Alternative to .secrets/)

```bash
# Database
export DJ_HOST=mysql.example.com
export DJ_USER=analyst
export DJ_PASS=secret
export DJ_DATABASE_NAME=my_database  # PostgreSQL only (new in 2.2.1)

# Stores (new in 2.2.4) — JSON-encoded copy of the stores block
export DJ_STORES='{
  "default": "main",
  "main": {
    "protocol": "s3",
    "endpoint": "s3.amazonaws.com",
    "bucket": "datajoint-bucket",
    "location": "neuroscience-lab/production",
    "access_key": "AKIA...",
    "secret_key": "wJal..."
  }
}'

# Skip datajoint.json and .secrets/ entirely (new in 2.2.3)
export DJ_IGNORE_CONFIG_FILE=true
```

!!! version-added "New in 2.2.4"
    `DJ_STORES` carries a JSON-encoded copy of the `stores` block. `DJ_IGNORE_CONFIG_FILE=true` skips `datajoint.json`, the project `.secrets/`, and `/run/secrets/datajoint/` — useful for env-var-only deployments (Kubernetes pods, the DataJoint Platform). See [Manage Secrets](../how-to/manage-secrets.md#env-var-only-deployments).

## Programmatic Access

### Reading and Writing Settings

Access settings using dot notation on `dj.config`:

```python
import datajoint as dj

# Read settings
print(dj.config.database.host)
print(dj.config.display.diagram_direction)

# Write settings
dj.config.database.host = "mysql.example.com"
dj.config.display.diagram_direction = "TB"
```

### Temporary Overrides

Use `dj.config.override()` to temporarily change settings within a context:

```python
with dj.config.override(safemode=False):
    # safemode is False here
    (Table & key).delete()
# safemode is restored to original value
```

**Nested settings syntax:** Since Python doesn't allow dots in keyword argument names, use double underscores (`__`) to access nested settings in `override()`:

```python
# These are equivalent:
dj.config.display.diagram_direction = "TB"  # direct assignment

with dj.config.override(display__diagram_direction="TB"):  # in override()
    ...
```

The double underscore maps to the dot-notation path: `display__diagram_direction` → `display.diagram_direction`.

## Instance API

!!! version-added "New in 2.2"
    `dj.Instance` provides isolated config and connection for multi-tenant and thread-safe use.

`dj.Instance` encapsulates a Config and Connection pair, independent of global state:

```python
inst = dj.Instance(host="localhost", user="root", password="secret")
schema = inst.Schema("my_schema")
```

### Parameters

| Parameter | Type | Default | Description |
| ----------- | ------ | --------- | ------------- |
| `host` | str | — | Database hostname (required) |
| `user` | str | — | Database username (required) |
| `password` | str | — | Database password (required) |
| `port` | int | from config | Database port |
| `use_tls` | bool or dict | from config | TLS configuration. When not given, `database.use_tls` from this instance's config applies *(from 2.3.6)*. See [TLS Configuration](../how-to/configure-database.md#tls-configuration) |
| `**kwargs` | — | — | Config overrides (e.g., `safemode=False`, `database__reconnect=False`) |

### Attributes and Methods

| Member | Description |
| -------- | ------------- |
| `inst.config` | This Instance's Config object |
| `inst.connection` | This Instance's Connection object |
| `inst.Schema(name)` | Create a Schema bound to this Instance |
| `inst.FreeTable(full_name)` | Create a FreeTable bound to this Instance |

See [What's New in 2.2](../about/whats-new-22.md) for usage examples and rationale.

## Thread-Safe Mode

!!! version-added "New in 2.2"
    Thread-safe mode disables global singletons to prevent shared-state bugs in concurrent applications.

| Setting | Environment | Default | Description |
|---------|-------------|---------|-------------|
| Thread-safe mode | `DJ_THREAD_SAFE` | `false` | Disable global `dj.config` and `dj.conn()` |

Accepted values for `DJ_THREAD_SAFE`: `true`, `1`, `yes` (enabled) or `false`, `0`, `no` (disabled).

When enabled, the following raise `ThreadSafetyError`:

- Any access to `dj.config` (read or write)
- Calling `dj.conn()`
- Calling `dj.Schema()` without an explicit connection

Only `dj.Instance()` works in thread-safe mode, enforcing explicit connection management.

```python
import os
os.environ["DJ_THREAD_SAFE"] = "true"

import datajoint as dj

# These all raise ThreadSafetyError:
# dj.config.database.host
# dj.conn()
# dj.Schema("my_db")

# This works:
inst = dj.Instance(host="localhost", user="root", password="secret")
schema = inst.Schema("my_db")
```

## API Reference

See [Settings API](../api/datajoint/settings.md/) for programmatic access.
