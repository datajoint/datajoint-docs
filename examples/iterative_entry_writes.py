"""An iterative computation that writes its next step into an entry table.

``Refine`` depends on ``Estimate``. Each ``Refine.make()`` takes one Newton step toward
the square root of ``Problem.target`` and, until the step is small enough, inserts the
next iterate into ``Estimate``. A foreign key from ``Estimate`` to ``Refine`` would
close a cycle, so the dependency graph cannot record that write. The modelled
``iteration`` attribute and the hidden ``_prov`` attribute record it instead.

Each ``populate()`` reads its keys once, at the start, so each call advances every
unfinished problem by one step.

Run against a configured database, with origin capture on::

    DJ_PROVENANCE_CAPTURE=true python examples/iterative_entry_writes.py
"""

import json

import datajoint as dj

schema = dj.Schema("iterative_entry_writes_demo")


@schema
class Problem(dj.Manual):
    definition = """
    problem_id : int32
    ---
    target     : float64     # the number whose square root is wanted
    """


@schema
class Estimate(dj.Manual):
    definition = """
    -> Problem
    iteration  : int32       # 0 for the starting guess; k + 1 is written by Refine k
    ---
    x          : float64     # the estimate at this iteration
    """


@schema
class Refine(dj.Computed):
    definition = """
    -> Estimate
    ---
    change     : float64     # |x(k + 1) - x(k)|
    """

    def make(self, key):
        target = (Problem & key).fetch1("target")
        x = (Estimate & key).fetch1("x")
        x_next = (x + target / x) / 2
        change = abs(x_next - x)
        if change > 1e-12:
            # Not converged: register the next iterate. Its key is derived from this
            # job's key, so a re-run of this job targets the same row.
            Estimate.insert1({**key, "iteration": key["iteration"] + 1, "x": x_next})
        self.insert1({**key, "change": change})


if __name__ == "__main__":
    Problem.insert1({"problem_id": 1, "target": 2.0})
    Estimate.insert1({"problem_id": 1, "iteration": 0, "x": 1.0})

    while Refine.populate()["success_count"]:
        pass

    for row in Estimate.to_dicts(order_by="iteration"):
        print(row["iteration"], row["x"])

    # Which Refine job wrote iteration 3? The hidden attribute is read with SQL until 2.4.
    if Estimate.connection._config.provenance.capture:
        (prov,) = Estimate.connection.query(
            f"SELECT _prov FROM {Estimate.full_table_name} WHERE problem_id = 1 AND iteration = 3"
        ).fetchone()
        prov = json.loads(prov) if isinstance(prov, str) else prov
        print(prov["context"])
        # {'table': '`iterative_entry_writes_demo`.`__refine`',
        #  'key': {'problem_id': 1, 'iteration': 2}, ...}

    schema.drop(prompt=False)
