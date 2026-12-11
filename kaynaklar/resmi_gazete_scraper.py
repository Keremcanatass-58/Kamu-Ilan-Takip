import os
import sys
import time
from datetime import datetime, timedelta
from urllib.parse import urljoin
from playwright.sync_api import sync_playwright

ANA_DIZIN = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ANA_DIZIN not in sys.path:
    sys.path.insert(0, ANA_DIZIN)

from analiz_motoru import basliktan_elenir_mi

PERSONEL_ANAHTAR_KELIMELER = [
    "personel", "memur", "işçi", "sözleşmeli", "alım", "alımı",
    "sınav", "tekniker", "büro", "destek", "koruma", "güvenlik",
    "mühendis", "uzman", "kadro", "pozisyon"
]

DISLANACAK_BASLIKLAR = [
    "ihale", "artırma", "eksiltme", "satış", "kiralama", "tebligat",
    "mahkeme", "icra", "iflas", "vergi dairesi", "tapu", "kamulaştırma",
    "imza sirküleri", "sermaye artırımı", "tasfiye", "genel kurul"
]


def resmi_gazete_ilanlari_getir(sayfa_limiti: int = 25, incelenmis_anahtarlar: set = None) -> list[dict]:
    incelenmis_anahtarlar = incelenmis_anahtarlar or set()
    ilanlar = []
    bugun = datetime.now()
    dun = bugun - timedelta(days=1)

    # Gece yarısı (00:00-02:00) bugünün sayısı henüz yüklenmemiş olabileceği için önce bugünü, yoksa dünü dene
    aday_urller = [
        f"https://www.resmigazete.gov.tr/ilanlar/eskiilanlar/{bugun.strftime('%Y')}/{bugun.strftime('%m')}/{bugun.strftime('%Y%m%d')}-4.htm",
        f"https://www.resmigazete.gov.tr/ilanlar/eskiilanlar/{dun.strftime('%Y')}/{dun.strftime('%m')}/{dun.strftime('%Y%m%d')}-4.htm",
        "https://www.resmigazete.gov.tr/"
    ]

    print("🔍 Resmî Gazete (Çeşitli İlanlar) taranıyor...")

    with sync_playwright() as p:
        try:
            browser = p.chromium.launch(
                channel="msedge",
                headless=True,
                args=["--disable-http2", "--disable-blink-features=AutomationControlled"]
            )
        except Exception:
            browser = p.chromium.launch(
                headless=True,
                args=["--disable-http2", "--disable-blink-features=AutomationControlled"]
            )

        context = browser.new_context(
            user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36 Edg/131.0.0.0",
            viewport={"width": 1366, "height": 900},
            locale="tr-TR",
            ignore_https_errors=True
        )
        page = context.new_page()

        try:
            sayfa_acildi = False
            for url in aday_urller:
                try:
                    yanit = page.goto(url, wait_until="domcontentloaded", timeout=15000)
                    time.sleep(1.5)
                    if yanit and yanit.status == 200:
                        sayfa_acildi = True
                        break
                except Exception:
                    continue

            if not sayfa_acildi:
                print("ℹ️ Resmî Gazete sunucusuna şu an erişilemedi (SBB ve Kariyer Kapısı ile devam ediliyor).")
                return []

            # Eğer ana sayfa açıldıysa Çeşitli İlanlar linkine tıkla
            if page.url.rstrip("/") == "https://www.resmigazete.gov.tr":
                cesitli_href = page.evaluate("""() => {
                    const a = Array.from(document.querySelectorAll('a[href]')).find(el =>
                        el.innerText.toLowerCase().includes('çeşitli ilanlar') ||
                        el.getAttribute('href').toLowerCase().includes('-4.htm')
                    );
                    return a ? a.getAttribute('href') : null;
                }""")
                if not cesitli_href:
                    return []
                page.goto(urljoin(page.url, cesitli_href), wait_until="domcontentloaded", timeout=15000)
                time.sleep(1.5)

            aktif_url = page.url
            print(f"   🌐 Aktif Resmî Gazete sayfası: {aktif_url}")

            dom_linkler = page.evaluate("""() => {
                return Array.from(document.querySelectorAll('a[href]')).map(a => ({
                    href: a.getAttribute('href'),
                    baslik: a.innerText.replace(/\\s+/g, ' ').trim()
                }));
            }""")

            gorulen_linkler = set()
            aday_ilanlar = []

            for item in dom_linkler:
                if len(aday_ilanlar) >= sayfa_limiti:
                    break

                baslik = item.get("baslik") or ""
                href = item.get("href") or ""

                if len(baslik) < 12 or not href.lower().endswith((".htm", ".html", ".pdf")):
                    continue

                tam_link = urljoin(aktif_url, href)
                if tam_link in gorulen_linkler:
                    continue
                gorulen_linkler.add(tam_link)

                baslik_kucuk = baslik.lower()

                if any(d in baslik_kucuk for d in DISLANACAK_BASLIKLAR):
                    continue

                if not any(k in baslik_kucuk for k in PERSONEL_ANAHTAR_KELIMELER):
                    continue

                kurum = (
                    baslik.split("Başkanlığından")[0]
                    .split("Bakanlığından")[0]
                    .split("Rektörlüğünden")[0][:100]
                    .strip()
                    or "Kamu Kurumu (Resmî Gazete)"
                )

                if basliktan_elenir_mi(kurum, baslik):
                    continue

                anahtar_eki = tam_link.split("/")[-1]
                if any(anahtar_eki in k for k in incelenmis_anahtarlar):
                    continue

                aday_ilanlar.append({
                    "kaynak": "Resmî Gazete",
                    "kurum": kurum,
                    "baslik": baslik[:150],
                    "link": tam_link,
                    "detay_metni": "",
                    "dosya_baytlari": None,
                    "dosya_adi": ""
                })

            print(f"⚡ Resmî Gazete üzerinden {len(aday_ilanlar)} personel alım ilanı çekiliyor...")

            for idx, ilan in enumerate(aday_ilanlar, 1):
                detay_sayfasi = context.new_page()
                try:
                    detay_sayfasi.goto(ilan["link"], wait_until="domcontentloaded", timeout=15000)
                    time.sleep(1)
                    govde = detay_sayfasi.inner_text("body")
                    temiz_metin = "\n".join([s.strip() for s in govde.splitlines() if s.strip()])
                    if len(temiz_metin) > 200:
                        ilan["detay_metni"] = temiz_metin[:18000]
                        print(f"   📄 [{idx}/{len(aday_ilanlar)}] {ilan['baslik'][:45]}... ({len(ilan['detay_metni'])} karakter)")
                        ilanlar.append(ilan)
                except Exception:
                    print(f"   ⚠️ Resmî Gazete detay atlandı ({idx})")
                finally:
                    detay_sayfasi.close()

        except Exception:
            print("ℹ️ Resmî Gazete şu an yanıt vermiyor, diğer kaynaklarla devam ediliyor.")
        finally:
            browser.close()

    return ilanlar


if __name__ == "__main__":
    sonuclar = resmi_gazete_ilanlari_getir(sayfa_limiti=10)
    for s in sonuclar:
        print(f"\n📌 {s['kurum']} | {s['baslik']} ({len(s['detay_metni'])} karakter)")
        print(f"   🔗 {s['link']}")