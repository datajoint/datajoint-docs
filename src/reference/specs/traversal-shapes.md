# Traversal Shape Catalog

Worked examples of `Diagram.expand`, one per schema shape that the [Traversal specification](diagram.md#traversal-specification) distinguishes.

!!! version-added "New in 2.4"
    `Diagram.expand` is new in DataJoint 2.4, and the rows here are the 2.4 rows. Many shapes already give these rows in `cascade()` and `trace()` from 2.3.5 and 2.3.7; the version notes in the [Diagram](diagram.md#traversal-specification) and [Cascade](cascade.md#part_integrity-modes) specifications list what 2.4 changes.

## How to read this catalog

Each shape has a tiny schema, a few rows, one or more seeds, and the exact rows `expand` returns. The rows follow from the definitions of `D` and `U` in [Operations](diagram.md#operations); a sentence after each shape says why. The test suite mirrors these shapes one to one, under the same IDs.

- **Directions.** *down* is `dj.Diagram.expand(seed, "down")`, which equals `Diagram.cascade(seed, part_integrity="cascade")`. *up* is `expand(seed, "up")`, which equals `Diagram.trace(seed)`. *down, then up* is `dj.Diagram.expand(dj.Diagram.expand(seed, "down"), "up")`, the region an export takes, `U(D(S))`; there is no direction `"both"`. All three use `part_integrity="cascade"`, the default of `expand()` and `trace()`.
- **Modes.** The group shapes also give the rows with `part_integrity="enforce"` and `"ignore"`, which follow foreign keys only (`D1` and `U1`), in both directions. With `"enforce"`, the expansion raises when those rows split an entity instance: downward, when they hold a part row without its master row; upward, when they hold a master row without all of its part rows ([`part_integrity` in each direction](diagram.md#part_integrity-in-each-direction)). Every downward result without `max_steps`, in every mode, can be deleted. `"ignore"` breaks entity integrity on purpose: the shapes show where it splits an instance, marked *Warns*, which is exactly where `"enforce"` raises in *down* and *up*; an expansion that splits an instance logs a warning while it is built ([The `"ignore"` warning](diagram.md#the-ignore-warning)); use it only when you intend to split a master from its parts.
- **Bounds.** The B shapes, and some rows of K7, pass `max_steps` ([Bounded expansions](diagram.md#bounded-expansions-max_steps)), written as, for example, *down, `max_steps=1`*.
- **Schemas.** Each shape is its own schema, declared with `schema = dj.Schema(...)`; table names repeat across shapes. Tables are `dj.Manual` unless the shape says otherwise.
- **Rows** are written as primary-key tuples, in the order of the primary key. When a column outside the primary key matters, it follows a semicolon: `(1, 2; NULL)` is a row with primary key `(1, 2)` whose foreign-key column is NULL.
- **Results** list every table in the diagram's [table-level node set](diagram.md#the-table-level-node-set). *none* means the table is a node with zero rows.

| ID | Shape | What it pins down |
|---|---|---|
| [S1](#s1-identity-foreign-key-in-the-primary-key) | Identity foreign key in the primary key | The base case: a condition on the parent's key is passed unchanged |
| [S2](#s2-secondary-foreign-key) | Secondary foreign key | Upward crossing is a restriction |
| [S3](#s3-nullable-foreign-key-sharing-a-primary-key-column) | Nullable foreign key sharing a primary-key column | A foreign key with a NULL column references nothing |
| [S4](#s4-renamed-foreign-key) | Renamed foreign key | Crossing through `attr_map`, not by name |
| [S5](#s5-parallel-foreign-keys) | Parallel foreign keys | Separate edges combine with OR |
| [S6](#s6-diamond-with-a-shared-key) | Diamond with a shared key | Paths combine by union |
| [S7](#s7-diamond-reached-through-a-secondary-foreign-key) | Diamond reached through a secondary foreign key | A row reached only through its secondary reference |
| [G1](#g1-part-to-master-lift) | Part-to-master lift | The lift is existential |
| [G2](#g2-part-of-part-with-two-chains) | Part-of-part with two chains | The lift is one step on the master key |
| [G3](#g3-a-second-renamed-foreign-key-to-its-own-master) | A second, renamed foreign key to its own master | Refused at declaration in 2.4 ([X3](#x3-part-references-that-leave-the-entity-instance-refused-at-declaration)); declared earlier, the renamed reference is an ordinary foreign key |
| [G4](#g4-renamed-sibling-foreign-key-chained-across-three-instances) | Renamed sibling foreign key, chained across three instances | Refused at declaration in 2.4 ([X3](#x3-part-references-that-leave-the-entity-instance-refused-at-declaration)); declared earlier, the group takes a fixpoint across instances |
| [G5](#g5-merge-table) | Merge table | A trace reaches the parts of an ancestor master |
| [G6](#g6-a-part-its-master-does-not-own) | A part with no required foreign key to its master | A part with only a nullable reference to its master is refused at declaration from 2.4; one declared earlier is a plain table |
| [G7](#g7-part-of-part-with-renamed-attributes) | Part-of-part with renamed attributes | The lift renames the attributes that carry the master's key |
| [G8](#g8-two-chains-to-the-master-that-disagree) | Two chains to the master that disagree | Refused at declaration in 2.4 ([X3](#x3-part-references-that-leave-the-entity-instance-refused-at-declaration)); declared earlier, the unrenamed master reference decides the instance |
| [G9](#g9-part-with-its-own-primary-key) | Part with its own primary key | A required secondary foreign key to the master is enough to belong to it |
| [K1](#k1-seed-restricted-by-a-descendant) | Seed restricted by a descendant | Seeds are materialized before deleting |
| [K2](#k2-self-referencing-seed) | Self-referencing seed | Same, for a seed that reads its own table |
| [K3](#k3-seed-kinds-give-the-same-rows) | Seed kinds give the same rows | Dict, list, string, subquery, `AndList`, `Not`; projections and joins are refused |
| [K4](#k4-djtop-seed) | `dj.Top` seed | `Top` is replaced by its keys |
| [K5](#k5-empty-seeds) | Empty seeds | Nothing in, nothing out |
| [K6](#k6-unrestricted-seed) | Unrestricted seed | All rows, and a warning for a dict that names no attribute |
| [K7](#k7-diagram-seeds) | Diagram seeds | Every node's rows are seeds; `dj.Diagram(T & cond)` keeps its rows; a downward expansion closes a diagram again |
| [K8](#k8-diagram-difference) | Diagram difference | `d1 - d2` removes rows by primary key and keeps every node; a cascade minus a trace can be deleted, a cascade minus a cascade or a restricted table cannot |
| [B1](#b1-bounded-expansions-on-a-diamond) | Bounded expansions on a diamond | `max_steps` is a distance from the seed; the one-step neighborhood, a sum of a downward and an upward expansion, differs from two expansions in turn |
| [B2](#b2-a-bounded-expansion-through-a-group) | A bounded expansion through a group | Foreign keys between members of an entity instance cost no step, in every mode |
| [X1](#x1-unloaded-downstream-schema) | Unloaded downstream schema | Schemas are discovered through foreign keys |
| [X2](#x2-group-cycle-refused-at-declaration) | Group cycle refused at declaration | An invalid schema in every version: the graph of groups stays acyclic |
| [X3](#x3-part-references-that-leave-the-entity-instance-refused-at-declaration) | Part references that leave the entity instance, refused at declaration | Every foreign key inside a group stays inside one entity instance (G3, G4, G8) |

---

## Foreign-key shapes

### S1. Identity foreign key in the primary key

```python
@schema
class Subject(dj.Manual):
    definition = """
    subject_id : int32
    """


@schema
class Session(dj.Manual):
    definition = """
    -> Subject
    session_id : int32
    """
```

| Table | Columns | Rows |
|---|---|---|
| `Subject` | `subject_id` | 1, 2 |
| `Session` | `subject_id, session_id` | (1, 1), (1, 2), (2, 1) |

| Seed | Direction | Rows returned |
|---|---|---|
| `Subject & {"subject_id": 1}` | down | `Subject`: 1<br>`Session`: (1, 1), (1, 2) |
| `Session & {"session_id": 1}` | up | `Session`: (1, 1), (2, 1)<br>`Subject`: 1, 2 |

**Why.** The foreign key embeds the parent's whole key under the same names, in the child's primary key, so the key `{"subject_id": 1}`, which reads only `Subject`'s primary key, is passed to `Session` unchanged ([R1, down](diagram.md#down-from-a-parent-to-a-child)). Upward, `Subject` is restricted by the restricted sessions, which reference subjects 1 and 2.

### S2. Secondary foreign key

```python
@schema
class Rig(dj.Lookup):
    definition = """
    rig_id : int32
    """


@schema
class Session(dj.Manual):
    definition = """
    session_id : int32
    ---
    -> Rig
    """
```

| Table | Columns | Rows |
|---|---|---|
| `Rig` | `rig_id` | 1, 2, 3 |
| `Session` | `session_id; rig_id` | (1; 1), (2; 1), (3; 2) |

| Seed | Direction | Rows returned |
|---|---|---|
| `Rig & {"rig_id": 1}` | down | `Rig`: 1<br>`Session`: 1, 2 |
| `Session & {"session_id": 3}` | up | `Session`: 3<br>`Rig`: 2 |

**Why.** Downward, the key reads only `rig_id`, `Rig`'s primary key, and the foreign key is required, so it is passed to `Session` unchanged, although the foreign key is secondary. Upward, the seed's key names `session_id`, which the foreign key does not carry: `Rig` is restricted by the restricted session's `rig_id`, giving rig 2. Relabeling the dict would drop `session_id` and select every rig.

### S3. Nullable foreign key sharing a primary-key column

```python
@schema
class Subject(dj.Manual):
    definition = """
    subject_id : int32
    """


@schema
class Surgery(dj.Manual):
    definition = """
    -> Subject
    surgery_id : int32
    """


@schema
class Session(dj.Manual):
    definition = """
    -> Subject
    session_id : int32
    ---
    -> [nullable] Surgery
    """
```

`Session`'s foreign key to `Surgery` is `(subject_id, surgery_id)`. It shares `subject_id` with `Session`'s primary key, so only `surgery_id` can be NULL.

| Table | Columns | Rows |
|---|---|---|
| `Subject` | `subject_id` | 1, 2 |
| `Surgery` | `subject_id, surgery_id` | (1, 1), (1, 2), (2, 1) |
| `Session` | `subject_id, session_id; surgery_id` | (1, 1; 1), (1, 2; NULL), (1, 3; 2), (2, 1; 1) |

| Seed | Direction | Rows returned |
|---|---|---|
| `Surgery & {"subject_id": 1}` | down | `Surgery`: (1, 1), (1, 2)<br>`Session`: (1, 1), (1, 3) |
| `Session & {"subject_id": 1, "session_id": 2}` | up | `Session`: (1, 2)<br>`Subject`: 1<br>`Surgery`: none |

**Why.** Session (1, 2) has `subject_id` set and `surgery_id` NULL, so it references no surgery ([nullable references](diagram.md#nullable-references)). Downward, the foreign key is nullable, so the key `{"subject_id": 1}` is not passed: `Session` is restricted by the subquery `(subject_id, surgery_id) IN (SELECT subject_id, surgery_id FROM Surgery WHERE subject_id = 1)`, which never matches the NULL in session (1, 2); a passed condition would also delete session (1, 2) ([#1590](https://github.com/datajoint/datajoint-python/issues/1590)). Upward, session (1, 2) reaches its subject but no surgery.

### S4. Renamed foreign key

```python
@schema
class Neuron(dj.Manual):
    definition = """
    neuron_id : int32
    """


@schema
class Input(dj.Manual):
    definition = """
    -> Neuron.proj(source_id="neuron_id")
    input_id : int32
    ---
    neuron_id : int32   # a local label, not a foreign key
    """
```

`Input` holds the referenced neuron as `source_id`, and also has an unrelated attribute that happens to be named `neuron_id`.

| Table | Columns | Rows |
|---|---|---|
| `Neuron` | `neuron_id` | 1, 2, 3 |
| `Input` | `source_id, input_id; neuron_id` | (1, 1; 2), (1, 2; 3), (2, 1; 1), (3, 1; 1) |

| Seed | Direction | Rows returned |
|---|---|---|
| `Neuron & {"neuron_id": 1}` | down | `Neuron`: 1<br>`Input`: (1, 1), (1, 2) |
| `Input & {"source_id": 2, "input_id": 1}` | up | `Input`: (2, 1)<br>`Neuron`: 2 |

**Why.** A renamed foreign key is crossed through its `attr_map` (`source_id` ↔ `neuron_id`), never by attribute name. The key `{"neuron_id": 1}` reads only `Neuron`'s primary key, so it is passed to `Input` renamed, as `{"source_id": 1}`. Applied by name, it would match the unrelated label and select inputs (2, 1) and (3, 1).

### S5. Parallel foreign keys

```python
@schema
class Neuron(dj.Manual):
    definition = """
    neuron_id : int32
    """


@schema
class Synapse(dj.Manual):
    definition = """
    -> Neuron
    -> Neuron.proj(target_id="neuron_id")
    """
```

| Table | Columns | Rows |
|---|---|---|
| `Neuron` | `neuron_id` | 1, 2, 3 |
| `Synapse` | `neuron_id, target_id` | (1, 2), (2, 3), (3, 1) |

| Seed | Direction | Rows returned |
|---|---|---|
| `Neuron & {"neuron_id": 1}` | down | `Neuron`: 1<br>`Synapse`: (1, 2), (3, 1) |
| `Synapse & {"neuron_id": 1, "target_id": 2}` | up | `Synapse`: (1, 2)<br>`Neuron`: 1, 2 |
| `Neuron & {"neuron_id": 1}` | down, then up | `Neuron`: 1, 2, 3<br>`Synapse`: (1, 2), (3, 1) |

**Why.** The two foreign keys are separate edges, and a synapse is reached if either one references neuron 1; combining them with AND would select only synapses from neuron 1 to itself, of which there are none. *down, then up* adds neurons 2 and 3, the other ends of the exported synapses; `D(S) ∪ U(S)` would leave them out.

### S6. Diamond with a shared key

```python
@schema
class Subject(dj.Manual):
    definition = """
    subject_id : int32
    """


@schema
class Session(dj.Manual):
    definition = """
    -> Subject
    session_id : int32
    """


@schema
class Implant(dj.Manual):
    definition = """
    -> Subject
    implant_id : int32
    """


@schema
class Recording(dj.Manual):
    definition = """
    -> Session
    -> Implant
    """
```

`Recording` inherits `subject_id` through both parents, as one shared column.

| Table | Columns | Rows |
|---|---|---|
| `Subject` | `subject_id` | 1, 2 |
| `Session` | `subject_id, session_id` | (1, 1), (1, 2), (2, 1) |
| `Implant` | `subject_id, implant_id` | (1, 1), (1, 2), (2, 1) |
| `Recording` | `subject_id, session_id, implant_id` | (1, 1, 1), (1, 2, 2), (2, 1, 1) |

| Seed | Direction | Rows returned |
|---|---|---|
| `Subject & {"subject_id": 1}` | down | `Subject`: 1<br>`Session`: (1, 1), (1, 2)<br>`Implant`: (1, 1), (1, 2)<br>`Recording`: (1, 1, 1), (1, 2, 2) |
| `Implant & {"subject_id": 1, "implant_id": 1}` | down | `Implant`: (1, 1)<br>`Recording`: (1, 1, 1) |
| `Implant & {"subject_id": 1, "implant_id": 1}` | down, then up | `Implant`: (1, 1)<br>`Recording`: (1, 1, 1)<br>`Subject`: 1<br>`Session`: (1, 1) |
| `Recording & {"subject_id": 1, "session_id": 2, "implant_id": 2}` | up | `Recording`: (1, 2, 2)<br>`Session`: (1, 2)<br>`Implant`: (1, 2)<br>`Subject`: 1 |

**Why.** From `Subject`, both paths carry the same `subject_id`, and their union is the result; nothing is intersected. *down, then up* from the implant adds session (1, 1), the other parent of the exported recording, and the subject.

### S7. Diamond reached through a secondary foreign key

```python
@schema
class Lab(dj.Manual):
    definition = """
    lab_id : int32
    """


@schema
class Rig(dj.Manual):
    definition = """
    rig_id : int32
    ---
    -> Lab
    """


@schema
class Session(dj.Manual):
    definition = """
    -> Lab
    session_id : int32
    ---
    -> Rig
    """
```

A session belongs to a lab through its primary key and uses a rig, which may belong to another lab, through a secondary foreign key. `Session`'s own `lab_id` and its rig's `lab_id` are independent.

| Table | Columns | Rows |
|---|---|---|
| `Lab` | `lab_id` | 1, 2 |
| `Rig` | `rig_id; lab_id` | (10; 1), (20; 2) |
| `Session` | `lab_id, session_id; rig_id` | (1, 1; 20), (2, 1; 10), (2, 2; 20) |

| Seed | Direction | Rows returned |
|---|---|---|
| `Lab & {"lab_id": 1}` | down | `Lab`: 1<br>`Rig`: 10<br>`Session`: (1, 1), (2, 1) |
| `Session & {"lab_id": 2, "session_id": 1}` | up | `Session`: (2, 1)<br>`Rig`: 10<br>`Lab`: 1, 2 |
| `Rig & {"rig_id": 10}` | down, then up | `Rig`: 10<br>`Session`: (2, 1)<br>`Lab`: 1, 2 |

**Why.** Session (2, 1) belongs to lab 2 but uses rig 10 of lab 1, so it reaches the seed only through `Rig`. The key on `Rig`, `{"lab_id": 1}`, passed from `Lab`, reads `lab_id`, a secondary attribute of `Rig` that `Session`'s foreign key to `Rig` does not carry, so it is not passed again: `Session` takes `rig_id IN (SELECT rig_id FROM Rig WHERE lab_id = 1)`, OR `lab_id = 1` passed from `Lab` itself. Passing the key on `Rig` would match sessions on their own `lab_id` and miss session (2, 1), and the DELETE on `Rig` would then fail on its foreign key.

---

## Group shapes

### G1. Part-to-master lift

```python
@schema
class Session(dj.Manual):
    definition = """
    session_id : int32
    """

    class Trial(dj.Part):
        definition = """
        -> master
        trial_id : int32
        """


@schema
class Review(dj.Manual):
    definition = """
    -> Session
    review_id : int32
    """
```

| Table | Columns | Rows |
|---|---|---|
| `Session` | `session_id` | 1, 2, 3 |
| `Session.Trial` | `session_id, trial_id` | (1, 1), (1, 2), (2, 1), (3, 1) |
| `Review` | `session_id, review_id` | (1, 1), (2, 1) |

| Seed | Direction | Rows returned |
|---|---|---|
| `Session.Trial & {"trial_id": 2}` | down | `Session.Trial`: (1, 1), (1, 2)<br>`Session`: 1<br>`Review`: (1, 1) |
| `Session.Trial & {"trial_id": 2}` | up | `Session.Trial`: (1, 1), (1, 2)<br>`Session`: 1 |

**Why.** The lift selects the sessions that have a matching trial, `Session & (Session.Trial & {"trial_id": 2})`: only session 1. Sessions 2 and 3, and review (2, 1), are untouched. Through 2.3.4, the upward copy of `trial_id = 2` named no attribute of `Session` and selected every session; 2.3.5 fixed it ([#1591](https://github.com/datajoint/datajoint-python/issues/1591)). Upward, the instance is read whole, so trial (1, 1) comes with trial (1, 2).

The same seed in each `part_integrity` mode:

| `part_integrity` | *down* | *up* |
|---|---|---|
| `"cascade"` | The *down* rows above | The *up* rows above |
| `"enforce"` | Raises: `D1` is `Session.Trial`: (1, 2), a part row without its master, session 1 | Raises: `U1` holds session 1 without its trial (1, 1) |
| `"ignore"` | Warns. `Session.Trial`: (1, 2) | Warns. `Session.Trial`: (1, 2)<br>`Session`: 1 |

`(Session.Trial & {"trial_id": 2}).delete()` uses the default, `"cascade"`, and deletes the *down* rows: session 1, both its trials, and review (1, 1). With `part_integrity="enforce"` it raises before deleting anything, as it did by default through 2.3.7; with `part_integrity="ignore"` building the cascade warns, and the delete removes trial (1, 2) only, and leaves session 1 with trial (1, 1). With `"ignore"`, the only node downward is `Session.Trial`, because the node set has no group step; upward, the nodes are `Session.Trial` and `Session`.

### G2. Part-of-part with two chains

```python
@schema
class Ext(dj.Manual):
    definition = """
    ext_id : int32
    """


@schema
class Master(dj.Manual):
    definition = """
    master_id : int32
    """

    class Q(dj.Part):
        definition = """
        -> master
        q_id : int32
        ---
        -> Ext
        """

    class P(dj.Part):
        definition = """
        -> master
        p_id : int32
        ---
        -> Master.Q
        -> Ext
        """
```

`Master.P` is reachable from `Master` through two chains: directly, and through `Master.Q`. Each part also references `Ext`.

| Table | Columns | Rows |
|---|---|---|
| `Ext` | `ext_id` | 1, 2 |
| `Master` | `master_id` | 1, 2, 3 |
| `Master.Q` | `master_id, q_id; ext_id` | (1, 10; 1), (2, 20; 2), (3, 30; 2) |
| `Master.P` | `master_id, p_id; q_id, ext_id` | (1, 100; 10, 2), (2, 200; 20, 1), (3, 300; 30, 2) |

| Seed | Direction | Rows returned |
|---|---|---|
| `Ext & {"ext_id": 1}` | down | `Ext`: 1<br>`Master.Q`: (1, 10), (2, 20)<br>`Master.P`: (1, 100), (2, 200)<br>`Master`: 1, 2 |
| `Master.P & {"master_id": 1, "p_id": 100}` | up | `Master.P`: (1, 100)<br>`Master`: 1<br>`Master.Q`: (1, 10)<br>`Ext`: 1, 2 |

**Why.** Downward, `Ext` 1 reaches Q (1, 10) and P (2, 200), which lift to masters 1 and 2; each master brings its whole instance, and master 3 is untouched. The lift is one step on `master_id`, which every part row carries, so the second chain needs no separate walk. Upward, the instance of P (1, 100) includes Q (1, 10), and the two parts reference `Ext` 1 and 2.

The same seeds in each `part_integrity` mode:

| `part_integrity` | *down* from `Ext & {"ext_id": 1}` | *up* from `Master.P & {"master_id": 1, "p_id": 100}` |
|---|---|---|
| `"cascade"` | The *down* rows above | The *up* rows above |
| `"enforce"` | Raises: `D1` holds Q (1, 10), reached through `ext_id`, without master 1, which is not a node | The *up* rows above. Does not raise: P (1, 100) reaches Q (1, 10) and master 1 by foreign keys, and they are all of master 1's part rows |
| `"ignore"` | Warns. `Ext`: 1<br>`Master.Q`: (1, 10)<br>`Master.P`: (1, 100), (2, 200) | The *up* rows above. No warning |

Downward with `"ignore"`, `Ext` 1 reaches Q (1, 10) and P (2, 200), and Q (1, 10) reaches P (1, 100); `Master` is not a node, since it is not a descendant of `Ext`.

### G3. A second, renamed foreign key to its own master

```python
@schema
class Session(dj.Manual):
    definition = """
    session_id : int32
    """

    class Link(dj.Part):
        definition = """
        -> master
        link_id : int32
        ---
        -> master.proj(other_session="session_id")
        """
```

!!! version-changed "Refused in 2.4"
    A part cannot reference another row of its master table. Declaring it raises `DataJointError` before any table is created ([X3](#x3-part-references-that-leave-the-entity-instance-refused-at-declaration)). The rows below are those of a part declared before 2.4, which loads with a warning: its renamed reference is an ordinary foreign key, and the group is closed by a local fixpoint under `"cascade"` ([Parts declared before 2.4 that 2.4 refuses](diagram.md#parts-declared-before-24-that-24-refuses)). The repair moves the reference to a table downstream of the master.

`Session.Link` belongs to its master through `-> master`, so the attribute that carries the master's key is `session_id`. It points to another session through a second, renamed foreign key, `other_session`, which maps a different attribute onto the master's key.

| Table | Columns | Rows |
|---|---|---|
| `Session` | `session_id` | 1, 2, 3 |
| `Session.Link` | `session_id, link_id; other_session` | (1, 1; 2), (3, 1; 1) |

| Seed | Direction | Rows returned |
|---|---|---|
| `Session.Link & {"session_id": 1}` | down | `Session.Link`: (1, 1), (3, 1)<br>`Session`: 1, 3 |
| `Session.Link & {"session_id": 1}` | up | `Session.Link`: (1, 1)<br>`Session`: 1, 2 |

**Why.** Link (1, 1) lifts through `session_id` to session 1, not to session 2. Deleting session 1 then deletes link (3, 1), which points to it, and so the rest of instance 3. Upward, link (1, 1) reads session 2, a parent, but not link (3, 1), a child. The second foreign key maps `other_session`, not `session_id`, onto the master's key; it can leave the entity instance, so the group is closed by a local fixpoint ([Parts declared before 2.4 that 2.4 refuses](diagram.md#parts-declared-before-24-that-24-refuses)). Here, the master keys of the delete grow as {1}, {1, 3}, and a third round adds nothing.

In each `part_integrity` mode, *down* from `Session & {"session_id": 1}` and *up* from the seed above:

| `part_integrity` | *down* from `Session & {"session_id": 1}` | *up* from `Session.Link & {"session_id": 1}` |
|---|---|---|
| `"cascade"` | `Session`: 1, 3<br>`Session.Link`: (1, 1), (3, 1) | The *up* rows above |
| `"enforce"` | Raises: `D1` holds link (3, 1), reached through `other_session`, without session 3 | `Session.Link`: (1, 1)<br>`Session`: 1, 2. Does not raise: session 1's only link is held, and session 2 has none |
| `"ignore"` | Warns. `Session`: 1<br>`Session.Link`: (1, 1), (3, 1) | The same rows as `"enforce"`. No warning |

`Diagram.cascade(Session & {"session_id": 1}, part_integrity="enforce")` therefore raises, and so does `(Session & {"session_id": 1}).delete(part_integrity="enforce")`, before deleting anything; `(Session & {"session_id": 1}).delete()`, with the default `"cascade"`, deletes sessions 1 and 3 and their links. With `"ignore"`, building the cascade warns, and the delete removes link (3, 1) and leaves session 3 without it. Upward, the check of `"enforce"` passes, the rows equal those of `"cascade"`, and `"ignore"` does not warn. With `"enforce"` and `"ignore"`, nothing iterates.

### G4. Renamed sibling foreign key, chained across three instances

```python
@schema
class Run(dj.Manual):
    definition = """
    run_id : int32
    """

    class Step(dj.Part):
        definition = """
        -> master
        step_id : int32
        """

    class Carry(dj.Part):
        definition = """
        -> master
        carry_id : int32
        ---
        -> Run.Step.proj(prev_run="run_id", prev_step="step_id")
        """
```

!!! version-changed "Refused in 2.4"
    A part cannot reference a part row of another entity instance. Declaring it raises `DataJointError` before any table is created ([X3](#x3-part-references-that-leave-the-entity-instance-refused-at-declaration)). The rows below are those of a part declared before 2.4, which loads with a warning: its renamed reference is an ordinary foreign key, and the group is closed by a local fixpoint under `"cascade"` ([Parts declared before 2.4 that 2.4 refuses](diagram.md#parts-declared-before-24-that-24-refuses)). The repair moves the reference to a table downstream of the master.

A `Carry` row of one run references a `Step` row of an earlier run.

| Table | Columns | Rows |
|---|---|---|
| `Run` | `run_id` | 1, 2, 3, 4 |
| `Run.Step` | `run_id, step_id` | (1, 1), (2, 1), (3, 1), (4, 1) |
| `Run.Carry` | `run_id, carry_id; prev_run, prev_step` | (2, 1; 1, 1), (3, 1; 2, 1) |

| Seed | Direction | Rows returned |
|---|---|---|
| `Run & {"run_id": 1}` | down | `Run`: 1, 2, 3<br>`Run.Step`: (1, 1), (2, 1), (3, 1)<br>`Run.Carry`: (2, 1), (3, 1) |
| `Run & {"run_id": 2}` | down | `Run`: 2, 3<br>`Run.Step`: (2, 1), (3, 1)<br>`Run.Carry`: (2, 1), (3, 1) |
| `Run & {"run_id": 2}` | up | `Run`: 1, 2<br>`Run.Step`: (1, 1), (2, 1)<br>`Run.Carry`: (2, 1) |
| `Run & {"run_id": 2}` | down, then up | `Run`: 1, 2, 3<br>`Run.Step`: (1, 1), (2, 1), (3, 1)<br>`Run.Carry`: (2, 1), (3, 1) |

**Why.** Deleting run 1 deletes step (1, 1), so carry (2, 1), which references it, and so the rest of run 2; that reaches carry (3, 1) and run 3. Run 4 is untouched. One pass over the group would stop at run 1. `Carry`'s reference to `Step` maps `prev_run`, not `run_id`, the attribute that carries the master's key in `Carry`, onto `Step`'s `run_id`, so the engine closes the group by a local fixpoint: it repeats the group step until the master keys stop growing. They grow as {1}, {1, 2}, {1, 2, 3}, and a fourth round adds nothing. Upward the chain runs the other way, from run 2 back to run 1.

In each `part_integrity` mode:

| `part_integrity` | *down* from `Run & {"run_id": 1}` | *up* from `Run & {"run_id": 2}` |
|---|---|---|
| `"cascade"` | The first row above | The third row above |
| `"enforce"` | Raises: `D1` holds carry (2, 1), reached from step (1, 1), without run 2 | Raises: `U1` holds run 2 without step (2, 1) and carry (2, 1) |
| `"ignore"` | Warns. `Run`: 1<br>`Run.Step`: (1, 1)<br>`Run.Carry`: (2, 1) | Warns. `Run`: 2 |

`(Run & {"run_id": 1}).delete()` uses the default, `"cascade"`, and deletes the rows of the `"cascade"` row: runs 1, 2, and 3, with their steps and carries. With `part_integrity="enforce"`, it raises, naming `Run.Carry` and `Run`, before deleting anything. With `"ignore"`, building the cascade warns, and the delete removes run 1, step (1, 1), and carry (2, 1), and leaves run 2 without its carry. Upward, `Run` has no parents, so `U1` is the seed alone.

### G5. Merge table

```python
@schema
class EphysSource(dj.Manual):
    definition = """
    ephys_id : int32
    """


@schema
class ImagingSource(dj.Manual):
    definition = """
    imaging_id : int32
    """


@schema
class Recording(dj.Manual):
    definition = """
    recording_id : int32
    """

    class Ephys(dj.Part):
        definition = """
        -> master
        ---
        -> EphysSource
        """

    class Imaging(dj.Part):
        definition = """
        -> master
        ---
        -> ImagingSource
        """


@schema
class Analysis(dj.Manual):
    definition = """
    -> Recording
    """
```

`Recording` merges two upstream sources: each recording has one part row, which names its source.

| Table | Columns | Rows |
|---|---|---|
| `EphysSource` | `ephys_id` | 1, 2 |
| `ImagingSource` | `imaging_id` | 1 |
| `Recording` | `recording_id` | 1, 2, 3 |
| `Recording.Ephys` | `recording_id; ephys_id` | (1; 1), (2; 2) |
| `Recording.Imaging` | `recording_id; imaging_id` | (3; 1) |
| `Analysis` | `recording_id` | 1, 2, 3 |

| Seed | Direction | Rows returned |
|---|---|---|
| `Analysis & {"recording_id": 1}` | up | `Analysis`: 1<br>`Recording`: 1<br>`Recording.Ephys`: 1<br>`Recording.Imaging`: none<br>`EphysSource`: 1<br>`ImagingSource`: none |
| `EphysSource & {"ephys_id": 2}` | down | `EphysSource`: 2<br>`Recording.Ephys`: 2<br>`Recording`: 2<br>`Recording.Imaging`: none<br>`Analysis`: 2 |

```python
trace = dj.Diagram.trace(Analysis & {"recording_id": 1})
trace[EphysSource]      # ephys source 1
trace[ImagingSource]    # empty: a node with zero rows, not an error
```

**Why.** Upward, recording 1 brings its whole instance. Its `Ephys` part row references the source that produced the recording, so `trace[EphysSource]` resolves ([#1481](https://github.com/datajoint/datajoint-python/issues/1481)). Downward, deleting ephys source 2 deletes the part row that names it, so the whole of recording 2, and its analysis.

In each `part_integrity` mode:

| `part_integrity` | *down* from `EphysSource & {"ephys_id": 2}` | *up* from `Analysis & {"recording_id": 1}` |
|---|---|---|
| `"cascade"` | The second row above | The first row above |
| `"enforce"` | Raises: `D1` holds `Recording.Ephys`: 2 without recording 2 | Raises: `U1` holds recording 1 without its part row `Recording.Ephys`: 1 |
| `"ignore"` | Warns. `EphysSource`: 2<br>`Recording.Ephys`: 2 | Warns. `Analysis`: 1<br>`Recording`: 1 |

`(EphysSource & {"ephys_id": 2}).delete()` uses the default, `"cascade"`, and deletes the rows of the `"cascade"` row: the source, the whole of recording 2, and its analysis. With `part_integrity="enforce"`, it raises before deleting anything, because the part row would go without its master. With `"ignore"`, building the cascade warns, and the delete removes the source and the part row, and leaves recording 2 with no source and its analysis in place. Upward, a trace with `"ignore"` stops at `Recording`: `EphysSource` is not a node, so `trace[EphysSource]` raises. This is the shape that makes `"cascade"` the default of `trace()`.

### G6. A part with no required foreign key to its master {#g6-a-part-its-master-does-not-own}

```python
@schema
class Probe(dj.Manual):
    definition = """
    probe_id : int32
    """

    class Channel(dj.Part):
        definition = """
        channel_id : int32
        ---
        -> [nullable] master
        """
```

`Probe.Channel` references its master only through a nullable foreign key, so it has no chain of required foreign keys to its master, and does not belong to it.

**Result.** From 2.4, declaring `Probe.Channel` raises `DataJointError` before any table is created ([#1619](https://github.com/datajoint/datajoint-python/issues/1619)): a part must reference its master through a foreign key that is not nullable, directly or through other parts of the same master. A part with no reference to the master at all is refused the same way. Declaring the reference as required, `-> master`, in the primary key or below `---` ([G9](#g9-part-with-its-own-primary-key)), or renamed as `-> master.proj(host_id="probe_id")`, makes it a part of its master.

A part like this declared before 2.4 loads with a warning, once per table and process, and is traversed as a plain table: no lift and no entity instance. For ordering only, it stays with its master's group, as through 2.3 ([Parts declared before 2.4 that 2.4 refuses](diagram.md#parts-declared-before-24-that-24-refuses)). With these rows:

| Table | Columns | Rows |
|---|---|---|
| `Probe` | `probe_id` | 1, 2 |
| `Probe.Channel` | `channel_id; probe_id` | (1; 1), (2; 1), (3; 2), (4; NULL) |

| Seed | Direction | Rows returned |
|---|---|---|
| `Probe.Channel & {"channel_id": 1}` | down | `Probe.Channel`: 1 |
| `Probe.Channel & {"channel_id": 1}` | up | `Probe.Channel`: 1<br>`Probe`: 1 |
| `Probe & {"probe_id": 1}` | down | `Probe`: 1<br>`Probe.Channel`: 1, 2 |

**Why.** As a plain table, the channel reaches its probe only as a parent: downward nothing lifts, and upward channel 2 is not part of channel 1's instance. Deleting the probe still deletes its channels, as children; channel 4, which references no probe, is never reached from one. With `part_integrity="enforce"`, the cascade from channel 1 does not raise, because the check applies only to parts with a chain of required foreign keys to their master, and deleting channel 1 deletes it alone.

### G7. Part-of-part with renamed attributes

The part-of-part shape of [#1429](https://github.com/datajoint/datajoint-python/issues/1429), Case 1:

```python
@schema
class Master(dj.Manual):
    definition = """
    master_id : int32
    """

    class PartA(dj.Part):
        definition = """
        -> master
        part_a_id : int32
        """

    class PartB(dj.Part):
        definition = """
        -> Master.PartA.proj(src_master="master_id", src_part="part_a_id")
        part_b_id : int32
        """


@schema
class Report(dj.Manual):
    definition = """
    -> Master
    report_id : int32
    """
```

`PartB` has no attribute named `master_id`. It belongs to its master through its required foreign key to `PartA`, which references the master, and the attribute that carries the master's key is `src_master`, which that foreign key maps onto `PartA`'s `master_id`.

| Table | Columns | Rows |
|---|---|---|
| `Master` | `master_id` | 1, 2, 3 |
| `Master.PartA` | `master_id, part_a_id` | (1, 10), (1, 11), (2, 20) |
| `Master.PartB` | `src_master, src_part, part_b_id` | (1, 10, 100), (1, 11, 110), (2, 20, 200) |
| `Report` | `master_id, report_id` | (1, 1), (2, 1) |

| Seed | Direction | Rows returned |
|---|---|---|
| `Master.PartB & {"part_b_id": 100}` | down | `Master.PartB`: (1, 10, 100), (1, 11, 110)<br>`Master`: 1<br>`Master.PartA`: (1, 10), (1, 11)<br>`Report`: (1, 1) |
| `Master.PartB & {"part_b_id": 100}` | up | `Master.PartB`: (1, 10, 100), (1, 11, 110)<br>`Master`: 1<br>`Master.PartA`: (1, 10), (1, 11) |

**Why.** The lift renames `src_master` onto the master's key, `Master & R(PartB).proj(master_id="src_master")`, and selects master 1 in one step. Master 1 brings its whole instance, including part B row (1, 11, 110), which the seed did not name, and, downward, its report. The foreign key from `PartB` to `PartA` maps `src_master` onto `PartA`'s `master_id`, the attribute that carries the master's key there, as the schema rules require, so the group takes one pass.

In each `part_integrity` mode, from the same seed:

| `part_integrity` | *down* | *up* |
|---|---|---|
| `"cascade"` | The *down* rows above | The *up* rows above |
| `"enforce"` | Raises: `D1` is part B row (1, 10, 100), without master 1 | Raises: `U1` holds master 1 without part A row (1, 11) and part B row (1, 11, 110) |
| `"ignore"` | Warns. `Master.PartB`: (1, 10, 100) | Warns. `Master.PartB`: (1, 10, 100)<br>`Master.PartA`: (1, 10)<br>`Master`: 1 |

`(Master.PartB & {"part_b_id": 100}).delete()` uses the default, `"cascade"`, and deletes the *down* rows: the whole of master 1's instance and its report. With `part_integrity="enforce"`, it raises before deleting anything, naming `Master.PartB` and `Master`, as in [G1](#g1-part-to-master-lift). Upward with `"ignore"`, part B row (1, 10, 100) reaches its master through part A row (1, 10), along its chain of required foreign keys.

### G8. Two chains to the master that disagree

```python
@schema
class Session(dj.Manual):
    definition = """
    session_id : int32
    """

    class Comparison(dj.Part):
        definition = """
        -> master
        -> master.proj(ref_session="session_id")
        """
```

!!! version-changed "Refused in 2.4"
    A part has one route to its master's key: two foreign keys to the master that map its key onto different attributes are refused. Declaring it raises `DataJointError` before any table is created ([X3](#x3-part-references-that-leave-the-entity-instance-refused-at-declaration)). The rows below are those of a part declared before 2.4, which loads with a warning: its renamed reference is an ordinary foreign key, and the group is closed by a local fixpoint under `"cascade"` ([Parts declared before 2.4 that 2.4 refuses](diagram.md#parts-declared-before-24-that-24-refuses)). The repair moves the reference to a table downstream of the master.

Each comparison relates its session to a reference session. Both foreign keys are in the primary key and reference the master, so `Session.Comparison` has two chains to its master, and they map the master's key onto different attributes: `session_id` and `ref_session`. Declared before 2.4, the unrenamed reference, `-> master`, decides the instance: the attribute that carries the master's key is `session_id`. The other chain is an ordinary foreign key that can leave the entity instance, so the group is closed by a local fixpoint. In 2.4, declare the comparison as a table of its own, downstream of `Session`, with the same two foreign keys.

| Table | Columns | Rows |
|---|---|---|
| `Session` | `session_id` | 1, 2, 3, 4 |
| `Session.Comparison` | `session_id, ref_session` | (1, 2), (2, 3) |

| Seed | Direction | Rows returned |
|---|---|---|
| `Session.Comparison & {"session_id": 1}` | down | `Session.Comparison`: (1, 2)<br>`Session`: 1 |
| `Session & {"session_id": 3}` | down | `Session`: 1, 2, 3<br>`Session.Comparison`: (1, 2), (2, 3) |
| `Session.Comparison & {"session_id": 1}` | up | `Session.Comparison`: (1, 2), (2, 3)<br>`Session`: 1, 2, 3 |

**Why.** Comparison (1, 2) lifts to session 1, through `session_id`, and not to session 2. Downward from session 3, comparison (2, 3) references it, so the delete takes the whole of session 2's instance; comparison (1, 2) references session 2, so the delete takes session 1 as well. Session 4 is untouched. Upward, comparison (1, 2) depends on sessions 1 and 2, and session 2's instance brings comparison (2, 3), which depends on session 3.

In each `part_integrity` mode:

| `part_integrity` | *down* from `Session & {"session_id": 3}` | *up* from `Session.Comparison & {"session_id": 1}` |
|---|---|---|
| `"cascade"` | The second row above | The third row above |
| `"enforce"` | Raises: `D1` holds comparison (2, 3), reached through `ref_session`, without session 2 | Raises: `U1` holds session 2 without its comparison (2, 3) |
| `"ignore"` | Warns. `Session`: 3<br>`Session.Comparison`: (2, 3) | Warns. `Session.Comparison`: (1, 2)<br>`Session`: 1, 2 |

`(Session & {"session_id": 3}).delete()` uses the default, `"cascade"`, and deletes the rows of the `"cascade"` row: sessions 1, 2, and 3, with their comparisons. With `part_integrity="enforce"`, it raises before deleting anything, because comparison (2, 3) would go without session 2. With `"ignore"`, building the cascade warns, and the delete removes session 3 and comparison (2, 3), and leaves session 2 without that comparison.

### G9. Part with its own primary key

```python
@schema
class Session(dj.Manual):
    definition = """
    session_id : int32
    """

    class Segment(dj.Part):
        definition = """
        segment_id : int32
        ---
        -> master
        """
```

`Session.Segment` has a primary key of its own, and references its master through a secondary foreign key that is not nullable. That is enough to belong to the master: the attribute that carries the master's key is `session_id`, a secondary attribute. In practice such a key is often a `uuid`; the catalog uses integers to keep the rows short.

| Table | Columns | Rows |
|---|---|---|
| `Session` | `session_id` | 1, 2 |
| `Session.Segment` | `segment_id; session_id` | (10; 1), (11; 1), (20; 2) |

| Seed | Direction | Rows returned |
|---|---|---|
| `Session.Segment & {"segment_id": 10}` | down | `Session.Segment`: 10, 11<br>`Session`: 1 |
| `Session.Segment & {"segment_id": 10}` | up | `Session.Segment`: 10, 11<br>`Session`: 1 |
| `Session & {"session_id": 1}` | down | `Session`: 1<br>`Session.Segment`: 10, 11 |

**Why.** The lift is `Session & R(Session.Segment).proj(session_id)`, the same as for `-> master` in the primary key: whether the foreign key lies in the primary key does not matter, only that it is not nullable. Segment 10 lifts to session 1, which brings segment 11. Session 2 and segment 20 are untouched.

In each `part_integrity` mode, from the seed `Session.Segment & {"segment_id": 10}`:

| `part_integrity` | *down* | *up* |
|---|---|---|
| `"cascade"` | The *down* rows above | The *up* rows above |
| `"enforce"` | Raises: `D1` is segment 10, without session 1 | Raises: `U1` holds session 1 without segment 11 |
| `"ignore"` | Warns. `Session.Segment`: 10 | Warns. `Session.Segment`: 10<br>`Session`: 1 |

No other part of `Session` can reference `Session.Segment`: a foreign key to it would copy only `segment_id`, map no attribute onto the master's key, and could point to a segment of another session, so the declaration is refused ([X3](#x3-part-references-that-leave-the-entity-instance-refused-at-declaration)). A table outside the group may reference it.

`update1()` can change a segment's `session_id`, which moves the segment to another entity instance; it is a deliberate exception to compositional integrity ([Data Manipulation](data-manipulation.md#35-when-to-use-updates)).

---

## Seed shapes

K1 to K8 share one schema:

```python
@schema
class Subject(dj.Manual):
    definition = """
    subject_id : int32
    ---
    species : varchar(16)
    """


@schema
class Session(dj.Manual):
    definition = """
    -> Subject
    session_id : int32
    ---
    quality : int32
    """


@schema
class Trial(dj.Manual):
    definition = """
    -> Session
    trial_id : int32
    """


@schema
class Flag(dj.Manual):
    definition = """
    flag_id : int32
    ---
    -> [nullable] Subject
    """
```

| Table | Columns | Rows |
|---|---|---|
| `Subject` | `subject_id; species` | (1; mouse), (2; rat), (3; mouse), (4; rat) |
| `Session` | `subject_id, session_id; quality` | (1, 1; 0), (1, 2; 1), (2, 1; 1), (2, 2; 0), (3, 1; 1) |
| `Trial` | `subject_id, session_id, trial_id` | (1, 1, 1), (1, 2, 1), (2, 1, 1), (2, 2, 1), (3, 1, 1) |
| `Flag` | `flag_id; subject_id` | (1; 1), (2; 3) |

Subject 4 has no sessions.

The schema has no master-part groups, so every row below is the same in all three `part_integrity` modes, and `"enforce"` never raises. What the K shapes pin down is the seed, and, for a delete, which restrictions are [materialized](diagram.md#materialization-at-delete-time).

### K1. Seed restricted by a descendant

| Seed | Direction | Rows returned |
|---|---|---|
| `Subject & (Session & "quality = 0")` | down | `Subject`: 1, 2<br>`Session`: (1, 1), (1, 2), (2, 1), (2, 2)<br>`Trial`: (1, 1, 1), (1, 2, 1), (2, 1, 1), (2, 2, 1)<br>`Flag`: 1 |
| `Subject & (Session & "quality = 0")` | up | `Subject`: 1, 2 |
| `Subject - (Session & "quality = 0")` | down | `Subject`: 3, 4<br>`Session`: (3, 1)<br>`Trial`: (3, 1, 1)<br>`Flag`: 2 |

**Why.** The seed selects subjects 1 and 2, each with a session of quality 0, and *down* takes all their sessions, not only those. The seed's condition reads `Session`, which is not upstream of `Subject`: it is downstream, and the delete deletes from it first. So the seed is materialized to the keys of subjects 1 and 2 before the first DELETE. Evaluated live, the DELETE on `Subject` would match nothing, and the subjects would remain ([#1496](https://github.com/datajoint/datajoint-python/issues/1496)).

The anti-restriction in the last row selects the subjects with no session of quality 0, subjects 3 and 4, and compiles to `NOT EXISTS`. It reads `Session` as well, so it is materialized too. Evaluated live, it would select more rows once sessions are deleted. In `dj.Diagram.cascade(Subject - (Session & "quality = 0")) + dj.Diagram.cascade(Session & {"subject_id": 2})`, the sessions of subject 2 are deleted before `Subject`; the live condition would then also select subject 2, and the DELETE on `Subject` would remove it, although the diagram does not hold it. Materialized, the condition keeps the keys of subjects 3 and 4.

### K2. Self-referencing seed

| Seed | Direction | Rows returned |
|---|---|---|
| `Session & (dj.U("subject_id") & (Session & "quality = 0"))` | down | `Session`: (1, 1), (1, 2), (2, 1), (2, 2)<br>`Trial`: (1, 1, 1), (1, 2, 1), (2, 1, 1), (2, 2, 1) |
| `Session & (dj.U("subject_id") & (Session & "quality = 0"))` | up | `Session`: (1, 1), (1, 2), (2, 1), (2, 2)<br>`Subject`: 1, 2 |

**Why.** The seed selects every session of a subject that has a session of quality 0, and its condition reads `Session` itself, which is not a proper ancestor of `Session`. It is materialized before the first DELETE. On MySQL, a DELETE whose condition has a subquery on the table being deleted is refused (error 1093); PostgreSQL would evaluate it against the statement's snapshot, but the engine materializes it on both backends.

### K3. Seed kinds give the same rows

Each seed below selects sessions (2, 1) and (2, 2), the sessions of subject 2:

| Kind | Seed |
|---|---|
| dict | `Session & {"subject_id": 2}` |
| list of dicts | `Session & [{"subject_id": 2, "session_id": 1}, {"subject_id": 2, "session_id": 2}]` |
| string | `Session & "subject_id = 2"` |
| string with a subquery | `Session & f"subject_id IN (SELECT subject_id FROM {Subject.full_table_name} WHERE species = 'rat')"` |
| query expression | `Session & (Subject & {"species": "rat"})` |
| `AndList` | `Session & dj.AndList([{"subject_id": 2}, "quality >= 0"])` |
| `Not` | `Session & dj.Not(Flag)`, or `Session - Flag` |

| Seed | Direction | Rows returned |
|---|---|---|
| any of the above | down | `Session`: (2, 1), (2, 2)<br>`Trial`: (2, 1, 1), (2, 2, 1) |
| any of the above | up | `Session`: (2, 1), (2, 2)<br>`Subject`: 2 |
| `Session & dj.Not(Flag)` after inserting `Flag` (3; NULL) | down | `Session`: (2, 1), (2, 2)<br>`Trial`: (2, 1, 1), (2, 2, 1) |
| `Session & dj.Not(Flag)` after inserting `Flag` (3; NULL) | up | `Session`: (2, 1), (2, 2)<br>`Subject`: 2 |
| `Session.proj() & {"subject_id": 2}`, `Session.proj(sid="subject_id") & {"sid": 2}`, or `(Session * Subject) & {"species": "rat"}` | down, up | Raises `DataJointError`: a seed is a restricted table or another diagram |

**Why.** `Trial`'s foreign key to `Session` is required and lies in its primary key. The dict, the list, the query expression, and `Not` read only `subject_id` or `session_id`, attributes of `Session`'s primary key, so they are passed to `Trial` unchanged; the string, and the `AndList` that contains one, are not parsed, so `Trial` is restricted by a subquery over `Session` ([R1, down](diagram.md#down-from-a-parent-to-a-child)). Both give the same rows. Upward, only subject 2 is reached, though subject 4 is also a rat, because no selected session references it. In the last two rows, `Flag` holds a row whose `subject_id` is NULL. The complement `Session & dj.Not(Flag)` compiles to `NOT EXISTS` ([#1663](https://github.com/datajoint/datajoint-python/issues/1663)), under which a NULL matches nothing, so the NULL excludes no session and the seed still selects the sessions of subject 2. `expand` takes the rows the database selects for the seed and does not rewrite its condition.

A projection and a join are refused as seeds, although each selects the same sessions; the message points to restricting the table itself, here `Session & {"subject_id": 2}` and `Session & (Subject & {"species": "rat"})`, which are seeds above. Through 2.3.7, a projection of one table was accepted as a seed.

For a delete, the string with a subquery is [materialized](diagram.md#materialization-at-delete-time), because the engine does not parse the tables raw SQL names, although this one reads only `Subject`, an ancestor. The query expression `Session & (Subject & {"species": "rat"})` reads only `Subject` and stays a subquery. `Session - Flag` reads `Flag`, which is neither an ancestor nor a descendant of `Session`, so it is not upstream, and the condition is materialized. Alone, its cascade does not delete from `Flag`, so the keys select the same sessions a subquery would. In `dj.Diagram.cascade(Session - Flag) + dj.Diagram.cascade(Flag & {"flag_id": 1})`, which holds sessions (2, 1) and (2, 2), their trials, and flag 1, one valid order deletes `Flag` first. Evaluated live after that, `Session - Flag` would also select the sessions of subject 1, and `Trial`, which inherits from it, their trials: all would be deleted, with no foreign-key error to stop it. Materialized to the keys of sessions (2, 1) and (2, 2), the condition keeps the delete to the rows the diagram holds.

### K4. `dj.Top` seed

| Seed | Direction | Rows returned |
|---|---|---|
| `Session & "quality = 1" & dj.Top(2)` | down | `Session`: (1, 2), (2, 1)<br>`Trial`: (1, 2, 1), (2, 1, 1) |
| `Session & "quality = 1" & dj.Top(2)` | up | `Session`: (1, 2), (2, 1)<br>`Subject`: 1, 2 |

**Why.** Three sessions have quality 1; `dj.Top(2)` keeps the first two in primary-key order. The `Top` is replaced by those two keys before traversal. Ignoring it would delete session (3, 1) as well ([#1589](https://github.com/datajoint/datajoint-python/issues/1589)).

### K5. Empty seeds

| Seed | Direction | Rows returned |
|---|---|---|
| `Session & False`, `Session & []`, or `Session & {"subject_id": 4}` | down | `Session`: none<br>`Trial`: none |
| the same | up | `Session`: none<br>`Subject`: none |

**Why.** Each seed selects no rows, so each expansion is empty, and the nodes are still present. Subject 4 exists, but no selected session references it: a key dict crosses upward by restriction, not by relabeling, so `{"subject_id": 4}` does not reach it.

### K6. Unrestricted seed

| Seed | Direction | Rows returned |
|---|---|---|
| `Session` | down | `Session`: all five rows<br>`Trial`: all five rows |
| `Session` | up | `Session`: all five rows<br>`Subject`: 1, 2, 3 |
| `Session & {"species": "rat"}` | down, up | The same rows as `Session`, and a warning |

**Why.** An unrestricted seed selects every row. Upward, subject 4 is not reached, because no session references it. `species` is not an attribute of `Session`, so the dict means all rows, as in any restriction. As a seed it raises a warning, because a misspelled attribute would otherwise select every row.

### K7. Diagram seeds

| Seed | Direction | Rows returned |
|---|---|---|
| `dj.Diagram(Flag)` | up | `Flag`: 1, 2<br>`Subject`: 1, 3 |
| `dj.Diagram(Subject)` | down | `Subject`: all four rows<br>`Session`: all five rows<br>`Trial`: all five rows<br>`Flag`: 1, 2 |
| `dj.Diagram(Subject)` | down, `max_steps=1` | `Subject`: all four rows<br>`Session`: all five rows<br>`Flag`: 1, 2 |
| `dj.Diagram(Subject)` after inserting `Flag` (3; NULL) | down, `max_steps=1` | The same rows: flag 3 is not reached |
| `dj.Diagram.cascade(Session & {"subject_id": 2}) - Trial` | down | `Session`: (2, 1), (2, 2)<br>`Trial`: (2, 1, 1), (2, 2, 1) |
| `dj.Diagram(Session & {"subject_id": 2})` | — (not expanded) | `Session`: (2, 1), (2, 2) |
| `dj.Diagram(Session & {"subject_id": 2})` | down | `Session`: (2, 1), (2, 2)<br>`Trial`: (2, 1, 1), (2, 2, 1) |
| `dj.Diagram(Session & {"subject_id": 2}) + (Session & {"subject_id": 3})` | down | `Session`: (2, 1), (2, 2), (3, 1)<br>`Trial`: (2, 1, 1), (2, 2, 1), (3, 1, 1) |

**Why.** A diagram's nodes are all seeds, and a node of a plain diagram holds all rows of its table. Upward from every flag, only the subjects the flags reference are reached, 1 and 3: through 2.3.7, `dj.Diagram(Flag) - 1` drew `Subject` whole. Downward with one step, `Trial` is not a node, and a flag whose `subject_id` is NULL references no subject, so it is not reached. The next seed is a cascade with the rows of `Trial` removed, `Trial` staying a node that holds no rows, which is not closed downward; expanding it downward again restores the trials of the sessions it holds, and the result is closed downward and can be deleted. `dj.Diagram(Session & {"subject_id": 2})` is a diagram of one node holding the two sessions of subject 2, not the whole table; expanded downward, it gives the rows of `dj.Diagram.cascade(Session & {"subject_id": 2})`. Adding `Session & {"subject_id": 3}` with `+` adds session (3, 1) to the same node, by the OR rule, before the expansion. Through 2.3.7, `dj.Diagram(Session & {"subject_id": 2})` held all five sessions.

### K8. Diagram difference

| Diagram | Rows returned | Closed downward |
|---|---|---|
| `dj.Diagram.cascade(Subject & {"subject_id": 1}) - dj.Diagram.trace(Trial & {"subject_id": 1, "session_id": 2, "trial_id": 1})` | `Subject`: none<br>`Session`: (1, 1)<br>`Trial`: (1, 1, 1)<br>`Flag`: 1 | Yes |
| `dj.Diagram.cascade(Subject & {"subject_id": 1}) - dj.Diagram.cascade(Session & {"subject_id": 1, "session_id": 2})` | `Subject`: 1<br>`Session`: (1, 1)<br>`Trial`: (1, 1, 1)<br>`Flag`: 1 | No |
| `dj.Diagram.cascade(Subject & {"subject_id": 1}) - (Session & {"subject_id": 1, "session_id": 2})` | `Subject`: 1<br>`Session`: (1, 1)<br>`Trial`: (1, 1, 1), (1, 2, 1)<br>`Flag`: 1 | No |
| `dj.Diagram.cascade(Subject) - dj.Diagram.trace(Subject & (Session & "quality = 0"))` | `Subject`: 3, 4<br>`Session`: all five rows<br>`Trial`: all five rows<br>`Flag`: 1, 2 | Yes |
| `dj.Diagram(Flag) - (Flag & "subject_id = 1")`, after inserting `Flag` (3; NULL) | `Flag`: 2, 3 | No |
| `dj.Diagram(Flag - "subject_id = 1")`, after inserting `Flag` (3; NULL) | `Flag`: 2 | No |
| `dj.Diagram(schema) - Trial` | `Subject`, `Session`, `Flag`: all rows<br>`Trial`: none | No |
| `(dj.Diagram(schema) - Trial).prune()` | `Subject`, `Session`, `Flag`: all rows. `Trial` is not a node | No |
| `dj.Diagram(schema).remove(Trial)` | `Subject`, `Session`, `Flag`: all rows. `Trial` is not a node | No |

**Why.** In the first row, the trace holds trial (1, 2, 1), session (1, 2), and subject 1, the rows the trial depends on. The difference keeps the rest of the cascade: session (1, 1), its trial, and flag 1. `Subject` stays a node, with no rows: `-` keeps every node of its left operand. A trace is closed upward: the rows it holds reference only rows it holds, so none of them references a row the difference deletes, and no row outside the cascade references one either. Deleting the difference removes session (1, 1), trial (1, 1, 1), and flag 1, and keeps subject 1 for session (1, 2).

The second and third rows remove rows that a row of the cascade depends on, and leave subject 1 without its session (1, 2). Neither is closed downward: deleting either would delete subject 1, which session (1, 2) references, so `delete()` raises. A cascade is not closed upward, and neither is a restricted table.

In the fourth row, the trace is the seed alone, subjects 1 and 2, since `Subject` has no parents. The difference deletes every session, trial, and flag, and subjects 3 and 4. Its restriction of `Subject` reads `Session`, through the trace's seed, and is [materialized](diagram.md#materialization-at-delete-time): every session is deleted before `Subject`, and evaluated live after that, the trace's condition would select no subject, so the DELETE on `Subject` would remove subjects 1 and 2 as well.

In the fifth row, flag 3's `subject_id` is NULL. The difference removes the rows the restricted table holds, flag 1, and only those, so flag 3 stays. The sixth row is the anti-restriction of the table, which negates the condition's text: `NOT (subject_id = 1)` is NULL on flag 3, not true, so flag 3 is dropped. The two differ only on rows where the condition tests a NULL.

In the two rows before the last, `dj.Diagram(Trial)` holds all rows of `Trial`, so the difference leaves `Trial` as a node that holds no rows; `-` never removes a node. Through 2.3.7, `dj.Diagram(schema) - Trial` removed the node. `prune()` removes it, together with any other node that holds no rows; here every other table has rows. In the last row, `remove(Trial)` takes `Trial` out directly, whatever rows it holds, and is the 2.4 form of the 2.3.7 idiom. None of them deletes data.

---

## Bound shapes

### B1. Bounded expansions on a diamond

The schema and rows of [S6](#s6-diamond-with-a-shared-key): `Session` and `Implant` are children of `Subject`, and `Recording` is a child of both. The seed is `seed = Session & {"subject_id": 1, "session_id": 1}`.

| Call | Rows returned |
|---|---|
| `dj.Diagram.expand(seed, "down", max_steps=0)` | `Session`: (1, 1) |
| `dj.Diagram.expand(seed, "down", max_steps=1) + dj.Diagram.expand(seed, "up", max_steps=1)` | `Session`: (1, 1)<br>`Recording`: (1, 1, 1)<br>`Subject`: 1 |
| `dj.Diagram.expand(dj.Diagram.expand(seed, "down", max_steps=1), "up", max_steps=1)` | `Session`: (1, 1)<br>`Recording`: (1, 1, 1)<br>`Subject`: 1<br>`Implant`: (1, 1) |
| `dj.Diagram.expand(dj.Diagram.expand(seed, "up", max_steps=1), "down", max_steps=1)` | `Session`: (1, 1), (1, 2)<br>`Subject`: 1<br>`Implant`: (1, 1), (1, 2)<br>`Recording`: (1, 1, 1) |
| `dj.Diagram.expand(Recording & {"subject_id": 1, "session_id": 1, "implant_id": 1}, "up", max_steps=1)` | `Recording`: (1, 1, 1)<br>`Session`: (1, 1)<br>`Implant`: (1, 1) |

**Why.** `max_steps` is the distance from the seed. The second row is the one-step neighborhood: each expansion counts one step from the seed, so the seed reaches its recording (one step down) and its subject (one step up), but not implant (1, 1), which is one step down to the recording and one step up from it: two steps. `Implant` is not a node. Two nested expansions each have their own bound: the up step in the third row starts from the recording that the inner down step reached, and reaches implant (1, 1), the other parent of the seed's child. This nested chain replaces 2.3.7's `d + 1 - 1`, which is removed in 2.4; unlike it, the chain carries rows and keeps entity instances whole. In the fourth row, the down step starts from subject 1 as well as from the seed, and reaches the subject's other session and implants, but not recording (1, 2, 2), which is two steps from subject 1. The last row seeds a recording, which has two parents: both are one step from it, so `max_steps=1` reaches session (1, 1) and implant (1, 1). The bound is a distance from the seed, not a number of steps shared by all paths. Subject 1 is two steps away, through either parent.

### B2. A bounded expansion through a group

The schema and rows of [G1](#g1-part-to-master-lift). The seed is `seed = Session.Trial & {"trial_id": 2}`.

| Call | Rows returned |
|---|---|
| `dj.Diagram.expand(seed, "down", max_steps=0)` | `Session.Trial`: (1, 1), (1, 2)<br>`Session`: 1 |
| `dj.Diagram.expand(seed, "down", max_steps=1)` | `Session.Trial`: (1, 1), (1, 2)<br>`Session`: 1<br>`Review`: (1, 1) |
| `dj.Diagram.expand(seed, "down", max_steps=0, part_integrity="ignore")` | Warns. `Session.Trial`: (1, 2) |
| `dj.Diagram.expand(seed, "down", max_steps=1, part_integrity="ignore")` | Warns. `Session.Trial`: (1, 2) |
| `dj.Diagram.expand(Session & {"session_id": 1}, "down", max_steps=0, part_integrity="enforce")` | `Session`: 1<br>`Session.Trial`: (1, 1), (1, 2) |
| `dj.Diagram.expand(Session & {"session_id": 1}, "down", max_steps=1, part_integrity="enforce")` | `Session`: 1<br>`Session.Trial`: (1, 1), (1, 2)<br>`Review`: (1, 1) |
| `dj.Diagram.expand(seed, "up", max_steps=0, part_integrity="enforce")` | Raises: session 1 without its trial (1, 1) |
| `dj.Diagram.expand(seed, "up", max_steps=0, part_integrity="ignore")` | Warns. `Session.Trial`: (1, 2)<br>`Session`: 1 |

**Why.** The foreign key from `Session.Trial` to its master costs no step, in every mode. With `"cascade"`, completing the seed's entity instance belongs to step 0, so `max_steps=0` already holds session 1 and its trials, and one step reaches review (1, 1). With `"ignore"` going down, the free key is followed only in the direction of travel, from a master to its parts: no foreign key leads from a trial down to its session, so no number of steps reaches session 1, and the comparison on the bounded rows finds a part row without its master row. With `"enforce"`, the same comparison would raise. From session 1 going down, the free key brings its trials within step 0, so `"enforce"` holds the whole instance with `max_steps=0` and does not raise, and one step adds the review. Going up, the free key leads from trial (1, 2) to session 1 within step 0, but not to trial (1, 1), which references session 1 and is not reached by going up: the bounded rows hold session 1 without all its trials, so `"enforce"` raises and `"ignore"` warns, as the closure upward would.

---

## Graph shapes

### X1. Unloaded downstream schema

```python
# module lab.py; the only schema this process activates
lab = dj.Schema("shapes_lab")


@lab
class Subject(dj.Manual):
    definition = """
    subject_id : int32
    """


# module analysis.py; declared earlier, never imported by this process
analysis = dj.Schema("shapes_analysis")


@analysis
class Score(dj.Manual):
    definition = """
    -> Subject
    score_id : int32
    """
```

| Table | Columns | Rows |
|---|---|---|
| `Subject` | `subject_id` | 1, 2 |
| `Score` (in `shapes_analysis`) | `subject_id, score_id` | (1, 1), (2, 1) |

| Seed | Direction | Rows returned |
|---|---|---|
| `Subject & {"subject_id": 1}` | down | `Subject`: 1<br>`Score`: (1, 1) |

**Why.** `expand` first loads every schema that references a loaded schema through foreign keys, so `shapes_analysis` joins the graph even though none of its classes is in scope. Index its table by its full table name.

### X2. Group cycle refused at declaration

This is not a schema to traverse: it breaks a rule of every DataJoint schema, that master-part groups do not depend on each other in a cycle ([Schema rules](diagram.md#schema-rules-at-declaration)). It shows the two shapes of [#1619](https://github.com/datajoint/datajoint-python/issues/1619) that close such a cycle; each raises at declaration.

**A part that references a table downstream of its own master.**

```python
@schema
class Session(dj.Manual):
    definition = """
    session_id : int32
    """

    class Trial(dj.Part):
        definition = """
        -> master
        trial_id : int32
        """


@schema
class Review(dj.Manual):
    definition = """
    -> Session
    """
```

Later, a new part is added to `Session` that references `Review`:

```python
@schema
class Session(dj.Manual):
    definition = """
    session_id : int32
    """

    class Trial(dj.Part):
        definition = """
        -> master
        trial_id : int32
        """

    class Note(dj.Part):
        definition = """
        -> master
        ---
        -> Review
        """
```

**Result.** Declaring `Session.Note` raises `DataJointError` before any table is created. The message names the part (`Session.Note`), the referenced table (`Review`), and the cycle: `Session` → `Review` → `Session.Note`, which belongs to `Session`'s group. No rows change.

**Two masters whose parts reference each other's masters.**

```python
@schema
class Rig(dj.Manual):
    definition = """
    rig_id : int32
    """


@schema
class Protocol(dj.Manual):
    definition = """
    protocol_id : int32
    """

    class Approved(dj.Part):
        definition = """
        -> master
        -> Rig
        """
```

Later, a new part is added to `Rig` that references `Protocol`:

```python
@schema
class Rig(dj.Manual):
    definition = """
    rig_id : int32
    """

    class Default(dj.Part):
        definition = """
        -> master
        ---
        -> Protocol
        """
```

**Result.** Declaring `Rig.Default` raises `DataJointError` before any table is created. The message names the part (`Rig.Default`), the referenced table (`Protocol`), and the cycle between the two groups: `Rig`'s group → `Protocol`'s group, through the foreign key `Rig` → `Protocol.Approved`, and `Protocol`'s group → `Rig`'s group, through the foreign key `Protocol` → `Rig.Default`. No foreign key closes a cycle between tables; the cycle is between the groups.

**Why.** Both new parts belong to their masters, through `-> master`. A part may reference its master, another part of the same master, or a table that does not depend on its master, with groups taken whole. `Review` depends on `Session`, so `Session.Note` would make `Session`'s group its own ancestor. `Protocol`'s group depends on `Rig` through `Protocol.Approved`, so `Rig.Default` would make each group the other's ancestor. Either way the graph of groups `Q` would have a cycle, and DataJoint could not order these tables for delete, drop, or trace (T8). A part with no chain of required foreign keys to its master is refused at declaration too ([G6](#g6-a-part-its-master-does-not-own)); one declared before 2.4 is ordered with its master's group, as through 2.3, so its references count toward cycles of groups as they did then.

**Created before 2.4.** Earlier versions accepted both declarations by mistake, because they did not check ([#1619](https://github.com/datajoint/datajoint-python/issues/1619)). A schema that holds such a cycle is invalid. In 2.4 it loads with a warning that names the cycle and the repair; listing its tables and drawing its diagram work. Any traversal whose tables contain the cycle raises `DataJointError` naming it: `Session.delete()` and `dj.Diagram.trace(Review)` both do, while operations on tables outside the cycle work. Dropping the part that closes the cycle works and repairs the schema: `Session.Note.drop(part_integrity="ignore")` reaches only `Session.Note`, so the tables it orders contain no cycle ([Invalid schemas created before 2.4](diagram.md#invalid-schemas-created-before-24)).

### X3. Part references that leave the entity instance, refused at declaration

These are not schemas to traverse in 2.4: each part's foreign keys inside its group map different attributes onto the master's key, or one maps none, so some foreign key inside the group can connect two entity instances ([Schema rules](diagram.md#schema-rules-at-declaration), rule 2). A part cannot reference other rows of its master table: that would break the independence of the entity instances in the same table.

| Shape | Part | Foreign key refused | Attribute that carries the master's key |
|---|---|---|---|
| [G3](#g3-a-second-renamed-foreign-key-to-its-own-master) | `Session.Link` | `-> master.proj(other_session="session_id")` | `session_id` |
| [G4](#g4-renamed-sibling-foreign-key-chained-across-three-instances) | `Run.Carry` | `-> Run.Step.proj(prev_run="run_id", prev_step="step_id")` | `run_id` |
| [G8](#g8-two-chains-to-the-master-that-disagree) | `Session.Comparison` | `-> master.proj(ref_session="session_id")` | `session_id` |
| [G9](#g9-part-with-its-own-primary-key) | a part of `Session` that declares `-> master.Segment` | `-> master.Segment` | `session_id` in `Session.Segment`, a secondary attribute, onto which the foreign key maps nothing |

**Result.** Each declaration raises `DataJointError` before any table is created, naming the part, the foreign key, and the attributes. For G3:

```
DataJointError: Part `lab`.`session__link` cannot reference its master `lab`.`session`
through other_session: every foreign key of a part to its master or to the master's
other parts must carry the master's key in the same attributes, here session_id.
Declare a reference to another row of the master in a table downstream of the master.
```

The wording of the message is not final.

**Why.** Every other foreign key in these parts maps the attribute named in the last column onto the master's key; the refused one maps a different attribute, or, for the G9 row, none, because a foreign key to a part copies only its primary key, so it can point to another row of the master table, or to a part row of another instance. With each group taken as one node, such a reference would let one entity instance reference another instance of the same group, as a table referencing itself would. Declared as a table of its own downstream of the master, the same relation is allowed: for G8, a table with `-> Session` and `-> Session.proj(ref_session="session_id")` in its primary key relates two sessions, each its own instance.

**Declared before 2.4.** Earlier versions accepted these parts. They load with a warning and keep their groups; the refused foreign key is an ordinary foreign key, and each such group is closed by a local fixpoint under `"cascade"`. G3, G4, and G8 give their rows ([Parts declared before 2.4 that 2.4 refuses](diagram.md#parts-declared-before-24-that-24-refuses)).

---

## See also

- [Diagram Specification](diagram.md#traversal-specification) — the definitions these examples follow
- [Cascade Specification](cascade.md) — deletes
- [Upstream Trace Specification](trace.md) — `trace` and `self.upstream`
- [Master-Part Specification](master-part.md) — master-part groups
