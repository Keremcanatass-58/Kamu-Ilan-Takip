import json
from dotenv import load_dotenv
from analiz_motoru import ilani_analiz_et

load_dotenv()

with open("profil.json", "r", encoding="utf-8") as f:
    profil = json.load(f)

test_senaryolari = [
    {
        "ad": "SENARYO 1: Tuzak Ön Lisans (Konya Diş Protez Teknikeri -> ELENMELİ)",
        "beklenen": False,
        "ilan": {
            "kurum": "SELÇUK ÜNİVERSİTESİ",
            "baslik": "18 SÖZLEŞMELİ PERSONEL ALIMI",
            "detay_metni": "Ağız ve Diş Sağlığı veya Diş Protez Teknolojisi ön lisans programından mezun olmak. 2026 KPSSP93 puan türünden en az 60 puan almış olmak. Konya merkez kampüste görevlendirilecektir."
        }
    },
    {
        "ad": "SENARYO 2: Tuzak KPSS Puanı (İstanbul Bilgisayar Teknikeri ama 70 KPSS Şartı -> ELENMELİ)",
        "beklenen": False,
        "ilan": {
            "kurum": "İSTANBUL BÜYÜKŞEHİR BELEDİYESİ",
            "baslik": "BİLİŞİM TEKNİKERİ ALIMI",
            "detay_metni": "İnternet ve Ağ Teknolojileri veya Bilgisayar Programcılığı ön lisans mezunu olmak. 2026 KPSSP93 puan türünden en az 70 puan almış olmak şarttır. Görev yeri: İstanbul."
        }
    },
    {
        "ad": "SENARYO 3: Altın Fırsat (Gebze/Kocaeli Bilişim Teknikeri + Sözlü Mülakatlı -> UYGUN + HEDEF LOKASYON)",
        "beklenen": True,
        "ilan": {
            "kurum": "GEBZE TEKNİK ÜNİVERSİTESİ",
            "baslik": "2 SÖZLEŞMELİ TEKNİKER ALIMI",
            "detay_metni": "İnternet ve Ağ Teknolojileri (3248) ön lisans programından mezun olmak. 2026 KPSSP93 puan türünden en az 55 puan almış olmak. Alım sözlü mülakat ve uygulama sınavı sonucuna göre yapılacaktır. Görev yeri: Gebze / Kocaeli. Son başvuru: 28 Aralık 2026."
        }
    },
    {
        "ad": "SENARYO 4: Ehliyet & Genel Ön Lisans (İstanbul Anadolu Yakası Şoför -> UYGUN + HEDEF LOKASYON)",
        "beklenen": True,
        "ilan": {
            "kurum": "MARMARA ÜNİVERSİTESİ",
            "baslik": "DESTEK PERSONELİ (ŞOFÖR) ALIMI",
            "detay_metni": "Herhangi bir ön lisans programından mezun olmak (3001). En az B sınıfı sürücü belgesine sahip olmak. KPSSP93 puan sıralaması esas alınacak olup sözlü mülakat yapılmayacaktır. Görev yeri: Kadıköy / İstanbul. Son başvuru: 25 Aralık 2026."
        }
    },
    {
        "ad": "SENARYO 5: Belgeler & Mülakat Notu (Büro Personeli + Ön Lisans 3001 -> UYGUN)",
        "beklenen": True,
        "ilan": {
            "kurum": "KOCAELİ BÜYÜKŞEHİR BELEDİYESİ",
            "baslik": "BÜRO PERSONELİ ALIMI",
            "detay_metni": "Ön lisans mezunu olmak (3001). Bilgisayar programcılığı veya İnternet ve Ağ Teknolojileri bölümlerinden mezunlar tercih edilecektir. Görev yeri: İzmit / Kocaeli. Başvurular İlan.gov.tr üzerinden online yapılacaktır. Gerekli belgeler: Diploma, Ön Lisans Mezuniyet Belgesi, Ehliyet, Sigorta Kayıt Belgesi."
        }
    }
]

print("🧪 KARAR MOTORU STRES TESTİ BAŞLIYOR...\n")
basarili = 0

for s in test_senaryolari:
    sonuc = ilani_analiz_et(s["ilan"], profil)
    durum = sonuc.get("uygun") == s["beklenen"]
    if durum:
        basarili += 1
    ikon = "✅ GEÇTİ" if durum else "❌ KALDI"
    print(f"{ikon} | {s['ad']}")
    print(f"   -> Karar: {sonuc.get('uygun')} | Skor: {sonuc.get('uygunluk_skoru')} | Hedef Lokasyon: {sonuc.get('hedef_lokasyon_var_mi')}")
    print(f"   -> Mülakat: {sonuc.get('sinav_mulakat_durumu')}")
    print(f"   -> Belgeler: {sonuc.get('gerekli_belgeler')}")
    print(f"   -> Mülakat Notu: {sonuc.get('mukafat_notu')}")
    print(f"   -> Rehber: {sonuc.get('basvuru_rehberi')}")
    print(f"   -> Gerekçe: {sonuc.get('ozet_gerekce')}\n")

print(f"📊 TEST SONUCU: {basarili}/{len(test_senaryolari)} senaryo başarıyla doğrulandı.")