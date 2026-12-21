"""
Génère un schéma récapitulatif draw.io (.drawio) à partir du fichier Excel
de spécification produit par spec.py.

Chaque dataset est encadré dans un conteneur visible portant son nom.
À l'intérieur, chaque table devient une boîte listant ses colonnes.
Les tables partageant des clés de jointure sont reliées par des flèches et
placées à proximité les unes des autres.

Usage :
    python xlsx_to_drawio.py metadata_spec.xlsx --filter echonet --out recap.drawio
"""

import argparse
from collections import OrderedDict, defaultdict
from xml.sax.saxutils import escape

from openpyxl import load_workbook

# --- Mise en page ---
BOX_WIDTH = 240
HEADER_H = 30
ROW_H = 20
H_GAP = 60
V_GAP = 60
COLS_PER_ROW = 3        # tables par ligne dans un conteneur
PAD = 24
TITLE_H = 36
DS_GAP = 80             # écart entre conteneurs
CONTAINERS_PER_ROW = 2  # conteneurs de dataset par ligne (répartition 2D)

# --- Détection des clés de jointure ---
# Dimensions (hors métriques) considérées comme clés de jointure, en plus de
# toute colonne se terminant par "id". À ajuster selon ton modèle.
JOIN_DIMENSIONS = {
    "date", "domain", "user id", "device type",
    "page url", "page type", "connection status",
}
# Une clé présente dans plus de cette proportion de tables est jugée trop
# ubiquitaire pour être informative (ex. Date partout) et n'est pas tracée,
# SAUF si c'est un identifiant (…id), toujours tracé.
MAX_KEY_SHARE = 0.7

TABLE_HEADER_STYLE = (
    "rounded=0;whiteSpace=wrap;html=1;fillColor=#2F4F8F;fontColor=#FFFFFF;"
    "fontStyle=1;align=center;verticalAlign=middle;"
)
ROW_STYLE = (
    "text;html=1;align=left;verticalAlign=middle;spacingLeft=8;"
    "fillColor=#F2F2F2;strokeColor=#BFBFBF;"
)
ROW_KEY_STYLE = (  # colonne qui sert de clé de jointure : mise en évidence
    "text;html=1;align=left;verticalAlign=middle;spacingLeft=8;fontStyle=1;"
    "fillColor=#FCE5B6;strokeColor=#BFBFBF;"
)
CONTAINER_STYLE = (
    "rounded=1;arcSize=4;whiteSpace=wrap;html=1;fillColor=#EDF0F7;"
    "strokeColor=#2F4F8F;strokeWidth=2;dashed=0;verticalAlign=top;"
    "align=left;fontStyle=1;fontColor=#2F4F8F;fontSize=14;spacingTop=8;spacingLeft=12;"
)
EDGE_STYLE = (
    "edgeStyle=orthogonalEdgeStyle;rounded=1;html=1;jettySize=auto;"
    "strokeColor=#C0504D;strokeWidth=1.5;fontColor=#C0504D;fontSize=11;"
    "endArrow=open;startArrow=open;"
)


def parse_spec(path):
    """Lit l'Excel bandé -> OrderedDict {dataset: {table: [(colonne, kind)]}}."""
    ws = load_workbook(path, read_only=True, data_only=True).active
    data = OrderedDict()
    current_ds = None
    current_table = None
    for row in ws.iter_rows(values_only=True):
        a = str(row[0]).strip() if row and row[0] is not None else ""
        b = str(row[1]).strip() if len(row) > 1 and row[1] is not None else ""
        c = str(row[2]).strip() if len(row) > 2 and row[2] is not None else ""

        if a.startswith("DATA SET"):
            current_ds = a.split(":", 1)[1].strip()
            data.setdefault(current_ds, OrderedDict())
            current_table = None
        elif a.startswith("Table :"):
            current_table = a.split(":", 1)[1].strip()
            if current_ds is None:
                current_ds = "(sans dataset)"
                data.setdefault(current_ds, OrderedDict())
            data[current_ds][current_table] = []
        elif a == "Type de donnée":
            continue
        elif current_ds and current_table and a and c:
            data[current_ds][current_table].append((c, b))
    return data


# --- Jointures ---
def _is_id(name):
    n = name.strip().lower()
    return n == "id" or n.endswith(" id") or n.endswith("_id")


def table_join_keys(columns):
    """Clés de jointure d'une table : identifiants + dimensions connues."""
    keys = set()
    for name, kind in columns:
        if kind and kind.lower().startswith("métri"):
            continue
        if _is_id(name) or name.strip().lower() in JOIN_DIMENSIONS:
            keys.add(name.strip())
    return keys


def compute_relations(flat):
    """flat = [(dataset, table, columns)] -> (keys_par_table, liste d'arêtes).

    Arête = (table_a, table_b, [clés communes tracées]).
    """
    keys_by_table = {t: table_join_keys(cols) for _, t, cols in flat}

    # fréquence de chaque clé (pour écarter les clés trop ubiquitaires)
    freq = defaultdict(int)
    for keys in keys_by_table.values():
        for k in keys:
            freq[k] += 1
    n_tables = max(1, len(keys_by_table))

    def keep(k):
        return _is_id(k) or freq[k] / n_tables <= MAX_KEY_SHARE

    tables = [t for _, t, _ in flat]
    edges = []
    for i in range(len(tables)):
        for j in range(i + 1, len(tables)):
            ta, tb = tables[i], tables[j]
            shared = [k for k in (keys_by_table[ta] & keys_by_table[tb]) if keep(k)]
            if shared:
                edges.append((ta, tb, sorted(shared)))
    return keys_by_table, edges


def order_tables(tables, edges):
    """Ordonne les tables d'un dataset pour rapprocher les tables reliées
    (parcours glouton par degré décroissant)."""
    adj = defaultdict(set)
    for a, b, _ in edges:
        if a in tables and b in tables:
            adj[a].add(b)
            adj[b].add(a)
    remaining = list(tables)
    remaining.sort(key=lambda t: len(adj[t]), reverse=True)

    ordered, seen = [], set()
    for start in remaining:
        if start in seen:
            continue
        stack = [start]
        while stack:
            node = stack.pop(0)
            if node in seen:
                continue
            seen.add(node)
            ordered.append(node)
            for nb in sorted(adj[node], key=lambda t: len(adj[t]), reverse=True):
                if nb not in seen:
                    stack.append(nb)
    return ordered


def _table_height(columns):
    return HEADER_H + ROW_H * max(1, len(columns))


def build_drawio(data):
    cells = ['<mxCell id="0"/>', '<mxCell id="1" parent="0"/>']
    cid = [2]

    def nid():
        cid[0] += 1
        return cid[0]

    # table -> colonnes, et aplatissement pour le calcul des relations
    cols_by_table = {}
    flat = []
    for ds, tables in data.items():
        for t, cols in tables.items():
            cols_by_table[t] = cols
            flat.append((ds, t, cols))
    keys_by_table, edges = compute_relations(flat)

    header_id = {}   # table -> id du bandeau (cible des flèches)

    # --- placement 2D des conteneurs ---
    layout = []      # (dataset, ordered_tables, w, h)
    for dataset, tables in data.items():
        ordered = order_tables(list(tables.keys()), edges)
        n_rows = (len(ordered) + COLS_PER_ROW - 1) // COLS_PER_ROW
        row_h = []
        for s in range(0, len(ordered), COLS_PER_ROW):
            chunk = ordered[s:s + COLS_PER_ROW]
            row_h.append(max(_table_height(cols_by_table[t]) for t in chunk))
        inner_w = COLS_PER_ROW * BOX_WIDTH + (COLS_PER_ROW - 1) * H_GAP
        w = inner_w + 2 * PAD
        h = TITLE_H + sum(row_h) + (n_rows - 1) * V_GAP + 2 * PAD
        layout.append((dataset, ordered, row_h, w, h))

    ds_x, ds_y, line_h, col = 40, 40, 0, 0
    for dataset, ordered, row_h, w, h in layout:
        if col == CONTAINERS_PER_ROW:
            ds_x, col = 40, 0
            ds_y += line_h + DS_GAP
            line_h = 0

        ds_cell = nid()
        cells.append(
            f'<mxCell id="d{ds_cell}" value="{escape("DATA SET : " + dataset)}" '
            f'style="{CONTAINER_STYLE}" vertex="1" parent="1">'
            f'<mxGeometry x="{ds_x}" y="{ds_y}" width="{w}" height="{h}" '
            f'as="geometry"/></mxCell>'
        )
        parent = f"d{ds_cell}"

        for idx, table in enumerate(ordered):
            columns = cols_by_table[table]
            c = idx % COLS_PER_ROW
            line = idx // COLS_PER_ROW
            x = PAD + c * (BOX_WIDTH + H_GAP)
            y = PAD + TITLE_H + sum(row_h[:line]) + line * V_GAP

            tid = nid()
            header_id[table] = f"t{tid}"
            cells.append(
                f'<mxCell id="t{tid}" value="{escape(table)}" '
                f'style="{TABLE_HEADER_STYLE}" vertex="1" parent="{parent}">'
                f'<mxGeometry x="{x}" y="{y}" width="{BOX_WIDTH}" '
                f'height="{HEADER_H}" as="geometry"/></mxCell>'
            )
            tkeys = keys_by_table.get(table, set())
            for r, (name, _kind) in enumerate(columns):
                style = ROW_KEY_STYLE if name.strip() in tkeys else ROW_STYLE
                yy = y + HEADER_H + r * ROW_H
                cells.append(
                    f'<mxCell id="r{nid()}" value="{escape(name)}" '
                    f'style="{style}" vertex="1" parent="{parent}">'
                    f'<mxGeometry x="{x}" y="{yy}" width="{BOX_WIDTH}" '
                    f'height="{ROW_H}" as="geometry"/></mxCell>'
                )

        line_h = max(line_h, h)
        ds_x += w + DS_GAP
        col += 1

    # --- flèches de jointure (parent = layer 1, cross-conteneurs OK) ---
    for a, b, shared in edges:
        if a not in header_id or b not in header_id:
            continue
        label = ", ".join(shared)
        if len(label) > 40:
            label = label[:37] + "…"
        cells.append(
            f'<mxCell id="e{nid()}" value="{escape(label)}" style="{EDGE_STYLE}" '
            f'edge="1" parent="1" source="{header_id[a]}" target="{header_id[b]}">'
            f'<mxGeometry relative="1" as="geometry"/></mxCell>'
        )

    body = "\n        ".join(cells)
    return (
        '<mxfile host="app.diagrams.net">\n'
        '  <diagram name="Recap">\n'
        '    <mxGraphModel dx="800" dy="600" grid="1" gridSize="10" guides="1" '
        'tooltips="1" connect="1" arrows="1" fold="1" page="1" pageScale="1" '
        'pageWidth="2400" pageHeight="2400" math="0" shadow="0">\n'
        '      <root>\n'
        f'        {body}\n'
        '      </root>\n'
        '    </mxGraphModel>\n'
        '  </diagram>\n'
        '</mxfile>\n'
    )


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("xlsx", help="fichier Excel de spécification")
    parser.add_argument("--filter", default="", help="ne garder que les tables contenant ce mot")
    parser.add_argument("--out", default="recap.drawio", help="fichier draw.io de sortie")
    args = parser.parse_args()

    data = parse_spec(args.xlsx)

    if args.filter:
        key = args.filter.lower()
        filtered = OrderedDict()
        for ds, tables in data.items():
            kept = OrderedDict((t, c) for t, c in tables.items() if key in t.lower())
            if kept:
                filtered[ds] = kept
        data = filtered

    if not data:
        print("Aucune table trouvée (vérifie le filtre).")
        return

    xml = build_drawio(data)
    with open(args.out, "w", encoding="utf-8") as f:
        f.write(xml)

    n_tables = sum(len(t) for t in data.values())
    print(f"✅ {len(data)} dataset(s), {n_tables} table(s) → {args.out}")


if __name__ == "__main__":
    main()
