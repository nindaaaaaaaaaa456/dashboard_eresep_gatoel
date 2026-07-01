import io
import re
import datetime as dt

import streamlit as st
import pandas as pd
import plotly.express as px

# =========================================================================
# KONFIGURASI HALAMAN
# =========================================================================
st.set_page_config(page_title="Dashboard e-Resep RS Gatoel", layout="wide")
st.title("Dashboard Analisis Multi-Tahap Pelayanan & Antrean")
st.subheader("Evaluasi Sistem e-Resep Unit Farmasi RS Gatoel")
st.markdown("---")

# Template terbaru (per Juli 2026) punya 16 kolom data: metadata (No, Poli,
# Tanggal, Jumlah Antrian) + 6 tahap layanan, masing-masing punya kolom
# "Waktu" (total) dan "Rata-rata".
NAMA_KOLOM = [
    "No", "Poli", "Tanggal", "Jumlah_Antrian",
    "Waktu_Tunggu_Admisi_Total", "Rata_Tunggu_Admisi",
    "Waktu_Layan_Admisi_Total", "Rata_Layan_Admisi",
    "Waktu_Tunggu_Poli_Total", "Rata_Tunggu_Poli",
    "Waktu_Layan_Poli_Total", "Rata_Layan_Poli",
    "Waktu_Tunggu_Farmasi_Total", "Rata_Tunggu_Farmasi",
    "Waktu_Layan_Farmasi_Total", "Rata_Layan_Farmasi",
]
JUMLAH_KOLOM_TEMPLATE = len(NAMA_KOLOM)  # 16

# Pasangan (kolom mentah -> kolom menit) untuk tiap tahap pelayanan
TAHAP_LAYANAN = [
    ("Rata_Tunggu_Admisi", "Mnt_Tunggu_Admisi", "Tunggu Admisi"),
    ("Rata_Layan_Admisi", "Mnt_Layan_Admisi", "Layan Admisi"),
    ("Rata_Tunggu_Poli", "Mnt_Tunggu_Poli", "Tunggu Poli"),
    ("Rata_Layan_Poli", "Mnt_Layan_Poli", "Layan Poli"),
    ("Rata_Tunggu_Farmasi", "Mnt_Tunggu_Farmasi", "Tunggu Farmasi"),
    ("Rata_Layan_Farmasi", "Mnt_Layan_Farmasi", "Layan Farmasi"),
]


# =========================================================================
# FUNGSI BANTU
# =========================================================================
def konversi_ke_menit(val):
    """Ubah nilai durasi (datetime.time, datetime.timedelta, string
    'HH:MM:SS', atau string 'X days, HH:MM:SS') menjadi angka menit.
    Mengembalikan 0.0 jika kosong atau tidak bisa dibaca, supaya tidak
    pernah melempar error ke halaman."""
    if pd.isna(val):
        return 0.0
    try:
        td = pd.to_timedelta(str(val))
        if pd.isna(td):
            return 0.0
        return round(td.total_seconds() / 60, 2)
    except Exception:
        return 0.0


def bersihkan_nama_poli(x):
    """Format asli: '[BEDAH ONKOLOGI] BEDAH ONKOLOGI' -> 'BEDAH ONKOLOGI'."""
    if pd.isna(x):
        return x
    m = re.match(r"^\[.*?\]\s*(.*)$", str(x).strip())
    return m.group(1) if m else str(x).strip()


def cari_baris_awal_data(df_raw, batas_scan=150):
    """Cari baris pertama di mana kolom pertama ('No') berisi angka 1
    (awal data asli). Batas scan dinaikkan ke 150 baris karena template
    terbaru punya banyak baris judul/ringkasan (nama RS, alamat, info
    Tahun/Bulan, ringkasan Task id 1-6) sebelum tabel data dimulai."""
    batas = min(batas_scan, len(df_raw))
    for i in range(batas):
        nilai = df_raw.iat[i, 0]
        try:
            if pd.notna(nilai) and float(nilai) == 1.0:
                return i
        except (ValueError, TypeError):
            continue
    return None


@st.cache_data(show_spinner=False)
def baca_dan_bersihkan(file_bytes: bytes, nama_file: str) -> pd.DataFrame:
    """Membaca satu file Excel/CSV mentah (jumlah baris judul di atas tabel
    bisa bervariasi) dan mengembalikan DataFrame bersih siap pakai."""
    buf = io.BytesIO(file_bytes)

    if nama_file.lower().endswith(".csv"):
        df_raw = pd.read_csv(buf, header=None)
    else:
        df_raw = pd.read_excel(buf, header=None)

    if df_raw.shape[1] < JUMLAH_KOLOM_TEMPLATE:
        raise ValueError(
            f"File '{nama_file}' hanya punya {df_raw.shape[1]} kolom, "
            f"diharapkan minimal {JUMLAH_KOLOM_TEMPLATE} kolom sesuai template."
        )

    # Cari baris awal data secara otomatis (tahan variasi jumlah baris judul)
    baris_awal = cari_baris_awal_data(df_raw)
    if baris_awal is None:
        raise ValueError(
            f"Tidak menemukan baris awal data (kolom 'No' dimulai dari 1) "
            f"di file '{nama_file}'. Cek apakah struktur filenya sesuai template."
        )

    # Data riil dimulai dari baris yang ditemukan
    df = df_raw.iloc[baris_awal:, :JUMLAH_KOLOM_TEMPLATE].copy()
    df.columns = NAMA_KOLOM

    # Buang baris kosong / baris footer ("Dicetak pada ...")
    df = df.dropna(subset=["Poli", "Tanggal"]).copy()
    if df.empty:
        raise ValueError(f"Tidak ada baris data valid yang ditemukan di '{nama_file}'.")

    df["Poli"] = df["Poli"].apply(bersihkan_nama_poli)
    df["Tanggal"] = pd.to_datetime(df["Tanggal"], errors="coerce")
    df = df.dropna(subset=["Tanggal"])

    df["Jumlah_Antrian"] = pd.to_numeric(df["Jumlah_Antrian"], errors="coerce").fillna(0).astype(int)

    for kol_asal, kol_baru, _label in TAHAP_LAYANAN:
        df[kol_baru] = df[kol_asal].apply(konversi_ke_menit)

    kolom_menit_semua = [kol_baru for _asal, kol_baru, _label in TAHAP_LAYANAN]
    df["Mnt_Total_Per_Pasien"] = df[kolom_menit_semua].sum(axis=1)

    df["Sumber_File"] = nama_file
    df["Bulan"] = df["Tanggal"].dt.to_period("M").astype(str)

    return df


# =========================================================================
# 1. UPLOAD FILE (mendukung beberapa file/bulan sekaligus)
# =========================================================================
st.markdown("### 1. Unggah Data")
uploaded_files = st.file_uploader(
    "Unggah satu atau beberapa file Excel/CSV data harian (format sama seperti template RS Gatoel). "
    "Bisa unggah beberapa bulan sekaligus untuk melihat tren jangka panjang.",
    type=["xlsx", "xls", "csv"],
    accept_multiple_files=True,
)

if not uploaded_files:
    st.info("Silakan unggah minimal satu file untuk menampilkan dashboard.")
    st.stop()

daftar_df = []
for f in uploaded_files:
    try:
        df_bersih = baca_dan_bersihkan(f.getvalue(), f.name)
        daftar_df.append(df_bersih)
        st.success(f"'{f.name}' berhasil dibaca ({len(df_bersih)} baris data).")
    except Exception as e:
        st.warning(f"⚠️ File '{f.name}' dilewati karena gagal diproses: {e}")

if not daftar_df:
    st.error("Tidak ada file yang berhasil diproses. Periksa kembali format filenya.")
    st.stop()

df = pd.concat(daftar_df, ignore_index=True)
st.markdown("---")

# =========================================================================
# 2. FILTER
# =========================================================================
st.markdown("### 2. Filter Data")
kolom_f1, kolom_f2 = st.columns([1, 2])

with kolom_f1:
    tgl_min, tgl_max = df["Tanggal"].min().date(), df["Tanggal"].max().date()
    rentang_tanggal = st.date_input(
        "Rentang tanggal", value=(tgl_min, tgl_max), min_value=tgl_min, max_value=tgl_max
    )

with kolom_f2:
    daftar_poli = sorted(df["Poli"].dropna().unique().tolist())
    poli_dipilih = st.multiselect("Poliklinik", options=daftar_poli, default=daftar_poli)

if isinstance(rentang_tanggal, tuple) and len(rentang_tanggal) == 2:
    mulai, akhir = rentang_tanggal
else:
    mulai, akhir = tgl_min, tgl_max

df_filter = df[
    (df["Tanggal"].dt.date >= mulai)
    & (df["Tanggal"].dt.date <= akhir)
    & (df["Poli"].isin(poli_dipilih))
].copy()

if df_filter.empty:
    st.warning("Tidak ada data pada rentang/filter yang dipilih.")
    st.stop()

st.markdown("---")

# =========================================================================
# 3. KOTAK INFORMASI UTAMA (KPI)
# =========================================================================
st.markdown("### 3. Ringkasan")
total_pasien = int(df_filter["Jumlah_Antrian"].sum())
avg_total = round(df_filter["Mnt_Total_Per_Pasien"].mean(), 1)

k1, k2 = st.columns(2)
k1.metric("Total Antrean Pasien", f"{total_pasien:,} Orang")
k2.metric("Rata-rata Total Waktu per Pasien (6 Tahap)", f"{avg_total} Menit")

st.markdown("#### Rata-rata Durasi per Tahap")
kolom_kpi = st.columns(6)
for kolom, (_asal, kol_menit, label) in zip(kolom_kpi, TAHAP_LAYANAN):
    nilai = round(df_filter[kol_menit].mean(), 1)
    delta = "Tahap Krusial" if kol_menit == "Mnt_Tunggu_Farmasi" else None
    kolom.metric(label, f"{nilai} Menit", delta=delta, delta_color="inverse")

st.markdown("---")

# =========================================================================
# 4. GRAFIK TREN ALUR PELAYANAN
# =========================================================================
st.markdown("### 4. Tren Waktu Pelayanan")
st.caption("Rata-rata durasi tiap tahap, diagregasi per tanggal (gabungan seluruh poli terpilih).")

kolom_menit_semua = [kol_baru for _asal, kol_baru, _label in TAHAP_LAYANAN]
label_map = {kol_baru: label for _asal, kol_baru, label in TAHAP_LAYANAN}

tren_harian = (
    df_filter.groupby("Tanggal")[kolom_menit_semua]
    .mean()
    .reset_index()
    .rename(columns=label_map)
)

fig_line = px.line(
    tren_harian,
    x="Tanggal",
    y=list(label_map.values()),
    markers=True,
    title="Rata-rata Durasi per Tahap Pelayanan dari Waktu ke Waktu",
    labels={"value": "Durasi (Menit)", "variable": "Tahapan Pelayanan"},
)
st.plotly_chart(fig_line, use_container_width=True)

st.markdown("---")

# =========================================================================
# 5. DISTRIBUSI BEBAN KERJA & WAKTU TUNGGU PER POLI
# =========================================================================
st.markdown("### 5. Perbandingan Antar Poliklinik")
kol5a, kol5b = st.columns(2)

with kol5a:
    beban_poli = df_filter.groupby("Poli", as_index=False)["Jumlah_Antrian"].sum()
    fig_bar_beban = px.bar(
        beban_poli.sort_values("Jumlah_Antrian", ascending=False),
        x="Poli", y="Jumlah_Antrian", color="Poli",
        title="Total Volume Pasien per Poliklinik",
    )
    fig_bar_beban.update_layout(showlegend=False)
    st.plotly_chart(fig_bar_beban, use_container_width=True)

with kol5b:
    tunggu_poli = df_filter.groupby("Poli", as_index=False)["Mnt_Tunggu_Farmasi"].mean()
    fig_bar_tunggu = px.bar(
        tunggu_poli.sort_values("Mnt_Tunggu_Farmasi", ascending=False),
        x="Poli", y="Mnt_Tunggu_Farmasi", color="Poli",
        title="Rata-rata Waktu Tunggu Farmasi per Poliklinik (Menit)",
    )
    fig_bar_tunggu.update_layout(showlegend=False)
    st.plotly_chart(fig_bar_tunggu, use_container_width=True)

st.markdown("---")

# Jika data mencakup lebih dari satu bulan, tampilkan tren bulanan
if df_filter["Bulan"].nunique() > 1:
    st.markdown("### 6. Tren Antar Bulan")
    tren_bulanan = (
        df_filter.groupby("Bulan")[kolom_menit_semua]
        .mean()
        .reset_index()
        .rename(columns=label_map)
    )
    fig_bulan = px.bar(
        tren_bulanan, x="Bulan",
        y=list(label_map.values()),
        barmode="group", title="Rata-rata Durasi per Tahap, Dibandingkan Antar Bulan",
        labels={"value": "Durasi (Menit)", "variable": "Tahapan Pelayanan"},
    )
    st.plotly_chart(fig_bulan, use_container_width=True)
    st.markdown("---")

# =========================================================================
# 7. TABEL DATA
# =========================================================================
st.markdown("### 7. Tabel Data Transaksional")
kolom_tampil = (
    ["Sumber_File", "Bulan", "Poli", "Tanggal", "Jumlah_Antrian"]
    + kolom_menit_semua
    + ["Mnt_Total_Per_Pasien"]
)
st.dataframe(df_filter[kolom_tampil], use_container_width=True)

csv_download = df_filter[kolom_tampil].to_csv(index=False).encode("utf-8")
st.download_button(
    "Unduh Data Hasil Bersih (CSV)",
    data=csv_download,
    file_name="data_bersih_eresep.csv",
    mime="text/csv",
)
