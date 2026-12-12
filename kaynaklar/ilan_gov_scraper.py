import os
import re
import sys
import time
from urllib.parse import urljoin
from playwright.sync_api import sync_playwright

ANA_DIZIN = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ANA_DIZIN not in sys.path:
    sys.path.insert(0, ANA_DIZIN)

from analiz_motoru import basliktan_elenir_mi

AKADEMIK_YASAKLAR = [
    "öğretim üyesi", "profesör", "doçent", "doktor öğretim",
    "araştırma görevlisi", "öğretim görevlisi", "akademik personel", "rektörlüğünden"
]

IHALE_YASAKLAR = [
    "ihale", "satın alınacaktır", "yaptırılacaktır", "hizmet alımı",
    "mal alımı", "yapım işi", "kiralanacaktır", "satılacaktır", "ihale-duyurulari"
]

PERSONEL_POZITIFLER = [
    "personel", "memur", "işçi", "sözleşmeli", "alım", "alımı",
    "tekniker", "büro", "destek", "koruma", "güvenlik", "zabıt", "itfaiye", "kamu-personel"
]


def kurum_adi_cikar(baslik: str) -> str:
    eslesme = re.match(r"^([A-ZÇĞİÖŞÜ0-9\s\.\-\(\)/]{6,90}?)(?=\s+[A-ZÇĞİÖŞÜ][a-zçğıöşü]|\s+ILN\d+|$)", baslik)
    if eslesme:
        aday = eslesme.group(1).strip()
        if len(aday) >= 5:
            return aday[:100]
    return "Kamu Kurumu (İlan.gov.tr)"


def ilan_gov_kamu_ilanlari_getir(sayfa_limiti: int = 25, incelenmis_anahtarlar: set = None) -> list[dict]:
    incelenmis_anahtarlar = incelenmis_anahtarlar or set()
    ilanlar = []
    # Doğrudan "personel alımı" araması ve kategori 9 filtresi ile aç
    arama_urlleri = [
        "https://www.ilan.gov.tr/ilan/tum-ilanlar?q=personel%20al%C4%B1m%C4%B1",
        "https://www.ilan.gov.tr/ilan/tum-ilanlar?q=s%C3%B6zle%C5%9Fmeli%20personel",
        "https://www.ilan.gov.tr/ilan/tum-ilanlar?q=s%C3%BCrekli%20i%C5%9F%C3%A7i"
    ]

    print("🔍 İlan.gov.tr (Basın İlan Kurumu - Kamu Personel & İşçi Alımları) taranıyor...")

    with sync_playwright() as p:
        browser = p.chromium.launch(
            headless=True,
            args=["--disable-blink-features=AutomationControlled"]
        )
        context = browser.new_context(
            user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
            viewport={"width": 1366, "height": 900},
            locale="tr-TR"
        )
        page = context.new_page()

        try:
            gorulen_linkler = set()
            aday_ilanlar = []

            for url in arama_urlleri:
                if len(aday_ilanlar) >= sayfa_limiti:
                    break

                sayfa_yuklendi = False
                for deneme in range(2):
                    try:
                        page.goto(url, wait_until="domcontentloaded", timeout=25000)
                        sayfa_yuklendi = True
                        break
                    except Exception:
                        time.sleep(2 * (deneme + 1))
                if not sayfa_yuklendi:
                    print(f"   ⚠️ İlan.gov.tr sayfa yüklenemedi: {url}")
                    continue

                time.sleep(2.5)

                # Lazy-load kartların yüklenmesi için sayfayı 2 kez aşağı kaydır
                for _ in range(2):
                    page.evaluate("window.scrollTo(0, document.body.scrollHeight)")
                    time.sleep(1.2)

                dom_ilanlar = page.evaluate("""() => {
                    const links = Array.from(document.querySelectorAll("a[href*='/ilan/']"));
                    return links.map(a => ({
                        href: a.getAttribute('href'),
                        baslik: a.innerText.replace(/\\s+/g, ' ').trim()
                    })).filter(x => x.href && /\\/ilan\\/\\d+/.test(x.href) && x.baslik.length > 10);
                }""")

                for item in dom_ilanlar:
                    if len(aday_ilanlar) >= sayfa_limiti:
                        break

                    href = item.get("href") or ""
                    baslik = item.get("baslik") or ""

                    tam_link = urljoin("https://www.ilan.gov.tr", href)
                    if tam_link in gorulen_linkler:
                        continue
                    gorulen_linkler.add(tam_link)

                    birlesik = f"{tam_link} {baslik}".lower()

                    if any(y in birlesik for y in AKADEMIK_YASAKLAR):
                        continue
                    if any(y in birlesik for y in IHALE_YASAKLAR):
                        continue
                    if not any(p_kelime in birlesik for p_kelime in PERSONEL_POZITIFLER):
                        continue

                    kurum = kurum_adi_cikar(baslik)

                    if basliktan_elenir_mi(kurum, baslik):
                        continue

                    parcalar = [p for p in tam_link.split("/") if p.isdigit()]
                    ilan_no = parcalar[0] if parcalar else tam_link[-20:]
                    if any(ilan_no in k for k in incelenmis_anahtarlar):
                        continue

                    aday_ilanlar.append({
                        "kaynak": "İlan.gov.tr",
                        "kurum": kurum,
                        "baslik": baslik[:140],
                        "link": tam_link,
                        "detay_metni": "",
                        "dosya_baytlari": None,
                        "dosya_adi": ""
                    })

            print(f"⚡ İlan.gov.tr üzerinden {len(aday_ilanlar)} yeni kamu personel/işçi ilanı bulundu, detaylar çekiliyor...")

            for idx, ilan in enumerate(aday_ilanlar, 1):
                detay_sayfasi = context.new_page()
                try:
                    detay_sayfasi.goto(ilan["link"], wait_until="domcontentloaded", timeout=20000)
                    time.sleep(2)
                    govde = detay_sayfasi.inner_text("body")
                    temiz_metin = "\n".join([s.strip() for s in govde.splitlines() if s.strip()])
                    if len(temiz_metin) > 250:
                        ilan["detay_metni"] = temiz_metin[:18000]
                        print(f"   📄 [{idx}/{len(aday_ilanlar)}] {ilan['kurum'][:35]} | {ilan['baslik'][:40]}... ({len(ilan['detay_metni'])} karakter)")
                        ilanlar.append(ilan)
                except Exception as e:
                    print(f"   ⚠️ İlan.gov.tr detay atlandı ({idx}): {e}")
                finally:
                    detay_sayfasi.close()

        except Exception as e:
            print(f"⚠️ İlan.gov.tr tarama hatası: {e}")
        finally:
            browser.close()

    return ilanlar


if __name__ == "__main__":
    sonuclar = ilan_gov_kamu_ilanlari_getir(sayfa_limiti=15)
    print(f"\nToplam uygun aday ilan: {len(sonuclar)}")
    for s in sonuclar:
        print(f"\n📌 {s['kurum']} | {s['baslik']} ({len(s['detay_metni'])} karakter)")
        print(f"   🔗 {s['link']}")