# Upstream Trace: `Table.trace` and `self.upstream` — Specification

This document specifies two interlocking features that give DataJoint a first-class **upstream read surface** — a way to query, from any set of rows, the exact ancestor rows they were derived from:

1. **`Table.trace()`** — the upstream mirror of `Table.cascade()`; selects every row the seed's rows depend on. It is the shorthand for `dj.Diagram.expand(seed, "up")` on a table or a restricted table.
2. **`self.upstream`** — a property on `AutoPopulate` tables that exposes the trace for the current `key` during `make()` execution.

The two are designed as a unit. `trace` is the underlying graph operation; `self.upstream` is the ergonomic surface for `make()`. Together they make the "read from declared upstream" convention easy to follow and to inspect — which is what makes a `make()` reproducible and statically verifiable (see the [make() reproducibility contract](autopopulate.md#43-the-make-reproducibility-contract)).

!!! version-added "New in DataJoint 2.3"
    Introduced together. Existing code that does not use these features is unaffected.

`seed.trace(part_integrity="cascade", max_steps=None)` equals `dj.Diagram.expand(seed, "up", part_integrity=part_integrity, max_steps=max_steps)`. The rows it selects are defined once, in the [Diagram specification](diagram.md#closures); this page specifies the upstream-specific behavior and the `self.upstream` surface. For the downstream case, see the [Cascade Specification](cascade.md). For `make()` itself, see the [AutoPopulate Specification](autopopulate.md).

## Why this exists

A computed row's reproducibility rests on the convention that `make(self, key)` reads only from its declared upstream dependencies. Making that convention easy to follow — and its result easy to inspect — requires two pieces working together:

1. A way to **construct** the upstream view as a query object: `Table.trace()`, or `dj.Diagram.expand(seed, "up")`.
2. A way to **expose** that view ergonomically inside `make()` so users naturally do the right thing: `self.upstream`.

Without (1), downstream tools that need row-level lineage (data-lineage viewers, CDC publishers, audit logs) have to reimplement the foreign-key walk themselves — repeatedly, with subtly different bugs. Without (2), even users who follow the convention write awkward boilerplate (`(Upstream & key).fetch1(...)` everywhere).

## Concepts

### Trace as the upstream mirror of cascade

`Table.cascade()` walks **downstream** from a restricted seed and answers *"what is affected if these rows are deleted?"* `Table.trace()` walks **upstream** and answers *"what contributed to these rows?"* They are the two directions of one traversal, `expand`, over the same dependency graph and the same rules:

| Method | `expand` direction | Rows | Question answered |
|---|---|---|---|
| `(T & c).cascade()` | `down` | `D(S)` | What's affected if these rows are deleted? |
| `(T & c).trace()` | `up` | `U(S)` | What contributed to these rows? |

`U(S)` is the upward closure of the seed rows `S`: the smallest set of rows that contains `S` and, with each of its rows, the rows it references through a foreign key and its whole entity instance (a master row with its part rows). It stands on its own: every foreign key of its rows resolves inside it, and every entity instance in it is whole ([T5](diagram.md#derived-results)).

The two directions are exact mirrors ([T3](diagram.md#derived-results)): a row `y` depends on a row `x` exactly when deleting `x` would delete `y`. Paths combine by union: an ancestor contributes if it is reachable through *any* foreign-key path.

### The rules upstream

`trace` crosses each foreign key upward by **restriction**: the parent is restricted to the rows referenced by at least one restricted child row, `key(parent) IN (SELECT fk FROM child WHERE r)`, with renamed attributes mapped back through the foreign key's `attr_map`. A condition on the child is never passed to the parent, because it describes child rows, and no upward term simplifies to `True`: from a child that holds all rows, the parent is restricted to the rows some child row references ([R1, up](diagram.md#up-from-a-child-to-a-parent)). A child row whose foreign key has a NULL column references nothing through it. To keep the subqueries shallow, an ancestor reached along foreign keys in primary keys reads its key straight from the table that the first upward term reads, skipping the tables in between; a step through a foreign key with a secondary attribute reads from the table it starts from. The first step up from a seed condition, or from a part completed by re-expansion, reads from that table, and a skip after a nullable foreign key also requires the key it reads to be fully set ([R1, up](diagram.md#up-from-a-child-to-a-parent)).

The master lift ([R2](diagram.md#r2-the-master-lift)) applies upward as it does downward: a part row brings its master and the master's other part rows, and a master row brings its part rows. Parallel foreign keys are each crossed on their own. Every foreign key inside a group stays inside one entity instance, so each group takes one pass ([parts and entity instances](diagram.md#parts-and-entity-instances)).

This is `part_integrity="cascade"`, the default of `trace()`. With `"ignore"`, a trace follows foreign keys only and holds `U1(S)`: a master row it reaches comes without the part rows it does not reach by foreign keys, and the trace [warns](diagram.md#the-ignore-warning) when it holds such a master row. With `"enforce"`, it follows foreign keys only and raises `DataJointError` if it holds a master row without all of its part rows; a part row always brings its master, through its chain of required foreign keys, so that is the only split it can find ([`part_integrity` in each direction](diagram.md#part_integrity-in-each-direction)). Most traces that pass through a master with parts would raise with `"enforce"`, which is why `"cascade"` is the default.

### The `make()` read/write boundary

DataJoint's `make(self, key)` convention has always been:

```
Read from self's declared upstream dependencies; write to self (and its Parts).
```

This is the **read/write boundary**: data flows in from declared ancestors and out to the target table and its Parts. Anything that crosses this boundary in another direction undermines reproducibility — a `fetch` from an undeclared table makes that dependency invisible to the foreign-key graph; an `insert` into another table sneaks rows past it, unless it adds new rows to an entry table and records their origin (see [Writing to Entry Tables from make()](../../explanation/writing-to-entry-tables.md)). (The full rule set is the [make() reproducibility contract](autopopulate.md#43-the-make-reproducibility-contract).)

`self.upstream` makes the read side of this boundary the path of least resistance:

- **`self.upstream`** is the recommended read channel. Reading through it keeps every dependency visible to the foreign-key graph: `self.upstream[T]` returns `T` restricted to its rows upstream of the current `key`'s primary-key parents, and `self.upstream[T, key]` the rows among those `make()` may read so far that match `key` ([`self.upstream`](diagram.md#selfupstream)).
- **`self`** (and its Parts) is the write target.

## 1. `Table.trace()` {#1-tabletrace}

### Signature

```python
class Table:
    def trace(self, part_integrity: str = "cascade", max_steps: int | None = None) -> Diagram:
        return Diagram.expand(self, "up", part_integrity=part_integrity, max_steps=max_steps)
```

| Parameter | Type | Description |
|---|---|---|
| `self` | Table or restricted table | The seed: a table, which is `T & True`, or a restricted table (see [Seeds](diagram.md#seeds)). `trace()` is a method of `Table`, so only tables and restricted tables have it: `T & c` is still an instance of `T`'s class, while a projection, join, aggregation, union, or `dj.U` expression has no `trace()`. To trace from a diagram, call `dj.Diagram.expand(d, "up")`. |
| `part_integrity` | `str` | `"cascade"` (default), `"enforce"`, or `"ignore"`; see [`part_integrity` in each direction](diagram.md#part_integrity-in-each-direction). Any other value raises `ValueError`. |
| `max_steps` | `int` or `None` | `None` (default) for the whole closure; an integer bounds the number of foreign keys followed ([Bounded expansions](diagram.md#bounded-expansions-max_steps)). A bounded trace is not closed upward. |

Returns the `Diagram` that `dj.Diagram.expand(self, "up", part_integrity=part_integrity, max_steps=max_steps)` builds. The rest of this page describes the default, `"cascade"`. Like every diagram, it keeps no direction once built. Its nodes are the seed's table and every table reachable upward from it, across all loaded schemas, including the parts of every master reached. Each node holds that table's rows in `U(S)`, possibly none.

### Behavior

1. Load the dependency graph via `connection.dependencies.load_all_upstream()`, the upstream analog of `load_all_downstream` ([#1423](https://github.com/datajoint/datajoint-python/issues/1423)). It discovers every schema reachable through foreign keys from the seed's schema, including schemas the current process has not activated.
2. Compute `U(S)` in one pass over the tables in reverse topological order: each table is restricted by its seed and by the restricted rows of its children; each master-part group by the masters its members reach, after which each part takes all part rows of those masters ([Computation](diagram.md#computation)).
3. Keep the seed's table and the tables reachable upward, with groups taken whole. Descendants of the seed and unrelated tables are not included.

The trace stays symbolic: no rows are read until a node is indexed, counted, or fetched. The exception is the keys of a `dj.Top` seed, which are read while the trace is built.

!!! version-changed "Changed in 2.4"
    `Diagram.trace()` is removed; calling it raises `DataJointError` naming `dj.Diagram.expand(seed, "up", ...)` ([Removed in 2.4](diagram.md#removed-in-24-diagramcascade-and-diagramtrace)). `Table.trace()` is new, the shorthand for it on a table or a restricted table, and takes `part_integrity` and `max_steps`. Through 2.3.7, `Diagram.trace(table_expr)` took only the seed.

    A trace includes all parts of every master it reaches, and the ancestors of those parts ([#1481](https://github.com/datajoint/datajoint-python/issues/1481)). In 2.3 it included a part only if the part lay on a foreign-key path to the seed. Upward crossings are always restrictions; 2.3 copied some conditions upward, which is correct only for keys of existing child rows.

### Indexing: `trace[T]`

The primary user-facing operation. Returns the table pre-restricted to its rows in the trace. For a class, the result is an instance of that class, so its methods and part-table attributes keep working.

!!! version-changed "Changed in 2.4"
    A class key returns an instance of the user's class, `T() & condition`. Through 2.3.7, it returned a `FreeTable`.

```python
trace = (MyChild & key).trace()
session = trace[Session]              # QueryExpression: Session restricted to the rows MyChild & key depends on
session.fetch1("session_date")
trace[ExtractTraces].to_arrays("trace")
```

The argument may be:

- **A Table subclass** (e.g. `Session`) — convenient when the class is in scope.
- **A string** giving a table's fully-qualified or class name (e.g. `"experiment.Session"` or `"Session"`) — for when it isn't. The result is the user's class when the name resolves to one, and otherwise a `FreeTable`.

In both cases the result is a full `QueryExpression`, so every query operator and the fetch API apply.

Requesting a table that is not a node of the trace raises `DataJointError`. A node with zero rows, such as a part of an ancestor master that has no rows for this seed, returns an empty expression.

### Other methods

| Method | Behavior |
|---|---|
| `trace.counts()` | `dict[str, int]` mapping each node's full table name (e.g. `` `imaging`.`subject` ``) to its row count. Includes the seed. Mirror of `cascade.counts()`. Counts all nodes in one transaction, against one snapshot; inside a transaction that is already open, such as in `make()`, it reads in that transaction ([`counts()`](diagram.md#counts)). From 2.4; through 2.3.7, one query per node, with no transaction of its own. |
| `iter(trace)` | Iterate over pre-restricted `FreeTable`s in topological order (parents first). |
| `trace.prune()` | Remove every node that holds no rows, except a master one of whose parts holds rows (from 2.4; through 2.3.7 it raised on traces). The result is not closed upward, even when nothing is removed ([`prune()`](diagram.md#prune)). |
| `trace.remove(X)` | Take the whole master-part groups of the tables of `X`, a table, a schema, a module, or another diagram, out of the diagram; they hold no rows and are not drawn. No data is deleted. The result is not closed upward; for a `remove()` that removes nothing, see [`remove()`](diagram.md#remove). New in 2.4. |
| `trace1 + trace2` | The union of their rows, table by table: the trace of both seeds ([T2](diagram.md#derived-results)). Any two diagrams combine this way ([Union and intersection](diagram.md#union-and-intersection)). Through 2.3.7, the right operand's rows were dropped. |
| `trace1 * trace2` | The intersection of their rows, table by table, over the tables both reach: the rows both seeds depend on. Through 2.3.7, the right operand's rows were dropped. |
| `trace1 - trace2` | The difference of their rows, table by table ([Difference](diagram.md#difference)). Through 2.3.7, it removed every table of `trace2`, whatever rows it held. |
| `cascade - trace` | What depends on the cascade's seed, except what the trace's seed depends on. A trace is [closed upward](diagram.md#closed-upward), so this difference is closed downward and can be deleted: no row that stays references a deleted one ([T10](diagram.md#derived-results)). |
| `trace.delete()` | Raises `DataJointError`: a trace is not [closed downward](diagram.md#closed-downward), so it cannot be deleted. |

All `QueryExpression` operators (`join`, `aggr`, `proj`, `restrict`, `&`, `*`) work on the values returned by `trace[T]`. The trace is a *view* into the graph; the returned `QueryExpression`s are first-class.

### Examples

```python
import datajoint as dj

schema = dj.Schema("imaging")

@schema
class Subject(dj.Entry):
    definition = """
    subject_id : int32
    """

@schema
class Session(dj.Entry):
    definition = """
    -> Subject
    session_id : int32
    ---
    session_date : date
    """

@schema
class Scan(dj.Ingest):
    definition = """
    -> Session
    scan_id : int32
    """

@schema
class ExtractTraces(dj.Compute):
    definition = """
    -> Scan
    ---
    trace : float64
    """

@schema
class Summary(dj.Compute):
    definition = """
    -> ExtractTraces
    ---
    summary_stat : float64
    """
```

Given a populated `Summary` row, the trace reaches every ancestor:

```python
key = {"subject_id": 1, "session_id": 5, "scan_id": 2}
trace = (Summary & key).trace()

trace[Subject].fetch1("subject_id")           # 1
trace[Session].fetch1("session_date")         # date of session 5
trace[Scan].fetch1("scan_id")                 # 2
trace[ExtractTraces].fetch1("trace")          # the trace that produced this Summary

trace.counts()
# keyed by full table name; the seed (Summary) is included alongside its ancestors:
# {'`imaging`.`subject`': 1, '`imaging`.`session`': 1, '`imaging`.`_scan`': 1,
#  '`imaging`.`__extract_traces`': 1, '`imaging`.`__summary`': 1}
```

For a renamed foreign key, the restriction maps the attributes back through `attr_map`, so `trace[Ancestor]` returns the ancestor with its own column names however the seed's columns are named ([S4](traversal-shapes.md#s4-renamed-foreign-key)).

For a **merge table** — a master whose parts each reference a different upstream table — the trace from a downstream row reaches the merge master, its part row, and the upstream table that part names ([G5](traversal-shapes.md#g5-merge-table)):

```python
trace = (Analysis & {"recording_id": 1}).trace()
trace[Recording.Ephys]     # the part row of recording 1
trace[EphysSource]         # the source that produced recording 1
```

## 2. `self.upstream` inside `make()`

### Where it's set

Before invoking `make(self, key)`, the framework records the current key but defers constructing the trace. The trace of `U(S_k)` is built the first time `make()` accesses `self.upstream`, and memoized for the rest of the call; each made reference fixed during the call extends what `self.upstream[T, key]` can read for the rest of the call ([Made references](#made-references)); `make()` implementations that never read `self.upstream` never build it. The key, the memoized trace, and every fix are cleared after `make()` returns (including when it raises).

`make()` may read from the upstream cone of the entire row it inserts, not just of its primary key: the upward closure of every row outside the new entity instance that the new row and its parts reference. Some of those references are known before `make()` runs, through the primary key; the others, the **made references**, `make()` chooses (see [Made references](#made-references) below). The row for `key` does not exist yet while `make()` runs, so `self.upstream` cannot be a trace of `self & key`, which selects nothing. It starts from the rows that the new row will reference through its primary key. Let `S_k` be, for each foreign key `e` in the table's primary key, the parent row `P_e & relabel_e(key)` (the key's values renamed onto `P_e`'s primary key). Then

```
self.upstream = U(S_k) = ⋃ over primary foreign keys e of  (P_e & relabel_e(key)).trace()
```

the upward closure of the parents' rows, which by additivity is the table-by-table union of their traces. It is computed as one `up` plan with several seeds. See [`self.upstream`](diagram.md#selfupstream) in the Diagram specification.

!!! version-changed "Changed in 2.4"
    Through 2.3.7, `self.upstream` was `Diagram.trace(self & key)`: it was built from the foreign keys of the primary key only, and came with the key already applied, because the engine copied the key's condition upward. The 2.4 construction starts from the parent rows directly. It serves the parts of ancestor masters and the tables reached through them ([#1481](https://github.com/datajoint/datajoint-python/issues/1481)), and, as proposed, `self.upstream[T, key]` reads the upstream of each made reference once its value is fixed.

If a row of `S_k` no longer exists when `make()` runs, because another session deleted it after the key was reserved, the key has left the key source. `populate()` skips the job and otherwise ignores it: it records no error job, and does not give the job the `ignore` status. `jobs.refresh()` later removes the reservation as a stale job, since its key is no longer in the key source ([Stale and orphaned jobs](autopopulate.md#124-stale-and-orphaned-jobs)).

Once built, the trace is reused for the remainder of the call. The underlying SQL is not issued until the user fetches: `self.upstream[Session]` builds a `QueryExpression`, and `.fetch1()` on that expression triggers a SELECT. A call with a complete key, `self.upstream[T, key]`, reads when it is made, to find the row or raise. Fetch results are not cached — each `self.upstream[T]` access returns a fresh `QueryExpression`, so reading the same ancestor twice issues two SELECTs.

### What it returns

!!! warning "Proposed, not final"
    The indexing forms below, the rules for made references, and the exception class are a proposal under review. The [Diagram specification](diagram.md#selfupstream) states them exactly.

`self.upstream` has two indexing forms. Both return the table restricted to some of its rows, a `QueryExpression` on which every query operator and every fetch method works (`fetch1`, `fetch`, `to_arrays`, `to_dicts`, `to_pandas`, `keys`). Neither assumes one row.

- **`self.upstream[T]`** returns table `T` restricted to its rows in `U(S_k)`: the rows that the key's primary-key parents depend on. Its rows do not change during the call.
- **`self.upstream[T, key]`** returns the rows of `T` that match `key`, a `dict` such as a fetched row, among the rows the call may read so far: `U(S_k)` and the upstream of every made reference fixed so far ([Made references](#made-references)). When `key` gives a value other than `None` for every attribute of a declared key of `T`, its primary key or a declared unique index, it restricts `T` by that declared key alone and selects at most one row, and if it selects none, the call raises `UpstreamKeyError`, a subclass of `DataJointError` available as `datajoint.errors.UpstreamKeyError`. Any other key restricts as any dict does and can select any number of rows, none included.

An entity instance in `U(S_k)` is whole. If a primary-key parent is a part row, for example `-> Segmentation.Cell`, then `self.upstream[Segmentation.Cell]` returns every cell of that segmentation, not only the referenced one, because the new row depends on the segmentation as a whole. Read the referenced row as `self.upstream[Segmentation.Cell, key]`.

### Allowed table set

`self.upstream[T]` is defined for every table that `U(S_k)` can reach, the upward [node set](diagram.md#the-table-level-node-set) of the parents' tables:

- the tables of the primary-key parents and all their ancestors, reached through foreign keys of any kind, including renamed ones;
- **all parts of every ancestor master**, and the tables reached upward through those parts. A master-part group is one entity: once an ancestor master is in the trace, its whole group comes with it, not only those parts that happen to lie on a foreign-key path to `self`. This is the upstream mirror of `part_integrity="cascade"` treating the group as one.

`self.upstream[T, key]` is defined for those tables, for the tables upstream of every made reference fixed so far, and, with a complete key, for the target table of a made reference. A table in the allowed set can hold zero rows for a key; indexing it without a complete key returns an empty expression. Requesting any other table raises `DataJointError`:

- tables outside the allowed set, as it stands when the request is made;
- `self`'s own table and parts, which `make()` writes. Read nothing from them in `make()`;
- tables reachable only through made references whose values are not fixed yet ([Made references](#made-references)). The error names the references; the result is not an empty expression.

### Made references

The **made references** are the rows outside the new entity instance that the new row and its parts reference other than through the primary key: the targets of `self`'s secondary foreign keys, and of its parts' foreign keys to tables outside the group, a part's primary foreign keys beyond its master included. `make()` chooses their values, so they are not known before it runs. The rows `make()` may read are the upstream cone of the whole row:

```
cone = U(S_k) ∪ U(made references)
```

A made reference is fixed in one of three ways ([Fixing a made reference](diagram.md#fixing-a-made-reference)):

1. **Fetched by declared key.** `self.upstream[Model, {"model_id": model_id}]`, for the target table `Model` of a made reference and a complete key, reads that row of `Model` and adds its upstream to what the call may read. The row is stored as the reference's value. If no row matches, the call raises `UpstreamKeyError`; for a nullable reference, `make()` may store `NULL` instead, and the stored `NULL` records the miss.
2. **Computed or copied.** `make()` computes the value, or copies it from a row already read, and stores it without reading the row it names; the foreign key checks it at insert. To read above it, `make()` fetches it by declared key.
3. **Chosen among readable rows.** `make()` chooses the referenced row among the rows it may already read, such as a part row of an upstream master, or stores `NULL` when none qualifies.

Searching a table outside what the call may read to choose a reference, such as a restriction that picks the best match, an ordering with a limit, or a test that nothing matches, is not a fetch by declared key, and `self.upstream` refuses it.

For example, with these tables, `Fit`'s primary key references `Params`, and its secondary foreign key to `Model` is a made reference. `Model` has parts, one row per layer:

```python
@schema
class Architecture(dj.Lookup):
    definition = """
    arch_id : int32
    ---
    activation : varchar(16)
    """

@schema
class Model(dj.Lookup):
    definition = """
    model_id : int32
    ---
    -> Architecture
    """

    class Layer(dj.Part):
        definition = """
        -> master
        layer_id : int16
        ---
        weights : <blob>
        """

@schema
class Params(dj.Lookup):
    definition = """
    params_id : int32
    ---
    model_id : int32         # the model these parameters are for (not a foreign key)
    learning_rate : float64
    """

@schema
class Fit(dj.Compute):
    definition = """
    -> Params
    ---
    -> Model
    score : float64
    """

    def make(self, key):
        params = self.upstream[Params].fetch1()           # a primary-key parent: in U(S_k)
        # Model is a made reference: fetch it by its primary key, taken from a row already read
        model = self.upstream[Model, params].fetch1()
        # Model's parts and its parents are readable now, with a key
        weights = self.upstream[Model.Layer, model].to_arrays("weights", order_by="layer_id")
        activation = self.upstream[Architecture, model].fetch1("activation")
        score = evaluate(weights, activation, params["learning_rate"])  # evaluate() stands for the computation
        self.insert1({**key, "model_id": model["model_id"], "score": score})
```

`self.upstream[Model, params]` restricts `Model` by the attributes of `params` that are attributes of `Model`, here `model_id`, which is `Model`'s primary key, so it is a fetch by declared key. `self.upstream[Model.Layer, model]` names only `model_id`, which is not a complete key of `Model.Layer`, so it reads every layer of that model. Before the fetch of `Model`, both `self.upstream[Model.Layer, ...]` and `self.upstream[Architecture, ...]` raise `DataJointError` naming the made reference `Fit -> Model`.

The library does not check the contract at run time; `self.upstream` refuses the reads it can see fall outside the cone. The rules for telling from the code of a `make()` whether it reads within the contract, and the behavior of `self.upstream` in each phase of a tripartite `make()`, are in the [Diagram specification](diagram.md#selfupstream).

### Examples

`self.upstream` is both a convenience and the reproducible-by-construction read channel — the same data is reachable via `(Upstream & key).fetch1(...)`, but reading through `self.upstream` keeps the dependency inside the declared upstream cone:

```python
def make(self, key):
    # All upstream reads pre-restricted to the current key
    session_date = self.upstream[Session].fetch1("session_date")
    traces = self.upstream[ExtractTraces].to_arrays("trace")
    summary = compute(traces, session_date)
    self.insert1({**key, "summary_stat": summary})
```

Multi-ancestor reads remain natural:

```python
def make(self, key):
    # Aggregate one ancestor restricted by another, all still pre-keyed
    counts = self.upstream[Session].aggr(
        self.upstream[Scan], n="count(scan_id)"
    ).fetch("n", as_dict=True)
    ...
```

Part tables of ancestors are accessible:

```python
def make(self, key):
    # If an ancestor has Parts, they appear in the trace too
    annotations = self.upstream[Session.Annotation].fetch(as_dict=True)
    ...
```

The `key` argument to `make()` — and any `make_kwargs` optionally forwarded through `populate(..., make_kwargs=...)` — are unaffected. Existing `make()` implementations that never reference `self.upstream` behave identically to today.

## Integration: trace and upstream together

The two features compose into a single upstream read surface:

1. `Table.trace()` and `dj.Diagram.expand(seed, "up")` define the upstream view as a first-class query object.
2. `self.upstream` exposes the per-`key` slice of that view inside `make()`.

End-to-end:

```python
import datajoint as dj

@schema
class Spectrum(dj.Compute):
    definition = """
    -> Recording
    ---
    spectrum : <blob>
    """

    class Bin(dj.Part):
        definition = """
        -> master
        bin_id : int32
        ---
        energy : float64
        """

    def make(self, key):
        # Reads confined to the declared upstream cone
        rate = self.upstream[Recording].fetch1("sampling_rate")
        samples = self.upstream[Recording].to_arrays("signal")

        # Compute
        spectrum = compute_spectrum(samples, rate)

        # Scoped writes
        self.insert1({**key, "spectrum": spectrum})
        self.Bin.insert([
            {**key, "bin_id": i, "energy": float(e)} for i, e in enumerate(spectrum)
        ])
```

Because every read went through `self.upstream`, every column in `Spectrum.fetch1(key)` derives from data reachable via `(Spectrum & key).trace()` — the row is reproducible from its declared upstream, and downstream tooling (row-level lineage views, CDC publishers, audit logs) can reconstruct its inputs by traversal alone.

## Migration path

Teams adopt the read surface incrementally:

1. **Upgrade to 2.3.** The new APIs are available; existing code is unaffected.
2. **Start using `self.upstream` in new `make()` implementations.** Reads become ergonomic; nothing else changes.
3. **Migrate existing `make()` implementations** as opportunity allows. Replace `(Upstream & key).fetch(...)` with `self.upstream[Upstream].fetch(...)`. No semantic difference — but the read is now visibly confined to the declared upstream.

In 2.4, traces and `self.upstream` also include the parts of ancestor masters and the tables reached through them. Code that relied on `trace[T]` raising for such a table now receives its rows. Code that read a table above a made reference through `self.upstream` now gets an error that names the reference; as proposed under [Made references](#made-references), it fetches the reference by declared key first, and then reads above it with `self.upstream[T, key]`.

## What is not in this specification

- **Checking the `make()` contract.** `trace` and `self.upstream` make the contract easy to follow and to inspect, but the DataJoint Library does not check it at run time: nothing prevents a `make()` from reading tables other than through `self.upstream`. Checking that a `make()` reads only from its declared ancestors and writes only to its target is part of the pipeline's overall QA process, outside the scope of this specification. See the [make() reproducibility contract](autopopulate.md#43-the-make-reproducibility-contract).
- **Row-level lineage metadata in storage**. The features here provide the *graph operation* and the *per-`make()` read surface*; persisting per-row upstream projections (as silver-layer publishing does) is a downstream consumer concern, outside the scope of this specification.

## References

- Source: `src/datajoint/diagram.py` (`Diagram.expand`), `src/datajoint/table.py` (`Table.trace`), `src/datajoint/autopopulate.py` (`AutoPopulate.upstream`). First implemented in [#1471](https://github.com/datajoint/datajoint-python/pull/1471) (trace) and [#1473](https://github.com/datajoint/datajoint-python/pull/1473) (self.upstream).
- Issues: [#1423](https://github.com/datajoint/datajoint-python/issues/1423) (upstream trace), [#1424](https://github.com/datajoint/datajoint-python/issues/1424) (self.upstream), [#1481](https://github.com/datajoint/datajoint-python/issues/1481) (parts of ancestor masters).
- [Diagram Specification](diagram.md#traversal-specification) — the definitions of `U` and the rules it is computed by.
- [Traversal Shape Catalog](traversal-shapes.md) — worked examples, with the rows each trace returns.
- [Cascade Specification](cascade.md) — the downstream case of the same traversal.
- [AutoPopulate Specification](autopopulate.md) — `make()` execution model and the make() reproducibility contract.
- [Entity Integrity](../../explanation/entity-integrity.md) — schema dimensions and foreign-key semantics.
