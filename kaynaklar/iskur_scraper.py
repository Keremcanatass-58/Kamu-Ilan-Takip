from playwright.sync_api import sync_playwright
import time
import io
from urllib.parse import urljoin
from pypdf import PdfReader


def iskur_kamu_ilanlari_getir(sayfa_limiti: int = 25, incelenmis_anahtarlar: set = None) -> list[dict]:
    incelenmis_anahtarlar = incelenmis_anahtarlar or set()
    ilanlar = []
    ana_url = "https://www.iskur.gov.tr/is-ara/kamu-is-ilanlari/"

    print("🔍 İŞKUR Kamu İş İlanları (Edge Motoru) taranıyor...")

    with sync_playwright() as p:
        # Windows'ta yüklü gerçek Microsoft Edge motorunu kullanarak WAF engelini aş
        try:
            browser = p.chromium.launch(
                channel="msedge",
                headless=True,
                args=["--disable-blink-features=AutomationControlled", "--disable-http2"]
            )
        except Exception:
            browser = p.chromium.launch(
                headless=True,
                args=["--disable-blink-features=AutomationControlled", "--disable-http2"]
            )

        context = browser.new_context(
            user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36 Edg/131.0.0.0",
            viewport={"width": 1366, "height": 900},
            locale="tr-TR",
            timezone_id="Europe/Istanbul",
            ignore_https_errors=True
        )
        page = context.new_page()

        try:
            page.goto(ana_url, wait_until="domcontentloaded", timeout=20000)
            time.sleep(2.5)
            print(f"   🌐 İŞKUR sayfası açıldı: {page.title()}")

            dom_ilanlar = page.evaluate("""() => {
                const links = Array.from(document.querySelectorAll("a[href]"));
                return links.map(a => {
                    const satir = a.closest('tr, li, article, .card, .duyuru-item');
                    return {
                        href: a.getAttribute('href'),
                        baslik: a.innerText.trim(),
                        satir_metni: satir ? satir.innerText.trim() : a.innerText.trim()
                    };
                }).filter(x =>
                    x.baslik.length > 10 && (
                        x.href.toLowerCase().includes('ilan') ||
                        x.href.toLowerCase().includes('kamu') ||
                        x.href.toLowerCase().endsWith('.pdf')
                    )
                );
            }""")

            gorulen_linkler = set()
            aday_ilanlar = []

            for item in dom_ilanlar:
                if len(aday_ilanlar) >= sayfa_limiti:
                    break
                href = item.get("href") or ""
                baslik = item.get("baslik") or ""

                if any(y in baslik.lower() for y in ["kamu iş ilanları", "tüm duyurular", "anasayfa", "iletişim", "hakkımızda", "açık iş ilanları"]):
                    continue

                tam_link = urljoin(ana_url, href)
                if tam_link in gorulen_linkler:
                    continue
                gorulen_linkler.add(tam_link)

                satirlar = [s.strip() for s in (item.get("satir_metni") or "").splitlines() if s.strip()]
                kurum = satirlar[0][:100] if satirlar else "Kamu Kurumu (İŞKUR)"

                anahtar_eki = tam_link[-20:]
                if any(anahtar_eki in k for k in incelenmis_anahtarlar):
                    continue

                aday_ilanlar.append({
                    "kaynak": "İŞKUR Kamu",
                    "kurum": kurum,
                    "baslik": baslik[:140],
                    "link": tam_link,
                    "detay_metni": item.get("satir_metni") or "",
                    "dosya_baytlari": None,
                    "dosya_adi": ""
                })

            print(f"⚡ İŞKUR üzerinden {len(aday_ilanlar)} yeni kamu ilan detayı çekiliyor...")

            for idx, ilan in enumerate(aday_ilanlar, 1):
                try:
                    if ilan["link"].lower().endswith(".pdf"):
                        yanit = context.request.get(ilan["link"], timeout=15000)
                        if yanit.status == 200:
                            baytlar = yanit.body()
                            reader = PdfReader(io.BytesIO(baytlar))
                            metin = "\n".join([s.extract_text() or "" for s in reader.pages])
                            ilan["detay_metni"] = metin[:18000]
                            ilan["dosya_baytlari"] = baytlar
                            ilan["dosya_adi"] = "ISKUR_Kamu_Ilani.pdf"
                    else:
                        detay_sayfasi = context.new_page()
                        try:
                            detay_sayfasi.goto(ilan["link"], wait_until="domcontentloaded", timeout=15000)
                            time.sleep(1.5)
                            govde = detay_sayfasi.inner_text("body")
                            temiz = "\n".join([s.strip() for s in govde.splitlines() if s.strip()])
                            if len(temiz) > 250:
                                ilan["detay_metni"] = temiz[:18000]
                        finally:
                            detay_sayfasi.close()

                    print(f"   📄 [{idx}/{len(aday_ilanlar)}] {ilan['kurum'][:35]} | {ilan['baslik'][:30]}... ({len(ilan['detay_metni'])} karakter)")
                    ilanlar.append(ilan)
                except Exception:
                    print(f"   ⚠️ İŞKUR detay atlandı ({idx})")

        except Exception:
            print("⚠️ İŞKUR WAF/bağlantı koruması nedeniyle erişilemedi (SBB ve Resmî Gazete üzerinden devam edilecek).")
        finally:
            browser.close()

    return ilanlar


if __name__ == "__main__":
    sonuclar = iskur_kamu_ilanlari_getir(sayfa_limiti=5)
    for s in sonuclar:
        print(f"\n📌 {s['kurum']} | {s['baslik']} ({len(s['detay_metni'])} karakter)")
        print(f"   🔗 {s['link']}")