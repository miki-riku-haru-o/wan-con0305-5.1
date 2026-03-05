import base64
import json
import os
import shutil
from datetime import date, datetime
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen
from uuid import uuid4

import pandas as pd
import streamlit as st

st.set_page_config(page_title="Wan Concierge", page_icon="dog", layout="centered")

BASE_DIR = Path(__file__).resolve().parent
APP_DATA_ROOT = (
    Path(os.getenv("WANCON_DATA_DIR")).expanduser()
    if os.getenv("WANCON_DATA_DIR")
    else (Path.home() / "OneDrive" / "Documents" / "wancon-3-5-data")
)
DATA_DIR = APP_DATA_ROOT / "data"
UPLOAD_DIR = APP_DATA_ROOT / "uploads"
LEGACY_DATA_DIR = BASE_DIR / "data"
LEGACY_UPLOAD_DIR = BASE_DIR / "uploads"
CSV_PATH = DATA_DIR / "dog_health_logs.csv"
JSON_PATH = DATA_DIR / "dog_health_logs.json"
DEFAULT_COLUMNS = [
    "created_at",
    "date",
    "member",
    "walk_minutes",
    "meal_amount",
    "memo",
    "photo_path",
]


def get_setting(name: str, default: str = "") -> str:
    if name in st.secrets:
        return str(st.secrets[name])
    return os.getenv(name, default)


GITHUB_TOKEN = get_setting("GITHUB_TOKEN", "")
GITHUB_REPO = get_setting("GITHUB_REPO", "")
GITHUB_BRANCH = get_setting("GITHUB_BRANCH", "main")
GITHUB_DATA_DIR = get_setting("GITHUB_DATA_DIR", "shared_data")
FAMILY_MEMBERS_RAW = get_setting("FAMILY_MEMBERS", "Dad,Mom,Grandma,Grandpa")
FAMILY_MEMBERS = [m.strip() for m in FAMILY_MEMBERS_RAW.split(",") if m.strip()]
GITHUB_READY = bool(GITHUB_TOKEN and GITHUB_REPO)


def copy_missing_files(src: Path, dst: Path) -> None:
    if not src.exists():
        return
    for path in src.rglob("*"):
        if not path.is_file():
            continue
        rel = path.relative_to(src)
        target = dst / rel
        if target.exists():
            continue
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(path, target)


def init_storage() -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
    copy_missing_files(LEGACY_DATA_DIR, DATA_DIR)
    copy_missing_files(LEGACY_UPLOAD_DIR, UPLOAD_DIR)


def ensure_columns(df: pd.DataFrame) -> pd.DataFrame:
    for col in DEFAULT_COLUMNS:
        if col not in df.columns:
            df[col] = ""
    return df[DEFAULT_COLUMNS]


def github_api(method: str, path: str, payload: dict | None = None) -> dict:
    url = f"https://api.github.com/repos/{GITHUB_REPO}/contents/{path}"
    if method == "GET":
        sep = "&" if "?" in url else "?"
        url = f"{url}{sep}ref={GITHUB_BRANCH}"

    req = Request(url, method=method)
    req.add_header("Accept", "application/vnd.github+json")
    req.add_header("Authorization", f"Bearer {GITHUB_TOKEN}")
    req.add_header("X-GitHub-Api-Version", "2022-11-28")

    data = None
    if payload is not None:
        req.add_header("Content-Type", "application/json")
        data = json.dumps(payload).encode("utf-8")

    try:
        with urlopen(req, data=data, timeout=20) as resp:
            body = resp.read().decode("utf-8")
            if not body:
                return {}
            return json.loads(body)
    except HTTPError as exc:
        if exc.code == 404:
            return {}
        detail = exc.read().decode("utf-8", errors="ignore")
        raise RuntimeError(f"GitHub API error {exc.code}: {detail}") from exc


def github_get_bytes(path: str) -> bytes | None:
    meta = github_api("GET", path)
    if not meta:
        return None
    content = meta.get("content", "")
    if not content:
        return None
    return base64.b64decode(content)


def github_get_sha(path: str) -> str:
    meta = github_api("GET", path)
    return str(meta.get("sha", "")) if meta else ""


def github_put_bytes(path: str, content: bytes, message: str) -> None:
    payload = {
        "message": message,
        "content": base64.b64encode(content).decode("ascii"),
        "branch": GITHUB_BRANCH,
    }
    sha = github_get_sha(path)
    if sha:
        payload["sha"] = sha
    github_api("PUT", path, payload)


def load_logs(storage: str) -> pd.DataFrame:
    if storage == "Local CSV":
        df = pd.read_csv(CSV_PATH) if CSV_PATH.exists() else pd.DataFrame()
    elif storage == "Local JSON":
        if JSON_PATH.exists():
            with JSON_PATH.open("r", encoding="utf-8") as f:
                rows = json.load(f)
            df = pd.DataFrame(rows)
        else:
            df = pd.DataFrame()
    else:
        raw = github_get_bytes(f"{GITHUB_DATA_DIR}/dog_health_logs.json")
        if raw:
            rows = json.loads(raw.decode("utf-8"))
            df = pd.DataFrame(rows)
        else:
            df = pd.DataFrame()
    if df.empty:
        df = pd.DataFrame(columns=DEFAULT_COLUMNS)
    return ensure_columns(df)


def save_logs(df: pd.DataFrame, storage: str) -> None:
    df = ensure_columns(df)
    if storage == "Local CSV":
        df.to_csv(CSV_PATH, index=False, encoding="utf-8-sig")
        return
    if storage == "Local JSON":
        with JSON_PATH.open("w", encoding="utf-8") as f:
            json.dump(df.to_dict(orient="records"), f, ensure_ascii=False, indent=2)
        return

    payload = json.dumps(df.to_dict(orient="records"), ensure_ascii=False, indent=2).encode("utf-8")
    github_put_bytes(
        path=f"{GITHUB_DATA_DIR}/dog_health_logs.json",
        content=payload,
        message="Update shared dog health logs",
    )


def save_photo(uploaded_file, storage: str) -> str:
    ext = Path(uploaded_file.name).suffix.lower() or ".jpg"
    filename = f"{datetime.now().strftime('%Y%m%d_%H%M%S')}_{uuid4().hex[:8]}{ext}"

    if storage == "GitHub Shared":
        github_put_bytes(
            path=f"{GITHUB_DATA_DIR}/uploads/{filename}",
            content=uploaded_file.getvalue(),
            message=f"Add photo {filename}",
        )
        return f"github:{filename}"

    path = UPLOAD_DIR / filename
    path.write_bytes(uploaded_file.getbuffer())
    return filename


def resolve_photo(photo_path: str):
    raw = str(photo_path).strip()
    if not raw:
        return None

    if raw.startswith("github:"):
        filename = raw.split(":", 1)[1]
        return github_get_bytes(f"{GITHUB_DATA_DIR}/uploads/{filename}")

    by_name = UPLOAD_DIR / Path(raw).name
    if by_name.exists():
        return str(by_name)

    legacy = BASE_DIR / raw
    if legacy.exists():
        return str(legacy)

    direct = Path(raw)
    if direct.exists():
        return str(direct)

    return None


def to_display_date(v: str) -> str:
    try:
        return datetime.strptime(v, "%Y-%m-%d").strftime("%Y/%m/%d")
    except Exception:
        return v


init_storage()

st.markdown("## Wan Concierge")
st.caption(f"Long-term local storage: {APP_DATA_ROOT}")
if GITHUB_READY:
    st.caption(f"GitHub sharing: {GITHUB_REPO} ({GITHUB_BRANCH})")
else:
    st.info("GitHub sharing is not configured yet. Set GITHUB_TOKEN and GITHUB_REPO in Streamlit secrets.")

storage_options = ["Local CSV", "Local JSON"] + (["GitHub Shared"] if GITHUB_READY else [])
storage = st.segmented_control(
    "Storage mode",
    storage_options,
    default=("GitHub Shared" if GITHUB_READY else "Local CSV"),
    help="Use GitHub Shared for family-wide shared logs.",
)

try:
    df_logs = load_logs(storage)
except Exception as exc:
    st.error(f"Failed to load data: {exc}")
    st.stop()

available_members = sorted(set(FAMILY_MEMBERS + [m for m in df_logs["member"].astype(str) if m.strip()]))
if not available_members:
    available_members = ["Family"]

with st.form("health_log_form", clear_on_submit=True):
    member_choice = st.selectbox("Recorder", options=available_members + ["Other"])
    custom_member = st.text_input("Recorder name (if Other)") if member_choice == "Other" else ""
    member = custom_member.strip() if member_choice == "Other" else member_choice
    log_date = st.date_input("Date", value=date.today())
    walk_minutes = st.number_input("Walk minutes", min_value=0, max_value=300, value=30, step=5)
    meal_amount = st.number_input("Meal amount (g)", min_value=0, max_value=2000, value=100, step=10)
    memo = st.text_area("Memo", placeholder="How was your dog today?", height=90)
    photo = st.file_uploader("Photo", type=["jpg", "jpeg", "png", "webp"])
    submitted = st.form_submit_button("Save", use_container_width=True)

if submitted:
    if not member:
        st.error("Please set recorder name.")
        st.stop()

    try:
        photo_path = save_photo(photo, storage) if photo is not None else ""
        new_row = {
            "created_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "date": log_date.strftime("%Y-%m-%d"),
            "member": member,
            "walk_minutes": int(walk_minutes),
            "meal_amount": int(meal_amount),
            "memo": memo.strip(),
            "photo_path": photo_path,
        }
        df_logs = pd.concat([df_logs, pd.DataFrame([new_row])], ignore_index=True)
        save_logs(df_logs, storage)
        st.success(f"Saved to {storage}")
    except Exception as exc:
        st.error(f"Failed to save: {exc}")

st.markdown("### Logs")
if df_logs.empty:
    st.info("No logs yet.")
else:
    all_members = sorted([m for m in df_logs["member"].astype(str).unique() if m.strip()])
    selected_members = st.multiselect("Filter by recorder", options=all_members, default=all_members)
    view = df_logs[df_logs["member"].astype(str).isin(selected_members)] if selected_members else df_logs.iloc[0:0]
    view = view.copy()
    view["date_dt"] = pd.to_datetime(view["date"], errors="coerce")
    view = view.sort_values(["date_dt", "created_at"], ascending=False).drop(columns=["date_dt"])

    for _, r in view.iterrows():
        st.markdown(
            (
                f"- {to_display_date(str(r['date']))} ({r['created_at']}) | "
                f"by: {r['member']} | walk: {int(r['walk_minutes'])} min | meal: {int(r['meal_amount'])} g | "
                f"memo: {r['memo'] if str(r['memo']).strip() else '(none)'}"
            )
        )
        if str(r["photo_path"]).strip():
            img = resolve_photo(str(r["photo_path"]))
            if img is not None:
                st.image(img, use_container_width=True)

    st.markdown("### Export")
    csv_bytes = view.to_csv(index=False, encoding="utf-8-sig").encode("utf-8-sig")
    st.download_button(
        "Download CSV",
        data=csv_bytes,
        file_name="dog_health_logs_export.csv",
        mime="text/csv",
    )
    json_bytes = view.to_json(orient="records", force_ascii=False, indent=2).encode("utf-8")
    st.download_button(
        "Download JSON",
        data=json_bytes,
        file_name="dog_health_logs_export.json",
        mime="application/json",
    )
