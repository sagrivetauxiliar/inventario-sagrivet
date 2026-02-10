from __future__ import annotations

import sqlite3
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any

from flask import Flask, abort, g, redirect, render_template, request, url_for

BASE_DIR = Path(__file__).resolve().parent
DB_PATH = BASE_DIR / "inventory.db"

app = Flask(__name__)


def get_db() -> sqlite3.Connection:
    db = getattr(g, "db", None)
    if db is None:
        db = sqlite3.connect(DB_PATH)
        db.row_factory = sqlite3.Row
        g.db = db
    return db


@app.teardown_appcontext
def close_db(_: Any) -> None:
    db = g.pop("db", None)
    if db is not None:
        db.close()


def init_db() -> None:
    db = get_db()
    db.executescript(
        """
        CREATE TABLE IF NOT EXISTS products (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            sku TEXT NOT NULL UNIQUE,
            name TEXT NOT NULL,
            description TEXT,
            min_stock INTEGER NOT NULL DEFAULT 0,
            created_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS batches (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            product_id INTEGER NOT NULL,
            lot_code TEXT NOT NULL,
            quantity INTEGER NOT NULL,
            expiration_date TEXT NOT NULL,
            created_at TEXT NOT NULL,
            FOREIGN KEY(product_id) REFERENCES products(id) ON DELETE CASCADE
        );

        CREATE INDEX IF NOT EXISTS idx_batches_product_id ON batches(product_id);
        CREATE INDEX IF NOT EXISTS idx_batches_expiration_date ON batches(expiration_date);
        """
    )
    db.commit()


def seed_products_if_empty() -> None:
    db = get_db()
    count = db.execute("SELECT COUNT(*) AS count FROM products").fetchone()["count"]
    if count > 0:
        return

    today = datetime.utcnow().isoformat()
    product_rows = []
    for i in range(1, 251):
        product_rows.append(
            (
                f"SKU-{i:04d}",
                f"Producto {i}",
                f"Producto de inventario número {i}",
                10,
                today,
            )
        )

    db.executemany(
        """
        INSERT INTO products (sku, name, description, min_stock, created_at)
        VALUES (?, ?, ?, ?, ?)
        """,
        product_rows,
    )

    ids = db.execute("SELECT id FROM products ORDER BY id").fetchall()
    batch_rows = []
    for idx, row in enumerate(ids):
        product_id = row["id"]
        for lot_number in range(1, 4):
            expiration = date.today() + timedelta(days=(idx * 3) + lot_number * 30)
            batch_rows.append(
                (
                    product_id,
                    f"L{product_id:04d}-{lot_number}",
                    25 + lot_number * 5,
                    expiration.isoformat(),
                    today,
                )
            )

    db.executemany(
        """
        INSERT INTO batches (product_id, lot_code, quantity, expiration_date, created_at)
        VALUES (?, ?, ?, ?, ?)
        """,
        batch_rows,
    )

    db.commit()


def inventory_summary() -> dict[str, int]:
    db = get_db()
    result = db.execute(
        """
        SELECT
          COUNT(DISTINCT p.id) AS total_products,
          COUNT(b.id) AS total_batches,
          COALESCE(SUM(b.quantity), 0) AS total_units,
          COALESCE(SUM(CASE WHEN date(b.expiration_date) < date('now') THEN 1 ELSE 0 END), 0) AS expired_batches,
          COALESCE(SUM(CASE WHEN date(b.expiration_date) BETWEEN date('now') AND date('now', '+30 day') THEN 1 ELSE 0 END), 0) AS near_expiry_batches
        FROM products p
        LEFT JOIN batches b ON b.product_id = p.id
        """
    ).fetchone()
    return dict(result)


@app.route("/")
def index() -> str:
    db = get_db()
    query = request.args.get("q", "").strip()
    page = max(int(request.args.get("page", 1)), 1)
    per_page = 25
    offset = (page - 1) * per_page

    filters = ""
    params: list[Any] = []
    if query:
        filters = "WHERE p.name LIKE ? OR p.sku LIKE ?"
        pattern = f"%{query}%"
        params.extend([pattern, pattern])

    total = db.execute(
        f"SELECT COUNT(*) AS count FROM products p {filters}",
        params,
    ).fetchone()["count"]

    rows = db.execute(
        f"""
        SELECT
          p.id,
          p.sku,
          p.name,
          COALESCE(SUM(b.quantity), 0) AS stock,
          MIN(b.expiration_date) AS nearest_expiration
        FROM products p
        LEFT JOIN batches b ON b.product_id = p.id
        {filters}
        GROUP BY p.id, p.sku, p.name
        ORDER BY p.id
        LIMIT ? OFFSET ?
        """,
        [*params, per_page, offset],
    ).fetchall()

    pages = (total + per_page - 1) // per_page
    return render_template(
        "index.html",
        products=rows,
        summary=inventory_summary(),
        query=query,
        page=page,
        pages=pages,
    )


@app.route("/products/<int:product_id>", methods=["GET", "POST"])
def product_detail(product_id: int) -> str:
    db = get_db()
    product = db.execute(
        "SELECT id, sku, name, description, min_stock FROM products WHERE id = ?",
        (product_id,),
    ).fetchone()
    if product is None:
        abort(404)

    if request.method == "POST":
        lot_code = request.form.get("lot_code", "").strip()
        quantity = int(request.form.get("quantity", 0))
        expiration_date = request.form.get("expiration_date", "").strip()

        if not lot_code or quantity <= 0 or not expiration_date:
            abort(400, "Datos del lote inválidos")

        db.execute(
            """
            INSERT INTO batches (product_id, lot_code, quantity, expiration_date, created_at)
            VALUES (?, ?, ?, ?, ?)
            """,
            (product_id, lot_code, quantity, expiration_date, datetime.utcnow().isoformat()),
        )
        db.commit()
        return redirect(url_for("product_detail", product_id=product_id))

    batches = db.execute(
        """
        SELECT id, lot_code, quantity, expiration_date,
               CASE
                  WHEN date(expiration_date) < date('now') THEN 'vencido'
                  WHEN date(expiration_date) <= date('now', '+30 day') THEN 'proximo'
                  ELSE 'vigente'
               END AS status
        FROM batches
        WHERE product_id = ?
        ORDER BY expiration_date ASC
        """,
        (product_id,),
    ).fetchall()

    total_stock = sum(batch["quantity"] for batch in batches)

    return render_template(
        "product_detail.html",
        product=product,
        batches=batches,
        total_stock=total_stock,
    )


@app.route("/init")
def initialize() -> str:
    init_db()
    seed_products_if_empty()
    return redirect(url_for("index"))


if __name__ == "__main__":
    with app.app_context():
        init_db()
        seed_products_if_empty()
    app.run(host="0.0.0.0", port=5000, debug=True)
