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

NAMA_KOLOM = [
    "No", "Poli", "Tanggal", "Jumlah_Antrian",
    "Waktu_Layanan_Poli_Total", "Rata_Layanan_Poli",
    "Waktu_Tunggu_Farmasi_Total", "Rata_Tunggu_Farmasi",
    "Waktu_Layanan_Farmasi_Total", "Rata_Layanan_Farmasi",
]


# =========================================================================
# FUNGSI BANTU
# =========================================================================
def konversi_ke_menit(val):
    """Ubah nilai durasi (datetime.time, string 'HH:MM:SS', atau string
    'X days, HH:MM:SS') menjadi angka menit. Mengembalikan 0.0 jika kosong
    atau tidak bisa dibaca, supaya tidak pernah melempar error ke halaman."""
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


@st.cache_data(show_spinner=False)
def baca_dan_bersihkan(file_bytes: bytes, nama_file: str) -> pd.DataFrame:
    """Membaca satu file Excel/CSV mentah (3 baris header seperti template
    RS Gatoel) dan mengembalikan DataFrame bersih siap pakai."""
    buf = io.BytesIO(file_bytes)

    if nama_file.lower().endswith(".csv"):
        df_raw = pd.read_csv(buf, header=None)
    else:
        df_raw = pd.read_excel(buf, header=None)

    if df_raw.shape[1] < 10:
        raise ValueError(
            f"File '{nama_file}' hanya punya {df_raw.shape[1]} kolom, "
            f"diharapkan minimal 10 kolom sesuai template."
        )

    # Data riil dimulai baris ke-4 (indeks ke-3), 3 baris di atasnya adalah header
    df = df_raw.iloc[3:, :10].copy()
    df.columns = NAMA_KOLOM

    # Buang baris kosong / baris footer ("Dicetak pada ...")
    df = df.dropna(subset=["Poli", "Tanggal"]).copy()
    if df.empty:
        raise ValueError(f"Tidak ada baris data valid yang ditemukan di '{nama_file}'.")

    df["Poli"] = df["Poli"].apply(bersihkan_nama_poli)
    df["Tanggal"] = pd.to_datetime(df["Tanggal"], errors="coerce")
    df = df.dropna(subset=["Tanggal"])

    df["Jumlah_Antrian"] = pd.to_numeric(df["Jumlah_Antrian"], errors="coerce").fillna(0).astype(int)

    for kol_asal, kol_baru in [
        ("Rata_Layanan_Poli", "Mnt_Layanan_Poli"),
        ("Rata_Tunggu_Farmasi", "Mnt_Tunggu_Farmasi"),
        ("Rata_Layanan_Farmasi", "Mnt_Layanan_Farmasi"),
    ]:
        df[kol_baru] = df[kol_asal].apply(konversi_ke_menit)

    df["Mnt_Total_Per_Pasien"] = (
        df["Mnt_Layanan_Poli"] + df["Mnt_Tunggu_Farmasi"] + df["Mnt_Layanan_Farmasi"]
    )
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
avg_layan_poli = round(df_filter["Mnt_Layanan_Poli"].mean(), 1)
avg_tunggu_farmasi = round(df_filter["Mnt_Tunggu_Farmasi"].mean(), 1)
avg_layan_farmasi = round(df_filter["Mnt_Layanan_Farmasi"].mean(), 1)
avg_total = round(df_filter["Mnt_Total_Per_Pasien"].mean(), 1)

k1, k2, k3, k4, k5 = st.columns(5)
k1.metric("Total Antrean Pasien", f"{total_pasien:,} Orang")
k2.metric("Rata-rata Layanan Poli", f"{avg_layan_poli} Menit")
k3.metric("Rata-rata Tunggu Farmasi", f"{avg_tunggu_farmasi} Menit", delta="Tahap Krusial", delta_color="inverse")
k4.metric("Rata-rata Layanan Farmasi", f"{avg_layan_farmasi} Menit")
k5.metric("Rata-rata Total per Pasien", f"{avg_total} Menit")

st.markdown("---")

# =========================================================================
# 4. GRAFIK TREN ALUR PELAYANAN
# =========================================================================
st.markdown("### 4. Tren Waktu Pelayanan")
st.caption("Rata-rata durasi tiap tahap, diagregasi per tanggal (gabungan seluruh poli terpilih).")

tren_harian = (
    df_filter.groupby("Tanggal")[["Mnt_Layanan_Poli", "Mnt_Tunggu_Farmasi", "Mnt_Layanan_Farmasi"]]
    .mean()
    .reset_index()
    .rename(columns={
        "Mnt_Layanan_Poli": "Layanan Poli",
        "Mnt_Tunggu_Farmasi": "Tunggu Farmasi",
        "Mnt_Layanan_Farmasi": "Layanan Farmasi",
    })
)

fig_line = px.line(
    tren_harian,
    x="Tanggal",
    y=["Layanan Poli", "Tunggu Farmasi", "Layanan Farmasi"],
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
        df_filter.groupby("Bulan")[["Mnt_Layanan_Poli", "Mnt_Tunggu_Farmasi", "Mnt_Layanan_Farmasi"]]
        .mean()
        .reset_index()
    )
    fig_bulan = px.bar(
        tren_bulanan, x="Bulan",
        y=["Mnt_Layanan_Poli", "Mnt_Tunggu_Farmasi", "Mnt_Layanan_Farmasi"],
        barmode="group", title="Rata-rata Durasi per Tahap, Dibandingkan Antar Bulan",
        labels={"value": "Durasi (Menit)", "variable": "Tahapan Pelayanan"},
    )
    st.plotly_chart(fig_bulan, use_container_width=True)
    st.markdown("---")

# =========================================================================
# 7. TABEL DATA
# =========================================================================
st.markdown("### 7. Tabel Data Transaksional")
kolom_tampil = [
    "Sumber_File", "Bulan", "Poli", "Tanggal", "Jumlah_Antrian",
    "Mnt_Layanan_Poli", "Mnt_Tunggu_Farmasi", "Mnt_Layanan_Farmasi", "Mnt_Total_Per_Pasien",
]
st.dataframe(df_filter[kolom_tampil], use_container_width=True)

csv_download = df_filter[kolom_tampil].to_csv(index=False).encode("utf-8")
st.download_button(
    "Unduh Data Hasil Bersih (CSV)",
    data=csv_download,
    file_name="data_bersih_eresep.csv",
    mime="text/csv",
)