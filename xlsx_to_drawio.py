"""
Génère un schéma récapitulatif draw.io (.drawio) à partir du fichier Excel
de spécification produit par spec.py.

Chaque dataset est encadré dans un conteneur visible portant son nom.
À l'intérieur, chaque table devient une boîte listant ses colonnes.
On peut filtrer les tables par un mot-clé (ex. "echonet").

Usage :
    python xlsx_to_drawio.py metadata_spec.xlsx --filter echonet --out recap.drawio
"""

import argparse
from collections import OrderedDict
from xml.sax.saxutils import escape

from openpyxl import load_workbook

# --- Mise en page ---
BOX_WIDTH = 240
HEADER_H = 30            # bandeau nom de table
ROW_H = 20              # ligne colonne
H_GAP = 40             # écart horizontal entre tables
V_GAP = 40             # écart vertical entre lignes de tables
COLS_PER_ROW = 3       # tables par ligne dans un conteneur
PAD = 24              # marge intérieure du conteneur
TITLE_H = 36            # bandeau nom du dataset
DS_GAP = 60            # écart vertical entre deux conteneurs de dataset

TABLE_HEADER_STYLE = (
    "rounded=0;whiteSpace=wrap;html=1;fillColor=#2F4F8F;fontColor=#FFFFFF;"
    "fontStyle=1;align=center;verticalAlign=middle;"
)
ROW_STYLE = (
    "text;html=1;align=left;verticalAlign=middle;spacingLeft=8;"
    "fillColor=#F2F2F2;strokeColor=#BFBFBF;"
)
CONTAINER_STYLE = (
    "rounded=1;arcSize=4;whiteSpace=wrap;html=1;fillColor=#EDF0F7;"
    "strokeColor=#2F4F8F;strokeWidth=2;dashed=0;verticalAlign=top;"
    "align=left;fontStyle=1;fontColor=#2F4F8F;fontSize=14;spacingTop=8;spacingLeft=12;"
)


def parse_spec(path):
    """Lit l'Excel bandé -> OrderedDict {dataset: OrderedDict {table: [colonnes]}}."""
    ws = load_workbook(path, read_only=True, data_only=True).active
    data = OrderedDict()
    current_ds = None
    current_table = None
    for row in ws.iter_rows(values_only=True):
        a = str(row[0]).strip() if row and row[0] is not None else ""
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
            continue  # ligne d'en-tête
        elif current_ds and current_table and a and c:
            data[current_ds][current_table].append(c)  # ligne colonne
    return data


def _table_height(columns):
    return HEADER_H + ROW_H * max(1, len(columns))


def build_drawio(data):
    """Construit le XML : un conteneur par dataset, des boîtes-tables dedans."""
    cells = ['<mxCell id="0"/>', '<mxCell id="1" parent="0"/>']
    cid = [2]

    def nid():
        cid[0] += 1
        return cid[0]

    ds_y = 40  # position verticale du conteneur courant

    for dataset, tables in data.items():
        items = list(tables.items())
        if not items:
            continue

        # hauteur de chaque ligne de tables (tables de hauteurs variables)
        row_heights = []
        for start in range(0, len(items), COLS_PER_ROW):
            chunk = items[start:start + COLS_PER_ROW]
            row_heights.append(max(_table_height(cols) for _, cols in chunk))

        n_rows = len(row_heights)
        inner_w = COLS_PER_ROW * BOX_WIDTH + (COLS_PER_ROW - 1) * H_GAP
        container_w = inner_w + 2 * PAD
        container_h = TITLE_H + sum(row_heights) + (n_rows - 1) * V_GAP + 2 * PAD

        # conteneur du dataset
        ds_cell = nid()
        cells.append(
            f'<mxCell id="d{ds_cell}" value="{escape("DATA SET : " + dataset)}" '
            f'style="{CONTAINER_STYLE}" vertex="1" parent="1">'
            f'<mxGeometry x="40" y="{ds_y}" width="{container_w}" '
            f'height="{container_h}" as="geometry"/></mxCell>'
        )
        parent = f"d{ds_cell}"

        # tables, en coordonnées RELATIVES au conteneur
        for idx, (table, columns) in enumerate(items):
            col = idx % COLS_PER_ROW
            line = idx // COLS_PER_ROW
            x = PAD + col * (BOX_WIDTH + H_GAP)
            y = PAD + TITLE_H + sum(row_heights[:line]) + line * V_GAP

            tid = nid()
            cells.append(
                f'<mxCell id="t{tid}" value="{escape(table)}" '
                f'style="{TABLE_HEADER_STYLE}" vertex="1" parent="{parent}">'
                f'<mxGeometry x="{x}" y="{y}" width="{BOX_WIDTH}" '
                f'height="{HEADER_H}" as="geometry"/></mxCell>'
            )
            for r, column in enumerate(columns):
                yy = y + HEADER_H + r * ROW_H
                cells.append(
                    f'<mxCell id="r{nid()}" value="{escape(column)}" '
                    f'style="{ROW_STYLE}" vertex="1" parent="{parent}">'
                    f'<mxGeometry x="{x}" y="{yy}" width="{BOX_WIDTH}" '
                    f'height="{ROW_H}" as="geometry"/></mxCell>'
                )

        ds_y += container_h + DS_GAP

    body = "\n        ".join(cells)
    return (
        '<mxfile host="app.diagrams.net">\n'
        '  <diagram name="Recap">\n'
        '    <mxGraphModel dx="800" dy="600" grid="1" gridSize="10" guides="1" '
        'tooltips="1" connect="1" arrows="1" fold="1" page="1" pageScale="1" '
        'pageWidth="1600" pageHeight="2400" math="0" shadow="0">\n'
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
    for ds, tables in data.items():
        print(f"   [{ds}]")
        for t, c in tables.items():
            print(f"      - {t} ({len(c)} colonnes)")


if __name__ == "__main__":
    main()
