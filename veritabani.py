import sqlite3
import hashlib
from datetime import datetime

DB_ADI = "veritabani.db"

def veritabani_hazirla():
    conn = sqlite3.connect(DB_ADI)
    cursor = conn.cursor()
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS islenen_ilanlar (
            ilan_hash TEXT PRIMARY KEY,
            kaynak TEXT NOT NULL,
            kurum TEXT,
            baslik TEXT,
            durum TEXT,
            uygunluk_skoru INTEGER,
            tarih TEXT
        )
    """)
    conn.commit()
    conn.close()

def hash_olustur(kaynak: str, kurum: str, baslik: str, link: str = "") -> str:
    ham_metin = f"{kaynak.strip().lower()}|{kurum.strip().lower()}|{baslik.strip().lower()}|{link.strip()}"
    return hashlib.sha256(ham_metin.encode("utf-8")).hexdigest()

def ilan_daha_once_islendi_mi(ilan_hash: str) -> bool:
    conn = sqlite3.connect(DB_ADI)
    cursor = conn.cursor()
    cursor.execute("SELECT 1 FROM islenen_ilanlar WHERE ilan_hash = ?", (ilan_hash,))
    sonuc = cursor.fetchone()
    conn.close()
    return sonuc is not None

def ilan_kaydet(ilan_hash: str, kaynak: str, kurum: str, baslik: str, durum: str, skor: int = 0):
    conn = sqlite3.connect(DB_ADI)
    cursor = conn.cursor()
    simdi = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    cursor.execute("""
        INSERT OR IGNORE INTO islenen_ilanlar (ilan_hash, kaynak, kurum, baslik, durum, uygunluk_skoru, tarih)
        VALUES (?, ?, ?, ?, ?, ?, ?)
    """, (ilan_hash, kaynak, kurum, baslik, durum, skor, simdi))
    conn.commit()
    conn.close()

if __name__ == "__main__":
    veritabani_hazirla()
    print("✅ Veritabanı başarıyla hazırlandı: veritabani.db")