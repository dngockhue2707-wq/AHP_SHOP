from flask import Flask, render_template, request, redirect, url_for, flash
import json

from db import get_connection
from ahp import ahp_weights, build_reciprocal_matrix, synthesize, safe_float

app = Flask(__name__)
app.secret_key = "ahp_secret_key_123"


@app.route("/")
def index():
    conn = get_connection()
    cur = conn.cursor()

    try:
        cur.execute("SELECT * FROM tieu_chi ORDER BY id")
        criteria = cur.fetchall()

        cur.execute("SELECT * FROM kenh_mua_sam ORDER BY id")
        channels = cur.fetchall()

        cur.execute("""
            SELECT id, tieu_de, ngay_tao
            FROM phien_danh_gia
            ORDER BY id DESC
            LIMIT 10
        """)
        sessions = cur.fetchall()

        return render_template(
            "index.html",
            criteria=criteria,
            channels=channels,
            sessions=sessions
        )
    finally:
        cur.close()
        conn.close()


@app.route("/create-session", methods=["POST"])
def create_session():
    tieu_de = request.form.get("tieu_de", "").strip()

    if not tieu_de:
        flash("Vui lòng nhập tiêu đề phiên đánh giá.", "danger")
        return redirect(url_for("index"))

    conn = get_connection()
    cur = conn.cursor()

    try:
        cur.execute("""
            INSERT INTO phien_danh_gia(tieu_de)
            VALUES (%s)
            RETURNING id
        """, (tieu_de,))
        phien_id = cur.fetchone()["id"]

        cur.execute("SELECT id FROM tieu_chi ORDER BY id")
        all_criteria = cur.fetchall()

        for idx, item in enumerate(all_criteria, start=1):
            cur.execute("""
                INSERT INTO phien_tieu_chi(phien_id, tieu_chi_id, thu_tu, che_do)
                VALUES (%s, %s, %s, 'goi_y_he_thong')
            """, (phien_id, item["id"], idx))

        conn.commit()
        flash("Tạo phiên đánh giá thành công.", "success")
        return redirect(url_for("input_criteria", phien_id=phien_id))

    except Exception as e:
        conn.rollback()
        flash(f"Lỗi tạo phiên: {str(e)}", "danger")
        return redirect(url_for("index"))

    finally:
        cur.close()
        conn.close()


@app.route("/criteria/<int:phien_id>")
def input_criteria(phien_id):
    conn = get_connection()
    cur = conn.cursor()

    try:
        cur.execute("""
            SELECT id, tieu_de, ngay_tao
            FROM phien_danh_gia
            WHERE id = %s
        """, (phien_id,))
        eval_session = cur.fetchone()

        if not eval_session:
            flash("Không tìm thấy phiên đánh giá.", "danger")
            return redirect(url_for("index"))

        cur.execute("""
            SELECT tc.id, tc.ma_tieu_chi, tc.ten_tieu_chi, tc.mo_ta, ptc.thu_tu
            FROM phien_tieu_chi ptc
            JOIN tieu_chi tc ON tc.id = ptc.tieu_chi_id
            WHERE ptc.phien_id = %s
            ORDER BY ptc.thu_tu
        """, (phien_id,))
        criteria = cur.fetchall()

        cur.execute("""
            SELECT tieu_chi_a, tieu_chi_b, gia_tri
            FROM so_sanh_cap_tieu_chi
            WHERE phien_id = %s
        """, (phien_id,))
        saved_rows = cur.fetchall()

        saved_map = {}
        for row in saved_rows:
            saved_map[f"{row['tieu_chi_a']}_{row['tieu_chi_b']}"] = float(row["gia_tri"])

        return render_template(
            "input_criteria.html",
            phien_id=phien_id,
            eval_session=eval_session,
            criteria=criteria,
            saved_map=saved_map
        )
    finally:
        cur.close()
        conn.close()


@app.route("/save-criteria/<int:phien_id>", methods=["POST"])
def save_criteria(phien_id):
    conn = get_connection()
    cur = conn.cursor()

    try:
        cur.execute("DELETE FROM so_sanh_cap_tieu_chi WHERE phien_id = %s", (phien_id,))

        for key, value in request.form.items():
            if key.startswith("pair_"):
                parts = key.split("_")
                if len(parts) != 3:
                    continue

                _, a, b = parts
                a = int(a)
                b = int(b)
                val = safe_float(value, 1.0)

                if a == b:
                    continue

                if val <= 0:
                    val = 1.0

                if a > b:
                    a, b = b, a
                    val = 1.0 / val

                cur.execute("""
                    INSERT INTO so_sanh_cap_tieu_chi(phien_id, tieu_chi_a, tieu_chi_b, gia_tri)
                    VALUES (%s, %s, %s, %s)
                """, (phien_id, a, b, val))

        conn.commit()
        flash("Đã lưu ma trận tiêu chí.", "success")
        return redirect(url_for("input_alternatives", phien_id=phien_id))

    except Exception as e:
        conn.rollback()
        flash(f"Lỗi lưu ma trận tiêu chí: {str(e)}", "danger")
        return redirect(url_for("input_criteria", phien_id=phien_id))

    finally:
        cur.close()
        conn.close()


@app.route("/alternatives/<int:phien_id>")
def input_alternatives(phien_id):
    conn = get_connection()
    cur = conn.cursor()

    try:
        cur.execute("""
            SELECT id, tieu_de, ngay_tao
            FROM phien_danh_gia
            WHERE id = %s
        """, (phien_id,))
        eval_session = cur.fetchone()

        if not eval_session:
            flash("Không tìm thấy phiên đánh giá.", "danger")
            return redirect(url_for("index"))

        cur.execute("""
            SELECT tc.id, tc.ma_tieu_chi, tc.ten_tieu_chi, ptc.thu_tu
            FROM phien_tieu_chi ptc
            JOIN tieu_chi tc ON tc.id = ptc.tieu_chi_id
            WHERE ptc.phien_id = %s
            ORDER BY ptc.thu_tu
        """, (phien_id,))
        criteria = cur.fetchall()

        cur.execute("""
            SELECT id, ma_kenh, ten_kenh
            FROM kenh_mua_sam
            ORDER BY CASE ma_kenh
                WHEN 'shopee' THEN 1
                WHEN 'tiktok' THEN 2
                WHEN 'lazada' THEN 3
                ELSE 99
            END
        """)
        channels = cur.fetchall()

        cur.execute("""
            SELECT tieu_chi_id, kenh_a, kenh_b, gia_tri
            FROM so_sanh_cap_kenh
            WHERE phien_id = %s
        """, (phien_id,))
        saved_rows = cur.fetchall()

        saved_map = {}
        for row in saved_rows:
            key = f"{row['tieu_chi_id']}_{row['kenh_a']}_{row['kenh_b']}"
            saved_map[key] = float(row["gia_tri"])

        return render_template(
            "input_alternatives.html",
            phien_id=phien_id,
            eval_session=eval_session,
            criteria=criteria,
            channels=channels,
            saved_map=saved_map
        )
    finally:
        cur.close()
        conn.close()


@app.route("/save-alternatives/<int:phien_id>", methods=["POST"])
def save_alternatives(phien_id):
    conn = get_connection()
    cur = conn.cursor()

    try:
        cur.execute("DELETE FROM so_sanh_cap_kenh WHERE phien_id = %s", (phien_id,))

        for key, value in request.form.items():
            if key.startswith("alt_"):
                parts = key.split("_")
                if len(parts) != 4:
                    continue

                _, tieu_chi_id, kenh_a, kenh_b = parts
                tieu_chi_id = int(tieu_chi_id)
                kenh_a = int(kenh_a)
                kenh_b = int(kenh_b)
                val = safe_float(value, 1.0)

                if kenh_a == kenh_b:
                    continue

                if val <= 0:
                    val = 1.0

                if kenh_a > kenh_b:
                    kenh_a, kenh_b = kenh_b, kenh_a
                    val = 1.0 / val

                cur.execute("""
                    INSERT INTO so_sanh_cap_kenh(phien_id, tieu_chi_id, kenh_a, kenh_b, gia_tri)
                    VALUES (%s, %s, %s, %s, %s)
                """, (phien_id, tieu_chi_id, kenh_a, kenh_b, val))

        conn.commit()
        flash("Đã lưu ma trận phương án theo từng tiêu chí.", "success")
        return redirect(url_for("calculate_ahp", phien_id=phien_id))

    except Exception as e:
        conn.rollback()
        flash(f"Lỗi lưu ma trận phương án: {str(e)}", "danger")
        return redirect(url_for("input_alternatives", phien_id=phien_id))

    finally:
        cur.close()
        conn.close()


@app.route("/calculate/<int:phien_id>")
def calculate_ahp(phien_id):
    conn = get_connection()
    cur = conn.cursor()

    try:
        cur.execute("""
            SELECT id, tieu_de, ngay_tao
            FROM phien_danh_gia
            WHERE id = %s
        """, (phien_id,))
        eval_session = cur.fetchone()

        if not eval_session:
            flash("Không tìm thấy phiên đánh giá.", "danger")
            return redirect(url_for("index"))

        cur.execute("""
            SELECT tc.id, tc.ma_tieu_chi, tc.ten_tieu_chi, ptc.thu_tu
            FROM phien_tieu_chi ptc
            JOIN tieu_chi tc ON tc.id = ptc.tieu_chi_id
            WHERE ptc.phien_id = %s
            ORDER BY ptc.thu_tu
        """, (phien_id,))
        criteria = cur.fetchall()

        cur.execute("""
            SELECT id, ma_kenh, ten_kenh
            FROM kenh_mua_sam
            ORDER BY CASE ma_kenh
                WHEN 'shopee' THEN 1
                WHEN 'tiktok' THEN 2
                WHEN 'lazada' THEN 3
                ELSE 99
            END
        """)
        channels = cur.fetchall()

        if len(criteria) < 2:
            flash("Cần ít nhất 2 tiêu chí để tính AHP.", "danger")
            return redirect(url_for("input_criteria", phien_id=phien_id))

        if len(channels) < 2:
            flash("Cần ít nhất 2 phương án để tính AHP.", "danger")
            return redirect(url_for("input_alternatives", phien_id=phien_id))

        n = len(criteria)
        m = len(channels)

        criteria_id_to_index = {c["id"]: i for i, c in enumerate(criteria)}
        channel_id_to_index = {c["id"]: i for i, c in enumerate(channels)}

        cur.execute("""
            SELECT tieu_chi_a, tieu_chi_b, gia_tri
            FROM so_sanh_cap_tieu_chi
            WHERE phien_id = %s
            ORDER BY tieu_chi_a, tieu_chi_b
        """, (phien_id,))
        raw_criteria = cur.fetchall()

        expected_criteria_pairs = n * (n - 1) // 2
        if len(raw_criteria) < expected_criteria_pairs:
            flash("Bạn chưa nhập đủ ma trận so sánh cặp tiêu chí.", "danger")
            return redirect(url_for("input_criteria", phien_id=phien_id))

        comparisons_criteria = []
        for row in raw_criteria:
            i = criteria_id_to_index[row["tieu_chi_a"]]
            j = criteria_id_to_index[row["tieu_chi_b"]]
            comparisons_criteria.append((i, j, float(row["gia_tri"])))

        matrix_criteria = build_reciprocal_matrix(n, comparisons_criteria)
        criteria_weights, lambda_max, ci, cr = ahp_weights(matrix_criteria)

        expected_alt_pairs = m * (m - 1) // 2
        alternative_weights_by_criteria = []
        detail_by_criteria = []
        diem_kenh_json = {}

        for c in criteria:
            cur.execute("""
                SELECT kenh_a, kenh_b, gia_tri
                FROM so_sanh_cap_kenh
                WHERE phien_id = %s AND tieu_chi_id = %s
                ORDER BY kenh_a, kenh_b
            """, (phien_id, c["id"]))
            raw_alt = cur.fetchall()

            if len(raw_alt) < expected_alt_pairs:
                flash(f"Bạn chưa nhập đủ ma trận phương án cho tiêu chí: {c['ten_tieu_chi']}", "danger")
                return redirect(url_for("input_alternatives", phien_id=phien_id))

            comparisons_alt = []
            for row in raw_alt:
                i = channel_id_to_index[row["kenh_a"]]
                j = channel_id_to_index[row["kenh_b"]]
                comparisons_alt.append((i, j, float(row["gia_tri"])))

            matrix_alt = build_reciprocal_matrix(m, comparisons_alt)
            alt_weights, alt_lambda, alt_ci, alt_cr = ahp_weights(matrix_alt)

            alternative_weights_by_criteria.append(alt_weights.tolist())

            channel_details = []
            diem_kenh_json[c["ten_tieu_chi"]] = {}

            for i in range(m):
                item = {
                    "kenh_id": channels[i]["id"],
                    "ten_kenh": channels[i]["ten_kenh"],
                    "trong_so": float(alt_weights[i])
                }
                channel_details.append(item)
                diem_kenh_json[c["ten_tieu_chi"]][channels[i]["ten_kenh"]] = float(alt_weights[i])

            detail_by_criteria.append({
                "tieu_chi_id": c["id"],
                "ten_tieu_chi": c["ten_tieu_chi"],
                "lambda_max": float(alt_lambda),
                "ci": float(alt_ci),
                "cr": float(alt_cr),
                "channels": channel_details
            })

        final_scores = synthesize(criteria_weights, alternative_weights_by_criteria)

        ranking = []
        for i in range(m):
            ranking.append({
                "kenh_id": channels[i]["id"],
                "ten_kenh": channels[i]["ten_kenh"],
                "diem": float(final_scores[i])
            })

        ranking.sort(key=lambda x: x["diem"], reverse=True)

        trong_so_tieu_chi = {}
        criteria_detail = []

        for i in range(n):
            trong_so_tieu_chi[criteria[i]["ten_tieu_chi"]] = float(criteria_weights[i])
            criteria_detail.append({
                "tieu_chi_id": criteria[i]["id"],
                "ma_tieu_chi": criteria[i]["ma_tieu_chi"],
                "ten_tieu_chi": criteria[i]["ten_tieu_chi"],
                "trong_so": float(criteria_weights[i])
            })

        ghi_chu = {
            "lambda_max": float(lambda_max),
            "CI": float(ci),
            "CR": float(cr),
            "hop_le": bool(cr < 0.1),
            "chi_tiet_tieu_chi": criteria_detail,
            "chi_tiet_phuong_an_theo_tieu_chi": detail_by_criteria
        }

        cur.execute("""
            INSERT INTO ket_qua_ahp(
                phien_id,
                trong_so_tieu_chi,
                chi_so_nhat_quan,
                diem_kenh,
                xep_hang,
                ghi_chu,
                ngay_tinh
            )
            VALUES (%s, %s::jsonb, %s, %s::jsonb, %s::jsonb, %s::jsonb, now())
            ON CONFLICT (phien_id)
            DO UPDATE SET
                trong_so_tieu_chi = EXCLUDED.trong_so_tieu_chi,
                chi_so_nhat_quan = EXCLUDED.chi_so_nhat_quan,
                diem_kenh = EXCLUDED.diem_kenh,
                xep_hang = EXCLUDED.xep_hang,
                ghi_chu = EXCLUDED.ghi_chu,
                ngay_tinh = now()
        """, (
            phien_id,
            json.dumps(trong_so_tieu_chi, ensure_ascii=False),
            float(cr),
            json.dumps(diem_kenh_json, ensure_ascii=False),
            json.dumps(ranking, ensure_ascii=False),
            json.dumps(ghi_chu, ensure_ascii=False)
        ))

        conn.commit()

        return render_template(
            "result.html",
            eval_session=eval_session,
            phien_id=phien_id,
            criteria_weights=criteria_detail,
            ranking=ranking,
            cr=float(cr),
            ci=float(ci),
            lambda_max=float(lambda_max),
            valid=bool(cr < 0.1),
            detail_by_criteria=detail_by_criteria,
            channels=channels
        )

    except Exception as e:
        conn.rollback()
        print("Lỗi tính AHP:", e)
        flash(f"Lỗi tính AHP: {str(e)}", "danger")
        return redirect(url_for("input_alternatives", phien_id=phien_id))

    finally:
        cur.close()
        conn.close()


@app.route("/result/<int:phien_id>")
def view_result(phien_id):
    conn = get_connection()
    cur = conn.cursor()

    try:
        cur.execute("""
            SELECT id, tieu_de, ngay_tao
            FROM phien_danh_gia
            WHERE id = %s
        """, (phien_id,))
        eval_session = cur.fetchone()

        if not eval_session:
            flash("Không tìm thấy phiên đánh giá.", "danger")
            return redirect(url_for("index"))

        cur.execute("""
            SELECT *
            FROM ket_qua_ahp
            WHERE phien_id = %s
        """, (phien_id,))
        result = cur.fetchone()

        if not result:
            flash("Phiên này chưa có kết quả. Hãy tính AHP trước.", "warning")
            return redirect(url_for("calculate_ahp", phien_id=phien_id))

        trong_so_tieu_chi = result["trong_so_tieu_chi"]
        xep_hang = result["xep_hang"]
        ghi_chu = result["ghi_chu"]

        criteria_weights = []
        for k, v in trong_so_tieu_chi.items():
            criteria_weights.append({
                "ten_tieu_chi": k,
                "trong_so": float(v)
            })

        return render_template(
            "result.html",
            eval_session=eval_session,
            phien_id=phien_id,
            criteria_weights=criteria_weights,
            ranking=xep_hang,
            cr=float(result["chi_so_nhat_quan"]) if result["chi_so_nhat_quan"] is not None else 0,
            ci=ghi_chu.get("CI", 0),
            lambda_max=ghi_chu.get("lambda_max", 0),
            valid=ghi_chu.get("hop_le", False),
            detail_by_criteria=ghi_chu.get("chi_tiet_phuong_an_theo_tieu_chi", [])
        )

    finally:
        cur.close()
        conn.close()


@app.route("/delete-session/<int:phien_id>", methods=["POST"])
def delete_session(phien_id):
    conn = get_connection()
    cur = conn.cursor()

    try:
        cur.execute("DELETE FROM phien_danh_gia WHERE id = %s", (phien_id,))
        conn.commit()
        flash("Đã xóa phiên đánh giá.", "success")
    except Exception as e:
        conn.rollback()
        flash(f"Lỗi xóa phiên: {str(e)}", "danger")
    finally:
        cur.close()
        conn.close()

    return redirect(url_for("index"))


if __name__ == "__main__":
    app.run(debug=True, port=8000)