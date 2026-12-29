import io
import os
from typing import List
from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.responses import Response
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas

from auth import get_current_user
from database import get_db, row_to_dict, rows_to_dicts
from models import (
    UserResponse,
    WeddingTableCreate,
    WeddingTableResponse,
    WeddingTableUpdate,
)
from routers.wedding_settings import _get_or_create_wedding_id

router = APIRouter(prefix="/tables", tags=["Wedding Tables"])


@router.get("", response_model=List[WeddingTableResponse])
def get_tables(current_user: UserResponse = Depends(get_current_user)):
    """
    Zwraca listę wszystkich stołów bieżącego wesela wraz z liczbą przypisanych gości.
    """
    with get_db() as client:
        wid = _get_or_create_wedding_id(client, current_user)
        res = client.execute(
            """
            SELECT 
                t.id, 
                t.name, 
                t.capacity, 
                t.shape,
                t.pos_x,
                t.pos_y,
                COUNT(g.id) AS assigned_count
            FROM wedding_tables t
            LEFT JOIN guests g ON g.table_id = t.id AND g.wedding_id = t.wedding_id
            WHERE t.wedding_id = ?
            GROUP BY t.id, t.name, t.capacity, t.shape, t.pos_x, t.pos_y
            ORDER BY t.id ASC
            """,
            [wid],
        )
        return rows_to_dicts(res.rows)


@router.post("", response_model=WeddingTableResponse, status_code=status.HTTP_201_CREATED)
def create_table(
    table: WeddingTableCreate,
    current_user: UserResponse = Depends(get_current_user),
):
    with get_db() as client:
        wid = _get_or_create_wedding_id(client, current_user)
        res = client.execute(
            """
            INSERT INTO wedding_tables (wedding_id, name, capacity, shape, pos_x, pos_y)
            VALUES (?, ?, ?, ?, ?, ?)
            RETURNING id, name, capacity, shape, pos_x, pos_y
            """,
            [wid, table.name.strip(), table.capacity, table.shape, table.pos_x, table.pos_y],
        )
        created = row_to_dict(res.rows[0])
        created["assigned_count"] = 0
        return created


@router.get("/{table_id}", response_model=WeddingTableResponse)
def get_table(
    table_id: int,
    current_user: UserResponse = Depends(get_current_user),
):
    with get_db() as client:
        wid = _get_or_create_wedding_id(client, current_user)
        res = client.execute(
            """
            SELECT 
                t.id, 
                t.name, 
                t.capacity, 
                t.shape,
                t.pos_x,
                t.pos_y,
                COUNT(g.id) AS assigned_count
            FROM wedding_tables t
            LEFT JOIN guests g ON g.table_id = t.id AND g.wedding_id = t.wedding_id
            WHERE t.id = ? AND t.wedding_id = ?
            GROUP BY t.id, t.name, t.capacity, t.shape, t.pos_x, t.pos_y
            """,
            [table_id, wid],
        )
        if not res.rows:
            raise HTTPException(status_code=404, detail="Stół nie został znaleziony")
        return row_to_dict(res.rows[0])


@router.put("/{table_id}", response_model=WeddingTableResponse)
def update_table(
    table_id: int,
    table: WeddingTableUpdate,
    current_user: UserResponse = Depends(get_current_user),
):
    with get_db() as client:
        wid = _get_or_create_wedding_id(client, current_user)
        existing = client.execute(
            "SELECT * FROM wedding_tables WHERE id = ? AND wedding_id = ?",
            [table_id, wid],
        )
        if not existing.rows:
            raise HTTPException(status_code=404, detail="Stół nie został znaleziony")

        current_table = row_to_dict(existing.rows[0])
        update_data = table.model_dump(exclude_unset=True)

        if "capacity" in update_data:
            assigned_res = client.execute(
                "SELECT COUNT(*) as count FROM guests WHERE table_id = ? AND wedding_id = ?",
                [table_id, wid],
            )
            assigned_count = row_to_dict(assigned_res.rows[0])["count"]
            if update_data["capacity"] < assigned_count:
                raise HTTPException(
                    status_code=400,
                    detail=(
                        f"Nie można zmniejszyć pojemności stołu poniżej liczby już "
                        f"przypisanych gości ({assigned_count})"
                    ),
                )

        merged = {**current_table, **update_data}

        client.execute(
            """
            UPDATE wedding_tables
            SET name = ?, capacity = ?, shape = ?, pos_x = ?, pos_y = ?
            WHERE id = ? AND wedding_id = ?
            """,
            [merged["name"], merged["capacity"], merged["shape"], merged.get("pos_x"), merged.get("pos_y"), table_id, wid],
        )

        res = client.execute(
            """
            SELECT 
                t.id, 
                t.name, 
                t.capacity, 
                t.shape,
                t.pos_x,
                t.pos_y,
                COUNT(g.id) AS assigned_count
            FROM wedding_tables t
            LEFT JOIN guests g ON g.table_id = t.id AND g.wedding_id = t.wedding_id
            WHERE t.id = ? AND t.wedding_id = ?
            GROUP BY t.id, t.name, t.capacity, t.shape, t.pos_x, t.pos_y
            """,
            [table_id, wid],
        )
        return row_to_dict(res.rows[0])


@router.delete("/{table_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_table(
    table_id: int,
    current_user: UserResponse = Depends(get_current_user),
):
    with get_db() as client:
        wid = _get_or_create_wedding_id(client, current_user)
        res = client.execute(
            "SELECT id FROM wedding_tables WHERE id = ? AND wedding_id = ?",
            [table_id, wid],
        )
        if not res.rows:
            raise HTTPException(status_code=404, detail="Stół nie został znaleziony")

        client.execute(
            "UPDATE guests SET table_id = NULL WHERE table_id = ? AND wedding_id = ?",
            [table_id, wid],
        )
        client.execute(
            "DELETE FROM wedding_tables WHERE id = ? AND wedding_id = ?",
            [table_id, wid],
        )


@router.post("/cleanup-conflicts")
def cleanup_table_conflicts(current_user: UserResponse = Depends(get_current_user)):
    """Usuwa ze stołów gości, którzy odmówili udziału lub są na liście rozważanych."""
    with get_db() as client:
        wid = _get_or_create_wedding_id(client, current_user)
        res = client.execute(
            """
            UPDATE guests
            SET table_id = NULL
            WHERE wedding_id = ?
              AND table_id IS NOT NULL
              AND (rsvp_status = 'declined' OR list_status = 'considered')
            RETURNING id
            """,
            [wid],
        )
        return {"unassigned_count": len(res.rows)}


def _get_pdf_fonts():
    regular, bold = "Helvetica", "Helvetica-Bold"
    candidates = [
        ("DejaVuSans", "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", "DejaVuSansBold", "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"),
        ("ArialPL", "C:\\Windows\\Fonts\\arial.ttf", "ArialPLBold", "C:\\Windows\\Fonts\\arialbd.ttf"),
    ]
    for r_name, r_path, b_name, b_path in candidates:
        if os.path.exists(r_path):
            if r_name not in pdfmetrics.getRegisteredFontNames():
                pdfmetrics.registerFont(TTFont(r_name, r_path))
            regular = r_name
            if os.path.exists(b_path):
                if b_name not in pdfmetrics.getRegisteredFontNames():
                    pdfmetrics.registerFont(TTFont(b_name, b_path))
                bold = b_name
            else:
                bold = r_name
            break
    return regular, bold


@router.get("/export/pdf")
def export_tables_pdf(current_user: UserResponse = Depends(get_current_user)):
    """Generuje czytelny PDF z planem stołów, dietami i alergiami dla koordynatora / sali."""
    with get_db() as client:
        wid = _get_or_create_wedding_id(client, current_user)
        wed_res = client.execute("SELECT wedding_name FROM weddings WHERE id = ?", [wid])
        wedding_name = row_to_dict(wed_res.rows[0])["wedding_name"] if wed_res.rows else "Nasze Wesele"

        tables_res = client.execute(
            "SELECT id, name, capacity, shape FROM wedding_tables WHERE wedding_id = ? ORDER BY id ASC",
            [wid],
        )
        tables_list = rows_to_dicts(tables_res.rows)

        guests_res = client.execute(
            """
            SELECT id, table_id, first_name, last_name, age_category, rsvp_status, diet,
                   needs_hotel, allergies_notes, list_status
            FROM guests
            WHERE wedding_id = ? AND COALESCE(list_status, 'certain') != 'considered'
            ORDER BY last_name ASC, first_name ASC
            """,
            [wid],
        )
        all_guests = rows_to_dicts(guests_res.rows)

    by_table = {t["id"]: [] for t in tables_list}
    unassigned = []
    for g in all_guests:
        if g.get("table_id") in by_table:
            by_table[g["table_id"]].append(g)
        elif g.get("table_id") is None and g.get("rsvp_status") != "declined":
            unassigned.append(g)

    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=A4)
    width, height = A4
    font_reg, font_bold = _get_pdf_fonts()

    margin_x = 18 * mm
    y = height - 20 * mm

    def check_page(needed_mm: float):
        nonlocal y
        if y - needed_mm * mm < 18 * mm:
            c.showPage()
            y = height - 20 * mm

    c.setFont(font_bold, 16)
    c.setFillColor(colors.HexColor("#0f172a"))
    c.drawString(margin_x, y, f"{wedding_name} — Plan Stołów")
    y -= 6 * mm

    total_assigned = sum(len(v) for v in by_table.values())
    total_cap = sum(t["capacity"] for t in tables_list)
    c.setFont(font_reg, 9.5)
    c.setFillColor(colors.HexColor("#475569"))
    c.drawString(margin_x, y, f"Stołów: {len(tables_list)}  |  Przypisanych gości: {total_assigned} / {total_cap} miejsc")
    y -= 9 * mm

    age_labels = {"adult": "Dorosły", "child": "Dziecko", "toddler": "Maluch"}
    rsvp_labels = {"confirmed": "Tak", "pending": "Oczekuje", "declined": "Odmowa"}

    for t in tables_list:
        t_guests = by_table[t["id"]]
        check_page(22)
        shape_pl = "okrągły" if t["shape"] == "round" else "prostokątny"
        c.setFillColor(colors.HexColor("#ecfdf5"))
        c.rect(margin_x, y - 5 * mm, width - 2 * margin_x, 7.5 * mm, stroke=0, fill=1)
        c.setFillColor(colors.HexColor("#065f46"))
        c.setFont(font_bold, 11)
        c.drawString(margin_x + 3 * mm, y - 3 * mm, f"{t['name']} ({shape_pl}) — {len(t_guests)} / {t['capacity']} os.")
        y -= 9 * mm

        if not t_guests:
            c.setFont(font_reg, 9)
            c.setFillColor(colors.HexColor("#94a3b8"))
            c.drawString(margin_x + 4 * mm, y, "Brak przypisanych gości")
            y -= 6 * mm
        else:
            for idx, g in enumerate(t_guests, start=1):
                check_page(8)
                parts = [f"{idx}. {g['first_name']} {g['last_name']}"]
                parts.append(f"[{age_labels.get(g.get('age_category'), 'Dorosły')}]")
                parts.append(f"RSVP: {rsvp_labels.get(g.get('rsvp_status'), 'Oczekuje')}")
                if g.get("diet") and g["diet"] != "standard":
                    parts.append(f"Dieta: {g['diet']}")
                if g.get("needs_hotel") == 1:
                    parts.append("Hotel")
                if g.get("allergies_notes"):
                    parts.append(f"UWAGA: {g['allergies_notes']}")
                line = "  •  ".join(parts)
                c.setFont(font_reg, 8.8)
                c.setFillColor(colors.HexColor("#b91c1c") if g.get("rsvp_status") == "declined" or g.get("allergies_notes") else colors.HexColor("#1e293b"))
                c.drawString(margin_x + 3 * mm, y, line[:115])
                y -= 5 * mm
        y -= 4 * mm

    if unassigned:
        check_page(18)
        c.setFont(font_bold, 11)
        c.setFillColor(colors.HexColor("#92400e"))
        c.drawString(margin_x, y, f"Nieprzypisani goście ({len(unassigned)})")
        y -= 6 * mm
        for g in unassigned:
            check_page(6)
            c.setFont(font_reg, 8.8)
            c.setFillColor(colors.HexColor("#334155"))
            c.drawString(margin_x + 3 * mm, y, f"- {g['first_name']} {g['last_name']} ({g.get('diet') or 'standard'})")
            y -= 4.8 * mm

    c.save()
    pdf_bytes = buf.getvalue()
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": 'attachment; filename="Plan_Stolow.pdf"'},
    )