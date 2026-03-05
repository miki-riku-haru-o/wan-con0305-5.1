import json
from datetime import date, datetime
from pathlib import Path
from uuid import uuid4

import pandas as pd
import streamlit as st

st.set_page_config(page_title="ワンコンシェルジュ", page_icon="🐶", layout="centered")

BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR / "data"
UPLOAD_DIR = BASE_DIR / "uploads"
CSV_PATH = DATA_DIR / "dog_health_logs.csv"
JSON_PATH = DATA_DIR / "dog_health_logs.json"

DATA_DIR.mkdir(exist_ok=True)
UPLOAD_DIR.mkdir(exist_ok=True)


st.markdown(
    """
<style>
.stApp {
  background: linear-gradient(180deg, #fffaf4 0%, #f6fbff 100%);
}
.main-title {
  font-size: 1.8rem;
  font-weight: 800;
  color: #3b2f25;
  margin-bottom: 0.15rem;
}
.sub-title {
  color: #6f5a49;
  margin-bottom: 1rem;
}
.block-container {
  padding-top: 1rem;
  padding-bottom: 2rem;
  max-width: 760px;
}
.log-card {
  background: #ffffff;
  border: 1px solid #eedfcf;
  border-radius: 14px;
  padding: 0.8rem 0.95rem;
  margin-bottom: 0.7rem;
}
.meta {
  color: #7c6858;
  font-size: 0.9rem;
  margin-bottom: 0.3rem;
}
@media (max-width: 640px) {
  .main-title { font-size: 1.45rem; }
  .block-container { padding-left: 0.8rem; padding-right: 0.8rem; }
}
</style>
""",
    unsafe_allow_html=True,
)


def load_logs(storage: str) -> pd.DataFrame:
    if storage == "CSV":
        if CSV_PATH.exists():
            df = pd.read_csv(CSV_PATH)
        else:
            df = pd.DataFrame()
    else:
        if JSON_PATH.exists():
            with JSON_PATH.open("r", encoding="utf-8") as f:
                rows = json.load(f)
            df = pd.DataFrame(rows)
        else:
            df = pd.DataFrame()

    if df.empty:
        df = pd.DataFrame(columns=["created_at", "date", "walk_minutes", "meal_amount", "memo", "photo_path"])

    return df


def save_logs(df: pd.DataFrame, storage: str) -> None:
    if storage == "CSV":
        df.to_csv(CSV_PATH, index=False, encoding="utf-8-sig")
    else:
        rows = df.to_dict(orient="records")
        with JSON_PATH.open("w", encoding="utf-8") as f:
            json.dump(rows, f, ensure_ascii=False, indent=2)


def save_photo(uploaded_file) -> str:
    ext = Path(uploaded_file.name).suffix.lower() or ".jpg"
    filename = f"{datetime.now().strftime('%Y%m%d_%H%M%S')}_{uuid4().hex[:8]}{ext}"
    path = UPLOAD_DIR / filename
    path.write_bytes(uploaded_file.getbuffer())
    return str(path.relative_to(BASE_DIR)).replace('\\', '/')


def to_display_date(v: str) -> str:
    try:
        return datetime.strptime(v, "%Y-%m-%d").strftime("%Y/%m/%d")
    except Exception:
        return v


st.markdown('<div class="main-title">🐶 ワンコンシェルジュ</div>', unsafe_allow_html=True)
st.markdown('<div class="sub-title">愛犬の健康ログを家族で簡単に記録・共有</div>', unsafe_allow_html=True)

storage = st.segmented_control("保存形式", ["CSV", "JSON"], default="CSV", help="保存先ファイル形式を選択")

df_logs = load_logs(storage)

with st.form("health_log_form", clear_on_submit=True):
    log_date = st.date_input("日付", value=date.today())
    walk_minutes = st.number_input("散歩時間（分）", min_value=0, max_value=300, value=30, step=5)
    meal_amount = st.number_input("食事量（g）", min_value=0, max_value=2000, value=100, step=10)
    memo = st.text_area("体調メモ", placeholder="例：食欲あり。便の状態は良好。夕方は少し眠そう。", height=90)
    photo = st.file_uploader("写真アップロード", type=["jpg", "jpeg", "png", "webp"])
    submitted = st.form_submit_button("保存する", use_container_width=True)

if submitted:
    photo_path = ""
    if photo is not None:
        photo_path = save_photo(photo)

    new_row = {
        "created_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "date": log_date.strftime("%Y-%m-%d"),
        "walk_minutes": int(walk_minutes),
        "meal_amount": int(meal_amount),
        "memo": memo.strip(),
        "photo_path": photo_path,
    }

    df_logs = pd.concat([df_logs, pd.DataFrame([new_row])], ignore_index=True)
    save_logs(df_logs, storage)
    st.success(f"保存しました（{storage}）")

st.markdown("### 記録一覧（新しい順）")
if df_logs.empty:
    st.info("まだ記録がありません。上のフォームから入力してください。")
else:
    view = df_logs.copy()
    view["date_dt"] = pd.to_datetime(view["date"], errors="coerce")
    view = view.sort_values(["date_dt", "created_at"], ascending=False).drop(columns=["date_dt"])

    for _, r in view.iterrows():
        st.markdown(
            f"""
            <div class="log-card">
              <div class="meta">{to_display_date(str(r['date']))} / 登録: {r['created_at']}</div>
              <div>散歩時間: <b>{int(r['walk_minutes'])}分</b> / 食事量: <b>{int(r['meal_amount'])}g</b></div>
              <div style="margin-top:0.35rem;">メモ: {r['memo'] if str(r['memo']).strip() else '（なし）'}</div>
            </div>
            """,
            unsafe_allow_html=True,
        )
        if str(r["photo_path"]).strip():
            img_path = BASE_DIR / str(r["photo_path"])
            if img_path.exists():
                st.image(str(img_path), use_container_width=True)

    st.markdown("### データエクスポート")
    csv_bytes = view.drop(columns=[]).to_csv(index=False, encoding="utf-8-sig").encode("utf-8-sig")
    st.download_button("CSVダウンロード", data=csv_bytes, file_name="dog_health_logs_export.csv", mime="text/csv")

    json_bytes = view.to_json(orient="records", force_ascii=False, indent=2).encode("utf-8")
    st.download_button("JSONダウンロード", data=json_bytes, file_name="dog_health_logs_export.json", mime="application/json")
