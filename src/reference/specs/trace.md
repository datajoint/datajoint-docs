# Upstream Trace: `Table.trace` and `self.upstream` — Specification

This document specifies two features for reading upstream data:

1. **`Table.trace()`** — the upstream mirror of `Table.cascade()`; selects every row the seed's rows depend on. It is the shorthand for `dj.Diagram.expand(seed, "up")` on a table or a restricted table.
2. **`self.upstream`** — a property of auto-populated tables that holds the tables upstream of the table, its **cone**, and builds correct queries against them for a given key: the rows of each one in the upward trace of the rows the key references.

`trace` answers which rows a given set of rows depends on. `self.upstream` answers how a `make()` reaches the rows of an upstream table from its key. Both make the "read from declared upstream" convention easy to follow and to inspect, which is what makes a `make()` reproducible and checkable by reading its code (see the [make() reproducibility contract](autopopulate.md#43-the-make-reproducibility-contract)).

!!! version-added "New in DataJoint 2.3"
    Introduced together. Existing code that does not use these features is unaffected.

`seed.trace(part_integrity="cascade", max_steps=None)` equals `dj.Diagram.expand(seed, "up", part_integrity=part_integrity, max_steps=max_steps)`. The rows it selects are defined once, in the [Diagram specification](diagram.md#closures); this page specifies the upstream-specific behavior and the `self.upstream` surface, which the [Diagram specification](diagram.md#selfupstream) states exactly. For the downstream case, see the [Cascade Specification](cascade.md). For `make()` itself, see the [AutoPopulate Specification](autopopulate.md).

## Why this exists

A computed row's reproducibility rests on the convention that `make(self, key)` reads only from its declared upstream dependencies. Making that convention easy to follow, and its result easy to inspect, requires two pieces:

1. A way to **construct** the upstream view of given rows as a query object: `Table.trace()`, or `dj.Diagram.expand(seed, "up")`.
2. A way to **write** the reads of a `make()` correctly: `self.upstream[X, key]`, which returns the rows of `X` in the upward trace of the rows the key references, instead of restricting `X` by the key directly.

Without (1), downstream tools that need row-level lineage (data-lineage viewers, CDC publishers, audit logs) have to reimplement the foreign-key walk themselves, repeatedly, with subtly different bugs. Without (2), a `make()` restricts upstream tables by its key directly, `(Upstream & key)`, which is wrong whenever the key and the table share no attribute: `Animal & key` selects every animal when the key holds only `session_id` and `Session` references `Animal` through a secondary attribute.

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

- **`self.upstream`** is the recommended read channel. Reading through it keeps every read inside the tables the foreign-key graph declares upstream: `self.upstream[X, key]` returns the rows of `X` in the upward trace of the rows that `key` references through the table's foreign keys and its parts' ([`self.upstream`](diagram.md#selfupstream)).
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

## 2. `self.upstream`

### The cone

`self.upstream` is a property of every auto-populated table `T`. It holds the **cone** of `T`, a set of tables, with no restrictions:

- every table upstream of `T` or of any of `T`'s parts, through any foreign key, in the primary key or among the secondary attributes, renamed or not, transitively;
- with every master in the cone, its whole group, the master and all its parts, and every table upstream of those parts.

`T` and its own parts are not in the cone: `make()` writes them. The cone depends only on the schema, not on a key, so `self.upstream` is built on first access, by loading the schemas upstream of `T`, and works anywhere: inside `make()`, in each phase of a tripartite `make()`, and outside `make()`, for example at the prompt, to try the queries a `make()` will issue. It never checks whether a key or a row lies upstream of anything, and indexing it reads nothing from the database.

!!! version-changed "Changed in 2.4"
    Through 2.3.7, `self.upstream` was `Diagram.trace(self & key)`, available only inside `make()`: built from the foreign keys of the primary key only, with the key already applied, so `self.upstream[T]` returned `T` restricted to the key. From 2.4, `self.upstream` is the cone as a set of tables, secondary dependencies and the parts of upstream masters included, and the key is given with each read. `self.upstream[T]` raises, with a message that names the new form: code that read `self.upstream[T].fetch1(...)` reads `self.upstream[T, key].fetch1(...)`.

### Indexing

`self.upstream[X, key]` returns the rows of `X` in the upward expansion of the rows that `key` names through the foreign keys of `T` and of its parts. The key is required: `self.upstream[X]` raises `DataJointError`.

`X` is a table class, a table object with no restriction, or an attribute name; a restricted table is refused. An attribute name, such as `"session_date"`, names the one table of the cone that declares that attribute itself, rather than inheriting it through a foreign key; the library finds it from the attribute lineage it records ([Semantic Matching](semantic-matching.md)), and, for an attribute without a lineage record, from the foreign keys of each table that has it. When no table of the cone declares the attribute, the call raises `DataJointError` that says so. When more than one does, it raises `DataJointError` that lists them.

The result is an instance of the user's class for `X` when that class can be found, and otherwise a `FreeTable`: a query expression on which every query operator and every fetch method works (`fetch1`, `fetch`, `to_arrays`, `to_dicts`, `to_pandas`, `keys`). It does not assume one row, and does not raise for an empty result; the query is evaluated when it is fetched, and nothing is cached.

Indexing raises `DataJointError` for `T` and its parts, and for a table outside the cone.

### Keyed reads

`key` is a `dict`, usually the key passed to `make()`. It may be extended with values of `T`'s secondary foreign-key attributes or of attributes of `T`'s parts, such as the value `make()` chose for a secondary reference, or narrowed to the attributes of one reference.

`self.upstream[X, key]` takes the rows that `key` names through the foreign keys of `T` and of its parts, and returns the rows of `X` among those rows and the rows they depend on. The foreign keys counted are those of `T`, primary or secondary, renamed or not, and those of its parts other than the ones to `T` and to sibling parts. A foreign key counts only when `key` gives a value other than `None` for every one of its attributes; the others are left out. With `P1, P2, ...` the tables those foreign keys reference and `k1, k2, ...` the values of `key` mapped onto them through each foreign key, renamed references included:

```python
self.upstream[X, key] == (
    dj.Diagram.expand(P1 & k1, "up") + dj.Diagram.expand(P2 & k2, "up") + ...
)[X]
```

The library computes this as one upward expansion of the union of the seeds, which holds the same rows, so every rule of `dj.Diagram.expand` applies unchanged. Entity instances are taken whole: a master row comes with all its part rows, and a part row with its master, so the parts of upstream masters, and the tables that only those parts reference, are read with a key like any other table of the cone. Building the expansion reads no rows.

Errors are structural, and depend only on the schema and on which attributes `key` gives:

- `X` is `T` or one of its parts, or outside the cone;
- `key` gives no foreign key of `T` or of its parts in full: the error names each reference and its attributes;
- `X` is in the cone but not reached from the references `key` gives: the error names the references that would reach it.

An empty result never raises.

**Several routes to one table.** With `-> Session.proj(pre_session="session_id")` and `-> Session.proj(post_session="session_id")`, the key of `make()` gives both references, and `self.upstream[Session, key]` holds both sessions. To read one, pass a key with only the attributes of that reference: `self.upstream[Session, {"pre_session": key["pre_session"]}]`. The same happens whenever two references that `key` gives reach one table by routes that do not carry the same attribute values: a renamed reference to a table that another reference also reaches, as with `-> Session` beside `-> Subject.proj(control_id="subject_id")`, or a direct reference beside a route through a secondary reference, as with `-> Rig` beside `-> Session` when each session references its own rig. Every row of the union is in the row's lineage, and a key narrowed to the attributes of one reference reads that one, such as `{"control_id": key["control_id"]}` for the control. Routes that carry the same attribute values through primary keys, such as a diamond, reach the same rows. When a table above `T` references a table twice, no narrowed key separates the two: restrict the result by a value already read.

The [Diagram specification](diagram.md#keyed-reads) states the definition exactly, and [several routes to one table](diagram.md#several-routes-to-one-table) gives the cases.

### Example

With these tables, `Fit`'s primary key references `Params`, and its secondary foreign key references `Model`, which `make()` chooses. `Model` has parts, one row per layer:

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
        params = self.upstream[Params, key].fetch1()
        # the value make() chooses for its secondary reference to Model
        key_model = {**key, "model_id": params["model_id"]}
        # the model's entity instance is taken whole: every layer of the model
        layers = self.upstream[Model.Layer, key_model]
        weights = layers.to_arrays("weights", order_by="layer_id")
        activation = self.upstream[Architecture, key_model].fetch1("activation")
        score = evaluate(weights, activation, params["learning_rate"])  # evaluate() stands for the computation
        self.insert1({**key, "model_id": params["model_id"], "score": score})
```

`key` gives the reference to `Params`, so `self.upstream[Params, key]` is the row `Params & {"params_id": ...}`. `key_model` gives the reference to `Model` too, so the reads with it expand upward from that parameter row and from `Model & {"model_id": ...}`. The expansion takes the model's entity instance whole, so `self.upstream[Model.Layer, key_model]` is every layer of that model, `Model.Layer & {"model_id": ...}`, although no foreign key leads from `Fit` to `Model.Layer`. `self.upstream[Architecture, key_model]` is the architecture the model references. With `key` alone, `self.upstream[Architecture, key]` raises `DataJointError` naming the reference to `Model` and its attribute `model_id`: `Architecture` is in the cone, but only that reference reaches it.

The library does not check the contract at run time: `self.upstream` builds correct queries, and keeping every read within the cone of the row is the job of the code. The conditions under which the code of a `make()` shows that it does are in the [Diagram specification](diagram.md#reading-within-the-contract).

### More examples

`self.upstream` is both a convenience and the read channel that keeps a `make()` inside its declared upstream. With the tables of section 1:

```python
def make(self, key):
    session_date = self.upstream[Session, key].fetch1("session_date")
    traces = self.upstream[ExtractTraces, key].to_arrays("trace")
    summary = compute(traces, session_date)
    self.insert1({**key, "summary_stat": summary})
```

Queries combine as usual:

```python
def make(self, key):
    counts = self.upstream[Session, key].aggr(
        self.upstream[Scan, key], n="count(scan_id)"
    ).to_dicts()
    ...
```

Part tables of upstream masters, and the tables their parts reference, are read with the key, because entity instances are taken whole:

```python
def make(self, key):
    # the annotations of the session the key names: Session, then its part Annotation
    annotations = self.upstream[Session.Annotation, key].to_dicts()
    # the annotators those annotations reference, reached only through the part
    annotators = self.upstream[Annotator, key].to_dicts()
    ...
```

Here `Annotator` stands for a table that `Session.Annotation` references and that no other table upstream of `T` references.

The `key` argument to `make()`, and any `make_kwargs` forwarded through `populate(..., make_kwargs=...)`, are unaffected. Existing `make()` implementations that never reference `self.upstream` behave as before.

## Integration: trace and upstream together

The two features cover the two directions of reading upstream:

1. `Table.trace()` and `dj.Diagram.expand(seed, "up")` select, from existing rows, the rows they depend on.
2. `self.upstream[X, key]` selects, from the key of a row about to be computed, the rows of `X` that the key reaches.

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
        # Reads follow the foreign keys from Spectrum to Recording
        rate, samples = self.upstream[Recording, key].fetch1("sampling_rate", "signal")

        # Compute
        spectrum = compute_spectrum(samples, rate)

        # Scoped writes
        self.insert1({**key, "spectrum": spectrum})
        self.Bin.insert([
            {**key, "bin_id": i, "energy": float(e)} for i, e in enumerate(spectrum)
        ])
```

Because every read went through `self.upstream[X, key]`, every column in `(Spectrum & key).fetch1()` derives from data reachable via `(Spectrum & key).trace()`: the row is reproducible from its declared upstream, and downstream tooling (row-level lineage views, CDC publishers, audit logs) can reconstruct its inputs by traversal alone.

## Migration path

Teams adopt the read surface incrementally:

1. **Upgrade to 2.3.** The new APIs are available; existing code is unaffected.
2. **Start using `self.upstream` in new `make()` implementations.** Reads become shorter; nothing else changes.
3. **Migrate existing `make()` implementations** as opportunity allows. Replace `(Upstream & key).fetch(...)` with `self.upstream[Upstream, key].fetch(...)`. Where the key and the table share the attributes, the result is the same; where they do not, `self.upstream` follows the foreign keys and returns the rows the key reaches, where `Upstream & key` returned every row.

In 2.4, traces include the parts of ancestor masters and the tables reached through them, and code that relied on `trace[T]` raising for such a table now receives its rows. `self.upstream[T]` raises: code written for 2.3 as `self.upstream[T]` adds the key, `self.upstream[T, key]`.

## What is not in this specification

- **Checking the `make()` contract.** `trace` and `self.upstream` make the contract easy to follow and to inspect, but the DataJoint Library does not check it at run time: nothing prevents a `make()` from reading tables other than through `self.upstream`. Checking that a `make()` reads only from its declared ancestors and writes only to its target is part of the pipeline's overall QA process, outside the scope of this specification. See the [make() reproducibility contract](autopopulate.md#43-the-make-reproducibility-contract).
- **Row-level lineage metadata in storage**. The features here provide the *graph operation* and the *per-`make()` read surface*; persisting per-row upstream projections (as silver-layer publishing does) is a downstream consumer concern, outside the scope of this specification.

## References

- Source: `src/datajoint/diagram.py` (`Diagram.expand`), `src/datajoint/table.py` (`Table.trace`), `src/datajoint/autopopulate.py` (`AutoPopulate.upstream`), `src/datajoint/upstream.py` (the cone and its keyed reads). First implemented in [#1471](https://github.com/datajoint/datajoint-python/pull/1471) (trace) and [#1473](https://github.com/datajoint/datajoint-python/pull/1473) (self.upstream).
- Issues: [#1423](https://github.com/datajoint/datajoint-python/issues/1423) (upstream trace), [#1424](https://github.com/datajoint/datajoint-python/issues/1424) (self.upstream), [#1481](https://github.com/datajoint/datajoint-python/issues/1481) (parts of ancestor masters).
- [Diagram Specification](diagram.md#traversal-specification) — the definitions of `U` and the rules it is computed by.
- [Traversal Shape Catalog](traversal-shapes.md) — worked examples, with the rows each trace returns.
- [Cascade Specification](cascade.md) — the downstream case of the same traversal.
- [AutoPopulate Specification](autopopulate.md) — `make()` execution model and the make() reproducibility contract.
- [Entity Integrity](../../explanation/entity-integrity.md) — schema dimensions and foreign-key semantics.
