import colorsys
import csv
import os
import shutil
import sqlite3
import sys
import textwrap
import time
import tkinter as tk
import uuid
import weakref
import zlib
from dataclasses import dataclass
from datetime import datetime, timedelta
from enum import Enum
from tkinter import filedialog, messagebox

import customtkinter as ctk
from PIL import Image, ImageDraw, ImageFont, ImageOps

# ----------------------------------------------------------------------
# KONSTANTA
# ----------------------------------------------------------------------
NAMA_TOKO = "Shopping Yuk"
PPN = 0.11                  # pajak 11%
ONGKIR = 15000              # ongkos kirim
DISKON_MEMBER = 0.05        # diskon member 5%
MIN_GRATIS_ONGKIR = 200000  # belanja minimal gratis ongkir
CICILAN_KALI = 3            # jumlah cicilan
STOK_MENIPIS = 5            # batas peringatan stok

BASE = os.path.dirname(os.path.abspath(__file__))
DB_FILE = os.path.join(BASE, "shopku.db")
FOLDER_GAMBAR = os.path.join(BASE, "gambar")

FONT = "Segoe UI"
GULIR_GLOBAL = sys.platform.startswith("win") or sys.platform == "darwin"

# Palet warna (terang, gelap)
PRIMARY = "#6C5CE7"
PRIMARY_HOVER = "#5846D6"
PRIMARY_SOFT = ("#EEEBFF", "#2C2958")
PRIMARY_TEXT = ("#5846D6", "#B1A7FF")
ACCENT = "#FF5C8A"
SUKSES = ("#12A072", "#3DD6A3")
PERINGATAN = ("#D98A00", "#FFC247")
DANGER = ("#E5484D", "#FF7378")
DANGER_SOFT = ("#FDECEC", "#3B2227")
BG = ("#F3F4FB", "#12131B")
CARD = ("#FFFFFF", "#1D1F2B")
TEXT = ("#1A1C2C", "#EEF0FA")
MUTED = ("#6A6F86", "#9A9FB8")
LINE = ("#E3E5F1", "#2C2F42")


class Pembayaran(Enum):
    TRANSFER = "Transfer Bank"
    EWALLET = "E-Wallet"
    COD = "Bayar di Tempat (COD)"


# ----------------------------------------------------------------------
# UTILITAS
# ----------------------------------------------------------------------
def font(ukuran, tebal=False, **kw):
    return ctk.CTkFont(FONT, ukuran, "bold" if tebal else "normal", **kw)


def angka(n):
    return f"{int(n):,}".replace(",", ".")


def format_rupiah(n):
    return "Rp" + angka(n)


def format_terjual(n):
    return f"{n / 1000:.1f}".replace(".", ",") + "rb" if n >= 1000 else str(n)


def ke_int(teks, default=None):
    bersih = str(teks).replace(".", "").replace(",", "").replace("Rp", "").strip()
    try:
        return int(bersih)
    except ValueError:
        return default


def hitung_total(subtotal, member=False):
    """Perhitungan nota - semua operator aritmatika dipakai di sini."""
    diskon = subtotal * DISKON_MEMBER if member else 0                  # *
    kena_pajak = subtotal - diskon                                      # -
    ppn = kena_pajak * PPN                                              # *
    ongkir = 0 if (subtotal >= MIN_GRATIS_ONGKIR or subtotal == 0) else ONGKIR
    sebelum_bulat = int(kena_pajak + ppn + ongkir)                      # +
    pembulatan = sebelum_bulat % 100                                    # % (sisa bagi)
    total = sebelum_bulat - pembulatan
    cicilan = total // CICILAN_KALI                                     # // (bagi bulat)
    return {"subtotal": int(subtotal), "diskon": int(diskon), "ppn": int(ppn),
            "ongkir": ongkir, "pembulatan": pembulatan, "total": total, "cicilan": cicilan}


def cari_file(path):
    if not path:
        return ""
    penuh = path if os.path.isabs(path) else os.path.join(BASE, path)
    return penuh if os.path.exists(penuh) else ""


# ----------------------------------------------------------------------
# GAMBAR
# ----------------------------------------------------------------------
def _font_pil(ukuran, mono=False):
    daftar = (("consolab.ttf", "consola.ttf", "DejaVuSansMono.ttf", "LiberationMono-Regular.ttf")
              if mono else ("segoeuib.ttf", "arialbd.ttf", "DejaVuSans-Bold.ttf"))
    for nama in daftar:
        try:
            return ImageFont.truetype(nama, ukuran)
        except OSError:
            continue
    return ImageFont.load_default()


def _rgb(hex_):
    hex_ = hex_.lstrip("#")
    return tuple(int(hex_[i:i + 2], 16) for i in (0, 2, 4))


def gradien(ukuran, warna1, warna2, horizontal=False):
    lebar, tinggi = ukuran
    a, b = _rgb(warna1), _rgb(warna2)
    img = Image.new("RGB", ukuran)
    d = ImageDraw.Draw(img)
    panjang = lebar if horizontal else tinggi
    for i in range(panjang):
        t = i / max(1, panjang - 1)
        warna = tuple(int(a[k] + (b[k] - a[k]) * t) for k in range(3))
        d.line([(i, 0), (i, tinggi)] if horizontal else [(0, i), (lebar, i)], fill=warna)
    return img


def warna_dari_nama(nama):
    h = (zlib.crc32(nama.encode("utf-8")) % 360) / 360
    def hx(h_, s, v):
        r, g, b = colorsys.hsv_to_rgb(h_ % 1, s, v)
        return "#%02X%02X%02X" % (int(r * 255), int(g * 255), int(b * 255))
    return hx(h, 0.55, 0.96), hx(h + 0.07, 0.75, 0.66)


def bulatkan(img, radius):
    img = img.convert("RGBA")
    mask = Image.new("L", img.size, 0)
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, img.width - 1, img.height - 1), radius, fill=255)
    img.putalpha(mask)
    return img


def gambar_otomatis(nama, ukuran=(400, 300)):
    """Gambar placeholder bila foto produk belum ada."""
    w1, w2 = warna_dari_nama(nama or "Produk")
    l, t = ukuran
    img = gradien(ukuran, w1, w2).convert("RGBA")
    lapisan = Image.new("RGBA", ukuran, (0, 0, 0, 0))
    d = ImageDraw.Draw(lapisan)
    d.ellipse((l * 0.55, -t * 0.25, l * 1.15, t * 0.55), fill=(255, 255, 255, 45))
    d.ellipse((-l * 0.15, t * 0.55, l * 0.35, t * 1.2), fill=(255, 255, 255, 35))
    img = Image.alpha_composite(img, lapisan)
    d = ImageDraw.Draw(img)
    inisial = "".join(k[0] for k in (nama or "Produk").split()[:2]).upper()
    f = _font_pil(120)
    kotak = d.textbbox((0, 0), inisial, font=f)
    d.text(((l - (kotak[2] - kotak[0])) / 2 - kotak[0], (t - (kotak[3] - kotak[1])) / 2 - kotak[1]),
           inisial, fill=(255, 255, 255, 235), font=f)
    return img.convert("RGB")


def muat_gambar(nama, path, ukuran=(400, 300)):
    jalur = cari_file(path)
    if jalur:
        try:
            return bulatkan(ImageOps.fit(Image.open(jalur).convert("RGB"), ukuran), 34)
        except OSError:
            pass
    return bulatkan(gambar_otomatis(nama, ukuran), 34)


def ikon_keranjang(warna, ukuran=26):
    """Ikon tas belanja digambar dengan Pillow (supersampling agar halus)."""
    k = 8
    s_ = ukuran * k
    img = Image.new("RGBA", (s_, s_), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    w = int(s_ * 0.085)
    d.rounded_rectangle((s_ * 0.16, s_ * 0.32, s_ * 0.84, s_ * 0.88), int(s_ * 0.14), outline=warna, width=w)
    d.arc((s_ * 0.34, s_ * 0.12, s_ * 0.66, s_ * 0.56), 180, 360, fill=warna, width=w)
    return img.resize((ukuran, ukuran), Image.LANCZOS)


def buat_banner(ukuran=(980, 150)):
    l, t = ukuran
    img = gradien(ukuran, "#6C5CE7", "#FF5C8A", horizontal=True).convert("RGBA")
    lapisan = Image.new("RGBA", ukuran, (0, 0, 0, 0))
    d = ImageDraw.Draw(lapisan)
    d.ellipse((l * 0.70, -t * 0.9, l * 1.05, t * 1.0), fill=(255, 255, 255, 40))
    d.ellipse((l * 0.60, t * 0.3, l * 0.85, t * 1.5), fill=(255, 255, 255, 30))
    d.ellipse((l * 0.88, t * 0.2, l * 1.15, t * 1.2), fill=(255, 255, 255, 30))
    return bulatkan(Image.alpha_composite(img, lapisan), 40)


# ----------------------------------------------------------------------
# NOTA KASIR (teks + gambar)
# ----------------------------------------------------------------------
LEBAR_NOTA = 36


def bangun_nota(t, items):
    W = LEBAR_NOTA
    garis = "-" * W
    dobel = "=" * W

    def kv(k, v):
        v = str(v)
        return k + v.rjust(max(1, W - len(k))) if len(k) + len(v) < W else f"{k} {v}"

    waktu = datetime.fromisoformat(t["waktu"]).strftime("%d/%m/%Y %H:%M")
    baris = [NAMA_TOKO.upper().center(W), "Belanja Mudah & Modern".center(W), dobel,
             kv("No     : ", t["nomor"]), kv("Tanggal: ", waktu), kv("Pembeli: ", t["pembeli"]),
             kv("Bayar  : ", t["metode"])]
    if t["alamat"]:
        for i, s in enumerate(textwrap.wrap(t["alamat"], W - 9) or [""]):
            baris.append(("Alamat : " if i == 0 else " " * 9) + s)
    baris.append(garis)
    for it in items:
        baris.extend(textwrap.wrap(it["nama"], W))
        baris.append(kv(f"  {it['jumlah']} x {angka(it['harga'])}", angka(it["harga"] * it["jumlah"])))
    baris.append(garis)
    baris.append(kv("Subtotal", format_rupiah(t["subtotal"])))
    if t["diskon"]:
        baris.append(kv("Diskon member", "-" + format_rupiah(t["diskon"])))
    baris.append(kv(f"PPN {int(PPN * 100)}%", format_rupiah(t["ppn"])))
    baris.append(kv("Ongkir", "GRATIS" if t["ongkir"] == 0 else format_rupiah(t["ongkir"])))
    if t["pembulatan"]:
        baris.append(kv("Pembulatan", "-" + format_rupiah(t["pembulatan"])))
    baris.append(dobel)
    baris.append(kv("TOTAL", format_rupiah(t["total"])))
    baris.append(dobel)
    baris += ["", "Terima kasih sudah berbelanja!".center(W), "Barang yang sudah dibeli".center(W),
              "tidak dapat ditukar".center(W)]
    return "\n".join(baris)


def nota_ke_gambar(teks):
    f = _font_pil(20, mono=True)
    kotak = ImageDraw.Draw(Image.new("RGB", (10, 10))).textbbox((0, 0), "M", font=f)
    cw, ch = kotak[2] - kotak[0], int((kotak[3] - kotak[1]) * 1.55)
    baris = teks.split("\n")
    pad = 36
    img = Image.new("RGB", (cw * LEBAR_NOTA + pad * 2, ch * len(baris) + pad * 2), "white")
    d = ImageDraw.Draw(img)
    for i, b in enumerate(baris):
        d.text((pad, pad + i * ch), b, fill=(30, 32, 48), font=f)
    return img


# ----------------------------------------------------------------------
# DATABASE (SQLite)
# ----------------------------------------------------------------------
@dataclass
class Produk:
    id: int
    nama: str
    harga: int
    kategori_id: int
    kategori: str
    stok: int
    rating: float
    terjual: int
    diskon: int
    gambar_path: str

    @property
    def harga_asli(self):
        return self.harga * 100 // (100 - self.diskon) if self.diskon else self.harga


class Database:
    def __init__(self, path=DB_FILE):
        self.con = sqlite3.connect(path)
        self.con.row_factory = sqlite3.Row
        self.con.execute("PRAGMA foreign_keys = ON")
        self.con.executescript("""
            CREATE TABLE IF NOT EXISTS kategori(
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                nama TEXT NOT NULL UNIQUE COLLATE NOCASE);
            CREATE TABLE IF NOT EXISTS produk(
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                nama TEXT NOT NULL,
                harga INTEGER NOT NULL,
                kategori_id INTEGER REFERENCES kategori(id) ON DELETE SET NULL,
                stok INTEGER NOT NULL DEFAULT 0,
                rating REAL NOT NULL DEFAULT 4.5,
                terjual INTEGER NOT NULL DEFAULT 0,
                diskon INTEGER NOT NULL DEFAULT 0,
                gambar_path TEXT NOT NULL DEFAULT '');
            CREATE TABLE IF NOT EXISTS transaksi(
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                nomor TEXT NOT NULL, waktu TEXT NOT NULL,
                pembeli TEXT NOT NULL, alamat TEXT NOT NULL DEFAULT '',
                metode TEXT NOT NULL, member INTEGER NOT NULL DEFAULT 0,
                subtotal INTEGER, diskon INTEGER, ppn INTEGER,
                ongkir INTEGER, pembulatan INTEGER, total INTEGER);
            CREATE TABLE IF NOT EXISTS item_transaksi(
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                transaksi_id INTEGER NOT NULL REFERENCES transaksi(id) ON DELETE CASCADE,
                nama TEXT NOT NULL, harga INTEGER NOT NULL, jumlah INTEGER NOT NULL);
        """)
        if self.con.execute("PRAGMA user_version").fetchone()[0] == 0:
            self._isi_contoh()
            self.con.execute("PRAGMA user_version = 1")
            self.con.commit()

    def _isi_contoh(self):
        for k in ("Makanan", "Minuman", "Elektronik"):
            self.con.execute("INSERT INTO kategori(nama) VALUES(?)", (k,))
        ids = {r["nama"]: r["id"] for r in self.con.execute("SELECT * FROM kategori")}
        contoh = [
            ("Keripik Singkong", 15000, "Makanan", 40, 4.8, 2300, 0),
            ("Brownies Cokelat", 45000, "Makanan", 25, 4.9, 1850, 15),
            ("Roti Sobek Keju", 20000, "Makanan", 30, 4.7, 970, 0),
            ("Granola Madu", 38000, "Makanan", 18, 4.6, 540, 10),
            ("Kopi Susu Botol", 22000, "Minuman", 50, 4.8, 3100, 10),
            ("Teh Melati", 12000, "Minuman", 60, 4.7, 1500, 0),
            ("Jus Jeruk Segar", 18000, "Minuman", 20, 4.6, 880, 0),
            ("Matcha Latte", 28000, "Minuman", 22, 4.9, 1240, 5),
            ("Earphone Bluetooth", 150000, "Elektronik", 15, 4.8, 4200, 25),
            ("Power Bank 10000mAh", 185000, "Elektronik", 12, 4.7, 2650, 20),
            ("Mouse Wireless", 95000, "Elektronik", 4, 4.5, 1320, 0),
            ("Speaker Mini", 120000, "Elektronik", 9, 4.6, 760, 10),
        ]
        for nama, harga, kat, stok, rating, terjual, diskon in contoh:
            self.con.execute(
                "INSERT INTO produk(nama,harga,kategori_id,stok,rating,terjual,diskon) VALUES(?,?,?,?,?,?,?)",
                (nama, harga, ids[kat], stok, rating, terjual, diskon))

    # ---- kategori
    def daftar_kategori(self):
        return self.con.execute(
            "SELECT k.id, k.nama, COUNT(p.id) AS jumlah FROM kategori k "
            "LEFT JOIN produk p ON p.kategori_id = k.id GROUP BY k.id ORDER BY k.nama").fetchall()

    def tambah_kategori(self, nama):
        with self.con:
            self.con.execute("INSERT INTO kategori(nama) VALUES(?)", (nama,))

    def ubah_kategori(self, kid, nama):
        with self.con:
            self.con.execute("UPDATE kategori SET nama=? WHERE id=?", (nama, kid))

    def hapus_kategori(self, kid):
        with self.con:
            self.con.execute("DELETE FROM kategori WHERE id=?", (kid,))

    # ---- produk
    def daftar_produk(self):
        rows = self.con.execute(
            "SELECT p.*, k.nama AS knama FROM produk p "
            "LEFT JOIN kategori k ON k.id = p.kategori_id ORDER BY p.id DESC").fetchall()
        return [Produk(r["id"], r["nama"], r["harga"], r["kategori_id"], r["knama"] or "Tanpa Kategori",
                       r["stok"], r["rating"], r["terjual"], r["diskon"], r["gambar_path"]) for r in rows]

    def simpan_produk(self, d, pid=None):
        v = (d["nama"], d["harga"], d["kategori_id"], d["stok"], d["rating"],
             d["terjual"], d["diskon"], d["gambar_path"])
        with self.con:
            if pid is None:
                self.con.execute("INSERT INTO produk(nama,harga,kategori_id,stok,rating,terjual,diskon,gambar_path)"
                                 " VALUES(?,?,?,?,?,?,?,?)", v)
            else:
                self.con.execute("UPDATE produk SET nama=?,harga=?,kategori_id=?,stok=?,rating=?,"
                                 "terjual=?,diskon=?,gambar_path=? WHERE id=?", v + (pid,))

    def hapus_produk(self, pid):
        with self.con:
            self.con.execute("DELETE FROM produk WHERE id=?", (pid,))

    # ---- transaksi
    def simpan_transaksi(self, info, items):
        """items: list (produk_id, nama, harga, jumlah). Atomik: stok gagal -> semua dibatalkan."""
        with self.con:
            for pid, nama, _, jml in items:
                cur = self.con.execute(
                    "UPDATE produk SET stok = stok - ?, terjual = terjual + ? WHERE id=? AND stok >= ?",
                    (jml, jml, pid, jml))
                if cur.rowcount == 0:
                    raise ValueError(f"Stok \"{nama}\" tidak mencukupi.")
            cur = self.con.execute(
                "INSERT INTO transaksi(nomor,waktu,pembeli,alamat,metode,member,subtotal,diskon,ppn,ongkir,"
                "pembulatan,total) VALUES(:nomor,:waktu,:pembeli,:alamat,:metode,:member,:subtotal,:diskon,"
                ":ppn,:ongkir,:pembulatan,:total)", info)
            tid = cur.lastrowid
            self.con.executemany(
                "INSERT INTO item_transaksi(transaksi_id,nama,harga,jumlah) VALUES(?,?,?,?)",
                [(tid, n, h, j) for _, n, h, j in items])
        return tid

    def daftar_transaksi(self):
        return self.con.execute(
            "SELECT t.*, (SELECT COALESCE(SUM(jumlah),0) FROM item_transaksi i WHERE i.transaksi_id=t.id) AS qty "
            "FROM transaksi t ORDER BY t.id DESC").fetchall()

    def ambil_transaksi(self, tid):
        t = dict(self.con.execute("SELECT * FROM transaksi WHERE id=?", (tid,)).fetchone())
        items = [dict(r) for r in self.con.execute(
            "SELECT nama,harga,jumlah FROM item_transaksi WHERE transaksi_id=? ORDER BY id", (tid,))]
        return t, items

    def hapus_transaksi(self, tid):
        with self.con:
            self.con.execute("DELETE FROM transaksi WHERE id=?", (tid,))


# ----------------------------------------------------------------------
# KOMPONEN UI KECIL
# ----------------------------------------------------------------------
class PanelGulir(ctk.CTkScrollableFrame):
    """Panel yang bisa digulir halus dengan trackpad (dua jari) maupun roda mouse.

    - <MouseWheel>    : roda mouse & trackpad di Tk 8.6
    - <TouchpadScroll>: gerakan dua jari presisi di Tk 9 (Windows/macOS)
    Panel yang digulir ditentukan dari posisi kursor, bukan dari widget yang sedang fokus.
    """

    def __init__(self, *args, **kw):
        super().__init__(*args, **kw)
        self._target = None
        self._anim = None
        try:
            self.bind_all("<TouchpadScroll>", self._touchpad_scroll, add=True)
        except tk.TclError:
            pass  # Tk 8.6 tidak mengenal event ini; trackpad lewat <MouseWheel>

    def _milik_saya(self, w):
        while w is not None:
            if w is self or w is self._parent_canvas:
                return True
            w = getattr(w, "master", None)
        return False

    def _di_atas_saya(self, event):
        w = None
        try:
            w = self.winfo_containing(event.x_root, event.y_root)
        except Exception:
            pass
        return self._milik_saya(w if w is not None else event.widget)

    def _mouse_wheel_all(self, event):
        if not (sys.platform.startswith("win") or sys.platform == "darwin") \
                or getattr(self, "_shift_pressed", False):
            return super()._mouse_wheel_all(event)
        if not self._di_atas_saya(event):
            return
        try:
            delta = float(event.delta)
        except (TypeError, ValueError):
            return
        self._gulir(-delta * (1.0 if sys.platform.startswith("win") else 10))

    def _touchpad_scroll(self, event):
        if not self._di_atas_saya(event):
            return
        try:
            _, dy = self._delta_presisi(event.delta)
        except Exception:
            return
        if dy:
            self._gulir(-dy * 2.0)

    def _delta_presisi(self, delta):
        try:
            hasil = self.tk.splitlist(self.tk.call("tk::PreciseScrollDeltas", delta))
            return float(hasil[0]), float(hasil[1])
        except tk.TclError:
            d = int(delta)
            dx, dy = d >> 16, d & 0xFFFF
            return float(dx), float(dy - 0x10000 if dy >= 0x8000 else dy)

    def _gulir(self, px):
        c = self._parent_canvas
        awal, akhir = c.yview()
        bbox = c.bbox("all")
        if (awal <= 0.0 and akhir >= 1.0) or not bbox:
            return
        total = max(1, bbox[3] - bbox[1])
        maks = max(0, total - c.winfo_height())
        dasar = self._target if self._target is not None else awal * total
        self._target = min(max(dasar + px, 0), maks)
        if self._anim is None:
            self._animasi()

    def _animasi(self):
        self._anim = None
        try:
            if self._target is None or not self.winfo_exists():
                return
            c = self._parent_canvas
            bbox = c.bbox("all")
            if not bbox:
                self._target = None
                return
            total = max(1, bbox[3] - bbox[1])
            posisi = c.yview()[0] * total
            selisih = self._target - posisi
            if abs(selisih) < 1.5:
                c.yview_moveto(self._target / total)
                self._target = None
                return
            c.yview_moveto((posisi + selisih * 0.4) / total)
            self._anim = self.after(10, self._animasi)
        except tk.TclError:
            self._target = None


def tombol(parent, teks, perintah=None, gaya="utama", **kw):
    gaya_map = {
        "utama": dict(fg_color=PRIMARY, hover_color=PRIMARY_HOVER, text_color="white", border_width=0),
        "garis": dict(fg_color="transparent", hover_color=PRIMARY_SOFT, text_color=TEXT,
                      border_width=1, border_color=LINE),
        "lembut": dict(fg_color=PRIMARY_SOFT, hover_color=("#E0DBFF", "#38346E"), text_color=PRIMARY_TEXT,
                       border_width=0),
        "bahaya": dict(fg_color=DANGER_SOFT, hover_color=("#FBD9DB", "#4C2A31"), text_color=DANGER,
                       border_width=0),
        "teks": dict(fg_color="transparent", hover_color=LINE, text_color=MUTED, border_width=0),
    }
    opsi = dict(height=38, corner_radius=10, font=font(13, True))
    opsi.update(gaya_map[gaya])
    opsi.update(kw)
    return ctk.CTkButton(parent, text=teks, command=perintah, **opsi)


def kartu(parent, **kw):
    opsi = dict(fg_color=CARD, corner_radius=14, border_width=1, border_color=LINE)
    opsi.update(kw)
    return ctk.CTkFrame(parent, **opsi)


def entry(parent, placeholder="", **kw):
    opsi = dict(placeholder_text=placeholder, height=40, corner_radius=10, border_width=1,
                fg_color=("#F7F8FD", "#171923"), border_color=LINE, text_color=TEXT, font=font(13))
    opsi.update(kw)
    return ctk.CTkEntry(parent, **opsi)


def judul_halaman(parent, judul, sub=""):
    f = ctk.CTkFrame(parent, fg_color="transparent")
    ctk.CTkLabel(f, text=judul, text_color=TEXT, font=font(24, True)).pack(anchor="w")
    if sub:
        ctk.CTkLabel(f, text=sub, text_color=MUTED, font=font(13)).pack(anchor="w")
    return f


def chip_stok(parent, stok):
    if stok <= 0:
        teks, warna = "Habis", DANGER
    elif stok <= STOK_MENIPIS:
        teks, warna = f"Sisa {stok}", PERINGATAN
    else:
        teks, warna = f"Stok {stok}", MUTED
    return ctk.CTkLabel(parent, text=teks, text_color=warna, font=font(11, True))


# ----------------------------------------------------------------------
# DIALOG DASAR
# ----------------------------------------------------------------------
class DialogDasar(ctk.CTkToplevel):
    def __init__(self, parent, judul, lebar, tinggi):
        super().__init__(parent)
        self.title(judul)
        self.resizable(False, False)
        self.configure(fg_color=BG)
        try:
            skala = self._get_window_scaling()
        except Exception:
            skala = 1.0
        layar_w, layar_h = self.winfo_screenwidth(), self.winfo_screenheight()
        tinggi = min(tinggi, max(420, int(layar_h / skala) - 120))
        lebar_px, tinggi_px = lebar * skala, tinggi * skala
        x = parent.winfo_x() + (parent.winfo_width() - lebar_px) // 2
        y = parent.winfo_y() + (parent.winfo_height() - tinggi_px) // 2
        x = int(max(0, min(x, layar_w - lebar_px - 10)))
        y = int(max(0, min(y, layar_h - tinggi_px - 90)))
        self.geometry(f"{lebar}x{tinggi}+{x}+{y}")
        self.transient(parent)
        self.hasil = None
        self.bind("<Escape>", lambda e: self.destroy())
        self.after(200, self._modal)

    def destroy(self):
        induk = self.master
        super().destroy()
        try:
            induk.after(60, induk.focus_force)
        except Exception:
            pass

    def _modal(self):
        try:
            self.lift()
            self.focus_force()
            self.grab_set()
        except tk.TclError:
            pass


# ----------------------------------------------------------------------
# DIALOG KATEGORI (tambah / ganti nama)
# ----------------------------------------------------------------------
class DialogKategori(DialogDasar):
    SARAN = ["Snack", "Fashion", "Kecantikan", "Alat Tulis", "Mainan", "Buah", "Rumah Tangga", "Olahraga"]

    def __init__(self, parent, nilai_awal="", ada=()):
        self.edit = bool(nilai_awal)
        super().__init__(parent, "Ganti Nama Kategori" if self.edit else "Kategori Baru", 440, 580)
        self.ada = {n.lower() for n in ada if n.lower() != nilai_awal.lower()}

        bawah = ctk.CTkFrame(self, fg_color="transparent")
        bawah.pack(side="bottom", fill="x", padx=22, pady=(6, 18))
        tombol(bawah, "Batal", self.destroy, "garis", width=110, height=44).pack(side="left")
        tombol(bawah, "Simpan Perubahan" if self.edit else "Simpan Kategori", self.simpan, height=44,
               font=font(14, True)).pack(side="right", fill="x", expand=True, padx=(12, 0))

        badan = PanelGulir(self, fg_color="transparent")
        badan.pack(fill="both", expand=True, padx=10)

        self.img_banner = ctk.CTkImage(buat_banner((400, 120)), size=(400, 120))
        ctk.CTkLabel(badan, text="  Ganti Nama\n  Kategori" if self.edit else "  Kategori Baru\n  untuk produkmu",
                     image=self.img_banner, compound="center", justify="left", text_color="white",
                     font=font(22, True)).pack(padx=10, pady=(12, 8))

        k = kartu(badan)
        k.pack(fill="x", padx=10, pady=6)
        ctk.CTkLabel(k, text="Nama kategori", text_color=MUTED, font=font(12, True)
                     ).pack(anchor="w", padx=18, pady=(16, 4))
        self.ent = entry(k, "mis. Snack, Fashion, Alat Tulis", height=46, font=font(15))
        self.ent.pack(fill="x", padx=18)
        self.lbl_error = ctk.CTkLabel(k, text="", text_color=DANGER, font=font(12), anchor="w", height=18)
        self.lbl_error.pack(fill="x", padx=20, pady=(4, 0))

        pr = ctk.CTkFrame(k, fg_color="transparent")
        pr.pack(fill="x", padx=18, pady=(6, 4))
        ctk.CTkLabel(pr, text="Pratinjau", text_color=MUTED, font=font(12, True)).pack(side="left")
        self.chip = ctk.CTkLabel(pr, text="Nama kategori", height=30, corner_radius=15, fg_color=PRIMARY,
                                 text_color="white", font=font(13, True), padx=14)
        self.chip.pack(side="left", padx=12)

        if not self.edit:
            ctk.CTkLabel(k, text="Saran cepat", text_color=MUTED, font=font(12, True)
                         ).pack(anchor="w", padx=18, pady=(12, 4))
            grid = ctk.CTkFrame(k, fg_color="transparent")
            grid.pack(fill="x", padx=14, pady=(0, 16))
            saran = [x for x in self.SARAN if x.lower() not in self.ada]
            for i, nama in enumerate(saran):
                grid.grid_columnconfigure(i % 3, weight=1, uniform="s")
                tombol(grid, nama, lambda n=nama: self.isi(n), "lembut", height=32, font=font(12, True)
                       ).grid(row=i // 3, column=i % 3, padx=4, pady=4, sticky="ew")
        else:
            ctk.CTkLabel(k, text="", height=8).pack()

        self.ent.insert(0, nilai_awal)
        self.ent.bind("<KeyRelease>", lambda e: self.perbarui())
        self.ent.bind("<Return>", lambda e: self.simpan())
        self.perbarui()
        self.after(280, self.ent.focus_set)

    def isi(self, nama):
        self.ent.delete(0, "end")
        self.ent.insert(0, nama)
        self.perbarui()
        self.ent.focus_set()

    def perbarui(self):
        nama = self.ent.get().strip()
        self.chip.configure(text=nama or "Nama kategori")
        self.lbl_error.configure(text="")

    def simpan(self):
        nama = self.ent.get().strip()
        if not nama:
            return self.lbl_error.configure(text="Nama kategori tidak boleh kosong.")
        if nama.lower() in self.ada:
            return self.lbl_error.configure(text=f"Kategori \"{nama}\" sudah ada.")
        self.hasil = nama
        self.destroy()


# ----------------------------------------------------------------------
# DIALOG KATEGORI (tambah / ganti nama)
# ----------------------------------------------------------------------
def banner_dialog(judul, sub, ikon, ukuran=(420, 108)):
    img = buat_banner(ukuran)
    d = ImageDraw.Draw(img)
    d.text((28, 22), judul, fill=(255, 255, 255, 255), font=_font_pil(28))
    d.text((28, 66), sub, fill=(255, 255, 255, 215), font=_font_pil(15))
    cx, cy, r = ukuran[0] - 62, ukuran[1] // 2, 30
    d.ellipse((cx - r, cy - r, cx + r, cy + r), fill=(255, 255, 255, 70))
    if ikon == "+":
        d.line((cx - 13, cy, cx + 13, cy), fill="white", width=5)
        d.line((cx, cy - 13, cx, cy + 13), fill="white", width=5)
    else:
        f = _font_pil(22)
        kotak = d.textbbox((0, 0), "Aa", font=f)
        d.text((cx - (kotak[2] - kotak[0]) / 2 - kotak[0], cy - (kotak[3] - kotak[1]) / 2 - kotak[1]),
               "Aa", fill="white", font=f)
    return img


class DialogKategori(DialogDasar):
    SARAN = ["Snack", "Fashion", "Alat Tulis", "Kesehatan", "Kecantikan", "Mainan", "Rumah Tangga", "Buah & Sayur"]

    def __init__(self, parent, judul, ada, awal=""):
        super().__init__(parent, judul, 460, 590 if not awal else 480)
        self.ada = {n.lower() for n in ada}
        self.awal = awal
        tambah = not awal

        self.img_banner = ctk.CTkImage(
            banner_dialog(judul, "Rapikan produk per kelompok" if tambah
                          else "Nama baru tampil di katalog", "+" if tambah else "Aa"),
            size=(420, 108))
        ctk.CTkLabel(self, text="", image=self.img_banner).pack(padx=20, pady=(20, 10))

        bawah = ctk.CTkFrame(self, fg_color="transparent")
        bawah.pack(side="bottom", fill="x", padx=20, pady=(6, 18))
        tombol(bawah, "Batal", self.destroy, "garis", width=110, height=44).pack(side="left")
        tombol(bawah, "Simpan Kategori" if tambah else "Simpan Nama", self.simpan, height=44,
               font=font(14, True)).pack(side="right", fill="x", expand=True, padx=(12, 0))

        k = kartu(self)
        k.pack(fill="x", padx=20, pady=6)
        ctk.CTkLabel(k, text="Nama kategori", text_color=MUTED, font=font(12, True)
                     ).pack(anchor="w", padx=18, pady=(14, 2))
        self.ent = entry(k, "mis. Snack, Fashion, Alat Tulis", height=44)
        self.ent.pack(fill="x", padx=18)
        self.lbl_error = ctk.CTkLabel(k, text="", text_color=DANGER, font=font(12), anchor="w", height=18)
        self.lbl_error.pack(fill="x", padx=20, pady=(2, 0))

        ctk.CTkLabel(k, text="Pratinjau", text_color=MUTED, font=font(12, True)
                     ).pack(anchor="w", padx=18, pady=(6, 4))
        pr = ctk.CTkFrame(k, fg_color=("#F7F8FD", "#171923"), corner_radius=12)
        pr.pack(fill="x", padx=18, pady=(0, 16))
        self.lbl_huruf = ctk.CTkLabel(pr, text="?", width=40, height=40, corner_radius=12,
                                      fg_color=PRIMARY_SOFT, text_color=PRIMARY_TEXT, font=font(16, True))
        self.lbl_huruf.pack(side="left", padx=10, pady=10)
        self.lbl_nama = ctk.CTkLabel(pr, text="Nama kategori", text_color=TEXT, font=font(14, True))
        self.lbl_nama.pack(side="left")

        if tambah:
            saran = [x for x in self.SARAN if x.lower() not in self.ada][:6]
            if saran:
                ctk.CTkLabel(self, text="Saran cepat", text_color=MUTED, font=font(12, True)
                             ).pack(anchor="w", padx=24, pady=(8, 2))
                for i in range(0, len(saran), 3):
                    baris = ctk.CTkFrame(self, fg_color="transparent")
                    baris.pack(anchor="w", padx=20, pady=2)
                    for nama in saran[i:i + 3]:
                        tombol(baris, nama, lambda n=nama: self.isi_saran(n), "lembut", height=30,
                               corner_radius=15, width=len(nama) * 8 + 28, font=font(12, True)
                               ).pack(side="left", padx=4)

        if awal:
            self.ent.insert(0, awal)
        self.ent.bind("<KeyRelease>", lambda e: self.perbarui())
        self.ent.bind("<Return>", lambda e: self.simpan())
        self.perbarui()
        self.after(300, self.ent.focus_set)

    def isi_saran(self, nama):
        self.ent.delete(0, "end")
        self.ent.insert(0, nama)
        self.perbarui()
        self.ent.focus_set()

    def perbarui(self):
        nama = self.ent.get().strip()
        self.lbl_huruf.configure(text=nama[0].upper() if nama else "?")
        self.lbl_nama.configure(text=nama or "Nama kategori")
        self.lbl_error.configure(text="")

    def simpan(self):
        nama = self.ent.get().strip()
        if not nama:
            return self.lbl_error.configure(text="Nama kategori tidak boleh kosong.")
        if len(nama) > 30:
            return self.lbl_error.configure(text="Maksimal 30 karakter.")
        if nama.lower() in self.ada and nama.lower() != self.awal.lower():
            return self.lbl_error.configure(text=f"Kategori \"{nama}\" sudah ada.")
        self.hasil = nama
        self.destroy()


# ----------------------------------------------------------------------
# DIALOG PRODUK (tambah / edit)
class DialogProduk(DialogDasar):
    def __init__(self, parent, kategori, produk=None):
        super().__init__(parent, "Edit Produk" if produk else "Tambah Produk", 520, 700)
        self.produk = produk
        self.peta_kategori = {k["nama"]: k["id"] for k in kategori}
        self.jalur_gambar = produk.gambar_path if produk else ""
        self.gambar_baru = None  # path sumber bila user memilih file baru

        ctk.CTkLabel(self, text="Edit Produk" if produk else "Produk Baru", text_color=TEXT,
                     font=font(22, True)).pack(anchor="w", padx=24, pady=(18, 4))

        bawah = ctk.CTkFrame(self, fg_color="transparent")
        bawah.pack(side="bottom", fill="x", padx=22, pady=(6, 18))
        tombol(bawah, "Batal", self.destroy, "garis", width=110, height=42).pack(side="left")
        tombol(bawah, "Simpan Produk", self.simpan, height=42, font=font(14, True)
               ).pack(side="right", fill="x", expand=True, padx=(12, 0))

        badan = PanelGulir(self, fg_color="transparent")
        badan.pack(fill="both", expand=True, padx=10)

        # foto
        k1 = kartu(badan)
        k1.pack(fill="x", padx=10, pady=6)
        self.lbl_foto = ctk.CTkLabel(k1, text="")
        self.lbl_foto.pack(pady=(14, 8))
        baris = ctk.CTkFrame(k1, fg_color="transparent")
        baris.pack(pady=(0, 14))
        tombol(baris, "Pilih foto...", self.pilih_foto, "lembut", width=130).pack(side="left", padx=4)
        tombol(baris, "Hapus foto", self.hapus_foto, "garis", width=110).pack(side="left", padx=4)

        # data
        k2 = kartu(badan)
        k2.pack(fill="x", padx=10, pady=6)
        k2.grid_columnconfigure((0, 1), weight=1, uniform="f")

        def label(teks, r, c, span=1):
            ctk.CTkLabel(k2, text=teks, text_color=MUTED, font=font(12, True)).grid(
                row=r, column=c, columnspan=span, sticky="w", padx=16, pady=(12, 2))

        label("Nama produk", 0, 0, 2)
        self.e_nama = entry(k2, "mis. Keripik Singkong")
        self.e_nama.grid(row=1, column=0, columnspan=2, sticky="ew", padx=16)
        self.e_nama.bind("<KeyRelease>", lambda e: self.segarkan_foto())

        label("Harga jual (Rp)", 2, 0)
        label("Diskon (%)", 2, 1)
        self.e_harga = entry(k2, "15000")
        self.e_harga.grid(row=3, column=0, sticky="ew", padx=(16, 6))
        self.e_diskon = entry(k2, "0")
        self.e_diskon.grid(row=3, column=1, sticky="ew", padx=(6, 16))

        label("Stok / Qty", 4, 0)
        label("Terjual", 4, 1)
        self.e_stok = entry(k2, "0")
        self.e_stok.grid(row=5, column=0, sticky="ew", padx=(16, 6))
        self.e_terjual = entry(k2, "0")
        self.e_terjual.grid(row=5, column=1, sticky="ew", padx=(6, 16))

        label("Kategori", 6, 0, 2)
        nilai = list(self.peta_kategori) + ["Tanpa Kategori"]
        self.var_kat = tk.StringVar(value="Tanpa Kategori")
        baris_kat = ctk.CTkFrame(k2, fg_color="transparent")
        baris_kat.grid(row=7, column=0, columnspan=2, sticky="ew", padx=16)
        self.opt_kat = ctk.CTkOptionMenu(baris_kat, values=nilai, variable=self.var_kat, height=40,
                                         corner_radius=10, fg_color=("#F7F8FD", "#171923"),
                                         button_color=PRIMARY, button_hover_color=PRIMARY_HOVER,
                                         text_color=TEXT, font=font(13), dropdown_fg_color=CARD,
                                         dropdown_text_color=TEXT, dropdown_hover_color=PRIMARY_SOFT)
        self.opt_kat.pack(side="left", fill="x", expand=True)
        tombol(baris_kat, "+ Baru", self.kategori_baru, "lembut", width=80, height=40
               ).pack(side="left", padx=(8, 0))

        label("Rating", 8, 0, 2)
        rr = ctk.CTkFrame(k2, fg_color="transparent")
        rr.grid(row=9, column=0, columnspan=2, sticky="ew", padx=16, pady=(0, 16))
        self.var_rating = tk.DoubleVar(value=4.5)
        self.lbl_rating = ctk.CTkLabel(rr, text="★ 4.5", width=56, text_color=PRIMARY_TEXT, font=font(14, True))
        self.lbl_rating.pack(side="right")
        ctk.CTkSlider(rr, from_=1, to=5, number_of_steps=40, variable=self.var_rating,
                      progress_color=PRIMARY, button_color=PRIMARY, button_hover_color=PRIMARY_HOVER,
                      command=lambda v: self.lbl_rating.configure(text=f"★ {float(v):.1f}")
                      ).pack(side="left", fill="x", expand=True)

        if produk:
            self.e_nama.insert(0, produk.nama)
            self.e_harga.insert(0, str(produk.harga))
            self.e_diskon.insert(0, str(produk.diskon))
            self.e_stok.insert(0, str(produk.stok))
            self.e_terjual.insert(0, str(produk.terjual))
            self.var_rating.set(produk.rating)
            self.lbl_rating.configure(text=f"★ {produk.rating:.1f}")
            if produk.kategori in self.peta_kategori:
                self.var_kat.set(produk.kategori)
        else:
            self.e_diskon.insert(0, "0")
            self.e_stok.insert(0, "10")
            self.e_terjual.insert(0, "0")
        self.segarkan_foto()

    def kategori_baru(self):
        dlg = DialogKategori(self, "Kategori Baru", list(self.peta_kategori))
        self.wait_window(dlg)
        self._modal()
        nama = dlg.hasil
        if not nama:
            return
        try:
            self.master.db.tambah_kategori(nama)
        except sqlite3.IntegrityError:
            pass  # sudah ada: cukup dipilih
        self.peta_kategori = {k["nama"]: k["id"] for k in self.master.db.daftar_kategori()}
        self.opt_kat.configure(values=list(self.peta_kategori) + ["Tanpa Kategori"])
        for n in self.peta_kategori:
            if n.lower() == nama.lower():
                self.var_kat.set(n)

    def segarkan_foto(self):
        sumber = self.gambar_baru or self.jalur_gambar
        pil = muat_gambar(self.e_nama.get().strip() or "Produk", sumber, (400, 300))
        self.img_foto = ctk.CTkImage(pil, size=(200, 150))
        self.lbl_foto.configure(image=self.img_foto)

    def pilih_foto(self):
        jalur = filedialog.askopenfilename(
            parent=self, title="Pilih foto produk",
            filetypes=[("Gambar", "*.png *.jpg *.jpeg *.bmp *.gif *.webp")])
        if jalur:
            self.gambar_baru = jalur
            self.segarkan_foto()

    def hapus_foto(self):
        self.gambar_baru = None
        self.jalur_gambar = ""
        self.segarkan_foto()

    def simpan(self):
        nama = self.e_nama.get().strip()
        harga = ke_int(self.e_harga.get())
        diskon = ke_int(self.e_diskon.get() or "0")
        stok = ke_int(self.e_stok.get() or "0")
        terjual = ke_int(self.e_terjual.get() or "0")
        if not nama:
            return messagebox.showwarning("Data belum lengkap", "Nama produk wajib diisi.", parent=self)
        if harga is None or harga <= 0:
            return messagebox.showwarning("Harga tidak valid", "Harga harus berupa angka lebih dari 0.", parent=self)
        if diskon is None or not 0 <= diskon <= 90:
            return messagebox.showwarning("Diskon tidak valid", "Diskon harus 0 - 90 persen.", parent=self)
        if stok is None or stok < 0 or terjual is None or terjual < 0:
            return messagebox.showwarning("Angka tidak valid", "Stok dan terjual harus angka 0 atau lebih.",
                                          parent=self)
        self.hasil = {"nama": nama, "harga": harga, "diskon": diskon, "stok": stok, "terjual": terjual,
                      "rating": round(float(self.var_rating.get()), 1),
                      "kategori_id": self.peta_kategori.get(self.var_kat.get()),
                      "gambar_path": self.jalur_gambar, "gambar_baru": self.gambar_baru}
        self.destroy()


# ----------------------------------------------------------------------
# DIALOG CHECKOUT
# ----------------------------------------------------------------------
class DialogCheckout(DialogDasar):
    def __init__(self, parent, subtotal, member_awal):
        super().__init__(parent, "Checkout", 480, 690)
        self.subtotal = subtotal
        self.var_bayar = tk.StringVar(value=Pembayaran.TRANSFER.name)
        self.var_member = tk.IntVar(value=member_awal)

        ctk.CTkLabel(self, text="Checkout", font=font(22, True), text_color=TEXT
                     ).pack(anchor="w", padx=24, pady=(18, 6))

        baris = ctk.CTkFrame(self, fg_color="transparent")
        baris.pack(fill="x", padx=20, pady=(8, 16), side="bottom")
        tombol(baris, "Batal", self.destroy, "garis", width=110, height=44).pack(side="left")
        tombol(baris, "Bayar Sekarang", self.bayar, height=44, font=font(14, True)
               ).pack(side="right", fill="x", expand=True, padx=(12, 0))

        body = PanelGulir(self, fg_color="transparent")
        body.pack(fill="both", expand=True, padx=8)

        k1 = kartu(body)
        k1.pack(fill="x", padx=12, pady=6)
        ctk.CTkLabel(k1, text="Data Pembeli", font=font(14, True), text_color=TEXT
                     ).pack(anchor="w", padx=16, pady=(12, 4))
        self.ent_nama = entry(k1, "Nama lengkap")
        self.ent_nama.pack(fill="x", padx=16, pady=4)
        self.ent_alamat = entry(k1, "Alamat pengiriman")
        self.ent_alamat.pack(fill="x", padx=16, pady=(4, 8))
        ctk.CTkSwitch(k1, text="Saya member (diskon 5%)", variable=self.var_member,
                      command=self.perbarui, progress_color=PRIMARY, text_color=TEXT, font=font(13)
                      ).pack(anchor="w", padx=16, pady=(0, 14))

        k2 = kartu(body)
        k2.pack(fill="x", padx=12, pady=6)
        ctk.CTkLabel(k2, text="Metode Pembayaran", font=font(14, True), text_color=TEXT
                     ).pack(anchor="w", padx=16, pady=(12, 6))
        for m in Pembayaran:
            ctk.CTkRadioButton(k2, text=m.value, value=m.name, variable=self.var_bayar, fg_color=PRIMARY,
                               hover_color=PRIMARY_HOVER, text_color=TEXT, font=font(13)
                               ).pack(anchor="w", padx=16, pady=4)
        ctk.CTkLabel(k2, text="", height=6).pack()

        k3 = kartu(body)
        k3.pack(fill="x", padx=12, pady=6)
        ctk.CTkLabel(k3, text="Ringkasan Pembayaran", font=font(14, True), text_color=TEXT
                     ).pack(anchor="w", padx=16, pady=(12, 4))
        grid = ctk.CTkFrame(k3, fg_color="transparent")
        grid.pack(fill="x", padx=16, pady=(0, 12))
        grid.grid_columnconfigure(1, weight=1)
        self.nilai = {}
        for r, (kunci, teks) in enumerate([("subtotal", "Subtotal"), ("diskon", "Diskon member"),
                                           ("ppn", f"PPN {int(PPN * 100)}%"), ("ongkir", "Ongkir"),
                                           ("pembulatan", "Pembulatan"), ("total", "Total"),
                                           ("cicilan", f"Cicilan {CICILAN_KALI}x")]):
            besar = kunci == "total"
            ctk.CTkLabel(grid, text=teks, text_color=TEXT if besar else MUTED,
                         font=font(15 if besar else 13, besar)).grid(row=r, column=0, sticky="w", pady=2)
            self.nilai[kunci] = ctk.CTkLabel(grid, text="", text_color=PRIMARY_TEXT if besar else TEXT,
                                             font=font(17 if besar else 13, True))
            self.nilai[kunci].grid(row=r, column=1, sticky="e", pady=2)

        self.perbarui()

    def perbarui(self):
        h = hitung_total(self.subtotal, bool(self.var_member.get()))
        self.nilai["subtotal"].configure(text=format_rupiah(h["subtotal"]))
        self.nilai["diskon"].configure(text="-" + format_rupiah(h["diskon"]) if h["diskon"] else "-")
        self.nilai["ppn"].configure(text=format_rupiah(h["ppn"]))
        self.nilai["ongkir"].configure(text="GRATIS" if h["ongkir"] == 0 else format_rupiah(h["ongkir"]))
        self.nilai["pembulatan"].configure(text="-" + format_rupiah(h["pembulatan"]))
        self.nilai["total"].configure(text=format_rupiah(h["total"]))
        self.nilai["cicilan"].configure(text=f"{format_rupiah(h['cicilan'])}/bln")

    def bayar(self):
        nama, alamat = self.ent_nama.get().strip(), self.ent_alamat.get().strip()
        if not nama:
            return messagebox.showwarning("Data belum lengkap", "Nama pembeli wajib diisi.", parent=self)
        if not messagebox.askyesno("Konfirmasi", "Lanjutkan pembayaran?", parent=self):
            return
        self.hasil = {"nama": nama, "alamat": alamat, "metode": Pembayaran[self.var_bayar.get()],
                      "member": bool(self.var_member.get())}
        self.destroy()


# ----------------------------------------------------------------------
# DIALOG NOTA KASIR
# ----------------------------------------------------------------------
class DialogNota(DialogDasar):
    def __init__(self, parent, trx, items):
        super().__init__(parent, f"Nota {trx['nomor']}", 440, 760)
        self.teks = bangun_nota(trx, items)
        self.nomor = trx["nomor"]

        bawah = ctk.CTkFrame(self, fg_color="transparent")
        bawah.pack(side="bottom", fill="x", padx=20, pady=(6, 16))
        tombol(bawah, "Simpan PNG", self.simpan_png, "lembut", width=120, height=42).pack(side="left")
        tombol(bawah, "Simpan TXT", self.simpan_txt, "garis", width=110, height=42).pack(side="left", padx=8)
        tombol(bawah, "Tutup", self.destroy, height=42).pack(side="right", fill="x", expand=True)

        ctk.CTkLabel(self, text="Nota Kasir", font=font(20, True), text_color=TEXT
                     ).pack(anchor="w", padx=24, pady=(16, 6))

        luar = PanelGulir(self, fg_color="transparent")
        luar.pack(fill="both", expand=True, padx=10)
        kertas = ctk.CTkFrame(luar, fg_color="#FFFFFF", corner_radius=6, border_width=1, border_color="#E4E4EC")
        kertas.pack(padx=10, pady=4)
        ctk.CTkLabel(kertas, text=self.teks, justify="left", anchor="nw", text_color="#1E2030",
                     font=ctk.CTkFont("Consolas", 12)).pack(padx=18, pady=18)

    def simpan_png(self):
        jalur = filedialog.asksaveasfilename(parent=self, defaultextension=".png", initialfile=self.nomor,
                                             filetypes=[("Gambar PNG", "*.png")])
        if jalur:
            nota_ke_gambar(self.teks).save(jalur)
            messagebox.showinfo("Tersimpan", f"Nota disimpan di:\n{jalur}", parent=self)

    def simpan_txt(self):
        jalur = filedialog.asksaveasfilename(parent=self, defaultextension=".txt", initialfile=self.nomor,
                                             filetypes=[("Teks", "*.txt")])
        if jalur:
            with open(jalur, "w", encoding="utf-8") as f:
                f.write(self.teks)
            messagebox.showinfo("Tersimpan", f"Nota disimpan di:\n{jalur}", parent=self)


# ----------------------------------------------------------------------
# APLIKASI UTAMA
# ----------------------------------------------------------------------
class AplikasiToko(ctk.CTk):
    def __init__(self):
        super().__init__()
        self.title(f"{NAMA_TOKO} - Toko & Kasir")
        self.geometry("1180x780")
        self.minsize(1140, 660)
        self.configure(fg_color=BG)

        self.db = Database()
        self.keranjang = {}            # produk_id -> jumlah
        self.cache_pil, self.cache_ctk = {}, {}
        self.kategori, self.produk, self.peta = [], [], {}
        self.kategori_aktif = None     # None = semua, 0 = tanpa kategori, selain itu id
        self.halaman_aktif = "katalog"
        self.kolom = 4
        self.var_urut = tk.StringVar(value="Terbaru")
        self.var_member = tk.IntVar(value=0)
        self.toast_widget = self.toast_job = self._job_resize = None

        self.muat_data()
        self.buat_header()
        self.area = ctk.CTkFrame(self, fg_color="transparent")
        self.area.pack(fill="both", expand=True)

        self.hal, self.segarkan = {}, {}
        self.buat_halaman_katalog()
        self.buat_halaman_keranjang()
        self.buat_halaman_riwayat()
        self.buat_halaman_produk()
        self.buat_halaman_kategori()
        self.tampilkan_halaman("katalog")

        self.bind("<Control-q>", lambda e: self.keluar())
        self.bind("<Control-k>", lambda e: self.buka_checkout())
        self.bind("<Control-n>", lambda e: self.tambah_produk())
        self.bind("<Configure>", self._saat_resize)
        self._t_touchpad = 0.0
        if GULIR_GLOBAL:
            self.bind_all("<MouseWheel>", self._roda_global, add="+")
            try:  # Tk 9: gerakan dua jari di touchpad
                self.bind_all("<TouchpadScroll>", self._sentuh_global, add="+")
            except tk.TclError:
                pass
        self.protocol("WM_DELETE_WINDOW", self.keluar)
        self.after(150, self.warnai_titlebar)

    # ------------------------------------------------------------- data
    def muat_data(self):
        self.kategori = self.db.daftar_kategori()
        self.produk = self.db.daftar_produk()
        self.peta = {p.id: p for p in self.produk}
        for pid in list(self.keranjang):
            p = self.peta.get(pid)
            if p is None or p.stok < 1:
                del self.keranjang[pid]
            else:
                self.keranjang[pid] = min(self.keranjang[pid], p.stok)

    def setelah_data_berubah(self):
        self.muat_data()
        self.segarkan[self.halaman_aktif]()
        self.perbarui_badge()

    def ambil_gambar(self, p, ukuran):
        kunci = (p.id, p.nama, p.gambar_path)
        if kunci not in self.cache_pil:
            self.cache_pil[kunci] = muat_gambar(p.nama, p.gambar_path)
        k2 = (kunci, ukuran)
        if k2 not in self.cache_ctk:
            self.cache_ctk[k2] = ctk.CTkImage(self.cache_pil[kunci], size=ukuran)
        return self.cache_ctk[k2]

    def simpan_gambar(self, sumber):
        os.makedirs(FOLDER_GAMBAR, exist_ok=True)
        ext = os.path.splitext(sumber)[1].lower() or ".png"
        nama = uuid.uuid4().hex[:12] + ext
        shutil.copy2(sumber, os.path.join(FOLDER_GAMBAR, nama))
        return os.path.join("gambar", nama)

    def item_keranjang(self):
        return [(self.peta[pid], jml) for pid, jml in self.keranjang.items() if pid in self.peta]

    def subtotal_keranjang(self):
        return sum(p.harga * j for p, j in self.item_keranjang())

    # ----------------------------------------------------------- header
    def buat_header(self):
        header = ctk.CTkFrame(self, fg_color=CARD, corner_radius=0, height=72)
        header.pack(fill="x")
        header.pack_propagate(False)
        ctk.CTkFrame(self, fg_color=LINE, height=1, corner_radius=0).pack(fill="x")

        merek = ctk.CTkFrame(header, fg_color="transparent", cursor="hand2")
        merek.pack(side="left", padx=(24, 28))
        logo = ctk.CTkLabel(merek, text=NAMA_TOKO[0], width=40, height=40, corner_radius=12,
                            fg_color=PRIMARY, text_color="white", font=font(20, True))
        logo.pack(side="left")
        teks = ctk.CTkLabel(merek, text=NAMA_TOKO, text_color=TEXT, font=font(22, True))
        teks.pack(side="left", padx=(10, 0))
        for w in (merek, logo, teks):
            w.bind("<Button-1>", lambda e: self.tampilkan_halaman("katalog"))

        # navigasi pill
        self.nav = {}
        wadah = ctk.CTkFrame(header, fg_color=("#F0F1F9", "#171923"), corner_radius=22)
        wadah.pack(side="left")
        for kunci, label in [("katalog", "Katalog"), ("keranjang", "Keranjang"), ("riwayat", "Riwayat Pesanan"),
                             ("produk", "Kelola Produk"), ("kategori", "Kategori")]:
            b = ctk.CTkButton(wadah, text=label, height=36, corner_radius=18, font=font(13, True),
                              width=len(label) * 8 + 22,
                              command=lambda k=kunci: self.tampilkan_halaman(k))
            b.pack(side="left", padx=3, pady=3)
            self.nav[kunci] = b

        # aksi kanan
        self.img_keranjang = ctk.CTkImage(light_image=ikon_keranjang("#5846D6"),
                                          dark_image=ikon_keranjang("#B1A7FF"), size=(26, 26))
        self.btn_ikon = ctk.CTkButton(header, text="", image=self.img_keranjang, width=46, height=46,
                                      corner_radius=14, fg_color=PRIMARY_SOFT,
                                      hover_color=("#E0DBFF", "#38346E"),
                                      command=lambda: self.tampilkan_halaman("keranjang"))
        self.btn_ikon.pack(side="right", padx=(8, 24))
        self.badge = ctk.CTkLabel(header, text="0", width=22, height=22, corner_radius=11, fg_color=ACCENT,
                                  text_color="white", font=font(11, True))
        tombol(header, "Keluar", self.keluar, "teks", width=64, height=36).pack(side="right", padx=(0, 4))
        tombol(header, "Tentang App", self.tentang, "teks", width=96, height=36).pack(side="right")
        self.btn_tema = tombol(header, "", self.ganti_tema, "lembut", width=76, height=36)
        self.btn_tema.pack(side="right", padx=8)
        self.perbarui_label_tema()

    def perbarui_badge(self):
        n = sum(self.keranjang.values())
        self.nav["keranjang"].configure(text=f"Keranjang ({n})" if n else "Keranjang")
        if n:
            self.badge.configure(text=str(n) if n < 100 else "99+", width=22 if n < 10 else 30)
            self.badge.place(in_=self.btn_ikon, relx=1.0, rely=0.0, x=-4, y=4, anchor="center")
            self.badge.lift()
        else:
            self.badge.place_forget()

    def kedip_badge(self):
        self.badge.configure(fg_color=PRIMARY)
        self.after(220, lambda: self.badge.configure(fg_color=ACCENT))

    def ganti_tema(self):
        ctk.set_appearance_mode("dark" if ctk.get_appearance_mode() == "Light" else "light")
        self.perbarui_label_tema()
        self.after(80, self.warnai_titlebar)

    def perbarui_label_tema(self):
        self.btn_tema.configure(text="Gelap" if ctk.get_appearance_mode() == "Light" else "Terang")

    def warnai_titlebar(self):
        """Warnai title bar Windows 11 agar menyatu dengan tema (diabaikan di OS lain)."""
        if os.name != "nt":
            return
        try:
            import ctypes
            self.update_idletasks()
            hwnd = ctypes.windll.user32.GetParent(self.winfo_id())
            gelap = ctk.get_appearance_mode() == "Dark"
            latar = _rgb("#1D1F2B" if gelap else "#FFFFFF")
            teks = _rgb("#EEF0FA" if gelap else "#1A1C2C")
            pak = lambda c: ctypes.c_int(c[0] | (c[1] << 8) | (c[2] << 16))
            dwm = ctypes.windll.dwmapi
            for attr, nilai in ((20, ctypes.c_int(1 if gelap else 0)), (35, pak(latar)), (36, pak(teks))):
                dwm.DwmSetWindowAttribute(hwnd, attr, ctypes.byref(nilai), 4)
        except Exception:
            pass

    # --------------------------------------------------------- navigasi
    def tampilkan_halaman(self, nama):
        for f in self.hal.values():
            f.pack_forget()
        self.halaman_aktif = nama
        self.muat_data()
        self.hal[nama].pack(fill="both", expand=True)
        self.segarkan[nama]()
        for k, b in self.nav.items():
            if k == nama:
                b.configure(fg_color=PRIMARY, hover_color=PRIMARY_HOVER, text_color="white")
            else:
                b.configure(fg_color="transparent", hover_color=PRIMARY_SOFT, text_color=MUTED)
        self.perbarui_badge()

    # ------------------------------------------------------ gulir trackpad / mouse
    def _panel_di_kursor(self, e):
        """Cari panel gulir yang ada di bawah kursor (bukan widget yang sedang fokus)."""
        try:
            w = self.winfo_containing(e.x_root, e.y_root)
        except (KeyError, tk.TclError):
            w = None
        if w is None and isinstance(e.widget, tk.Misc):
            w = e.widget
        g = self.grab_current()
        if g is not None and w is not None and w.winfo_toplevel() is not g.winfo_toplevel():
            return None
        peta = {}
        for p in list(PanelGulir.semua):
            try:
                peta[p] = p
                peta[p._parent_canvas] = p
                if getattr(p, "_scrollbar", None) is not None:
                    peta[p._scrollbar] = p
            except Exception:
                continue
        while w is not None:
            if isinstance(w, (ctk.CTkSlider, ctk.CTkTextbox)):
                return None
            if w in peta:
                return peta[w]
            w = getattr(w, "master", None)
        return None

    def _roda_global(self, e):
        if time.monotonic() - self._t_touchpad < 0.08:
            return
        panel = self._panel_di_kursor(e)
        if panel is not None and e.delta:
            panel.gulir(-e.delta * (1.0 if sys.platform.startswith("win") else 10))

    def _sentuh_global(self, e):
        self._t_touchpad = time.monotonic()
        dy = int(e.delta) & 0xFFFF
        if dy >= 0x8000:
            dy -= 0x10000
        panel = self._panel_di_kursor(e)
        if panel is not None and dy:
            panel.gulir(-dy)

    def _saat_resize(self, e):
        if e.widget is not self:
            return
        if self._job_resize:
            self.after_cancel(self._job_resize)
        self._job_resize = self.after(200, self._terapkan_resize)

    def _terapkan_resize(self):
        kol = max(2, min(6, (self.winfo_width() - 70) // 235))
        if kol != self.kolom:
            self.kolom = kol
            if self.halaman_aktif == "katalog":
                self.render_grid()

    # ================================================================
    # HALAMAN KATALOG
    # ================================================================
    def buat_halaman_katalog(self):
        h = PanelGulir(self.area, fg_color="transparent")
        self.hal["katalog"] = h
        self.segarkan["katalog"] = self.segarkan_katalog

        self.gambar_banner = ctk.CTkImage(buat_banner(), size=(980, 150))
        ctk.CTkLabel(h, text=f"   Promo Akhir Tahun\n   Diskon member {int(DISKON_MEMBER * 100)}% + gratis ongkir min. "
                             f"{format_rupiah(MIN_GRATIS_ONGKIR)}",
                     image=self.gambar_banner, compound="center", justify="left", text_color="white",
                     font=font(24, True)).pack(padx=10, pady=(16, 10), anchor="w")

        bar = ctk.CTkFrame(h, fg_color="transparent")
        bar.pack(fill="x", padx=10, pady=(0, 8))
        self.ent_cari = entry(bar, "Cari produk favoritmu...", height=42, corner_radius=21, fg_color=CARD)
        self.ent_cari.pack(side="left", fill="x", expand=True)
        self.ent_cari.bind("<KeyRelease>", lambda e: self.render_grid())
        ctk.CTkOptionMenu(bar, values=["Terbaru", "Terlaris", "Harga Terendah", "Harga Tertinggi"],
                          variable=self.var_urut, command=lambda v: self.render_grid(), width=170, height=42,
                          corner_radius=21, fg_color=PRIMARY, button_color=PRIMARY_HOVER,
                          button_hover_color=PRIMARY_HOVER, font=font(13), dropdown_fg_color=CARD,
                          dropdown_text_color=TEXT, dropdown_hover_color=PRIMARY_SOFT
                          ).pack(side="right", padx=(12, 0))

        self.baris_chip = ctk.CTkFrame(h, fg_color="transparent")
        self.baris_chip.pack(fill="x", padx=10, pady=(2, 6))
        self.grid_produk = ctk.CTkFrame(h, fg_color="transparent")
        self.grid_produk.pack(fill="x", padx=2, pady=4)

    def segarkan_katalog(self):
        for w in self.baris_chip.winfo_children():
            w.destroy()
        ada_tanpa = any(p.kategori_id is None for p in self.produk)
        pilihan = [("Semua", None)] + [(k["nama"], k["id"]) for k in self.kategori]
        if ada_tanpa:
            pilihan.append(("Tanpa Kategori", 0))
        if self.kategori_aktif not in [v for _, v in pilihan]:
            self.kategori_aktif = None
        for nama, nilai in pilihan:
            aktif = nilai == self.kategori_aktif
            b = ctk.CTkButton(self.baris_chip, text=nama, height=34, corner_radius=17, font=font(13, True),
                              width=len(nama) * 8 + 34,
                              command=lambda v=nilai: self.pilih_kategori(v))
            b.configure(fg_color=PRIMARY if aktif else CARD,
                        hover_color=PRIMARY_HOVER if aktif else PRIMARY_SOFT,
                        text_color="white" if aktif else TEXT,
                        border_width=0 if aktif else 1, border_color=LINE)
            b.pack(side="left", padx=(0, 8))
        self.render_grid()

    def pilih_kategori(self, nilai):
        self.kategori_aktif = nilai
        self.segarkan_katalog()

    def render_grid(self):
        posisi = self.hal["katalog"]._parent_canvas.yview()[0]
        for w in self.grid_produk.winfo_children():
            w.destroy()
        self.after(30, lambda: self.hal["katalog"]._parent_canvas.yview_moveto(posisi))
        for i in range(8):
            self.grid_produk.grid_columnconfigure(i, weight=1 if i < self.kolom else 0,
                                                  uniform="kolom" if i < self.kolom else "")
        kata = self.ent_cari.get().strip().lower()
        tampil = [p for p in self.produk if kata in p.nama.lower()
                  and (self.kategori_aktif is None
                       or (self.kategori_aktif == 0 and p.kategori_id is None)
                       or p.kategori_id == self.kategori_aktif)]
        urut = self.var_urut.get()
        if urut == "Terlaris":
            tampil.sort(key=lambda p: p.terjual, reverse=True)
        elif urut == "Harga Terendah":
            tampil.sort(key=lambda p: p.harga)
        elif urut == "Harga Tertinggi":
            tampil.sort(key=lambda p: p.harga, reverse=True)

        if not tampil:
            pesan = "Belum ada produk. Tambahkan lewat menu Kelola Produk." if not self.produk \
                else "Produk tidak ditemukan."
            ctk.CTkLabel(self.grid_produk, text=pesan, text_color=MUTED, font=font(16)
                         ).grid(pady=60, columnspan=self.kolom)
            return
        for n, p in enumerate(tampil):
            r, c = divmod(n, self.kolom)
            self.buat_kartu(p, r, c)

    def buat_kartu(self, p, baris, kol):
        k = ctk.CTkFrame(self.grid_produk, fg_color=CARD, corner_radius=16, border_width=2, border_color=LINE)
        k.grid(row=baris, column=kol, padx=8, pady=8, sticky="nsew")

        ctk.CTkLabel(k, text="", image=self.ambil_gambar(p, (204, 153))).pack(padx=10, pady=(10, 6))
        if p.diskon:
            ctk.CTkLabel(k, text=f"-{p.diskon}%", width=46, height=24, corner_radius=8, fg_color=ACCENT,
                         text_color="white", font=font(12, True)
                         ).place(relx=1.0, x=-20, y=20, anchor="ne")
        ctk.CTkLabel(k, text=p.kategori, height=22, corner_radius=8, fg_color=PRIMARY_SOFT,
                     text_color=PRIMARY_TEXT, font=font(10, True)
                     ).place(x=20, y=20, anchor="nw")

        ctk.CTkLabel(k, text=p.nama, wraplength=190, justify="left", anchor="w", height=40,
                     font=font(13, True), text_color=TEXT).pack(fill="x", padx=14)
        harga = ctk.CTkFrame(k, fg_color="transparent")
        harga.pack(fill="x", padx=14)
        ctk.CTkLabel(harga, text=format_rupiah(p.harga), text_color=PRIMARY_TEXT, font=font(16, True)
                     ).pack(side="left")
        if p.diskon:
            ctk.CTkLabel(harga, text=format_rupiah(p.harga_asli), text_color=MUTED,
                         font=font(11, overstrike=True)).pack(side="left", padx=(6, 0))

        info = ctk.CTkFrame(k, fg_color="transparent")
        info.pack(fill="x", padx=14, pady=(2, 8))
        ctk.CTkLabel(info, text=f"★ {p.rating:.1f}  |  Terjual {format_terjual(p.terjual)}", text_color=MUTED,
                     font=font(11)).pack(side="left")
        chip_stok(info, p.stok).pack(side="right")

        di_keranjang = self.keranjang.get(p.id, 0)
        habis = p.stok - di_keranjang <= 0
        tombol(k, "Stok habis" if p.stok <= 0 else ("Maks. di keranjang" if habis else "+ Keranjang"),
               lambda prod=p: self.tambah_ke_keranjang(prod), height=38,
               state="disabled" if habis else "normal", fg_color=("#D9DBE8", "#2C2F42") if habis else PRIMARY,
               ).pack(fill="x", padx=14, pady=(0, 14))
        self.pasang_hover(k)

    def pasang_hover(self, k):
        def masuk(_):
            k.configure(border_color=PRIMARY)

        def keluar(_):
            x, y = k.winfo_pointerxy()
            w = k.winfo_containing(x, y)
            if w is not None and str(w).startswith(str(k)):
                return
            k.configure(border_color=LINE)
        k.bind("<Enter>", masuk, add="+")
        k.bind("<Leave>", keluar, add="+")

    # ================================================================
    # HALAMAN KERANJANG
    # ================================================================
    def buat_halaman_keranjang(self):
        h = ctk.CTkFrame(self.area, fg_color="transparent")
        self.hal["keranjang"] = h
        self.segarkan["keranjang"] = self.segarkan_keranjang

        judul_halaman(h, "Keranjang Belanja", "Atur jumlah barang sebelum checkout"
                      ).pack(anchor="w", padx=28, pady=(20, 10))
        isi = ctk.CTkFrame(h, fg_color="transparent")
        isi.pack(fill="both", expand=True, padx=22, pady=(0, 18))
        isi.grid_columnconfigure(0, weight=1)
        isi.grid_columnconfigure(1, minsize=340)
        isi.grid_rowconfigure(0, weight=1)

        self.daftar_item = PanelGulir(isi, fg_color="transparent")
        self.daftar_item.grid(row=0, column=0, sticky="nsew")

        ringkas = kartu(isi)
        ringkas.grid(row=0, column=1, sticky="new", padx=(14, 6), pady=4)
        ctk.CTkLabel(ringkas, text="Ringkasan Belanja", font=font(17, True), text_color=TEXT
                     ).pack(anchor="w", padx=20, pady=(18, 6))
        ctk.CTkSwitch(ringkas, text="Saya member (diskon 5%)", variable=self.var_member,
                      command=self.segarkan_keranjang, progress_color=PRIMARY, text_color=TEXT,
                      font=font(13)).pack(anchor="w", padx=20, pady=(4, 10))
        grid = ctk.CTkFrame(ringkas, fg_color="transparent")
        grid.pack(fill="x", padx=20)
        grid.grid_columnconfigure(1, weight=1)
        self.sum = {}
        for r, (kunci, teks) in enumerate([("subtotal", "Subtotal"), ("diskon", "Diskon member"),
                                           ("ppn", f"PPN {int(PPN * 100)}%"), ("ongkir", "Ongkir")]):
            ctk.CTkLabel(grid, text=teks, text_color=MUTED, font=font(13)).grid(row=r, column=0, sticky="w", pady=3)
            self.sum[kunci] = ctk.CTkLabel(grid, text="", text_color=TEXT, font=font(13, True))
            self.sum[kunci].grid(row=r, column=1, sticky="e", pady=3)
        ctk.CTkFrame(ringkas, fg_color=LINE, height=1).pack(fill="x", padx=20, pady=12)
        baris_total = ctk.CTkFrame(ringkas, fg_color="transparent")
        baris_total.pack(fill="x", padx=20)
        ctk.CTkLabel(baris_total, text="Total", text_color=TEXT, font=font(15, True)).pack(side="left")
        self.lbl_total = ctk.CTkLabel(baris_total, text="", text_color=PRIMARY_TEXT, font=font(24, True))
        self.lbl_total.pack(side="right")
        self.lbl_info = ctk.CTkLabel(ringkas, text="", text_color=MUTED, font=font(12), wraplength=290,
                                     justify="left")
        self.lbl_info.pack(anchor="w", padx=20, pady=(8, 12))
        tombol(ringkas, "Checkout", self.buka_checkout, height=48, font=font(15, True)
               ).pack(fill="x", padx=20)
        tombol(ringkas, "Lanjut belanja", lambda: self.tampilkan_halaman("katalog"), "lembut"
               ).pack(fill="x", padx=20, pady=(8, 0))
        tombol(ringkas, "Kosongkan keranjang", self.kosongkan_keranjang, "teks", height=32
               ).pack(pady=(6, 14))

    def segarkan_keranjang(self):
        for w in self.daftar_item.winfo_children():
            w.destroy()
        items = self.item_keranjang()
        if not items:
            kosong = kartu(self.daftar_item)
            kosong.pack(fill="x", padx=4, pady=6)
            ctk.CTkLabel(kosong, text="Keranjang masih kosong", text_color=TEXT, font=font(18, True)
                         ).pack(pady=(44, 4))
            ctk.CTkLabel(kosong, text="Yuk, pilih produk di katalog!", text_color=MUTED, font=font(13)
                         ).pack()
            tombol(kosong, "Ke katalog", lambda: self.tampilkan_halaman("katalog"), width=160
                   ).pack(pady=(14, 44))

        for p, jml in items:
            b = kartu(self.daftar_item)
            b.pack(fill="x", pady=6, padx=4)
            b.grid_columnconfigure(1, weight=1)
            ctk.CTkLabel(b, text="", image=self.ambil_gambar(p, (84, 63))).grid(row=0, column=0, padx=14, pady=12)

            info = ctk.CTkFrame(b, fg_color="transparent")
            info.grid(row=0, column=1, sticky="w")
            ctk.CTkLabel(info, text=p.nama, text_color=TEXT, font=font(14, True), anchor="w").pack(anchor="w")
            ctk.CTkLabel(info, text=f"{format_rupiah(p.harga)}  |  {p.kategori}", text_color=MUTED,
                         font=font(12), anchor="w").pack(anchor="w")
            ctk.CTkLabel(info, text=f"Stok tersedia {p.stok}", text_color=MUTED, font=font(11)
                         ).pack(anchor="w")

            stepper = ctk.CTkFrame(b, fg_color=("#F0F1F9", "#171923"), corner_radius=10)
            stepper.grid(row=0, column=2, padx=10)
            tombol(stepper, "−", lambda pid=p.id: self.ubah_jumlah(pid, -1), "teks", width=32, height=32,
                   font=font(16, True), text_color=TEXT).pack(side="left", padx=2, pady=2)
            ctk.CTkLabel(stepper, text=str(jml), width=34, text_color=TEXT, font=font(14, True)).pack(side="left")
            tombol(stepper, "+", lambda pid=p.id: self.ubah_jumlah(pid, 1), "teks", width=32, height=32,
                   font=font(16, True), text_color=TEXT).pack(side="left", padx=2, pady=2)

            ctk.CTkLabel(b, text=format_rupiah(p.harga * jml), width=120, anchor="e", text_color=PRIMARY_TEXT,
                         font=font(15, True)).grid(row=0, column=3, padx=8)
            tombol(b, "Hapus", lambda pid=p.id: self.hapus_item(pid), "bahaya", width=64, height=32
                   ).grid(row=0, column=4, padx=(0, 14))

        sub = self.subtotal_keranjang()
        h = hitung_total(sub, bool(self.var_member.get()))
        self.sum["subtotal"].configure(text=format_rupiah(h["subtotal"]))
        self.sum["diskon"].configure(text="-" + format_rupiah(h["diskon"]) if h["diskon"] else "-")
        self.sum["ppn"].configure(text=format_rupiah(h["ppn"]))
        self.sum["ongkir"].configure(text="GRATIS" if h["ongkir"] == 0 else format_rupiah(h["ongkir"]))
        self.lbl_total.configure(text=format_rupiah(h["total"]))
        if sub == 0:
            self.lbl_info.configure(text="")
        elif sub >= MIN_GRATIS_ONGKIR:
            self.lbl_info.configure(text="Selamat, kamu dapat gratis ongkir!", text_color=SUKSES)
        else:
            self.lbl_info.configure(text=f"Belanja {format_rupiah(MIN_GRATIS_ONGKIR - sub)} lagi untuk gratis ongkir.",
                                    text_color=MUTED)
        self.perbarui_badge()

    def tambah_ke_keranjang(self, p):
        if self.keranjang.get(p.id, 0) + 1 > p.stok:
            return self.toast(f"Stok {p.nama} tidak cukup")
        self.keranjang[p.id] = self.keranjang.get(p.id, 0) + 1
        self.perbarui_badge()
        self.kedip_badge()
        self.render_grid()
        self.toast(f"{p.nama} ditambahkan ke keranjang")

    def ubah_jumlah(self, pid, delta):
        p = self.peta.get(pid)
        if p is None or pid not in self.keranjang:
            return
        baru = self.keranjang[pid] + delta
        if baru > p.stok:
            return self.toast("Jumlah melebihi stok tersedia")
        if baru < 1:
            del self.keranjang[pid]
        else:
            self.keranjang[pid] = baru
        self.segarkan_keranjang()

    def hapus_item(self, pid):
        self.keranjang.pop(pid, None)
        self.segarkan_keranjang()

    def kosongkan_keranjang(self):
        if self.keranjang and messagebox.askyesno("Kosongkan keranjang", "Hapus semua item di keranjang?"):
            self.keranjang.clear()
            self.segarkan_keranjang()

    # ---------------------------------------------------------- checkout
    def buka_checkout(self):
        if not self.keranjang:
            messagebox.showwarning("Keranjang kosong", "Tambahkan produk terlebih dahulu.")
            return self.tampilkan_halaman("katalog")
        dialog = DialogCheckout(self, self.subtotal_keranjang(), self.var_member.get())
        self.wait_window(dialog)
        if dialog.hasil is None:
            return
        data = dialog.hasil
        h = hitung_total(self.subtotal_keranjang(), data["member"])
        nomor = datetime.now().strftime("INV-%Y%m%d-%H%M%S")
        info = {"nomor": nomor, "waktu": datetime.now().isoformat(timespec="seconds"),
                "pembeli": data["nama"], "alamat": data["alamat"], "metode": data["metode"].value,
                "member": int(data["member"]), **{k: h[k] for k in
                                                  ("subtotal", "diskon", "ppn", "ongkir", "pembulatan", "total")}}
        try:
            tid = self.db.simpan_transaksi(info, [(p.id, p.nama, p.harga, j) for p, j in self.item_keranjang()])
        except ValueError as e:
            messagebox.showerror("Stok tidak cukup", f"{e}\nSilakan sesuaikan jumlah di keranjang.")
            return self.setelah_data_berubah()
        self.keranjang.clear()
        self.var_member.set(0)
        self.muat_data()
        trx, items = self.db.ambil_transaksi(tid)
        self.tampilkan_halaman("katalog")
        self.toast(f"Pesanan {nomor} berhasil dibuat")
        self.wait_window(DialogNota(self, trx, items))

    # ================================================================
    # HALAMAN RIWAYAT
    # ================================================================
    def buat_halaman_riwayat(self):
        h = ctk.CTkFrame(self.area, fg_color="transparent")
        self.hal["riwayat"] = h
        self.segarkan["riwayat"] = self.segarkan_riwayat

        atas = ctk.CTkFrame(h, fg_color="transparent")
        atas.pack(fill="x", padx=28, pady=(20, 10))
        judul_halaman(atas, "Riwayat Pesanan", "Semua pesanan yang pernah dibuat").pack(side="left")
        tombol(atas, "Ekspor CSV", self.ekspor_csv, "lembut", width=120).pack(side="right")

        self.stat = {}
        stat = ctk.CTkFrame(h, fg_color="transparent")
        stat.pack(fill="x", padx=22)
        stat.grid_columnconfigure((0, 1, 2), weight=1, uniform="s")
        for i, (kunci, teks) in enumerate([("trx", "Total pesanan"), ("omzet", "Pendapatan"),
                                           ("qty", "Barang terjual")]):
            k = kartu(stat)
            k.grid(row=0, column=i, padx=6, sticky="ew")
            ctk.CTkLabel(k, text=teks, text_color=MUTED, font=font(12, True)).pack(anchor="w", padx=18, pady=(14, 0))
            self.stat[kunci] = ctk.CTkLabel(k, text="0", text_color=PRIMARY_TEXT, font=font(24, True))
            self.stat[kunci].pack(anchor="w", padx=18, pady=(0, 14))

        bar = ctk.CTkFrame(h, fg_color="transparent")
        bar.pack(fill="x", padx=28, pady=(14, 6))
        self.cari_riwayat = entry(bar, "Cari nomor nota atau nama pembeli...", fg_color=CARD)
        self.cari_riwayat.pack(side="left", fill="x", expand=True)
        self.cari_riwayat.bind("<KeyRelease>", lambda e: self.segarkan_riwayat())
        self.var_periode = tk.StringVar(value="Semua waktu")
        ctk.CTkOptionMenu(bar, values=["Semua waktu", "Hari ini", "7 hari terakhir", "30 hari terakhir"],
                          variable=self.var_periode, command=lambda v: self.segarkan_riwayat(), width=170,
                          height=40, corner_radius=10, fg_color=PRIMARY, button_color=PRIMARY_HOVER,
                          button_hover_color=PRIMARY_HOVER, font=font(13), dropdown_fg_color=CARD,
                          dropdown_text_color=TEXT, dropdown_hover_color=PRIMARY_SOFT
                          ).pack(side="right", padx=(12, 0))

        kepala = ctk.CTkFrame(h, fg_color="transparent")
        kepala.pack(fill="x", padx=34, pady=(6, 0))
        self._kolom_riwayat(kepala)
        for c, teks in [(0, "Waktu"), (1, "No. Pesanan"), (2, "Pelanggan"), (3, "Pembayaran"),
                        (4, "Total"), (5, "Status"), (6, "Aksi")]:
            ctk.CTkLabel(kepala, text=teks, text_color=MUTED, font=font(12, True)
                         ).grid(row=0, column=c, sticky="e" if c in (4, 6) else "w", padx=4)
        self.daftar_riwayat = PanelGulir(h, fg_color="transparent")
        self.daftar_riwayat.pack(fill="both", expand=True, padx=22, pady=(4, 14))
        self.riwayat_tampil = []

    @staticmethod
    def _kolom_riwayat(f):
        f.grid_columnconfigure(1, weight=1, minsize=170)
        for c, m in [(0, 130), (2, 150), (3, 160), (4, 120), (5, 90), (6, 176)]:
            f.grid_columnconfigure(c, minsize=m)

    def _riwayat_terfilter(self):
        kata = self.cari_riwayat.get().strip().lower()
        periode = self.var_periode.get()
        batas = None
        sekarang = datetime.now()
        if periode == "Hari ini":
            batas = sekarang.replace(hour=0, minute=0, second=0, microsecond=0)
        elif periode == "7 hari terakhir":
            batas = sekarang - timedelta(days=7)
        elif periode == "30 hari terakhir":
            batas = sekarang - timedelta(days=30)
        hasil = []
        for t in self.db.daftar_transaksi():
            if kata and kata not in t["nomor"].lower() and kata not in t["pembeli"].lower():
                continue
            if batas and datetime.fromisoformat(t["waktu"]) < batas:
                continue
            hasil.append(t)
        return hasil

    def segarkan_riwayat(self):
        for w in self.daftar_riwayat.winfo_children():
            w.destroy()
        self.riwayat_tampil = self._riwayat_terfilter()
        data = self.riwayat_tampil
        self.stat["trx"].configure(text=angka(len(data)))
        self.stat["omzet"].configure(text=format_rupiah(sum(t["total"] for t in data)))
        self.stat["qty"].configure(text=angka(sum(t["qty"] for t in data)))

        if not data:
            ctk.CTkLabel(self.daftar_riwayat, text="Belum ada transaksi.", text_color=MUTED, font=font(15)
                         ).pack(pady=60)
        for t in data:
            b = kartu(self.daftar_riwayat)
            b.pack(fill="x", pady=4, padx=4)
            self._kolom_riwayat(b)
            wkt = datetime.fromisoformat(t["waktu"])
            w = ctk.CTkFrame(b, fg_color="transparent")
            w.grid(row=0, column=0, sticky="w", padx=(14, 4), pady=12)
            ctk.CTkLabel(w, text=wkt.strftime("%d/%m/%Y"), text_color=TEXT, font=font(13, True)).pack(anchor="w")
            ctk.CTkLabel(w, text=wkt.strftime("%H:%M"), text_color=MUTED, font=font(11)).pack(anchor="w")
            ctk.CTkLabel(b, text=t["nomor"], text_color=TEXT, font=font(13, True), anchor="w"
                         ).grid(row=0, column=1, sticky="w", padx=4)
            ctk.CTkLabel(b, text=t["pembeli"], text_color=TEXT, font=font(13), anchor="w"
                         ).grid(row=0, column=2, sticky="w", padx=4)
            ctk.CTkLabel(b, text=t["metode"].replace("Bayar di Tempat ", ""), text_color=MUTED, font=font(12),
                         anchor="w").grid(row=0, column=3, sticky="w", padx=4)
            ctk.CTkLabel(b, text=format_rupiah(t["total"]), text_color=PRIMARY_TEXT, font=font(14, True),
                         anchor="e").grid(row=0, column=4, sticky="e", padx=4)
            ctk.CTkLabel(b, text="Selesai", width=64, height=24, corner_radius=8,
                         fg_color=("#DDF7EE", "#173A30"), text_color=SUKSES, font=font(11, True)
                         ).grid(row=0, column=5, sticky="w", padx=4)
            aksi = ctk.CTkFrame(b, fg_color="transparent")
            aksi.grid(row=0, column=6, sticky="e", padx=(4, 12))
            tombol(aksi, "Nota", lambda tid=t["id"]: self.lihat_nota(tid), "lembut", width=56, height=32
                   ).pack(side="left", padx=3)
            tombol(aksi, "Hapus", lambda tid=t["id"]: self.hapus_transaksi(tid), "bahaya", width=64, height=32
                   ).pack(side="left")

    def lihat_nota(self, tid):
        trx, items = self.db.ambil_transaksi(tid)
        DialogNota(self, trx, items)

    def hapus_transaksi(self, tid):
        if messagebox.askyesno("Hapus riwayat", "Hapus transaksi ini dari riwayat?\n(Stok barang tidak dikembalikan.)"):
            self.db.hapus_transaksi(tid)
            self.segarkan_riwayat()

    def ekspor_csv(self):
        if not self.riwayat_tampil:
            return messagebox.showinfo("Ekspor", "Tidak ada data untuk diekspor.")
        jalur = filedialog.asksaveasfilename(defaultextension=".csv", initialfile="riwayat_penjualan",
                                             filetypes=[("CSV", "*.csv")])
        if not jalur:
            return
        with open(jalur, "w", newline="", encoding="utf-8-sig") as f:
            w = csv.writer(f, delimiter=";")
            w.writerow(["Nomor", "Waktu", "Pembeli", "Metode", "Jumlah Barang", "Subtotal", "Diskon", "PPN",
                        "Ongkir", "Total"])
            for t in self.riwayat_tampil:
                w.writerow([t["nomor"], t["waktu"], t["pembeli"], t["metode"], t["qty"], t["subtotal"],
                            t["diskon"], t["ppn"], t["ongkir"], t["total"]])
        self.toast("Riwayat berhasil diekspor")

    # ================================================================
    # HALAMAN KELOLA PRODUK (CRUD)
    # ================================================================
    def buat_halaman_produk(self):
        h = ctk.CTkFrame(self.area, fg_color="transparent")
        self.hal["produk"] = h
        self.segarkan["produk"] = self.segarkan_produk

        atas = ctk.CTkFrame(h, fg_color="transparent")
        atas.pack(fill="x", padx=28, pady=(20, 10))
        judul_halaman(atas, "Kelola Produk", "Tambah, ubah, atau hapus produk beserta foto dan stoknya"
                      ).pack(side="left")
        tombol(atas, "+ Tambah Produk", self.tambah_produk, width=160, height=42).pack(side="right")

        bar = ctk.CTkFrame(h, fg_color="transparent")
        bar.pack(fill="x", padx=28, pady=(0, 8))
        self.cari_produk = entry(bar, "Cari produk...", fg_color=CARD)
        self.cari_produk.pack(side="left", fill="x", expand=True)
        self.cari_produk.bind("<KeyRelease>", lambda e: self.segarkan_produk())
        self.var_filter_kat = tk.StringVar(value="Semua kategori")
        self.opt_filter_kat = ctk.CTkOptionMenu(
            bar, values=["Semua kategori"], variable=self.var_filter_kat,
            command=lambda v: self.segarkan_produk(), width=190, height=40, corner_radius=10, fg_color=PRIMARY,
            button_color=PRIMARY_HOVER, button_hover_color=PRIMARY_HOVER, font=font(13),
            dropdown_fg_color=CARD, dropdown_text_color=TEXT, dropdown_hover_color=PRIMARY_SOFT)
        self.opt_filter_kat.pack(side="right", padx=(12, 0))

        kepala = ctk.CTkFrame(h, fg_color="transparent")
        kepala.pack(fill="x", padx=34)
        self._kolom_tabel(kepala)
        for c, teks in [(1, "Produk"), (2, "Harga"), (3, "Stok"), (4, "Rating"), (5, "Terjual"), (6, "Aksi")]:
            ctk.CTkLabel(kepala, text=teks, text_color=MUTED, font=font(12, True)
                         ).grid(row=0, column=c, sticky="w" if c < 6 else "e", padx=4)
        self.daftar_produk = PanelGulir(h, fg_color="transparent")
        self.daftar_produk.pack(fill="both", expand=True, padx=22, pady=(4, 14))

    @staticmethod
    def _kolom_tabel(f):
        f.grid_columnconfigure(0, minsize=76)
        f.grid_columnconfigure(1, weight=1)
        for c, m in [(2, 130), (3, 80), (4, 70), (5, 80), (6, 150)]:
            f.grid_columnconfigure(c, minsize=m)

    def segarkan_produk(self):
        nama_kat = ["Semua kategori"] + [k["nama"] for k in self.kategori] + ["Tanpa Kategori"]
        self.opt_filter_kat.configure(values=nama_kat)
        if self.var_filter_kat.get() not in nama_kat:
            self.var_filter_kat.set("Semua kategori")

        for w in self.daftar_produk.winfo_children():
            w.destroy()
        kata = self.cari_produk.get().strip().lower()
        fk = self.var_filter_kat.get()
        data = [p for p in self.produk if kata in p.nama.lower()
                and (fk == "Semua kategori" or p.kategori == fk)]
        if not data:
            ctk.CTkLabel(self.daftar_produk, text="Belum ada produk. Klik \"+ Tambah Produk\".",
                         text_color=MUTED, font=font(15)).pack(pady=60)
        for p in data:
            b = kartu(self.daftar_produk)
            b.pack(fill="x", pady=4, padx=4)
            self._kolom_tabel(b)
            ctk.CTkLabel(b, text="", image=self.ambil_gambar(p, (56, 42))).grid(row=0, column=0, padx=10, pady=10)
            nm = ctk.CTkFrame(b, fg_color="transparent")
            nm.grid(row=0, column=1, sticky="w", padx=4)
            ctk.CTkLabel(nm, text=p.nama, text_color=TEXT, font=font(13, True), anchor="w").pack(anchor="w")
            ctk.CTkLabel(nm, text=p.kategori, text_color=PRIMARY_TEXT, font=font(11, True), anchor="w"
                         ).pack(anchor="w")
            hg = ctk.CTkFrame(b, fg_color="transparent")
            hg.grid(row=0, column=2, sticky="w", padx=4)
            ctk.CTkLabel(hg, text=format_rupiah(p.harga), text_color=TEXT, font=font(13, True)).pack(anchor="w")
            if p.diskon:
                ctk.CTkLabel(hg, text=f"diskon {p.diskon}%", text_color=ACCENT, font=font(11, True)
                             ).pack(anchor="w")
            chip_stok(b, p.stok).grid(row=0, column=3, sticky="w", padx=4)
            ctk.CTkLabel(b, text=f"★ {p.rating:.1f}", text_color=MUTED, font=font(12)
                         ).grid(row=0, column=4, sticky="w", padx=4)
            ctk.CTkLabel(b, text=format_terjual(p.terjual), text_color=MUTED, font=font(12)
                         ).grid(row=0, column=5, sticky="w", padx=4)
            aksi = ctk.CTkFrame(b, fg_color="transparent")
            aksi.grid(row=0, column=6, sticky="e", padx=(4, 12))
            tombol(aksi, "Edit", lambda prod=p: self.edit_produk(prod), "lembut", width=62, height=32
                   ).pack(side="left", padx=3)
            tombol(aksi, "Hapus", lambda prod=p: self.hapus_produk(prod), "bahaya", width=64, height=32
                   ).pack(side="left")

    def tambah_produk(self):
        self._form_produk(None)

    def edit_produk(self, p):
        self._form_produk(p)

    def _form_produk(self, p):
        dlg = DialogProduk(self, self.kategori, p)
        self.wait_window(dlg)
        d = dlg.hasil
        if d is None:
            return self.setelah_data_berubah()
        gambar_baru = d.pop("gambar_baru")
        if gambar_baru:
            d["gambar_path"] = self.simpan_gambar(gambar_baru)
        self.db.simpan_produk(d, p.id if p else None)
        self.setelah_data_berubah()
        self.toast(f"Produk {d['nama']} {'diperbarui' if p else 'ditambahkan'}")

    def hapus_produk(self, p):
        if messagebox.askyesno("Hapus produk", f"Hapus \"{p.nama}\" dari katalog?\n"
                                               "Riwayat penjualan tetap tersimpan."):
            self.db.hapus_produk(p.id)
            self.keranjang.pop(p.id, None)
            self.setelah_data_berubah()
            self.toast(f"Produk {p.nama} dihapus")

    # ================================================================
    # HALAMAN KATEGORI (CRUD)
    # ================================================================
    def buat_halaman_kategori(self):
        h = ctk.CTkFrame(self.area, fg_color="transparent")
        self.hal["kategori"] = h
        self.segarkan["kategori"] = self.segarkan_kategori

        atas = ctk.CTkFrame(h, fg_color="transparent")
        atas.pack(fill="x", padx=28, pady=(20, 10))
        judul_halaman(atas, "Kategori Produk", "Tambah atau ganti kategori kapan saja; katalog ikut berubah"
                      ).pack(side="left")
        tombol(atas, "+ Tambah Kategori", self.tambah_kategori, width=170, height=42).pack(side="right")

        bar = ctk.CTkFrame(h, fg_color="transparent")
        bar.pack(fill="x", padx=28, pady=(0, 8))
        self.cari_kategori = entry(bar, "Cari kategori...", fg_color=CARD)
        self.cari_kategori.pack(side="left", fill="x", expand=True)
        self.cari_kategori.bind("<KeyRelease>", lambda e: self.segarkan_kategori())

        self.daftar_kategori = PanelGulir(h, fg_color="transparent")
        self.daftar_kategori.pack(fill="both", expand=True, padx=22, pady=(0, 14))

    def segarkan_kategori(self):
        for w in self.daftar_kategori.winfo_children():
            w.destroy()
        kata = self.cari_kategori.get().strip().lower()
        data = [k for k in self.kategori if kata in k["nama"].lower()]
        if not data:
            pesan = "Belum ada kategori. Klik \"+ Tambah Kategori\"." if not self.kategori \
                else "Kategori tidak ditemukan."
            ctk.CTkLabel(self.daftar_kategori, text=pesan, text_color=MUTED, font=font(15)).pack(pady=50)
        for k in data:
            b = kartu(self.daftar_kategori)
            b.pack(fill="x", pady=4, padx=6)
            b.grid_columnconfigure(1, weight=1)
            ctk.CTkLabel(b, text=k["nama"][0].upper(), width=40, height=40, corner_radius=12,
                         fg_color=PRIMARY_SOFT, text_color=PRIMARY_TEXT, font=font(16, True)
                         ).grid(row=0, column=0, padx=14, pady=12)
            info = ctk.CTkFrame(b, fg_color="transparent")
            info.grid(row=0, column=1, sticky="w")
            ctk.CTkLabel(info, text=k["nama"], text_color=TEXT, font=font(14, True)).pack(anchor="w")
            ctk.CTkLabel(info, text=f"{k['jumlah']} produk", text_color=MUTED, font=font(12)).pack(anchor="w")
            tombol(b, "Ganti nama", lambda kk=k: self.ganti_nama_kategori(kk), "lembut", width=100, height=32
                   ).grid(row=0, column=2, padx=4)
            tombol(b, "Hapus", lambda kk=k: self.hapus_kategori(kk), "bahaya", width=64, height=32
                   ).grid(row=0, column=3, padx=(0, 14))

    def tambah_kategori(self):
        dlg = DialogKategori(self, "Kategori Baru", [k["nama"] for k in self.kategori])
        self.wait_window(dlg)
        nama = dlg.hasil
        if not nama:
            return
        try:
            self.db.tambah_kategori(nama)
        except sqlite3.IntegrityError:
            return messagebox.showwarning("Kategori sudah ada", f"Kategori \"{nama}\" sudah ada.")
        except Exception as e:
            return messagebox.showerror("Gagal menambah kategori", str(e))
        self.setelah_data_berubah()
        self.toast(f"Kategori {nama} ditambahkan")

    def ganti_nama_kategori(self, k):
        dlg = DialogKategori(self, "Ganti Nama", [x["nama"] for x in self.kategori], awal=k["nama"])
        self.wait_window(dlg)
        nama = dlg.hasil
        if not nama or nama == k["nama"]:
            return
        try:
            self.db.ubah_kategori(k["id"], nama)
        except sqlite3.IntegrityError:
            return messagebox.showwarning("Kategori sudah ada", f"Kategori \"{nama}\" sudah ada.")
        self.setelah_data_berubah()
        self.toast("Nama kategori diperbarui")

    def hapus_kategori(self, k):
        catatan = (f"\n{k['jumlah']} produk di dalamnya akan menjadi \"Tanpa Kategori\"."
                   if k["jumlah"] else "")
        if messagebox.askyesno("Hapus kategori", f"Hapus kategori \"{k['nama']}\"?{catatan}"):
            self.db.hapus_kategori(k["id"])
            self.setelah_data_berubah()
            self.toast(f"Kategori {k['nama']} dihapus")

    # ================================================================
    # LAIN-LAIN
    # ================================================================
    def toast(self, teks):
        if self.toast_widget is not None:
            self.toast_widget.destroy()
        if self.toast_job is not None:
            self.after_cancel(self.toast_job)
        self.toast_widget = ctk.CTkLabel(
            self, text=teks, height=42, width=len(teks) * 8 + 56, corner_radius=21,
            fg_color=("#1A1C2C", "#EEF0FA"), text_color=("white", "#1A1C2C"), font=font(13, True))
        self.toast_widget.place(relx=0.5, rely=0.94, anchor="center")
        self.toast_job = self.after(2200, self._hapus_toast)

    def _hapus_toast(self):
        if self.toast_widget is not None:
            self.toast_widget.destroy()
            self.toast_widget = None

    def tentang(self):
        messagebox.showinfo(
            "Tentang App",
            "App UTS Kelompok 3\n\n"
            "Aplikasi ini versi 1 untuk memenuhi tugas UTS, "
            "dan akan dikembangkan lebih lanjut di tugas berikutnya.")

    def keluar(self):
        if messagebox.askyesno("Keluar", "Yakin ingin menutup aplikasi?"):
            self.db.con.close()
            self.destroy()


if __name__ == "__main__":
    ctk.set_appearance_mode("light")
    ctk.set_default_color_theme("blue")
    AplikasiToko().mainloop()
