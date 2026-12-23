import io, json, os, queue, re, smtplib, sqlite3, ssl, subprocess, sys, threading, webbrowser, zipfile
import urllib.request
from email.message import EmailMessage
try:
    from surum import SURUM, REPO  # GitHub derlemesi oluşturur
except ImportError:
    SURUM, REPO = 0, ""
import tkinter as tk
from tkinter import ttk, messagebox, filedialog
from datetime import date, datetime, timedelta

KLASOR = os.path.dirname(sys.executable if getattr(sys, "frozen", False) else os.path.abspath(__file__))
db = sqlite3.connect(os.path.join(KLASOR, "musteri.db"))
db.executescript("""
CREATE TABLE IF NOT EXISTS kayit(id INTEGER PRIMARY KEY, tarih TEXT, ad TEXT, tel TEXT, model TEXT,
 ariza TEXT, malzeme TEXT, usd REAL, kur REAL, fiyat REAL, yuzde REAL,
 maliyet REAL, kar REAL, nezar REAL, murat REAL);
CREATE TABLE IF NOT EXISTS odeme(id INTEGER PRIMARY KEY, tarih TEXT, tutar REAL, aciklama TEXT);
""")

def sayi(s, binlik=True):
    s = s.strip().replace(" ", "")
    if "," in s:
        s = s.replace(".", "").replace(",", ".")
    elif binlik and re.fullmatch(r"\d{1,3}(\.\d{3})+", s):
        s = s.replace(".", "")
    d = float(s or 0)
    if not 0 <= d < 1e12:
        raise ValueError("Geçersiz sayı")
    return d

def iso(s):
    return datetime.strptime(s.strip(), "%d.%m.%Y").date().isoformat()

def trt(s):
    return date.fromisoformat(s).strftime("%d.%m.%Y")

def tl(x):
    return f"{x:,.2f}".replace(",", "#").replace(".", ",").replace("#", ".") + " TL"

def bugun():
    return date.today().strftime("%d.%m.%Y")

def tablo(ana, sutunlar):
    kutu = ttk.Frame(ana)
    kutu.pack(fill="both", expand=True, pady=5)
    t = ttk.Treeview(kutu, columns=sutunlar, show="headings")
    for s in sutunlar:
        t.heading(s, text=s)
        t.column(s, width=95, anchor="w")
    t.tag_configure("cift", background="#F1F5F9")
    dikey = ttk.Scrollbar(kutu, orient="vertical", command=t.yview)
    yatay = ttk.Scrollbar(kutu, orient="horizontal", command=t.xview)
    t.configure(yscrollcommand=dikey.set, xscrollcommand=yatay.set)
    dikey.pack(side="right", fill="y")
    yatay.pack(side="bottom", fill="x")
    t.pack(fill="both", expand=True)
    return t

def doldur(t, satirlar):
    t.delete(*t.get_children())
    for n, (kimlik, degerler) in enumerate(satirlar):
        t.insert("", "end", iid=str(kimlik), values=degerler, tags=("cift",) if n % 2 else ())

try:
    import ctypes
    ctypes.windll.shcore.SetProcessDpiAwareness(1)
except Exception:
    pass

pencere = tk.Tk()
pencere.title("Müşteri Kayıt Programı")
pencere.geometry("1360x760")
pencere.minsize(1100, 640)
try:
    pencere.state("zoomed")
except tk.TclError:
    pass
ZEMIN, KOYU, MAVI = "#F8FAFC", "#0F172A", "#2563EB"
RENKLER = {"Maliyet": "#F59E0B", "Nezar": "#2563EB", "Murat": "#10B981"}
pencere.configure(bg=ZEMIN)
stil = ttk.Style()
stil.theme_use("clam")
stil.configure(".", background=ZEMIN, foreground=KOYU, font=("Segoe UI", 10))
stil.configure("TNotebook", borderwidth=0)
stil.configure("TNotebook.Tab", padding=(18, 8), background="#E2E8F0")
stil.map("TNotebook.Tab", background=[("selected", "white")], foreground=[("selected", MAVI)])
stil.configure("TEntry", padding=5, fieldbackground="white")
stil.configure("TButton", padding=(12, 6), background="#E2E8F0", borderwidth=0)
stil.map("TButton", background=[("active", "#CBD5E1")])
stil.configure("Ana.TButton", background=MAVI, foreground="white", font=("Segoe UI", 10, "bold"))
stil.map("Ana.TButton", background=[("active", "#1D4ED8")])
stil.configure("Treeview", rowheight=28, background="white", fieldbackground="white")
stil.map("Treeview", background=[("selected", MAVI)], foreground=[("selected", "white")])
stil.configure("Treeview.Heading", background=KOYU, foreground="white", padding=6, font=("Segoe UI", 10, "bold"))
stil.map("Treeview.Heading", background=[("active", "#1E293B")])
tk.Label(pencere, text="Müşteri Kayıt ve Kazanç Takibi", bg=KOYU, fg="white",
         font=("Segoe UI", 16, "bold"), anchor="w", padx=20, pady=12).pack(fill="x")
defter = ttk.Notebook(pencere)
defter.pack(fill="both", expand=True)
s_form, s_kayit, s_rapor, s_odeme = [ttk.Frame(defter, padding=10) for _ in range(4)]
for sayfa, ad in zip((s_form, s_kayit, s_rapor, s_odeme), ("Yeni Kayıt", "Müşteri Kayıtları", "Raporlar", "Ödemeler")):
    defter.add(sayfa, text=ad)

def dosya_sec(ad, uzanti):
    return filedialog.asksaveasfilename(defaultextension=uzanti, initialfile=f"{ad}_{date.today():%d-%m-%Y}{uzanti}",
                                        filetypes=[(uzanti[1:].upper(), "*" + uzanti)])

def whatsapp_paylas(yol):
    if not messagebox.askyesno("Kaydedildi", "Dosya kaydedildi.\n\nWhatsApp ile paylaşılsın mı?"):
        return
    yol = os.path.abspath(yol)
    try:
        tirnakli = yol.replace("'", "''")
        for t in "\u2018\u2019":
            tirnakli = tirnakli.replace(t, t * 2)
        subprocess.run(["powershell", "-NoProfile", "-Command", f"Set-Clipboard -LiteralPath '{tirnakli}'"],
                       check=True, timeout=20, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        mesaj = "WhatsApp açılınca kişiyi seçin, Ctrl+V ile dosyayı yapıştırıp gönderin."
    except (OSError, subprocess.SubprocessError):
        mesaj = f"Dosya kopyalanamadı. WhatsApp'ta ataç simgesiyle şu dosyayı ekleyin:\n{yol}"
    messagebox.showinfo("WhatsApp ile Paylaş", mesaj)
    try:
        os.startfile("whatsapp://send")
    except (AttributeError, OSError):
        webbrowser.open("https://web.whatsapp.com")

def pdf_yaz(ad, bolumler):
    yol = dosya_sec(ad, ".pdf")
    if not yol:
        return
    try:
        from reportlab.lib import colors
        from reportlab.lib.pagesizes import A4, landscape
        from reportlab.lib.styles import getSampleStyleSheet
        from reportlab.pdfbase import pdfmetrics
        from reportlab.pdfbase.ttfonts import TTFont
        from reportlab.platypus import SimpleDocTemplate, LongTable, Paragraph, Spacer
        font = "Helvetica"
        for aday in (r"C:\Windows\Fonts\arial.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"):
            if os.path.exists(aday):
                pdfmetrics.registerFont(TTFont("Turkce", aday))
                font = "Turkce"
                break
        baslik_stili = getSampleStyleSheet()["Heading2"]
        baslik_stili.fontName = font
        icerik = []
        for baslik, sutunlar, satirlar in bolumler:
            veri = [list(sutunlar)] + [[str(h)[:22] for h in r] for r in satirlar]
            t = LongTable(veri, repeatRows=1)
            t.setStyle([("FONT", (0, 0), (-1, -1), font, 6 if len(sutunlar) > 8 else 9),
                        ("GRID", (0, 0), (-1, -1), 0.4, colors.grey),
                        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#0F172A")),
                        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                        ("LEFTPADDING", (0, 0), (-1, -1), 3), ("RIGHTPADDING", (0, 0), (-1, -1), 3)])
            icerik += [Paragraph(baslik, baslik_stili), t, Spacer(1, 10)]
        SimpleDocTemplate(yol, pagesize=landscape(A4), leftMargin=15, rightMargin=15,
                          topMargin=20, bottomMargin=20).build(icerik)
        whatsapp_paylas(yol)
    except Exception as hata:
        messagebox.showerror("PDF kaydedilemedi", str(hata))

def tablo_pdf(t, ad, baslik):
    pdf_yaz(ad, [(baslik, t["columns"], [t.item(i, "values") for i in t.get_children()])])

# ---------- KAYIT FORMU ----------
ALANLAR = [("tarih", "Tarih (GG.AA.YYYY)"), ("ad", "Müşteri Adı"), ("tel", "Telefon Numarası"),
           ("model", "Cihaz Modeli"), ("ariza", "Cihaz Arızası"), ("malzeme", "Malzeme"),
           ("usd", "Dolar Fiyatı ($)"), ("kur", "Dolar Kuru (TL)"), ("fiyat", "Müşteri Fiyatı (TL)"),
           ("yuzde", "Nezar Yüzdesi (%)")]
db.execute("CREATE TABLE IF NOT EXISTS ayar(anahtar TEXT PRIMARY KEY, deger TEXT)")
giris = {}
form = tk.Frame(s_form, bg=ZEMIN)
form.pack(fill="both", expand=True)
form.columnconfigure(0, weight=3)
form.columnconfigure(1, weight=1, minsize=250)
form.rowconfigure(0, weight=1)
sol, sag = tk.Frame(form, bg=ZEMIN), tk.Frame(form, bg=ZEMIN)
sol.grid(row=0, column=0, sticky="nsew", padx=(0, 8))
sag.grid(row=0, column=1, sticky="nsew", padx=(8, 0))

def kart(ana, baslik, renk, buyu=False):
    dis = tk.Frame(ana, bg="white", highlightbackground=renk, highlightthickness=2)
    dis.pack(fill="both", expand=buyu, pady=(0, 10))
    tk.Label(dis, text=baslik, bg=renk, fg="white", font=("Segoe UI", 12, "bold"),
             anchor="w", padx=14, pady=6).pack(fill="x")
    ic = tk.Frame(dis, bg="white", padx=8, pady=8)
    ic.pack(fill="both", expand=True)
    return ic

def kutu(ana, gen=12):
    return tk.Entry(ana, width=gen, font=("Segoe UI", 13), relief="flat", bg="#F1F5F9",
                    highlightthickness=2, highlightbackground="#CBD5E1", highlightcolor=MAVI)

def alan(ana, metin, r, c, genislik=1):
    ana.columnconfigure(c, weight=1)
    tk.Label(ana, text=metin, bg="white", fg="#334155", font=("Segoe UI", 10, "bold")
             ).grid(row=r, column=c, columnspan=genislik, sticky="w", padx=6)
    e = kutu(ana)
    e.grid(row=r + 1, column=c, columnspan=genislik, sticky="ew", padx=6, pady=(2, 8), ipady=4)
    return e

musteri = kart(sol, "👤  Müşteri Bilgileri", "#2563EB")
giris["tarih"] = alan(musteri, "Tarih", 0, 0)
giris["ad"] = alan(musteri, "Müşteri Adı", 0, 1)
giris["tel"] = alan(musteri, "Telefon Numarası", 0, 2)
cihaz = kart(sol, "📱  Cihaz Bilgileri", "#7C3AED")
giris["model"] = alan(cihaz, "Cihaz Modeli", 0, 0)
giris["ariza"] = alan(cihaz, "Cihaz Arızası", 0, 1)
giris["malzeme"] = alan(cihaz, "Malzeme", 0, 2)
ucret = kart(sol, "💰  Ücret Bilgileri", "#EA580C")
giris["usd"] = alan(ucret, "Dolar Fiyatı ($)", 0, 0)
giris["kur"] = alan(ucret, "Dolar Kuru (TL)", 0, 1)
giris["fiyat"] = alan(ucret, "Müşteri Fiyatı (TL)", 0, 2)
giris["yuzde"] = alan(ucret, "Nezar Yüzdesi (%)", 0, 3)
cevir_kart = kart(sag, "💱  Döviz Çevirici", "#0F766E")
cevir = [alan(cevir_kart, metin, 2 * n, 0) for n, metin in enumerate(("Türk Lirası", "Dolar Kuru", "Dolar ($)"))]

ozet_yazi = tk.Label(sol, bg=ZEMIN, fg="#B91C1C", font=("Segoe UI", 10, "bold"))
ozet_yazi.pack()
dugmeler = tk.Frame(sol, bg=ZEMIN)
dugmeler.pack(fill="x")

def cevirici(kaynak):
    try:
        kur = sayi(cevir[1].get(), False)
        hedef = cevir[2] if kaynak == 0 else cevir[0]
        deger = sayi(cevir[kaynak].get())
        hedef.delete(0, "end")
        if kur and cevir[kaynak].get().strip():
            hedef.insert(0, f"{deger / kur if kaynak == 0 else deger * kur:.2f}".replace(".", ","))
    except ValueError:
        pass

cevir[0].bind("<KeyRelease>", lambda e: cevirici(0))
cevir[1].bind("<KeyRelease>", lambda e: cevirici(2))
cevir[2].bind("<KeyRelease>", lambda e: cevirici(2))
duzenlenen = None

def hesapla(*_):
    try:
        usd, fiyat = sayi(giris["usd"].get()), sayi(giris["fiyat"].get())
        kur, yuzde = sayi(giris["kur"].get(), False), sayi(giris["yuzde"].get(), False)
        if yuzde > 100:
            raise ValueError
    except ValueError:
        ozet_yazi.config(text="Sayıları kontrol edin (yüzde 0-100).")
        return None
    maliyet = round(usd * kur, 2)
    kar = round(fiyat - maliyet, 2)
    nezar = round(kar * yuzde / 100, 2)
    murat = round(kar - nezar, 2)
    ozet_yazi.config(text="")
    return usd, kur, fiyat, yuzde, maliyet, kar, nezar, murat

def temizle():
    global duzenlenen
    duzenlenen = None
    yuzde = giris["yuzde"].get()
    for e in giris.values():
        e.delete(0, "end")
    giris["tarih"].insert(0, bugun())
    son = (db.execute("SELECT deger FROM ayar WHERE anahtar='kur'").fetchone()
           or db.execute("SELECT kur FROM kayit WHERE kur>0 ORDER BY id DESC").fetchone())
    kur = f"{float(son[0]):g}".replace(".", ",") if son else ""
    giris["kur"].insert(0, kur)
    cevir[1].delete(0, "end")
    cevir[1].insert(0, kur)
    giris["yuzde"].insert(0, yuzde or "50")
    kaydet_btn.config(text="Müşteri Kaydet")
    hesapla()

def kaydet():
    h = hesapla()
    try:
        tarih = iso(giris["tarih"].get())
    except ValueError:
        return messagebox.showerror("Hata", "Tarih GG.AA.YYYY şeklinde olmalı.")
    if not h or not giris["ad"].get().strip() or not giris["fiyat"].get().strip():
        return messagebox.showerror("Hata", "Müşteri adı, müşteri fiyatı ve sayıları kontrol edin.")
    if h[0] and not h[1]:
        return messagebox.showerror("Hata", "Dolar kurunu girin.")
    v = [tarih] + [giris[k].get().strip() for k in ("ad", "tel", "model", "ariza", "malzeme")] + list(h)
    with db:
        if duzenlenen:
            db.execute("UPDATE kayit SET tarih=?,ad=?,tel=?,model=?,ariza=?,malzeme=?,usd=?,kur=?,fiyat=?,"
                       "yuzde=?,maliyet=?,kar=?,nezar=?,murat=? WHERE id=?", v + [duzenlenen])
        else:
            db.execute("INSERT INTO kayit(tarih,ad,tel,model,ariza,malzeme,usd,kur,fiyat,yuzde,maliyet,kar,"
                       "nezar,murat) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)", v)
            if h[1]:
                db.execute("INSERT OR REPLACE INTO ayar VALUES('kur',?)", (str(h[1]),))
    temizle()
    yenile()
    messagebox.showinfo("Tamam", "Kayıt yapıldı.")

for k in ("usd", "kur", "fiyat", "yuzde"):
    giris[k].bind("<KeyRelease>", hesapla)
kaydet_btn = tk.Button(dugmeler, command=kaydet, bg="#16A34A", fg="white", activebackground="#15803D",
                       activeforeground="white", font=("Segoe UI", 14, "bold"), relief="flat",
                       cursor="hand2", pady=8)
kaydet_btn.pack(side="left", fill="x", expand=True)
tk.Button(dugmeler, text="Temizle", command=temizle, bg="#64748B", fg="white", relief="flat",
          font=("Segoe UI", 12, "bold"), cursor="hand2", padx=20, pady=8).pack(side="left", fill="y", padx=(8, 0))

def enter_kaydet(_):
    kaydet()
    giris["ad"].focus_set()
    return "break"

for e in giris.values():
    e.bind("<Return>", enter_kaydet)
    e.bind("<KP_Enter>", enter_kaydet)

# ---------- KAYITLAR ----------
ust = ttk.Frame(s_kayit)
ust.pack(fill="x")
ttk.Label(ust, text="Ara (ad / telefon / model):").pack(side="left")
ara = ttk.Entry(ust, width=30)
ara.pack(side="left", padx=5)
t_kayit = tablo(s_kayit, ("Tarih", "Müşteri", "Telefon", "Model", "Arıza", "Malzeme", "Dolar", "Kur",
                          "Fiyat", "Nezar %", "Maliyet", "Kâr", "Nezar", "Murat"))

def kayitlari_goster(*_):
    q = ara.get().strip().casefold()
    satirlar = []
    for r in db.execute("SELECT * FROM kayit ORDER BY tarih DESC, id DESC"):
        if q in f"{r[2]} {r[3]} {r[4]}".casefold():
            satirlar.append((r[0], (trt(r[1]), *r[2:7], f"{r[7]:g}", f"{r[8]:g}", tl(r[9]),
                                    f"{r[10]:g}", *map(tl, r[11:15]))))
    doldur(t_kayit, satirlar)

def duzenle():
    global duzenlenen
    if not t_kayit.selection():
        return
    r = db.execute("SELECT * FROM kayit WHERE id=?", (t_kayit.selection()[0],)).fetchone()
    duzenlenen = r[0]
    for (k, _), v in zip(ALANLAR, r[1:11]):
        if k == "tarih":
            v = trt(v)
        elif isinstance(v, float):
            v = str(v).replace(".", ",")
        giris[k].delete(0, "end")
        giris[k].insert(0, v)
    kaydet_btn.config(text="Değişikliği Kaydet")
    hesapla()
    defter.select(s_form)

def sil(t, tablo_adi):
    if t.selection() and messagebox.askyesno("Sil", "Seçili kayıt silinsin mi?"):
        if tablo_adi == "kayit" and duzenlenen == int(t.selection()[0]):
            temizle()
        with db:
            db.execute(f"DELETE FROM {tablo_adi} WHERE id=?", (t.selection()[0],))
        yenile()

ara.bind("<KeyRelease>", kayitlari_goster)
ttk.Button(ust, text="PDF Kaydet", style="Ana.TButton",
           command=lambda: tablo_pdf(t_kayit, "musteri_kayitlari", "Müşteri Kayıtları")).pack(side="right")
ttk.Button(ust, text="Düzenle", command=duzenle).pack(side="left", padx=5)
ttk.Button(ust, text="Sil", command=lambda: sil(t_kayit, "kayit")).pack(side="left")

# ---------- RAPORLAR ----------
def rapor_resmi(a, b, grup, yazi="arial.ttf", kalin="arialbd.ttf"):
    from PIL import Image, ImageDraw, ImageFont
    donemler, genel = {}, [0] * 6
    aylar = ("Ocak", "Şubat", "Mart", "Nisan", "Mayıs", "Haziran", "Temmuz", "Ağustos",
             "Eylül", "Ekim", "Kasım", "Aralık")
    for t, *d in db.execute("SELECT tarih,fiyat,maliyet,kar,nezar,murat FROM kayit "
                            "WHERE tarih BETWEEN ? AND ? ORDER BY tarih DESC", (a, b)):
        g = date.fromisoformat(t)
        if grup == "Haftalık":
            pzt = g - timedelta(days=g.weekday())
            ad = f"{aylar[g.month - 1]} ({pzt:%d.%m} - {pzt + timedelta(days=6):%d.%m})"
            if pzt.year != g.year or (pzt + timedelta(days=6)).year != g.year:
                ad += f" {g.year}"
        else:
            ad = f"{aylar[g.month - 1]} {g.year}" if grup == "Aylık" else str(g.year)
        satir = [1] + d
        donemler[ad] = [x + y for x, y in zip(donemler.get(ad, [0] * 6), satir)]
        genel = [x + y for x, y in zip(genel, satir)]
    img = Image.new("RGB", (1100, 560 + 30 * len(donemler)), "white")
    c = ImageDraw.Draw(img)
    f, fk, fb = ImageFont.truetype(yazi, 15), ImageFont.truetype(kalin, 15), ImageFont.truetype(kalin, 20)
    c.text((20, 15), f"Kazanç Raporu: {trt(a)} - {trt(b)}   ({genel[0]} iş)", fill="#0F172A", font=fb)
    for n, (ad, renk) in enumerate((("TOPLAM", "#0F172A"), ("MALİYET", "#F59E0B"), ("NET KÂR", "#7C3AED"),
                                    ("NEZAR", "#1D4ED8"), ("MURAT", "#047857"))):
        x = 20 + n * 214
        c.rounded_rectangle((x, 55, x + 204, 125), 10, fill=renk)
        c.text((x + 12, 67), ad, fill="white", font=f)
        c.text((x + 12, 92), tl(genel[n + 1]), fill="white", font=fb)
    dilimler = [("Maliyet", max(genel[2], 0), "#F59E0B"), ("Nezar", max(genel[4], 0), "#1D4ED8"),
                ("Murat", max(genel[5], 0), "#047857")]
    toplam = sum(d[1] for d in dilimler)
    c.text((20, 145), "Kazanç Dağılımı", fill="#0F172A", font=fb)
    if toplam:
        bas_aci = -90
        for n, (ad, deger, renk) in enumerate(dilimler):
            son_aci = bas_aci + 360 * deger / toplam
            if deger:
                c.pieslice((120, 180, 420, 480), bas_aci, son_aci, fill=renk, outline="white", width=2)
            bas_aci = son_aci
            y = 260 + n * 55
            c.rectangle((500, y, 524, y + 24), fill=renk)
            c.text((540, y + 3), f"{ad}:  {tl(deger)}   (%{deger / toplam * 100:.1f})", fill="#0F172A", font=fb)
    else:
        c.text((20, 200), "Bu aralıkta kayıt yok.", fill="#475569", font=f)
    basliklar = ("Dönem", "İş", "Toplam", "Maliyet", "Net Kâr", "Nezar", "Murat")
    satirlar = [basliklar] + [(ad, v[0], *map(tl, v[1:])) for ad, v in donemler.items()]
    satirlar.append(("TOPLAM", genel[0], *map(tl, genel[1:])))
    genislikler = (210, 55, 165, 150, 165, 150, 175)
    for n, satir in enumerate(satirlar):
        y, x = 495 + n * 30, 20
        son = n == len(satirlar) - 1
        zemin = "#0F172A" if n == 0 else "#FFF3B0" if son else "#F1F5F9" if n % 2 == 0 else "white"
        for k, (deger, gen) in enumerate(zip(satir, genislikler)):
            renk = {5: "#1D4ED8", 6: "#047857"}.get(k)
            c.rectangle((x, y, x + gen, y + 30), fill=renk if renk and n == 0 else zemin, outline="#94A3B8")
            yazi_tipi = fk if n == 0 or son or renk else f
            sol_bosluk = 8 if k == 0 or n == 0 else gen - 8 - c.textlength(str(deger), font=yazi_tipi)
            c.text((x + sol_bosluk, y + 7), str(deger), fill="white" if n == 0 else renk or "#0F172A", font=yazi_tipi)
            x += gen
    return img

ust = ttk.Frame(s_rapor)
ust.pack(fill="x", pady=(0, 6))
girisler = []
for yazi in ("Başlangıç:", "Bitiş:"):
    ttk.Label(ust, text=yazi).pack(side="left")
    e = ttk.Entry(ust, width=11)
    e.pack(side="left", padx=4)
    girisler.append(e)
bas, bit = girisler
bas.insert(0, date.today().replace(month=1, day=1).strftime("%d.%m.%Y"))
bit.insert(0, bugun())
grup = ttk.Combobox(ust, values=("Haftalık", "Aylık", "Yıllık"), state="readonly", width=9)
grup.set("Aylık")
grup.pack(side="left", padx=4)
alan = ttk.Frame(s_rapor)
alan.pack(fill="both", expand=True)
tuval = tk.Canvas(alan, bg="white", highlightthickness=0)
cubuk = ttk.Scrollbar(alan, orient="vertical", command=tuval.yview)
tuval.configure(yscrollcommand=cubuk.set)
cubuk.pack(side="right", fill="y")
tuval.pack(fill="both", expand=True)
tuval.bind("<MouseWheel>", lambda e: tuval.yview_scroll(-1 if e.delta > 0 else 1, "units"))
rapor = {}

def raporla(*_):
    try:
        a, b = iso(bas.get()), iso(bit.get())
        from PIL import ImageTk
        rapor["resim"] = rapor_resmi(a, b, grup.get())
        rapor["foto"] = ImageTk.PhotoImage(rapor["resim"])
    except ValueError:
        return messagebox.showerror("Hata", "Tarih GG.AA.YYYY şeklinde olmalı.")
    tuval.delete("all")
    tuval.create_image(0, 0, anchor="nw", image=rapor["foto"])
    tuval.configure(scrollregion=(0, 0, *rapor["resim"].size))

def aralik(gun):
    for e, v in ((bas, gun), (bit, date.today())):
        e.delete(0, "end")
        e.insert(0, v.strftime("%d.%m.%Y"))
    raporla()

def rapor_kaydet(uzanti):
    yol = dosya_sec("rapor", uzanti)
    if not yol:
        return
    try:
        rapor["resim"].save(yol)
        whatsapp_paylas(yol)
    except Exception as hata:
        messagebox.showerror("Kaydedilemedi", str(hata))

bugun_t = date.today()
ttk.Button(ust, text="Göster", style="Ana.TButton", command=raporla).pack(side="left", padx=4)
for yazi, ilk in (("Bu Hafta", bugun_t - timedelta(days=bugun_t.weekday())), ("Bu Ay", bugun_t.replace(day=1)),
                  ("Bu Yıl", bugun_t.replace(month=1, day=1))):
    ttk.Button(ust, text=yazi, command=lambda g=ilk: aralik(g)).pack(side="left")
ttk.Button(ust, text="PDF Kaydet", command=lambda: rapor_kaydet(".pdf")).pack(side="left", padx=(10, 4))
ttk.Button(ust, text="Ekran Görüntüsü Kaydet", command=lambda: rapor_kaydet(".png")).pack(side="left")
grup.bind("<<ComboboxSelected>>", raporla)

# ---------- ÖDEMELER (Murat -> Nezar) ----------
ust = ttk.Frame(s_odeme)
ust.pack(fill="x")
od = []
for yazi, genislik in (("Tarih:", 12), ("Tutar (TL):", 12), ("Açıklama:", 40)):
    ttk.Label(ust, text=yazi).pack(side="left")
    e = ttk.Entry(ust, width=genislik)
    e.pack(side="left", padx=5)
    od.append(e)
od[0].insert(0, bugun())

def odeme_ekle():
    try:
        tarih, tutar = iso(od[0].get()), sayi(od[1].get())
        if tutar <= 0:
            raise ValueError
    except ValueError:
        return messagebox.showerror("Hata", "Tarih (GG.AA.YYYY) ve tutarı kontrol edin.")
    with db:
        db.execute("INSERT INTO odeme VALUES(NULL,?,?,?)", (tarih, tutar, od[2].get().strip()))
    od[1].delete(0, "end")
    od[2].delete(0, "end")
    yenile()

ttk.Button(ust, text="Ödeme Ekle", style="Ana.TButton", command=odeme_ekle).pack(side="left")

arac = ttk.Frame(s_odeme)
arac.pack(fill="x", pady=(10, 0))
ttk.Label(arac, text="Rapor:").pack(side="left")
odeme_grup = ttk.Combobox(arac, values=("Aylık", "Haftalık"), state="readonly", width=10)
odeme_grup.set("Aylık")
odeme_grup.pack(side="left", padx=5)
bakiye = ttk.Label(s_odeme, font=("Segoe UI", 11, "bold"))
kutular = tk.Frame(s_odeme, bg=ZEMIN)
kutular.pack(fill="x", pady=10)
odeme_kutulari = []
for n, (baslik, renk) in enumerate((("NEZAR'IN PAYI", "#2563EB"), ("MURAT'IN ÖDEDİĞİ", "#059669"),
                                    ("KALAN ÖDEME", "#DC2626"))):
    karo = tk.Frame(kutular, bg=renk, padx=18, pady=12)
    karo.grid(row=0, column=n, sticky="ew", padx=5)
    kutular.columnconfigure(n, weight=1, uniform="odeme")
    tk.Label(karo, text=baslik, bg=renk, fg="white", font=("Segoe UI", 11, "bold")).pack(anchor="w")
    odeme_kutulari.append(tk.Label(karo, bg=renk, fg="white", font=("Segoe UI", 22, "bold")))
    odeme_kutulari[n].pack(anchor="w")

kutu = ttk.Frame(s_odeme)
kutu.pack(fill="both", expand=True)
t_odeme = ttk.Treeview(kutu, columns=("Tarih", "Tutar", "Açıklama"), show="tree headings")
for sutun, baslik, gen in (("#0", "Dönem", 280), ("Tarih", "Tarih", 120), ("Tutar", "Tutar", 170),
                           ("Açıklama", "Açıklama", 500)):
    t_odeme.heading(sutun, text=baslik, anchor="w")
    t_odeme.column(sutun, width=gen, anchor="e" if sutun == "Tutar" else "w")
t_odeme.tag_configure("grup", background="#DBEAFE", font=("Segoe UI", 10, "bold"))
kaydirma = ttk.Scrollbar(kutu, orient="vertical", command=t_odeme.yview)
t_odeme.configure(yscrollcommand=kaydirma.set)
kaydirma.pack(side="right", fill="y")
t_odeme.pack(fill="both", expand=True)
AY_ADLARI = ("Ocak", "Şubat", "Mart", "Nisan", "Mayıs", "Haziran", "Temmuz", "Ağustos",
             "Eylül", "Ekim", "Kasım", "Aralık")

def grup_ac(kimlik, acik):
    ad = t_odeme.item(kimlik, "text")[2:]
    t_odeme.item(kimlik, open=acik, text=("− " if acik else "+ ") + ad)

def odemeleri_goster(*_):
    aciklar = {k for k in t_odeme.get_children() if t_odeme.item(k, "open")}
    t_odeme.delete(*t_odeme.get_children())
    gruplar = {}
    for r in db.execute("SELECT * FROM odeme ORDER BY tarih DESC, id DESC"):
        g = date.fromisoformat(r[1])
        if odeme_grup.get() == "Aylık":
            anahtar, ad = f"g{g:%Y%m}", f"{AY_ADLARI[g.month - 1]} {g.year}"
        else:
            pzt = g - timedelta(days=g.weekday())
            anahtar, ad = f"h{pzt:%Y%m%d}", f"{pzt:%d.%m.%Y} - {pzt + timedelta(days=6):%d.%m.%Y}"
        gruplar.setdefault((anahtar, ad), []).append(r)
    for (anahtar, ad), liste in gruplar.items():
        t_odeme.insert("", "end", iid=anahtar, text="+ " + ad, tags=("grup",),
                       values=("", tl(sum(r[2] for r in liste)), f"{len(liste)} ödeme"))
        for r in liste:
            t_odeme.insert(anahtar, "end", iid=str(r[0]), values=(trt(r[1]), tl(r[2]), r[3]))
        if anahtar in aciklar:
            grup_ac(anahtar, True)

def odeme_tikla(e):
    kimlik = t_odeme.identify_row(e.y)
    if kimlik and t_odeme.get_children(kimlik):
        grup_ac(kimlik, not t_odeme.item(kimlik, "open"))
        t_odeme.selection_set(kimlik)
        return "break"

def odeme_sil():
    secili = t_odeme.selection()
    if not secili or not secili[0].isdigit():
        return messagebox.showinfo("Sil", "Önce + ile dönemi açıp silinecek ödemeyi seçin.")
    sil(t_odeme, "odeme")

def odeme_pdf():
    satirlar = []
    for g in t_odeme.get_children():
        satirlar.append((t_odeme.item(g, "text")[2:], "TOPLAM", *t_odeme.item(g, "values")[1:]))
        satirlar += [("", *t_odeme.item(c, "values")) for c in t_odeme.get_children(g)]
    pdf_yaz("odemeler", [(f"{odeme_grup.get()} Ödeme Raporu - {bakiye.cget('text')}",
                          ("Dönem", "Tarih", "Tutar", "Açıklama"), satirlar)])

t_odeme.bind("<Button-1>", odeme_tikla)
t_odeme.bind("<Double-1>", odeme_tikla)
odeme_grup.bind("<<ComboboxSelected>>", odemeleri_goster)
ttk.Button(arac, text="Seçili Ödemeyi Sil", command=odeme_sil).pack(side="left", padx=5)
ttk.Button(arac, text="PDF Kaydet", command=odeme_pdf).pack(side="right")

def yenile():
    kayitlari_goster()
    raporla()
    odemeleri_goster()
    pay = db.execute("SELECT COALESCE(SUM(nezar),0) FROM kayit").fetchone()[0]
    odenen = db.execute("SELECT COALESCE(SUM(tutar),0) FROM odeme").fetchone()[0]
    bakiye.config(text=f"Nezar toplam payı: {tl(pay)}    Murat'ın ödediği: {tl(odenen)}    "
                       f"Kalan: {tl(pay - odenen)}")
    for etiket, deger in zip(odeme_kutulari, (pay, odenen, pay - odenen)):
        etiket.config(text=tl(deger))

temizle()
yenile()
# ---------- ÖDEME GÖRÜNTÜSÜ ----------
def odeme_goruntu():
    yol = dosya_sec("odemeler", ".png")
    if not yol:
        return
    def cek():
        try:
            from PIL import ImageGrab
            pencere.lift()
            pencere.update()
            x, y = s_odeme.winfo_rootx(), s_odeme.winfo_rooty()
            ImageGrab.grab((x, y, x + s_odeme.winfo_width(), y + s_odeme.winfo_height())).save(yol)
            whatsapp_paylas(yol)
        except Exception as hata:
            messagebox.showerror("Kaydedilemedi", str(hata))
    pencere.after(600, cek)

ttk.Button(arac, text="Ekran Görüntüsü / WhatsApp", command=odeme_goruntu).pack(side="right", padx=5)

# ---------- YEDEKLEME VE E-POSTA ----------
ALICI = "doctormobile0333@gmail.com"
AYAR_KLASORU = os.path.join(os.environ.get("LOCALAPPDATA", os.path.expanduser("~")), "MusteriKayit")
os.makedirs(AYAR_KLASORU, exist_ok=True)
SIFRE_DOSYASI = os.path.join(AYAR_KLASORU, "mail.key")
GONDERIM_DOSYASI = os.path.join(AYAR_KLASORU, "son_gonderim.txt")
mesajlar = queue.Queue()

def oku(yol):
    try:
        with open(yol, encoding="utf-8") as f:
            return f.read().strip()
    except OSError:
        return ""

def yaz_dosya(yol, metin):
    with open(yol, "w", encoding="utf-8") as f:
        f.write(metin)

def yedek_al():
    klasor = os.path.join(KLASOR, "yedek")
    os.makedirs(klasor, exist_ok=True)
    hedef = os.path.join(klasor, f"musteri_{date.today():%Y-%m-%d}.db")
    kaynak, kopya = sqlite3.connect(os.path.join(KLASOR, "musteri.db")), sqlite3.connect(hedef)
    with kopya:
        kaynak.backup(kopya)
    kaynak.close()
    kopya.close()
    for eski in sorted(f for f in os.listdir(klasor) if f.startswith("musteri_"))[:-30]:
        os.remove(os.path.join(klasor, eski))
    return hedef

def mail_gonder(zorla):
    try:
        yol = yedek_al()
        sifre = oku(SIFRE_DOSYASI)
        if not sifre:
            return mesajlar.put("Yedek alındı. E-posta için Gmail uygulama şifresi girilmedi.")
        if not zorla and oku(GONDERIM_DOSYASI) == date.today().isoformat():
            return mesajlar.put("Bugünkü yedek e-postası zaten gönderildi.")
        paket = io.BytesIO()
        with zipfile.ZipFile(paket, "w", zipfile.ZIP_DEFLATED) as z:
            z.write(yol, os.path.basename(yol))
        m = EmailMessage()
        m["From"] = m["To"] = ALICI
        m["Subject"] = f"Müşteri veritabanı yedeği {date.today():%d.%m.%Y}"
        m.set_content("Veritabanı yedeği ektedir.")
        m.add_attachment(paket.getvalue(), maintype="application", subtype="zip",
                         filename=os.path.basename(yol) + ".zip")
        with smtplib.SMTP_SSL("smtp.gmail.com", 465, timeout=30, context=ssl.create_default_context()) as sunucu:
            sunucu.login(ALICI, sifre)
            sunucu.send_message(m)
        yaz_dosya(GONDERIM_DOSYASI, date.today().isoformat())
        mesajlar.put(f"Yedek {ALICI} adresine gönderildi.")
    except Exception as hata:
        mesajlar.put(f"Yedekleme / e-posta hatası: {hata}")

def yedekle(zorla=False):
    yedek_durum.config(text="Yedekleniyor...")
    threading.Thread(target=mail_gonder, args=(zorla,), daemon=True).start()

def mesaj_izle():
    while not mesajlar.empty():
        yedek_durum.config(text=mesajlar.get())
    pencere.after(500, mesaj_izle)

def sifre_kaydet():
    sifre = sifre_kutusu.get().replace(" ", "")
    if sifre:
        yaz_dosya(SIFRE_DOSYASI, sifre)
        sifre_kutusu.delete(0, "end")
        yedekle(True)

# ---------- GÜNCELLEME ----------
def guncelle():
    if not REPO or not getattr(sys, "frozen", False):
        return messagebox.showinfo("Güncelleme", "Güncelleme yalnızca GitHub'da üretilen exe ile çalışır.")
    try:
        istek = urllib.request.Request(f"https://api.github.com/repos/{REPO}/releases/latest",
                                       headers={"User-Agent": "MusteriKayit"})
        with urllib.request.urlopen(istek, timeout=20) as cevap:
            son = json.load(cevap)
        yeni = int(son["tag_name"].lstrip("v"))
        if yeni <= SURUM:
            return messagebox.showinfo("Güncelleme", f"Programınız güncel (sürüm {SURUM}).")
        if not messagebox.askyesno("Güncelleme", f"Sürüm {yeni} hazır. Şimdi güncellensin mi?"):
            return
        dosya = next(a for a in son["assets"] if a["name"] == "MusteriKayit.exe")
        exe = sys.executable
        urllib.request.urlretrieve(dosya["browser_download_url"], exe + ".yeni")
        if os.path.getsize(exe + ".yeni") != dosya["size"]:
            raise OSError("İndirme eksik kaldı, tekrar deneyin.")
        yedek_al()
        os.replace(exe, exe + ".eski")
        try:
            os.replace(exe + ".yeni", exe)
        except OSError:
            os.replace(exe + ".eski", exe)
            raise
        subprocess.Popen([exe], env={**os.environ, "PYINSTALLER_RESET_ENVIRONMENT": "1"})
        pencere.destroy()
    except Exception as hata:
        messagebox.showerror("Güncellenemedi", str(hata))

# ---------- HAKKINDA ----------
s_hakkinda = ttk.Frame(defter, padding=20)
defter.add(s_hakkinda, text="Hakkında")

def bolum(baslik):
    k = ttk.LabelFrame(s_hakkinda, text=baslik, padding=14)
    k.pack(fill="x", pady=8)
    return k

k = bolum("Program Hakkında")
ttk.Label(k, text="Müşteri Kayıt ve Kazanç Takibi: müşteri kayıtları, raporlar ve ödemeler.").pack(anchor="w")
ttk.Label(k, text=f"Sürüm: {SURUM or 'yerel'}", font=("Segoe UI", 14, "bold")).pack(anchor="w", pady=6)
ttk.Button(k, text="Güncelle", style="Ana.TButton", command=guncelle).pack(anchor="w")
k = bolum("Otomatik Yedekleme")
ttk.Label(k, text=f"Her gün ilk açılışta yedek alınır ve {ALICI} adresine gönderilir.").pack(anchor="w")
ttk.Label(k, text="Gmail uygulama şifresi (bir kez girilir):").pack(anchor="w", pady=(8, 2))
sifre_kutusu = ttk.Entry(k, show="*", width=30)
sifre_kutusu.pack(anchor="w")
ttk.Button(k, text="Şifreyi Kaydet", command=sifre_kaydet).pack(anchor="w", pady=6)
ttk.Button(k, text="Şimdi Yedekle ve Gönder", command=lambda: yedekle(True)).pack(anchor="w")
yedek_durum = ttk.Label(k, wraplength=800)
yedek_durum.pack(anchor="w", pady=6)

try:
    os.remove(sys.executable + ".eski") if getattr(sys, "frozen", False) else None
except OSError:
    pass
mesaj_izle()
yedekle()

pencere.mainloop()
