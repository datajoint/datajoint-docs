# Codec API Specification

This document specifies the DataJoint Codec API for creating custom attribute types.
For the complete type system architecture (core types, built-in codecs, storage modes),
see the [Type System Specification](type-system.md).

## Overview

Codecs define bidirectional conversion between Python objects and database storage.
They enable storing complex data types (graphs, models, custom formats) while
maintaining DataJoint's query capabilities.

```mermaid
flowchart LR
    A["Python Object<br/>(e.g. Graph)"] -- encode --> B["Storage Type<br/>(e.g. bytes)"]
    B -- decode --> A
```

## Two Patterns for Custom Codecs

There are two approaches for creating custom codecs:

| Pattern | When to Use | Base Class |
|---------|-------------|------------|
| **Type Chaining** | Transform Python objects, use existing storage | `dj.Codec` |
| **SchemaCodec Subclassing** | Custom file formats with schema-addressed paths | `dj.SchemaCodec` |

### Pattern 1: Type Chaining (Most Common)

Chain to an existing codec for storage. Your codec transforms objects; the chained codec handles storage.

```python
import datajoint as dj
import networkx as nx

class GraphCodec(dj.Codec):
    """Store NetworkX graphs."""

    name = "graph"  # Use as <graph> in definitions

    def get_dtype(self, is_store: bool) -> str:
        return "<blob>"  # Delegate to blob for serialization

    def encode(self, graph, *, key=None, context=None, store_name=None):
        return {
            'nodes': list(graph.nodes(data=True)),
            'edges': list(graph.edges(data=True)),
        }

    def decode(self, stored, *, key=None, context=None):
        G = nx.Graph()
        G.add_nodes_from(stored['nodes'])
        G.add_edges_from(stored['edges'])
        return G

# Use in table definition
@schema
class Connectivity(dj.Manual):
    definition = '''
    conn_id : int
    ---
    network : <graph>      # in-table storage
    network_ext : <graph@>  # object store
    '''
```

### Pattern 2: SchemaCodec Subclassing (File Formats)

For custom file formats that need schema-addressed storage paths.

```python
import datajoint as dj

class ParquetCodec(dj.SchemaCodec):
    """Store DataFrames as Parquet files."""

    name = "parquet"

    # get_dtype inherited: returns "json", requires @

    def encode(self, df, *, key=None, context=None, store_name=None):
        import io
        schema, table, field, pk = self._extract_context(key, context)
        config = self._codec_config(key, context)
        path, _ = self._build_path(schema, table, field, pk, ext=".parquet", config=config)
        backend = self._get_backend(store_name, config=config)

        buffer = io.BytesIO()
        df.to_parquet(buffer)
        backend.put_buffer(buffer.getvalue(), path)

        return {"path": path, "store": store_name, "shape": list(df.shape)}

    def decode(self, stored, *, key=None, context=None):
        config = self._codec_config(key, context)
        return ParquetRef(stored, self._get_backend(stored.get("store"), config=config))

# Use in table definition (store only)
@schema
class Results(dj.Manual):
    definition = '''
    result_id : int
    ---
    data : <parquet@>
    '''
```

## The Codec Base Class

All custom codecs inherit from `dj.Codec`:

```python
class Codec(ABC):
    """Base class for codec types."""

    name: str | None = None  # Required: unique identifier

    def get_dtype(self, is_store: bool) -> str:
        """Return the storage dtype."""
        raise NotImplementedError

    @abstractmethod
    def encode(self, value, *, key=None, context=None, store_name=None) -> Any:
        """Encode Python value for storage."""
        ...

    @abstractmethod
    def decode(self, stored, *, key=None, context=None) -> Any:
        """Decode stored value back to Python."""
        ...

    def validate(self, value) -> None:
        """Optional: validate value before encoding."""
        pass

    def referenced_paths(self, stored) -> list[tuple[str, str | None]]:
        """Optional: the store paths a stored value references."""
        ...
```

## The SchemaCodec Base Class

For schema-addressed storage (file formats), inherit from `dj.SchemaCodec`:

```python
class SchemaCodec(Codec, register=False):
    """Base class for schema-addressed codecs."""

    def get_dtype(self, is_store: bool) -> str:
        """Store only, returns 'json'."""
        if not is_store:
            raise DataJointError(f"<{self.name}> requires @ (store only)")
        return "json"

    def _extract_context(self, key: dict, context: dict | None = None) -> tuple[str, str, str, dict]:
        """Parse key and context into (schema, table, field, primary_key)."""
        ...

    def _codec_config(self, key: dict = None, context: dict = None):
        """The calling connection's config, or None."""
        ...

    def _build_path(self, schema, table, field, pk, ext=None, store_name=None, config=None) -> tuple[str, str]:
        """Build schema-addressed path: {schema}/{table}/{pk}/{field}{ext}"""
        ...

    def _get_backend(self, store_name: str = None, config=None):
        """Get storage backend by name."""
        ...
```

## Required Components

### 1. The `name` Attribute

The `name` class attribute is a unique identifier used in table definitions with
`<name>` syntax:

```python
class MyCodec(dj.Codec):
    name = "mycodec"  # Use as <mycodec> in definitions
```

Naming conventions:

- Use lowercase with underscores: `spike_train`, `graph_embedding`
- Avoid generic names that might conflict: prefer `lab_model` over `model`
- Names must be unique across all registered codecs

### 2. The `get_dtype()` Method

Returns the underlying storage type. The `is_store` parameter indicates whether
the `@` modifier is present in the table definition:

```python
def get_dtype(self, is_store: bool) -> str:
    """
    Args:
        is_store: True if @ modifier present (e.g., <mycodec@store>)

    Returns:
        - A core type: "bytes", "json", "varchar(N)", "int32", etc.
        - Another codec: "<blob>", "<hash>", etc.

    Raises:
        DataJointError: If store not supported but @ is present
    """
```

Examples:

```python
# Simple: always store as bytes
def get_dtype(self, is_store: bool) -> str:
    return "bytes"

# Different behavior for in-table/store
def get_dtype(self, is_store: bool) -> str:
    return "<hash>" if is_store else "bytes"

# Store-only codec
def get_dtype(self, is_store: bool) -> str:
    if not is_store:
        raise DataJointError("<object> requires @ (store only)")
    return "json"
```

### 3. The `encode()` Method

Converts Python objects to the format expected by `get_dtype()`:

```python
def encode(self, value: Any, *, key: dict | None = None, context: dict | None = None, store_name: str | None = None) -> Any:
    """
    Args:
        value: The Python object to store
        key: Primary key values
        context: schema, table, field, the calling connection's config,
                 and (from 2.4) the calling connection
        store_name: Target store name (for in-store storage)

    Returns:
        Value in the format expected by get_dtype()
    """
```

### 4. The `decode()` Method

Converts stored values back to Python objects:

```python
def decode(self, stored: Any, *, key: dict | None = None, context: dict | None = None) -> Any:
    """
    Args:
        stored: Data retrieved from storage
        key: Primary key values
        context: the calling connection's config, under `config`

    Returns:
        The reconstructed Python object
    """
```

### 5. The `context` Argument

!!! version-added "New in 2.3.4"

`context` carries the facts a codec needs about where it is running, and
one of them matters for correctness:

| Key | Meaning |
|-----|---------|
| `schema` | Database the row belongs to |
| `table` | Table the row belongs to |
| `field` | Attribute being encoded |
| `config` | **The calling connection's configuration** |
| `connection` | The calling connection (new in 2.4) |

On `decode` only `config` is present; `connection` is passed on `encode` only.
The stored metadata already holds the location, so `schema`, `table` and
`field` are not resolved a second time.

Always thread `config` into `_build_path()` and `_get_backend()`. Both fall
back to the global `dj.config` without it, and in a process holding connections
for several users the global one belongs to none of them — so the fallback
resolves a *different store* silently rather than raising. Read it with the
inherited helper, which prefers `context` and needs no `.get()` of your own:

```python
config = self._codec_config(key, context)
```

!!! warning "The pre-2.3.4 form is deprecated"

    Before 2.3.4, `schema`, `table`, `field` and `config` arrived inside `key`
    under `_schema`, `_table`, `_field` and `_config`. DataJoint still populates them, so a codec written
    against that form keeps working — but reading them through
    `_extract_context(key)` raises a `DeprecationWarning`, and **the compatibility
    code is removed in 2.4**.

    Declare `context` in new codecs. Migrating an existing one is two lines:

    ```python
    # before
    def encode(self, value, *, key=None, store_name=None):
        schema, table, field, pk = self._extract_context(key)
        config = (key or {}).get("_config")

    # after
    def encode(self, value, *, key=None, context=None, store_name=None):
        schema, table, field, pk = self._extract_context(key, context)
        config = self._codec_config(key, context)
    ```

!!! version-added "New in 2.4"

    `Table` also passes the calling connection in `context`, under
    `connection`. Writes that may reuse a stored file need it: `put_hash`
    raises without one, `<hash>` raises when `context` names no schema or
    carries no connection, and `<object>` raises for a value given as metadata
    with a `path` when `context` carries no connection. A codec that
    chains to `<hash>`, `<blob@>` or `<attach@>` gets this without any code of
    its own. See [Writing to the Object Store](#writing-to-the-object-store).

### 6. The `validate()` Method (Optional)

Called automatically before `encode()` during INSERT operations:

```python
def validate(self, value: Any) -> None:
    """
    Args:
        value: The value to validate

    Raises:
        TypeError: If the value has an incompatible type
        ValueError: If the value fails domain validation
    """
    if not isinstance(value, ExpectedType):
        raise TypeError(f"Expected ExpectedType, got {type(value).__name__}")
```

### 7. The `referenced_paths()` Method (Optional)

!!! version-added "New in 2.4"

    Garbage collection relies on `referenced_paths()` to tell which store
    files are still in use. See the
    [Garbage Collection Specification](garbage-collection.md).

Garbage collection reads every store-backed column as the raw value stored in
the database, without decoding it or downloading any file, and passes each value
to the column's codec:

```python
def referenced_paths(self, stored: Any) -> list[tuple[str, str | None]]:
    """
    Args:
        stored: The stored value as read from the column: a dict, or
            JSON as a string or as bytes, depending on the backend's driver

    Returns:
        (path, store) for each store file or folder the value references;
        an empty list for NULL

    Raises:
        DataJointError: If the value cannot be parsed
    """
```

The rules:

- Return a `(path, store)` pair for every file or folder the value references.
  A file the method leaves out counts as unreferenced, and collection deletes it
  once the grace period has passed.
- Return nothing for `NULL`.
- Raise for a value the method cannot parse. Collection records the failure as a
  scan error, and then labels and deletes nothing. Returning an empty list
  instead would let collection delete files the value still references.
- A `store` of `None` means the reference covers its path in every store.

**The default.** The base class reads DataJoint's standard store metadata: a
dict, or JSON as a string or as bytes (read as UTF-8), with a string `path` and
an optional `store`. This covers
hash-addressed values (`<hash@>`, `<blob@>`, `<attach@>`), schema-addressed
values (`<object@>`, `<npy@>` and every `SchemaCodec` subclass), and every
codec that chains to one of them. The default raises for a value that is
neither `NULL` nor such metadata. Override the method only when your codec
stores references in another shape, such as several paths in one value:

```python
import json

import datajoint as dj

class MultiPartCodec(dj.SchemaCodec):
    name = "multipart"

    def referenced_paths(self, stored):
        if stored is None:
            return []
        if isinstance(stored, str):
            stored = json.loads(stored)
        try:
            return [(part["path"], stored.get("store")) for part in stored["parts"]]
        except (KeyError, TypeError) as error:
            raise dj.DataJointError(f"<multipart>: cannot read stored value: {error}")
```

**Codecs that are not registered.** When a table uses a codec that the current
process has not registered, DataJoint puts a placeholder in its place. The
placeholder's `referenced_paths()` raises, since the stored format is unknown.
When the column's SQL type can hold store metadata (`json` or `jsonb`),
collection then reports a scan error and changes nothing until the codec's
package is installed. A column of another type cannot reference the store, and
collection skips it.

## Writing to the Object Store

!!! version-added "New in 2.4"

    These rules let garbage collection run safely while inserts are writing to
    the same store. See the
    [Garbage Collection Specification](garbage-collection.md#writes-that-reuse-a-unit).

A codec that writes files to a store follows two rules:

- **Hash-addressed contents go through `put_hash`.** Two rows with the same
  contents share one file, so an insert may reuse a file that collection has
  already labeled as unreferenced. `put_hash` clears that label before it checks
  whether the file exists. A codec that checks for a hash file on its own can
  reuse a labeled file without clearing the label, and collection may then
  delete a file that a new row references. The simplest way to follow this rule
  is to chain to `<hash>`, `<blob@>` or `<attach@>` through `get_dtype()`.
- **Schema-addressed paths come from the library's path builder.** A
  `SchemaCodec` subclass builds its paths with `_build_path()`, which calls
  `build_object_path`. The path embeds the schema name, which tells collection
  which schema's files it is and where its label lives, and a random token drawn
  on every write, so an ordinary insert never reuses an existing path.

## Auto-Registration

Codecs automatically register when their class is defined. No decorator needed:

```python
# This codec is registered automatically when the class is defined
class MyCodec(dj.Codec):
    name = "mycodec"
    # ...
```

### Skipping Registration

For abstract base classes that shouldn't be registered:

```python
class BaseCodec(dj.Codec, register=False):
    """Abstract base - not registered."""
    name = None  # Or omit entirely

class ConcreteCodec(BaseCodec):
    name = "concrete"  # This one IS registered
    # ...
```

### Registration Timing

Codecs are registered at class definition time. Ensure your codec classes are
imported before any table definitions that use them:

```python
# myproject/codecs.py
class GraphCodec(dj.Codec):
    name = "graph"
    ...

# myproject/tables.py
import myproject.codecs  # Ensure codecs are registered

@schema
class Networks(dj.Manual):
    definition = '''
    id : int
    ---
    network : <graph>
    '''
```

## Codec Composition (Chaining)

Codecs can delegate to other codecs by returning `<codec_name>` from `get_dtype()`.
This enables layered functionality:

```python
class CompressedJsonCodec(dj.Codec):
    """Compress JSON data with zlib."""

    name = "zjson"

    def get_dtype(self, is_store: bool) -> str:
        return "<blob>"  # Delegate serialization to blob codec

    def encode(self, value, *, key=None, context=None, store_name=None):
        import json, zlib
        json_bytes = json.dumps(value).encode('utf-8')
        return zlib.compress(json_bytes)

    def decode(self, stored, *, key=None, context=None):
        import json, zlib
        json_bytes = zlib.decompress(stored)
        return json.loads(json_bytes.decode('utf-8'))
```

### How Chaining Works

When DataJoint encounters `<zjson>`:

1. Calls `ZjsonCodec.get_dtype(is_store=False)` → returns `"<blob>"`
2. Calls `BlobCodec.get_dtype(is_store=False)` → returns `"bytes"`
3. Final storage type is `bytes` (LONGBLOB in MySQL)

During INSERT:

1. `ZjsonCodec.encode()` converts Python dict → compressed bytes
2. `BlobCodec.encode()` packs bytes → DJ blob format
3. Stored in database

During FETCH:

1. Read from database
2. `BlobCodec.decode()` unpacks DJ blob → compressed bytes
3. `ZjsonCodec.decode()` decompresses → Python dict

### Built-in Codec Chains

DataJoint's built-in codecs form these chains:

| Codec | Chain | Final Storage |
|-------|-------|---------------|
| `<blob>` | `<blob>` → `bytes` | Inline |
| `<blob@>` | `<blob>` → `<hash>` → `json` | Store (hash-addressed) |
| `<attach>` | `<attach>` → `bytes` | Inline |
| `<attach@>` | `<attach>` → `<hash>` → `json` | Store (hash-addressed) |
| `<hash@>` | `<hash>` → `json` | Store only (hash-addressed) |
| `<object@>` | `<object>` → `json` | Store only (schema-addressed) |
| `<npy@>` | `<npy>` → `json` | Store only (schema-addressed) |
| `<filepath@>` | `<filepath>` → `json` | Store only (external ref) |

### Store Name Propagation

When using object storage (`@`), the store name propagates through the chain:

```python
# Table definition
data : <mycodec@coldstore>

# Resolution:
# 1. MyCodec.get_dtype(is_store=True) → "<blob>"
# 2. BlobCodec.get_dtype(is_store=True) → "<hash>"
# 3. HashCodec.get_dtype(is_store=True) → "json"
# 4. store_name="coldstore" passed to HashCodec.encode()
```

## Plugin System (Entry Points)

Codecs can be distributed as installable packages using Python entry points.

### Package Structure

```
dj-graph-codecs/
├── pyproject.toml
└── src/
    └── dj_graph_codecs/
        ├── __init__.py
        └── codecs.py
```

### pyproject.toml

```toml
[project]
name = "dj-graph-codecs"
version = "1.0.0"
dependencies = ["datajoint>=2.0", "networkx"]

[project.entry-points."datajoint.codecs"]
graph = "dj_graph_codecs.codecs:GraphCodec"
weighted_graph = "dj_graph_codecs.codecs:WeightedGraphCodec"
```

### Codec Implementation

```python
# src/dj_graph_codecs/codecs.py
import datajoint as dj
import networkx as nx

class GraphCodec(dj.Codec):
    name = "graph"

    def get_dtype(self, is_store: bool) -> str:
        return "<blob>"

    def encode(self, graph, *, key=None, context=None, store_name=None):
        return {
            'nodes': list(graph.nodes(data=True)),
            'edges': list(graph.edges(data=True)),
        }

    def decode(self, stored, *, key=None, context=None):
        G = nx.Graph()
        G.add_nodes_from(stored['nodes'])
        G.add_edges_from(stored['edges'])
        return G

class WeightedGraphCodec(dj.Codec):
    name = "weighted_graph"

    def get_dtype(self, is_store: bool) -> str:
        return "<blob>"

    def encode(self, graph, *, key=None, context=None, store_name=None):
        return {
            'nodes': list(graph.nodes(data=True)),
            'edges': [(u, v, d) for u, v, d in graph.edges(data=True)],
        }

    def decode(self, stored, *, key=None, context=None):
        G = nx.Graph()
        G.add_nodes_from(stored['nodes'])
        for u, v, d in stored['edges']:
            G.add_edge(u, v, **d)
        return G
```

### Usage After Installation

```bash
pip install dj-graph-codecs
```

```python
# Codecs are automatically discovered and available
@schema
class Networks(dj.Manual):
    definition = '''
    network_id : int
    ---
    topology : <graph>
    weights : <weighted_graph>
    '''
```

### Entry Point Discovery

DataJoint loads entry points lazily when a codec is first requested:

1. Check explicit registry (codecs defined in current process)
2. Load entry points from `datajoint.codecs` group
3. Also checks legacy `datajoint.types` group for compatibility

## API Reference

### Module Functions

```python
import datajoint as dj

# List all registered codec names
dj.list_codecs()  # Returns: ['blob', 'hash', 'object', 'attach', 'filepath', ...]

# Get a codec instance by name
codec = dj.get_codec("blob")
codec = dj.get_codec("<blob>")  # Angle brackets are optional
codec = dj.get_codec("<blob@store>")  # Store parameter is stripped
```

### Internal Functions (for advanced use)

```python
from datajoint.codecs import (
    is_codec_registered,  # Check if codec exists
    unregister_codec,     # Remove codec (testing only)
    resolve_dtype,        # Resolve codec chain
    parse_type_spec,      # Parse "<name@store>" syntax
)
```

## Built-in Codecs

DataJoint provides these built-in codecs. See the [Type System Specification](type-system.md) for detailed behavior and implementation.

| Codec | Inline | Store | Addressing | Description |
|-------|--------|-------|------------|-------------|
| `<blob>` | `bytes` | `<hash@>` | Hash | DataJoint serialization for Python objects |
| `<attach>` | `bytes` | `<hash@>` | Hash | File attachments with filename preserved |
| `<hash@>` | N/A | `json` | Hash | Hash-addressed storage with MD5 deduplication |
| `<object@>` | N/A | `json` | Schema | Schema-addressed storage for files/folders |
| `<npy@>` | N/A | `json` | Schema | Schema-addressed storage for numpy arrays |
| `<filepath@>` | N/A | `json` | Reference | Reference to existing files in store |

**Addressing schemes:**

- **Hash-addressed**: Path from content hash. Automatic deduplication.
- **Schema-addressed**: Path mirrors database structure. One location per entity.

## Complete Examples

### Example 1: Simple Serialization

```python
import datajoint as dj
import numpy as np

class SpikeTrainCodec(dj.Codec):
    """Efficient storage for sparse spike timing data."""

    name = "spike_train"

    def get_dtype(self, is_store: bool) -> str:
        return "<blob>"

    def validate(self, value):
        if not isinstance(value, np.ndarray):
            raise TypeError("Expected numpy array of spike times")
        if value.ndim != 1:
            raise ValueError("Spike train must be 1-dimensional")
        if len(value) > 1 and not np.all(np.diff(value) >= 0):
            raise ValueError("Spike times must be sorted")

    def encode(self, spike_times, *, key=None, context=None, store_name=None):
        # Store as differences (smaller values, better compression)
        return np.diff(spike_times, prepend=0).astype(np.float32)

    def decode(self, stored, *, key=None, context=None):
        # Reconstruct original spike times
        return np.cumsum(stored).astype(np.float64)
```

### Example 2: In-Store Storage

```python
import datajoint as dj
import pickle

class ModelCodec(dj.Codec):
    """Store ML models with optional in-store storage."""

    name = "model"

    def get_dtype(self, is_store: bool) -> str:
        # Use hash-addressed storage for large models
        return "<hash>" if is_store else "<blob>"

    def encode(self, model, *, key=None, context=None, store_name=None):
        return pickle.dumps(model, protocol=pickle.HIGHEST_PROTOCOL)

    def decode(self, stored, *, key=None, context=None):
        return pickle.loads(stored)

    def validate(self, value):
        # Check that model has required interface
        if not hasattr(value, 'predict'):
            raise TypeError("Model must have a predict() method")
```

Usage:
```python
@schema
class Models(dj.Manual):
    definition = '''
    model_id : int
    ---
    small_model : <model>         # In-table storage
    large_model : <model@>        # In-store (default store)
    archive_model : <model@cold>  # In-store (specific store)
    '''
```

### Example 3: JSON with Schema Validation

```python
import datajoint as dj
import jsonschema

class ConfigCodec(dj.Codec):
    """Store validated JSON configuration."""

    name = "config"

    SCHEMA = {
        "type": "object",
        "properties": {
            "version": {"type": "integer", "minimum": 1},
            "settings": {"type": "object"},
        },
        "required": ["version", "settings"],
    }

    def get_dtype(self, is_store: bool) -> str:
        return "json"

    def validate(self, value):
        jsonschema.validate(value, self.SCHEMA)

    def encode(self, config, *, key=None, context=None, store_name=None):
        return config  # JSON type handles serialization

    def decode(self, stored, *, key=None, context=None):
        return stored
```

### Example 4: Context-Dependent Encoding

```python
import datajoint as dj

class VersionedDataCodec(dj.Codec):
    """Handle different encoding versions based on primary key."""

    name = "versioned"

    def get_dtype(self, is_store: bool) -> str:
        return "<blob>"

    def encode(self, value, *, key=None, context=None, store_name=None):
        version = key.get("schema_version", 1) if key else 1
        if version >= 2:
            return {"v": 2, "data": self._encode_v2(value)}
        return {"v": 1, "data": self._encode_v1(value)}

    def decode(self, stored, *, key=None, context=None):
        version = stored.get("v", 1)
        if version >= 2:
            return self._decode_v2(stored["data"])
        return self._decode_v1(stored["data"])

    def _encode_v1(self, value):
        return value

    def _decode_v1(self, data):
        return data

    def _encode_v2(self, value):
        # New encoding format
        return {"optimized": True, "payload": value}

    def _decode_v2(self, data):
        return data["payload"]
```

### Example 5: External-Only Codec

```python
import datajoint as dj
from pathlib import Path

class ZarrCodec(dj.Codec):
    """Store Zarr arrays in object storage."""

    name = "zarr"

    def get_dtype(self, is_store: bool) -> str:
        if not is_store:
            raise dj.DataJointError("<zarr> requires @ (in-store only)")
        return "<object>"  # Delegate to object storage

    def encode(self, value, *, key=None, context=None, store_name=None):
        import zarr
        import tempfile

        # If already a path, pass through
        if isinstance(value, (str, Path)):
            return str(value)

        # If zarr array, save to temp and return path
        if isinstance(value, zarr.Array):
            tmpdir = tempfile.mkdtemp()
            path = Path(tmpdir) / "data.zarr"
            zarr.save(path, value)
            return str(path)

        raise TypeError(f"Expected zarr.Array or path, got {type(value)}")

    def decode(self, stored, *, key=None, context=None):
        # ObjectCodec returns ObjectRef, use its fsmap for zarr
        import zarr
        return zarr.open(stored.fsmap, mode='r')
```

## Best Practices

### 1. Choose Appropriate Storage Types

| Data Type | Recommended `get_dtype()` |
|-----------|---------------------------|
| Python objects (dicts, arrays) | `"<blob>"` |
| Large binary data | `"<hash>"` (external) |
| Files/folders (Zarr, HDF5) | `"<object>"` (external) |
| Simple JSON-serializable | `"json"` |
| Short strings | `"varchar(N)"` |
| Numeric identifiers | `"int32"`, `"int64"` |

### 2. Handle None Values

Nullable columns may pass `None` to your codec:

```python
def encode(self, value, *, key=None, context=None, store_name=None):
    if value is None:
        return None  # Pass through for nullable columns
    return self._actual_encode(value)

def decode(self, stored, *, key=None, context=None):
    if stored is None:
        return None
    return self._actual_decode(stored)
```

### 3. Test Round-Trips

Always verify that `decode(encode(x)) == x`:

```python
def test_codec_roundtrip():
    codec = MyCodec()

    test_values = [
        {"key": "value"},
        [1, 2, 3],
        np.array([1.0, 2.0]),
    ]

    for original in test_values:
        encoded = codec.encode(original)
        decoded = codec.decode(encoded)
        assert decoded == original or np.array_equal(decoded, original)
```

### 4. Include Validation

Catch errors early with `validate()`:

```python
def validate(self, value):
    if not isinstance(value, ExpectedType):
        raise TypeError(f"Expected ExpectedType, got {type(value).__name__}")

    if not self._is_valid(value):
        raise ValueError("Value fails validation constraints")
```

### 5. Document Expected Formats

Include docstrings explaining input/output formats:

```python
class MyCodec(dj.Codec):
    """
    Store MyType objects.

    Input format (encode):
        MyType instance with attributes: x, y, z

    Storage format:
        Dict with keys: 'x', 'y', 'z'

    Output format (decode):
        MyType instance reconstructed from storage
    """
```

### 6. Consider Versioning

If your encoding format might change:

```python
def encode(self, value, *, key=None, context=None, store_name=None):
    return {
        "_version": 2,
        "_data": self._encode_v2(value),
    }

def decode(self, stored, *, key=None, context=None):
    version = stored.get("_version", 1)
    data = stored.get("_data", stored)

    if version == 1:
        return self._decode_v1(data)
    return self._decode_v2(data)
```

## Error Handling

### Common Errors

| Error | Cause | Solution |
|-------|-------|----------|
| `Unknown codec: <name>` | Codec not registered | Import module defining codec before table definition |
| `Codec <name> already registered` | Duplicate name | Use unique names; check for conflicts |
| `<codec> requires @` | In-store-only codec used without @ | Add `@` or `@store` to attribute type |
| `Circular codec reference` | Codec chain forms a loop | Check `get_dtype()` return values |

### Debugging

```python
# Check what codecs are registered
print(dj.list_codecs())

# Inspect a codec
codec = dj.get_codec("mycodec")
print(f"Name: {codec.name}")
print(f"In-table dtype: {codec.get_dtype(is_store=False)}")
print(f"In-store dtype: {codec.get_dtype(is_store=True)}")

# Resolve full chain
from datajoint.codecs import resolve_dtype
final_type, chain, store = resolve_dtype("<mycodec@store>")
print(f"Final storage type: {final_type}")
print(f"Codec chain: {[c.name for c in chain]}")
print(f"Store: {store}")
```
