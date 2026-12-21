# Deploy to Production

Configure DataJoint for production environments with controlled schema changes and separate projects.

## Overview

Development and production environments have different requirements:

| Concern | Development | Production |
| --------- | ------------- | ------------ |
| Schema changes | Automatic table creation | Controlled, explicit changes only |
| Projects | Ad-hoc schema names | One database (PostgreSQL) or server (MySQL) per project |
| Configuration | Local settings | Environment-based |

DataJoint 2.0+ provides settings to enforce production discipline.

## Prevent Automatic Table Creation

By default, DataJoint creates tables automatically when you first access them. This is convenient during development but dangerous in production—a typo or code bug could create unintended tables.

### Enable Production Mode

Set `create_tables=False` to prevent automatic table creation:

```python
import datajoint as dj

# Production mode: no automatic table creation
dj.config.database.create_tables = False
```

Or via environment variable:

```bash
export DJ_CREATE_TABLES=false
```

Or in `datajoint.json`:

```json
{
  "database": {
    "create_tables": false
  }
}
```

### What Changes

With `create_tables=False`:

| Action | Development (True) | Production (False) |
| -------- | ------------------- | ------------------- |
| Access existing table | Works | Works |
| Access missing table | Creates it | **Raises error** |
| Explicit `Schema(create_tables=True)` | Creates | Creates (override) |

### Example: Production Safety

```python
import datajoint as dj

dj.config.database.create_tables = False
schema = dj.Schema('ephys')

@schema
class Recording(dj.Manual):
    definition = """
    recording_id : int32
    ---
    path : varchar(255)
    """

# If table doesn't exist in database:
Recording()  # Raises DataJointError: Table not found
```

### Override for Migrations

When you need to create tables during a controlled migration:

```python
# Explicit override for this schema only
schema = dj.Schema('ephys', create_tables=True)

@schema
class NewTable(dj.Manual):
    definition = """..."""

NewTable()  # Creates the table
```

## Give Each Project Its Own Database

Keep each project's schemas apart from other projects' schemas at the level of the database
server, so that the code uses plain schema names such as `subject` and `ephys`:

- **PostgreSQL:** create one database per project on the server and select it with
  `database.name` (`DJ_DATABASE_NAME`).
- **MySQL:** give each project its own server. MySQL has no level between the server and the
  schema that could hold one project's schemas.

```python
import datajoint as dj

subject_schema = dj.Schema('subject')
session_schema = dj.Schema('session')
ephys_schema = dj.Schema('ephys')
```

The same code then runs against any project's database, and the configuration says which one:

```bash
# PostgreSQL: one server, one database per project
export DJ_BACKEND=postgresql
export DJ_HOST=prod-db.example.com
export DJ_DATABASE_NAME=myproject
```

```bash
# MySQL: one server per project
export DJ_HOST=myproject-db.example.com
```

Paths in object storage include the schema name but not the database name, so give each project
its own store `location` (or bucket) as well. Otherwise two projects that each have a schema
named `ephys` write their files into one folder, and garbage collection in one project treats
the other project's files as unused and deletes them. See [Configure Object Storage](configure-storage.md).

!!! version-deprecated "Deprecated in 2.4"
    Separating projects by schema-name prefixes, such as `myproject_subject` and
    `myproject_ephys`, is no longer recommended. Such names still work in 2.4, but from 2.5 the
    documentation no longer covers them. The `database.database_prefix` setting
    (`DJ_DATABASE_PREFIX`), deprecated since 2.2.1 and not applied to schema names, is removed
    in 2.5. To move a project off prefixes, see
    [Move a Project Off Schema-Name Prefixes](migrate-from-schema-prefixes.md).

## Environment-Based Configuration

Use different configurations for development, staging, and production.

### Configuration Hierarchy

DataJoint loads settings in priority order:

1. **Environment variables** (highest priority)
2. **Config file** (`datajoint.json`)
3. **Secrets directory** (`.secrets/`)
4. **Defaults** (lowest priority)

An environment variable takes precedence over `datajoint.json` for every setting that has one, so one committed `datajoint.json` can serve every environment, with the production values set in the environment. The [Configuration Reference](../reference/configuration.md) names each setting's variable.

!!! version-changed "Changed in 2.3.7"
    Before 2.3.7, a value in `datajoint.json` replaced the environment variable for some settings,
    among them `database.reconnect` (`DJ_RECONNECT`), `database.use_tls` (`DJ_USE_TLS`), `safemode`
    (`DJ_SAFEMODE`) and the jobs settings (`DJ_JOBS_*`). A deployment that relied on the file to
    override one of these variables should unset the variable.

### Development Setup

**datajoint.json** (committed):
```json
{
  "database": {
    "host": "localhost",
    "create_tables": true
  }
}
```

**.secrets/database.user**:
```
dev_user
```

### Production Setup

Override via environment:

```bash
# Production database
export DJ_HOST=prod-db.example.com
export DJ_USER=prod_user
export DJ_PASS=prod_password

# Production mode
export DJ_CREATE_TABLES=false

# Disable interactive prompts
export DJ_SAFEMODE=false
```

### Docker/Kubernetes Example

DataJoint automatically loads credentials from `/run/secrets/datajoint/` when that directory exists (standard Docker/Kubernetes secrets mount point).

```yaml
# docker-compose.yaml
services:
  worker:
    image: my-pipeline:latest
    environment:
      - DJ_HOST=db.example.com
      - DJ_CREATE_TABLES=false
    volumes:
      # Mount secrets directory
      - type: bind
        source: ./secrets
        target: /run/secrets/datajoint
        read_only: true
```

Create the secrets directory with credential files:

```bash
mkdir -p secrets
echo "prod_user" > secrets/database.user
echo "prod_password" > secrets/database.password
chmod 600 secrets/*
```

For Kubernetes, use a Secret mounted to `/run/secrets/datajoint/`:

```yaml
# kubernetes deployment
spec:
  containers:
    - name: worker
      volumeMounts:
        - name: dj-secrets
          mountPath: /run/secrets/datajoint
          readOnly: true
  volumes:
    - name: dj-secrets
      secret:
        secretName: datajoint-credentials
```

## Complete Production Configuration

### datajoint.json (committed)

```json
{
  "database": {
    "host": "localhost",
    "port": 3306
  },
  "stores": {
    "default": "main",
    "main": {
      "protocol": "s3",
      "endpoint": "s3.amazonaws.com",
      "bucket": "my-org-data",
      "location": "myproject"
    }
  }
}
```

### Production Environment Variables

```bash
# Database
export DJ_HOST=prod-mysql.example.com   # the project's own server
export DJ_USER=prod_service
export DJ_PASS=<from-secret-manager>

# Production behavior
export DJ_CREATE_TABLES=false
export DJ_SAFEMODE=false

# Logging
export DJ_LOG_LEVEL=WARNING

# Optional (new in 2.3.7): refuse a compressed blob that would expand beyond 2 GiB
export DJ_BLOB_MAX_DECOMPRESSED_SIZE=2147483648
```

`DJ_LOG_LEVEL` can also be set as `loglevel` in `datajoint.json`; from 2.3.7, that value applies from import on. `DJ_BLOB_MAX_DECOMPRESSED_SIZE` bounds the memory that one blob can take when the pipeline reads blobs written by others; see [Blob Settings](../reference/configuration.md#blob-settings).

### Verification Script

```python
#!/usr/bin/env python
"""Verify production configuration before deployment."""
import datajoint as dj

def verify_production_config():
    """Check that production settings are correctly applied."""
    errors = []

    # Check create_tables is disabled
    if dj.config.database.create_tables:
        errors.append("create_tables should be False in production")

    # Check not pointing to localhost
    if dj.config.database.host == 'localhost':
        errors.append("database.host is localhost - expected production host")

    if errors:
        for e in errors:
            print(f"ERROR: {e}")
        return False

    print("Production configuration verified")
    return True

if __name__ == '__main__':
    import sys
    sys.exit(0 if verify_production_config() else 1)
```

## Summary

| Setting | Development | Production |
| --------- | ------------- | ------------ |
| `database.create_tables` | `true` | `false` |
| `safemode` | `true` | `false` (automated) |
| `loglevel` | `DEBUG` | `WARNING` |

## See Also

- [Manage Pipeline Project](manage-pipeline-project.md) — Project organization
- [Move a Project Off Schema-Name Prefixes](migrate-from-schema-prefixes.md) — Migration to a database or server per project
- [Configuration Reference](../reference/configuration.md/) — All settings
- [Manage Secrets](manage-secrets.md) — Credential management
