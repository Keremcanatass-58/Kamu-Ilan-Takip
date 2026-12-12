import urllib.parse
import xml.etree.ElementTree as ET
import time
import requests
from bs4 import BeautifulSoup
from analiz_motoru import basliktan_elenir_mi, turkce_kucuk


def _http_get_retry(url, headers=None, retries: int = 2, timeout: int = 12):
    """HTTP GET isteği için basit retry; tek bir hata oluştuğunda bir kez daha dene."""
    son_hata = None
    for deneme in range(retries + 1):
        try:
            r = requests.get(url, headers=headers, timeout=timeout)
            return r
        except Exception as e:
            son_hata = e
            if deneme < retries:
                time.sleep(2 * (deneme + 1))
    raise son_hata


HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/124.0.0.0 Safari/537.36"
}

# Google Haberler üzerinde taranacak akıllı arama sorguları
WEB_SORGULARI = [
    '"ön lisans" "personel alımı" KPSSP93',
    '"3248" OR "3001" kamu personel alımı',
    '"Kocaeli" OR "İstanbul" kamu sözleşmeli personel alımı ön lisans',
    'İŞKUR kamu işçisi alımı şoför büro personeli'
]

# Herkese açık Telegram kamu ilan kanalları (kullanıcı adlarını çoğaltabilirsin)
TELEGRAM_KANALLARI = [
    "kamupersonelalimi",
    "memurlarnet"
]


def google_news_ilanlari_getir(incelenmis_anahtarlar: set = None) -> list[dict]:
    incelenmis_anahtarlar = incelenmis_anahtarlar or set()
    bulunanlar = []
    gorulen_linkler = set()

    print("🌐 Web Araması (Google Haberler Kamu Akışı) taranıyor...")

    for sorgu in WEB_SORGULARI:
        encoded = urllib.parse.quote(sorgu)
        rss_url = f"https://news.google.com/rss/search?q={encoded}+when:2d&hl=tr&gl=TR&ceid=TR:tr"
        try:
            r = _http_get_retry(rss_url, headers=HEADERS, retries=2, timeout=12)
            if r.status_code != 200:
                continue

            root = ET.fromstring(r.text)
            for item in root.findall(".//item")[:8]:
                baslik = (item.findtext("title") or "").strip()
                link = (item.findtext("link") or "").strip()
                aciklama = BeautifulSoup(item.findtext("description") or "", "html.parser").get_text(" ", strip=True)

                if not baslik or link in gorulen_linkler:
                    continue
                gorulen_linkler.add(link)

                if basliktan_elenir_mi("Web Haber", baslik):
                    continue

                kucuk = turkce_kucuk(f"{baslik} {aciklama}")
                if not any(k in kucuk for k in ["alım", "ilan", "personel", "kadro", "kpss", "işçi", "başvuru"]):
                    continue

                anahtar = f"Web Haber|Kamu Duyurusu|{baslik}|"
                if anahtar in incelenmis_anahtarlar:
                    continue

                bulunanlar.append({
                    "kaynak": "Web Haber (Google)",
                    "kurum": "Kamu İlan Duyurusu",
                    "baslik": baslik,
                    "link": link,
                    "detay_metni": f"Başlık: {baslik}\nÖzet: {aciklama}\nNot: Bu kayıt web haber akışından yakalanmıştır; detay ve nitelik şartlarını kaynak haber ve ilgili kurum sayfasından doğrulayınız."
                })
        except Exception:
            continue

    print(f"⚡ Web aramasından {len(bulunanlar)} yeni aday duyuru bulundu.")
    return bulunanlar


def telegram_kanallari_tara(incelenmis_anahtarlar: set = None) -> list[dict]:
    incelenmis_anahtarlar = incelenmis_anahtarlar or set()
    bulunanlar = []

    print("📢 Açık Telegram kamu kanalları taranıyor...")

    for kanal in TELEGRAM_KANALLARI:
        url = f"https://t.me/s/{kanal}"
        try:
            r = _http_get_retry(url, headers=HEADERS, retries=2, timeout=12)
            if r.status_code != 200:
                continue

            soup = BeautifulSoup(r.text, "html.parser")
            mesajlar = soup.select(".tgme_widget_message_wrap")[-10:]

            for wrap in mesajlar:
                metin_el = wrap.select_one(".tgme_widget_message_text")
                link_el = wrap.select_one("a.tgme_widget_message_date")
                if not metin_el or not link_el:
                    continue

                metin = metin_el.get_text("\n", strip=True)
                msg_link = link_el.get("href", url)
                kucuk = turkce_kucuk(metin)

                if len(metin) < 120:
                    continue

                # Sadece ön lisans / 3248 / 3001 / P93 / Kocaeli / İstanbul geçen paylaşımları al
                if not any(k in kucuk for k in ["ön lisans", "önlisans", "3248", "3001", "p93", "kpssp93", "kocaeli", "istanbul"]):
                    continue

                ilk_satir = metin.splitlines()[0][:90]
                if basliktan_elenir_mi(kanal, ilk_satir):
                    continue

                anahtar = f"Telegram ({kanal})|{kanal}|{ilk_satir}|"
                if anahtar in incelenmis_anahtarlar:
                    continue

                bulunanlar.append({
                    "kaynak": f"Telegram (@{kanal})",
                    "kurum": f"@{kanal} Duyurusu",
                    "baslik": ilk_satir,
                    "link": msg_link,
                    "detay_metni": metin
                })
        except Exception:
            continue

    print(f"⚡ Telegram kanallarından {len(bulunanlar)} yeni aday paylaşım yakalandı.")
    return bulunanlar