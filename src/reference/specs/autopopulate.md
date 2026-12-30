# AutoPopulate Specification

## Overview

AutoPopulate is DataJoint's mechanism for automated computation. Tables that inherit from `dj.Computed` or `dj.Imported` automatically populate themselves by executing a `make()` method for each entry defined by their dependencies.

This specification covers:

- The populate process and key source calculation
- `key_scope`, which narrows the key source
- Transaction management and atomicity
- The `make()` method and tripartite pattern
- Part tables in computed results
- Distributed computing with job reservation

---

## 1. Auto-Populated Tables

### 1.1 Table Types

| Type | Base Class | Purpose |
|------|------------|---------|
| Computed | `dj.Computed` | Results derived from other DataJoint tables |
| Imported | `dj.Imported` | Data ingested from external sources (files, instruments) |

Both types share the same AutoPopulate mechanism. The distinction is semantic—`Imported` indicates external data sources while `Computed` indicates derivation from existing tables.

### 1.2 Basic Structure

```python
@schema
class FilteredImage(dj.Computed):
    definition = """
    -> RawImage
    ---
    filtered : <blob>
    """

    def make(self, key):
        # Fetch source data
        raw = (RawImage & key).fetch1('image')

        # Compute result
        filtered = apply_filter(raw)

        # Insert result
        self.insert1({**key, 'filtered': filtered})
```

### 1.3 Primary Key Constraint

Auto-populated tables must have primary keys composed entirely of foreign key references:

```python
# Correct: all PK attributes from foreign keys
@schema
class Analysis(dj.Computed):
    definition = """
    -> Session
    -> AnalysisMethod
    ---
    result : float64
    """

# Error: non-FK primary key attribute
@schema
class Analysis(dj.Computed):
    definition = """
    -> Session
    method : varchar(32)   # Not allowed - use FK to lookup table
    ---
    result : float64
    """
```

**Rationale:** This ensures each computed entry is uniquely determined by its upstream dependencies, enabling automatic key source calculation and precise job tracking.

---

## 2. Key Source Calculation

### 2.1 Definition

The `key_source` property defines which entries should exist in the table—the complete set of primary keys that `make()` should be called with. It is the default key source, narrowed by the table's `key_scope` if one is declared:

```python
key_source = default_key_source & key_scope
```

- The **default key source** is the join of the primary keys of the tables that the primary key references. It follows from the table definition alone ([Section 2.2](#22-default-key-source)).
- The **key scope** is an optional restriction of it, declared in the class ([Section 2.3](#23-key-scope)).

The table's **grain**—the combination of dimensions at which the computation is done—is its primary key. `make()` runs once per key. A `key_scope` selects which keys are computed and never changes the grain.

### 2.2 Default Key Source

<a id="22-automatic-key-source"></a>

The default key source is the set of all primary keys that the table's foreign keys allow. DataJoint derives it from the table definition:

1. Take the foreign keys in the primary key, above the `---` line. The tables they reference are the **primary parents**.
2. Project each primary parent to its primary key, renamed as in the foreign key: `Parent.proj()`.
3. Join these projections.

For example:

```python
@schema
class QualityAnalysis(dj.Computed):
    definition = """
    -> Session
    -> Method
    ---
    score : float64
    -> Rater
    """
```

The primary parents are `Session` and `Method`, so the default key source is:

```python
Session.proj() * Method.proj()
```

`Rater` is referenced below the `---` line and is not part of it.

| Foreign keys in the primary key | Default key source | Keys |
|---------------------------------|--------------------|------|
| `-> Session` | `Session.proj()` | Every session |
| `-> Session`<br>`-> Method` | `Session.proj() * Method.proj()` | Every session with every method |
| `-> Session`<br>`-> Probe` | `Session.proj() * Probe.proj()` | If both keys contain `subject_id`: every session with every probe of the same subject |
| `-> Session.proj(source_id='session_id')` | `Session.proj(source_id='session_id')` | Every session, under the new name |

The default key source has these properties:

- **It has only key attributes.** Its attributes are exactly the primary key of the table. Secondary attributes of the parents, such as the quality of a session, are not in it.
- **It follows the data.** It is a query, not a stored list. Adding a session or a method adds keys.
- **It includes computed keys.** Its contents do not depend on the rows already in the table. The keys still to be computed are the difference ([Section 2.4](#24-pending-entries)).

### 2.3 Key Scope

<a id="23-custom-key-source"></a>

!!! version-added "New in 2.4"
    `key_scope` replaces overriding `key_source`, which is deprecated ([Section 2.5](#25-overriding-key_source-deprecated)).

Declare `key_scope` to compute only some of the default keys. It contains only the restriction, that is, what goes to the right of `&`:

```python
@schema
class QualityAnalysis(dj.Computed):
    definition = """
    -> Session
    -> Method
    ---
    score : float64
    """

    # Only sessions marked as 'good'
    key_scope = Session & "quality = 'good'"

    def make(self, key):
        ...
```

The key source is then:

```python
(Session.proj() * Method.proj()) & (Session & "quality = 'good'")
```

These are the keys whose session is among the good sessions, with every method. The scope names `Session` because `quality` is an attribute of `Session` and not of the default key source. A condition on a key attribute needs no table:

```python
key_scope = "method_name != 'deprecated'"
```

To restrict several parents, list the conditions in a `dj.AndList`:

```python
key_scope = dj.AndList([
    Session & "quality = 'good'",
    Method & "method_name != 'deprecated'",
])
```

Each item restricts the key source on its own. Prefer the list to a join of the parents, such as `(Session & ...) * (Method & ...)`. A join also matches the parents to each other on the secondary attributes they share. If both reference `Rater` below the `---` line, the join keeps only the pairs with the same rater. If both have an unrelated attribute of the same name, such as `note`, the join raises an error.

`key_scope` is part of the class, not of the table definition. Changing it does not alter the table. The default, `None`, means no restriction.

#### What a scope can be

A scope is a restriction of the default key source and follows the rules of the [restriction operator](query-algebra.md):

| Scope | Keys computed | Example |
|-------|---------------|---------|
| Table or query | Keys with a matching row | `Session & "quality = 'good'"` |
| String | Keys that satisfy a condition on key attributes | `"method_name != 'deprecated'"` |
| Mapping | Keys with the given values of key attributes | `{"method_name": "fast"}` |
| `dj.Not(scope)` | Keys that the scope does not select | `dj.Not(ExcludedSession)` |
| `dj.AndList([...])` | Keys selected by every item | `dj.AndList([Recording, dj.Not(ExcludedSession)])` |
| List | Keys selected by at least one item | `[{"method_name": "fast"}, {"method_name": "robust"}]` |

For example, to compute only sessions with at least 100 trials:

```python
key_scope = Session.aggr(Trial, n="count(*)") & "n >= 100"
```

To compute a batch only when it has at least one member and every member has its result:

```python
key_scope = dj.AndList([
    Batch.Member,                              # at least one member
    dj.Not(Batch.Member - MemberResult),       # no member without its result
])
```

#### Matching by attribute name

**Secondary attributes.** The default key source has only key attributes ([Section 2.2](#22-default-key-source)), so a condition on another attribute must be applied to the table that has it:

```python
key_scope = Session & "quality = 'good'"       # correct
key_scope = "quality = 'good'"                 # DataJointError: not a key attribute
key_scope = {"quality": "good"}                # DataJointError: not a key attribute
```

The mapping raises here although an ordinary restriction by a mapping ignores names that the query does not have. In a scope, ignoring a name would silently compute keys that the author meant to leave out. Restrictions passed to `populate()` keep the ordinary behavior.

The items of a `dj.AndList` each restrict the key source, not one another. `dj.AndList([Session, "quality = 'good'"])` raises the same error.

**Renamed attributes.** A table or query matches the key source on attributes of the same name. If the foreign key renames an attribute, rename it in the scope too:

```python
definition = """
-> Session.proj(source_id='session_id')
---
score : float64
"""

key_scope = (Session & "quality = 'good'").proj(source_id="session_id")
```

**Other shared attributes.** A table or query matches on every attribute that it shares with the key source, including its secondary attributes. If `Session` had a foreign key to `Method` below its `---` line, the scope `Session & "quality = 'good'"` would select each good session only with its own method. To match on the primary key alone, use `(Session & "quality = 'good'").proj()`.

!!! warning
    A table or query that shares no attribute with the key source selects every key if it has any rows, and no keys if it is empty. No error is raised. Without the `proj()` above, all sessions would be computed.

#### Class attribute or property

A scope may be a class attribute or a property. DataJoint assumes that the schema does not change while a pipeline runs, so both give the same key source. The rows that a scope selects are always read when the key source is queried.

Restricting a table in the class body reads that table's heading, so its schema must be activated before the class is defined. A property has no such requirement:

```python
@property
def key_scope(self):
    return Session & "quality = 'good'"
```

A scope cannot be or contain a generator, which could be read only once. Use a list.

#### Effect on populate, progress, and jobs

- `populate()`, `progress()`, and `jobs.refresh()` all use the scoped key source, in direct and distributed mode.
- Restrictions passed to `populate()` narrow the scope further. They cannot reach keys outside it.
- A key that leaves the scope is no longer computed, even if a job for it is already queued. A row already computed for it stays in the table and is not counted by `progress()`.
- A key that enters the scope becomes pending.

To exclude a key permanently, use `key_scope`. `jobs.ignore(key)` holds a key back only from `populate(reserve_jobs=True)`.

#### Tables named in a scope

A scope decides **which** keys are computed. It does not declare an input:

- **Not a dependency.** A table named only in the scope does not appear among the table's parents or in its diagram, and does not affect table order or cascading deletes. Populate such a table before the table whose scope names it.
- **Not a source for `make()`.** `make()` reads only from the upstream tables declared by foreign keys ([Section 4.3](#43-the-make-reproducibility-contract)). If the result depends on a table, declare a foreign key to it.
- **Never the table itself or its descendants.** Do not subtract the table's own rows, because `populate()` already skips computed keys ([Section 2.4](#24-pending-entries)). DataJoint does not check this rule.

### 2.4 Pending Entries

Entries to be computed = `key_source - self`:

```python
# Entries that should exist but don't yet
pending = table.key_source - table

# Check how many entries need computing
n_pending = len(table.key_source - table)
```

### 2.5 Overriding `key_source` (Deprecated)

!!! version-changed "Changed in 2.4"
    Overriding `key_source` gives a `DeprecationWarning`. It will raise an error in a later release.

`key_source` is read-only by design: use it in queries, and declare `key_scope` to narrow it. An override can drop a parent or change the key, so that `make()` receives an incomplete key or some entries are never computed.

In 2.4, an override still works. The warning is given once per class, when `populate()`, `progress()`, or `jobs.refresh()` first uses it. If the override changes the primary key of the key source, the warning names the missing or added attributes. A class that defines both `key_scope` and `key_source`, itself or through its base classes, raises `DataJointError`.

**Migration.** Keep only the restriction:

| Override returns | Replace with |
|------------------|--------------|
| `Session & "quality = 'good'"` | `key_scope = Session & "quality = 'good'"` |
| `Recording * Method & "method_name != 'deprecated'"` | `key_scope = "method_name != 'deprecated'"` |
| `(Session & "quality = 'good'") - self` | `key_scope = Session & "quality = 'good'"` |
| `Session - ExcludedSession` | `key_scope = dj.Not(ExcludedSession)` |
| A key source with different key attributes | Redesign the table, as below |

An override that changes the key has no equivalent `key_scope`, because the table's primary key does not match what is computed. Give the table the foreign keys that identify one `make()` call, and store multiple rows computed in that call in a part table ([Section 6](#6-part-tables)). For example, to process sessions in batches, declare a `Batch` table with a `Batch.Member` part, and compute one entry per `Batch`.

---

## 3. The Populate Process

### 3.1 Basic Populate

The `populate()` method iterates through pending entries and calls `make()` for each:

```python
# Populate all pending entries
FilteredImage.populate()
```

**Execution flow (direct mode):**

```
1. Calculate pending keys: key_source - self
2. Apply restrictions: pending & restrictions
3. For each key in pending:
   a. Start transaction
   b. Call make(key)
   c. Commit transaction (or rollback on error)
4. Return summary
```

### 3.2 Method Signature

```python
def populate(
    self,
    *restrictions,
    suppress_errors: bool = False,
    return_exception_objects: bool = False,
    reserve_jobs: bool = False,
    max_calls: int = None,
    display_progress: bool = False,
    processes: int = 1,
    make_kwargs: dict = None,
    priority: int = None,
    refresh: bool = None,
) -> dict
```

### 3.3 Parameters

| Parameter | Default | Description |
|-----------|---------|-------------|
| `*restrictions` | — | Filter `key_source` to subset of entries; cannot reach keys outside `key_scope` |
| `suppress_errors` | `False` | Continue on errors instead of raising |
| `return_exception_objects` | `False` | Return exception objects vs strings |
| `reserve_jobs` | `False` | Enable job reservation for distributed computing |
| `max_calls` | `None` | Maximum number of `make()` calls |
| `display_progress` | `False` | Show progress bar |
| `processes` | `1` | Number of parallel worker processes |
| `make_kwargs` | `None` | Additional kwargs passed to `make()` |
| `priority` | `None` | Process only jobs at this priority or more urgent |
| `refresh` | `None` | Refresh jobs queue before processing |

### 3.4 Common Usage Patterns

```python
# Populate everything
Analysis.populate()

# Populate specific subjects
Analysis.populate(Subject & "subject_id < 10")

# Populate with progress bar
Analysis.populate(display_progress=True)

# Populate limited batch
Analysis.populate(max_calls=100)

# Populate with error collection
errors = Analysis.populate(suppress_errors=True)

# Parallel populate (single machine)
Analysis.populate(processes=4)
```

### 3.5 Return Value

```python
result = Analysis.populate()
# {
#     'success': 150,    # Entries successfully computed
#     'error': 3,        # Entries that failed
#     'skip': 0,         # Entries skipped (already exist)
# }
```

---

## 4. The make() Method

### 4.1 Basic Pattern

The `make()` method computes and inserts one entry:

```python
def make(self, key):
    """
    Compute and insert one entry.

    Parameters
    ----------
    key : dict
        Primary key values identifying which entry to compute.
    """
    # 1. Fetch source data
    source_data = (SourceTable & key).fetch1()

    # 2. Compute result
    result = compute(source_data)

    # 3. Insert result
    self.insert1({**key, **result})
```

### 4.2 Requirements

- **Must insert**: `make()` must insert exactly one row matching the key
- **Idempotent**: Same input should produce same output
- **Atomic**: Runs within a transaction—all or nothing
- **Self-contained**: Should not depend on external state that changes

These requirements are the surface of a broader rule set — the make() reproducibility contract (§4.3) — that keeps every computed row traceable to its declared inputs.

### 4.3 The make() reproducibility contract

The value of an auto-populated table is that every one of its rows is a *reproducible* result — **fully traceable to its declared inputs**: the row is derived solely from its declared, key-restricted upstream inputs plus the recorded `make()` code, with nothing entering from outside the dependency graph. That guarantee rests on a small set of rules — the **make() reproducibility contract** — that every `make()` should observe. The rules apply to both `dj.Computed` and `dj.Imported` tables.

1. **Populate-only.** Rows are produced only by `make()`, invoked through `populate()` — never inserted directly. Direct inserts into an auto-populated table are rejected at runtime.

2. **One entity per call, computed in isolation.** A single `make(key)` computes exactly one master entity — the one named by `key` — plus its Part rows. Calls share no state and assume no ordering: a `make()` must not read other rows of its own table, nor compute a quantity that spans invocations (for example, a running statistic over the table's other entries). This isolation is what makes `populate()` embarrassingly parallel and each result self-contained.

3. **Read only upstream, restricted to the job.** A `make(key)` fetches only from tables upstream of the target — the declared ancestors reachable by following the foreign keys embedded in the primary key — and only the rows reachable from the current `key`. This key-restricted set of ancestors is the entity's *upstream cone*, exposed as `self.upstream` (see [§4.4](#44-accessing-source-data)). Reading anything else — a table that is not an ancestor, or entities under a different `key` — breaks the contract and makes the result depend on data the pipeline does not track.

4. **Write the result to `self` and its Parts.** The derived result is inserted into `self` and the table's Part tables, atomically, as one unit. A `make()` *may* also add new rows to entry tables (`dj.Manual`) when a foreign key from those rows to the job would be wrong or impossible: one source split across several tables, the next step of an iterative computation, the next condition of an adaptive experiment. Such rows leave the dependency graph, so their origin must be recorded: with origin capture on, the framework records the job's table and key in the hidden `_prov` attribute, and the table models any link that downstream code must follow. The rows are written in the same transaction, with keys derived from the job's key; the `make()` never changes rows that results were computed from, and it decides what happens when a target row already exists (error, verify, skip, or replace). See [Writing to Entry Tables from make()](../../explanation/writing-to-entry-tables.md). Writes to files or external systems leave the graph as well, and the `make()` must record the source identity at each destination.

5. **No other result-affecting input.** Anything that changes *what* is computed must enter through a declared upstream table (typically a Lookup or Manual parameter table), so it is part of the dependency graph. `make_kwargs` forwarded through `populate(make_kwargs=...)` may *orchestrate* a run (batching, parallelism, logging) but must never *parameterize* the result — see [§4.6](#46-additional-make-arguments).

In one line: **read from `self.upstream`, write to `self`.** The read/write boundary is what makes each computed result self-contained and reproducible — every row was produced by a specific `make()` call over a specific, declared, key-restricted set of upstream entities.

**Tripartite extension.** When `make()` is written as the [tripartite pattern](#45-tripartite-make-pattern) (`make_fetch` / `make_compute` / `make_insert`), the contract extends to the phases: `make_fetch` must not insert, `make_compute` must neither fetch nor insert (it runs outside the transaction), and `make_insert` — which always runs inside the transaction — performs the write and may also fetch or compute. The simple convention is one job per phase; see [§4.5](#45-tripartite-make-pattern) for details.

!!! note "How the contract is upheld"
    The contract has historically been a **convention** — observed by discipline, not enforced. DataJoint 2.3 adds an ergonomic read surface that makes it easy to follow and to inspect: `self.upstream` gives each `make()` its key-restricted upstream cone directly, and [`Diagram.trace`](diagram.md) walks the same ancestry for any row after the fact. The framework does not itself enforce the contract at runtime; observing it remains the pipeline author's responsibility, and checking it is part of the pipeline's overall QA process.

!!! note "Reproducibility means tracked derivation, not bitwise determinism"
    The contract guarantees that every row is **derived only from its declared, key-restricted upstream inputs** — its derivation is fully tracked — not that `make()` is bitwise deterministic. **Stochastic computations are fully allowed.** Optimization and machine-learning algorithms are frequently non-deterministic, and DataJoint's model does not oppose this: re-running such a `make()` produces an equally valid, equally-traceable result, just not a byte-identical one. Bitwise reproducibility holds *only if the computation itself is reproducible* — for that, the pipeline author must control the sources of nondeterminism (fix random seeds, pin library versions, and so on). In the [tripartite pattern](#45-tripartite-make-pattern) this is why nondeterministic work belongs in `make_compute` (run once, never re-verified) and never in `make_fetch` (re-run and hash-verified, so it must be bitwise reproducible).

### 4.4 Accessing Source Data

```python
def make(self, key):
    # Fetch single row
    data = (SourceTable & key).fetch1()

    # Fetch specific attributes
    image, timestamp = (Recording & key).fetch1('image', 'timestamp')

    # Fetch multiple rows (e.g., trials for a session)
    trials = (Trial & key).to_dicts()

    # Join multiple sources
    combined = (TableA * TableB & key).to_dicts()
```

**Upstream-only reads (contract rule 3).** Inside `make()`, fetch only from tables that are strictly upstream of the target—tables referenced by foreign keys in the definition, their ancestors, and their part tables—and only the rows reachable from the current `key`. This is rule 3 of the [make() reproducibility contract](#43-the-make-reproducibility-contract): computed results depend only on their declared, key-restricted dependencies.

The recommended way to read upstream is `self.upstream`, which exposes exactly the entity's key-restricted upstream cone:

```python
def make(self, key):
    # self.upstream[T] returns ancestor T, pre-restricted to the current key
    rate = self.upstream[Recording].fetch1("sampling_rate")
    samples = self.upstream[Recording].to_arrays("signal")
    self.insert1({**key, "spectrum": compute_spectrum(samples, rate)})
```

DataJoint 2.3 introduced `self.upstream` (and the underlying [`Diagram.trace`](diagram.md)) to make this convention easy to follow and to inspect. The framework does not enforce it at runtime, so keeping reads within the upstream cone remains the pipeline author's responsibility; a `make()` that reads outside it produces results the pipeline cannot reproduce.

`self.upstream` behavior:

- **Lifecycle:** the framework records the current key before invoking `make()`; `self.upstream` is built as `Diagram.trace(self & key)` on first access and cleared afterward — including when `make()` raises. Accessing it outside `make()` raises `DataJointError`.
- **Lazy:** the trace diagram is built at most once per `make()` call — on first `self.upstream` access. `make()` implementations that never read `self.upstream` never build the trace, and no SQL fires until an ancestor is accessed and fetched. Fetch results are not cached — reading the same ancestor twice issues two queries.
- **Tripartite:** `self.upstream` is available across all tripartite phases (`make_fetch`, `make_compute`, `make_insert`) of the same `make()` call.
- **Scope:** it exposes declared ancestors only. A table's own Parts are descendants, not ancestors — read them directly as `self.PartName`.

### 4.5 Tripartite Make Pattern

For long-running computations, use the tripartite pattern to separate fetch, compute, and insert phases. This enables better transaction management for jobs that take minutes or hours.

**Phase contract.** The simple convention is one job per phase: `make_fetch` only fetches, `make_compute` only computes, and `make_insert` only inserts. The precise requirements the [make() reproducibility contract](#43-the-make-reproducibility-contract) places on the split — observed by the author and checked by the pipeline's overall QA process, not enforced at runtime — are:

- **`make_fetch(key)` must not insert, and must be bitwise reproducible.** It fetches the entity's inputs (and may perform *deterministic* computation), then returns them. It runs *outside* the transaction and is re-run *inside* it, where its output is **hash-verified** against the first call to detect inputs that changed mid-computation — so the two calls must return byte-identical data. It must also have no write side effects.
- **`make_compute(key, *fetched)` must neither fetch nor insert, but need not be deterministic.** It runs outside the transaction and depends only on the values `make_fetch` returned (no database access). Because its output is inserted once and never re-verified, it *may* use stochastic functions (random initialization, sampling, non-deterministic solvers) — unlike `make_fetch`, its result need not be bitwise reproducible.
- **`make_insert(key, *computed)` inserts the result** into `self` and its Part tables. It *always* runs inside the transaction, so it may additionally fetch or compute there without breaking the model.

Because `make_fetch` performs no writes and `make_compute` touches no database, both can be called and tested directly and safely; only `make_insert` (and full `populate()`) writes.

**Method-based tripartite:**

```python
@schema
class HeavyComputation(dj.Computed):
    definition = """
    -> Recording
    ---
    result : <blob>
    """

    def make_fetch(self, key, **kwargs):
        """Fetch all required data (runs outside the transaction; re-run and
        hash-verified inside it).

        kwargs are passed from populate(make_kwargs={...}).
        Return a tuple — it is unpacked into make_compute's positional args.
        """
        return ((Recording & key).fetch1('raw_data'),)

    def make_compute(self, key, data):
        """Perform computation (runs outside transaction)."""
        # Long-running computation - no database locks held.
        # Return a tuple — unpacked into make_insert's positional args.
        return (heavy_algorithm(data),)

    def make_insert(self, key, result):
        """Insert results (runs inside the transaction)."""
        self.insert1({**key, 'result': result})
```

**Generator-based tripartite:**

```python
def make(self, key):
    # Phase 1: Fetch (in transaction)
    data = (Recording & key).fetch1('raw_data')

    yield  # Exit transaction, release locks

    # Phase 2: Compute (outside transaction)
    result = heavy_algorithm(data)  # May take hours

    yield  # Re-enter transaction

    # Phase 3: Insert (in transaction)
    self.insert1({**key, 'result': result})
```

**When to use tripartite:**

- Computation takes more than a few seconds
- You want to avoid holding database locks during computation
- Working with external resources (files, APIs) that may be slow

### 4.6 Additional make() Arguments

Pass extra arguments via `make_kwargs`:

```python
@schema
class ConfigurableAnalysis(dj.Computed):
    definition = """
    -> Session
    ---
    result : float64
    """

    def make(self, key, threshold=0.5, method='default'):
        data = (Session & key).fetch1('data')
        result = analyze(data, threshold=threshold, method=method)
        self.insert1({**key, 'result': result})

# Call with custom parameters
ConfigurableAnalysis.populate(make_kwargs={'threshold': 0.8})
```

**Tripartite pattern:** When using the method-based tripartite pattern, `make_kwargs` are passed to `make_fetch()`:

```python
def make_fetch(self, key, verbose=False, **kwargs):
    if verbose:
        print(f"Fetching {key}")
    return (Source & key).fetch1('data')
```

**Anti-pattern warning (contract rule 5):** Passing arguments that affect the computed result breaks reproducibility—every result-affecting input must enter through a declared upstream table, not `make_kwargs` (see [make() reproducibility contract](#43-the-make-reproducibility-contract), rule 5). If a parameter affects results, store it in a lookup table and reference it via foreign key.

**Acceptable use:** Directives that don't affect results, such as:

- `verbose=True` for logging
- `gpu_id=0` for device selection
- `n_workers=4` for parallelization

---

## 5. Transaction Management

### 5.1 Automatic Transactions

Each `make()` call runs within an automatic transaction:

```python
# Pseudocode for populate loop
for key in pending_keys:
    connection.start_transaction()
    try:
        self.make(key)
        connection.commit()
    except Exception:
        connection.rollback()
        raise  # or log if suppress_errors=True
```

### 5.2 Atomicity Guarantees

- **All or nothing**: If `make()` fails, no partial data is inserted
- **Isolation**: Concurrent workers see consistent state
- **Rollback on error**: Any exception rolls back the transaction

```python
def make(self, key):
    # If this succeeds...
    self.insert1({**key, 'step1': result1})

    # But this fails...
    self.Part.insert(part_data)  # Raises exception

    # Both inserts are rolled back - table unchanged
```

### 5.3 Transaction Scope

**Simple make (single transaction):**
```
BEGIN TRANSACTION
  └── make(key)
       ├── fetch source data
       ├── compute
       └── insert result
COMMIT
```

**Tripartite make (single transaction):**
```
[No transaction]
  ├── make_fetch(key)           # Fetch source data
  └── make_compute(key, data)   # Long-running computation

BEGIN TRANSACTION
  ├── make_fetch(key)           # Repeat fetch, verify unchanged
  └── make_insert(key, result)  # Insert computed result
COMMIT
```

This pattern allows long computations without holding database locks, while ensuring data consistency by verifying the source data hasn't changed before inserting.

### 5.4 Nested Operations

Inserts within `make()` share the same transaction:

```python
def make(self, key):
    # Main table insert
    self.insert1({**key, 'summary': summary})

    # Part table inserts - same transaction
    self.Part1.insert(part1_data)
    self.Part2.insert(part2_data)

    # All three inserts commit together or roll back together
```

### 5.5 No Manual Transactions Inside make()

`populate()` already wraps each `make(key)` call in a transaction (§5.1), so
everything a `make()` inserts — the master row and all of its Part rows —
commits atomically, or rolls back together if `make()` raises. **Do not open
your own transaction inside `make()`:** DataJoint does not support nested
transactions, so starting one while `make()`'s transaction is already active
raises an error.

```python
def make(self, key):
    data = (Source & key).to_dicts()
    # Correct: no explicit transaction — make() is already atomic
    self.insert1({**key, "result": compute(data)})
    self.Part.insert(parts)
```

Explicit `with schema.connection.transaction:` blocks belong in ordinary (Manual) code
that groups several related inserts — never in `make()`.

---

## 6. Part Tables

### 6.1 Part Tables in Computed Tables

Computed tables can have Part tables for detailed results:

```python
@schema
class SpikeSorting(dj.Computed):
    definition = """
    -> Recording
    ---
    n_units : int
    """

    class Unit(dj.Part):
        definition = """
        -> master
        unit_id : int
        ---
        waveform : <blob>
        spike_times : <blob>
        """

    def make(self, key):
        # Compute spike sorting
        units = sort_spikes((Recording & key).fetch1('data'))

        # Insert master entry
        self.insert1({**key, 'n_units': len(units)})

        # Insert part entries
        self.Unit.insert([
            {**key, 'unit_id': i, **unit}
            for i, unit in enumerate(units)
        ])
```

### 6.2 Transaction Behavior

Master and part inserts share the same transaction:

```python
def make(self, key):
    self.insert1({**key, 'summary': s})  # Master
    self.Part.insert(parts)               # Parts

    # If Part.insert fails, master insert is also rolled back
```

### 6.3 Fetching Part Data

```python
# Fetch master with parts
master = (SpikeSorting & key).fetch1()
parts = (SpikeSorting.Unit & key).to_dicts()

# Join master and parts
combined = (SpikeSorting * SpikeSorting.Unit & key).to_dicts()
```

### 6.4 Key Source with Parts

The key source is based on the master table's primary key only:

```python
# key_source returns master keys, not part keys
SpikeSorting.key_source  # Recording keys
```

### 6.5 Deleting Computed Parts

Deleting master entries cascades to parts:

```python
# Deletes SpikeSorting entry AND all SpikeSorting.Unit entries
(SpikeSorting & key).delete()
```

---

## 7. Progress and Monitoring

### 7.1 Progress Method

Check computation progress:

```python
# Simple progress
remaining, total = Analysis.progress()
print(f"{remaining}/{total} entries remaining")

# With display
Analysis.progress(display=True)
# Analysis: 150/200 (75%) [===========>    ]
```

### 7.2 Display Progress During Populate

```python
Analysis.populate(display_progress=True)
# [################----] 80% 160/200 [00:15<00:04]
```

---

## 8. Direct Mode vs Distributed Mode

### 8.1 Direct Mode (Default)

When `reserve_jobs=False` (default):

```python
Analysis.populate()  # Direct mode
```

**Characteristics:**

- Calculates `key_source - self` on each call
- No job tracking or status persistence
- Simple and efficient for single-worker scenarios
- No coordination overhead

**Best for:**

- Interactive development
- Single-worker pipelines
- Small to medium datasets

### 8.2 Distributed Mode

When `reserve_jobs=True`:

```python
Analysis.populate(reserve_jobs=True)  # Distributed mode
```

**Characteristics:**

- Uses per-table jobs queue for coordination
- Workers reserve jobs before processing
- Full status tracking (pending, reserved, error, success)
- Enables monitoring and recovery

**Best for:**

- Multi-worker distributed computing
- Long-running pipelines
- Production environments with monitoring needs

---

## 9. Per-Table Jobs System

### 9.1 Jobs Table

Each auto-populated table has an associated jobs table:

```
Table: Analysis
Jobs:  ~~analysis
```

Access via the `.jobs` property:

```python
Analysis.jobs              # Jobs table
Analysis.jobs.pending      # Pending jobs
Analysis.jobs.errors       # Failed jobs
Analysis.jobs.progress()   # Status summary
```

### 9.2 Jobs Table Structure

```
# Job queue for Analysis
<primary key attributes from FK references>
---
status : enum('pending', 'reserved', 'success', 'error', 'ignore')
priority : int16                    # Lower = more urgent (0 = highest)
created_time : timestamp
scheduled_time : timestamp          # Process on or after this time
reserved_time : timestamp           # When reserved
completed_time : timestamp          # When completed
duration : float64                  # Execution time in seconds
error_message : varchar(2047)       # Truncated error
error_stack : <blob>                # Full traceback
user : varchar(255)                 # Database user
host : varchar(255)                 # Worker hostname
pid : int64                        # Process ID
connection_id : int64              # MySQL connection ID
version : varchar(255)              # Code version
```

### 9.3 Job Statuses

| Status | Description |
|--------|-------------|
| `pending` | Queued and ready to process |
| `reserved` | Currently being processed by a worker |
| `success` | Completed successfully (when `jobs.keep_completed=True`) |
| `error` | Failed with error details |
| `ignore` | Manually marked to skip |

```mermaid
stateDiagram-v2
    state "(none)" as none1
    state "(none)" as none2
    none1 --> pending : refresh()
    none1 --> ignore : ignore()
    pending --> reserved : reserve()
    reserved --> none2 : complete()
    reserved --> success : complete()*
    reserved --> error : error()
    success --> pending : refresh()*
    error --> none2 : delete()
    success --> none2 : delete()
    ignore --> none2 : delete()
```

**Transitions:**

| Method | Description |
|--------|-------------|
| `refresh()` | Adds new jobs as `pending`; re-pends `success` jobs if key is in `key_source` but not in target |
| `ignore()` | Marks a key as `ignore` (can be called on keys not yet in jobs table) |
| `reserve()` | Marks a `pending` job as `reserved` before calling `make()` |
| `complete()` | Deletes job (default) or marks as `success` (when `jobs.keep_completed=True`) |
| `error()` | Marks `reserved` job as `error` with message and stack trace |
| `delete()` | Removes job entry; use `(jobs & condition).delete()` pattern |

**Notes:**

- `ignore` is set manually via `jobs.ignore(key)` and skipped by `populate()` and `refresh()`
- To reset an ignored job: `jobs.ignored.delete(); jobs.refresh()`

### 9.4 Jobs API

```python
# Refresh job queue (sync with key_source)
Analysis.jobs.refresh()

# Status queries
Analysis.jobs.pending       # Pending jobs
Analysis.jobs.reserved      # Currently processing
Analysis.jobs.errors        # Failed jobs
Analysis.jobs.ignored       # Skipped jobs
Analysis.jobs.completed     # Success jobs (if kept)

# Progress summary
Analysis.jobs.progress()
# {'pending': 150, 'reserved': 3, 'success': 847, 'error': 12, 'total': 1012}

# Manual control
Analysis.jobs.ignore(key)                    # Skip a job
(Analysis.jobs & condition).delete()         # Remove jobs
Analysis.jobs.errors.delete()                # Clear errors
```

---

## 10. Priority and Scheduling

### 10.1 Priority

Lower values = higher priority (0 is most urgent):

```python
# Urgent jobs (priority 0)
Analysis.jobs.refresh(priority=0)

# Normal jobs (default priority 5)
Analysis.jobs.refresh()

# Background jobs (priority 10)
Analysis.jobs.refresh(priority=10)

# Urgent jobs for specific data
Analysis.jobs.refresh(Subject & "priority='urgent'", priority=0)
```

### 10.2 Scheduling

Delay job availability using server time:

```python
# Available in 2 hours
Analysis.jobs.refresh(delay=2*60*60)

# Available tomorrow
Analysis.jobs.refresh(delay=24*60*60)
```

Jobs with `scheduled_time > now` are not processed by `populate()`.

---

## 11. Distributed Computing

### 11.1 Basic Pattern

Multiple workers can run simultaneously:

```python
# Worker 1
Analysis.populate(reserve_jobs=True)

# Worker 2 (different machine/process)
Analysis.populate(reserve_jobs=True)

# Worker 3
Analysis.populate(reserve_jobs=True)
```

### 11.2 Execution Flow (Distributed)

```
1. Refresh jobs queue (if auto_refresh=True)
2. Fetch pending jobs ordered by (priority, scheduled_time)
3. For each job:
   a. Mark as 'reserved'
   b. Start transaction
   c. Call make(key)
   d. Commit transaction
   e. Mark as 'success' or delete job
   f. On error: mark as 'error' with details
```

### 11.3 Conflict Resolution

When two workers reserve the same job simultaneously:

1. Both reservations succeed (optimistic, no locking)
2. Both call `make()` for the same key
3. First worker's transaction commits
4. Second worker gets duplicate key error (silently ignored)
5. First worker marks job complete

This is acceptable because:

- The `make()` transaction guarantees data integrity
- Conflicts are rare with job reservation
- Wasted computation is minimal vs locking overhead

---

## 12. Error Handling

### 12.1 Default Behavior

Errors stop populate and raise the exception:

```python
Analysis.populate()  # Stops on first error
```

### 12.2 Suppressing Errors

Continue processing despite errors:

```python
errors = Analysis.populate(
    suppress_errors=True,
    return_exception_objects=True
)
# errors contains list of (key, exception) tuples
```

### 12.3 Error Recovery (Distributed Mode)

```python
# View errors
for err in Analysis.jobs.errors.to_dicts():
    print(f"Key: {err}, Error: {err['error_message']}")

# Clear and retry
Analysis.jobs.errors.delete()
Analysis.jobs.refresh()
Analysis.populate(reserve_jobs=True)
```

### 12.4 Stale and Orphaned Jobs

**Stale jobs**: Keys no longer in `key_source` (upstream deleted, or outside the `key_scope`)
```python
Analysis.jobs.refresh(stale_timeout=3600)  # Clean up after 1 hour
```

**Orphaned jobs**: Reserved jobs whose worker crashed
```python
Analysis.jobs.refresh(orphan_timeout=3600)  # Reset after 1 hour
```

### 12.5 Signals and Interruption

`populate()` installs a **SIGTERM** handler, and only in distributed mode
(`reserve_jobs=True`) — direct mode installs nothing. The handler covers one
whole `populate()` call, every key in the batch included, and the previous
handler is restored when the call returns. No handler is installed for SIGINT,
SIGHUP, or SIGQUIT.

This matters for anyone managing worker lifecycle, since container orchestrators
send SIGTERM on eviction and expect a graceful drain.

#### SIGTERM

The handler raises `SystemExit`, which `populate()` catches in order to unwind
deliberately:

1. the open transaction is cancelled, discarding the interrupted `make()`'s database writes;
2. the job is recorded as `error` with the message `SystemExit: SIGTERM received`;
3. the exception is re-raised **even under `suppress_errors=True`**, so the call ends instead of advancing to the next key.

Only database writes are rolled back. Whatever `make()` wrote to object storage
or the filesystem stays there.

!!! warning "The interrupted key is not retried automatically"
    The job stays in `error`. `refresh()` re-adds only keys that have no row in
    the jobs table at all, and `reserve()` picks up only `pending` rows, so an
    `error` row blocks its key until someone deletes it — see
    [12.3](#123-error-recovery-distributed-mode). Error messages are not matched
    against any pattern, and nothing requeues them.

#### Ctrl-C

`KeyboardInterrupt` is caught the same way but **is not** re-raised the way
`SystemExit` is. Under `suppress_errors=True` it aborts only the current
`make()`, is recorded as a job error, and `populate()` proceeds to the next key:

```python
# Ctrl-C interrupts one key here, not the run
Analysis.populate(reserve_jobs=True, suppress_errors=True)
```

Under the default `suppress_errors=False` it propagates and ends the call. To
stop a suppressed run from outside the process, send SIGTERM rather than SIGINT.

#### A signal with no handler

SIGKILL, SIGHUP, an OOM kill, or power loss ends the process outright. The
server rolls back the open transaction when the connection drops, but nothing
writes an error row: the job stays **`reserved`**, and no worker will take it.

Recovery requires an explicit `refresh(orphan_timeout=...)` as in 12.4.
`populate()`'s own auto-refresh never passes one and no configuration key sets
it, so orphaned jobs are reclaimed only when an operator asks for it.

!!! warning "`orphan_timeout` matches age, not liveness"
    A job is reclaimed once its `reserved_time` is older than the timeout,
    whether or not its worker is still alive. A legitimately long `make()` that
    outlives the timeout is re-queued while still computing, and a second worker
    can then start the same key. Set the timeout above the longest `make()` you
    expect. Reclaiming also resets the job's priority and discards the evidence
    recorded at reservation — `host`, `pid`, and `connection_id`.

#### Under multiprocessing

`processes=N` forks workers after the handler is installed, so children inherit
it, and SIGTERM to the process group gives each child the same
cancel-and-record behavior. When the parent unwinds it terminates the pool,
which sends SIGTERM to the children, so in-flight child jobs may record their
own `SystemExit: SIGTERM received` rows.

#### Summary

| Interruption | Transaction | Job row afterwards | Recovered by |
|---|---|---|---|
| SIGTERM, distributed mode | cancelled | `error` | deleting the error row |
| Ctrl-C, `suppress_errors=True` | cancelled | `error` | deleting the error row |
| Ctrl-C, default | cancelled | `error` | deleting the error row |
| SIGKILL, OOM, power loss | rolled back when the connection drops | stays `reserved` | `refresh(orphan_timeout=...)` |
| Any signal, direct mode | no handler; process terminates | no job row exists | re-running `populate()` |

---

## 13. Configuration

```python
dj.config['jobs.auto_refresh'] = True       # Auto-refresh on populate
dj.config['jobs.keep_completed'] = False    # Retain success records
dj.config['jobs.stale_timeout'] = 3600      # Seconds before stale cleanup
dj.config['jobs.default_priority'] = 5      # Default priority (lower=urgent)
dj.config['jobs.version'] = None            # Version string ('git' for auto)
dj.config['jobs.add_job_metadata'] = False  # Add hidden metadata columns
```

---

## 14. Hidden Job Metadata

When `config['jobs.add_job_metadata'] = True`, auto-populated tables receive hidden columns:

| Column | Type | Description |
|--------|------|-------------|
| `_job_start_time` | `datetime(3)` | When computation began |
| `_job_duration` | `float32` | Duration in seconds |
| `_job_version` | `varchar(64)` | Code version |

```python
# Query slow computations -- a condition string reaches the column
slow = Analysis & '_job_duration > 3600'

# Reading the values back requires SQL until 2.4
rows = Analysis.connection.query(
    f"SELECT _job_start_time, _job_duration FROM {Analysis.full_table_name}"
).fetchall()
```

`to_arrays('_job_duration')` and `proj('_job_duration')` raise: the heading
excludes hidden names, so they cannot be addressed through the query API. See
[Hidden Job Metadata](job-metadata.md#querying-and-fetching) for the full
account and for what 2.4 adds.

---

## 15. Migration from Legacy DataJoint

DataJoint 2.0 replaces the schema-level `~jobs` table with per-table `~~table_name` jobs tables. See the [Migration Guide](../../how-to/migrate-to-v20.md/) for details.

---

## 16. Quick Reference

### 16.1 Common Operations

```python
# Basic populate (direct mode)
Table.populate()
Table.populate(restriction)
Table.populate(max_calls=100, display_progress=True)

# Distributed populate
Table.populate(reserve_jobs=True)

# Check progress
remaining, total = Table.progress()
Table.jobs.progress()  # Detailed status

# Error handling
Table.populate(suppress_errors=True)
Table.jobs.errors.to_dicts()
Table.jobs.errors.delete()

# Priority control
Table.jobs.refresh(priority=0)  # Urgent
Table.jobs.refresh(delay=3600)  # Scheduled
```

### 16.2 make() Patterns

```python
# Simple make
def make(self, key):
    data = (Source & key).fetch1()
    self.insert1({**key, 'result': compute(data)})

# With parts
def make(self, key):
    self.insert1({**key, 'summary': s})
    self.Part.insert(parts)

# Tripartite (generator)
def make(self, key):
    data = (Source & key).fetch1()
    yield  # Release transaction
    result = heavy_compute(data)
    yield  # Re-acquire transaction
    self.insert1({**key, 'result': result})

# Tripartite (methods) - kwargs passed to make_fetch
def make_fetch(self, key, **kwargs): return data
def make_compute(self, key, data): return result
def make_insert(self, key, result): self.insert1(...)
```
