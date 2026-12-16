# Reading Upstream Rows in Depth

This page is for readers who already use `self.upstream` inside `make()` and want to know
exactly what a keyed read returns in the less common cases: references declared on parts,
renamed references, a table referenced twice, and schemas where two routes reach one table.
For a first introduction, start with [The make() Contract](computation-model.md#the-make-contract)
and the `self.upstream` bullets of [AutoPopulate §4.4](../reference/specs/autopopulate.md#44-accessing-source-data).
The normative rules are in the [Diagram specification](../reference/specs/diagram.md#selfupstream).

`self.upstream` is a helper, not a gate. It builds the queries a `make()` usually needs, and
it raises only for structural mistakes, such as a key that cannot reach the table asked
for. Each error says what to write instead. Any query it builds can also be written by hand
([When to write your own query](#when-to-write-your-own-query)).

## The definition

Inside `make()`, `self` is the table being populated, called `T` below. Its **references**
are the foreign keys of `T` and of `T`'s parts, other than those that point back to `T` or
to another of its parts. A reference is **given** by a key when the key holds a value other
than `None` for every attribute of that reference.

The **upward expansion** of some rows is those rows together with every row they depend on
through foreign keys, transitively, with each upstream master taken together with all its
parts ([`Diagram.expand()`](../reference/specs/diagram.md#diagramexpand)). The rows a row
depends on in this way are its **lineage**. The rows that a
given reference names are its **seed**. A keyed read returns the rows of `X` in the upward
expansion of all the seeds:

```python
self.upstream[X, key] == (
    dj.Diagram.expand(P1 & k1, "up")
  + dj.Diagram.expand(P2 & k2, "up")
  + ...
)[X]
```

`P1, P2, …` are the tables that the given references point to, and `ki` is `key` mapped onto
`Pi` through the foreign key's attributes, so a renamed reference such as
`-> Session.proj(pre_session="session_id")` turns `{"pre_session": 3}` into
`{"session_id": 3}`. Attributes of `key` that belong to no given reference restrict nothing.
The library computes the sum as one upward expansion from the union of the seeds. Indexing
reads nothing; the query runs when its result is fetched, and an empty result never raises.

Every case below follows from this definition.

In the diagrams, parents sit above children. A solid line is a reference in the primary
key, a dashed line a secondary reference, and a label on a line names a renamed reference.
Lookup and Entry tables are boxes; Ingest and Compute tables are ovals, as in `dj.Diagram`. The table
whose `make()` runs, and its parts, have a thick outline. Dark fill marks the seeds, light fill the tables
the expansion reaches, and white the tables it does not reach.

## A reference that the key gives only in part

A reference is used only when the key gives all of its attributes. When the key gives some
of them, the reference is left out; it does not restrict by the attributes given.

```python
@schema
class Session(dj.Entry):
    definition = """
    -> Subject
    session_idx : int16
    ---
    session_date : date
    """

@schema
class Analysis(dj.Compute):
    definition = """
    -> Subject
    ---
    -> Session          # chosen by make(): the subject's best session
    score : float64
    """
```

The key of `make()` is `{"subject_id": 1}`. It gives the reference to `Subject`. It also
holds `subject_id`, one of the two attributes of the reference to `Session`, but not
`session_idx`. Shared attributes like this are common, so a partial match is the normal
state of a `make()` key, not a special request.

```mermaid
flowchart TB
    classDef seed fill:#E8A86B,stroke:#9A5A1E,color:#3D2207
    classDef reached fill:#FBE7D2,stroke:#D29A62,color:#3D2207
    classDef idle fill:#FFFFFF,stroke:#B9BBBE,color:#55585C
    classDef target fill:#FFFFFF,stroke:#1B2A4A,stroke-width:3px,color:#1B2A4A

    Subject[Subject]:::seed
    Session[Session]:::idle
    Analysis([Analysis]):::target
    Subject --> Session
    Subject --> Analysis
    Session -.-> Analysis
```

`Subject` is the only seed, and `Session` is not above it, so the read raises:

```python
self.upstream[Session, key]
```

```text
DataJointError: self.upstream[Session, key]: key gives only Analysis -> Subject (subject_id),
and Session is not above it. Session is above Analysis only through this reference:
Analysis -> Session (subject_id, session_idx), missing session_idx. A reference outside the
key of make() is usually set by make() itself; once its values are known, add them to the
key: self.upstream[Session, {**key, "session_idx": ...}].
```

Once `make()` has chosen a session, `self.upstream[Session, {**key, "session_idx": 3}]`
returns that one session.

**Why.** The new row references exactly one row through each reference. A partial match
names a set of rows, here every session of the subject, while the new row references only
one of them.
Using it as a seed would read rows the new row does not depend on, and the wider read would
happen silently whenever a secondary reference shares an attribute with the primary key.

## References declared on the table's parts

The references of `T`'s parts count like `T`'s own. A keyed read reaches everything upstream
of the whole entity, the master row and its part rows, when the key gives the part's
reference.

```python
@schema
class Recording(dj.Ingest):
    definition = """
    -> Session
    recording_idx : int16
    ---
    -> Probe
    """

@schema
class Analysis(dj.Compute):
    definition = """
    -> Session
    """

    class Input(dj.Part):
        definition = """
        -> master
        -> Recording      # make() chooses which recordings to include
        """

    def make(self, key):                        # key = {"session_id": 7}
        for r in chosen_recordings:
            probe = self.upstream[Probe, {**key, "recording_idx": r}].fetch1()
            ...
```

With `{"session_id": 7, "recording_idx": 2}`, the part's reference
`Analysis.Input -> Recording` is given in full. Its seed is recording 2 of session 7, and the
expansion reaches that recording's probe.

```mermaid
flowchart TB
    classDef seed fill:#E8A86B,stroke:#9A5A1E,color:#3D2207
    classDef reached fill:#FBE7D2,stroke:#D29A62,color:#3D2207
    classDef idle fill:#FFFFFF,stroke:#B9BBBE,color:#55585C
    classDef target fill:#FFFFFF,stroke:#1B2A4A,stroke-width:3px,color:#1B2A4A

    Session[Session]:::seed
    Probe[Probe]:::reached
    Recording([Recording]):::seed
    Analysis([Analysis]):::target
    Input[Analysis.Input]:::target
    Session --> Recording
    Probe -.-> Recording
    Session --> Analysis
    Analysis --> Input
    Recording --> Input
```

With the key of `make()` alone, `self.upstream[Probe, key]` raises: `Probe` is not above
`Session`, and the error names `Analysis.Input -> Recording (session_id, recording_idx)`,
missing `recording_idx`.

**Why.** The master row and its part rows are inserted together as one entity, and the
entity depends on everything its parts reference. The unkeyed form, `self.upstream[Probe]`,
already includes the tables above the parts; counting the parts' references makes keyed
reads cover the same tables.

## A table that no given reference reaches

When `X` is upstream of `T` but none of the references the key gives leads to it, the read
raises. It does not return an empty result.

```python
@schema
class Model(dj.Lookup):
    definition = """
    model_name : varchar(32)
    version : int16
    ---
    -> Architecture
    """

@schema
class Analysis(dj.Compute):
    definition = """
    -> Session
    ---
    -> Model            # chosen by make()
    """

    def make(self, key):                        # key = {"session_id": 7}
        arch = self.upstream[Architecture, key]
```

```mermaid
flowchart TB
    classDef seed fill:#E8A86B,stroke:#9A5A1E,color:#3D2207
    classDef reached fill:#FBE7D2,stroke:#D29A62,color:#3D2207
    classDef idle fill:#FFFFFF,stroke:#B9BBBE,color:#55585C
    classDef target fill:#FFFFFF,stroke:#1B2A4A,stroke-width:3px,color:#1B2A4A

    Architecture[Architecture]:::idle
    Model[Model]:::idle
    Session[Session]:::seed
    Analysis([Analysis]):::target
    Architecture -.-> Model
    Model -.-> Analysis
    Session --> Analysis
```

```text
DataJointError: self.upstream[Architecture, key]: key gives only Analysis -> Session
(session_id), and Architecture is not above it. Architecture is above Analysis only
through this reference: Analysis -> Model (model_name, version), missing model_name,
version. A reference outside the key of make() is usually set by make() itself; once its
values are known, add them to the key:
self.upstream[Architecture, {**key, "model_name": ..., "version": ...}].
```

The error names the references the key gives, the references through which `X` is reached
with the attributes the key lacks, and the call to write.

**Why.** In `make()`, this situation nearly always means a value missing from the key: the
model has not been added yet. An empty result would surface later as a confusing
`fetch1()` failure, or not at all with `to_dicts()`. Only this structural case raises: a
table that is reached but holds no row for the key returns an empty result. Code that loops
over every upstream table can use `self.upstream[X]` or catch the error.

## A key in the referenced table's attribute names

The key always describes the row being made, in that row's attribute names. A key written in
the names of a referenced table is not translated.

```python
@schema
class Session(dj.Entry):
    definition = """
    session_id : int32
    ---
    -> Subject
    """

@schema
class Comparison(dj.Compute):
    definition = """
    -> Session.proj(pre_session="session_id")
    -> Session.proj(post_session="session_id")
    """
```

```mermaid
flowchart TB
    classDef seed fill:#E8A86B,stroke:#9A5A1E,color:#3D2207
    classDef reached fill:#FBE7D2,stroke:#D29A62,color:#3D2207
    classDef idle fill:#FFFFFF,stroke:#B9BBBE,color:#55585C
    classDef target fill:#FFFFFF,stroke:#1B2A4A,stroke-width:3px,color:#1B2A4A

    Subject[Subject]:::reached
    Session[Session]:::seed
    Comparison([Comparison]):::target
    Subject -.-> Session
    Session -->|pre_session| Comparison
    Session -->|post_session| Comparison
```

In `make()`, with `key = {"pre_session": 3, "post_session": 5}`:

```python
self.upstream[Subject, key]                                  # subjects of sessions 3 and 5
self.upstream[Subject, {"pre_session": key["pre_session"]}]  # subject of session 3
row = self.upstream[Session, {"pre_session": 3}].fetch1()    # {"session_id": 3, ...}
self.upstream[Subject, row]                                  # raises
```

The full key gives both references, so the first read returns the union: two subjects when
the sessions belong to different subjects. A key narrowed to the attributes of one reference
selects that reference. The last read raises because `row` holds `session_id`, the name in
`Session`, and gives no reference of `Comparison`:

```text
DataJointError: self.upstream[Subject, key]: key gives no foreign key of Comparison or of its
parts in full. Each reference needs a value other than None for each of its attributes:
Comparison -> Session (pre_session -> session_id); Comparison -> Session (post_session ->
session_id).
```

**Why.** Accepting a referenced table's names would make a key ambiguous: a table with both
`-> Session` and `-> Session.proj(control="session_id")` would read `session_id` both ways.

## A table further up that references one table twice

When a table above `T`, rather than `T` itself, references one table twice, a keyed read
returns the rows reached through both references. To read one, restrict the result by a
query.

```python
@schema
class Animal(dj.Entry):
    definition = """
    animal_id : int32
    ---
    -> Species
    """

@schema
class Pair(dj.Entry):
    definition = """
    pair_id : int32
    ---
    -> Animal.proj(animal_a="animal_id")
    -> Animal.proj(animal_b="animal_id")
    """

@schema
class Interaction(dj.Compute):
    definition = """
    -> Pair
    """
```

```mermaid
flowchart TB
    classDef seed fill:#E8A86B,stroke:#9A5A1E,color:#3D2207
    classDef reached fill:#FBE7D2,stroke:#D29A62,color:#3D2207
    classDef idle fill:#FFFFFF,stroke:#B9BBBE,color:#55585C
    classDef target fill:#FFFFFF,stroke:#1B2A4A,stroke-width:3px,color:#1B2A4A

    Species[Species]:::reached
    Animal[Animal]:::reached
    Pair[Pair]:::seed
    Interaction([Interaction]):::target
    Species -.-> Animal
    Animal -.->|animal_a| Pair
    Animal -.->|animal_b| Pair
    Pair --> Interaction
```

In `make()`, with `key = {"pair_id": 4}`:

```python
self.upstream[Animal, key]      # both animals of the pair
self.upstream[Species, key]     # the species of both

pair = self.upstream[Pair, key]
a = self.upstream[Animal, key] & pair.proj(animal_id="animal_a")
species_a = self.upstream[Species, key] & a
```

The only reference of `Interaction` is to `Pair`, so every key reaches both animals, and no
narrower key separates them: a key names only `T`'s own references. The renamed attribute
`animal_a` keeps the [attribute lineage](semantic-matching.md#attribute-lineage) of
`Animal.animal_id`, the record of where an attribute was first declared, so
`pair.proj(animal_id="animal_a")` restricts `Animal` to the first animal. Reading further up
from it takes one restriction per step: `a` restricts `Species` through the species attribute
the two tables share. Restricting by a fetched value works as well:
`self.upstream[Animal, key] & {"animal_id": pair.fetch1("animal_a")}`.

**Why.** The union is the correct lineage: the interaction depends on both animals. Restriction
by a query adds no new form to `self.upstream` and keeps every read inside the upstream rows.

## Two routes that disagree with the key

When `T` references a table directly and also through another referenced table, and the
two references share no attribute, the routes can reach different rows. A keyed read returns
the union and does not compare the result with the values in the key.

```python
@schema
class Session(dj.Entry):
    definition = """
    session_id : int32
    ---
    -> Subject
    """

@schema
class Analysis(dj.Compute):
    definition = """
    -> Subject
    ---
    -> Session          # chosen by make()
    """

@schema
class Summary(dj.Compute):
    definition = """
    -> Analysis
    """
```

Here `Session` has its own key and references `Subject` through a secondary attribute.
Nothing in the database ties an analysis's session to its subject: an `Analysis` row for
subject 1 may hold session 7, which belongs to subject 2. The diagram shows rows, for
`Summary.make()`:

```mermaid
flowchart TB
    classDef seed fill:#E8A86B,stroke:#9A5A1E,color:#3D2207
    classDef reached fill:#FBE7D2,stroke:#D29A62,color:#3D2207
    classDef idle fill:#FFFFFF,stroke:#B9BBBE,color:#55585C
    classDef target fill:#FFFFFF,stroke:#1B2A4A,stroke-width:3px,color:#1B2A4A

    S1["Subject 1"]:::reached
    S2["Subject 2"]:::reached
    Sess7["Session 7"]:::reached
    A1(["Analysis, subject 1"]):::seed
    Sum1(["Summary, subject 1"]):::target
    S2 -.-> Sess7
    S1 --> A1
    Sess7 -.-> A1
    A1 --> Sum1
```

- In `Analysis.make()`, the key is `{"subject_id": 1}`. Once `make()` has chosen session 7,
  `self.upstream[Subject, {**key, "session_id": 7}]` seeds subject 1 and session 7, and
  session 7 reaches subject 2: the read returns subjects 1 and 2. The key of `make()` alone,
  `{"subject_id": 1}`, returns subject 1.
- In `Summary.make()`, `key = {"subject_id": 1}` gives the one reference, to `Analysis`. Its
  row reaches subject 1 directly and subject 2 through session 7, and the read returns both
  (the diagram above). `Summary` has only one reference, so no narrower key helps.

To read a single subject, restrict by the key:
`self.upstream[Subject, key] & {"subject_id": key["subject_id"]}` returns one row.

**Why.** Both subjects are in the recorded lineage: the row depends on subject 1 and on
session 7, which belongs to subject 2. `self.upstream` follows the definition exactly and
adds no query of its own; checking the key's values against every reached row would cost a
query per read and would still miss a table whose key carries no such attribute. The
contradiction comes from the design. A table that references another both directly and
through a descendant, without a shared attribute, can record contradictory lineage, and
design review should ask for the shared attribute. With `Session` keyed by `-> Subject`, as
in [the first case](#a-reference-that-the-key-gives-only-in-part), the database guarantees
that the session belongs to the analysis's subject, and the union is a single subject.

## When to write your own query

`self.upstream[X, key]` covers the reads a `make()` needs in most schemas. Any of them can be
written by hand, and some reads are clearer that way:

- **A different seed.** `dj.Diagram.expand(seed, "up")[X]` takes any restricted table as its
  seed. For example, with the schema of
  [references declared on parts](#references-declared-on-the-tables-parts),
  `dj.Diagram.expand(Recording & {"session_id": 7}, "up")[Probe]` reads the probes of every
  recording of session 7, a seed that a keyed read does not form. Inside `make()`, such a read
  is within the contract only when the new row depends on every row the seed names; otherwise
  it reads rows outside the row's lineage, as the
  [first case](#a-reference-that-the-key-gives-only-in-part) explains, and belongs outside
  `make()`, such as in browsing or reports.
- **One of several rows.** Restrict a keyed read by a query or a dict, as in the two
  previous cases: `self.upstream[X, key] & condition`.
- **The table without a key.** `self.upstream[X]` returns `X` unrestricted, for code that
  restricts it itself or inspects the upstream tables.

Whatever builds the query, what a `make()` may read is set by the
[make() reproducibility contract](../reference/specs/autopopulate.md#43-the-make-reproducibility-contract);
[Reading within the contract](../reference/specs/diagram.md#reading-within-the-contract)
lists the conditions a reviewer can check in the code.
