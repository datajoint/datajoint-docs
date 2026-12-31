# Primary Key Rules in Relational Operators

In DataJoint, the result of each query operator produces a valid **entity set** with a well-defined **entity type** and **primary key**. This section specifies how the primary key is determined for each relational operator.

## General Principle

The primary key of a query result identifies unique entities in that result. For most operators, the primary key is preserved from the left operand. For joins, the primary key depends on which operand determines the other.

## Integration with Semantic Matching

Primary key determination is applied **after** [semantic compatibility](semantic-matching.md) is verified. The evaluation order is:

1. **Semantic Check**: `assert_join_compatibility()` ensures all namesakes are homologous (same lineage)
2. **PK Determination**: Whether each operand determines the other is computed from attribute names
3. **Left Join Validation**: If `left=True`, verify A → B

This ordering is important because:

- After semantic matching passes, namesakes represent semantically equivalent attributes
- The name-based determination check is therefore semantically valid
- Attribute names in the context of a semantically-valid join represent the same entity

Which operand determines the other is derived from the structure of primary keys and secondary attributes and their names in the two operands:

- `A → B` holds when every attribute in PK(B) appears (by name) somewhere in A (either as a primary key or secondary attribute)
- After semantic matching passes, namesakes represent semantically equivalent attributes, so checking by name is valid
- Renamed attributes (same lineage, different names) are not namesakes and are not matched

## Notation

In the examples below, `*` marks primary key attributes:

- `A(x*, y*, z)` means A has primary key `{x, y}` and secondary attribute `z`
- `A → B` means "A determines B" (defined below)

### Rules by Operator

| Operator | Requires | Primary Key | Entity Type |
|----------|----------|-------------|-------------|
| `A & c` (restriction) | — | PK(A) | A's |
| `A - c` (anti-restriction) | — | PK(A) | A's |
| `A.proj(...)` (projection) | Keeps PK(A); its attributes may be renamed | PK(A), as renamed | A's |
| `A * B` (join) | — | PK(A) if A → B; otherwise PK(B) if B → A; otherwise PK(A) ∪ PK(B) | A's if A → B; B's if only B → A; otherwise pairs of one A entity and one B entity |
| `A.extend(B)` (extension) | A → B | PK(A) | A's |
| `A.aggr(B, ...)` (aggregation) | B → A | PK(A) | A's |
| `A + B` (union) | PK(A) = PK(B); no secondary attributes in common | PK(A) | The one that the shared primary key identifies |
| `dj.U(X) & A` (universal set, restricted) | X among A's attributes | X | Combinations of values of X |
| `dj.U(X).aggr(B, ...)` (universal set, aggregated) | X among B's attributes | X | Combinations of values of X |

The condition `c` is a string, a dictionary, a query expression, or a collection of these. X stands for the attributes named in `dj.U(...)`.

### Join Primary Key Rule

The join operator requires special handling because it combines two entity sets. The primary key of `A * B` depends on which operand **determines** the other.

#### Definitions

**A → B (A determines B)**: Every attribute in PK(B) is in A.

```
A → B  iff  ∀b ∈ PK(B): b ∈ A
```

Since `PK(A) ∪ secondary(A) = all attributes in A`, this is equivalent to saying every attribute in B's primary key exists somewhere in A (as either a primary key or secondary attribute).

Each entity of A then matches at most one entity of B, because A's attributes hold the primary key of its match. The test reads the operands' headings, never their contents.

**B → A (B determines A)**: Every attribute in PK(A) is in B.

```
B → A  iff  ∀a ∈ PK(A): a ∈ B
```

#### Join Primary Key Algorithm

For `A * B`:

| Condition | PK(A * B) | Attribute Order |
|-----------|-----------|-----------------|
| A → B | PK(A) | A's attributes first |
| B → A (and not A → B) | PK(B) | B's attributes first |
| Neither | PK(A) ∪ PK(B) | PK(A) first, then PK(B) − PK(A) |

When both `A → B` and `B → A` hold, the left operand takes precedence (use PK(A)).

#### Examples

In every example on this page, an attribute that both operands have is a copy of one declared primary key attribute: declared in one operand and inherited through a foreign key by the other, or inherited by both from a common parent. The two therefore share a lineage. A secondary attribute declared in the table itself has no lineage, and a join on it is rejected (see [Namesakes Without Lineage](semantic-matching.md#namesakes-without-lineage)).

**Example 1: B → A**
```
A: x*, y*
B: x*, z*, y    (y is a secondary attribute of B, inherited through a foreign key)
```

- A → B? PK(B) = {x, z}. Is z in PK(A) or secondary in A? No (z not in A). **No.**
- B → A? PK(A) = {x, y}. Is y in PK(B) or secondary in B? Yes (secondary). **Yes.**
- Result: **PK(A * B) = {x, z}** with B's attributes first.

**Example 2: Both directions (bijection-like)**
```
A: x*, y*, z    (z is a secondary attribute of A, inherited through a foreign key)
B: y*, z*, x    (x is a secondary attribute of B, inherited through a foreign key)
```

- A → B? PK(B) = {y, z}. Is z in PK(A) or secondary in A? Yes (secondary). **Yes.**
- B → A? PK(A) = {x, y}. Is x in PK(B) or secondary in B? Yes (secondary). **Yes.**
- Both hold, prefer left operand: **PK(A * B) = {x, y}** with A's attributes first.

**Example 3: Neither direction**
```
A: x*, y*
B: z*, x    (x is a secondary attribute of B, inherited through a foreign key)
```

- A → B? PK(B) = {z}. Is z in PK(A) or secondary in A? No. **No.**
- B → A? PK(A) = {x, y}. Is y in PK(B) or secondary in B? No (y not in B). **No.**
- Result: **PK(A * B) = {x, y, z}** (union) with A's attributes first.

**Example 4: B → A (each Trial belongs to one Session)**
```
Session: session_id*
Trial: session_id*, trial_num*    (references Session)
```

- A → B? PK(Trial) = {session_id, trial_num}. Is trial_num in PK(Session) or secondary? No. **No.**
- B → A? PK(Session) = {session_id}. Is session_id in PK(Trial)? Yes. **Yes.**
- Result: **PK(Session * Trial) = {session_id, trial_num}** with Trial's attributes first.

**Join primary key determination**:

- `A * B` where `A → B`: result has PK(A)
- `A * B` where `B → A` (not `A → B`): result has PK(B), B's attributes first
- `A * B` where both `A → B` and `B → A`: result has PK(A) (left preference)
- `A * B` where neither direction: result has PK(A) ∪ PK(B)
- Verify attribute ordering matches primary key source
- Verify non-commutativity: `A * B` vs `B * A` may differ in PK and order

### Design Tradeoff: Predictability vs. Minimality

The join primary key rule prioritizes **predictability** over **minimality**. In some cases, the resulting primary key may not be minimal (i.e., it may contain redundant attributes).

**Example of non-minimal result:**
```
A: x*, y*
B: z*, x    (x is a secondary attribute of B, inherited through a foreign key)
```

The mathematically minimal primary key for `A * B` would be `{y, z}` because:

- each value of `z` has one value of `x` (from B's structure)
- `{y, z}` therefore fixes `{x, y, z}` (z gives us x, and we have y)

However, `{y, z}` is problematic:

- It is **not the primary key of either operand** (A has `{x, y}`, B has `{z}`)
- It is **not the union** of the primary keys
- It represents a **novel entity type** that doesn't correspond to A, B, or their natural pairing

This creates confusion: what kind of entity does `{y, z}` identify?

**The simplified rule produces `{x, y, z}`** (the union), which:

- Is immediately recognizable as "one A entity paired with one B entity"
- Contains A's full primary key and B's full primary key
- May have redundancy (`z` fixes `x`) but is semantically clear

**Rationale:** A predictable, interpretable primary key reduces confusion and errors. Projection keeps the whole primary key, so a query that needs the smaller key constructs it explicitly, as `dj.U('y', 'z') & (A * B)`.

### Attribute Ordering

The primary key attributes always appear **first** in the result's attribute list, followed by secondary attributes. When `B → A` (and not `A → B`), the join is conceptually reordered as `B * A` to maintain this invariant:

- If PK = PK(A): A's attributes appear first
- If PK = PK(B): B's attributes appear first
- If PK = PK(A) ∪ PK(B): PK(A) attributes first, then PK(B) − PK(A), then secondaries

### Non-Commutativity

With these rules, join is **not commutative** in terms of:

1. **Primary key selection**: `A * B` and `B * A` have different primary keys only when both `A → B` and `B → A` hold and PK(A) ≠ PK(B): each order takes its left operand's key. When the dependency holds in one direction only, or in neither, both orders have the same primary key attributes
2. **Attribute ordering**: The left operand's attributes appear first (unless B → A)

The **result set** (the actual rows returned) remains the same regardless of order, but the **schema** (primary key and attribute order) may differ.

### Left Join Constraint

For left joins (`A.join(B, left=True)`), the condition **A → B is required**.

**Why this constraint exists:**

In a left join, all rows from A are retained even if there's no matching row in B. For unmatched rows, B's attributes are NULL. This creates a problem for primary key validity:

| Scenario | PK by inner join rule | Left join problem |
|----------|----------------------|-------------------|
| A → B | PK(A) | ✅ Safe — A's attrs always present |
| B → A | PK(B) | ❌ B's PK attrs could be NULL |
| Neither | PK(A) ∪ PK(B) | ❌ B's PK attrs could be NULL |

**Example of invalid left join:**
```
A: x*, y*           PK(A) = {x, y}
B: x*, z*, y        PK(B) = {x, z}, y is secondary

Inner join: PK = {x, z} (B → A rule)
Left join attempt: FAILS because z could be NULL for unmatched A rows
```

**Valid left join example:**
```
Session: session_id*, date
Trial: session_id*, trial_num*, stimulus    (references Session)

Trial.join(Session, left=True)  # OK: Trial → Session
# PK = {session_id, trial_num}, every trial retained

Session.join(Trial, left=True)  # Error: trial_num is not in Session
```

**Error message:**
```
DataJointError: Left join requires the left operand to determine the right operand (A → B).
The following attributes from the right operand's primary key are not in the left
operand: ['z']. Use an inner join or restructure the query.
```

### Conceptual Note: Left Join as Extension

When `A → B`, the left join `A.join(B, left=True)` is conceptually distinct from the general join operator `A * B`. It is better understood as an **extension** operation rather than a join:

| Aspect | General Join (A * B) | Left Join when A → B |
|--------|---------------------|----------------------|
| Conceptual model | Cartesian product restricted to matching rows | Extend A with attributes from B |
| Row count | May increase, decrease, or stay same | Always equals len(A) |
| Primary key | Depends on which operand determines the other | Always PK(A) |
| Relation to projection | Different operation | Variation of projection |

**The extension perspective:**

The operation `A.join(B, left=True)` when `A → B` is closer to **projection** than to **join**:

- It adds new attributes to A (like `A.proj(..., new_attr=...)`)
- It preserves all rows of A
- It preserves A's primary key
- It lacks the Cartesian product aspect that defines joins

DataJoint provides an explicit `extend()` method for this pattern:

```python
# These are equivalent when A → B:
A.join(B, left=True)
A.extend(B)           # clearer intent: extend A with B's attributes
```

The `extend()` method:

- Requires `A → B` (raises `DataJointError` otherwise)
- Has no `allow_nullable_pk` option: its result always has A's primary key
- Expresses the semantic intent: "add B's attributes to A's entities"

**Relationship to aggregation:**

A similar argument applies to `A.aggr(B, ...)`:

- It preserves A's primary key
- It adds computed attributes derived from B
- It's conceptually a variation of projection with grouping

Both `A.join(B, left=True)` (when A → B) and `A.aggr(B, ...)` can be viewed as **projection-like operations** that extend A's attributes while preserving its entity identity.

### Bypassing the Left Join Constraint

#### The `allow_nullable_pk` Parameter

The `join()` method accepts an `allow_nullable_pk` parameter that bypasses the `A → B` requirement for left joins:

```python
def join(self, other, semantic_check=True, left=False, allow_nullable_pk=False):
    ...
```

#### Why the Constraint Exists

In a left join, unmatched rows from A have NULL values for all of B's attributes. If B's primary key attributes are part of the result's primary key, those NULLs violate entity integrity—primary keys must not contain NULLs.

The `A → B` requirement guarantees the result's primary key is `PK(A)`, which contains only A's attributes. Since A is the left operand in a left join, all its rows are retained with their original values, so the primary key cannot contain NULLs.

#### What `allow_nullable_pk=True` Does

When the constraint is bypassed:

1. The `A → B` check is skipped
2. The result's primary key becomes `PK(A) ∪ PK(B)` (union of both)
3. Primary key attributes from B may be NULL for unmatched rows, although the result's heading still marks them as not nullable

```python
# Normally blocked - A does not determine B
A.join(B, left=True)  # Error: A → B not satisfied

# Bypass the constraint
A.join(B, left=True, allow_nullable_pk=True)  # PK = PK(A) ∪ PK(B)
```

#### When to Use It

Entity integrity requires that a primary key contain no NULLs, and by default DataJoint refuses any left join whose result could break this rule. SQL has no such restriction. `allow_nullable_pk=True` lifts it for one join, so that you can run a query that is legal in SQL, such as listing sessions with their trials, including the sessions that have none:

```python
Session.join(Trial, left=True, allow_nullable_pk=True)
```

The result does not observe entity integrity: key attributes that come from B can be NULL. DataJoint's other operators assume that keys contain no NULLs and do not check, so using such a result in further restrictions, joins, or aggregations is your responsibility. For example, with this join as `q`, `q & q.proj()` leaves out the rows with a NULL key attribute.

To return to normal integrity, establish a primary key without NULLs, for example by grouping by A's key:

```python
q = Session.join(Trial, left=True, allow_nullable_pk=True)
dj.U("session_id").aggr(q, n_trials="count(trial_id)")
```

Where another operator gives the result you need, it keeps entity integrity throughout: `extend()` when A determines B, and `aggr()` to compute summaries of B for every row of A.

Aggregation is a special case. It makes this join internally, and its `GROUP BY` restores a primary key without NULLs.

### Aggregation Exception

`A.aggr(B)` (with default `exclude_nonmatching=False`) uses a left join internally but has the **opposite requirement**: **B → A** (the group expression B must have all of A's primary key attributes).

This apparent contradiction is resolved by the `GROUP BY` clause:

1. Aggregation requires B → A so that B can be grouped by A's primary key
2. The intermediate left join `A LEFT JOIN B` would have an invalid PK under the normal left join rules
3. Aggregation internally allows the invalid PK, producing PK(A) ∪ PK(B)
4. The `GROUP BY PK(A)` clause then **resets** the primary key to PK(A)
5. The final result has PK(A), which consists entirely of non-NULL values from A

Note: The semantic check (homologous namesake validation) is still performed for aggregation's internal join. Only the primary key validity constraint is bypassed.

**Example:**
```
Session: session_id*, date
Trial: session_id*, trial_num*, response_time    (references Session)

# Aggregation (default keeps all rows)
Session.aggr(Trial, avg_rt='avg(response_time)')

# Internally: Session LEFT JOIN Trial (with invalid PK allowed)
# Intermediate PK would be {session_id} ∪ {session_id, trial_num} = {session_id, trial_num}
# But GROUP BY session_id resets PK to {session_id}
# Result: All sessions, with avg_rt=NULL for sessions without trials
```

## Universal Set `dj.U`

`dj.U()` or `dj.U('attr1', 'attr2', ...)` represents the universal set of all possible values and lineages. 

### Homology with `dj.U`
Since `dj.U` conceptually contains all possible lineages, its attributes are **homologous to any namesake attribute** in other expressions.

### Valid Operations

```python
# Restriction: promotes a, b to PK; lineage transferred from A
dj.U('a', 'b') & A

# Aggregation: groups by a, b
dj.U('a', 'b').aggr(A, count='count(*)')
```

### Invalid Operations

```python
# Anti-restriction: produces infinite set
dj.U('a', 'b') - A  # DataJointError

# Join: deprecated, use & instead
dj.U('a', 'b') * A  # DataJointError with migration guidance
```

