import socket, base64, csv, hashlib, hmac, io, json, os, queue, re, smtplib, sqlite3, ssl, subprocess, sys, threading, time, webbrowser, zipfile
import urllib.error, urllib.request
import xml.etree.ElementTree as ET
from email.message import EmailMessage
try:
    from surum import SURUM, REPO  # GitHub derlemesi oluşturur
except ImportError:
    SURUM, REPO = 0, ""
import hashlib
import tkinter as tk
from tkinter import ttk, messagebox, filedialog, simpledialog
from datetime import date, datetime, timedelta

KLASOR = os.path.dirname(sys.executable if getattr(sys, "frozen", False) else os.path.abspath(__file__))
db = sqlite3.connect(os.path.join(KLASOR, "musteri.db"))
db.executescript("""
CREATE TABLE IF NOT EXISTS kayit(id INTEGER PRIMARY KEY, tarih TEXT, ad TEXT, tel TEXT, model TEXT,
 ariza TEXT, malzeme TEXT, usd REAL, kur REAL, fiyat REAL, yuzde REAL,
 maliyet REAL, kar REAL, nezar REAL, murat REAL);
CREATE TABLE IF NOT EXISTS odeme(id INTEGER PRIMARY KEY, tarih TEXT, tutar REAL, aciklama TEXT);
""")

db.execute("CREATE TABLE IF NOT EXISTS bekleyen(id INTEGER PRIMARY KEY, tarih TEXT, ad TEXT, tel TEXT, "
           "model TEXT, ariza TEXT, malzeme TEXT)")
for _tablo in ("kayit", "bekleyen"):  # eski veritabanlarına yeni sütunlar
    _var = {r[1] for r in db.execute(f"PRAGMA table_info({_tablo})")}
    for _sutun in ("sifre", "desen"):
        if _sutun not in _var:
            db.execute(f"ALTER TABLE {_tablo} ADD COLUMN {_sutun} TEXT")
for _tablo, _sutun, _tur in (("kayit", "personel", "TEXT"), ("kayit", "onayli", "INTEGER"),
                            ("bekleyen", "fiyat", "REAL"), ("bekleyen", "personel", "TEXT")):
    if _sutun not in {r[1] for r in db.execute(f"PRAGMA table_info({_tablo})")}:
        db.execute(f"ALTER TABLE {_tablo} ADD COLUMN {_sutun} {_tur}")
db.commit()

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

TEL_ON = "+90 5"

def tel_bicim(t):
    d = re.sub(r"\D", "", t)
    if len(d) == 12 and d.startswith("90"):
        d = d[2:]
    elif len(d) == 11 and d.startswith("0"):
        d = d[1:]
    if len(d) == 10 and d[0] == "5":
        return f"+90 {d[:3]} {d[3:6]} {d[6:8]} {d[8:]}"
    return t

def tel_yaz(metin):
    if metin.startswith(TEL_ON):
        d = re.sub(r"\D", "", metin[len(TEL_ON):])
    elif metin.startswith("+") and len(re.sub(r"\D", "", metin)) < 12:
        d = ""
    else:
        d = re.sub(r"\D", "", metin)
    for on in ("905", "05", "5"):
        if len(d) > 9 and d.startswith(on):
            d = d[len(on):]
            break
    d = d[:9]
    parcalar = [p for p in (d[2:5], d[5:7], d[7:9]) if p]
    return " ".join([TEL_ON + d[:2]] + parcalar)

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

# ---------- TEK KOPYA: program açıkken ikincisi açılmaz ----------
tek_kopya = socket.socket()
for deneme in range(10):  # güncellemeden sonra eski program kapanana kadar bekler
    try:
        tek_kopya.bind(("127.0.0.1", 47654))
        break
    except OSError:
        time.sleep(0.5)
else:
    uyari_kok = tk.Tk()
    uyari_kok.withdraw()
    messagebox.showwarning("Program zaten açık", "Müşteri Kayıt programı zaten çalışıyor.\n"
                           "İkinci kez açılamaz; görev çubuğundan açık olan pencereye geçin.")
    sys.exit()

# ---------- GÜNCELLEMEDEN KALAN ESKİ DOSYA ----------
def gizle(yol):
    """Windows'ta dosyayı gizli yapar."""
    try:
        import ctypes
        ctypes.windll.kernel32.SetFileAttributesW(yol, 2)
    except Exception:
        pass

def eski_temizle():
    if not getattr(sys, "frozen", False):
        return
    eski = sys.executable + ".eski"

    def calis():
        for _ in range(60):  # eski program tam kapanana kadar silinemez
            if not os.path.exists(eski):
                return
            gizle(eski)
            try:
                os.remove(eski)
            except OSError:
                time.sleep(1)
    threading.Thread(target=calis, daemon=True).start()

eski_temizle()

pencere = tk.Tk()
pencere.title("Müşteri Kayıt Programı")
pencere.geometry("1360x760")
pencere.minsize(1100, 640)
try:
    pencere.state("zoomed")
except tk.TclError:
    pass
pencere.withdraw()  # giriş yapılana kadar gizli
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
stil.configure("TNotebook", tabposition="n")  # menüler ortada
stil.configure("TNotebook.Tab", padding=(22, 9), font=("Segoe UI", 10, "bold"))

dugme_resimleri = []

def yuvarlak_dugme(ad, renk, uzerinde, basili, yazi="white", punto=10):
    """Yuvarlak köşeli ttk düğme stili oluşturur."""
    from PIL import Image, ImageDraw, ImageTk
    def resim(dolgu):
        img = Image.new("RGBA", (128, 128), (0, 0, 0, 0))
        ImageDraw.Draw(img).rounded_rectangle((0, 0, 127, 127), 44, fill=dolgu)
        foto = ImageTk.PhotoImage(img.resize((32, 32), Image.LANCZOS))
        dugme_resimleri.append(foto)
        return foto
    oge = f"Yuvarlak{len(dugme_resimleri)}.button"
    stil.element_create(oge, "image", resim(renk), ("disabled", resim("#CBD5E1")), ("pressed", resim(basili)),
                        ("active", resim(uzerinde)), border=12, sticky="nsew")
    stil.layout(ad, [(oge, {"sticky": "nsew", "children": [("Button.padding", {
        "sticky": "nsew", "children": [("Button.label", {"sticky": "nsew"})]})]})])
    stil.configure(ad, background=ZEMIN, foreground=yazi, padding=(8, 1), anchor="center",
                   font=("Segoe UI", punto, "bold"))
    stil.map(ad, background=[("active", ZEMIN)], foreground=[("disabled", "#F8FAFC")])

def yuvarlak_menu():
    from PIL import Image, ImageDraw, ImageTk
    def resim(dolgu):  # kenarlardaki boşluk menü düğmelerini ayırır
        img = Image.new("RGBA", (160, 144), (0, 0, 0, 0))
        ImageDraw.Draw(img).rounded_rectangle((16, 4, 143, 139), 48, fill=dolgu)
        foto = ImageTk.PhotoImage(img.resize((40, 36), Image.LANCZOS))
        dugme_resimleri.append(foto)
        return foto
    stil.element_create("Menu.tab", "image", resim("#E2E8F0"), ("selected", resim(MAVI)),
                        ("active", resim("#CBD5E1")), border=(16, 12), sticky="nsew")
    stil.layout("TNotebook.Tab", [("Menu.tab", {"sticky": "nsew", "children": [("Notebook.padding", {
        "sticky": "nsew", "children": [("Notebook.label", {"sticky": ""})]})]})])
    stil.configure("TNotebook", tabmargins=(0, 6, 0, 6), lightcolor=ZEMIN, darkcolor=ZEMIN, bordercolor=ZEMIN)
    stil.configure("TNotebook.Tab", background=ZEMIN, padding=(12, 2))
    stil.map("TNotebook.Tab", background=[("selected", ZEMIN), ("active", ZEMIN)],
             foreground=[("selected", "white")], padding=[("selected", (12, 2))], expand=[("selected", (0, 0, 0, 0))])

yuvarlak_menu()
yuvarlak_dugme("TButton", "#E2E8F0", "#CBD5E1", "#94A3B8", KOYU)
yuvarlak_dugme("Ana.TButton", MAVI, "#1D4ED8", "#1E40AF")
yuvarlak_dugme("Yesil.TButton", "#16A34A", "#15803D", "#166534", punto=14)
yuvarlak_dugme("Gri.TButton", "#64748B", "#475569", "#334155", punto=12)
yuvarlak_dugme("Turuncu.TButton", "#EA580C", "#C2410C", "#9A3412", punto=12)
stil.configure("Treeview", rowheight=28, background="white", fieldbackground="white")
stil.map("Treeview", background=[("selected", MAVI)], foreground=[("selected", "white")])
stil.configure("Treeview.Heading", background=KOYU, foreground="white", padding=6, font=("Segoe UI", 10, "bold"))
stil.map("Treeview.Heading", background=[("active", "#1E293B")])
IKON_B64 = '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'
simge = tk.PhotoImage(data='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')
pencere.iconphoto(True, simge)
logo_kucuk = tk.PhotoImage(data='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')
logo_buyuk = tk.PhotoImage(data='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')
baslik_cubugu = tk.Frame(pencere, bg="white")
baslik_cubugu.pack(fill="x")
tk.Label(baslik_cubugu, image=logo_kucuk, bg="white").pack(side="left", padx=16, pady=4)
tk.Label(baslik_cubugu, text="Müşteri Kayıt ve Kazanç Takibi", bg="white", fg=KOYU,
         font=("Segoe UI", 15, "bold")).pack(side="right", padx=20)
tk.Frame(pencere, bg="#F07800", height=4).pack(fill="x")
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

def desen_noktasi(n, boy):
    return (n % 3 + 0.5) * boy / 3, (n // 3 + 0.5) * boy / 3

class DesenKutusu(tk.Canvas):
    """3x3 ekran kilidi deseni. Noktalar 1-9 arası numaralanır."""
    def __init__(self, ana, boy=180):
        super().__init__(ana, width=boy, height=boy, bg="#F1F5F9", highlightthickness=1,
                         highlightbackground="#CBD5E1", cursor="hand2")
        self.boy, self.yol = boy, []
        self.degisti = None  # fareyle çizilince çağrılır
        self.bind("<Button-1>", self.dokun)
        self.bind("<B1-Motion>", self.dokun)
        self.ciz()

    def dokun(self, e):
        for n in range(9):
            x, y = desen_noktasi(n, self.boy)
            if (e.x - x) ** 2 + (e.y - y) ** 2 <= (self.boy / 8) ** 2 and n not in self.yol:
                if self.yol:  # aradaki atlanan nokta da desene girer
                    son = self.yol[-1]
                    satir, sutun = son // 3 + n // 3, son % 3 + n % 3
                    orta = satir // 2 * 3 + sutun // 2
                    if satir % 2 == 0 and sutun % 2 == 0 and orta not in self.yol:
                        self.yol.append(orta)
                self.yol.append(n)
                self.ciz()
                if self.degisti:
                    self.degisti()

    def ciz(self):
        self.delete("all")
        for a, b in zip(self.yol, self.yol[1:]):
            self.create_line(*desen_noktasi(a, self.boy), *desen_noktasi(b, self.boy), fill="#2563EB", width=4,
                             arrow="last", arrowshape=(16, 18, 6))
        r = self.boy / 16
        for n in range(9):
            x, y = desen_noktasi(n, self.boy)
            renk = "#16A34A" if self.yol[:1] == [n] else "#2563EB" if n in self.yol else "#94A3B8"
            self.create_oval(x - r, y - r, x + r, y + r, fill=renk, outline="")
            if n in self.yol:
                self.create_text(x, y, text=str(self.yol.index(n) + 1), fill="white",
                                 font=("Segoe UI", 8, "bold"))

    def al(self):
        return "-".join(str(n + 1) for n in self.yol)

    def yaz(self, metin):
        self.yol = [int(n) - 1 for n in (metin or "").split("-") if n]
        self.ciz()

    def temizle(self):
        self.yaz("")

def desen_bagla(kutu_sifre, desen):
    """Şifre yazılınca desen çizilir, desen çizilince şifre yazılır."""
    def sifreden(*_):
        m = kutu_sifre.get().strip()
        # yalnızca 1-9 arası, tekrarsız rakamlar desene çevrilebilir
        uygun = m and set(m) <= set("123456789") and len(set(m)) == len(m)
        desen.yaz("-".join(m) if uygun else "")

    def desenden():
        kutu_sifre.delete(0, "end")
        kutu_sifre.insert(0, desen.al().replace("-", ""))

    desen.degisti = desenden
    kutu_sifre.bind("<KeyRelease>", sifreden, add="+")
    for olay in ("<<Paste>>", "<<Cut>>"):
        kutu_sifre.bind(olay, lambda e: kutu_sifre.after_idle(sifreden), add="+")

def desen_sil(kutu_sifre, desen):
    if desen.yol and kutu_sifre.get() == desen.al().replace("-", ""):
        kutu_sifre.delete(0, "end")
    desen.temizle()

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
kilit_kart = kart(sag, "🔑  Cihaz Kilidi", "#475569")
admin_sifre = alan(kilit_kart, "Cihaz Şifresi", 0, 0)
admin_desen = DesenKutusu(kilit_kart, 150)
admin_desen.grid(row=2, column=0)
desen_bagla(admin_sifre, admin_desen)
for _olay in ("<Return>", "<KP_Enter>"):
    admin_sifre.bind(_olay, lambda e: enter_kaydet(e))
ttk.Button(kilit_kart, text="Deseni Temizle", command=lambda: desen_sil(admin_sifre, admin_desen)).grid(row=3, column=0, pady=(4, 0))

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
onaylanan = None  # onaylanmakta olan bekleyen kaydın numarası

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
    global duzenlenen, onaylanan
    duzenlenen = onaylanan = None
    yuzde = giris["yuzde"].get()
    for e in giris.values():
        e.delete(0, "end")
    admin_sifre.delete(0, "end")
    admin_desen.temizle()
    kopya_btn.pack_forget()
    giris["tarih"].insert(0, bugun())
    giris["tel"].insert(0, TEL_ON)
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
    if v[2] == TEL_ON:
        v[2] = ""
    elif v[2].startswith(TEL_ON) and len(v[2]) != 17:
        return messagebox.showerror("Hata", "Telefon numarası eksik: +90 5XX XXX XX XX")
    bekleyen_no = kimlik_degisti.get(onaylanan, onaylanan)
    if onaylanan and not db.execute("SELECT 1 FROM bekleyen WHERE id=?", (bekleyen_no,)).fetchone():
        if not messagebox.askyesno("Uyarı", "Bu bekleyen kayıt başka bir cihazda onaylanmış veya reddedilmiş.\n"
                                   "Yine de kaydedilsin mi?"):
            return
    with db:
        if duzenlenen:
            db.execute("UPDATE kayit SET tarih=?,ad=?,tel=?,model=?,ariza=?,malzeme=?,usd=?,kur=?,fiyat=?,"
                       "yuzde=?,maliyet=?,kar=?,nezar=?,murat=? WHERE id=?", v + [duzenlenen])
        else:
            istek_kaydi = db.execute("SELECT personel, kapora FROM bekleyen WHERE id=?", (bekleyen_no,)).fetchone()
            db.execute("INSERT INTO kayit(tarih,ad,tel,model,ariza,malzeme,usd,kur,fiyat,yuzde,maliyet,kar,"
                       "nezar,murat,sifre,desen,personel,onayli,kapora,kalan) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                       v + [admin_sifre.get().strip(), admin_desen.al(),
                            (istek_kaydi and istek_kaydi[0]) or "", 1 if onaylanan else 0,
                             (istek_kaydi and istek_kaydi[1]) or 0,
                             round(v[8] - istek_kaydi[1], 2) if istek_kaydi and istek_kaydi[1] else 0])
            if onaylanan:
                db.execute("DELETE FROM bekleyen WHERE id=?", (bekleyen_no,))
        if duzenlenen:
            db.execute("UPDATE kayit SET sifre=?,desen=? WHERE id=?",
                       (admin_sifre.get().strip(), admin_desen.al(), duzenlenen))
    temizle()
    yenile()
    bekleyenleri_goster()
    messagebox.showinfo("Tamam", "Kayıt yapıldı.")

for k in ("usd", "kur", "fiyat", "yuzde"):
    giris[k].bind("<KeyRelease>", hesapla)
kaydet_btn = ttk.Button(dugmeler, command=kaydet, style="Yesil.TButton", cursor="hand2")
kaydet_btn.pack(side="left", fill="x", expand=True)
ttk.Button(dugmeler, text="Temizle", command=temizle, style="Gri.TButton", cursor="hand2"
           ).pack(side="left", fill="y", padx=(8, 0))

def enter_kaydet(_):
    kaydet()
    giris["ad"].focus_set()
    return "break"

for e in giris.values():
    e.bind("<Return>", enter_kaydet)
    e.bind("<KP_Enter>", enter_kaydet)

def tel_duzelt(e):
    if e.keysym in ("Left", "Right", "Home", "End", "Tab", "Return", "KP_Enter", "Shift_L", "Shift_R",
                    "Control_L", "Control_R"):
        return
    kutu_tel = giris["tel"]
    eski = kutu_tel.get()
    yeni = tel_yaz(eski)
    if yeni != eski:
        kutu_tel.delete(0, "end")
        kutu_tel.insert(0, yeni)
        kutu_tel.icursor("end")

giris["tel"].bind("<KeyRelease>", tel_duzelt)
giris["tel"].bind("<<Paste>>", lambda e: pencere.after_idle(lambda: tel_duzelt(type("O", (), {"keysym": ""}))), add="+")

def kur_sakla(kutu_kur):
    try:
        kur = sayi(kutu_kur.get(), False)
    except ValueError:
        return
    if kur and not duzenlenen:
        with db:
            db.execute("INSERT OR REPLACE INTO ayar VALUES('kur',?)", (str(kur),))

for k_kutu in (giris["kur"], cevir[1]):
    k_kutu.bind("<KeyRelease>", lambda e: kur_sakla(e.widget), add="+")
    k_kutu.bind("<<Paste>>", lambda e: pencere.after_idle(kur_sakla, e.widget), add="+")

def kopya_olustur():
    global duzenlenen
    eski, duzenlenen = duzenlenen, None
    if kaydet():
        duzenlenen = eski

kopya_btn = ttk.Button(dugmeler, text="Ekstra Kopya Oluştur", command=kopya_olustur, style="Turuncu.TButton",
                       cursor="hand2")

# ---------- KAYITLAR ----------
ust = ttk.Frame(s_kayit)
ust.pack(fill="x")
ttk.Label(ust, text="Ara (ad / telefon / model):").pack(side="left")
ara = ttk.Entry(ust, width=30)
ara.pack(side="left", padx=5)
odenmeyen = tk.BooleanVar()
ttk.Checkbutton(ust, text="Ödeme alınmayanları listele", variable=odenmeyen,
                command=lambda: kayitlari_goster()).pack(side="left", padx=10)
odenmeyen_toplam = ttk.Label(ust, foreground="#DC2626", font=("Segoe UI", 10, "bold"))
odenmeyen_toplam.pack(side="left")
t_kayit = tablo(s_kayit, ("Tarih", "Müşteri", "Telefon", "Model", "Arıza", "Malzeme", "Dolar", "Kur",
                          "Fiyat", "Nezar %", "Maliyet", "Kâr", "Nezar", "Murat", "Kapora", "Kalan"))

for sutun in ("kapora", "kalan", "odendi"):
    if sutun not in [c[1] for c in db.execute("PRAGMA table_info(kayit)")]:
        db.execute(f"ALTER TABLE kayit ADD COLUMN {sutun} REAL DEFAULT 0")
        db.commit()

def kayitlari_goster(*_):
    q = ara.get().strip().casefold()
    satirlar = []
    kaporalar = dict(db.execute("SELECT id, kapora FROM kayit WHERE kapora>0"))
    for r in db.execute("SELECT * FROM kayit ORDER BY tarih DESC, id DESC"):
        if q in f"{r[2]} {r[3]} {tel_bicim(r[3] or '')} {r[4]}".casefold():
            satirlar.append((r[0], (trt(r[1]), r[2], tel_bicim(r[3] or ""), *r[4:7], f"{r[7]:g}", f"{r[8]:g}", tl(r[9]),
                                    f"{r[10]:g}", *map(tl, r[11:15]),
                                    *((tl(kaporalar[r[0]]), tl((r[9] or 0) - kaporalar[r[0]]))
                                      if r[0] in kaporalar else ("", "")))))
    odenmeyen_toplam.config(text="")
    if odenmeyen.get():
        # onaydan veya siparişten gelen ve ödemesi işaretlenmemiş kayıtlar (eski Excel kayıtları sayılmaz)
        borclu = {i: (fiyat or 0) - (kapora or 0) for i, fiyat, kapora in db.execute(
            "SELECT id, fiyat, kapora FROM kayit WHERE IFNULL(odendi,0)<>1 AND (onayli=1 OR kapora>0)")}
        satirlar = [r for r in satirlar if r[0] in borclu]
        odenmeyen_toplam.config(text=f"{len(satirlar)} kayıt, kalan: {tl(sum(borclu[r[0]] for r in satirlar))}")
    doldur(t_kayit, satirlar)
    for (kimlik,) in db.execute("SELECT id FROM kayit WHERE odendi=1"):
        if t_kayit.exists(str(kimlik)):
            t_kayit.item(str(kimlik), tags=("odendi",))

def duzenle():
    global duzenlenen, onaylanan
    if not t_kayit.selection():
        return
    onaylanan = None
    r = db.execute("SELECT * FROM kayit WHERE id=?", (t_kayit.selection()[0],)).fetchone()
    duzenlenen = r[0]
    for (k, _), v in zip(ALANLAR, r[1:11]):
        if k == "tarih":
            v = trt(v)
        elif isinstance(v, float):
            v = str(v).replace(".", ",")
        giris[k].delete(0, "end")
        giris[k].insert(0, v)
    numara = tel_bicim(r[3] or "") or TEL_ON
    giris["tel"].delete(0, "end")
    giris["tel"].insert(0, numara)
    admin_sifre.delete(0, "end")
    kilit = db.execute("SELECT sifre, desen FROM kayit WHERE id=?", (duzenlenen,)).fetchone()
    admin_sifre.insert(0, kilit[0] or "")
    admin_desen.yaz(kilit[1])
    kaydet_btn.config(text="Değişikliği Kaydet")
    kopya_btn.pack(side="left", fill="y", padx=(8, 0))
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
def rapor_resmi(a, b, grup, acik=(), karsi=None, yazi="arial.ttf", kalin="arialbd.ttf"):
    from PIL import Image, ImageDraw, ImageFont
    aylar = ("Ocak", "Şubat", "Mart", "Nisan", "Mayıs", "Haziran", "Temmuz", "Ağustos",
             "Eylül", "Ekim", "Kasım", "Aralık")
    f, fk = ImageFont.truetype(yazi, 14), ImageFont.truetype(kalin, 14)
    fb = ImageFont.truetype(kalin, 20)
    MAVI_N, YESIL_M = "#1D4ED8", "#047857"

    def ekle(sozluk, anahtar, d):
        sozluk[anahtar] = [x + y for x, y in zip(sozluk.get(anahtar, [0] * 6), [1] + d)]

    def veriler(ilk, son):
        for t, *d in db.execute("SELECT tarih,fiyat,maliyet,kar,nezar,murat FROM kayit "
                                "WHERE tarih BETWEEN ? AND ? ORDER BY tarih DESC", (ilk, son)):
            yield date.fromisoformat(t), d

    def tablo_ciz(c, y, satirlar, gen, renkler):
        for stil, hucreler in satirlar:
            x = 20
            for k, (deger, w) in enumerate(zip(hucreler, gen)):
                renk = renkler.get(k)
                zemin = {"baslik": renk or "#0F172A", "yil": "#DBEAFE", "toplam": "#FFF3B0"}.get(stil, "white")
                c.rectangle((x, y, x + w, y + 30), fill=zemin, outline="#94A3B8")
                tip = fk if stil or renk else f
                bosluk = 8 if k == 0 or stil == "baslik" else w - 8 - c.textlength(str(deger), font=tip)
                c.text((x + bosluk, y + 8), str(deger), font=tip,
                       fill="white" if stil == "baslik" else renk or "#0F172A")
                x += w
            y += 30

    def pasta(c, x, y, g):
        dilimler = [("Maliyet", max(g[2], 0), "#F59E0B"), ("Nezar", max(g[4], 0), MAVI_N),
                    ("Murat", max(g[5], 0), YESIL_M)]
        toplam = sum(d[1] for d in dilimler)
        aci = -90
        for n, (ad, deger, renk) in enumerate(dilimler):
            oran = deger / toplam if toplam else 0
            if deger:
                c.pieslice((x, y, x + 220, y + 220), aci, aci + 360 * oran, fill=renk, outline="white", width=2)
            aci += 360 * oran
            c.rectangle((x + 240, y + 60 + n * 45, x + 258, y + 78 + n * 45), fill=renk)
            c.text((x + 268, y + 54 + n * 45), f"{ad} (%{oran * 100:.1f})", fill="#0F172A", font=fk)
            c.text((x + 268, y + 72 + n * 45), tl(deger), fill="#0F172A", font=f)

    if karsi:
        y1, y2, tur = karsi
        gruplar, adlar, genel = [{}, {}], {}, [[0] * 6, [0] * 6]
        for i, yil in enumerate((y1, y2)):
            bas_g, son_g = date(yil, 1, 1), date(yil, 12, 31)
            if tur == "Haftalık":
                bas_g, son_g = date.fromisocalendar(yil, 1, 1), date(yil, 12, 28)
                son_g = date.fromisocalendar(yil, son_g.isocalendar()[1], 7)
            for g, d in veriler(bas_g.isoformat(), son_g.isoformat()):
                if tur == "Aylık":
                    anahtar = g.month
                elif tur == "Haftalık":
                    anahtar = g.isocalendar()[1]
                    adlar[anahtar] = f"{anahtar}. Hafta ({aylar[g.month - 1]})"
                else:
                    anahtar = 1
                ekle(gruplar[i], anahtar, d)
                genel[i] = [x + z for x, z in zip(genel[i], [1] + d)]
        if tur == "Aylık":
            adlar = dict(enumerate(aylar, 1))
        elif tur == "Yıllık":
            adlar = {1: "Tüm Yıl"}

        def satir(ad, p, q):
            return (ad, f"{p[0]} / {q[0]}", tl(p[1]), tl(q[1]), tl(q[1] - p[1]), tl(p[4]), tl(q[4]),
                    tl(p[5]), tl(q[5]))
        satirlar = [("baslik", ("Dönem", "İş", f"Toplam {y1}", f"Toplam {y2}", "Fark", f"Nezar {y1}",
                                f"Nezar {y2}", f"Murat {y1}", f"Murat {y2}"))]
        satirlar += [("", satir(adlar[k], gruplar[0].get(k, [0] * 6), gruplar[1].get(k, [0] * 6)))
                     for k in sorted(adlar)]
        satirlar.append(("toplam", satir("TOPLAM", *genel)))
        img = Image.new("RGB", (1200, 340 + 30 * len(satirlar)), "white")
        c = ImageDraw.Draw(img)
        c.text((20, 15), f"{y1} - {y2} Karşılaştırması ({tur})", fill="#0F172A", font=fb)
        for i, yil in enumerate((y1, y2)):
            c.text((20 + i * 580, 55), f"{yil}: {tl(genel[i][1])}", fill="#0F172A", font=fb)
            pasta(c, 20 + i * 580, 90, genel[i])
        tablo_ciz(c, 330, satirlar, (100, 80, 140, 150, 150, 130, 130, 140, 140),
                  {5: MAVI_N, 6: MAVI_N, 7: YESIL_M, 8: YESIL_M})
        img.tiklama = []
        return img

    yillar, genel = {}, [0] * 6
    for g, d in veriler(a, b):
        if grup == "Haftalık":
            pzt = g - timedelta(days=g.weekday())
            ad = f"{aylar[g.month - 1]} ({pzt:%d.%m} - {pzt + timedelta(days=6):%d.%m})"
        else:
            ad = f"{aylar[g.month - 1]} {g.year}" if grup == "Aylık" else str(g.year)
        ekle(yillar.setdefault(g.year, {}), ad, d)
        genel = [x + z for x, z in zip(genel, [1] + d)]

    def satir(ad, v):
        return (ad, v[0], *map(tl, v[1:]))
    satirlar, yil_satirlari = [("baslik", ("Dönem", "İş", "Toplam", "Maliyet", "Net Kâr", "Nezar", "Murat"))], []
    for yil in sorted(yillar, reverse=True):
        toplam = [sum(s) for s in zip(*yillar[yil].values())]
        yil_satirlari.append((len(satirlar), yil))
        satirlar.append(("yil", satir(f"{'−' if yil in acik else '+'}  {yil} Dönemi", toplam)))
        if yil in acik:
            satirlar += [("", satir("      " + ad, v)) for ad, v in yillar[yil].items()]
    satirlar.append(("toplam", satir("TOPLAM", genel)))
    img = Image.new("RGB", (1100, 450 + 30 * len(satirlar)), "white")
    c = ImageDraw.Draw(img)
    c.text((20, 15), f"Kazanç Raporu: {trt(a)} - {trt(b)}   ({genel[0]} iş)", fill="#0F172A", font=fb)
    for n, (ad, renk) in enumerate((("TOPLAM", "#0F172A"), ("MALİYET", "#F59E0B"), ("NET KÂR", "#7C3AED"),
                                    ("NEZAR", MAVI_N), ("MURAT", YESIL_M))):
        x = 20 + n * 214
        c.rounded_rectangle((x, 55, x + 204, 125), 10, fill=renk)
        c.text((x + 12, 67), ad, fill="white", font=fk)
        c.text((x + 12, 92), tl(genel[n + 1]), fill="white", font=fb)
    pasta(c, 280, 160, genel)
    tablo_ciz(c, 420, satirlar, (280, 55, 155, 140, 150, 140, 140), {5: MAVI_N, 6: YESIL_M})
    img.tiklama = [(420 + 30 * n, 450 + 30 * n, yil) for n, yil in yil_satirlari]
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
grup = ttk.Combobox(ust, values=("Haftalık", "Aylık", "Yıllık", "2 Yıllık"), state="readonly", width=9)
grup.set("Aylık")
grup.pack(side="left", padx=4)
kiyas = ttk.Frame(s_rapor)
acik_yillar = set()

def kiyas_secim(metin, degerler, secili, gen):
    ttk.Label(kiyas, text=metin).pack(side="left", padx=(0, 4))
    k = ttk.Combobox(kiyas, values=degerler, state="readonly", width=gen)
    k.set(secili)
    k.pack(side="left", padx=(0, 12))
    k.bind("<<ComboboxSelected>>", lambda e: raporla())
    return k

yil_listesi = list(range(2024, date.today().year + 3))
yil1 = kiyas_secim("1. Yıl:", yil_listesi, date.today().year - 1, 6)
yil2 = kiyas_secim("2. Yıl:", yil_listesi, date.today().year, 6)
kiyas_tur = kiyas_secim("Karşılaştırma:", ("Aylık", "Haftalık", "Yıllık"), "Aylık", 10)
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
        karsi = None
        if grup.get() == "2 Yıllık":
            kiyas.pack(fill="x", pady=(0, 6), before=alan)
            karsi = (int(yil1.get()), int(yil2.get()), kiyas_tur.get())
        else:
            kiyas.pack_forget()
        rapor["resim"] = rapor_resmi(a, b, grup.get(), acik_yillar, karsi)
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

def rapor_tikla(e):
    y = tuval.canvasy(e.y)
    for ust_y, alt_y, yil in rapor["resim"].tiklama:
        if ust_y <= y < alt_y and grup.get() != "Yıllık":
            acik_yillar.symmetric_difference_update({yil})
            raporla()

tuval.bind("<Button-1>", rapor_tikla)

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
odeme_kutulari = []  # iki satır: bu yıl ve geçen yıl
odeme_yil_yazilari = []
for satir in range(2):
    yil_yazi = tk.Label(kutular, bg=ZEMIN, fg="#0F172A" if satir == 0 else "#64748B",
                        font=("Segoe UI", 12 if satir == 0 else 9, "bold"))
    yil_yazi.grid(row=satir * 2, column=0, columnspan=4, sticky="w", padx=5, pady=(4, 2))
    odeme_yil_yazilari.append(yil_yazi)
    etiketler = []
    for n, (baslik, renk) in enumerate((("GEÇEN YILDAN DEVREDEN", "#D97706"), ("NEZAR'IN PAYI", "#2563EB"),
                                        ("MURAT'IN ÖDEDİĞİ", "#059669"), ("KALAN ÖDEME", "#DC2626"))):
        yazi_rengi = "white"
        if satir:  # geçen yıl: açık tonlu zemin ve koyu yazı
            renk, yazi_rengi = (("#FEF3C7", "#92400E"), ("#DBEAFE", "#1E40AF"),
                                ("#D1FAE5", "#065F46"), ("#FEE2E2", "#991B1B"))[n]
        kenar = ("#F59E0B", "#60A5FA", "#34D399", "#F87171")[n] if satir else renk
        karo = tk.Frame(kutular, bg=renk, padx=14 if satir == 0 else 8, pady=8 if satir == 0 else 2,
                        highlightthickness=satir, highlightbackground=kenar, highlightcolor=kenar)
        karo.grid(row=satir * 2 + 1, column=n, sticky="ew", padx=5)
        kutular.columnconfigure(n, weight=1, uniform="odeme")
        tk.Label(karo, text=baslik, bg=renk, fg=yazi_rengi,
                 font=("Segoe UI", 10 if satir == 0 else 8, "bold")).pack()
        etiketler.append(tk.Label(karo, bg=renk, fg=yazi_rengi, font=("Segoe UI", 20 if satir == 0 else 11, "bold")))
        etiketler[n].pack()
    odeme_kutulari.append(etiketler)

kutu = ttk.Frame(s_odeme)
kutu.pack(fill="both", expand=True)
kiyas = ttk.Frame(kutu)
kiyas.pack(side="right", fill="y", padx=(12, 0))
kiyas_baslik = ttk.Label(kiyas, font=("Segoe UI", 11, "bold"))
kiyas_baslik.pack(anchor="w", pady=(0, 4))
t_kiyas = ttk.Treeview(kiyas, columns=("Ay", "Gecen", "Bu", "Fark"), show="headings", height=14)
for sutun, gen in (("Ay", 110), ("Gecen", 125), ("Bu", 125), ("Fark", 125)):
    t_kiyas.column(sutun, width=gen, anchor="w" if sutun == "Ay" else "e", stretch=False)
t_kiyas.heading("Ay", text="Ay", anchor="w")
t_kiyas.heading("Fark", text="Fark", anchor="e")
t_kiyas.tag_configure("toplam", background="#DBEAFE", font=("Segoe UI", 10, "bold"))
t_kiyas.tag_configure("artis", foreground="#047857")
t_kiyas.tag_configure("azalis", foreground="#B91C1C")
t_kiyas.pack(fill="both", expand=True)
t_odeme = ttk.Treeview(kutu, columns=("Tarih", "Tutar", "Açıklama"), show="tree headings")
for sutun, baslik, gen in (("#0", "Dönem", 240), ("Tarih", "Tarih", 100), ("Tutar", "Tutar", 140),
                           ("Açıklama", "Açıklama", 220)):
    t_odeme.heading(sutun, text=baslik, anchor="w")
    t_odeme.column(sutun, width=gen, anchor="e" if sutun == "Tutar" else "w")
t_odeme.tag_configure("yil", background="#1E293B", foreground="white", font=("Segoe UI", 10, "bold"))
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

def yil_karsilastir(odemeler, gun):
    """(tarih, tutar) listesinden geçen yıl / bu yıl satırları: (ad, geçen, bu, fark, etiket)."""
    yillar = (gun.year - 1, gun.year)
    aylar, donem = {y: [0.0] * 12 for y in yillar}, dict.fromkeys(yillar, 0.0)
    for tarih, tutar in odemeler:
        g = date.fromisoformat(tarih)
        if g.year in aylar:
            aylar[g.year][g.month - 1] += tutar
            if (g.month, g.day) <= (gun.month, gun.day):
                donem[g.year] += tutar

    def satir(ad, gecen, bu, etiket=""):
        fark = None if bu is None else bu - gecen
        if not etiket and fark:
            etiket = "artis" if fark > 0 else "azalis"
        return (ad, gecen, bu, fark, etiket)

    sonuc = [satir(ad, aylar[yillar[0]][i], aylar[yillar[1]][i] if i < gun.month or aylar[yillar[1]][i] else None)
             for i, ad in enumerate(AY_ADLARI)]
    sonuc.append(satir(f"1 Oca - {gun.day} {AY_ADLARI[gun.month - 1][:3]}", donem[yillar[0]], donem[yillar[1]], "toplam"))
    gecen, bu = sum(aylar[yillar[0]]), sum(aylar[yillar[1]])
    sonuc.append(("Yıl toplamı", gecen, bu, bu - gecen, "toplam"))
    return sonuc

def kiyas_goster():
    gun = date.today()
    t_kiyas.heading("Gecen", text=f"{gun.year - 1} (geçen)", anchor="e")
    t_kiyas.heading("Bu", text=f"{gun.year} (bu yıl)", anchor="e")
    kiyas_baslik.config(text=f"{gun.year - 1} - {gun.year} Karşılaştırması")
    t_kiyas.delete(*t_kiyas.get_children())
    for ad, gecen, bu, fark, etiket in yil_karsilastir(db.execute("SELECT tarih, tutar FROM odeme"), gun):
        t_kiyas.insert("", "end", tags=(etiket,), values=(
            ad, tl(gecen), "-" if bu is None else tl(bu),
            "" if fark is None else ("+" if fark > 0 else "") + tl(fark)))

def odemeleri_goster(*_):
    onceki = {}
    for y in t_odeme.get_children():
        onceki[y] = t_odeme.item(y, "open")
        onceki.update({k: t_odeme.item(k, "open") for k in t_odeme.get_children(y)})
    t_odeme.delete(*t_odeme.get_children())
    yillar = {}
    for r in db.execute("SELECT * FROM odeme ORDER BY tarih DESC, id DESC"):
        g = date.fromisoformat(r[1])
        if odeme_grup.get() == "Aylık":
            anahtar, ad = f"g{g:%Y%m}", f"{AY_ADLARI[g.month - 1]} {g.year}"
        else:
            pzt = g - timedelta(days=g.weekday())
            anahtar, ad = f"h{g.year}{pzt:%Y%m%d}", f"{pzt:%d.%m.%Y} - {pzt + timedelta(days=6):%d.%m.%Y}"
        yillar.setdefault(g.year, {}).setdefault((anahtar, ad), []).append(r)
    bu_yil = date.today().year
    for yil in sorted(set(yillar) | {bu_yil}, reverse=True):
        gruplar = yillar.get(yil, {})
        hepsi = [r for liste in gruplar.values() for r in liste]
        ek = " (bu yıl)" if yil == bu_yil else " (geçen yıl)" if yil == bu_yil - 1 else ""
        ykimlik = f"y{yil}"
        t_odeme.insert("", "end", iid=ykimlik, text=f"+ {yil} Yılı{ek}", tags=("yil",),
                       values=("", tl(sum(r[2] for r in hepsi)), f"{len(hepsi)} ödeme"))
        for (anahtar, ad), liste in gruplar.items():
            t_odeme.insert(ykimlik, "end", iid=anahtar, text="+ " + ad, tags=("grup",),
                           values=("", tl(sum(r[2] for r in liste)), f"{len(liste)} ödeme"))
            for r in liste:
                t_odeme.insert(anahtar, "end", iid=str(r[0]), values=(trt(r[1]), tl(r[2]), r[3]))
            if onceki.get(anahtar):
                grup_ac(anahtar, True)
        if hepsi and onceki.get(ykimlik, yil >= bu_yil - 1):
            grup_ac(ykimlik, True)
    kiyas_goster()

def odeme_tikla(e):
    kimlik = t_odeme.identify_row(e.y)
    if kimlik and t_odeme.get_children(kimlik):
        grup_ac(kimlik, not t_odeme.item(kimlik, "open"))
        t_odeme.selection_set(kimlik)
        return "break"

def odeme_sil():
    secili = t_odeme.selection()
    if not secili or not secili[0].lstrip("-").isdigit():
        return messagebox.showinfo("Sil", "Önce + ile dönemi açıp silinecek ödemeyi seçin.")
    sil(t_odeme, "odeme")

def odeme_pdf():
    satirlar = []
    for y in t_odeme.get_children():
        satirlar.append((t_odeme.item(y, "text")[2:].upper(), "YIL TOPLAMI", *t_odeme.item(y, "values")[1:]))
        for g in t_odeme.get_children(y):
            satirlar.append((t_odeme.item(g, "text")[2:], "TOPLAM", *t_odeme.item(g, "values")[1:]))
            satirlar += [("", *t_odeme.item(c, "values")) for c in t_odeme.get_children(g)]
    yil = date.today().year
    pdf_yaz("odemeler", [
        (f"Yıl Karşılaştırması {yil - 1} - {yil}", ("Ay", str(yil - 1), str(yil), "Fark"),
         [tuple(t_kiyas.item(k, "values")) for k in t_kiyas.get_children()]),
        (f"{odeme_grup.get()} Ödeme Raporu - {bakiye.cget('text')}",
         ("Dönem", "Tarih", "Tutar", "Açıklama"), satirlar)])

t_odeme.bind("<Button-1>", odeme_tikla)
t_odeme.bind("<Double-1>", odeme_tikla)
odeme_grup.bind("<<ComboboxSelected>>", odemeleri_goster)
ttk.Button(arac, text="Seçili Ödemeyi Sil", command=odeme_sil).pack(side="left", padx=5)
ttk.Button(arac, text="PDF Kaydet", command=odeme_pdf).pack(side="right")

def yil_bakiyesi(yil):
    """(önceki yıllardan devreden, o yılın Nezar payı, o yıl ödenen, kalan)"""
    bas, son = f"{yil}-01-01", f"{yil + 1}-01-01"

    def topla(sutun, tablo_adi, kosul, *degerler):
        return db.execute(f"SELECT COALESCE(SUM({sutun}),0) FROM {tablo_adi} WHERE {kosul}", degerler).fetchone()[0]

    devreden = topla("nezar", "kayit", "tarih < ?", bas) - topla("tutar", "odeme", "tarih < ?", bas)
    pay = topla("nezar", "kayit", "tarih >= ? AND tarih < ?", bas, son)
    odenen = topla("tutar", "odeme", "tarih >= ? AND tarih < ?", bas, son)
    return devreden, pay, odenen, devreden + pay - odenen

def yenile():
    kayitlari_goster()
    raporla()
    odemeleri_goster()
    bu_yil = date.today().year
    for satir, yil in enumerate((bu_yil, bu_yil - 1)):
        degerler = yil_bakiyesi(yil)
        odeme_yil_yazilari[satir].config(text=f"{yil} ({'bu yıl' if satir == 0 else 'geçen yıl'})")
        for etiket, deger in zip(odeme_kutulari[satir], degerler):
            etiket.config(text=tl(deger))
        if satir == 0:
            devreden, pay, odenen, kalan = degerler
            bakiye.config(text=f"{yil}: Devreden {tl(devreden)}    Nezar payı {tl(pay)}    "
                               f"Murat'ın ödediği {tl(odenen)}    Kalan {tl(kalan)}")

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
        gizle(exe + ".eski")  # klasörde görünmesin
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

logo_hakkinda = logo_buyuk.subsample(2)
k = bolum("Program Hakkında")
tk.Label(k, image=logo_hakkinda, bg="white").pack(anchor="w", pady=(0, 8))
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
def yedek_whatsapp():
    try:
        whatsapp_paylas(yedek_al())
    except Exception as hata:
        messagebox.showerror("Yedeklenemedi", str(hata))

ttk.Button(k, text="Yedeği WhatsApp ile Gönder", command=yedek_whatsapp).pack(anchor="w", pady=(6, 0))
yedek_durum = ttk.Label(k, wraplength=800)
yedek_durum.pack(anchor="w", pady=6)

mesaj_izle()
yedekle()

# ---------- MODEL ÖNERİSİ ----------
def modelleri(marka, liste):
    return [f"{marka} {m.strip()}" for m in liste.split(",")]

HAZIR_MODELLER = (
    modelleri("iPhone", "6, 6 Plus, 6s, 6s Plus, 7, 7 Plus, 8, 8 Plus, X, XR, XS, XS Max, SE 2020, SE 2022")
    + [f"iPhone {n}{e}" for n in (11,) for e in ("", " Pro", " Pro Max")]
    + [f"iPhone {n}{e}" for n in (12, 13) for e in (" mini", "", " Pro", " Pro Max")]
    + [f"iPhone {n}{e}" for n in (14, 15, 16) for e in ("", " Plus", " Pro", " Pro Max")]
    + modelleri("iPhone", "16e, 17, 17e, 17 Pro, 17 Pro Max, Air, 18 Pro, 18 Pro Max, Duo, 18, 18e, Air 2")
    + modelleri("iPad", "5, 6, 7, 8, 9, 10, Air, Air 2, Air 3, Air 4, Air 5, mini 2, mini 3, mini 4, mini 5, "
                "mini 6, Pro 9.7, Pro 10.5, Pro 11, Pro 12.9, Pro 13")
    + modelleri("Apple Watch", "SE, Series 3, Series 4, Series 5, Series 6, Series 7, Series 8, Series 9, "
                "Series 10, Ultra, Ultra 2")
    + [f"Samsung Galaxy S{n}{e}" for n in range(20, 27) for e in ("", "+", " Ultra")]
    + modelleri("Samsung Galaxy", "S20 FE, S21 FE, S23 FE, S24 FE, Note 8, Note 9, Note 10, Note 10+, Note 20, "
                "Note 20 Ultra, A10, A11, A12, A13, A14, A15, A16, A20, A21s, A22, A23, A24, A25, A26, A30, A31, "
                "A32, A33, A34, A35, A36, A50, A51, A52, A53, A54, A55, A56, A70, A71, A72, A73, M12, M31, M51, "
                "Z Flip3, Z Flip4, Z Flip5, Z Flip6, Z Fold3, Z Fold4, Z Fold5, Z Fold6")
    + modelleri("Xiaomi Redmi", "9, 9A, 9C, 10, 10C, 12, 12C, 13, 13C, 14C, Note 8, Note 8 Pro, Note 9, "
                "Note 9 Pro, Note 10, Note 10 Pro, Note 11, Note 11 Pro, Note 12, Note 12 Pro, Note 13, "
                "Note 13 Pro, Note 14, Note 14 Pro")
    + modelleri("Xiaomi", "11T, 12, 12T, 13, 13T, 14, 14T, 15, Poco X3, Poco X5, Poco X6, Poco F5, Poco F6")
    + modelleri("Huawei", "P20 Lite, P30, P30 Lite, P30 Pro, P40 Lite, P Smart 2019, P Smart 2021, Mate 20 Pro")
    + modelleri("Oppo", "A15, A16, A54, A57, A74, A78, Reno5 Lite, Reno6, Reno7, Reno8, Reno10")
    + modelleri("Honor", "8X, 50, 70, 90, X7, X8, X9, Magic5 Lite, Magic6 Lite")
)

# Android modelleri: Google Play desteklenen cihaz listesi (tüm markalar), haftada bir yenilenir
MODEL_DOSYASI = os.path.join(AYAR_KLASORU, "modeller_tum.txt")
internet_modelleri = []

def internet_modelleri_yukle():
    try:
        if not os.path.exists(MODEL_DOSYASI) or time.time() - os.path.getmtime(MODEL_DOSYASI) > 7 * 86400:
            with urllib.request.urlopen("https://storage.googleapis.com/play_public/supported_devices.csv",
                                        timeout=60) as cevap:
                metin = cevap.read().decode("utf-16")
            adlar = {}
            for r in csv.reader(io.StringIO(metin)):
                if len(r) > 1 and r[0].strip() and r[1].strip() and r[0].strip() != "Retail Branding":
                    marka, ad = r[0].strip(), r[1].strip()
                    if not ad.casefold().startswith(marka.casefold()):
                        ad = f"{marka} {ad}"
                    adlar.setdefault(ad.casefold(), ad)
            if adlar:
                yaz_dosya(MODEL_DOSYASI, "\n".join(sorted(adlar.values())))
    except Exception:
        pass  # internet yoksa eldeki liste kullanılır
    internet_modelleri.extend((m.casefold().replace(" ", ""), m) for m in oku(MODEL_DOSYASI).splitlines())

threading.Thread(target=internet_modelleri_yukle, daemon=True).start()
model_kutusu = giris["model"]  # öneri listesinin o an bağlı olduğu kutu
oneri = tk.Listbox(pencere, height=8, font=("Segoe UI", 12), relief="solid", bd=1, exportselection=False,
                   selectbackground=MAVI, selectforeground="white")

def oneri_kapat(*_):
    oneri.place_forget()

def oneri_goster(e):
    global model_kutusu
    model_kutusu = e.widget
    if e.keysym in ("Up", "Down", "Return", "KP_Enter", "Escape", "Tab", "Shift_L", "Shift_R"):
        return
    parcalar = model_kutusu.get().casefold().split()
    if not parcalar:
        return oneri_kapat()
    eski = [r[0] for r in db.execute("SELECT TRIM(model) FROM kayit WHERE TRIM(model)<>'' "
                                     "GROUP BY TRIM(model) ORDER BY COUNT(*) DESC")]
    bulunan = {}
    yerel = ((m.casefold().replace(" ", ""), m) for m in eski + HAZIR_MODELLER)
    for duz, m in (*yerel, *internet_modelleri):
        if all(p in duz for p in parcalar):
            bulunan.setdefault(duz, m)
            if len(bulunan) >= 100:
                break
    if not bulunan:
        return oneri_kapat()
    oneri.delete(0, "end")
    for m in list(bulunan.values()):
        oneri.insert("end", m)
    oneri.config(height=min(oneri.size(), 8))
    oneri.place(x=model_kutusu.winfo_rootx() - pencere.winfo_rootx(),
                y=model_kutusu.winfo_rooty() - pencere.winfo_rooty() + model_kutusu.winfo_height(),
                width=max(model_kutusu.winfo_width(), 280))
    oneri.lift()

def oneri_sec(*_):
    if oneri.curselection():
        model_kutusu.delete(0, "end")
        model_kutusu.insert(0, oneri.get(oneri.curselection()[0]))
        oneri_kapat()
        model_kutusu.focus_set()

def oneri_gez(adim):
    if oneri.winfo_ismapped():
        n = oneri.curselection()[0] + adim if oneri.curselection() else 0
        n = max(0, min(n, oneri.size() - 1))
        oneri.selection_clear(0, "end")
        oneri.selection_set(n)
        oneri.see(n)
    return "break"

def oneri_bagla(kutu_model, enter_islevi):
    def model_enter(e):
        if oneri.winfo_ismapped() and oneri.curselection():
            oneri_sec()
            return "break"
        oneri_kapat()
        return enter_islevi(e)

    kutu_model.bind("<KeyRelease>", oneri_goster)
    kutu_model.bind("<Down>", lambda e: oneri_gez(1))
    kutu_model.bind("<Up>", lambda e: oneri_gez(-1))
    kutu_model.bind("<Return>", model_enter)
    kutu_model.bind("<KP_Enter>", model_enter)
    kutu_model.bind("<Escape>", oneri_kapat)
    kutu_model.bind("<FocusOut>", lambda e: pencere.after(
        200, lambda: pencere.focus_get() is not oneri and oneri_kapat()))

oneri_bagla(giris["model"], enter_kaydet)
oneri.bind("<ButtonRelease-1>", oneri_sec)
defter.bind("<<NotebookTabChanged>>", oneri_kapat, add="+")

# ---------- KULLANICI GİRİŞİ VE ONAY ----------
ROLLER = {"Administrator": "sifre_admin", "Client": "sifre_client"}
aktif_rol = None

def sifre_ozeti(sifre, tuz):
    return hashlib.pbkdf2_hmac("sha256", sifre.encode(), tuz, 200_000).hex()

def sifre_yaz(anahtar, sifre):
    tuz = os.urandom(16)
    with db:
        db.execute("INSERT OR REPLACE INTO ayar VALUES(?,?)", (anahtar, f"{tuz.hex()}${sifre_ozeti(sifre, tuz)}"))

def sifre_dogru(anahtar, sifre):
    r = db.execute("SELECT deger FROM ayar WHERE anahtar=?", (anahtar,)).fetchone()
    if not r:
        return False
    tuz, ozet = r[0].split("$")
    return hmac.compare_digest(sifre_ozeti(sifre, bytes.fromhex(tuz)), ozet)

def sifreler_var():
    return db.execute("SELECT COUNT(*) FROM ayar WHERE anahtar IN ('sifre_admin','sifre_client')").fetchone()[0] == 2

def pencere_ac(baslik, alt_yazi):
    d = tk.Toplevel(pencere, bg="white")
    d.withdraw()  # ortalanana kadar gizli
    d.title("Müşteri Kayıt Programı")
    d.resizable(False, False)
    tk.Frame(d, bg="#F07800", height=6).pack(fill="x")
    ic = tk.Frame(d, bg="white", padx=44, pady=26)
    ic.pack(fill="both", expand=True)
    tk.Label(ic, image=logo_hakkinda, bg="white").pack()
    tk.Label(ic, text=baslik, bg="white", fg=KOYU, font=("Segoe UI", 17, "bold")).pack(pady=(16, 2))
    tk.Label(ic, text=alt_yazi, bg="white", fg="#64748B", font=("Segoe UI", 10)).pack(pady=(0, 18))
    return d, ic

def sifre_alani(ic, metin):
    tk.Label(ic, text=metin, bg="white", fg="#334155", font=("Segoe UI", 10, "bold")).pack(anchor="w")
    e = tk.Entry(ic, width=28, show="●", font=("Segoe UI", 13), relief="flat", bg="#F1F5F9",
                 highlightthickness=2, highlightbackground="#CBD5E1", highlightcolor=MAVI)
    e.pack(fill="x", pady=(4, 10), ipady=6)
    return e

def goster_secimi(ic, kutular_s):
    goster = tk.BooleanVar(value=False)
    def degistir():
        for e in kutular_s:
            e.config(show="" if goster.get() else "●")
    tk.Checkbutton(ic, text="Şifreyi göster", variable=goster, command=degistir, bg="white",
                   activebackground="white", fg="#475569", font=("Segoe UI", 9)).pack(anchor="w")

def ana_dugme(ic, metin, komut):
    b = ttk.Button(ic, text=metin, command=komut, style="Ana.TButton", cursor="hand2")
    b.pack(fill="x", pady=(4, 0), ipady=4)
    return b

def pencereyi_goster(d, odak):
    d.update_idletasks()
    x = (d.winfo_screenwidth() - d.winfo_reqwidth()) // 2
    y = max((d.winfo_screenheight() - d.winfo_reqheight()) // 3, 0)
    d.geometry(f"+{x}+{y}")
    d.deiconify()
    d.lift()
    odak.focus_force()
    d.grab_set()
    pencere.wait_window(d)

def sifre_belirle():
    d, ic = pencere_ac("Şifreleri Belirle", "Her kullanıcı için en az 4 karakterlik bir şifre girin")
    alanlar = {}
    for rol in ROLLER:
        alanlar[rol] = (sifre_alani(ic, f"{rol} şifresi"), sifre_alani(ic, f"{rol} şifresi (tekrar)"))
    goster_secimi(ic, [e for cift in alanlar.values() for e in cift])
    hata = tk.Label(ic, bg="white", fg="#DC2626", font=("Segoe UI", 10))
    hata.pack(pady=4)
    sonuc = []

    def tamam(*_):
        for rol, (ilk, tekrar) in alanlar.items():
            if len(ilk.get()) < 4:
                return hata.config(text=f"{rol} şifresi en az 4 karakter olmalı.")
            if ilk.get() != tekrar.get():
                return hata.config(text=f"{rol} şifreleri aynı değil.")
        for rol, (ilk, _tekrar) in alanlar.items():
            sifre_yaz(ROLLER[rol], ilk.get())
        sonuc.append(True)
        d.destroy()

    ana_dugme(ic, "Kaydet", tamam)
    d.bind("<Return>", tamam)
    d.bind("<KP_Enter>", tamam)
    d.bind("<Escape>", lambda e: d.destroy())
    pencereyi_goster(d, alanlar["Administrator"][0])
    return bool(sonuc)

hatali_giris = 0
kilit_bitis = 0.0

def giris_penceresi(varsayilan="Client"):
    d, ic = pencere_ac("Hoş Geldiniz", "Devam etmek için giriş yapın")
    secim = tk.StringVar(value=varsayilan)
    roller = tk.Frame(ic, bg="white")
    roller.pack(fill="x", pady=(0, 16))
    for n, (rol, simge_r) in enumerate((("Client", "👤"), ("Administrator", "🔒"))):
        roller.columnconfigure(n, weight=1, uniform="rol")
        tk.Radiobutton(roller, text=f"{simge_r}  {rol}", value=rol, variable=secim, indicatoron=False,
                       bg="#F1F5F9", fg=KOYU, selectcolor="#DBEAFE", activebackground="#E2E8F0",
                       relief="flat", offrelief="flat", bd=0, font=("Segoe UI", 11, "bold"),
                       cursor="hand2", pady=10).grid(row=0, column=n, sticky="ew", padx=3)
    sifre = sifre_alani(ic, "Şifre")
    goster_secimi(ic, [sifre])
    hata = tk.Label(ic, bg="white", fg="#DC2626", font=("Segoe UI", 10))
    hata.pack(pady=4)
    sonuc = []

    def kilit_kontrol():
        if not d.winfo_exists():
            return
        kalan = int(kilit_bitis - time.monotonic() + 0.99)
        if kalan > 0:
            buton.config(state="disabled")
            hata.config(text=f"Çok fazla hatalı deneme. {kalan} saniye bekleyin.")
            d.after(500, kilit_kontrol)
        else:
            buton.config(state="normal")
            hata.config(text="")

    def tamam(*_):
        global hatali_giris, kilit_bitis
        if time.monotonic() < kilit_bitis:
            return
        if not sifre_dogru(ROLLER[secim.get()], sifre.get()):
            sifre.delete(0, "end")
            hatali_giris += 1
            if hatali_giris >= 5:
                hatali_giris = 0
                kilit_bitis = time.monotonic() + 30
                return kilit_kontrol()
            return hata.config(text="Şifre yanlış. Tekrar deneyin.")
        hatali_giris = 0
        sonuc.append(secim.get())
        d.destroy()

    buton = ana_dugme(ic, "Giriş Yap", tamam)
    secim.trace_add("write", lambda *_: (sifre.delete(0, "end"), sifre.focus_set()))
    d.bind("<Return>", tamam)
    d.bind("<KP_Enter>", tamam)
    d.bind("<Escape>", lambda e: d.destroy())
    kilit_kontrol()
    pencereyi_goster(d, sifre)
    return sonuc[0] if sonuc else None

# ---------- TERMAL FİŞ ----------
def ayar_oku(anahtar, varsayilan=""):
    r = db.execute("SELECT deger FROM ayar WHERE anahtar=?", (anahtar,)).fetchone()
    return r[0] if r else varsayilan

def fis_resmi(k, genislik):
    from PIL import Image, ImageDraw, ImageFont
    def yazi_tipi(boy, kalin=False):
        for yol in ((r"C:\Windows\Fonts\arialbd.ttf" if kalin else r"C:\Windows\Fonts\arial.ttf"),
                    f"/usr/share/fonts/truetype/dejavu/DejaVuSans{'-Bold' if kalin else ''}.ttf"):
            if os.path.exists(yol):
                return ImageFont.truetype(yol, boy)
        return ImageFont.load_default()
    img = Image.new("L", (genislik, 3000), 255)
    c = ImageDraw.Draw(img)
    olcek = genislik / (576 if genislik > 400 else 470)  # dar kağıtta yazı büyük
    buyuk, orta, kalin = (yazi_tipi(int(44 * olcek), True), yazi_tipi(int(26 * olcek)),
                          yazi_tipi(int(28 * olcek), True))
    y = 10

    def satir(metin, tip, ortala=False):
        nonlocal y
        parcalar, simdiki = [], ""
        for harf in metin:  # uzun metni alt satıra böl
            if c.textlength(simdiki + harf, font=tip) > genislik - 16:
                kes = simdiki.rfind(" ")
                parcalar.append(simdiki[:kes] if kes > 0 else simdiki)
                simdiki = simdiki[kes + 1:] if kes > 0 else ""
            simdiki += harf
        for p in parcalar + [simdiki]:
            x = (genislik - c.textlength(p, font=tip)) / 2 if ortala else 8
            c.text((x, y), p, font=tip, fill=0)
            y += int(tip.size * 1.35)

    def cizgi():
        nonlocal y
        c.line((8, y + 8, genislik - 8, y + 8), fill=0, width=2)
        y += 20

    satir("YILDIRIM BİLİŞİM", buyuk, True)
    satir("Teslim Fişi", orta, True)
    cizgi()
    satir(f"Fiş No: {k['no']}", kalin)
    satir(f"Tarih: {k['tarih']}", orta)
    cizgi()
    for baslik, anahtar in (("Müşteri", "ad"), ("Telefon", "tel"), ("Model", "model"), ("Arıza", "ariza"),
                            ("Malzeme", "malzeme"), ("Cihaz Şifresi", "sifre")):
        if k[anahtar]:
            satir(f"{baslik}: {k[anahtar]}", kalin if anahtar in ("ad", "sifre") else orta)
    if k["desen"]:
        yol = [int(n) - 1 for n in k["desen"].split("-")]
        cizgi()
        satir("Ekran Deseni", kalin, True)
        boy = int(300 * olcek)
        sol_x, ust_y = (genislik - boy) // 2, y

        def nokta(n):
            x, yy = desen_noktasi(n, boy)
            return sol_x + x, ust_y + yy
        for a, b in zip(yol, yol[1:]):
            c.line((*nokta(a), *nokta(b)), fill=0, width=5)
        r = int(22 * olcek)
        for n in range(9):
            x, yy = nokta(n)
            if n in yol:
                c.ellipse((x - r, yy - r, x + r, yy + r), fill=0)
                c.text((x, yy), str(yol.index(n) + 1), font=orta, fill=255, anchor="mm")
            else:
                c.ellipse((x - r / 3, yy - r / 3, x + r / 3, yy + r / 3), fill=0)
        y += boy + 10
    cizgi()
    y += 50
    satir("İmza: ______________", orta)
    y += 40
    return img.crop((0, 0, genislik, y)).point(lambda p: 255 if p > 150 else 0)

def etiket_resmi(k, w, h):
    """Tüm fişi tek etikete sığdırır: sığana kadar yazı ve desen küçülür."""
    from PIL import Image, ImageDraw, ImageFont
    def tip(boy, kalin):
        for yol in ((r"C:\Windows\Fonts\arialbd.ttf" if kalin else r"C:\Windows\Fonts\arial.ttf"),
                    f"/usr/share/fonts/truetype/dejavu/DejaVuSans{'-Bold' if kalin else ''}.ttf"):
            if os.path.exists(yol):
                return ImageFont.truetype(yol, boy)
        return ImageFont.load_default()
    yatay = w > h
    metinler = [("YILDIRIM BİLİŞİM", True), (f"No:{k['no']}  {k['tarih']}", False), (k["ad"], True), (k["tel"], True),
                (k["model"], False), (k["ariza"], False), (k["malzeme"], False),
                (f"Şifre: {k['sifre']}" if k["sifre"] else "", True)]
    yol = [int(n) - 1 for n in (k["desen"] or "").split("-") if n]
    for boy in range(24, 9, -1):
        img = Image.new("L", (w, h), 255)
        c = ImageDraw.Draw(img)
        desen = min(int(boy * 6.5), h - 16 if yatay else w - 16) if yol else 0
        genis = w - 12 - (desen if yatay else 0)
        y = 4
        for metin, kalin in metinler:
            if not metin:
                continue
            f, satir = tip(boy, kalin), ""
            for kelime in str(metin).split():
                aday = (satir + " " + kelime).strip()
                if satir and c.textlength(aday, font=f) > genis:
                    c.text((6, y), satir, font=f, fill=0)
                    y, satir = y + int(boy * 1.15), kelime
                else:
                    satir = aday
            while c.textlength(satir, font=f) > genis and len(satir) > 1:
                satir = satir[:-1]
            c.text((6, y), satir, font=f, fill=0)
            y += int(boy * 1.15)
        if y + (0 if yatay else desen) <= h - 4:
            break
    if yol:
        sx, sy = (w - desen - 2, (h - desen) // 2) if yatay else ((w - desen) // 2, h - desen - 2)
        def nokta(n):
            x, yy = desen_noktasi(n, desen)
            return sx + x, sy + yy
        for a, b in zip(yol, yol[1:]):
            c.line((*nokta(a), *nokta(b)), fill=0, width=3)
        for n in range(9):
            x, yy = nokta(n)
            r = desen / 11 if n in yol else desen / 40
            c.ellipse((x - r, yy - r, x + r, yy + r), fill=0)
            if n in yol:
                c.text((x, yy), str(yol.index(n) + 1), font=tip(max(int(r * 1.5), 8), True), fill=255, anchor="mm")
    return img.point(lambda p: 255 if p > 150 else 0)

def ps_calistir(komut):
    return subprocess.run(["powershell", "-NoProfile", "-Command",
                           "$ErrorActionPreference='Stop'; [Console]::OutputEncoding=[Text.Encoding]::UTF8; "
                           "Add-Type -AssemblyName System.Drawing; " + komut],
                          check=True, timeout=30, capture_output=True,
                          creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)).stdout.decode("utf-8", "replace")

def ps_metin(m):
    for t in ("'", "\u2018", "\u2019"):
        m = m.replace(t, t * 2)
    return f"'{m}'"

def fis_yazdir(k):
    try:
        mm = ayar_oku("kagit", "30x40")
        yol = os.path.join(AYAR_KLASORU, "fis.png")
        etiket = "x" in mm
        if etiket:
            en, boy_mm = map(int, mm.split("x"))
            resim = etiket_resmi(k, en * 8, boy_mm * 8)  # 203 dpi: 8 nokta/mm
        else:
            resim = fis_resmi(k, 576 if mm == "80" else 384)
        resim.save(yol, dpi=(203, 203))
        gen = round(en / 0.254) if etiket else 283 if mm == "80" else 189  # genişlik, 1/100 inç
        pay = 0 if etiket else 20  # etikette fazladan boşluk ikinci etikete taşar
        yazici = ayar_oku("yazici")
        secim = f"$d.PrinterSettings.PrinterName={ps_metin(yazici)}; " if yazici else ""
        sonuc = ps_calistir(
            f"$img=[System.Drawing.Image]::FromFile({ps_metin(yol)}); "
            "$d=New-Object System.Drawing.Printing.PrintDocument; " + secim +
            "$d.PrintController=New-Object System.Drawing.Printing.StandardPrintController; "
            f"$y=[int]({gen}*$img.Height/$img.Width); "
            f"$d.DefaultPageSettings.PaperSize=New-Object System.Drawing.Printing.PaperSize('Fis',{gen},($y+{pay})); "
            "$d.DefaultPageSettings.Margins=New-Object System.Drawing.Printing.Margins(0,0,0,0); "
            f"$d.add_PrintPage({{param($s,$e) $g=[Math]::Min({gen},$e.PageSettings.PrintableArea.Width); "
            "$e.Graphics.DrawImage($img,0,0,$g,$g*$img.Height/$img.Width)}); if ($d.PrinterSettings.PrinterName -match 'PDF|XPS') { 'SANAL' } else { $d.Print() }")
        if "SANAL" in sonuc:  # PDF yazıcısı pencere açıp bekler: fişi doğrudan dosyaya kaydet
            klasor = os.path.join(KLASOR, "fisler")
            os.makedirs(klasor, exist_ok=True)
            pdf = os.path.join(klasor, f"fis_{k['no']}_{datetime.now():%Y%m%d_%H%M%S}.pdf")
            resim.save(pdf, resolution=203)
            os.startfile(pdf)
        return True
    except subprocess.TimeoutExpired:
        messagebox.showerror("Yazdırılamadı", "Yazıcı 30 saniye içinde yanıt vermedi.\n"
                             "Yazıcının açık ve bağlı olduğunu kontrol edin.")
        return False
    except Exception as hata:
        ayrinti = getattr(hata, "stderr", None)
        messagebox.showerror("Yazdırılamadı", "Kayıt alındı ama fiş yazdırılamadı.\nYazıcıyı kontrol edin.\n\n"
                             + (ayrinti.decode("utf-8", "replace")[:300] if ayrinti else str(hata)))
        return False

# Client ekranı: müşteri, cihaz ve cihaz kilidi bilgileri
s_client = ttk.Frame(defter, padding=(20, 4))
defter.add(s_client, text="Müşteri Kaydı")
client_ust = tk.Frame(s_client, bg=ZEMIN)
client_ust.pack(fill="x")
client_sol, client_sag = tk.Frame(client_ust, bg=ZEMIN), tk.Frame(client_ust, bg=ZEMIN)
client_sag.pack(side="right", fill="y", padx=(12, 0))
client_sol.pack(side="left", fill="both", expand=True)
client_kart = kart(client_sol, "👤  Yeni Müşteri Kaydı", "#2563EB")
client_kart.columnconfigure(1, weight=1)
client_giris = {}
for n, (k, metin) in enumerate((("personel", "Personel"), ("tarih", "Tarih"), ("ad", "Müşteri Adı"),
                                ("tel", "Telefon Numarası"), ("model", "Cihaz Modeli"), ("ariza", "Cihaz Arızası"),
                                ("malzeme", "Malzeme"), ("fiyat", "Müşteri Fiyatı (TL)"), ("sifre", "Cihaz Şifresi"))):
    tk.Label(client_kart, text=metin, bg="white", font=("Segoe UI", 11, "bold")
             ).grid(row=n, column=0, sticky="w", padx=8)
    e = tk.Entry(client_kart, font=("Segoe UI", 13), relief="flat", bg="#F1F5F9",
                 highlightthickness=2, highlightbackground="#CBD5E1", highlightcolor=MAVI)
    e.grid(row=n, column=1, sticky="ew", padx=8, pady=1)
    client_giris[k] = e
desen_kart = kart(client_sag, "🔑  Ekran Deseni", "#475569")
client_desen = DesenKutusu(desen_kart, 160)
client_desen.pack()
desen_bagla(client_giris["sifre"], client_desen)
ttk.Button(desen_kart, text="Deseni Temizle", command=lambda: desen_sil(client_giris["sifre"], client_desen)).pack()
son_fis = None

def client_temizle():
    for k, e in client_giris.items():
        if k != "personel":  # personel sonraki kayıtta da kalır
            e.delete(0, "end")
    client_desen.temizle()
    client_giris["tarih"].insert(0, bugun())
    client_giris["tel"].insert(0, TEL_ON)

def bekleyen_ekle(v):
    """İnternet varsa kaydı hemen buluta yazar (fiş numarası web ile aynı olur), yoksa sonra eşitlenir."""
    sutunlar = "tarih,ad,tel,model,ariza,malzeme,sifre,desen,fiyat,personel"
    no = None
    if giris_bilgisi():
        try:
            bulut_giris()
            no = istek("POST", "/rest/v1/bekleyen", v, sure=8)[0]["id"]
        except Exception:
            pass  # çevrimdışı: eşitleme daha sonra gönderir
    with db:
        if no:
            db.execute("INSERT INTO bayrak VALUES(1)")  # zaten bulutta, kuyruğa girmesin
            db.execute(f"INSERT OR REPLACE INTO bekleyen(id,{sutunlar}) VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                       [no, *(v[a] for a in sutunlar.split(","))])
            db.execute("DELETE FROM bayrak")
        else:
            db.execute(f"INSERT INTO bekleyen({sutunlar}) VALUES(?,?,?,?,?,?,?,?,?,?)",
                       [v[a] for a in sutunlar.split(",")])
    return no or "-"

def client_kaydet(*_):
    global son_fis
    v = {k: e.get().strip() for k, e in client_giris.items()}
    try:
        v["tarih"] = iso(v["tarih"])
    except ValueError:
        return messagebox.showerror("Hata", "Tarih GG.AA.YYYY şeklinde olmalı.")
    if not v["ad"]:
        return messagebox.showerror("Hata", "Müşteri adını girin.")
    if v["tel"] == TEL_ON:
        v["tel"] = ""
    elif v["tel"].startswith(TEL_ON) and len(v["tel"]) != 17:
        return messagebox.showerror("Hata", "Telefon numarası eksik: +90 5XX XXX XX XX")
    try:
        v["fiyat"] = sayi(v["fiyat"]) if v["fiyat"] else None
    except ValueError:
        return messagebox.showerror("Hata", "Müşteri fiyatını kontrol edin.")
    v["desen"] = client_desen.al()
    no = bekleyen_ekle(v)
    son_fis = dict(v, no=no, tarih=f"{trt(v['tarih'])} {datetime.now():%H:%M}")
    client_temizle()
    client_listele()
    client_giris["ad"].focus_set()
    if fis_yazdir(son_fis):
        messagebox.showinfo("Tamam", "Kayıt onaya gönderildi, fiş yazdırıldı.")

def tekrar_yazdir():
    if not son_fis:
        return messagebox.showinfo("Fiş", "Bu oturumda henüz kayıt yapılmadı.")
    fis_yazdir(son_fis)

def client_tel_duzelt(*_):
    e = client_giris["tel"]
    yeni = tel_yaz(e.get())
    if yeni != e.get():
        e.delete(0, "end")
        e.insert(0, yeni)
        e.icursor("end")

for e in client_giris.values():
    e.bind("<Return>", client_kaydet)
    e.bind("<KP_Enter>", client_kaydet)
client_giris["tel"].bind("<KeyRelease>",
                         lambda ev: ev.keysym not in ("Left", "Right", "Home", "End", "Tab", "Shift_L",
                                                      "Shift_R", "Return", "KP_Enter") and client_tel_duzelt())
client_giris["tel"].bind("<<Paste>>", lambda ev: pencere.after_idle(client_tel_duzelt))
ttk.Button(s_client, text="Kaydet, Onaya Gönder ve Fiş Yazdır", command=client_kaydet, style="Yesil.TButton",
           cursor="hand2").pack(fill="x")

# Client: onay bekleyen kayıtları (onaylanınca veya reddedilince listeden kalkar)
client_cerceve = ttk.LabelFrame(s_client, text="Onay Bekleyen Kayıtlarım", padding=8)
client_cerceve.pack(fill="both", expand=True, pady=(6, 0))
client_alt = ttk.Frame(client_cerceve)
client_alt.pack(side="bottom", fill="x", pady=(6, 0))
t_client = tablo(client_cerceve, ("Durum", "Tarih", "Müşteri", "Telefon", "Model", "Arıza", "Müşteri Fiyatı", "Personel"))
t_client.configure(height=3)

def client_listele():
    secili = t_client.selection()
    satirlar = [(r[0], ("Beklemede", trt(r[1]), *[x or "" for x in r[2:6]], tl(r[6]) if r[6] else "-", r[7] or ""))
                for r in db.execute("SELECT id,tarih,ad,tel,model,ariza,fiyat,personel FROM bekleyen "
                                    "ORDER BY id>0, id DESC")]
    satirlar = [(k, d + kapora_kalan(k)) for k, d in satirlar]
    doldur(t_client, satirlar)
    t_client.selection_set([i for i in secili if t_client.exists(i)])
    client_cerceve.config(text=f"Onay Bekleyen Kayıtlarım ({len(satirlar)})")

def secileni_yazdir():
    if not t_client.selection():
        return messagebox.showinfo("Yazdır", "Önce listeden bir kayıt seçin.")
    alanlar = ("no", "tarih", "ad", "tel", "model", "ariza", "malzeme", "sifre", "desen")
    r = db.execute("SELECT id,tarih,ad,tel,model,ariza,malzeme,sifre,desen FROM bekleyen WHERE id=?",
                   (t_client.selection()[0],)).fetchone()
    if not r:
        client_listele()
        return messagebox.showinfo("Yazdır", "Bu kayıt artık beklemede değil.")
    k = {a: x or "" for a, x in zip(alanlar, r)}
    if k["no"] < 0:
        k["no"] = "-"
    k["tarih"] = trt(k["tarih"])
    fis_yazdir(k)

ttk.Button(client_alt, text="🖨  Seçili Kaydı Yazdır", command=secileni_yazdir, style="Ana.TButton",
           cursor="hand2").pack(side="left")
ttk.Button(client_alt, text="Son Fişi Tekrar Yazdır", command=tekrar_yazdir).pack(side="right")

# Administrator: Müşteri Kayıtları sekmesinin üstünde bekleyenler
bek_cerceve = ttk.LabelFrame(s_kayit, text="Bekleyen Kayıtlar", padding=8)
bek_cerceve.pack(fill="x", pady=(0, 8), before=s_kayit.winfo_children()[0])
t_bekleyen = tablo(bek_cerceve, ("Durum", "Tarih", "Müşteri", "Telefon", "Model", "Arıza", "Malzeme", "Şifre",
                                 "Desen", "Fiyat", "Personel"))
t_bekleyen.configure(height=4)
t_bekleyen.master.pack_configure(expand=False)

def kapora_kalan(kimlik):
    if "kapora" not in [c[1] for c in db.execute("PRAGMA table_info(bekleyen)")]:
        return ("", "")
    r = db.execute("SELECT fiyat, kapora FROM bekleyen WHERE id=?", (kimlik,)).fetchone()
    if not r or not r[0]:
        return ("", "")
    return (tl(r[1] or 0), tl(float(r[0]) - (r[1] or 0)))

def bekleyenleri_goster():
    secili = t_bekleyen.selection()
    satirlar = [(r[0], ("Beklemede", trt(r[1]), *[x or "" for x in r[2:11]]))
                for r in db.execute("SELECT * FROM bekleyen ORDER BY id<0, id")]
    satirlar = [(k, d + kapora_kalan(k)) for k, d in satirlar]
    doldur(t_bekleyen, satirlar)
    t_bekleyen.selection_set([i for i in secili if t_bekleyen.exists(i)])
    bek_cerceve.config(text=f"Bekleyen Kayıtlar ({len(satirlar)})")

def onayla():
    global onaylanan
    if not t_bekleyen.selection():
        return messagebox.showinfo("Onay", "Önce bekleyen bir kayıt seçin.")
    r = db.execute("SELECT * FROM bekleyen WHERE id=?", (t_bekleyen.selection()[0],)).fetchone()
    if not r:
        return bekleyenleri_goster()
    temizle()
    for k, v in zip(("tarih", "ad", "tel", "model", "ariza", "malzeme"), (trt(r[1]), *r[2:])):
        giris[k].delete(0, "end")
        giris[k].insert(0, v or (TEL_ON if k == "tel" else ""))
    admin_sifre.insert(0, r[7] or "")
    admin_desen.yaz(r[8])
    if r[9]:  # Client'ın girdiği müşteri fiyatı
        giris["fiyat"].delete(0, "end")
        giris["fiyat"].insert(0, f"{r[9]:.2f}".replace(".", ","))
    onaylanan = r[0]
    defter.select(s_form)
    giris["usd"].focus_set()

def reddet():
    iade_reddet(t_bekleyen)

bek_dugmeler = ttk.Frame(bek_cerceve)
bek_dugmeler.pack(fill="x")
ttk.Button(bek_dugmeler, text="Onayla", style="Ana.TButton", command=onayla).pack(side="left")
ttk.Button(bek_dugmeler, text="Reddet", command=reddet).pack(side="left", padx=5)

def bekleyen_izle():
    if aktif_rol == "Administrator":
        bekleyenleri_goster()
    if aktif_rol == "Client":
        client_listele()
    pencere.after(5000, bekleyen_izle)

# ---------- PROFİLİM ----------
s_profil = ttk.Frame(defter, padding=20)
defter.add(s_profil, text="Profilim")
profil_ad = tk.Label(s_profil, bg=ZEMIN, fg=KOYU, font=("Segoe UI", 16, "bold"))
profil_ad.pack(anchor="w", pady=(0, 10))
profil_alan = tk.Frame(s_profil, bg=ZEMIN)
profil_alan.pack(fill="x")

def profil_karti(baslik, renk):
    dis = tk.Frame(profil_alan, bg=ZEMIN)
    dis.pack(side="left", anchor="n", padx=(0, 12))
    return dis, kart(dis, baslik, renk)

def profil_kutusu(ana, metin):
    tk.Label(ana, text=metin, bg="white", font=("Segoe UI", 10, "bold")).pack(anchor="w")
    e = ttk.Entry(ana, width=28, show="●")
    e.pack(fill="x", pady=(2, 8))
    return e

sifre_cercevesi, k = profil_karti("🔒  Şifremi Değiştir", "#2563EB")
p_eski = profil_kutusu(k, "Mevcut şifre")
p_yeni = profil_kutusu(k, "Yeni şifre")
p_tekrar = profil_kutusu(k, "Yeni şifre (tekrar)")

def sifremi_degistir():
    if aktif_rol != "Administrator":
        return
    if not sifre_dogru(ROLLER[aktif_rol], p_eski.get()):
        return messagebox.showerror("Hata", "Mevcut şifre yanlış.")
    if len(p_yeni.get()) < 4 or p_yeni.get() != p_tekrar.get():
        return messagebox.showerror("Hata", "Yeni şifre en az 4 karakter olmalı ve iki kutu aynı olmalı.")
    sifre_yaz(ROLLER[aktif_rol], p_yeni.get())
    for e in (p_eski, p_yeni, p_tekrar):
        e.delete(0, "end")
    messagebox.showinfo("Tamam", "Şifreniz değiştirildi.")

ttk.Button(k, text="Şifreyi Değiştir", style="Ana.TButton", command=sifremi_degistir).pack(fill="x")

tk.Label(k, text="Client PIN’i (4 rakam, iki kez)", bg="white", font=("Segoe UI", 10, "bold")).pack(anchor="w", pady=(12, 2))
pin1, pin2 = ttk.Entry(k, width=10, show="●"), ttk.Entry(k, width=10, show="●")
pin1.pack(anchor="w")
pin2.pack(anchor="w", pady=4)
pin_sonuc = queue.Queue()

def pin_izle():
    if pin_sonuc.empty():
        return pencere.after(300, pin_izle)
    messagebox.showinfo("Client PIN", pin_sonuc.get())

def pin_kaydet():
    pin = pin1.get()
    if aktif_rol != "Administrator":
        return
    if not re.fullmatch(r"[0-9]{4}", pin) or pin != pin2.get():
        return messagebox.showerror("Hata", "PIN 4 rakam olmalı ve iki kutu aynı olmalı.")

    def is_():
        try:
            bulut_giris()
            ozet = hashlib.sha256(("doctor-mobile:" + pin).encode()).hexdigest()
            istek("POST", "/rest/v1/rpc/client_pin_yaz", {"ozet": ozet})
            pin_sonuc.put("Client PIN’i kaydedildi.")
        except Exception as hata:
            pin_sonuc.put(f"PIN kaydedilemedi: {hata}")
    pin1.delete(0, "end")
    pin2.delete(0, "end")
    threading.Thread(target=is_, daemon=True).start()
    pin_izle()

ttk.Button(k, text="Client PIN’ini Kaydet", command=pin_kaydet).pack(fill="x")

yazici_cercevesi, k = profil_karti("🖨  Fiş Yazıcısı", "#0F766E")
tk.Label(k, text="Yazıcı (boş: Windows varsayılanı)", bg="white").pack(anchor="w")
p_yazici = ttk.Combobox(k, width=32, state="readonly")
p_yazici.pack(fill="x", pady=(2, 8))
tk.Label(k, text="Kağıt genişliği (mm)", bg="white").pack(anchor="w")
p_kagit = ttk.Combobox(k, values=("30x40", "40x30", "50", "58", "80"), width=8, state="readonly")
p_kagit.pack(anchor="w", pady=(2, 8))

def yazici_kaydet(*_):
    with db:
        db.execute("INSERT OR REPLACE INTO ayar VALUES('yazici',?)", (p_yazici.get(),))
        db.execute("INSERT OR REPLACE INTO ayar VALUES('kagit',?)", (p_kagit.get(),))

def yazicilari_listele():
    try:
        adlar = ps_calistir("[System.Drawing.Printing.PrinterSettings]::InstalledPrinters").splitlines()
    except (OSError, subprocess.SubprocessError):
        adlar = []
    p_yazici.config(values=[""] + [a.strip() for a in adlar if a.strip()])

def deneme_fisi():
    fis_yazdir({"no": 0, "tarih": bugun(), "ad": "Deneme Müşterisi", "tel": "", "model": "Deneme", "ariza": "",
                "malzeme": "", "sifre": "1234", "desen": "1-2-3-5-7"})

p_yazici.config(postcommand=yazicilari_listele)
p_yazici.bind("<<ComboboxSelected>>", yazici_kaydet)
p_kagit.bind("<<ComboboxSelected>>", yazici_kaydet)
ttk.Button(k, text="Deneme Fişi Yazdır", command=deneme_fisi).pack(fill="x")

client_sifirla, k = profil_karti("👤  Client Şifresini Sıfırla", "#7C3AED")
p_client = profil_kutusu(k, "Client için yeni şifre")

def client_sifre_ver():
    if len(p_client.get()) < 4:
        return messagebox.showerror("Hata", "Şifre en az 4 karakter olmalı.")
    sifre_yaz(ROLLER["Client"], p_client.get())
    p_client.delete(0, "end")
    messagebox.showinfo("Tamam", "Client şifresi değiştirildi.")

ttk.Button(k, text="Kaydet", command=client_sifre_ver).pack(fill="x")

def rol_uygula(rol):
    global aktif_rol, son_fis
    aktif_rol, son_fis = rol, None
    yonetici = (s_form, s_kayit, s_rapor, s_odeme, s_siparis, s_hakkinda)
    for sayfa in yonetici if rol == "Client" else (s_client, s_ckayit, s_csip):
        defter.hide(sayfa)
    for sayfa in (s_client, s_ckayit, s_csip) if rol == "Client" else yonetici:
        defter.add(sayfa)
    profil_ad.config(text=f"Giriş yapan: {rol}")
    gecis_btn.config(text="⇄  Administrator'a Geç" if rol == "Client" else "⇄  Client'a Geç")
    for e in (p_eski, p_yeni, p_tekrar, p_client):
        e.delete(0, "end")
    p_yazici.set(ayar_oku("yazici"))
    p_kagit.set(ayar_oku("kagit", "30x40"))
    if rol == "Client":  # şifreleri yalnızca Administrator değiştirir
        sifre_cercevesi.pack_forget()
        client_sifirla.pack_forget()
    else:
        sifre_cercevesi.pack(side="left", anchor="n", padx=(0, 12), before=yazici_cercevesi)
        client_sifirla.pack(side="left", anchor="n")
    temizle()
    client_temizle()
    client_listele()
    if rol == "Client":
        defter.select(s_client)
    else:
        yenile()
        bekleyenleri_goster()
        defter.select(s_kayit if t_bekleyen.get_children() else s_form)

def giris_yap():
    global aktif_rol
    aktif_rol = None
    pencere.withdraw()
    rol = None
    if sifreler_var() or sifre_belirle():
        rol = giris_penceresi()
    if not rol:
        return pencere.destroy()
    rol_uygula(rol)
    pencere.deiconify()
    try:
        pencere.state("zoomed")
    except tk.TclError:
        pass
    (client_giris if rol == "Client" else giris)["ad"].focus_set()

def cikis_yap():
    oneri_kapat()
    giris_yap()

def rol_degistir():
    oneri_kapat()
    if aktif_rol == "Administrator":
        rol_uygula("Client")  # yetki azaldığı için şifre sorulmaz
    else:
        rol = giris_penceresi("Administrator")
        if not rol:
            return
        rol_uygula(rol)
    (client_giris if aktif_rol == "Client" else giris)["ad"].focus_set()

ttk.Button(baslik_cubugu, text="⏻  Çıkış Yap", command=cikis_yap, cursor="hand2").pack(side="right")
gecis_btn = ttk.Button(baslik_cubugu, style="Ana.TButton", command=rol_degistir, cursor="hand2")
gecis_btn.pack(side="right", padx=8)

oneri_bagla(client_giris["model"], client_kaydet)

# ---------- BULUT EŞİTLEME ----------
BULUT_URL = "https://vaakufxfaxpjjfvikdpy.supabase.co"
BULUT_ANAHTAR = "sb_publishable_iv1xhxQYk4pTK_M3Gg1ZsQ_iHpS9HRH"
BULUT_DOSYASI = os.path.join(AYAR_KLASORU, "bulut.key")
if "kapora" not in [c[1] for c in db.execute("PRAGMA table_info(bekleyen)")]:
    db.execute("ALTER TABLE bekleyen ADD COLUMN kapora REAL DEFAULT 0")
    db.commit()
SUTUNLAR = {"kayit": "tarih,ad,tel,model,ariza,malzeme,usd,kur,fiyat,yuzde,maliyet,kar,nezar,murat,sifre,desen,personel,onayli,kapora,kalan,odendi".split(","),
            "odeme": "tarih,tutar,aciklama".split(","),
            "bekleyen": "tarih,ad,tel,model,ariza,malzeme,sifre,desen,fiyat,personel,kapora".split(",")}
METIN = {"tarih", "ad", "tel", "model", "ariza", "malzeme", "aciklama", "sifre", "desen", "personel"}
kimlik_degisti = {}  # buluta gönderilince numarası değişen bekleyenler
oturum = {"jeton": None, "son": 0, "bilgi": ""}

def giris_bilgisi():
    return oturum["bilgi"] or oku(BULUT_DOSYASI)
esit_sonuc = queue.Queue()

def esitleme_hazirla(vt):
    vt.executescript("""CREATE TABLE IF NOT EXISTS kuyruk(t TEXT, id INTEGER, n INTEGER, PRIMARY KEY(t, id));
CREATE TABLE IF NOT EXISTS bayrak(x INTEGER);""")
    ilk_bekleyen = not vt.execute("SELECT 1 FROM sqlite_master WHERE name='bekleyen_ekle'").fetchone()
    for t in SUTUNLAR:
        kosul = "WHEN NOT EXISTS(SELECT 1 FROM bayrak)"
        vt.executescript(f"""
CREATE TRIGGER IF NOT EXISTS {t}_ekle AFTER INSERT ON {t} {kosul} BEGIN
 UPDATE {t} SET id = -(abs(random() % 1000000000000) + 1) WHERE id = NEW.id;
END;
CREATE TRIGGER IF NOT EXISTS {t}_yeni AFTER UPDATE OF id ON {t} {kosul} AND NEW.id < 0 BEGIN
 INSERT OR REPLACE INTO kuyruk VALUES('{t}', NEW.id, random()); END;
CREATE TRIGGER IF NOT EXISTS {t}_degis AFTER UPDATE ON {t} {kosul} AND NEW.id = OLD.id BEGIN
 INSERT OR REPLACE INTO kuyruk VALUES('{t}', NEW.id, random()); END;
CREATE TRIGGER IF NOT EXISTS {t}_sil AFTER DELETE ON {t} {kosul} BEGIN
 INSERT OR REPLACE INTO kuyruk VALUES('{t}', OLD.id, random()); END;""")
    if ilk_bekleyen:  # eşitlemeden önce açılmış bekleyenler de buluta gönderilsin
        vt.execute("UPDATE bekleyen SET id = -id WHERE id > 0")
        vt.commit()

def istek(yontem, yol, veri=None, sure=30):
    basliklar = {"apikey": BULUT_ANAHTAR, "Content-Type": "application/json", "Prefer": "return=representation"}
    if oturum["jeton"]:
        basliklar["Authorization"] = "Bearer " + oturum["jeton"]
    r = urllib.request.Request(BULUT_URL + yol, method=yontem, headers=basliklar,
                               data=None if veri is None else json.dumps(veri).encode())
    try:
        with urllib.request.urlopen(r, timeout=sure) as c:
            return json.loads(c.read() or "null")
    except urllib.error.HTTPError as e:  # sunucunun açıklamasını da göster
        raise RuntimeError(f"Sunucu hatası {e.code}: {e.read().decode('utf-8', 'replace')[:200]}")

def tam_sayi(satir):
    """Sunucuda smallint olan sütunlar 0.0 değil 0 gitmeli (yoksa HTTP 400)."""
    return {a: int(d) if a in ("odendi", "onayli") and d is not None else d for a, d in satir.items()}

def bulut_giris():
    if time.time() < oturum["son"]:
        return
    bilgi = giris_bilgisi().split("\n", 1)
    if len(bilgi) != 2:
        raise RuntimeError("Hakkında sekmesinden çevrimiçi giriş yapın.")
    oturum["jeton"] = None
    c = istek("POST", "/auth/v1/token?grant_type=password", {"email": bilgi[0], "password": bilgi[1]})
    oturum.update(jeton=c["access_token"], son=time.time() + 3000)

def hepsini_al(t):
    tum = []
    while True:
        d = istek("GET", f"/rest/v1/{t}?select=*&order=id&limit=1000&offset={len(tum)}")
        tum += d
        if len(d) < 1000:
            return tum

def bulut_esitle(yol):
    """Önce yerel değişiklikleri gönderir, sonra buluttaki veriyi indirir. Değişiklik olduysa True."""
    bulut_giris()
    vt = sqlite3.connect(yol, timeout=30)
    try:
        esitleme_hazirla(vt)
        if not vt.execute("PRAGMA user_version").fetchone()[0]:
            for t in ("kayit", "odeme"):
                yerel = vt.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
                uzak = len(hepsini_al(t))
                if yerel > uzak:
                    raise RuntimeError(f"İlk eşitleme durduruldu: bilgisayarda {yerel}, internette {uzak} "
                                       f"{t} var. Önce güncel musteri.db dosyasını web sitesinden aktarın.")
            vt.execute("PRAGMA user_version = 1")
            vt.execute("DELETE FROM kuyruk WHERE t <> 'bekleyen'")
            vt.commit()
        if not vt.execute("SELECT 1 FROM ayar WHERE anahtar='sifre_gonderildi'").fetchone():
            # sifre/desen eskiden eşitlenmiyordu: indirme yerelleri silmeden önce bir kez gönder
            for kid, sifre, desen in vt.execute("SELECT id,sifre,desen FROM kayit WHERE id>0 AND "
                                                "(IFNULL(sifre,'')<>'' OR IFNULL(desen,'')<>'')").fetchall():
                istek("PATCH", f"/rest/v1/kayit?id=eq.{kid}", {"sifre": sifre or "", "desen": desen or ""})
            vt.execute("INSERT INTO ayar VALUES('sifre_gonderildi','1')")
            vt.commit()
        degisti = False
        for t, kid, n in vt.execute("SELECT t, id, n FROM kuyruk").fetchall():
            alanlar = SUTUNLAR[t]
            r = vt.execute(f"SELECT {','.join(alanlar)} FROM {t} WHERE id=?", (kid,)).fetchone()
            yeni_id = None
            if kid < 0 and r:
                yeni_id = istek("POST", f"/rest/v1/{t}", tam_sayi(dict(zip(alanlar, r))))[0]["id"]
            elif kid > 0 and r:
                if not istek("PATCH", f"/rest/v1/{t}?id=eq.{kid}", tam_sayi(dict(zip(alanlar, r)))):
                    degisti = True  # başka cihazda silinmiş
            elif kid > 0:
                istek("DELETE", f"/rest/v1/{t}?id=eq.{kid}")
            with vt:
                vt.execute("INSERT INTO bayrak VALUES(1)")
                if yeni_id:
                    if t == "bekleyen":
                        kimlik_degisti[kid] = yeni_id
                    vt.execute(f"DELETE FROM {t} WHERE id=?", (yeni_id,))
                    vt.execute(f"UPDATE {t} SET id=? WHERE id=?", (yeni_id, kid))
                    vt.execute("UPDATE kuyruk SET id=? WHERE t=? AND id=? AND n<>?", (yeni_id, t, kid, n))
                    degisti = True
                vt.execute("DELETE FROM kuyruk WHERE t=? AND id=? AND n=?", (t, kid, n))
                vt.execute("DELETE FROM bayrak")
        for t, alanlar in SUTUNLAR.items():
            uzak = {r["id"]: tuple(r[a] if r[a] is not None else ("" if a in METIN else 0) for a in alanlar)
                    for r in hepsini_al(t)}
            with vt:
                vt.execute("BEGIN IMMEDIATE")
                bekleyen = {r[0] for r in vt.execute("SELECT id FROM kuyruk WHERE t=?", (t,))}
                yerel = {r[0]: r[1:] for r in vt.execute(f"SELECT id,{','.join(alanlar)} FROM {t}")}
                if t != "bekleyen" and not uzak and any(i > 0 for i in yerel):
                    raise RuntimeError("İnternetteki veri boş görünüyor; yerel veriler korunuyor.")
                vt.execute("INSERT INTO bayrak VALUES(1)")
                for i in set(yerel) - set(uzak) - bekleyen:
                    if i > 0:
                        vt.execute(f"DELETE FROM {t} WHERE id=?", (i,))
                        degisti = True
                for i, r in uzak.items():
                    if i not in bekleyen and yerel.get(i) != r:
                        if i in yerel:
                            vt.execute(f"UPDATE {t} SET {','.join(a + '=?' for a in alanlar)} WHERE id=?", (*r, i))
                        else:
                            vt.execute(f"INSERT INTO {t}(id,{','.join(alanlar)}) "
                                       f"VALUES({','.join('?' * (len(alanlar) + 1))})", (i, *r))
                        degisti = True
                vt.execute("DELETE FROM bayrak")
        return degisti
    finally:
        vt.close()

esit_durum = {"calisiyor": False, "son": 0, "yenile": False}

def esit_is():
    try:
        esit_sonuc.put((bulut_esitle(os.path.join(KLASOR, "musteri.db")), f"Eşitlendi {datetime.now():%H:%M}"))
    except Exception as hata:
        esit_sonuc.put((True, f"Eşitlenemedi: {hata}"))

def esit_baslat():
    if not esit_durum["calisiyor"] and not duzenlenen and giris_bilgisi():
        esit_durum.update(calisiyor=True, son=time.time())
        threading.Thread(target=esit_is, daemon=True).start()

def esit_izle():
    while not esit_sonuc.empty():
        degisti, metin = esit_sonuc.get()
        esit_durum["calisiyor"] = False
        esit_durum["yenile"] |= degisti
        esit_etiket.config(text=metin[:110])
    if esit_durum["yenile"] and not duzenlenen:
        esit_durum["yenile"] = False
        yenile()
    gecen = time.time() - esit_durum["son"]
    if gecen > 60 or (gecen > 10 and db.execute("SELECT 1 FROM kuyruk").fetchone()):
        esit_baslat()
    pencere.after(2000, esit_izle)

def bulut_kaydet():
    if bulut_eposta.get().strip() and bulut_sifre.get():
        oturum["bilgi"] = bulut_eposta.get().strip() + "\n" + bulut_sifre.get()
        if beni_hatirla.get():
            yaz_dosya(BULUT_DOSYASI, oturum["bilgi"])
        elif os.path.exists(BULUT_DOSYASI):
            os.remove(BULUT_DOSYASI)
        oturum["son"] = 0
        yedek_al()
        esit_baslat()

esit_etiket = tk.Label(baslik_cubugu, bg="white", fg="#475569", text="Çevrimiçi giriş yapılmadı")
esit_etiket.pack(side="right", padx=10)
k = bolum("Çevrimiçi Eşitleme (web sitesiyle ortak veriler)")
k.pack_configure(before=s_hakkinda.winfo_children()[0])
s_satir = ttk.Frame(k)
s_satir.pack(anchor="w")
ttk.Label(s_satir, text="E-posta:").pack(side="left")
bulut_eposta = ttk.Entry(s_satir, width=30)
bulut_eposta.insert(0, ALICI)
bulut_eposta.pack(side="left", padx=5)
ttk.Label(s_satir, text="Site şifresi:").pack(side="left")
bulut_sifre = ttk.Entry(s_satir, show="*", width=20)
bulut_sifre.pack(side="left", padx=5)
ttk.Button(s_satir, text="Giriş Yap ve Eşitle", style="Ana.TButton", command=bulut_kaydet).pack(side="left")
beni_hatirla = tk.BooleanVar(value=True)
ttk.Checkbutton(k, text="Beni hatırla", variable=beni_hatirla).pack(anchor="w", pady=(6, 0))
kayitli = oku(BULUT_DOSYASI).split("\n", 1)
if len(kayitli) == 2:
    bulut_eposta.delete(0, "end")
    bulut_eposta.insert(0, kayitli[0])
    bulut_sifre.insert(0, kayitli[1])
    esit_etiket.config(text="Eşitleniyor...")
esitleme_hazirla(db)
esit_izle()

# ---------- SİPARİŞLER ----------
s_siparis = ttk.Frame(defter, padding=10)
defter.insert(s_hakkinda, s_siparis, text="Siparişler")
SIP_SUTUN = ("Tarih", "Müşteri", "Telefon", "Model", "Arızalı Ürün", "Fiyat", "Kapora", "Kalan")
sip_olay = queue.Queue()
sip_veri = {}

def sip_bolum(baslik, eylem_adi, eylem):
    k = ttk.LabelFrame(s_siparis, text=baslik, padding=6)
    k.pack(fill="both", expand=True, pady=4)
    ust = ttk.Frame(k)
    ust.pack(fill="x")
    ttk.Button(ust, text=eylem_adi, style="Ana.TButton", command=lambda: eylem(t)).pack(side="left")
    ttk.Button(ust, text="Sil", command=lambda: sip_sil(t)).pack(side="left", padx=6)
    t = tablo(k, SIP_SUTUN)
    return t

def sip_arka(is_=None):
    """Sunucu işini arka planda yapar, ardından listeyi yeniler."""
    def calis():
        try:
            bulut_giris()
            csip_gonder()
            mesaj = is_() if is_ else None
            if mesaj:  # liste alınamasa da yapılan işlem kaybolmasın
                sip_olay.put((None, mesaj))
            sip_olay.put((istek("GET", "/rest/v1/siparis?durum=neq.tamam&select=*&order=id"), None))
        except Exception as hata:
            sip_olay.put((None, f"Sipariş işlemi yapılamadı: {hata}" if is_ else None))
            sip_olay.put((None, ("durum", f"Siparişler alınamadı: {hata}")))
    threading.Thread(target=calis, daemon=True).start()

def sip_secili(t):
    if not t.selection():
        messagebox.showinfo("Sipariş", "Önce bir sipariş seçin.")
        return None
    return sip_veri.get(t.selection()[0])

def sip_gec(t):
    r = sip_secili(t)
    if r:
        sip_arka(lambda: istek("PATCH", f"/rest/v1/siparis?id=eq.{r['id']}", {"durum": "bekleniyor"}) and None)

def sip_sil(t):
    r = sip_secili(t)
    if r and messagebox.askyesno("Sil", f"{r['ad']} siparişi silinsin mi?"):
        sip_arka(lambda: istek("DELETE", f"/rest/v1/siparis?id=eq.{r['id']}") and None)

def sip_onayla(t):
    """Siparişi bekleyen müşterilere taşır; kayıt, bekleyen onaylanınca oluşur."""
    r = sip_secili(t)
    if not r:
        return

    def goster():
        esit_durum["son"] = 0  # hemen eşitle
        defter.select(s_kayit)

    def is_():
        if istek("POST", "/rest/v1/rpc/siparis_bekleyene", {"no": r["id"]}):
            return ("kaydet", goster)
        return "Bu sipariş başka bir cihazda işlenmiş."
    sip_arka(is_)

t_yeni_sip = sip_bolum("Sipariş Tablosu (yeni gelenler)", "Sipariş Geç", sip_gec)
t_bekle_sip = sip_bolum("Müşteri Bekleniyor", "Onay Ver", sip_onayla)
sip_bilgi = ttk.Label(s_siparis)
sip_bilgi.pack(anchor="w")

def sip_izle():
    while not sip_olay.empty():
        liste, mesaj = sip_olay.get()
        if isinstance(mesaj, tuple) and mesaj[0] == "kaydet":
            mesaj[1]()
        elif isinstance(mesaj, tuple):
            sip_bilgi.config(text=mesaj[1][:150])
            csip_bilgi.config(text=mesaj[1][:150])
        elif mesaj:
            messagebox.showerror("Sipariş", mesaj)
        if liste is not None:
            csip_bilgi.config(text="")
            sip_veri.clear()
            sip_veri.update({str(r["id"]): r for r in liste})
            sip_bilgi.config(text="")
            doldur(t_csip, [(r["id"], (trt(r["tarih"]), r["ad"], r["tel"], r["model"], r["urun"], tl(r["fiyat"]),
                                       tl(r["kapora"]), tl(r["fiyat"] - r["kapora"]),
                                       "Müşteri bekleniyor" if r["durum"] == "bekleniyor" else "Yeni"))
                            for r in liste])
            for t, durum_ in ((t_yeni_sip, "yeni"), (t_bekle_sip, "bekleniyor")):
                secili = t.selection()
                doldur(t, [(r["id"], (trt(r["tarih"]), r["ad"], r["tel"], r["model"], r["urun"], tl(r["fiyat"]),
                                      tl(r["kapora"]), tl(r["fiyat"] - r["kapora"])))
                           for r in liste if r["durum"] == durum_])
                t.selection_set([i for i in secili if t.exists(i)])
            defter.tab(s_siparis, text=f"Siparişler ({sum(r['durum'] == 'yeni' for r in liste)})"
                       if any(r["durum"] == "yeni" for r in liste) else "Siparişler")
    pencere.after(500, sip_izle)

def sip_dongu():
    if giris_bilgisi():
        sip_arka()
    pencere.after(20000, sip_dongu)

# ---------- CLIENT EKRANINDA SİPARİŞ ----------
CSIP_DOSYA = os.path.join(AYAR_KLASORU, "yonetici_siparis_kuyruk.json")
try:
    csip_kuyruk = json.loads(oku(CSIP_DOSYA))
except ValueError:
    csip_kuyruk = []
csip_kilit = threading.Lock()

def csip_gonder():
    with csip_kilit:
        while csip_kuyruk:
            istek("POST", "/rest/v1/siparis", csip_kuyruk[0])
            csip_kuyruk.pop(0)
            yaz_dosya(CSIP_DOSYA, json.dumps(csip_kuyruk))

s_csip = ttk.Frame(defter, padding=(20, 6))
defter.add(s_csip, text="Sipariş Formu")
csip_form = ttk.LabelFrame(s_csip, text="Sipariş Formu", padding=10)
csip_form.pack(fill="x")
csip = {}
for n, (a, metin) in enumerate((("tarih", "Tarih"), ("ad", "Müşteri Adı"), ("tel", "Telefon Numarası"),
        ("model", "Telefon Modeli"), ("urun", "Arızalı Ürün"), ("fiyat", "Müşteri Fiyatı (TL)"),
        ("kapora", "Kapora (TL)"))):
    ttk.Label(csip_form, text=metin).grid(row=n // 4 * 2, column=n % 4, sticky="w", padx=6)
    csip_form.columnconfigure(n % 4, weight=1)
    csip[a] = ttk.Entry(csip_form)
    csip[a].grid(row=n // 4 * 2 + 1, column=n % 4, sticky="ew", padx=6, pady=(2, 8))
csip_kalan = ttk.Label(csip_form, font=("Segoe UI", 13, "bold"), foreground="#DC2626")
csip_kalan.grid(row=3, column=3, sticky="w", padx=6)

def csip_hesapla(*_):
    try:
        fiyat, kapora = sayi(csip["fiyat"].get()), sayi(csip["kapora"].get())
    except ValueError:
        csip_kalan.config(text="Tutarları kontrol edin")
        return None
    csip_kalan.config(text=f"Kalan: {tl(fiyat - kapora)}")
    return fiyat, kapora

def csip_tel(*_):
    yeni = tel_yaz(csip["tel"].get())
    if yeni != csip["tel"].get():
        csip["tel"].delete(0, "end")
        csip["tel"].insert(0, yeni)
        csip["tel"].icursor("end")

def csip_temizle():
    for e in csip.values():
        e.delete(0, "end")
    csip["tarih"].insert(0, bugun())
    csip["tel"].insert(0, TEL_ON)
    csip_hesapla()

def csip_kaydet():
    tutar = csip_hesapla()
    v = {a: e.get().strip() for a, e in csip.items()}
    try:
        v["tarih"] = iso(v["tarih"])
    except ValueError:
        return messagebox.showerror("Hata", "Tarih GG.AA.YYYY şeklinde olmalı.")
    if not v["ad"] or not tutar or not 0 <= tutar[1] <= tutar[0] or not tutar[0]:
        return messagebox.showerror("Hata", "Müşteri adı, fiyat ve kaporayı kontrol edin (kapora fiyatı aşamaz).")
    if v["tel"] == TEL_ON:
        v["tel"] = ""
    elif len(v["tel"]) != 17:
        return messagebox.showerror("Hata", "Telefon numarası eksik.")
    v["fiyat"], v["kapora"] = tutar
    with csip_kilit:
        csip_kuyruk.append(v)
        yaz_dosya(CSIP_DOSYA, json.dumps(csip_kuyruk))
    csip_temizle()
    if giris_bilgisi():
        sip_arka()
    messagebox.showinfo("Sipariş", "Sipariş kaydedildi." if giris_bilgisi() else
                        "Sipariş saklandı. Gönderilmesi için Administrator çevrimiçi giriş yapmalı.")

csip["tel"].bind("<KeyRelease>", csip_tel)
for a in ("fiyat", "kapora"):
    csip[a].bind("<KeyRelease>", csip_hesapla)
ttk.Button(s_csip, text="Siparişi Gönder", style="Yesil.TButton", command=csip_kaydet).pack(fill="x", pady=6)
csip_bilgi = ttk.Label(s_csip)
csip_bilgi.pack(anchor="w")
t_csip = tablo(s_csip, SIP_SUTUN + ("Durum",))
defter.hide(s_csip)  # yalnızca Client ekranında görünür
csip_temizle()

# ---------- CLIENT EKRANINDA MÜŞTERİ KAYITLARI ----------
s_ckayit = ttk.Frame(defter, padding=(20, 6))
defter.insert(s_csip, s_ckayit, text="Müşteri Kayıtları")
ck_ust = ttk.Frame(s_ckayit)
ck_ust.pack(fill="x")
ttk.Label(ck_ust, text="Ara (ad / telefon / model):").pack(side="left")
ck_ara = ttk.Entry(ck_ust, width=30)
ck_ara.pack(side="left", padx=6)
ck_sayi = ttk.Label(ck_ust)
ck_sayi.pack(side="left", padx=10)
ck_odenmeyen = tk.BooleanVar()
ttk.Checkbutton(ck_ust, text="Ödeme alınmayanları listele", variable=ck_odenmeyen,
                command=lambda: ck_listele()).pack(side="left", padx=10)
t_ckayit = tablo(s_ckayit, ("Durum", "Tarih", "Müşteri", "Telefon", "Model", "Arıza", "Müşteri Fiyatı", "Personel"))
ck_son = []

def ck_listele(*_):
    """Client'tan gelen kayıtlar: onay bekleyenler ve onaylananlar. Maliyet ve paylar gösterilmez."""
    aranan = ck_ara.get().casefold().split()
    satirlar = []
    for durum_, on, sorgu in (
            ("Beklemede", "b", "SELECT id,tarih,ad,tel,model,ariza,fiyat,personel,0,0 FROM bekleyen ORDER BY id DESC"),
            ("Onaylandı", "k", "SELECT id,tarih,ad,tel,model,ariza,fiyat,personel,kapora,odendi FROM kayit "
                               "WHERE onayli=1 ORDER BY tarih DESC, id DESC")):
        for r in db.execute(sorgu):
            metin = f"{r[2]} {r[3]} {r[4]}".casefold()
            rakam = re.sub(r"\D", "", ck_ara.get())
            if all(p in metin for p in aranan) or (len(rakam) >= 4 and rakam in re.sub(r"\D", "", r[3] or "")):
                if on == "b":
                    para = kapora_kalan(r[0])
                else:
                    para = (tl(r[8] or 0), "Alındı ✓" if r[9] else tl((r[6] or 0) - (r[8] or 0)))
                satirlar.append((f"{on}{r[0]}", (durum_, trt(r[1]), r[2], r[3] or "", r[4] or "", r[5] or "",
                                                 tl(r[6]) if r[6] else "-", r[7] or "", *para)))
    if ck_odenmeyen.get():
        satirlar = [r for r in satirlar if r[0].startswith("k") and r[1][-1] != "Alındı ✓"]
    if satirlar != ck_son:  # değişmediyse kaydırma konumu korunur
        ck_son[:] = satirlar
        doldur(t_ckayit, satirlar)
        for kimlik, degerler in satirlar:
            if degerler[-1] == "Alındı ✓":
                t_ckayit.item(kimlik, tags=("odendi",))
        ck_sayi.config(text=f"{len(satirlar)} kayıt")

def ck_izle():
    ck_listele()
    pencere.after(3000, ck_izle)

ck_ara.bind("<KeyRelease>", ck_listele)
defter.hide(s_ckayit)  # yalnızca Client ekranında görünür
ck_izle()

# ---------- KAPORA, KALAN VE ÖDEME ALINDI ----------
def sutun_ekle(t, yeni):
    sutunlar = list(t["columns"]) + yeni
    t.config(columns=sutunlar)
    for s_ in sutunlar:
        t.heading(s_, text=s_)
        t.column(s_, width=95)

for t_ in (t_bekleyen, t_client, t_ckayit):
    sutun_ekle(t_, ["Kapora", "Kalan"])
for t_ in (t_kayit, t_ckayit):
    t_.tag_configure("odendi", background="#BBF7D0")

def odeme_al(t):
    secili = t.selection()[0].lstrip("k") if t.selection() else ""
    if not secili.lstrip("-").isdigit():
        return messagebox.showinfo("Ödeme", "Önce onaylanmış bir müşteri kaydı seçin.")
    if messagebox.askyesno("Ödeme", "Bu kaydın ödemesi alındı mı?"):
        with db:
            db.execute("UPDATE kayit SET odendi=1 WHERE id=?", (int(secili),))
        yenile()
        ck_listele()

for kutu_, t_ in ((s_kayit, t_kayit), (s_ckayit, t_ckayit)):
    ttk.Button(kutu_, text="✔ Ödeme Alındı", style="Yesil.TButton",
               command=lambda t=t_: odeme_al(t)).pack(anchor="e", before=t_.master)
yenile()

IADE_SUTUN = ("Tarih", "Müşteri", "Telefon", "Model", "Arıza", "Fiyat", "Kapora", "İade Nedeni", "Reddeden")

def iade_satirlari(liste):
    return [(r["id"], (trt(r["tarih"]), r.get("ad") or "", r.get("tel") or "", r.get("model") or "",
                       r.get("ariza") or "", tl(float(r["fiyat"])) if r.get("fiyat") else "-",
                       tl(float(r.get("kapora") or 0)), r["neden"], r.get("reddeden") or "")) for r in liste]

def iade_nedeni(ad):
    neden = simpledialog.askstring("İade Nedeni", f"{ad} reddediliyor. İade nedenini yazın:", parent=pencere)
    if neden is not None and not neden.strip():
        messagebox.showerror("Hata", "İade nedeni boş olamaz.")
    return (neden or "").strip()

# ---------- İADE ----------
s_iade = ttk.Frame(defter, padding=10)
defter.insert(s_profil, s_iade, text="İade")
iade_olay = queue.Queue()
ttk.Button(s_iade, text="Yenile", command=lambda: iade_arka()).pack(anchor="w")
iade_bilgi = ttk.Label(s_iade)
iade_bilgi.pack(anchor="w")
t_iade = tablo(s_iade, IADE_SUTUN)
t_iade.column("İade Nedeni", width=300)

def iade_arka(no=None, neden=None):
    def calis():
        try:
            bulut_giris()
            if no is not None:
                if istek("POST", "/rest/v1/rpc/iade_et", {"no": no, "neden": neden}):
                    iade_olay.put(("silindi", no))
                else:
                    iade_olay.put(("hata", "Kayıt internette bulunamadı; başka cihazda işlenmiş olabilir."))
            iade_olay.put(("liste", istek("POST", "/rest/v1/rpc/iade_listesi", {})))
        except Exception as hata:
            iade_olay.put(("hata" if no is not None else "bilgi", f"İade işlemi yapılamadı: {hata}"))
    threading.Thread(target=calis, daemon=True).start()

def iade_reddet(t):
    if not t.selection():
        return messagebox.showinfo("Reddet", "Önce bekleyen bir kayıt seçin.")
    iade_reddet_no(int(t.selection()[0]), t.item(t.selection()[0], "values")[2])

def iade_reddet_no(no, ad):
    if no < 0:
        return messagebox.showinfo("Reddet", "Kayıt henüz internete gönderilmedi, biraz sonra tekrar deneyin.")
    if not giris_bilgisi():
        return messagebox.showerror("Reddet", "Önce Hakkında sekmesinden çevrimiçi giriş yapın.")
    neden = iade_nedeni(ad)
    if neden:
        iade_arka(no, neden)

iade_tum = []

def iade_listele(*_):
    """İndirilen iade listesini arama kutusuna göre gösterir (ad, telefon, model, neden)."""
    q = iade_ara.get()
    parcalar, rakam = q.casefold().split(), re.sub(r"\D", "", q)
    bulunan = [r for r in iade_tum
               if all(p in f"{r.get('ad')} {r.get('tel')} {r.get('model')} {r.get('neden')}".casefold() for p in parcalar)
               or (len(rakam) >= 4 and rakam in re.sub(r"\D", "", r.get("tel") or ""))]
    doldur(t_iade, iade_satirlari(bulunan))
    iade_bilgi.config(text=f"{len(bulunan)} iade kaydı")

iade_ust = ttk.Frame(s_iade)
iade_ust.pack(fill="x", before=t_iade.master)
ttk.Label(iade_ust, text="🔎  Ara (ad, telefon, model, neden):").pack(side="left")
iade_ara = ttk.Entry(iade_ust, width=35)
iade_ara.pack(side="left", padx=8)
iade_ara.bind("<KeyRelease>", iade_listele)

def iade_izle():
    while not iade_olay.empty():
        tur, veri_ = iade_olay.get()
        if tur == "liste":
            iade_tum[:] = veri_
            iade_listele()
        elif tur == "silindi":
            if kimlik_degisti.get(onaylanan, onaylanan) == veri_:
                temizle()
            with db:
                db.execute("DELETE FROM bekleyen WHERE id=?", (veri_,))
            bekleyenleri_goster()
            client_listele()
            defter.select(s_iade)
        elif tur == "bilgi":
            iade_bilgi.config(text=veri_[:150])
        else:
            messagebox.showerror("İade", veri_[:300])
    pencere.after(500, iade_izle)

def iade_dongu():
    if giris_bilgisi():
        iade_arka()
    pencere.after(30000, iade_dongu)

iade_izle()
iade_dongu()

# ---------- CLIENT KAYITLARI: PIN, YAZDIR, REDDET (ayrı Client programıyla aynı) ----------
PIN_DOSYA = os.path.join(AYAR_KLASORU, "client_pin.txt")
pin_durum = {"ozet": oku(PIN_DOSYA), "sayi": 0, "bitis": 0.0}
pin_gelen = queue.Queue()

def pin_indir():
    def calis():
        try:
            bulut_giris()
            pin_gelen.put(istek("POST", "/rest/v1/rpc/client_pin_al", {}) or "")
        except Exception:
            pass  # internet yoksa son bilinen PIN geçerli
    if giris_bilgisi():
        threading.Thread(target=calis, daemon=True).start()

kilit_ekrani = tk.Frame(s_ckayit, bg="white")
kilit_orta = tk.Frame(kilit_ekrani, bg="white")
kilit_orta.pack(pady=60)
kilit_baslik = tk.Label(kilit_orta, bg="white", font=("Segoe UI", 14, "bold"))
kilit_baslik.pack(pady=(0, 10))
dort_rakam = (pencere.register(lambda yeni: len(yeni) <= 4 and (yeni == "" or yeni.isdigit())), "%P")
pin_giris = tk.Entry(kilit_orta, width=8, show="●", justify="center", font=("Segoe UI", 22), relief="flat",
                     bg="#F1F5F9", highlightthickness=2, highlightbackground="#CBD5E1", highlightcolor=MAVI,
                     validate="key", validatecommand=dort_rakam)
pin_giris.pack()
pin_uyari = tk.Label(kilit_orta, bg="white", fg="#DC2626")
pin_uyari.pack(pady=6)

def kilit_baslik_yaz():
    kilit_baslik.config(text="🔒  PIN girin" if pin_durum["ozet"] else "PIN henüz belirlenmedi (Administrator belirler)")

def kilitle(*_):
    """Sekmeden her çıkışta ve girişte yeniden kilitlenir."""
    pin_giris.delete(0, "end")
    pin_uyari.config(text="")
    t_ckayit.selection_set([])
    kilit_baslik_yaz()
    kilit_ekrani.place(x=0, y=0, relwidth=1, relheight=1)
    kilit_ekrani.lift()
    if defter.select() == str(s_ckayit):
        pin_indir()
        pin_giris.focus_set()

def pin_onayla(*_):
    pin = pin_giris.get()
    if time.monotonic() < pin_durum["bitis"]:
        return pin_uyari.config(text="Çok fazla hatalı deneme. 30 saniye bekleyin.")
    if len(pin) != 4:
        return pin_uyari.config(text="PIN 4 rakam olmalı.")
    if not pin_durum["ozet"]:
        pin_indir()
        return pin_uyari.config(text="Administrator PIN belirleyince burada açılır.")
    if hashlib.sha256(("doctor-mobile:" + pin).encode()).hexdigest() != pin_durum["ozet"]:
        pin_giris.delete(0, "end")
        pin_durum["sayi"] += 1
        if pin_durum["sayi"] >= 5:
            pin_durum.update(sayi=0, bitis=time.monotonic() + 30)
        return pin_uyari.config(text="PIN yanlış.")
    pin_durum["sayi"] = 0
    kilit_ekrani.place_forget()
    ck_ara.focus_set()

def pin_izle():
    while not pin_gelen.empty():
        pin_durum["ozet"] = pin_gelen.get()
        yaz_dosya(PIN_DOSYA, pin_durum["ozet"])
        kilit_baslik_yaz()
    pencere.after(500, pin_izle)

def ck_secili():
    secili = t_ckayit.selection()
    if not secili:
        messagebox.showinfo("Kayıt", "Önce tablodan bir kayıt seçin.")
        return None
    return secili[0]

def ck_yazdir():
    secili = ck_secili()
    if not secili:
        return
    tablo_adi = "bekleyen" if secili[0] == "b" else "kayit"
    r = db.execute(f"SELECT id,tarih,ad,tel,model,ariza,malzeme,sifre,desen FROM {tablo_adi} WHERE id=?",
                   (secili[1:],)).fetchone()
    if not r:
        return ck_listele()
    k = {a: x or "" for a, x in zip(("no", "tarih", "ad", "tel", "model", "ariza", "malzeme", "sifre", "desen"), r)}
    if r[0] < 0:
        k["no"] = "-"
    k["tarih"] = trt(k["tarih"])
    fis_yazdir(k)

def ck_reddet():
    secili = ck_secili()
    if not secili:
        return
    if secili[0] != "b":
        return messagebox.showinfo("Reddet", "Yalnızca beklemedeki kayıtlar reddedilebilir.")
    iade_reddet_no(int(secili[1:]), t_ckayit.item(secili, "values")[2])

ck_alt = ttk.Frame(s_ckayit)
ck_alt.pack(side="bottom", fill="x", pady=4, before=t_ckayit.master)
ttk.Button(ck_alt, text="🖨  Seçili Kaydı Yazdır", style="Ana.TButton", command=ck_yazdir).pack(side="left")
pin_giris.bind("<Return>", pin_onayla)
pin_giris.bind("<KP_Enter>", pin_onayla)
ttk.Button(kilit_orta, text="Aç", command=pin_onayla, style="Ana.TButton").pack(fill="x")
defter.bind("<<NotebookTabChanged>>", kilitle, add="+")
kilitle()
pin_indir()
pin_izle()

sip_izle()
sip_dongu()

bekleyen_izle()
pencere.after(0, giris_yap)
# ---------- GÜNCEL DOLAR KURU (doviz.com Harem; yedek: Merkez Bankası) ----------
harem_gelen = queue.Queue()
harem_kart = kart(client_sag, "💵  Güncel Dolar Kuru", "#047857")
harem_deger = tk.Label(harem_kart, text="Alınıyor...", bg="white", fg="#047857", font=("Segoe UI", 15, "bold"),
                       justify="left")
harem_deger.pack(anchor="w")
harem_saat = tk.Label(harem_kart, bg="white", fg="#64748B", font=("Segoe UI", 9))
harem_saat.pack(anchor="w")

def kur_indir(adres):
    istem = urllib.request.Request(adres, headers={"User-Agent": "Mozilla/5.0", "Accept-Language": "tr"})
    with urllib.request.urlopen(istem, timeout=15) as c:
        return c.read()

def doviz_kur(sayfa):
    """doviz.com Harem sayfasındaki dolar satırından (alış, satış) döndürür."""
    satir = re.search(r'<tr[^>]*data-name="USD - [^"]*"[^>]*>(.*?)</tr>', sayfa, re.S)
    if not satir:
        raise ValueError("sayfada dolar bulunamadı")
    sayilar = re.findall(r'(?:rate-val|data-socket-attr="(?:bid|ask)")[^>]*>\s*([\d.]+,\d+)\s*<', satir.group(1))
    if len(sayilar) < 2:
        raise ValueError("sayfada dolar fiyatı okunamadı")
    return tuple(float(x.replace(".", "").replace(",", ".")) for x in sayilar[:2])

def tcmb_kur(xml):
    """TCMB today.xml içinden dolar (alış, satış, tarih) döndürür."""
    kok = ET.fromstring(xml)
    for para in kok.findall("Currency"):
        if para.attrib.get("Kod") == "USD":
            return float(para.findtext("ForexBuying")), float(para.findtext("ForexSelling")), kok.attrib.get("Tarih", "")
    raise ValueError("TCMB listesinde dolar yok")

def kur_al():
    """(alış, satış, kaynak açıklaması)"""
    try:
        alis, satis = doviz_kur(kur_indir("https://kur.doviz.com/harem").decode("utf-8", "replace"))
        return alis, satis, f"Kaynak: doviz.com (Harem) · {datetime.now():%H:%M}"
    except Exception as hata:
        neden = str(hata)[:50]
    try:
        alis, satis, tarih = tcmb_kur(kur_indir("https://www.tcmb.gov.tr/kurlar/today.xml"))
        return alis, satis, f"Kaynak: Merkez Bankası {tarih}\ndoviz.com alınamadı: {neden}"
    except Exception:
        raise RuntimeError(neden)

def harem_calis():
    while True:
        try:
            harem_gelen.put(kur_al())
        except Exception as hata:
            harem_gelen.put(str(hata))
        time.sleep(60)

def harem_izle():
    while not harem_gelen.empty():
        g = harem_gelen.get()
        if isinstance(g, tuple):
            harem_deger.config(text="Alış:  {:.4f} TL\nSatış: {:.4f} TL".format(*g[:2]).replace(".", ","))
            harem_saat.config(text=g[2], justify="left")
        else:  # eski kur varsa ekranda kalır
            if harem_deger.cget("text") == "Alınıyor...":
                harem_deger.config(text="Alınamadı")
            harem_saat.config(text=f"Kur alınamadı: {g}")
    pencere.after(1000, harem_izle)

threading.Thread(target=harem_calis, daemon=True).start()
harem_izle()

pencere.mainloop()
