# Hidden Attributes Specification

!!! version-added "New in 2.4"
    `Table.unhide()` reads, restricts on and computes with hidden attributes through the query
    API. Through 2.3 they could be reached only by condition strings and raw SQL. Condition
    strings still work but are no longer needed. Tracked in
    [#1562](https://github.com/datajoint/datajoint-python/issues/1562),
    [#1561](https://github.com/datajoint/datajoint-python/issues/1561) and
    [#1553](https://github.com/datajoint/datajoint-python/issues/1553).

## 1. What Hidden Attributes Are

An attribute whose name starts with an underscore (`_`) is **hidden**. It is a real column of
its table, with a type and a value on every row, but it is not part of the table's heading.
DataJoint declares and writes these:

| Attribute | Declared on | Written by | Specified in |
|---|---|---|---|
| `_job_start_time`, `_job_duration`, `_job_version` | Compute and Ingest masters (`dj.Computed` and `dj.Imported`), when `jobs.add_job_metadata` is on at declaration | `populate()`, after `make()` returns | [Job Metadata](job-metadata.md) |
| `_prov` | Entry tables (`dj.Manual`) that are not parts, when `provenance.capture` is on at declaration | `insert()` and `insert1()` | [Entry Provenance](boundary-provenance.md) |
| `_singleton` | Tables that declare no primary key attribute; it is their primary key | Its default | [Table Declaration](table-declaration.md) |
| `_<parent>`, such as `_settings` | Tables that reference a singleton table (`-> Settings`), below `---`; it holds the reference | Its default | [Table Declaration](table-declaration.md) |

Table authors cannot declare an attribute whose name starts with an underscore; the definition
is refused at declaration. A table created outside DataJoint and read through a virtual module
or `dj.FreeTable` can have other columns whose names start with an underscore. They are hidden
too, and every rule on this page applies to them.

## 2. The Rule

**A hidden attribute is invisible to every operator, to fetch and to display.** It is not in
`heading.names`, `primary_key` or `secondary_attributes`; it is not returned by `to_dicts()`,
`to_arrays()`, `to_pandas()` or `fetch1()`; it is not shown in a preview or by `describe()`; and
joins and restrictions by a query never match on it. Two tables that both carry
`_job_start_time` join on their visible attributes only. The one way to make a hidden attribute
visible is `Table.unhide()`. Restriction by a condition string is the exception: the string is
passed to the database as written and can read a hidden column of the table
([Section 5.2](#52-condition-strings-order_by-and-other-sql-text)).

## 3. `Table.unhide()`

```python
Table.unhide(*names: str) -> Table
```

**Arguments.** With no arguments, every hidden attribute of the table is unhidden. With names,
only those are unhidden; the rest stay hidden.

**Returns.** An instance of the same table class that selects the same rows, with a heading in
which the named hidden attributes are ordinary visible attributes under their own names. The
underscore stays: `Analysis.unhide("_job_version")` has a visible attribute named
`_job_version`. The table's restriction is kept, so `(T & cond).unhide()` selects the rows of
`T & cond`. `_singleton` is unhidden like any other: on a table without a declared key,
`T.unhide()` has the visible primary key `_singleton`.

**An unhidden table is the table.** `unhide` is not a projection: it changes only which
attributes the heading shows. `T.unhide(...)` names the same database table and selects the same
rows as `T`, and `T.unhide(...) & cond` is a restricted table of `T`. Every method that takes a
restricted table accepts it directly: a seed of `dj.Diagram.expand`, `cascade()`, `trace()`,
`delete()`, and the restrictions of `populate()`
([Section 5.3](#53-restricting-a-table-by-a-hidden-attribute)). The planned `key_scope`
restriction ([#1769](https://github.com/datajoint/datajoint-python/issues/1769)) is to accept it
the same way; `key_scope` is not part of 2.4.

**Errors.** A name that is not a hidden attribute of the table raises `DataJointError`. This
includes a visible attribute of the table's own heading and a name the table does not have. An
argument that is not a string raises `DataJointError` too.

**Repeated names.** A hidden attribute that is already unhidden, or a name repeated in the same
call, is not an error and changes nothing: `T.unhide("_a").unhide("_a")` and
`T.unhide("_a", "_a")` equal `T.unhide("_a")`. `T.unhide()` with no arguments on a table with
no hidden attributes, or with all of them already unhidden, returns an equal copy.

**Scope.** `unhide` applies to a table, an unhidden table, or a restriction of either: an
expression whose heading is the table's, with some hidden attributes made visible. So
`T.unhide("_a").unhide("_b")` and `(T.unhide("_a") & cond).unhide("_b")` are allowed. A
projection has no `unhide`: `proj()` returns a plain query expression, never a table
([Query Algebra §3.8](https://docs.datajoint.com/reference/specs/query-algebra/#38-what-a-projection-returns)).
Joins, aggregations, unions and restrictions that force a subquery (such as a second `dj.Top`
with a different `order_by`) are not tables either and have no `unhide`. Unhide first, then build the
expression: `T.unhide().proj(...)`, `A.unhide() * B`.

The table's own heading and definition are unchanged, and `describe()` returns the table's
definition, also on an unhidden table.

## 4. Operators After `unhide`

An unhidden attribute is an ordinary visible attribute, and every operator treats it as one:
restriction by mapping or string, projection and renaming, join, aggregation, union, `dj.U`,
`dj.Top` and every fetch method.

```python
Analysis.unhide("_job_version") & {"_job_version": "a1b2c3d"}
Analysis.unhide() & "_job_duration > 3600"
Analysis.unhide("_job_duration") & dj.Top(5, order_by="_job_duration DESC")
dj.U("_job_version").aggr(Analysis.unhide("_job_version"), n="count(*)")
```

The `_job_*` and `_prov` attributes have no lineage
([Semantic Matching](semantic-matching.md)), and unhiding does not give them one; `_singleton`'s
lineage, if recorded, is its own table. Either way, when both operands of a join or of a
restriction by a query have an unhidden attribute of the same name, semantic matching refuses
the operation, as it refuses any two namesakes that no foreign key relates:

```python
Analysis.unhide("_job_start_time") * Summary.unhide("_job_start_time")
# DataJointError: Cannot join on attribute `_job_start_time`: neither side inherits it
# through a foreign key, so the two are unrelated. Use .proj() to rename or exclude it
# on one side.
```

This is intended: the two `_job_start_time` columns describe different computations. Unhide only
the names needed, or rename one side:

```python
Analysis.unhide("_job_start_time") * Summary                     # Summary's stays hidden
Analysis.unhide().proj(analysis_start="_job_start_time") * Summary.unhide("_job_start_time")
```

**`dj.U` takes visible attributes only.** `dj.U(*attrs) & T` raises
`DataJointError` when any name in `attrs` is not in the heading of `T`, and the error names the
missing attributes. A hidden attribute of a table that is not unhidden is not in its heading, so
`dj.U("_job_version") & Analysis` raises and `dj.U("_job_version") & Analysis.unhide("_job_version")`
does not. `dj.U(...).aggr(T, ...)` follows the same rule.

## 5. Rules on Tables That Are Not Unhidden

### 5.1 Mapping Restriction

A mapping key that names a hidden attribute of the table being restricted (a table or
restricted table that is not unhidden) raises `DataJointError` that points to `unhide`. The same
holds for the fields of a numpy record and the columns of a DataFrame used as a restriction.
This check looks at the table itself only. When the restricted expression is not a table, such
as a projection, join or aggregation, a key it does not show is ignored silently, like any
absent key, even when the key names a hidden attribute of a table underneath. Two common cases:

- **A projection.** `T.proj(...)` does not show the hidden attributes of `T`, and a mapping
  key on a projection is not checked, so `T.proj() & {"_job_version": v}` ignores the key and selects every row of the projection.
  Restrict before projecting instead: `(T.unhide("_job_version") & {"_job_version": v}).proj()`.
- **A `populate()` restriction.** `populate()` restricts its key source, which holds primary-key
  attributes only. A mapping that names a hidden attribute of an upstream table, as in
  `Summary.populate({"_job_version": v})`, is ignored silently and restricts nothing. To select
  keys by an upstream hidden attribute, pass a restriction of the unhidden upstream table
  ([Section 5.3](#53-restricting-a-table-by-a-hidden-attribute)).

```python
Analysis & {"_job_version": "a1b2c3d"}
# DataJointError: Restriction names hidden attribute `_job_version`. Restrict
# Analysis.unhide("_job_version") instead.
```

The errors that point to `unhide` name the call to write. A `dj.FreeTable` has no class to
name, so its errors name the table on the default connection, as in
``dj.FreeTable(dj.conn(), '`lab`.`__analysis`').unhide("_job_version")`` on MySQL.

Through 2.3 this key was ignored and the restriction returned every row
([#1561](https://github.com/datajoint/datajoint-python/issues/1561)). A row fetched from an
unhidden table carries hidden names, so `Summary & Analysis.unhide().fetch1()` raises when
`Summary` has `_job_*`; restrict by `fetch1("KEY")` instead.

### 5.2 Condition Strings, `order_by` and Other SQL Text

An `order_by` entry, in a fetch method or in `dj.Top`, that names a hidden column raises
`DataJointError` that points to `unhide`. Unlike the mapping check, this check is not limited to
the table itself: a table, its restrictions, a projection of it, a join of two or three tables
and `dj.U(...) & T` all refuse it, unless the expression shows the column because its table was
unhidden. Where DataJoint has wrapped an operand in a subquery, as in
`(Analysis & dj.Top(3, "rec_id")) * Recording`, the subquery does not select the hidden column
and the database reports it as unknown. The name is refused anywhere in the entry: bare, quoted,
qualified by the table name, or inside an expression such as
`"COALESCE(_job_duration, 0) DESC"`:

```python
Analysis.to_dicts(order_by="_job_start_time DESC")
# DataJointError: order_by names hidden attribute `_job_start_time`. Order
# Analysis.unhide("_job_start_time") instead.

Analysis.proj("score").to_dicts(order_by="_job_version DESC")             # raises
Analysis.unhide("_job_version").proj("_job_version").to_dicts(order_by="_job_version DESC")  # allowed
```

A condition string on a table that names a hidden column of that table is passed to the
database as written, and it works: `Analysis & "_job_version = 'v1'"` selects the rows whose
`_job_version` is `'v1'`. The result stays correct when it is joined with another table that
hides a column of the same name. Writing the condition on the unhidden table states the intent
more clearly: `Subject.unhide("_prov") & "_prov IS NULL"`.

An aggregate expression that names a hidden column of a table that is not unhidden is not
supported. It is passed to the database as written, and its result is not specified.

### 5.3 Restricting a Table by a Hidden Attribute

To select rows of a table by a hidden attribute, restrict the unhidden table:

```python
seed = Analysis.unhide("_job_version") & {"_job_version": "a1b2c3d"}
```

The result is a restricted `Analysis` that also shows `_job_version`. It is used wherever a
restricted table is taken: as a diagram seed, as in `dj.Diagram.expand(seed, "down")`,
`seed.cascade()` and `seed.trace()`; by `seed.delete()`; and as a restriction of `populate()`.
Restricting `Analysis` by it is not needed. The planned `key_scope` restriction
([#1769](https://github.com/datajoint/datajoint-python/issues/1769)) is to take it too.

### 5.4 Projection

`proj` and `aggr` cannot create a new attribute whose name starts with an underscore:
`T.proj(_pct="score * 100")` and `T.unhide().proj(_start="_job_start_time")` raise
`DataJointError`. Keeping an unhidden attribute, or renaming it to a name without a leading
underscore, is allowed.

### 5.5 Insert

Insert never writes a hidden attribute of the target.

- A source column, or a dictionary key of a row, that is a hidden attribute of the target
  raises `DataJointError`; with `ignore_extra_fields=True` it is skipped.
- A dictionary key that is not an attribute of the target at all raises `DataJointError`, not
  `KeyError`, unless `ignore_extra_fields=True`. Every row is checked, not only the first, so a
  key that appears only in a later row of a batch raises too.
- DataJoint sets the target's own `_job_*` (at `populate()`) and `_prov` (at insert, as
  specified in [Entry Provenance](boundary-provenance.md)). An insert from a query carries the
  source's `_prov` when the source is a table, a restricted table or an unhidden table that has
  one. From a projection, join or other query expression the copies' `_prov` is `NULL`, also
  when the expression shows `_prov` because it is built from an unhidden table.
- `update1` refuses them the same way, and `insert`, `insert1` and `update1` called on an
  unhidden table follow the table's rules: they never write a hidden column of the table,
  even one the unhidden table shows.

```python
Target.insert(Source)                                     # carries Source's _prov
Target.insert(Source.unhide())                            # raises: _prov is hidden in Target
Target.insert(Source.unhide(), ignore_extra_fields=True)  # _prov skipped as a column, carried
```

Insert from `Source` itself needs no `unhide`.

## 6. Interactions

- **Job metadata.** `Analysis.unhide("_job_start_time", "_job_duration", "_job_version")`
  reads the values `populate()` wrote. Writing them is unchanged ([Job Metadata](job-metadata.md)).
  On older tables `_job_version` can be `NULL`; as a key of `dj.U` those rows follow the 2.4
  handling of `NULL` keys ([#1708](https://github.com/datajoint/datajoint-python/issues/1708)).
- **Entry provenance.** `Subject.unhide("_prov")` returns `_prov` as a `dict`, and a mapping
  key with a JSON path restricts inside it on every backend:
  `Subject.unhide("_prov") & {"_prov.source.system": "PyRat"}`
  ([Entry Provenance](boundary-provenance.md)).
- **`populate()`.** A condition on a hidden attribute of an upstream table
  is a restriction of the unhidden table
  ([Section 5.3](#53-restricting-a-table-by-a-hidden-attribute)):
  `Summary.populate(Analysis.unhide("_job_version") & {"_job_version": v})`.
  The planned `key_scope` restriction
  ([#1769](https://github.com/datajoint/datajoint-python/issues/1769)) is to follow the same
  rule; it is not part of 2.4.
  Inside `make()`, `(Upstream & key).unhide()` reads the upstream hidden attributes. The keys
  passed to `make()` hold primary-key attributes only.
- **Delete, `Table.cascade()` and `Table.trace()`.** A seed is a restricted table or a
  diagram; `dj.Diagram.expand(seed, "down")` and `"up"` have the shorthands `Table.cascade()`
  and `Table.trace()` ([Diagram](diagram.md), [Cascade](cascade.md), [Trace](trace.md)).
  An unhidden restricted table is a restricted table, so it is a seed as it is:
  `(Analysis.unhide("_job_version") & {"_job_version": v}).delete()` deletes the selected rows
  of `Analysis` and the rows that depend on them, as `.cascade()` previews. Propagation along
  foreign keys uses visible attributes, so children are never restricted on their own copies
  of hidden attributes. The exception is a reference to a singleton table. The child does not
  inherit `_singleton`; it stores the reference in a hidden secondary attribute of its own,
  named after the parent (`_settings` for `Settings`), and propagation follows the foreign key
  through that column: a seed that selects the singleton's row reaches every row of the child,
  and an empty seed reaches none.
- **Subquery column pruning.** Column pruning, if merged
  ([#1671](https://github.com/datajoint/datajoint-python/pull/1671)), keeps unhidden attributes,
  including those named only in a condition string; hidden attributes are never selected by a
  subquery.
- **Backends.** The behavior must be the same on MySQL, PostgreSQL and the in-memory backend,
  with column types as each engine declares them and JSON path keys compiled to each engine's
  JSON extraction.

## 7. Migration From Raw-SQL Workarounds

| Through 2.3 | From 2.4 |
|---|---|
| `conn.query(f"SELECT _job_start_time, _job_duration, _job_version FROM {T.full_table_name}")` | `T.unhide().to_dicts()` |
| `T.to_arrays("_job_duration")` (raised) | `T.unhide("_job_duration").to_arrays("_job_duration")` |
| `Subject & "JSON_VALUE(_prov, '$.source.system') = 'PyRat'"` (MySQL) or `jsonb_extract_path_text(...)` (PostgreSQL); still works | `Subject.unhide("_prov") & {"_prov.source.system": "PyRat"}` |
| `Analysis & {"_job_version": v}` (returned every row) | `Analysis.unhide("_job_version") & {"_job_version": v}`; the old form raises |

These pages teach the 2.3 workarounds and will be updated once `unhide` is implemented:
`how-to/record-data-origin.md`, `how-to/write-entry-rows-from-make.md` and `how-to/monitor-progress.md`.

## 8. Examples

```python
@schema
class Analysis(dj.Compute):
    definition = """
    -> Recording
    ---
    score : float64
    """
```

Read job metadata:

```python
Analysis.unhide().to_dicts()
# [{'recording_id': 1, 'score': 0.82,
#   '_job_start_time': datetime(2026, 11, 3, 14, 2, 7, 113000),
#   '_job_duration': 4.21, '_job_version': 'a1b2c3d'}, ...]
```

## See Also

- [Job Metadata](job-metadata.md), [Entry Provenance](boundary-provenance.md) and
  [Table Declaration](table-declaration.md)
- [Semantic Matching](semantic-matching.md): lineage and the attributes joins match on
- [Query Operators](query-algebra.md) and [Fetch API](fetch-api.md)
- [Diagram](diagram.md), [Cascade](cascade.md) and [Trace](trace.md)
