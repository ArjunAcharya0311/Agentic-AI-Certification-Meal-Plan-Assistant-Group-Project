"""SQL integrity tests against the nutrition.db SQLite database.

Run with:  uv run pytest tests/sql_tests.py -v
"""

import sqlite3
from pathlib import Path

import pytest

# data/nutrition.db lives at the repo root, one level up from this tests/ folder.
DB_PATH = Path(__file__).resolve().parent.parent / "data" / "nutrition.db"


@pytest.fixture(scope="module")
def conn():
    """Read-only connection shared across the tests in this module."""
    assert DB_PATH.exists(), f"Database not found at {DB_PATH}"
    connection = sqlite3.connect(f"file:{DB_PATH}?mode=ro", uri=True)
    connection.row_factory = sqlite3.Row
    yield connection
    connection.close()


def test_food_nutrients_fdc_ids_exist_in_foods(conn):
    """1) Every fdc_id in food_nutrients must exist in foods (no orphan nutrients)."""
    orphans = conn.execute(
        """
        SELECT DISTINCT fn.fdc_id
        FROM food_nutrients fn
        LEFT JOIN foods f ON f.fdc_id = fn.fdc_id
        WHERE f.fdc_id IS NULL
        """
    ).fetchall()
    assert orphans == [], (
        f"{len(orphans)} fdc_id(s) in food_nutrients missing from foods: "
        f"{[r['fdc_id'] for r in orphans[:10]]}"
    )


def test_food_category_referential_integrity(conn):
    """2) Every food_category_id in foods must exist in the food_category table."""
    bad_refs = conn.execute(
        """
        SELECT DISTINCT f.food_category_id
        FROM foods f
        LEFT JOIN food_category c ON c.id = f.food_category_id
        WHERE f.food_category_id IS NOT NULL AND c.id IS NULL
        """
    ).fetchall()
    assert bad_refs == [], (
        f"{len(bad_refs)} food_category_id(s) in foods missing from food_category: "
        f"{[r['food_category_id'] for r in bad_refs[:10]]}"
    )


def test_food_nutrients_reference_known_nutrients(conn):
    """4) Every nutrient_id in food_nutrients must exist in the nutrients table."""
    unknown = conn.execute(
        """
        SELECT DISTINCT fn.nutrient_id
        FROM food_nutrients fn
        LEFT JOIN nutrients n ON n.id = fn.nutrient_id
        WHERE n.id IS NULL
        """
    ).fetchall()
    assert unknown == [], (
        f"{len(unknown)} nutrient_id(s) in food_nutrients missing from nutrients: "
        f"{[r['nutrient_id'] for r in unknown[:10]]}"
    )


def test_top_5_foods_by_protein(conn):
    """5) Report the top 5 foods by protein content (nutrient 'Protein', id 1003)."""
    rows = conn.execute(
        """
        SELECT f.fdc_id, f.description, fn.amount AS protein_g
        FROM food_nutrients fn
        JOIN foods f ON f.fdc_id = fn.fdc_id
        JOIN nutrients n ON n.id = fn.nutrient_id
        WHERE n.name = 'Protein'
        ORDER BY fn.amount DESC
        LIMIT 5
        """
    ).fetchall()

    assert len(rows) == 5, f"Expected 5 protein rows, got {len(rows)}"

    print("\nTop 5 foods by protein content (g per 100g):")
    for i, r in enumerate(rows, 1):
        print(f"  {i}. {r['description']} (fdc_id={r['fdc_id']}): {r['protein_g']} g")

    # Protein should be sorted descending and be physically plausible (<= 100 g / 100g).
    amounts = [r["protein_g"] for r in rows]
    assert amounts == sorted(amounts, reverse=True), "Results are not sorted by protein desc"
    assert all(0 <= a <= 100 for a in amounts), f"Implausible protein amounts: {amounts}"
