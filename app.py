import streamlit as st
import re
import io
import zipfile
import requests
from pathlib import Path
from urllib.parse import urlparse

# ----------------------------
# Page config
# ----------------------------
st.set_page_config(page_title="Leonardo Image Extractor", layout="wide")
st.title("Leonardo Image Extractor")
st.caption("✅ 1024 priority · ⚠️ 2048 fallback · ❌ not found · Unit + Resort photos")

# ----------------------------
# Helpers
# ----------------------------

def read_uploaded_as_text(uploaded) -> str:
    return uploaded.read().decode("utf-8", errors="ignore")


def extract_property_name(text: str) -> str | None:
    m = re.search(r'\bPropertyName\s*=\s*"([^"]+)"', text, re.I)
    return m.group(1).strip() if m else None


def safe_name(name: str) -> str:
    return re.sub(r"[^A-Za-z0-9 _-]+", "", name).strip() or "UNKNOWN"


def parse_room_types(text: str):
    rooms = {}
    pattern = re.compile(
        r'<RoomType\b[^>]*\bCode\s*=\s*"([^"]+)"[^>]*\bDescription\s*=\s*"([^"]*)"[^>]*>(.*?)</RoomType>',
        re.S | re.I,
    )
    for code, desc, block in pattern.findall(text):
        media_ids = re.findall(r'<Media\b[^>]*\bId\s*=\s*"(\d+)"', block, re.I)
        rooms[code] = {"description": desc.strip(), "media_ids": media_ids}
    return rooms


def parse_media_items(text: str):
    media = {}
    items = re.findall(
        r'<MediaItem\b[^>]*\bId\s*=\s*"(\d+)"[^>]*>(.*?)</MediaItem>',
        text,
        re.S | re.I,
    )
    for mid, block in items:
        enc = {}
        for tag in re.findall(r'<Encoding\b[^>]*/?>', block, re.I):
            w = re.search(r'\bWidth\s*=\s*"(\d+)"', tag, re.I)
            u = re.search(r'\bUrl\s*=\s*"([^"]+)"', tag, re.I)
            if w and u:
                enc[int(w.group(1))] = u.group(1)
        media[mid] = enc
    return media


def pick_url(enc):
    if not enc:
        return None, "not_found", None
    if 1024 in enc:
        return enc[1024], "ok_1024", 1024
    if 2048 in enc:
        return enc[2048], "fallback_2048", 2048
    return None, "not_found", None


def badge(status):
    return {
        "ok_1024": "✅ 1024",
        "fallback_2048": "⚠️ 2048 fallback",
        "not_found": "❌ Not found",
    }[status]


@st.cache_data(show_spinner=False)
def download_image(url: str) -> bytes | None:
    try:
        r = requests.get(url, timeout=30)
        if r.status_code == 200:
            return r.content
    except Exception:
        return None
    return None


def build_zip(root_folder: str, folder_map: dict[str, list[dict]]) -> io.BytesIO:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for folder, rows in folder_map.items():
            for r in rows:
                if not r["url"]:
                    continue
                img = download_image(r["url"])
                if not img:
                    continue
                suffix = "1024" if r["status"] == "ok_1024" else "2048_FALLBACK"
                ext = Path(urlparse(r["url"]).path).suffix or ".jpg"
                fname = f"{root_folder}/{folder}/{r['media_id']}_{suffix}{ext}"
                z.writestr(fname, img)
    buf.seek(0)
    return buf

# ----------------------------
# Upload
# ----------------------------
uploaded = st.file_uploader("Upload Leonardo XML / TXT / RTF", type=["xml", "txt", "rtf"])
if not uploaded:
    st.stop()

text = read_uploaded_as_text(uploaded)

property_name = extract_property_name(text)
property_folder = safe_name(property_name or "LEONARDO_PROPERTY")

rooms = parse_room_types(text)
media_items = parse_media_items(text)

# ----------------------------
# Build unit rows
# ----------------------------
unit_media_ids = set()
unit_rows = {}

for code, room in rooms.items():
    rows = []
    for mid in room["media_ids"]:
        unit_media_ids.add(mid)
        url, status, width = pick_url(media_items.get(mid, {}))
        rows.append({
            "media_id": mid,
            "status": status,
            "width": width,
            "url": url,
        })
    unit_rows[code] = rows

# ----------------------------
# Resort rows
# ----------------------------
resort_rows = []
for mid, enc in media_items.items():
    if mid in unit_media_ids:
        continue
    url, status, width = pick_url(enc)
    if url:
        resort_rows.append({
            "media_id": mid,
            "status": status,
            "width": width,
            "url": url,
        })

# ----------------------------
# Full ZIP (TOP)
# ----------------------------
zip_map = {}

for code, room in rooms.items():
    folder = safe_name(f"{room['description']} - {code}")
    zip_map[folder] = unit_rows[code]

if resort_rows:
    zip_map["RESORT"] = resort_rows

st.download_button(
    "⬇️ Download ALL Photos (Units + Resort)",
    data=build_zip(property_folder, zip_map),
    file_name=f"{property_folder}.zip",
    mime="application/zip",
)

st.divider()
st.header("Unit-Level Photos")

# ----------------------------
# Unit UI
# ----------------------------
for code, room in rooms.items():
    desc = room["description"]
    rows = unit_rows[code]

    title = f"{desc} - Room Type Code: {code}"

    with st.expander(title):
        table = [{
            "Media ID": r["media_id"],
            "Status": badge(r["status"]),
            "Width": r["width"] or "",
            "URL": r["url"] or "",
        } for r in rows]

        st.dataframe(table, use_container_width=True, hide_index=True)

        unit_folder = safe_name(f"{desc} - {code}")
        unit_zip = build_zip(property_folder, {unit_folder: rows})

        st.download_button(
            "Download ZIP for this unit",
            data=unit_zip,
            file_name=f"{unit_folder}.zip",
            mime="application/zip",
        )

# ----------------------------
# Resort UI
# ----------------------------
st.divider()
st.header("Resort Level Photos")

if resort_rows:
    resort_table = [{
        "Media ID": r["media_id"],
        "Status": badge(r["status"]),
        "Width": r["width"] or "",
        "URL": r["url"] or "",
    } for r in resort_rows]

    st.dataframe(resort_table, use_container_width=True, hide_index=True)

    resort_zip = build_zip(property_folder, {"RESORT": resort_rows})
    st.download_button(
        "Download Resort ZIP",
        data=resort_zip,
        file_name=f"{property_folder}_RESORT.zip",
        mime="application/zip",
    )
else:
    st.info("No resort-level photos found.")
