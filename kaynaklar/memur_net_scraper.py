import urllib.parse
import xml.etree.ElementTree as ET
import requests
from bs4 import BeautifulSoup
from analiz_motoru import basliktan_elenir_mi, turkce_kucuk

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/124.0.0.0 Safari/537.36"
}

def memurlar_net_ilanlari_getir(incelenmis_anahtarlar: set = None) -> list[dict]:
    incelenmis_anahtarlar = incelenmis_anahtarlar or set()
    bulunanlar = []

    rss_urlleri = [
        "https://www.memurlar.net/xml/rss/ilanlar.xml",
        "https://www.memurlar.net/xml/rss/son-dakika.xml"
    ]

    print("📢 Memurlar.net & Kamu Portalları RSS Akışı taranıyor...")

    for rss_url in rss_urlleri:
        try:
            r = requests.get(rss_url, headers=HEADERS, timeout=12)
            if r.status_code != 200:
                continue

            root = ET.fromstring(r.text)
            for item in root.findall(".//item")[:15]:
                baslik = (item.findtext("title") or "").strip()
                link = (item.findtext("link") or "").strip()
                aciklama = BeautifulSoup(item.findtext("description") or "", "html.parser").get_text(" ", strip=True)

                if not baslik or not link:
                    continue

                kucuk = turkce_kucuk(f"{baslik} {aciklama}")

                # Ön lisans, 3248, 3001, Kocaeli, İstanbul veya genel personel alımı sinyali arayalım
                if not any(k in kucuk for k in ["ön lisans", "önlisans", "3248", "3001", "p93", "kpss", "personel", "memur", "işçi", "kocaeli", "istanbul", "tekniker"]):
                    continue

                if basliktan_elenir_mi("Memurlar.net", baslik):
                    continue

                anahtar = f"Memurlar.net|Kamu Personel Alımı|{baslik[:90]}|"
                if anahtar in incelenmis_anahtarlar:
                    continue

                bulunanlar.append({
                    "kaynak": "Memurlar.net RSS",
                    "kurum": "Memurlar.net Kamu İlanı",
                    "baslik": baslik,
                    "link": link,
                    "detay_metni": f"Başlık: {baslik}\nÖzet/İçerik: {aciklama}\nKaynak: Memurlar.net",
                    "dosya_baytlari": None,
                    "dosya_adi": ""
                })
        except Exception:
            continue

    print(f"⚡ Memurlar.net akışından {len(bulunanlar)} yeni duyuru yakalandı.")
    return bulunanlar
