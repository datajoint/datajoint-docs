"""Generate the iterative-computation figure for ``src/explanation/writing-to-entry-tables.md``.

Hand-built for the same reason as ``gen_fanout_diagram.py``: ``dj.Diagram`` draws
dependencies, and the subject of the figure is a write that is not one. ``Refine``
inserts the next iterate into ``Estimate``, the table it depends on. A foreign key in
that direction would close a cycle, so there is none, and ``dj.Diagram`` shows only
``Problem -> Estimate -> Refine``.

The notation matches generated diagrams and ``gen_fanout_diagram.py``:

* **Tier by shape and color.** ``Manual`` is a green rounded box, ``Computed`` an orange
  ellipse, in the colors ``dj.Diagram`` emits (datajoint-python #1544), light and dark.
* **Dependency edges are navy and carry no arrowheads.** Edge weight is cardinality:
  ``Problem -> Estimate`` is thin, because ``Estimate`` adds ``iteration`` to its key;
  ``Estimate -> Refine`` is thick, because ``Refine`` declares only ``-> Estimate``.
* **An underlined name introduces a primary-key attribute of its own.**
* **The write is dashed and has an arrowhead**, which is what tells it apart from a
  dependency.

The tables match the code on the page and in ``examples/iterative_entry_writes.py``.

Usage::

    python scripts/gen_iterative_diagram.py

Writes ``src/images/iterative-entry-writes.svg``. Idempotent.
"""

from pathlib import Path

OUT = Path(__file__).resolve().parent.parent / "src" / "images" / "iterative-entry-writes.svg"

W, H = 900, 290

# Tier colors as dj.Diagram emits them (fill, stroke, text) -- datajoint-python #1544.
TIER = {
    "manual": ("#E8F0E9", "#3E7A52", "#28513A"),
    "computed": ("#FFEDE5", "#FF5113", "#B23200"),
}
TIER_DARK = {
    "manual": ("#16281F", "#6BBF94", "#BCE6CF"),
    "computed": ("#331B12", "#FF7A47", "#FFC7AE"),
}
EDGE, EDGE_DARK = "#171C39", "#AEB6C2"
GREY, GREY_DARK = "#808285", "#9DA0A4"
BG, BG_DARK = "#FFFFFF", "#161A21"

FONT = "Helvetica, sans-serif"

svg = []


def name(x, y, text, tier, size=15, underline=False):
    svg.append(f'<text class="t-{tier}" x="{x}" y="{y}" text-anchor="middle" '
               f'font-size="{size}" font-weight="600" fill="{TIER[tier][2]}">{text}</text>')
    if underline:
        half = len(text) * size * 0.55 / 2
        svg.append(f'<line class="u-{tier}" x1="{x - half:.1f}" y1="{y + 3.5}" '
                   f'x2="{x + half:.1f}" y2="{y + 3.5}" stroke="{TIER[tier][2]}" '
                   f'stroke-width="1.1"/>')


def manual(cx, cy, label, w=168, h=46, underline=True):
    f, s, _ = TIER["manual"]
    svg.append(f'<rect class="f-manual" x="{cx - w / 2}" y="{cy - h / 2}" width="{w}" '
               f'height="{h}" rx="7" fill="{f}" stroke="{s}" stroke-width="1.6"/>')
    name(cx, cy + 5, label, "manual", underline=underline)


def computed(cx, cy, label, rx=70, ry=26, underline=False):
    f, s, _ = TIER["computed"]
    svg.append(f'<ellipse class="f-computed" cx="{cx}" cy="{cy}" rx="{rx}" ry="{ry}" '
               f'fill="{f}" stroke="{s}" stroke-width="1.6"/>')
    name(cx, cy + 5, label, "computed", underline=underline)


def main():
    svg.append(f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" '
               f'viewBox="0 0 {W} {H}" font-family="{FONT}">')

    dark = "\n".join(
        f'    .f-{k} {{ fill: {v[0]}; stroke: {v[1]}; }}\n'
        f'    .t-{k} {{ fill: {v[2]}; }}\n'
        f'    .u-{k} {{ stroke: {v[2]}; }}' for k, v in TIER_DARK.items())
    svg.append(f"""<style>
  svg {{ background-color: {BG}; }}
  .edge {{ stroke: {EDGE}; fill: none; }}
  .note {{ fill: {GREY}; font-size: 12.5px; }}
  .arrow {{ fill: {EDGE}; }}
@media (prefers-color-scheme: dark) {{
    svg {{ background-color: {BG_DARK}; }}
    .edge {{ stroke: {EDGE_DARK}; }}
    .note {{ fill: {GREY_DARK}; }}
    .arrow {{ fill: {EDGE_DARK}; }}
{dark}
}}
</style>""")
    svg.append('<defs><marker id="wr" markerWidth="7" markerHeight="7" refX="6" '
               'refY="2.4" orient="auto">'
               '<path class="arrow" d="M0,0 L6,2.4 L0,4.8 Z"/></marker></defs>')

    CY = 60

    # Problem -> Estimate: thin, Estimate adds `iteration` to the key.
    manual(112, CY, "Problem")
    svg.append(f'<line class="edge" x1="196" y1="{CY}" x2="316" y2="{CY}" stroke-width="1.5"/>')
    manual(400, CY, "Estimate")
    # Estimate -> Refine: thick, Refine's key is exactly Estimate's.
    svg.append(f'<line class="edge" x1="484" y1="{CY}" x2="650" y2="{CY}" stroke-width="3.2"/>')
    computed(720, CY, "Refine")

    # The write back: Refine inserts the next iterate into Estimate.
    svg.append(f'<path class="edge" d="M720,{CY + 26} C720,{CY + 120} 400,{CY + 120} 400,{CY + 29}" '
               f'stroke-width="1.5" stroke-dasharray="6 4" marker-end="url(#wr)"/>')
    svg.append(f'<text class="note" x="560" y="{CY + 115}" text-anchor="middle" '
               f'font-weight="600">insert iteration k + 1, until converged</text>')
    svg.append(f'<text class="note" x="560" y="{CY + 140}" text-anchor="middle" '
               f'font-style="italic">no foreign key from Estimate to Refine: it would close a cycle</text>')

    # legend
    ly = 250
    svg.append(f'<line class="edge" x1="24" y1="{ly - 26}" x2="{W - 24}" y2="{ly - 26}" '
               f'stroke-width="0.8" opacity="0.28"/>')
    f, s, _ = TIER["computed"]
    svg.append(f'<ellipse class="f-computed" cx="42" cy="{ly - 5}" rx="16" ry="8" '
               f'fill="{f}" stroke="{s}" stroke-width="1.4"/>')
    svg.append(f'<text class="note" x="68" y="{ly}">Computed</text>')
    f, s, _ = TIER["manual"]
    svg.append(f'<rect class="f-manual" x="152" y="{ly - 13}" width="32" height="16" '
               f'rx="7" fill="{f}" stroke="{s}" stroke-width="1.4"/>')
    svg.append(f'<text class="note" x="192" y="{ly}">Manual</text>')
    svg.append(f'<line class="edge" x1="300" y1="{ly - 5}" x2="340" y2="{ly - 5}" '
               f'stroke-width="3.2"/>')
    svg.append(f'<text class="note" x="348" y="{ly}">dependency (no arrowhead)</text>')
    svg.append(f'<line class="edge" x1="546" y1="{ly - 5}" x2="586" y2="{ly - 5}" '
               f'stroke-width="1.5" stroke-dasharray="6 4" marker-end="url(#wr)"/>')
    svg.append(f'<text class="note" x="594" y="{ly}">a write, not a dependency</text>')
    svg.append(f'<text class="note" x="68" y="{ly + 26}" font-style="italic">'
               f'an underlined name introduces a primary-key attribute of its own</text>')

    svg.append("</svg>")
    OUT.write_text("\n".join(svg) + "\n")
    print(f"{OUT.relative_to(Path.cwd())}: written")


if __name__ == "__main__":
    main()
