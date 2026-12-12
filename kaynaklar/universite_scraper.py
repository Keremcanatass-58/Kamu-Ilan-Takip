import os
import sys
import time
from urllib.parse import urljoin
from bs4 import BeautifulSoup
import requests

ANA_DIZIN = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ANA_DIZIN not in sys.path:
    sys.path.insert(0, ANA_DIZIN)

from analiz_motoru import basliktan_elenir_mi

# Başlıca büyük ve ilan açma potansiyeli yüksek devlet üniversiteleri
UNIVERSITE_SITELERI = [
    {"ad": "Kocaeli Üniversitesi", "url": "https://www.kocaeli.edu.tr/duyurular"},
    {"ad": "Gebze Teknik Üniversitesi", "url": "https://www.gtu.edu.tr/kategori/8/0/sayfa.aspx"},
    {"ad": "Sakarya Üniversitesi", "url": "https://www.sakarya.edu.tr/duyurular"},
    {"ad": "İstanbul Üniversitesi", "url": "https://www.istanbul.edu.tr/tr/content/duyurular/genel-duyurular"},
    {"ad": "Marmara Üniversitesi", "url": "https://www.marmara.edu.tr/duyurular"},
    {"ad": "Ankara Üniversitesi", "url": "https://www.ankara.edu.tr/kategori/duyurular/"}
]

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
}

def universite_ilanlarini_getir(incelenmis_anahtarlar: set = None) -> list[dict]:
    incelenmis_anahtarlar = incelenmis_anahtarlar or set()
    ilanlar = []

    print("🏛️ Üniversite Rektörlükleri (Personel Alım Duyuruları) taranıyor...")

    for uni in UNIVERSITE_SITELERI:
        uni_ad = uni["ad"]
        url = uni["url"]

        for deneme in range(2):
            try:
                r = requests.get(url, headers=HEADERS, timeout=12)
                if r.status_code != 200:
                    break

                soup = BeautifulSoup(r.text, "html.parser")
                links = soup.find_all("a", href=True)

                for a in links:
                    baslik = a.get_text(" ", strip=True)
                    href = a["href"]

                    if len(baslik) < 15:
                        continue

                    kucuk = baslik.lower()
                    if not any(k in kucuk for k in ["personel", "sözleşmeli", "alım", "alımı", "tekniker", "bilgi işlem", "kpss", "duyuru"]):
                        continue

                    if any(y in kucuk for y in ["akademik", "öğretim üyesi", "araştırma görevlisi", "profesör", "doçent"]):
                        continue

                    if basliktan_elenir_mi(uni_ad, baslik):
                        continue

                    tam_link = urljoin(url, href)
                    anahtar = f"Üniversite ({uni_ad})|{uni_ad}|{baslik[:80]}|"

                    if anahtar in incelenmis_anahtarlar:
                        continue

                    ilanlar.append({
                        "kaynak": f"Üniversite ({uni_ad})",
                        "kurum": f"{uni_ad} Rektörlüğü",
                        "baslik": baslik[:140],
                        "link": tam_link,
                        "detay_metni": f"Üniversite: {uni_ad}\nBaşlık: {baslik}\nKaynak Sayfa: {url}\nNot: Üniversite resmi web duyurusundan yakalanmıştır; detayları ve ön lisans/3248 kadrolarını inceleyiniz.",
                        "dosya_baytlari": None,
                        "dosya_adi": ""
                    })
                    break # Her üniversiteden en fazla 1 en taze ilan yeterli
                break
            except Exception:
                time.sleep(1)
                continue

    print(f"⚡ Üniversite taramasından {len(ilanlar)} yeni aday ilan bulundu.")
    return ilanlar
