# Query Operators Reference

DataJoint provides a small set of operators for querying data. All operators return new query expressions without modifying the original—queries are immutable and composable.

## Operator Summary

| Operator | Syntax | Description |
|----------|--------|-------------|
| Restriction | `A & condition` | Select rows matching condition |
| Anti-restriction | `A - condition` | Select rows NOT matching condition |
| Projection | `A.proj(...)` | Select, rename, or compute attributes |
| Join | `A * B` | Combine tables on matching attributes |
| Extension | `A.extend(B)` | Add attributes from B, keeping all rows of A |
| Aggregation | `A.aggr(B, ...)` | Group B by A's primary key and compute summaries |
| Union | `A + B` | Combine entity sets that have the same primary key |
| Universal set | `dj.U('x') & A` | Distinct values of x in A, keyed by x |
| | `dj.U('x').aggr(B, ...)` | Group B by x and compute summaries |

---

## Restriction (`&`)

Select rows that match a condition.

```python
# String condition (SQL expression)
Session & "session_date > '2024-01-01'"
Session & "duration BETWEEN 30 AND 60"

# Dictionary (exact match)
Session & {'subject_id': 'M001'}
Session & {'subject_id': 'M001', 'session_idx': 1}

# Query expression (rows that match on every shared attribute)
Session & Subject                    # Sessions for subjects in Subject table
Session & (Subject & "sex = 'M'")    # Sessions for male subjects

# List (OR of conditions)
Session & [{'subject_id': 'M001'}, {'subject_id': 'M002'}]
```

**Chaining**: Multiple restrictions combine with AND:
```python
Session & "duration > 30" & {"experimenter": "alice"}
```

### Top N Rows (`dj.Top`)

Restrict to the top N rows with optional ordering:

```python
# First row by primary key
Session & dj.Top()

# First 10 rows by primary key (ascending)
Session & dj.Top(10)

# First 10 rows by primary key (descending)
Session & dj.Top(10, 'KEY DESC')

# Top 5 by score descending
Result & dj.Top(5, 'score DESC')

# Top 10 most recent sessions
Session & dj.Top(10, 'session_date DESC')

# Pagination: skip 20, take 10
Session & dj.Top(10, 'session_date DESC', offset=20)

# All rows ordered (no limit)
Session & dj.Top(None, 'session_date DESC')
```

**Parameters**:

- `limit` (default=1): Maximum rows. Use `None` for no limit.
- `order_by` (default="KEY"): Attribute(s) to sort by. `"KEY"` expands to all primary key attributes. Add `DESC` for descending order (e.g., `"KEY DESC"`, `"score DESC"`). Use `None` to inherit existing order.
- `offset` (default=0): Rows to skip.

**Chaining Tops**: When chaining multiple Top restrictions, the second Top can inherit the first's ordering by using `order_by=None`:

```python
# First Top sets the order, second inherits it
(Session & dj.Top(100, 'date DESC')) & dj.Top(10, order_by=None)
# Result: top 10 of top 100 by date descending
```

**Note**: `dj.Top` can only be used with restriction (`&`), not with anti-restriction (`-`).

---

## Anti-Restriction (`-`)

Select rows that do NOT match a condition.

```python
# Subjects without any sessions
Subject - Session

# Sessions not from subject M001
Session - {'subject_id': 'M001'}

# Sessions without trials
Session - Trial
```

---

## Projection (`.proj()`)

Select, rename, or compute attributes. Primary key is always included.

```python
# Primary key only
Subject.proj()

# Specific attributes
Subject.proj('species', 'sex')

# All attributes
Subject.proj(...)

# All except some
Subject.proj(..., '-notes', '-internal_id')

# Rename attribute
Subject.proj(animal_species='species')

# Computed attribute (SQL expression)
Subject.proj(weight_kg='weight / 1000')
Session.proj(year='YEAR(session_date)')
Trial.proj(is_correct='response = stimulus')
```

---

## Join (`*`)

Combine tables on shared attributes. DataJoint matches attributes by **semantic matching**—only attributes with the same name AND same origin (through foreign keys) are matched.

```python
# Join Subject and Session on subject_id
Subject * Session

# Three-way join
Subject * Session * Experimenter

# Join then restrict
(Subject * Session) & "sex = 'M'"

# Restrict then join (equivalent)
(Subject & "sex = 'M'") * Session
```

**Primary key of result**: `A` determines `B` (`A → B`) when every primary key attribute of `B` is an attribute of `A`, primary or secondary.

| Condition | Primary key of `A * B` |
|-----------|------------------------|
| `A → B` | PK(A) |
| `B → A` only | PK(B) |
| Neither | PK(A) ∪ PK(B) |

`Subject * Session` has Session's primary key, because Session contains Subject's primary key. See [Primary Keys](specs/primary-keys.md) for details.

---

## Extension (`.extend()`)

Add attributes from another table while preserving all rows. The added attributes are NULL in rows of A that match no row of B.

```python
# Add experimenter info to sessions
# Sessions without an experimenter get NULL values
Session.extend(Experimenter)
```

**Requirement**: The left operand must "determine" the right operand—all of B's primary key attributes must exist in A.

---

## Aggregation (`.aggr()`)

Group one entity type by another and compute summary statistics.

```python
# Count trials per session
Session.aggr(Session.Trial, n_trials='count(trial_idx)')

# Multiple aggregates
Session.aggr(
    Session.Trial,
    n_trials='count(trial_idx)',
    n_correct='sum(correct)',
    avg_rt='avg(reaction_time)',
    min_rt='min(reaction_time)',
    max_rt='max(reaction_time)'
)

# Count sessions per subject
Subject.aggr(Session, n_sessions='count(session_idx)')
```

**Default behavior**: Keeps all rows from the grouping table (left operand), even those without matches. To get 0 for entities without matches, count a primary key attribute of B that is not in A, such as `session_idx`. `count(*)` returns 1 for them, because it counts the NULL-filled row of the left join.

```python
# All subjects, including those with 0 sessions
Subject.aggr(Session, n_sessions='count(session_idx)')

# Only subjects with at least one session
Subject.aggr(Session, n_sessions='count(session_idx)', exclude_nonmatching=True)
```

When B has no primary key attribute that A lacks (one-to-one, such as a table whose primary key is `-> Subject` alone), count a secondary attribute of B declared NOT NULL. If B has no secondary attributes either, count a constant added with `proj`, or use a restriction when you only need the entities that have a match or lack one:

```python
# SubjectFlag: primary key `-> Subject`, no secondary attributes
# 1 if the subject has a SubjectFlag row, otherwise 0
Subject.aggr(SubjectFlag.proj(present='1'), flagged='count(present)')

# Subjects with a note, and subjects without one
Subject & SubjectFlag
Subject - SubjectFlag
```

### Common Aggregate Functions

| Function | Description |
|----------|-------------|
| `count(attr)` | Count non-NULL values |
| `count(*)` | Count all rows, including the NULL-filled row of an unmatched entity |
| `sum(attr)` | Sum of values |
| `avg(attr)` | Average |
| `min(attr)` | Minimum |
| `max(attr)` | Maximum |
| `std(attr)` | Standard deviation |
| `group_concat(attr)` | Concatenate values |

---

## Union (`+`)

Combine entity sets from two tables with the same primary key.

```python
# Mouse and Rat both reference Subject and declare different secondary
# attributes: one row per subject in either table
Mouse + Rat
```

**Requirements**:

- Same primary key attributes
- No overlapping secondary attributes

An entity present in both operands appears once, with the secondary attributes of both. An entity present in only one has NULL in the other's secondary attributes.

---

## Universal Set (`dj.U()`)

Create ad-hoc groupings or extract unique values.

### Unique Values

```python
# Unique species
dj.U('species') & Subject

# Unique (year, month) combinations
dj.U('year', 'month') & Session.proj(year='YEAR(session_date)', month='MONTH(session_date)')
```

### Aggregation by Non-Primary-Key Attributes

```python
# Count sessions by date (session_date is not a primary key)
dj.U('session_date').aggr(Session, n='count(session_idx)')
```

Use `dj.U` when no table has the grouping attributes as its primary key. When one does, aggregate over that table: `Experimenter.aggr(Session, n='count(session_idx)')` returns every experimenter, including those without sessions, whereas `dj.U('experimenter_id').aggr(Session, n='count(*)')` returns only the experimenters that appear in `Session`, plus one row with NULL `experimenter_id` if the reference is nullable and some sessions name no experimenter.

### Universal Aggregation (Single Row Result)

```python
# Total count across all sessions
dj.U().aggr(Session, total='count(*)')

# Global statistics
dj.U().aggr(Trial,
    total='count(*)',
    avg_rt='avg(reaction_time)',
    std_rt='std(reaction_time)'
)

# One row if there are more than 3 sessions, none otherwise
dj.U().aggr(Session, total='count(*)') & 'total > 3'
```

!!! version-changed "Changed in 2.3.7"
    Through release 2.3.6, restricting a `dj.U()` aggregation raises an `AssertionError`. From 2.3.7, the restriction keeps or removes the single row ([datajoint-python#1605](https://github.com/datajoint/datajoint-python/pull/1605)).

---

## Operator Precedence

Python operator precedence applies:

| Precedence | Operator | Operation |
|------------|----------|-----------|
| Highest | `*` | Join |
| | `+`, `-` | Union, Anti-restriction |
| Lowest | `&` | Restriction |

Use parentheses to make intent clear:

```python
# Join happens before restriction
Subject * Session & condition    # Same as: (Subject * Session) & condition

# Use parentheses to restrict first
(Subject & condition) * Session
```

---

## Semantic Matching

DataJoint uses **semantic matching** for joins, restrictions and anti-restrictions by query expression, extensions, and aggregations. Attributes match only if they have:

1. The same name
2. The same origin (traced through foreign key lineage)

This prevents accidental matches on attributes that happen to share names but represent different things (like generic `id` columns in unrelated tables).

```python
# These match on subject_id because Session references Subject
Subject * Session  # Correct: subject_id has same lineage

# A secondary attribute that a table declares has no origin to share
Student * Course   # Error if both define their own 'name' attribute
```

**Resolution**: Rename attributes to avoid conflicts:
```python
Student * Course.proj(..., course_name='name')
```

---

## See Also

- [Query Algebra Specification](specs/query-algebra.md) — Complete formal specification
- [Fetch API](specs/fetch-api.md) — Retrieving query results
- [Queries Tutorial](../tutorials/basics/04-queries.ipynb/) — Hands-on examples
