# ============================================================
# SABORASHOP BOT — HLI FINAL UNIFIED BUILD
# SUPER OWNER + SHOP OWNER + ADMIN + PERMISSIONS
# PRODUCTS + CART + ORDERS + INVENTORY + CUSTOMERS
# REPORTS + SUPPORT + POSTAL TRACKING
# ============================================================

import sqlite3
import datetime
import secrets
import re
import io
import html
import os
import json
import urllib.request

from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup, ReplyKeyboardMarkup
from telegram.ext import Application, CommandHandler, CallbackQueryHandler, ContextTypes, MessageHandler, filters


# ============================================================
# SETTINGS
# ============================================================

BOT_TOKEN = os.getenv("BOT_TOKEN", "").strip()
SUPER_OWNER_ID = 387419555
SALES_CHANNEL = "@saborashoop"
SHOP_PHONE = "09035561261"
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DB_NAME = os.getenv("SABORA_DB_PATH", os.path.join(BASE_DIR, "saborashop.db"))
KIKIAM_BRIDGE_DB = os.getenv("SABORA_BRIDGE_DB_PATH", os.path.join(BASE_DIR, "kikiam_sabora_bridge.db"))
INSTAGRAM_URL = "https://www.instagram.com/sabora.shop?igsi=N2Q4amI1OWc5OHRo"


# ============================================================
# DATABASE
# ============================================================

db = sqlite3.connect(DB_NAME, check_same_thread=False, timeout=30)
db.row_factory = sqlite3.Row
cursor = db.cursor()
cursor.execute("PRAGMA busy_timeout=30000")
cursor.execute("PRAGMA journal_mode=WAL")
commit()


def commit():
    db.commit()


def add_column_if_missing(table, column, definition):
    cursor.execute(f"PRAGMA table_info({table})")
    columns = {row[1] for row in cursor.fetchall()}
    if column not in columns:
        cursor.execute(f"ALTER TABLE {table} ADD COLUMN {column} {definition}")
        commit()


# ============================================================
# TABLES
# ============================================================

cursor.execute("""
CREATE TABLE IF NOT EXISTS system (
    id INTEGER PRIMARY KEY,
    created INTEGER DEFAULT 1
)
""")

cursor.execute("""
CREATE TABLE IF NOT EXISTS shop_settings (
    id INTEGER PRIMARY KEY,
    shop_name TEXT,
    shop_username TEXT,
    shop_owner_id INTEGER,
    subscription_type TEXT DEFAULT 'none',
    subscription_expires TEXT,
    subscription_active INTEGER DEFAULT 0,
    ems_active INTEGER DEFAULT 1,
    support_type TEXT DEFAULT 'owner',
    support_id INTEGER
)
""")

cursor.execute("""
CREATE TABLE IF NOT EXISTS admins (
    username TEXT,
    user_id INTEGER UNIQUE
)
""")

cursor.execute("""
CREATE TABLE IF NOT EXISTS admin_invites (
    code TEXT PRIMARY KEY,
    used INTEGER DEFAULT 0
)
""")

cursor.execute("""
CREATE TABLE IF NOT EXISTS admin_permissions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER,
    permission TEXT,
    enabled INTEGER DEFAULT 0,
    UNIQUE(user_id, permission)
)
""")

cursor.execute("""
CREATE TABLE IF NOT EXISTS products (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    code TEXT UNIQUE,
    name TEXT,
    brand TEXT,
    country TEXT,
    description TEXT,
    price INTEGER,
    discount_price INTEGER,
    main_photo TEXT,
    second_photo TEXT,
    created_at TEXT
)
""")

cursor.execute("""
CREATE TABLE IF NOT EXISTS cart (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER,
    product_code TEXT,
    quantity INTEGER DEFAULT 1,
    UNIQUE(user_id, product_code)
)
""")

cursor.execute("""
CREATE TABLE IF NOT EXISTS customers (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    customer_code TEXT UNIQUE,
    telegram_user_id INTEGER UNIQUE,
    telegram_username TEXT,
    full_name TEXT,
    phone TEXT,
    province_city TEXT,
    address_postcode TEXT,
    notes TEXT,
    created_at TEXT
)
""")

cursor.execute("""
CREATE TABLE IF NOT EXISTS orders (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    order_code TEXT UNIQUE,
    customer_code TEXT,
    customer_user_id INTEGER,
    total_amount INTEGER DEFAULT 0,
    status TEXT DEFAULT 'pending',
    full_name TEXT,
    phone TEXT,
    province_city TEXT,
    address_postcode TEXT,
    notes TEXT,
    tracking_code TEXT,
    approved_by INTEGER,
    approved_at TEXT,
    rejected_by INTEGER,
    rejected_at TEXT,
    created_at TEXT,
    sent_at TEXT
)
""")

cursor.execute("""
CREATE TABLE IF NOT EXISTS order_items (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    order_code TEXT,
    product_code TEXT,
    product_name TEXT,
    quantity INTEGER,
    unit_price INTEGER,
    subtotal INTEGER
)
""")

add_column_if_missing("shop_settings", "support_type", "TEXT DEFAULT 'owner'")
add_column_if_missing("shop_settings", "support_id", "INTEGER")
add_column_if_missing("shop_settings", "bank_card", "TEXT")
add_column_if_missing("shop_settings", "bank_iban", "TEXT")
add_column_if_missing("shop_settings", "bank_name", "TEXT")
add_column_if_missing("shop_settings", "bank_owner_name", "TEXT")
add_column_if_missing("shop_settings", "online_payment_url", "TEXT")
add_column_if_missing("shop_settings", "online_payment_enabled", "INTEGER DEFAULT 0")
add_column_if_missing("products", "stock", "INTEGER DEFAULT 0")
add_column_if_missing("products", "second_photo", "TEXT")
add_column_if_missing("orders", "payment_receipt_file_id", "TEXT")
add_column_if_missing("orders", "payment_submitted_at", "TEXT")
add_column_if_missing("orders", "payment_approved_by", "INTEGER")
add_column_if_missing("orders", "payment_approved_at", "TEXT")
add_column_if_missing("orders", "jalali_sent_at", "TEXT")

cursor.execute("INSERT OR IGNORE INTO shop_settings (id) VALUES (1)")
commit()


# ============================================================
# PERMISSIONS
# ============================================================

ADMIN_PERMISSIONS = {
    "products": "🛍️ مدیریت محصولات",
    "inventory": "📦 مدیریت موجودی",
    "orders": "🧾 مدیریت سفارش‌ها",
    "customers": "👥 مدیریت مشتریان",
    "all": "👑 دسترسی کامل",
}


# ============================================================
# ACCESS HELPERS
# ============================================================

def is_super_owner(user_id):
    return user_id == SUPER_OWNER_ID


def get_shop_owner_id():
    cursor.execute("SELECT shop_owner_id FROM shop_settings WHERE id=1")
    row = cursor.fetchone()
    return row[0] if row else None


def is_owner(user_id):
    owner_id = get_shop_owner_id()
    return owner_id is not None and owner_id == user_id


def is_admin(user_id):
    cursor.execute("SELECT 1 FROM admins WHERE user_id=?", (user_id,))
    return cursor.fetchone() is not None


def has_admin_permission(user_id, permission):
    if not is_admin(user_id):
        return False
    cursor.execute("SELECT enabled FROM admin_permissions WHERE user_id=? AND permission='all'", (user_id,))
    row = cursor.fetchone()
    if row and row[0]:
        return True
    cursor.execute("SELECT enabled FROM admin_permissions WHERE user_id=? AND permission=?", (user_id, permission))
    row = cursor.fetchone()
    return bool(row and row[0])


def can_manage_products(user_id):
    return is_owner(user_id) or has_admin_permission(user_id, "products")


def can_manage_orders(user_id):
    return is_owner(user_id) or has_admin_permission(user_id, "orders")


def can_manage_inventory(user_id):
    return is_owner(user_id) or has_admin_permission(user_id, "inventory")


def can_manage_customers(user_id):
    return is_owner(user_id) or has_admin_permission(user_id, "customers")


def is_shop_subscription_active():
    cursor.execute("SELECT subscription_type, subscription_expires, subscription_active FROM shop_settings WHERE id=1")
    row = cursor.fetchone()
    if not row or not row[2]:
        return False
    if row[0] == "unlimited":
        return True
    if row[0] == "limited" and row[1]:
        try:
            return datetime.datetime.strptime(row[1], "%Y-%m-%d").date() >= datetime.date.today()
        except ValueError:
            return False
    return False


def get_support_id():
    cursor.execute("SELECT support_type, support_id, shop_owner_id FROM shop_settings WHERE id=1")
    row = cursor.fetchone()
    if not row:
        return None
    if row[0] == "owner" and row[2]:
        return row[2]
    return row[1] or row[2]


def get_order_admin_ids():
    cursor.execute("""
        SELECT DISTINCT a.user_id
        FROM admins a
        JOIN admin_permissions p ON p.user_id=a.user_id
        WHERE p.permission='orders' AND p.enabled=1
        ORDER BY a.user_id ASC
    """)
    return [row[0] for row in cursor.fetchall()]


def get_inventory_admin_ids():
    cursor.execute("""
        SELECT DISTINCT a.user_id
        FROM admins a
        JOIN admin_permissions p ON p.user_id=a.user_id
        WHERE p.permission='inventory' AND p.enabled=1
        ORDER BY a.user_id ASC
    """)
    return [row[0] for row in cursor.fetchall()]


def get_customer_admin_ids():
    cursor.execute("""
        SELECT DISTINCT a.user_id
        FROM admins a
        JOIN admin_permissions p ON p.user_id=a.user_id
        WHERE p.permission='customers' AND p.enabled=1
        ORDER BY a.user_id ASC
    """)
    return [row[0] for row in cursor.fetchall()]


def get_first_inventory_admin_id():
    ids = get_inventory_admin_ids()
    return ids[0] if ids else None


# ============================================================
# ID GENERATORS
# ============================================================

def generate_product_code():
    cursor.execute("SELECT code FROM products WHERE code LIKE 'S_%' ORDER BY id DESC LIMIT 1")
    row = cursor.fetchone()
    if not row:
        return "S_1001"
    try:
        return f"S_{int(row[0].split('_')[1]) + 1}"
    except (ValueError, IndexError):
        return "S_1001"


def generate_customer_code():
    cursor.execute("SELECT customer_code FROM customers ORDER BY id DESC LIMIT 1")
    row = cursor.fetchone()
    if not row:
        return "K1001"
    try:
        return f"K{int(row[0][1:]) + 1}"
    except (ValueError, IndexError):
        return "K1001"


def generate_order_code():
    cursor.execute("SELECT order_code FROM orders ORDER BY id DESC LIMIT 1")
    row = cursor.fetchone()
    if not row:
        return "F1001"
    try:
        return f"F{int(row[0][1:]) + 1}"
    except (ValueError, IndexError):
        return "F1001"


# ============================================================
# GENERAL HELPERS
# ============================================================

async def query_or_message(update, text, **kwargs):
    """Reply safely whether called from a Message or CallbackQuery update."""
    if getattr(update, "callback_query", None):
        await update.callback_query.message.reply_text(text, **kwargs)
    elif getattr(update, "message", None):
        await update.message.reply_text(text, **kwargs)


async def safe_answer(query, text=None, show_alert=False):
    try:
        await query.answer(text=text, show_alert=show_alert)
    except Exception:
        pass


async def get_bot_username(context):
    bot = await context.bot.get_me()
    return bot.username


def format_status(status):
    return {
        "pending": "در انتظار پرداخت",
        "payment_submitted": "رسید پرداخت در انتظار تایید",
        "approved": "تایید شده",
        "rejected": "رد شده",
        "shipped": "ارسال شده",
    }.get(status, status)


def get_final_price(price, discount_price):
    return discount_price if discount_price else price



# ============================================================
# PAYMENT / BANK / REPORT HELPERS
# ============================================================

def get_payment_settings():
    cursor.execute("""
        SELECT bank_card,bank_iban,bank_name,bank_owner_name,
               online_payment_url,online_payment_enabled
        FROM shop_settings WHERE id=1
    """)
    row=cursor.fetchone()
    return row if row else (None,None,None,None,None,0)


def online_payment_is_enabled():
    card, iban, bank, owner, url, enabled = get_payment_settings()
    return bool(url and str(url).strip() and enabled)


def bank_info_is_complete():
    card, iban, bank, owner, url, enabled = get_payment_settings()
    return all([card, iban, bank, owner])


def build_payment_info(order_code):
    cursor.execute("SELECT customer_code,total_amount FROM orders WHERE order_code=?",(order_code,))
    order=cursor.fetchone()
    if not order:
        return "❌ سفارش پیدا نشد."
    card, iban, bank, owner, url, enabled=get_payment_settings()
    if not bank_info_is_complete():
        return ("💳 <b>اطلاعات پرداخت</b>\n\n"
                "⚠️ اطلاعات حساب بانکی فروشگاه هنوز توسط Shop Owner ثبت نشده است.")
    cursor.execute("SELECT product_code FROM order_items WHERE order_code=? ORDER BY id",(order_code,))
    codes=cursor.fetchall()
    items=" ".join(str(r[0]) for r in codes)
    text=(
        f"💳 <b>اطلاعات پرداخت سفارش</b>\n\n"
        f"🧾 شناسه سفارش: <b>{order_code}</b>\n"
        f"👤 شناسه مشتری: <b>{order['customer_code']}</b>\n"
        f"📦 اقلام: <b>{html.escape(items)}</b>\n\n"
        f"💰 مبلغ قابل پرداخت: <b>{order['total_amount']:,} ریال</b>\n\n"
        f"💳 شماره کارت: <b>{html.escape(card)}</b>\n"
        f"🏦 شماره شبا: <b>{html.escape(iban)}</b>\n"
        f"🏛 نزد بانک: <b>{html.escape(bank)}</b>\n"
        f"👤 نام صاحب حساب: <b>{html.escape(owner)}</b>\n\n"
        "لطفاً پس از پرداخت، با دکمه زیر تصویر رسید پرداخت را ارسال کنید."
    )
    return text


def payment_keyboard(order_code):
    rows=[]
    # Online button is invisible until a valid URL is saved and enabled.
    if online_payment_is_enabled():
        _,_,_,_,url,_=get_payment_settings()
        rows.append([InlineKeyboardButton("💳 پرداخت الکترونیک",url=url)])
    rows.append([InlineKeyboardButton("📤 ارسال تصویر رسید پرداخت",callback_data=f"receipt_start_{order_code}")])
    support_id=get_support_id()
    if support_id:
        rows.append([InlineKeyboardButton("💬 تماس با پشتیبانی",url=f"tg://user?id={support_id}")])
    return rows


def customer_order_confirmation(order_code):
    cursor.execute("SELECT full_name FROM orders WHERE order_code=?",(order_code,))
    row=cursor.fetchone()
    name=row[0] if row else "مشتری"
    keyboard=[
        [InlineKeyboardButton("💳 دریافت اطلاعات پرداخت",callback_data=f"payment_info_{order_code}")],
    ]
    support_id=get_support_id()
    if support_id:
        keyboard.append([InlineKeyboardButton("💬 تماس با پشتیبانی",url=f"tg://user?id={support_id}")])
    return (
        f"🌷 <b>{html.escape(name)} عزیز</b>\n\n"
        f"با تشکر، سفارش شما با شناسه <b>{order_code}</b> برای پشتیبانی فروش ارسال شد.\n"
        "سفارش پس از تایید پرداخت وارد مرحله ارسال خواهد شد.\n\n"
        "برای دریافت اطلاعات پرداخت، دکمه زیر را بزنید."
    ), keyboard


async def payment_info(update, context):
    query=update.callback_query
    await safe_answer(query)
    order_code=query.data.replace("payment_info_","",1)
    cursor.execute("SELECT customer_user_id,status FROM orders WHERE order_code=?",(order_code,))
    row=cursor.fetchone()
    if not row or row[0] != query.from_user.id:
        await query.message.reply_text("⛔ این سفارش متعلق به حساب شما نیست."); return
    if row[1] not in ("pending","payment_submitted"):
        await query.message.reply_text("ℹ️ وضعیت پرداخت این سفارش دیگر قابل تغییر نیست."); return
    await query.message.reply_text(
        build_payment_info(order_code),
        parse_mode="HTML",
        reply_markup=InlineKeyboardMarkup(payment_keyboard(order_code))
    )


async def receipt_start(update, context):
    query=update.callback_query
    await safe_answer(query)
    order_code=query.data.replace("receipt_start_","",1)
    cursor.execute("SELECT customer_user_id,status FROM orders WHERE order_code=?",(order_code,))
    row=cursor.fetchone()
    if not row or row[0] != query.from_user.id:
        await query.message.reply_text("⛔ این سفارش متعلق به حساب شما نیست."); return
    if row[1] not in ("pending","payment_submitted"):
        await query.message.reply_text("ℹ️ امکان ارسال رسید برای این سفارش وجود ندارد."); return
    context.user_data["receipt_order_code"]=order_code
    await query.message.reply_text("📸 لطفاً تصویر رسید پرداخت را ارسال کنید.")


def jalali_today():
    # Uses jdatetime when installed; otherwise a small Gregorian→Jalali converter.
    try:
        import jdatetime
        return jdatetime.date.today().strftime("%Y/%m/%d")
    except Exception:
        g=datetime.date.today()
        gy,gm,gd=g.year,g.month,g.day
        g_d_m=[0,31,59,90,120,151,181,212,243,273,304,334]
        if gy>1600:
            jy=979
            gy-=1600; gy2=621
        else:
            jy=0; gy-=621; gy2=0
        gy1=gy+1 if gm>2 else gy
        days=365*gy + (gy1+3)//4 - (gy1+99)//100 + (gy1+399)//400 - 80 + gd + g_d_m[gm-1]
        jy += 33*(days//12053)
        days%=12053
        jy += 4*(days//1461)
        days%=1461
        if days>365:
            jy += (days-1)//365
            days=(days-1)%365
        jm=days//31+1 if days<186 else (days-186)//30+7
        jd=days%31+1 if days<186 else (days-186)%30+1
        return f"{jy:04d}/{jm:02d}/{jd:02d}"


def stock_is_available(product_code, quantity):
    cursor.execute("SELECT stock FROM products WHERE code=?",(product_code,))
    row=cursor.fetchone()
    return bool(row and int(row[0] or 0) >= int(quantity))


async def handle_receipt_photo(update, context):
    order_code=context.user_data.get("receipt_order_code")
    if not order_code or not update.message.photo:
        return False
    cursor.execute("SELECT customer_user_id,status FROM orders WHERE order_code=?",(order_code,))
    order=cursor.fetchone()
    if not order or order[0] != update.effective_user.id:
        context.user_data.pop("receipt_order_code",None); return False
    if order[1] not in ("pending","payment_submitted"):
        context.user_data.pop("receipt_order_code",None)
        await update.message.reply_text("ℹ️ این سفارش در وضعیت قابل ارسال رسید نیست.")
        return True
    file_id=update.message.photo[-1].file_id
    now=datetime.datetime.now().isoformat()
    cursor.execute("""
        UPDATE orders
        SET payment_receipt_file_id=?,payment_submitted_at=?,status='payment_submitted'
        WHERE order_code=?
    """,(file_id,now,order_code))
    commit()
    context.user_data.pop("receipt_order_code",None)
    name=update.effective_user.full_name or "مشتری"
    keyboard=[]
    support_id=get_support_id()
    if support_id:
        keyboard.append([InlineKeyboardButton("💬 تماس با پشتیبانی",url=f"tg://user?id={support_id}")])
    keyboard.append([InlineKeyboardButton("📸 اینستاگرام صبورا",url=INSTAGRAM_URL)])
    await update.message.reply_text(
        f"🌷 <b>{html.escape(name)} عزیز</b>\n\n"
        "رسید پرداخت برای پشتیبان فروش ارسال شد. پس از تایید پرداخت، مرسوله ارسال می‌شود.\n"
        "رهگیری ارسال فقط از طریق اینستاگرام سابورا انجام می‌شود.\n\n"
        "⏱ پروسه ارسال بین ۳ تا ۷ روز کاری است.\n\n"
        f"لطفاً برای پیگیری، شناسه سفارش <b>{order_code}</b> را در دایرکت اینستاگرام ارسال کنید.\n\n"
        "از حضور شما در فروشگاه صبورا خرسندیم 🌷",
        parse_mode="HTML",
        reply_markup=InlineKeyboardMarkup(keyboard)
    )
    await notify_payment_receipt(context,order_code,file_id)
    return True


async def notify_payment_receipt(context, order_code, file_id):
    cursor.execute("SELECT customer_code,customer_user_id,total_amount FROM orders WHERE order_code=?",(order_code,))
    order=cursor.fetchone()
    cursor.execute("SELECT product_code FROM order_items WHERE order_code=? ORDER BY id",(order_code,))
    codes=" ".join(r[0] for r in cursor.fetchall())
    text=(
        f"💳 <b>پرداخت جدید</b>\n\n"
        f"👤 مشتری: <b>{order[0]}</b>\n"
        f"🧾 سفارش: <b>{order_code}</b>\n"
        f"📦 اقلام: <b>{html.escape(codes)}</b>\n"
        f"💰 مبلغ: <b>{order[2]:,} ریال</b>"
    )
    keyboard=[[InlineKeyboardButton("✅ تایید پرداخت",callback_data=f"payment_approve_{order_code}")]]
    recipients=[]
    owner=get_shop_owner_id()
    if owner: recipients.append(owner)
    recipients += get_order_admin_ids()
    for uid in set(recipients):
        try:
            await context.bot.send_photo(
                chat_id=uid,photo=file_id,caption=text,parse_mode="HTML",
                reply_markup=InlineKeyboardMarkup(keyboard)
            )
        except Exception as exc:
            print("PAYMENT RECEIPT NOTIFY ERROR:",exc)


async def payment_approve(update, context):
    query=update.callback_query
    await safe_answer(query)
    actor=query.from_user.id
    if not can_manage_orders(actor):
        await query.message.reply_text("⛔ شما اجازه تایید پرداخت را ندارید."); return
    order_code=query.data.replace("payment_approve_","",1)
    cursor.execute("SELECT status,customer_user_id FROM orders WHERE order_code=?",(order_code,))
    order=cursor.fetchone()
    if not order or order[0] != "payment_submitted":
        await query.message.reply_text("⚠️ این رسید قبلاً تعیین تکلیف شده یا سفارش در وضعیت مناسب نیست."); return
    cursor.execute("SELECT product_code,quantity FROM order_items WHERE order_code=?",(order_code,))
    items=cursor.fetchall()
    for code,qty in items:
        if not stock_is_available(code,qty):
            await query.message.reply_text(f"❌ موجودی محصول {code} برای تایید پرداخت کافی نیست.")
            return
    for code,qty in items:
        cursor.execute("UPDATE products SET stock=COALESCE(stock,0)-? WHERE code=?",(qty,code))
    now=datetime.datetime.now().isoformat()
    cursor.execute("""
        UPDATE orders SET status='approved',payment_approved_by=?,payment_approved_at=?,approved_by=?,approved_at=?
        WHERE order_code=?
    """,(actor,now,actor,now,order_code))
    commit()
    await query.message.reply_text(f"✅ پرداخت سفارش {order_code} تایید شد.")
    try:
        await context.bot.send_message(
            chat_id=order[1],
            text=f"✅ پرداخت سفارش <b>{order_code}</b> تایید شد.\nسفارش برای آماده‌سازی و ارسال به بخش موجودی ارسال شد.",
            parse_mode="HTML"
        )
    except Exception as exc: print(exc)
    await notify_inventory_after_approval(context,order_code)


async def save_bank_account(update, context):
    step=context.user_data.get("bank_step")
    text=(update.message.text or "").strip()
    if not step or not is_owner(update.effective_user.id):
        return False
    if step=="card":
        if not re.fullmatch(r"\d{16}",text.replace("-","")):
            await update.message.reply_text("❌ شماره کارت باید ۱۶ رقم باشد."); return True
        context.user_data["bank_card"]=text.replace("-","")
        context.user_data["bank_step"]="iban"
        await update.message.reply_text("🏦 شماره شبا را وارد کنید (مثال: IR...):"); return True
    if step=="iban":
        iban=text.replace(" ","").upper()
        if not re.fullmatch(r"IR\d{24}",iban):
            await update.message.reply_text("❌ شماره شبا باید با IR و ۲۴ رقم بعد از آن باشد."); return True
        context.user_data["bank_iban"]=iban
        context.user_data["bank_step"]="bank"
        await update.message.reply_text("🏛 نام بانک را وارد کنید:"); return True
    if step=="bank":
        context.user_data["bank_name"]=text
        context.user_data["bank_step"]="owner"
        await update.message.reply_text("👤 نام و نام خانوادگی صاحب حساب را وارد کنید:"); return True
    if step=="owner":
        cursor.execute("""
            UPDATE shop_settings SET bank_card=?,bank_iban=?,bank_name=?,bank_owner_name=?
            WHERE id=1
        """,(context.user_data["bank_card"],context.user_data["bank_iban"],context.user_data["bank_name"],text))
        commit()
        for k in ["bank_step","bank_card","bank_iban","bank_name"]:
            context.user_data.pop(k,None)
        await update.message.reply_text("✅ اطلاعات حساب بانکی Shop Owner ثبت شد.")
        return True
    return False


async def bank_account_panel(update, context):
    query=update.callback_query
    await safe_answer(query)
    if not is_owner(query.from_user.id): return
    card,iban,bank,owner,url,enabled=get_payment_settings()
    masked=(card[:4]+" **** **** "+card[-4:]) if card and len(card)>=8 else "ثبت نشده"
    text=(
        "💳 <b>مدیریت حساب بانکی</b>\n\n"
        f"شماره کارت: {html.escape(masked)}\n"
        f"شماره شبا: {html.escape(iban or 'ثبت نشده')}\n"
        f"بانک: {html.escape(bank or 'ثبت نشده')}\n"
        f"صاحب حساب: {html.escape(owner or 'ثبت نشده')}\n\n"
        f"پرداخت آنلاین: {'🟢 فعال' if online_payment_is_enabled() else '🔴 غیرفعال'}"
    )
    keyboard=[
        [InlineKeyboardButton("🏦 ثبت/ویرایش حساب بانکی",callback_data="bank_edit")],
        [InlineKeyboardButton("💳 تنظیم پرداخت آنلاین",callback_data="online_payment_settings")]
    ]
    await query.message.reply_text(text,parse_mode="HTML",reply_markup=InlineKeyboardMarkup(keyboard))


async def bank_edit(update, context):
    query=update.callback_query
    await safe_answer(query)
    if not is_owner(query.from_user.id): return
    context.user_data["bank_step"]="card"
    await query.message.reply_text("💳 شماره کارت بانکی را وارد کنید (۱۶ رقم):")


async def online_payment_settings(update, context):
    query=update.callback_query
    await safe_answer(query)
    if not is_owner(query.from_user.id): return
    _,_,_,_,url,enabled=get_payment_settings()
    status="🟢 فعال" if online_payment_is_enabled() else "🔴 غیرفعال"
    await query.message.reply_text(
        f"💳 <b>تنظیمات پرداخت آنلاین</b>\n\nوضعیت: {status}\n"
        f"لینک فعلی: {html.escape(url or 'ثبت نشده')}\n\n"
        "برای فعال‌سازی، لینک پرداخت را وارد کنید. تا قبل از ثبت لینک معتبر، دکمه پرداخت الکترونیک برای مشتری نمایش داده نمی‌شود.",
        parse_mode="HTML",
        reply_markup=InlineKeyboardMarkup([
            [InlineKeyboardButton("🔗 ثبت/ویرایش لینک درگاه",callback_data="online_payment_edit")],
            [InlineKeyboardButton("🔴 غیرفعال کردن",callback_data="online_payment_disable")]
        ])
    )


async def online_payment_edit(update, context):
    query=update.callback_query
    await safe_answer(query)
    if not is_owner(query.from_user.id): return
    context.user_data["online_payment_step"]="url"
    await query.message.reply_text("🔗 لینک پرداخت درگاه را کامل وارد کنید (https://...):")


async def online_payment_disable(update, context):
    query=update.callback_query
    await safe_answer(query)
    if not is_owner(query.from_user.id): return
    cursor.execute("UPDATE shop_settings SET online_payment_enabled=0 WHERE id=1")
    commit()
    await query.message.reply_text("🔴 پرداخت آنلاین غیرفعال شد. دکمه آن دیگر در مراحل خرید نمایش داده نمی‌شود.")


async def handle_payment_settings_text(update, context):
    step=context.user_data.get("online_payment_step")
    text=(update.message.text or "").strip()
    if not step or not is_owner(update.effective_user.id):
        return False
    if step=="url":
        if not re.match(r"^https?://",text,re.I):
            await update.message.reply_text("❌ لینک باید با http:// یا https:// شروع شود."); return True
        cursor.execute("UPDATE shop_settings SET online_payment_url=?,online_payment_enabled=1 WHERE id=1",(text,))
        commit()
        context.user_data.pop("online_payment_step",None)
        await update.message.reply_text("✅ لینک درگاه ثبت و پرداخت آنلاین فعال شد.")
        return True
    return False


# ============================================================
# END PAYMENT / BANK HELPERS
# ============================================================

# ============================================================
# REPLY KEYBOARD — ROLE MENUS
# ============================================================

def get_role_reply_keyboard(user_id):
    """منوی اصلی هر نقش؛ تمام عملیات سطح اول از Reply Keyboard قابل دسترسی است."""
    if is_super_owner(user_id):
        return ReplyKeyboardMarkup([
            ["🏪 تعیین فروشگاه", "👤 مدیریت Shop Owner"],
            ["💳 مدیریت اشتراک", "🔄 ریست فروشگاه"],
            ["⚙️ تنظیمات سیستم"],
        ], resize_keyboard=True, is_persistent=True)
    if is_owner(user_id):
        return ReplyKeyboardMarkup([
            ["👨‍💼 مدیریت Adminها", "🛍️ مدیریت محصولات"],
            ["💬 تعیین پشتیبان فروش", "💳 مدیریت حساب بانکی"],
            ["🧾 مدیریت سفارش‌ها", "📦 مدیریت موجودی"],
            ["👥 مدیریت مشتریان"],
        ], resize_keyboard=True, is_persistent=True)
    if is_admin(user_id):
        rows=[]
        if has_admin_permission(user_id,"products"):
            rows.append("🛍️ مدیریت محصولات")
        if has_admin_permission(user_id,"orders"):
            rows.append("🧾 مدیریت سفارش‌ها")
        if has_admin_permission(user_id,"inventory"):
            rows.append("📦 مدیریت موجودی")
        if has_admin_permission(user_id,"customers"):
            rows.append("👥 مدیریت مشتریان")
        keyboard=[rows[i:i+2] for i in range(0,len(rows),2)]
        return ReplyKeyboardMarkup(keyboard or [["⚠️ بدون Permission فعال"]], resize_keyboard=True, is_persistent=True)
    return None


async def send_role_reply_keyboard(message, user_id):
    keyboard = get_role_reply_keyboard(user_id)
    if keyboard:
        await message.reply_text("👇 تمام عملیات مجاز شما از همین کیبورد در دسترس است.", reply_markup=keyboard)


class _ReplyMessageProxy:
    """Proxy for management handlers: converts their Inline keyboards to Reply keyboards."""
    def __init__(self, message, context, management=True):
        self._message = message
        self._context = context
        self._management = management
        self.from_user = getattr(message, "from_user", None)
        self.chat = getattr(message, "chat", None)

    def __getattr__(self, name):
        return getattr(self._message, name)

    def _reply_markup_to_reply(self, reply_markup):
        if not self._management or not isinstance(reply_markup, InlineKeyboardMarkup):
            return reply_markup

        mapping = self._context.user_data.setdefault("_reply_action_map", {})
        rows = []
        for row in (reply_markup.inline_keyboard or []):
            out = []
            for button in row:
                data = getattr(button, "callback_data", None)
                text = getattr(button, "text", None)
                if data and text:
                    mapping[str(text)] = str(data)
                    out.append(str(text))
            if out:
                rows.append(out)

        if rows:
            rows.append(["🔙 بازگشت به منوی مدیریت"])
            return ReplyKeyboardMarkup(rows, resize_keyboard=True, is_persistent=True)

        root = get_role_reply_keyboard(self.from_user.id) if self.from_user else None
        return root if root else reply_markup

    async def reply_text(self, text=None, *args, reply_markup=None, **kwargs):
        reply_markup = self._reply_markup_to_reply(reply_markup)
        return await self._message.reply_text(text, *args, reply_markup=reply_markup, **kwargs)

    async def reply_photo(self, photo, *args, reply_markup=None, **kwargs):
        reply_markup = self._reply_markup_to_reply(reply_markup)
        return await self._message.reply_photo(photo, *args, reply_markup=reply_markup, **kwargs)

    async def reply_document(self, document, *args, reply_markup=None, **kwargs):
        reply_markup = self._reply_markup_to_reply(reply_markup)
        return await self._message.reply_document(document, *args, reply_markup=reply_markup, **kwargs)


class _ReplyCallbackAdapter:
    """تبدیل دکمه Reply به همان قرارداد CallbackQuery موجود، بدون بازنویسی handlers."""
    def __init__(self, message, context, data):
        self.message = _ReplyMessageProxy(message, context, management=True)
        self.data = data
        self.from_user = message.from_user

    async def answer(self, *args, **kwargs):
        return None


async def _run_reply_action(update, context, data):
    if data == "__reply_root__":
        context.user_data.pop("_reply_action_map", None)
        user_id = update.effective_user.id
        if is_super_owner(user_id):
            await owner_panel(update, context)
        elif is_owner(user_id):
            await shop_owner_command(update, context)
        elif is_admin(user_id):
            await admin_panel(update, context)
        return True

    q = _ReplyCallbackAdapter(update.message, context, data)
    class _UpdateAdapter:
        def __init__(self, original, query):
            self.callback_query = query
            self.message = query.message
            self.effective_user = original.effective_user
    adapted = _UpdateAdapter(update, q)

    handlers = {
        "🏪 تعیین فروشگاه": owner_set_shop,
        "👤 مدیریت Shop Owner": owner_manage_shop_owner,
        "💳 مدیریت اشتراک": owner_subscription,
        "🔄 ریست فروشگاه": owner_reset_shop,
        "⚙️ تنظیمات سیستم": owner_system_settings,
        "👨‍💼 مدیریت Adminها": shop_owner_manage_admins,
        "🛍️ مدیریت محصولات": shop_owner_products,
        "💬 تعیین پشتیبان فروش": shop_owner_support,
        "💳 مدیریت حساب بانکی": bank_account_panel,
        "🧾 مدیریت سفارش‌ها": shop_owner_orders,
        "📦 مدیریت موجودی": shop_owner_inventory,
        "👥 مدیریت مشتریان": shop_owner_customers,
        "🛍️ مدیریت محصولات|admin": admin_products,
        "🧾 مدیریت سفارش‌ها|admin": admin_orders,
        "📦 مدیریت موجودی|admin": admin_inventory,
        "👥 مدیریت مشتریان|admin": admin_customers,
    }
    user_id=update.effective_user.id
    if data in ("🛍️ مدیریت محصولات","🧾 مدیریت سفارش‌ها","📦 مدیریت موجودی","👥 مدیریت مشتریان") and is_admin(user_id):
        fn=handlers.get(data+"|admin")
    else:
        fn=handlers.get(data)
    if fn:
        await fn(adapted, context)
        return True

    # Any callback already supported by callback_handler can be reused here.
    class _CallbackUpdate:
        def __init__(self, original, query):
            self.callback_query = query
            self.message = query.message
            self.effective_user = original.effective_user
    await callback_handler(_CallbackUpdate(update, q), context)
    return True


def get_root_reply_actions(user_id):
    if is_super_owner(user_id):
        return {
            "🏪 تعیین فروشگاه":"owner_set_shop",
            "👤 مدیریت Shop Owner":"owner_manage_shop_owner",
            "💳 مدیریت اشتراک":"owner_subscription",
            "🔄 ریست فروشگاه":"owner_reset_shop",
            "⚙️ تنظیمات سیستم":"owner_system_settings",
        }
    if is_owner(user_id):
        return {
            "👨‍💼 مدیریت Adminها":"shop_owner_manage_admins",
            "🛍️ مدیریت محصولات":"shop_owner_products",
            "💬 تعیین پشتیبان فروش":"shop_owner_support",
            "💳 مدیریت حساب بانکی":"bank_account_panel",
            "🧾 مدیریت سفارش‌ها":"shop_owner_orders",
            "📦 مدیریت موجودی":"shop_owner_inventory",
            "👥 مدیریت مشتریان":"shop_owner_customers",
        }
    if is_admin(user_id):
        actions={}
        if has_admin_permission(user_id,"products"): actions["🛍️ مدیریت محصولات"]="admin_products"
        if has_admin_permission(user_id,"orders"): actions["🧾 مدیریت سفارش‌ها"]="admin_orders"
        if has_admin_permission(user_id,"inventory"): actions["📦 مدیریت موجودی"]="admin_inventory"
        if has_admin_permission(user_id,"customers"): actions["👥 مدیریت مشتریان"]="admin_customers"
        return actions
    return {}


async def reply_keyboard_router(update, context):
    text = (update.message.text or "").strip()
    user_id = update.effective_user.id

    action_map = context.user_data.get("_reply_action_map", {})
    if text in action_map:
        data = action_map[text]
        await _run_reply_action(update, context, data)
        return True

    root_actions = get_root_reply_actions(user_id)
    if text in root_actions:
        await _run_reply_action(update, context, root_actions[text])
        return True

    if text == "🔙 بازگشت به منوی مدیریت":
        await _run_reply_action(update, context, "__reply_root__")
        return True

    if text == "⚠️ بدون Permission فعال":
        await update.message.reply_text("⛔ هیچ Permission فعالی برای شما وجود ندارد.")
        return True

    # ورود قدیمی به پنل‌ها نیز حفظ می‌شود.
    if text == "👑 پنل Super Owner":
        if is_super_owner(user_id): await owner_panel(update, context)
        else: await update.message.reply_text("⛔ شما اجازه ورود به پنل Super Owner را ندارید.")
        return True
    if text == "🏪 پنل Shop Owner":
        if is_owner(user_id): await shop_owner_command(update, context)
        else: await update.message.reply_text("⛔ شما Shop Owner این فروشگاه نیستید.")
        return True
    if text == "👨‍💼 پنل Admin":
        if is_admin(user_id): await admin_panel(update, context)
        else: await update.message.reply_text("⛔ شما Admin نیستید.")
        return True

    # متن عادی کاربر callback نیست؛ برای مثال «Nike» یا «سامسونگ»
    # باید به router مرحله‌ای ثبت محصول برسد، نه callback_handler.
    return False


# ============================================================
# START / DEEP LINKS
# ============================================================

def kikiam_get(product_id):
    if not os.path.exists(KIKIAM_BRIDGE_DB):
        return None
    conn = sqlite3.connect(KIKIAM_BRIDGE_DB)
    conn.row_factory = sqlite3.Row
    try:
        row = conn.execute(
            "SELECT id,payload,status FROM exported_products WHERE id=?",
            (product_id,)
        ).fetchone()
    except sqlite3.Error:
        conn.close()
        return None
    conn.close()
    if not row:
        return None
    try:
        data = json.loads(row["payload"])
    except Exception:
        return None
    data["_bridge_id"] = row["id"]
    data["_status"] = row["status"]
    return data


def kikiam_mark_imported(product_id):
    if not os.path.exists(KIKIAM_BRIDGE_DB):
        return
    conn = sqlite3.connect(KIKIAM_BRIDGE_DB)
    try:
        conn.execute(
            "UPDATE exported_products SET status='imported', imported_at=CURRENT_TIMESTAMP WHERE id=?",
            (product_id,)
        )
        conn.commit()
    finally:
        conn.close()


async def kikiam_import_from_start(update, context, product_id):
    """وارد کردن مستقیم محصولی که Kikiam در bridge صف کرده است."""
    user_id = update.effective_user.id
    if not can_manage_products(user_id):
        await update.message.reply_text("⛔ شما اجازه مدیریت محصولات را ندارید.")
        return
    if not is_shop_subscription_active():
        await update.message.reply_text("⛔ اشتراک فروشگاه فعال نیست.")
        return

    data = kikiam_get(product_id)
    if not data:
        await update.message.reply_text("❌ محصول Kikiam پیدا نشد یا قبلاً منتقل شده است.")
        return

    name = data.get("name") or ""
    brand = data.get("brand") or ""
    country = data.get("country") or ""
    description = data.get("info") or data.get("description") or ""
    raw_price = str(data.get("price") or "").replace(",", "").replace("٬", "").strip()
    m = re.search(r"\d+", raw_price)
    price = int(m.group()) if m else 0

    discount_raw = str(data.get("discount") or "").replace(",", "").replace("٬", "").strip()
    dm = re.search(r"\d+", discount_raw)
    discount_price = int(dm.group()) if dm else None

    image_url = data.get("image") or ((data.get("images") or [None])[0])

    if not name or not price:
        await update.message.reply_text("❌ نام یا قیمت محصول از Kikiam قابل استفاده نیست.")
        return

    photo_file_id = None
    if image_url:
        try:
            req = urllib.request.Request(
                image_url,
                headers={"User-Agent": "Mozilla/5.0"}
            )
            with urllib.request.urlopen(req, timeout=30) as resp:
                content = resp.read()
            msg = await context.bot.send_photo(
                chat_id=user_id,
                photo=io.BytesIO(content),
                caption="🖼 تصویر محصول از Kikiam دریافت شد."
            )
            photo_file_id = msg.photo[-1].file_id
        except Exception:
            photo_file_id = None

    if not photo_file_id:
        await update.message.reply_text(
            "⚠️ اطلاعات محصول آماده است اما تصویر از لینک سایت دریافت نشد. "
            "محصول ثبت نشد تا تصویر ناقص وارد فروشگاه نشود."
        )
        return

    code = generate_product_code()
    cursor.execute(
        """INSERT INTO products
        (code,name,brand,country,description,price,discount_price,main_photo,created_at,stock)
        VALUES(?,?,?,?,?,?,?,?,?,?)""",
        (
            code, name, brand, country, description, price,
            discount_price, photo_file_id,
            datetime.datetime.now().isoformat(), 0
        )
    )
    commit()

    sent = await send_product_to_channel(context, code)
    kikiam_mark_imported(product_id)

    await update.message.reply_text(
        f"✅ محصول از Kikiam به Saborashop منتقل و ثبت شد.\n\n"
        f"🆔 {code}\n"
        f"🛍️ {name}\n"
        f"{'📢 در کانال منتشر شد.' if sent else '⚠️ ثبت شد ولی انتشار کانال ناموفق بود.'}"
    )


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    parts = (update.message.text or "").split()
    if len(parts) <= 1:
        await update.message.reply_text("سلام 👋\n\nبه فروشگاه سابورا خوش آمدید.")
        await send_role_reply_keyboard(update.message, update.effective_user.id)
        return
    parameter = parts[1]
    if parameter.startswith("KIKI_"):
        try:
            bridge_id = int(parameter[5:])
        except ValueError:
            await update.message.reply_text("❌ شناسه انتقال Kikiam نامعتبر است.")
            return
        await kikiam_import_from_start(update, context, bridge_id)
        return
    if parameter.startswith("admin_"):
        await start_admin_invite(update, context, parameter[6:])
        return
    if parameter.startswith("product_"):
        await show_private_product(update, context, parameter[8:])
        return
    if parameter.startswith("cart_add_"):
        await add_product_to_cart(update, context, parameter[9:])
        return
    if parameter == "cart_view":
        await show_cart(update, context)
        return
    await update.message.reply_text("سلام 👋\n\nبه فروشگاه سابورا خوش آمدید.")
    await send_role_reply_keyboard(update.message, update.effective_user.id)


# ============================================================
# SUPER OWNER
# ============================================================

async def owner_panel(update, context):
    if not is_super_owner(update.effective_user.id):
        await update.message.reply_text("⛔ شما اجازه ورود به پنل Super Owner را ندارید.")
        return
    cursor.execute("""
        SELECT shop_name, shop_username, shop_owner_id,
               subscription_type, subscription_active, ems_active
        FROM shop_settings WHERE id=1
    """)
    row = cursor.fetchone()
    shop_name, shop_username, shop_owner_id, subscription_type, _, ems_active = row
    shop_info = f"🏪 فروشگاه: {shop_name or 'ثبت نشده'}\n🔗 Username: @{shop_username}" if shop_username else f"🏪 فروشگاه: {shop_name or 'ثبت نشده'}\n🔗 Username: ثبت نشده"
    owner_info = f"👤 Shop Owner ID: {shop_owner_id}" if shop_owner_id else "👤 Shop Owner: ثبت نشده"
    subscription_info = "♾ اشتراک: نامحدود" if subscription_type == "unlimited" else ("📅 اشتراک: محدود" if subscription_type == "limited" else "💳 اشتراک: تنظیم نشده")
    ems_info = "🚨 EMS: 🟢 فعال" if ems_active else "🚨 EMS: 🔴 غیرفعال"
    keyboard = get_role_reply_keyboard(update.effective_user.id)
    await update.message.reply_text(
        f"👑 پنل Super Owner\n\n{shop_info}\n\n{owner_info}\n\n{subscription_info}\n\n{ems_info}",
        reply_markup=keyboard
    )


async def owner_set_shop(update, context):
    query = update.callback_query
    await safe_answer(query)
    if not is_super_owner(query.from_user.id):
        return
    context.user_data["owner_step"] = "shop_name"
    await query.message.reply_text("🏪 تعیین فروشگاه\n\nلطفاً نام فروشگاه را وارد کنید.")


async def owner_manage_shop_owner(update, context):
    query = update.callback_query
    await safe_answer(query)
    if not is_super_owner(query.from_user.id):
        return
    context.user_data["owner_step"] = "shop_owner_id"
    await query.message.reply_text("👤 تعیین Shop Owner\n\nلطفاً User ID شخص موردنظر را وارد کنید.")


async def owner_subscription(update, context):
    query = update.callback_query
    await safe_answer(query)
    if not is_super_owner(query.from_user.id):
        return
    cursor.execute("SELECT ems_active FROM shop_settings WHERE id=1")
    row = cursor.fetchone()
    ems = row[0] if row else 1
    keyboard = [
        [InlineKeyboardButton("♾ اشتراک نامحدود", callback_data="subscription_unlimited")],
        [InlineKeyboardButton("📅 اشتراک محدود", callback_data="subscription_limited")],
        [InlineKeyboardButton("🚨 EMS 🟢 فعال" if ems else "🚨 EMS 🔴 غیرفعال", callback_data="subscription_ems")],
    ]
    await query.message.reply_text("💳 مدیریت اشتراک\n\nنوع اشتراک فروشگاه را انتخاب کنید:", reply_markup=InlineKeyboardMarkup(keyboard))


async def subscription_unlimited(update, context):
    query = update.callback_query
    await safe_answer(query)
    if not is_super_owner(query.from_user.id):
        return
    cursor.execute("UPDATE shop_settings SET subscription_type='unlimited', subscription_expires=NULL, subscription_active=1 WHERE id=1")
    commit()
    await query.message.reply_text("✅ اشتراک نامحدود فعال شد.")


async def subscription_limited(update, context):
    query = update.callback_query
    await safe_answer(query)
    if not is_super_owner(query.from_user.id):
        return
    context.user_data["owner_step"] = "subscription_date"
    await query.message.reply_text("📅 اشتراک محدود\n\nتاریخ انقضا را با فرمت YYYY-MM-DD وارد کنید.")


async def subscription_ems(update, context):
    query = update.callback_query
    await safe_answer(query)
    if not is_super_owner(query.from_user.id):
        return
    cursor.execute("SELECT ems_active FROM shop_settings WHERE id=1")
    row = cursor.fetchone()
    new_state = 0 if row and row[0] else 1
    cursor.execute("UPDATE shop_settings SET ems_active=? WHERE id=1", (new_state,))
    commit()
    await query.message.reply_text("🟢 EMS فعال شد." if new_state else "🔴 EMS غیرفعال شد.")


async def owner_system_settings(update, context):
    query = update.callback_query
    await safe_answer(query)
    if is_super_owner(query.from_user.id):
        await query.message.reply_text("⚙️ تنظیمات سیستم\n\nفعلاً تنظیمات اضافی سیستم در این بخش وجود ندارد.")


async def owner_reset_shop(update, context):
    query = update.callback_query
    await safe_answer(query)
    if not is_super_owner(query.from_user.id):
        return
    keyboard = [
        [InlineKeyboardButton("بله، ریست کامل", callback_data="confirm_reset_shop")],
        [InlineKeyboardButton("لغو", callback_data="cancel_reset_shop")]
    ]
    await query.message.reply_text(
        "⚠️ هشدار: با ریست فروشگاه، تمام اطلاعات فروشگاه فعلی، محصولات، سفارش‌ها، مشتریان و حساب بانکی برای همیشه حذف می‌شوند. آیا مطمئن هستید؟",
        reply_markup=InlineKeyboardMarkup(keyboard)
    )


async def cancel_reset_shop(update, context):
    query = update.callback_query
    await safe_answer(query)
    if not is_super_owner(query.from_user.id):
        return
    await query.message.reply_text("❌ عملیات ریست فروشگاه لغو شد.")


async def confirm_reset_shop(update, context):
    query = update.callback_query
    await safe_answer(query)
    if not is_super_owner(query.from_user.id):
        return

    try:
        # فقط داده‌های مستأجر/فروشگاه فعلی حذف می‌شوند.
        # جدول system، شناسه و تنظیمات Super Owner و EMS دست‌نخورده می‌مانند.
        tenant_tables = (
            "order_items",
            "orders",
            "cart",
            "customers",
            "products",
            "admin_permissions",
            "admin_invites",
            "admins",
        )

        for table in tenant_tables:
            cursor.execute(f"DELETE FROM {table}")

        # خود رکورد shop_settings حفظ می‌شود؛ فقط اطلاعات اختصاصی مستأجر پاک می‌گردد.
        # ems_active عمداً حفظ می‌شود چون تنظیمات سیستمی است.
        cursor.execute("""
            UPDATE shop_settings SET
                shop_name=NULL,
                shop_username=NULL,
                shop_owner_id=NULL,
                subscription_type='none',
                subscription_expires=NULL,
                subscription_active=0,
                support_type='owner',
                support_id=NULL,
                bank_card=NULL,
                bank_iban=NULL,
                bank_name=NULL,
                bank_owner_name=NULL,
                online_payment_url=NULL,
                online_payment_enabled=0
            WHERE id=1
        """)

        commit()
        context.user_data.clear()

        await query.message.reply_text(
            "✅ ریست کامل فروشگاه با موفقیت انجام شد.\n\n"
            "تمام اطلاعات فروشگاه قبلی، محصولات، سفارش‌ها، مشتریان، سبدهای خرید، "
            "Adminها، اطلاعات حساب بانکی و تنظیمات اختصاصی مستأجر قبلی حذف شدند.\n\n"
            "👑 اطلاعات و تنظیمات سیستمی Super Owner حفظ شده است.\n"
            "🏪 ربات اکنون آماده واگذاری به فروشگاه جدید است."
        )
    except Exception as exc:
        db.rollback()
        print("SHOP RESET ERROR:", exc)
        await query.message.reply_text(
            "❌ ریست فروشگاه انجام نشد و تغییر ناقصی ثبت نشد. لطفاً دوباره تلاش کنید."
        )


async def owner_get_text(update, context):
    text = (update.message.text or "").strip()
    step = context.user_data.get("owner_step")
    if not text or not step or not is_super_owner(update.effective_user.id):
        return
    if step == "shop_name":
        context.user_data["shop_name"] = text
        context.user_data["owner_step"] = "shop_username"
        await update.message.reply_text("🔗 Username فروشگاه را وارد کنید:")
    elif step == "shop_username":
        cursor.execute("UPDATE shop_settings SET shop_name=?, shop_username=? WHERE id=1", (context.user_data.get("shop_name"), text.lstrip("@")))
        commit()
        context.user_data.pop("owner_step", None)
        context.user_data.pop("shop_name", None)
        await update.message.reply_text("✅ اطلاعات فروشگاه ثبت شد.")
    elif step == "shop_owner_id":
        try:
            owner_id = int(text)
        except ValueError:
            await update.message.reply_text("❌ User ID نامعتبر است.")
            return
        cursor.execute("UPDATE shop_settings SET shop_owner_id=?, support_type='owner', support_id=? WHERE id=1", (owner_id, owner_id))
        commit()
        context.user_data.pop("owner_step", None)
        await update.message.reply_text("✅ Shop Owner ثبت شد.")
    elif step == "subscription_date":
        try:
            datetime.datetime.strptime(text, "%Y-%m-%d")
        except ValueError:
            await update.message.reply_text("❌ تاریخ نامعتبر است.")
            return
        cursor.execute("UPDATE shop_settings SET subscription_type='limited', subscription_expires=?, subscription_active=1 WHERE id=1", (text,))
        commit()
        context.user_data.pop("owner_step", None)
        await update.message.reply_text("✅ اشتراک محدود فعال شد.")


# ============================================================
# SHOP OWNER PANEL
# ============================================================

async def shop_owner_command(update, context):
    user_id = update.effective_user.id
    if not is_owner(user_id):
        await update.message.reply_text("⛔ شما Shop Owner این فروشگاه نیستید.")
        return
    if not is_shop_subscription_active():
        await update.message.reply_text("⛔ اشتراک فروشگاه فعال نیست.")
        return
    await send_shop_owner_panel(update.message)


async def send_shop_owner_panel(message):
    keyboard = get_role_reply_keyboard(message.from_user.id)
    await message.reply_text(
        "🏪 پنل Shop Owner\n\nلطفاً بخش موردنظر را انتخاب کنید.",
        reply_markup=keyboard
    )


# ============================================================
# SUPPORT
# ============================================================

async def shop_owner_support(update, context):
    query = update.callback_query
    await safe_answer(query)
    if not is_owner(query.from_user.id):
        return
    keyboard = [
        [InlineKeyboardButton("👑 Shop Owner", callback_data="support_select_owner")],
        [InlineKeyboardButton("👨‍💼 انتخاب Admin", callback_data="support_select_admin")],
    ]
    await query.message.reply_text("💬 تعیین پشتیبان فروش\n\nپشتیبان فروش را انتخاب کنید:", reply_markup=InlineKeyboardMarkup(keyboard))


async def support_select_owner(update, context):
    query = update.callback_query
    await safe_answer(query)
    if not is_owner(query.from_user.id):
        return
    owner_id = get_shop_owner_id()
    if not owner_id:
        await query.message.reply_text("❌ Shop Owner ثبت نشده است.")
        return
    cursor.execute("UPDATE shop_settings SET support_type='owner', support_id=? WHERE id=1", (owner_id,))
    commit()
    await query.message.reply_text("✅ پشتیبان فروش روی Shop Owner تنظیم شد.")


async def support_select_admin(update, context):
    query = update.callback_query
    await safe_answer(query)
    if not is_owner(query.from_user.id):
        return
    cursor.execute("SELECT username,user_id FROM admins ORDER BY rowid ASC")
    rows = cursor.fetchall()
    if not rows:
        await query.message.reply_text("❌ هیچ Adminای برای انتخاب وجود ندارد.")
        return
    keyboard = []
    for row in rows:
        title = f"@{row[0]}" if row[0] else f"ID: {row[1]}"
        keyboard.append([InlineKeyboardButton(f"👨‍💼 {title}", callback_data=f"support_select_admin_{row[1]}")])
    await query.message.reply_text("👨‍💼 انتخاب Admin پشتیبان", reply_markup=InlineKeyboardMarkup(keyboard))


async def set_support_admin(update, context):
    query = update.callback_query
    await safe_answer(query)
    if not is_owner(query.from_user.id):
        return
    try:
        admin_id = int(query.data.replace("support_select_admin_", "", 1))
    except ValueError:
        return
    cursor.execute("SELECT 1 FROM admins WHERE user_id=?", (admin_id,))
    if not cursor.fetchone():
        await query.message.reply_text("❌ این Admin وجود ندارد.")
        return
    cursor.execute("UPDATE shop_settings SET support_type='admin', support_id=? WHERE id=1", (admin_id,))
    commit()
    await query.message.reply_text(f"✅ پشتیبان فروش تعیین شد.\n\n🆔 Admin ID: {admin_id}")


# ============================================================
# ADMIN MANAGEMENT
# ============================================================

async def shop_owner_manage_admins(update, context):
    query = update.callback_query
    await safe_answer(query)
    if not is_owner(query.from_user.id):
        return
    cursor.execute("SELECT COUNT(*) FROM admins")
    count = cursor.fetchone()[0]
    keyboard = [
        [InlineKeyboardButton("➕ افزودن Admin", callback_data="shop_owner_add_admin")],
        [InlineKeyboardButton("👥 لیست Adminها", callback_data="shop_owner_admin_list")],
        [InlineKeyboardButton("🗑 حذف Admin", callback_data="shop_owner_remove_admin")],
        [InlineKeyboardButton("🔐 Permission", callback_data="shop_owner_admin_permissions")],
    ]
    await query.message.reply_text(f"👨‍💼 مدیریت Adminها\n\n👥 تعداد Adminهای فعلی: {count}", reply_markup=InlineKeyboardMarkup(keyboard))


async def shop_owner_add_admin(update, context):
    query = update.callback_query
    await safe_answer(query)
    if not is_owner(query.from_user.id):
        return
    code = secrets.token_urlsafe(16)
    cursor.execute("INSERT INTO admin_invites(code,used) VALUES(?,0)", (code,))
    commit()
    bot = await context.bot.get_me()
    await query.message.reply_text(f"🔗 دعوت‌نامه Admin ساخته شد.\n\nhttps://t.me/{bot.username}?start=admin_{code}\n\n⚠️ فقط یک‌بار قابل استفاده است.")


async def shop_owner_admin_list(update, context):
    query = update.callback_query
    await safe_answer(query)
    if not is_owner(query.from_user.id):
        return
    cursor.execute("SELECT username,user_id FROM admins ORDER BY rowid ASC")
    rows = cursor.fetchall()
    if not rows:
        await query.message.reply_text("👥 در حال حاضر هیچ Adminای ثبت نشده است.")
        return
    text = "👥 لیست Adminهای فروشگاه\n\n"
    for i, row in enumerate(rows, 1):
        title = f"@{row[0]}" if row[0] else "بدون Username"
        text += f"{i}. {title}\n🆔 {row[1]}\n\n"
    await query.message.reply_text(text)


async def shop_owner_remove_admin(update, context):
    query = update.callback_query
    await safe_answer(query)
    if not is_owner(query.from_user.id):
        return
    cursor.execute("SELECT username,user_id FROM admins ORDER BY rowid ASC")
    rows = cursor.fetchall()
    if not rows:
        await query.message.reply_text("🗑 هیچ Adminای برای حذف وجود ندارد.")
        return
    keyboard = []
    for row in rows:
        title = f"@{row[0]}" if row[0] else f"ID:{row[1]}"
        keyboard.append([InlineKeyboardButton(f"🗑 {title}", callback_data=f"remove_admin_{row[1]}")])
    await query.message.reply_text("🗑 حذف Admin\n\nAdmin موردنظر را انتخاب کنید:", reply_markup=InlineKeyboardMarkup(keyboard))


async def remove_admin_confirm(update, context):
    query = update.callback_query
    await safe_answer(query)
    if not is_owner(query.from_user.id):
        return
    try:
        admin_id = int(query.data.replace("remove_admin_", "", 1))
    except ValueError:
        return
    cursor.execute("SELECT username FROM admins WHERE user_id=?", (admin_id,))
    row = cursor.fetchone()
    if not row:
        await query.message.reply_text("⚠️ این Admin وجود ندارد.")
        return
    title = f"@{row[0]}" if row[0] else f"ID:{admin_id}"
    keyboard = [[InlineKeyboardButton("✅ بله، حذف شود", callback_data=f"confirm_remove_admin_{admin_id}")], [InlineKeyboardButton("❌ لغو", callback_data="cancel_remove_admin")]]
    await query.message.reply_text(f"⚠️ تأیید حذف Admin\n\n👤 {title}\n🆔 {admin_id}", reply_markup=InlineKeyboardMarkup(keyboard))


async def confirm_remove_admin(update, context):
    query = update.callback_query
    await safe_answer(query)
    if not is_owner(query.from_user.id):
        return
    try:
        admin_id = int(query.data.replace("confirm_remove_admin_", "", 1))
    except ValueError:
        return
    cursor.execute("DELETE FROM admins WHERE user_id=?", (admin_id,))
    cursor.execute("DELETE FROM admin_permissions WHERE user_id=?", (admin_id,))
    commit()
    if get_support_id() == admin_id:
        owner_id = get_shop_owner_id()
        cursor.execute("UPDATE shop_settings SET support_type='owner', support_id=? WHERE id=1", (owner_id,))
        commit()
    await query.message.reply_text(f"✅ Admin با شناسه {admin_id} حذف شد.")


async def cancel_remove_admin(update, context):
    query = update.callback_query
    await safe_answer(query)
    await query.message.reply_text("❌ عملیات حذف Admin لغو شد.")


async def shop_owner_admin_permissions(update, context):
    query = update.callback_query
    await safe_answer(query)
    if not is_owner(query.from_user.id):
        return
    cursor.execute("SELECT username,user_id FROM admins ORDER BY rowid ASC")
    rows = cursor.fetchall()
    if not rows:
        await query.message.reply_text("🔐 هنوز هیچ Adminای ثبت نشده است.")
        return
    keyboard = []
    for row in rows:
        title = f"@{row[0]}" if row[0] else f"ID:{row[1]}"
        keyboard.append([InlineKeyboardButton(title, callback_data=f"select_permission_admin_{row[1]}")])
    await query.message.reply_text("🔐 مدیریت Permission\n\nAdmin موردنظر را انتخاب کنید:", reply_markup=InlineKeyboardMarkup(keyboard))


async def select_permission_admin(update, context):
    query = update.callback_query
    await safe_answer(query)
    if not is_owner(query.from_user.id):
        return
    try:
        admin_id = int(query.data.replace("select_permission_admin_", "", 1))
    except ValueError:
        return
    cursor.execute("SELECT username FROM admins WHERE user_id=?", (admin_id,))
    row = cursor.fetchone()
    if row:
        await show_admin_permissions(query, admin_id, row[0])


async def show_admin_permissions(query, admin_id, username):
    cursor.execute("SELECT permission,enabled FROM admin_permissions WHERE user_id=?", (admin_id,))
    states = {row[0]: row[1] for row in cursor.fetchall()}
    title = f"@{username}" if username else f"ID:{admin_id}"
    keyboard = []
    for p in ["products", "inventory", "orders", "customers", "all"]:
        keyboard.append([InlineKeyboardButton(f"{ADMIN_PERMISSIONS[p]} {'🟢' if states.get(p,0) else '🔴'}", callback_data=f"toggle_permission_{p}_{admin_id}")])
    await query.message.reply_text(f"🔐 Permissionهای Admin\n\n👤 {title}\n🆔 {admin_id}", reply_markup=InlineKeyboardMarkup(keyboard))


async def toggle_admin_permission(update, context):
    query = update.callback_query
    await safe_answer(query)
    if not is_owner(query.from_user.id):
        return
    try:
        permission, admin_id_text = query.data[len("toggle_permission_"):].rsplit("_",1)
        admin_id = int(admin_id_text)
    except ValueError:
        return
    cursor.execute("SELECT enabled FROM admin_permissions WHERE user_id=? AND permission=?", (admin_id, permission))
    row = cursor.fetchone()
    new_state = 0 if row and row[0] else 1
    cursor.execute("""
        INSERT INTO admin_permissions(user_id,permission,enabled) VALUES(?,?,?)
        ON CONFLICT(user_id,permission) DO UPDATE SET enabled=excluded.enabled
    """, (admin_id, permission, new_state))
    if permission == "all" and new_state:
        for p in ["products","inventory","orders","customers"]:
            cursor.execute("""
                INSERT INTO admin_permissions(user_id,permission,enabled) VALUES(?,?,1)
                ON CONFLICT(user_id,permission) DO UPDATE SET enabled=1
            """, (admin_id,p))
    commit()
    await query.message.reply_text("🟢 Permission فعال شد." if new_state else "🔴 Permission غیرفعال شد.")


# ============================================================
# ADMIN INVITE
# ============================================================

async def start_admin_invite(update, context, invite_code):
    user = update.effective_user
    cursor.execute("SELECT used FROM admin_invites WHERE code=?", (invite_code,))
    invite = cursor.fetchone()
    if not invite:
        await update.message.reply_text("❌ این دعوت‌نامه معتبر نیست.")
        return
    if invite[0]:
        await update.message.reply_text("⚠️ این دعوت‌نامه قبلاً استفاده شده است.")
        return
    cursor.execute("SELECT 1 FROM admins WHERE user_id=?", (user.id,))
    if cursor.fetchone():
        await update.message.reply_text("⚠️ شما قبلاً به عنوان Admin ثبت شده‌اید.")
        return
    cursor.execute("INSERT INTO admins(username,user_id) VALUES(?,?)", (user.username,user.id))
    cursor.execute("UPDATE admin_invites SET used=1 WHERE code=?", (invite_code,))
    commit()
    await update.message.reply_text(f"✅ ثبت Admin با موفقیت انجام شد.\n\n🆔 User ID: {user.id}\n\n🔐 Permissionهای شما فعلاً غیرفعال هستند.")


# ============================================================
# ADMIN PANEL
# ============================================================

async def admin_panel(update, context):
    user_id = update.effective_user.id
    if not is_admin(user_id):
        await update.message.reply_text("⛔ شما Admin نیستید.")
        return
    if not is_shop_subscription_active():
        await update.message.reply_text("⛔ اشتراک فروشگاه فعال نیست.")
        return
    keyboard = get_role_reply_keyboard(user_id)
    if not keyboard:
        await update.message.reply_text("⛔ هیچ Permission فعالی برای شما وجود ندارد.")
        return
    await update.message.reply_text("👨‍💼 پنل Admin\n\nبخش‌های مجاز شما:", reply_markup=keyboard)


# ============================================================
# PRODUCT MANAGEMENT — NO EDIT / DELETE BUTTONS
# ============================================================

async def shop_owner_products(update, context):
    query = update.callback_query
    await safe_answer(query)
    if not can_manage_products(query.from_user.id):
        await query.message.reply_text("⛔ شما اجازه مدیریت محصولات را ندارید.")
        return
    keyboard = [[InlineKeyboardButton("➕ افزودن محصول", callback_data="product_add")]]
    await query.message.reply_text("🛍️ مدیریت محصولات\n\nویرایش و حذف از این پنل حذف شده است.", reply_markup=InlineKeyboardMarkup(keyboard))


async def admin_products(update, context):
    query = update.callback_query
    await safe_answer(query)
    if not has_admin_permission(query.from_user.id,"products"):
        return
    await shop_owner_products(update, context)


# ============================================================
# PRODUCT REGISTRATION
# ============================================================

async def product_add(update, context):
    query = update.callback_query
    await safe_answer(query)
    if not can_manage_products(query.from_user.id):
        return
    for key in ["product_step","product_name","product_brand","product_country","product_description","product_price","product_discount","product_discount_price","product_photo","product_second_photo","product_stock"]:
        context.user_data.pop(key,None)
    context.user_data["product_step"]="image"
    await query.message.reply_text("➕ افزودن محصول\n\n📷 لطفاً تصویر محصول را ارسال کنید.")


async def product_photo_router(update, context):
    if not update.message or not update.message.photo:
        return
    # Receipt flow takes precedence when the customer is explicitly waiting for a receipt.
    if await handle_receipt_photo(update, context):
        return
    user_id=update.effective_user.id
    if not can_manage_products(user_id):
        return
    step=context.user_data.get("product_step")
    file_id=update.message.photo[-1].file_id
    if step=="image":
        context.user_data["product_photo"]=file_id
        context.user_data["product_step"]="image2"
        await update.message.reply_text(
            "📷 تصویر اول دریافت شد.\n\n"
            "📷 تصویر دوم محصول را ارسال کنید.\n"
            "اگر تصویر دوم ندارید، «ندارم» بنویسید."
        )
        return
    if step=="image2":
        context.user_data["product_second_photo"]=file_id
        context.user_data["product_step"]="name"
        await update.message.reply_text("📷 تصویر دوم دریافت شد.\n\n📝 لطفاً نام محصول را وارد کنید.")


async def product_add_receive_image(update, context):
    return await product_photo_router(update, context)


async def product_text_router(update, context):
    user_id = update.effective_user.id
    if is_super_owner(user_id) and context.user_data.get("owner_step"):
        await owner_get_text(update, context)
        return
    if context.user_data.get("product_step") and not can_manage_products(user_id):
        return
    step=context.user_data.get("product_step")
    text=(update.message.text or "").strip()
    if step=="image2":
        if text in ("ندارم","ندارد","نه","خیر"):
            context.user_data["product_second_photo"]=None
            context.user_data["product_step"]="name"
            await update.message.reply_text("👍 تصویر دوم رد شد.\n\n📝 لطفاً نام محصول را وارد کنید:")
        return
    if not step or not text:
        return
    if step=="name":
        context.user_data["product_name"]=text; context.user_data["product_step"]="brand"
        await update.message.reply_text("🏷️ نام محصول ثبت شد.\n\nلطفاً برند محصول را وارد کنید:")
    elif step=="brand":
        context.user_data["product_brand"]=text; context.user_data["product_step"]="country"
        await update.message.reply_text("🏭 برند ثبت شد.\n\nلطفاً کشور سازنده را وارد کنید:")
    elif step=="country":
        context.user_data["product_country"]=text; context.user_data["product_step"]="description"
        await update.message.reply_text("🌍 کشور سازنده ثبت شد.\n\n📝 لطفاً جزئیات کالا را وارد کنید:")
    elif step=="description":
        context.user_data["product_description"]=text; context.user_data["product_step"]="price"
        await update.message.reply_text("📝 جزئیات ثبت شد.\n\n💰 لطفاً قیمت را به ریال وارد کنید:")
    elif step=="price":
        try: price=int(text.replace(",",""))
        except ValueError:
            await update.message.reply_text("❌ قیمت نامعتبر است."); return
        if price<=0:
            await update.message.reply_text("❌ قیمت باید بیشتر از صفر باشد."); return
        context.user_data["product_price"]=price; context.user_data["product_step"]="discount"
        await update.message.reply_text("💰 قیمت ثبت شد.\n\nآیا محصول تخفیف دارد؟", reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("✅ بله",callback_data="product_discount_yes"),InlineKeyboardButton("❌ خیر",callback_data="product_discount_no")]]))
    elif step=="discount_price":
        try: discount=int(text.replace(",",""))
        except ValueError:
            await update.message.reply_text("❌ قیمت تخفیف نامعتبر است."); return
        original=context.user_data.get("product_price")
        if not original or discount<=0 or discount>=original:
            await update.message.reply_text("❌ قیمت تخفیف باید بین صفر و قیمت اصلی باشد."); return
        context.user_data["product_discount_price"]=discount
        context.user_data["product_step"]="stock"
        await update.message.reply_text("📦 تعداد موجودی اولیه محصول را وارد کنید:")
    elif step=="stock":
        try: stock=int(text.replace(",",""))
        except ValueError:
            await update.message.reply_text("❌ موجودی نامعتبر است."); return
        if stock<0:
            await update.message.reply_text("❌ موجودی نمی‌تواند منفی باشد."); return
        context.user_data["product_stock"]=stock
        await save_product(update, context, bool(context.user_data.get("product_discount")))


async def product_discount_yes(update, context):
    query=update.callback_query; await safe_answer(query)
    if not can_manage_products(query.from_user.id): return
    context.user_data["product_discount"]=1; context.user_data["product_step"]="discount_price"
    await query.message.reply_text("🏷️ محصول دارای تخفیف است.\n\n💰 قیمت با تخفیف را وارد کنید:")


async def product_discount_no(update, context):
    query=update.callback_query; await safe_answer(query)
    if not can_manage_products(query.from_user.id): return
    context.user_data["product_discount"]=0; context.user_data["product_discount_price"]=None
    context.user_data["product_step"]="stock"
    await query.message.reply_text("📦 تعداد موجودی اولیه محصول را وارد کنید:")


async def save_product(update, context, discount=False):
    if not can_manage_products(update.effective_user.id): return
    name=context.user_data.get("product_name")
    brand=context.user_data.get("product_brand")
    country=context.user_data.get("product_country")
    description=context.user_data.get("product_description") or "جزییات ندارد"
    price=context.user_data.get("product_price")
    photo=context.user_data.get("product_photo")
    second_photo=context.user_data.get("product_second_photo")
    discount_price=context.user_data.get("product_discount_price") if discount else None
    stock=int(context.user_data.get("product_stock") or 0)
    if not name or not brand or not country or not price or not photo:
        await query_or_message(update,"❌ اطلاعات محصول ناقص است."); return
    code=generate_product_code()
    cursor.execute("""
        INSERT INTO products(code,name,brand,country,description,price,discount_price,main_photo,second_photo,created_at,stock)
        VALUES(?,?,?,?,?,?,?,?,?,?,?)
    """,(code,name,brand,country,description,price,discount_price,photo,second_photo,datetime.datetime.now().isoformat(),stock))
    commit()
    sent=await send_product_to_channel(context,code)
    for key in ["product_step","product_name","product_brand","product_country","product_description","product_price","product_discount","product_discount_price","product_photo","product_second_photo","product_stock"]:
        context.user_data.pop(key,None)
    await query_or_message(update,f"✅ محصول ثبت شد.\n\n🆔 {code}\n🛍️ {name}\n\n{'📢 در کانال منتشر شد.' if sent else '⚠️ ذخیره شد ولی انتشار کانال ناموفق بود.'}")


async def send_product_to_channel(context, code):
    cursor.execute("SELECT code,name,brand,country,price,discount_price,main_photo,second_photo,stock FROM products WHERE code=?",(code,))
    row=cursor.fetchone()
    if not row: return False
    bot_username=await get_bot_username(context)
    details_url=f"https://t.me/{bot_username}?start=product_{code}"
    add_callback=f"cart_add_{code}"
    view_url=f"https://t.me/{bot_username}?start=cart_view"
    support_id=get_support_id()
    support_url=f"tg://user?id={support_id}" if support_id else details_url
    if row[5]:
        caption=f"🆔 کد محصول: {row[0]}\n\n🛍️ {row[1]}\n🏷️ برند: {row[2]}\n🌍 کشور سازنده: {row[3]}\n\n💰 قیمت: <s>{row[4]:,}</s> ریال\n🔥 تخفیف: <b>{row[5]:,}</b> ریال"
    else:
        caption=f"🆔 کد محصول: {row[0]}\n\n🛍️ {row[1]}\n🏷️ برند: {row[2]}\n🌍 کشور سازنده: {row[3]}\n\n💰 قیمت: <b>{row[4]:,}</b> ریال"
    keyboard=[[InlineKeyboardButton("💬 اتصال پشتیبانی",url=support_url),InlineKeyboardButton("📋 جزئیات بیشتر کالا",url=details_url)],[InlineKeyboardButton("🛒 افزودن سبد خرید",callback_data=add_callback),InlineKeyboardButton("🛍️ مشاهده سبد خرید",url=view_url)],[InlineKeyboardButton("📸 اینستاگرام صبورا",url=INSTAGRAM_URL)]]
    try:
        if row[6] and row[7]:
            from telegram import InputMediaPhoto
            await context.bot.send_media_group(
                chat_id=SALES_CHANNEL,
                media=[
                    InputMediaPhoto(media=row[6],caption=caption,parse_mode="HTML"),
                    InputMediaPhoto(media=row[7])
                ]
            )
            # Telegram MediaGroup has no reply_markup; put the buttons on the immediately-following tiny message.
            await context.bot.send_message(chat_id=SALES_CHANNEL,text="🛍️",reply_markup=InlineKeyboardMarkup(keyboard))
        elif row[6]:
            await context.bot.send_photo(chat_id=SALES_CHANNEL,photo=row[6],caption=caption,parse_mode="HTML",reply_markup=InlineKeyboardMarkup(keyboard))
        else:
            await context.bot.send_message(chat_id=SALES_CHANNEL,text=caption,parse_mode="HTML",reply_markup=InlineKeyboardMarkup(keyboard))
        return True
    except Exception as exc:
        print("CHANNEL SEND ERROR:",exc)
        return False


# ============================================================
# PRIVATE PRODUCT DETAILS / CART
# ============================================================

async def show_private_product(update, context, product_code):
    cursor.execute("SELECT code,name,brand,country,description,price,discount_price,main_photo,second_photo,stock FROM products WHERE code=?",(product_code,))
    row=cursor.fetchone()
    if not row:
        await update.message.reply_text("❌ محصول پیدا نشد."); return
    desc=row[4] or "جزییات ندارد"
    price_text=(f"💰 قیمت اصلی: <s>{row[5]:,}</s> ریال\n🔥 قیمت تخفیف: <b>{row[6]:,}</b> ریال" if row[6] else f"💰 قیمت: <b>{row[5]:,}</b> ریال") + f"\n📦 موجودی: <b>{row[9] or 0}</b> عدد"
    keyboard=[[InlineKeyboardButton("🛒 افزودن به سبد خرید",callback_data=f"private_cart_add_{row[0]}")],[InlineKeyboardButton("🛍️ مشاهده سبد خرید",callback_data="private_cart_view")],[InlineKeyboardButton("📸 اینستاگرام صبورا",url=INSTAGRAM_URL)]]
    text=f"📋 جزئیات محصول\n\n🆔 کد: {row[0]}\n\n🛍️ نام: {row[1]}\n\n🏷️ برند: {row[2]}\n\n🌍 کشور: {row[3]}\n\n📝 توضیحات: {desc}\n\n{price_text}"
    if row[7] and row[8]:
        from telegram import InputMediaPhoto
        await update.message.reply_media_group(
            media=[InputMediaPhoto(media=row[7],caption=text,parse_mode="HTML"),InputMediaPhoto(media=row[8])]
        )
        await update.message.reply_text("🛍️",reply_markup=InlineKeyboardMarkup(keyboard))
    elif row[7]:
        await update.message.reply_photo(photo=row[7],caption=text,parse_mode="HTML",reply_markup=InlineKeyboardMarkup(keyboard))
    else:
        await update.message.reply_text(text,parse_mode="HTML",reply_markup=InlineKeyboardMarkup(keyboard))


async def private_cart_add(update, context):
    query=update.callback_query
    code=query.data.replace("private_cart_add_","",1)
    cursor.execute("SELECT 1 FROM products WHERE code=?",(code,))
    if not cursor.fetchone():
        await safe_answer(query,"❌ محصول پیدا نشد.",True); return
    cursor.execute("SELECT 1 FROM cart WHERE user_id=? AND product_code=?",(query.from_user.id,code))
    if cursor.fetchone():
        cursor.execute("UPDATE cart SET quantity=quantity+1 WHERE user_id=? AND product_code=?",(query.from_user.id,code))
    else:
        cursor.execute("INSERT INTO cart(user_id,product_code,quantity) VALUES(?,?,1)",(query.from_user.id,code))
    commit(); await safe_answer(query,"✅ محصول به سبد اضافه شد.")


async def add_product_to_cart(update, context, product_code):
    """Add a product from a /start deep-link or a channel callback.

    Channel buttons use callback_data so Telegram can show the acknowledgement
    as a transient callback notification via query.answer(), without creating
    a new private-chat message or a new channel message.
    """
    query = getattr(update, "callback_query", None)
    user_id = query.from_user.id if query else update.effective_user.id

    cursor.execute("SELECT 1 FROM products WHERE code=?", (product_code,))
    if not cursor.fetchone():
        if query:
            await safe_answer(query, "❌ محصول پیدا نشد.", True)
        elif update.message:
            await update.message.reply_text("❌ محصول پیدا نشد.")
        return

    cursor.execute(
        "SELECT 1 FROM cart WHERE user_id=? AND product_code=?",
        (user_id, product_code),
    )
    if cursor.fetchone():
        cursor.execute(
            "UPDATE cart SET quantity=quantity+1 WHERE user_id=? AND product_code=?",
            (user_id, product_code),
        )
    else:
        cursor.execute(
            "INSERT INTO cart(user_id,product_code,quantity) VALUES(?,?,1)",
            (user_id, product_code),
        )
    commit()

    if query:
        await safe_answer(query, "✅ محصول به سبد خرید اضافه شد")
        return

    # A /start deep-link has no CallbackQuery to answer. Keep this legacy
    # entry point functional, but do not schedule a delayed/deletable message.
    if update.message:
        await update.message.reply_text("✅ محصول به سبد خرید اضافه شد.")


def build_cart_view(user_id, confirm_button=True):
    cursor.execute("""
        SELECT c.product_code,c.quantity,p.name,p.price,p.discount_price
        FROM cart c JOIN products p ON p.code=c.product_code
        WHERE c.user_id=? ORDER BY c.id ASC
    """,(user_id,))
    rows=cursor.fetchall(); total=0; keyboard=[]
    if not rows: return "🛍️ سبد خرید شما خالی است.", []
    text="🛍️ سبد خرید شما\n\n"
    for row in rows:
        final=get_final_price(row[3],row[4]); subtotal=final*row[1]; total+=subtotal
        text += f"🆔 {row[0]}\n🛍️ {row[2]}\n🔢 تعداد: {row[1]}\n💰 مبلغ: {subtotal:,} ریال\n\n"
        keyboard.append([InlineKeyboardButton(f"➕ {row[0]}",callback_data=f"cart_plus_{row[0]}"),InlineKeyboardButton(f"➖ {row[0]}",callback_data=f"cart_minus_{row[0]}"),InlineKeyboardButton(f"🗑 {row[0]}",callback_data=f"cart_delete_{row[0]}")])
    text += f"💵 مجموع سبد:\n{total:,} ریال"
    if confirm_button:
        keyboard.append([InlineKeyboardButton("✅ تایید فاکتور",callback_data="checkout_confirm")])
    return text, keyboard


async def show_cart(update, context):
    text, keyboard=build_cart_view(update.effective_user.id)
    await update.message.reply_text(text,reply_markup=InlineKeyboardMarkup(keyboard) if keyboard else None)


async def show_cart_callback(update, context, answer=True):
    query=update.callback_query
    if answer:
        await safe_answer(query)
    text, keyboard=build_cart_view(query.from_user.id)
    try:
        await query.edit_message_text(text,reply_markup=InlineKeyboardMarkup(keyboard) if keyboard else None)
    except Exception:
        await query.message.reply_text(text,reply_markup=InlineKeyboardMarkup(keyboard) if keyboard else None)


async def cart_plus(update, context):
    query=update.callback_query; code=query.data.replace("cart_plus_","",1); await safe_answer(query)
    cursor.execute("UPDATE cart SET quantity=quantity+1 WHERE user_id=? AND product_code=?",(query.from_user.id,code)); commit(); await show_cart_callback(update,context,answer=False)


async def cart_minus(update, context):
    query=update.callback_query; code=query.data.replace("cart_minus_","",1); await safe_answer(query)
    cursor.execute("SELECT quantity FROM cart WHERE user_id=? AND product_code=?",(query.from_user.id,code)); row=cursor.fetchone()
    if row:
        if row[0]>1: cursor.execute("UPDATE cart SET quantity=quantity-1 WHERE user_id=? AND product_code=?",(query.from_user.id,code))
        else: cursor.execute("DELETE FROM cart WHERE user_id=? AND product_code=?",(query.from_user.id,code))
        commit()
    await show_cart_callback(update,context,answer=False)


async def cart_delete(update, context):
    query=update.callback_query; code=query.data.replace("cart_delete_","",1); await safe_answer(query)
    cursor.execute("DELETE FROM cart WHERE user_id=? AND product_code=?",(query.from_user.id,code)); commit(); await show_cart_callback(update,context,answer=False)


# ============================================================
# CHECKOUT FLOW
# ============================================================

def set_checkout_step(context, step):
    context.user_data["checkout_step"] = step


async def checkout_confirm(update, context):
    query=update.callback_query; await safe_answer(query)
    cursor.execute("SELECT 1 FROM cart WHERE user_id=?",(query.from_user.id,))
    if not cursor.fetchone():
        await query.message.reply_text("🛍️ سبد خرید شما خالی است."); return
    set_checkout_step(context,"full_name")
    await query.message.reply_text("🧾 تایید فاکتور\n\n👤 نام و نام خانوادگی گیرنده را وارد کنید:")


async def handle_checkout_text(update, context):
    step=context.user_data.get("checkout_step")
    if not step: return False
    text=(update.message.text or "").strip()
    if step=="full_name":
        context.user_data["order_full_name"]=text; set_checkout_step(context,"phone")
        await update.message.reply_text("📞 شماره تماس گیرنده را وارد کنید:\n\nمثال: 09121234567\n\nشماره باید دقیقاً ۱۱ رقم باشد."); return True
    if step=="phone":
        if not re.fullmatch(r"\d{11}",text):
            await update.message.reply_text("❌ شماره تماس باید دقیقاً ۱۱ رقم باشد."); return True
        context.user_data["order_phone"]=text; set_checkout_step(context,"province_city")
        await update.message.reply_text("🌍 استان / شهرستان را وارد کنید:"); return True
    if step=="province_city":
        context.user_data["order_province_city"]=text; set_checkout_step(context,"address")
        await update.message.reply_text("🏠 آدرس دقیق + کدپستی گیرنده را وارد کنید:"); return True
    if step=="address":
        context.user_data["order_address_postcode"]=text; set_checkout_step(context,"notes")
        await update.message.reply_text("📝 توضیحات تکمیلی را وارد کنید.\n\nاگر توضیحی ندارید، «ندارد» وارد کنید:"); return True
    if step=="notes":
        context.user_data["order_notes"]=text or "ندارد"; context.user_data.pop("checkout_step",None)
        await create_order_from_cart(update,context); return True
    return False


async def create_order_from_cart(update, context):
    user_id=update.effective_user.id
    cursor.execute("""
        SELECT c.product_code,c.quantity,p.name,p.price,p.discount_price
        FROM cart c JOIN products p ON p.code=c.product_code
        WHERE c.user_id=? ORDER BY c.id ASC
    """,(user_id,))
    rows=cursor.fetchall()
    if not rows:
        await update.message.reply_text("🛍️ سبد خرید شما خالی است."); return
    customer_code=get_or_create_customer(user_id,update.effective_user.username,context.user_data["order_full_name"],context.user_data["order_phone"],context.user_data["order_province_city"],context.user_data["order_address_postcode"],context.user_data["order_notes"])
    order_code=generate_order_code(); total=0
    for row in rows: total += get_final_price(row[3],row[4])*row[1]
    cursor.execute("""
        INSERT INTO orders(order_code,customer_code,customer_user_id,total_amount,status,full_name,phone,province_city,address_postcode,notes,created_at)
        VALUES(?,?,?,?,?,?,?,?,?,?,?)
    """,(order_code,customer_code,user_id,total,"pending",context.user_data["order_full_name"],context.user_data["order_phone"],context.user_data["order_province_city"],context.user_data["order_address_postcode"],context.user_data["order_notes"],datetime.datetime.now().isoformat()))
    for row in rows:
        unit=get_final_price(row[3],row[4]); subtotal=unit*row[1]
        cursor.execute("INSERT INTO order_items(order_code,product_code,product_name,quantity,unit_price,subtotal) VALUES(?,?,?,?,?,?)",(order_code,row[0],row[2],row[1],unit,subtotal))
    cursor.execute("DELETE FROM cart WHERE user_id=?",(user_id,)); commit()
    invoice=build_order_invoice(order_code, include_address=True)
    support_id=get_support_id(); keyboard=[]
    if support_id: keyboard.append([InlineKeyboardButton("💬 پشتیبانی سفارشات",url=f"tg://user?id={support_id}")])
    await update.message.reply_text(invoice,parse_mode="HTML",reply_markup=InlineKeyboardMarkup(keyboard) if keyboard else None)
    await update.message.reply_text(f"✅ سفارش شما با شناسه <b>{order_code}</b> با مشخصات فوق برای پشتیبانی ارسال شد.\n\nجهت دریافت اطلاعات پرداخت دکمه «پشتیبانی سفارشات» را فشار دهید.",parse_mode="HTML")
    await notify_new_order(context,order_code)


def get_or_create_customer(user_id, username, full_name, phone, province_city, address_postcode, notes):
    cursor.execute("SELECT customer_code FROM customers WHERE telegram_user_id=?",(user_id,)); row=cursor.fetchone()
    if row:
        code=row[0]
        cursor.execute("UPDATE customers SET telegram_username=?,full_name=?,phone=?,province_city=?,address_postcode=?,notes=? WHERE telegram_user_id=?",(username,full_name,phone,province_city,address_postcode,notes,user_id))
        commit(); return code
    code=generate_customer_code()
    cursor.execute("INSERT INTO customers(customer_code,telegram_user_id,telegram_username,full_name,phone,province_city,address_postcode,notes,created_at) VALUES(?,?,?,?,?,?,?,?,?)",(code,user_id,username,full_name,phone,province_city,address_postcode,notes,datetime.datetime.now().isoformat()))
    commit(); return code


# ============================================================
# ORDER DISPLAY / NOTIFICATIONS
# ============================================================

def build_order_invoice(order_code, include_address=True):
    cursor.execute("SELECT * FROM orders WHERE order_code=?",(order_code,)); order=cursor.fetchone()
    if not order: return "❌ سفارش پیدا نشد."
    cursor.execute("SELECT * FROM order_items WHERE order_code=? ORDER BY id",(order_code,)); items=cursor.fetchall()
    text=f"🧾 <b>پیش‌نمایش فاکتور خرید</b>\n\n🆔 شناسه خرید: <b>{order['order_code']}</b>\n👤 شناسه مشتری: <b>{order['customer_code']}</b>\n\n<b>اقلام:</b>\n"
    for i,item in enumerate(items,1):
        text += f"{i}. کد {item['product_code']} — {html.escape(item['product_name'])}\nتعداد: {item['quantity']} | مبلغ: {item['subtotal']:,} ریال\n"
    text += f"\n💵 جمع کل: <b>{order['total_amount']:,} ریال</b>\n📌 وضعیت سفارش: <b>{format_status(order['status'])}</b>\n"
    if include_address:
        text += f"\n👤 نام: {html.escape(order['full_name'])}\n📞 تماس: {order['phone']}\n🌍 استان/شهرستان: {html.escape(order['province_city'])}\n🏠 آدرس: {html.escape(order['address_postcode'])}\n📝 توضیحات: {html.escape(order['notes'])}\n"
    return text


def build_new_order_message(order_code):
    cursor.execute("SELECT * FROM orders WHERE order_code=?",(order_code,)); order=cursor.fetchone()
    cursor.execute("SELECT * FROM order_items WHERE order_code=? ORDER BY id",(order_code,)); items=cursor.fetchall()
    cursor.execute("SELECT telegram_username,telegram_user_id FROM customers WHERE customer_code=?",(order['customer_code'],)); customer=cursor.fetchone()
    username=f"@{customer[0]}" if customer and customer[0] else "ندارد"
    tg_id=customer[1] if customer else order['customer_user_id']
    text=f"🆕 <b>سفارش جدید</b>\n\n🆔 شناسه سفارش: <b>{order_code}</b>\n👤 کدمشتری: <b>{order['customer_code']}</b>\n🔗 Username: {html.escape(username)}\n🆔 ID مشتری: <b>{tg_id}</b>\n\n<b>اقلام:</b>\n"
    for i,item in enumerate(items,1):
        text += f"{i}. {item['product_code']} — {html.escape(item['product_name'])} | تعداد: {item['quantity']} | قیمت: {item['unit_price']:,} | جمع: {item['subtotal']:,}\n"
    text += f"\n💵 جمع کل: <b>{order['total_amount']:,} ریال</b>\n\n👤 نام: {html.escape(order['full_name'])}\n📞 تماس: {order['phone']}\n🌍 استان/شهرستان: {html.escape(order['province_city'])}\n🏠 آدرس: {html.escape(order['address_postcode'])}\n📝 توضیحات: {html.escape(order['notes'])}"
    return text


async def notify_new_order(context, order_code):
    text=build_new_order_message(order_code)
    cursor.execute("SELECT customer_user_id FROM orders WHERE order_code=?",(order_code,))
    order=cursor.fetchone()
    keyboard=[]
    if order and order[0]:
        keyboard.append([InlineKeyboardButton(f"💬 تماس با مشتری {order[0]}",url=f"tg://user?id={order[0]}")])
    keyboard.append([
        InlineKeyboardButton("✅ تایید پرداخت / سفارش",callback_data=f"order_approve_{order_code}"),
        InlineKeyboardButton("❌ رد سفارش",callback_data=f"order_reject_{order_code}")
    ])
    recipients=[]
    owner_id=get_shop_owner_id()
    if owner_id: recipients.append(owner_id)
    recipients += get_order_admin_ids()
    for user_id in set(recipients):
        try: await context.bot.send_message(chat_id=user_id,text=text,parse_mode="HTML",reply_markup=InlineKeyboardMarkup(keyboard))
        except Exception as exc: print("ORDER NOTIFY ERROR:",exc)


async def order_approve(update, context):
    query=update.callback_query; await safe_answer(query)
    order_code=query.data.replace("order_approve_","",1); actor=query.from_user.id
    if not can_manage_orders(actor):
        await query.message.reply_text("⛔ شما اجازه مدیریت سفارش را ندارید."); return
    cursor.execute("SELECT status,customer_user_id FROM orders WHERE order_code=?",(order_code,)); order=cursor.fetchone()
    if not order: return
    if order[0] not in ("pending", "payment_submitted"):
        await query.message.reply_text("⚠️ این سفارش قبلاً تعیین تکلیف شده است."); return
    cursor.execute("UPDATE orders SET status='approved',approved_by=?,approved_at=? WHERE order_code=?",(actor,datetime.datetime.now().isoformat(),order_code)); commit()
    await query.message.reply_text(f"✅ سفارش {order_code} تایید شد.")
    try:
        cursor.execute("SELECT customer_code FROM orders WHERE order_code=?",(order_code,))
        customer_row=cursor.fetchone()
        customer_code=customer_row[0] if customer_row else "-"
        await context.bot.send_message(
            chat_id=order[1],
            text=(
                f"🌷 پرداخت سفارش <b>{order_code}</b> تایید شد.\n\n"
                "📦 <b>مراحل دریافت کد رهگیری پستی</b>\n"
                "۱. از طریق دکمه زیر صفحه فروشگاه در اینستاگرام را دنبال کنید.\n"
                "۲. شناسه سفارش و شناسه مشتری را در دایرکت اینستاگرام ارسال کنید.\n\n"
                f"شناسه سفارش: <b>{order_code}</b>\n"
                f"شناسه مشتری: <b>{customer_code}</b>"
            ),
            parse_mode="HTML",
            reply_markup=InlineKeyboardMarkup([
                [InlineKeyboardButton("📸 اینستاگرام صبورا",url=INSTAGRAM_URL)],
                [InlineKeyboardButton("🔎 پیگیری سفارش",callback_data=f"order_follow_{order_code}")]
            ])
        )
    except Exception as exc: print(exc)
    await notify_inventory_after_approval(context,order_code)


async def order_reject(update, context):
    query=update.callback_query; await safe_answer(query)
    order_code=query.data.replace("order_reject_","",1); actor=query.from_user.id
    if not can_manage_orders(actor): return
    cursor.execute("SELECT status,customer_user_id FROM orders WHERE order_code=?",(order_code,)); order=cursor.fetchone()
    if not order or order[0] not in ("pending", "payment_submitted"): return
    cursor.execute("UPDATE orders SET status='rejected',rejected_by=?,rejected_at=? WHERE order_code=?",(actor,datetime.datetime.now().isoformat(),order_code)); commit()
    await query.message.reply_text(f"❌ سفارش {order_code} رد شد.")
    try: await context.bot.send_message(chat_id=order[1],text=f"❌ خرید شما با شناسه <b>{order_code}</b> لغو شد.",parse_mode="HTML")
    except Exception as exc: print(exc)


async def notify_inventory_after_approval(context,order_code):
    cursor.execute("SELECT customer_code,customer_user_id FROM orders WHERE order_code=?",(order_code,)); order=cursor.fetchone()
    cursor.execute("SELECT full_name,phone,province_city,address_postcode,notes FROM orders WHERE order_code=?",(order_code,)); buyer=cursor.fetchone()
    cursor.execute("SELECT product_code,product_name,quantity FROM order_items WHERE order_code=? ORDER BY id",(order_code,)); items=cursor.fetchall()
    text=(
        f"📦 <b>سفارش تاییدشده برای موجودی</b>\n\n"
        f"🆔 شناسه سفارش: <b>{order_code}</b>\n"
        f"👤 شناسه مشتری: <b>{order[0]}</b>\n"
        f"🆔 Telegram ID: <b>{order[1]}</b>\n\n"
        f"👤 گیرنده: <b>{html.escape(buyer[0])}</b>\n"
        f"📞 تلفن: {html.escape(buyer[1])}\n"
        f"🌍 استان/شهرستان: {html.escape(buyer[2])}\n"
        f"🏠 آدرس: {html.escape(buyer[3])}\n"
        f"📝 توضیحات: {html.escape(buyer[4])}\n\n"
        "<b>اقلام خریداری‌شده:</b>\n"
    )
    for item in items:
        text += f"🛍️ {html.escape(item[1])} | کد کالا: <b>{item[0]}</b> | تعداد: {item[2]}\n"
    keyboard=[[InlineKeyboardButton("📮 ثبت کد رهگیری پستی",callback_data=f"tracking_start_{order_code}"),InlineKeyboardButton("🔎 جستجو سفارش",callback_data="inventory_search")]]
    recipients=[]; owner_id=get_shop_owner_id()
    if owner_id: recipients.append(owner_id)
    recipients += get_inventory_admin_ids()
    for uid in set(recipients):
        try: await context.bot.send_message(chat_id=uid,text=text,parse_mode="HTML",reply_markup=InlineKeyboardMarkup(keyboard))
        except Exception as exc: print(exc)


# ============================================================
# ORDER / INVENTORY / CUSTOMER MENUS
# ============================================================

async def shop_owner_orders(update,context):
    query=update.callback_query; await safe_answer(query)
    if not is_owner(query.from_user.id): return
    keyboard=[[InlineKeyboardButton("📊 گزارش سفارش‌ها",callback_data="order_report")]]
    await query.message.reply_text("🧾 مدیریت سفارش‌ها",reply_markup=InlineKeyboardMarkup(keyboard))


async def admin_orders(update,context):
    query=update.callback_query; await safe_answer(query)
    if not has_admin_permission(query.from_user.id,"orders"):
        await query.message.reply_text("⛔ شما اجازه مدیریت سفارش‌ها را ندارید."); return
    await query.message.reply_text("🧾 پیام سفارش‌های جدید برای شما ارسال می‌شود.\n\nگزارش سفارش‌ها مخصوص Shop Owner است.")


async def shop_owner_inventory(update,context):
    query=update.callback_query; await safe_answer(query)
    if not is_owner(query.from_user.id): return
    keyboard=[[InlineKeyboardButton("📦 تنظیم موجودی محصول",callback_data="stock_adjust")],[InlineKeyboardButton("📮 ثبت کد رهگیری پستی",callback_data="tracking_start_manual")],[InlineKeyboardButton("🔎 جستجو سفارش",callback_data="inventory_search")]]
    await query.message.reply_text("📦 مدیریت موجودی",reply_markup=InlineKeyboardMarkup(keyboard))


async def admin_inventory(update,context):
    query=update.callback_query; await safe_answer(query)
    if not has_admin_permission(query.from_user.id,"inventory"):
        await query.message.reply_text("⛔ شما اجازه مدیریت موجودی را ندارید."); return
    keyboard=[[InlineKeyboardButton("📦 تنظیم موجودی محصول",callback_data="stock_adjust")],[InlineKeyboardButton("📮 ثبت کد رهگیری پستی",callback_data="tracking_start_manual")],[InlineKeyboardButton("🔎 جستجو سفارش",callback_data="inventory_search")]]
    await query.message.reply_text("📦 مدیریت موجودی",reply_markup=InlineKeyboardMarkup(keyboard))


async def shop_owner_customers(update,context):
    query=update.callback_query; await safe_answer(query)
    if not is_owner(query.from_user.id): return
    await query.message.reply_text("👥 مدیریت مشتریان",reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("📊 گزارش مشتری",callback_data="customer_report")]]))


async def admin_customers(update,context):
    query=update.callback_query; await safe_answer(query)
    if not has_admin_permission(query.from_user.id,"customers"):
        await query.message.reply_text("⛔ شما اجازه مدیریت مشتریان را ندارید."); return
    await query.message.reply_text("👥 مدیریت مشتریان\n\nگزارش مشتری از این بخش در دسترس است.",reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("📊 گزارش مشتری",callback_data="customer_report")]]))


async def order_follow(update,context):
    query=update.callback_query; await safe_answer(query)
    code=query.data.replace("order_follow_","",1)
    cursor.execute("SELECT status FROM orders WHERE order_code=?",(code,)); row=cursor.fetchone()
    if not row: return
    shop_id=get_shop_owner_id(); inv_admin=get_first_inventory_admin_id(); keyboard=[]
    if shop_id: keyboard.append([InlineKeyboardButton("👑 مدیر فروشگاه",url=f"tg://user?id={shop_id}")])
    if inv_admin: keyboard.append([InlineKeyboardButton("📦 مدیر رهگیری",url=f"tg://user?id={inv_admin}")])
    await query.message.reply_text(f"🔎 پیگیری سفارش {code}\n\nوضعیت: <b>{format_status(row[0])}</b>",parse_mode="HTML",reply_markup=InlineKeyboardMarkup(keyboard) if keyboard else None)


# ============================================================
# TRACKING FLOW
# ============================================================

async def tracking_start(update,context):
    query=update.callback_query; await safe_answer(query)
    if not can_manage_inventory(query.from_user.id): return
    context.user_data["tracking_order_hint"] = None if query.data.endswith("manual") else query.data.replace("tracking_start_", "",1)
    context.user_data["tracking_step"]="tracking_code"
    await query.message.reply_text("📮 ثبت کد رهگیری پستی\n\nکد رهگیری پست را وارد کنید:")


async def search_order_start(update,context):
    query=update.callback_query; await safe_answer(query)
    if not can_manage_inventory(query.from_user.id): return
    context.user_data["search_order_step"]="order_code"
    await query.message.reply_text("🔎 جستجو سفارش\n\nلطفاً شناسه سفارش را وارد کنید:")


async def handle_staff_text(update,context):
    text=(update.message.text or "").strip(); user_id=update.effective_user.id
    if not text: return False
    if context.user_data.get("tracking_step"):
        if not can_manage_inventory(user_id): return False
        step=context.user_data["tracking_step"]
        if step=="tracking_code":
            context.user_data["tracking_code_value"]=text; context.user_data["tracking_step"]="customer_code"
            await update.message.reply_text("👤 شناسه مشتری را وارد کنید:")
        elif step=="customer_code":
            context.user_data["tracking_customer_code"]=text; context.user_data["tracking_step"]="order_code"
            await update.message.reply_text("🧾 شناسه خرید / سفارش را وارد کنید:")
        elif step=="order_code":
            code=text; hint=context.user_data.get("tracking_order_hint")
            if hint: code=hint
            context.user_data.pop("tracking_step",None)
            await save_tracking(update,context,code)
        return True
    if context.user_data.get("search_order_step"):
        if not can_manage_inventory(user_id): return False
        context.user_data.pop("search_order_step",None)
        await send_order_search_result(update,context,text)
        return True
    return False


async def save_tracking(update,context,order_code):
    tracking=context.user_data.pop("tracking_code_value",""); customer_code=context.user_data.pop("tracking_customer_code","")
    cursor.execute("SELECT customer_user_id,customer_code FROM orders WHERE order_code=?",(order_code,)); row=cursor.fetchone()
    if not row:
        await update.message.reply_text("❌ سفارش پیدا نشد."); return
    if customer_code and row[1] != customer_code:
        await update.message.reply_text("❌ شناسه مشتری با سفارش تطابق ندارد."); return
    cursor.execute("UPDATE orders SET tracking_code=?,status='shipped' WHERE order_code=?",(tracking,order_code)); commit()
    try:
        await context.bot.send_message(chat_id=row[0],text=f"📦 سفارش شما با شماره <b>{order_code}</b>\nبا کد رهگیری پستی <b>{html.escape(tracking)}</b>\nاز فروشگاه سابورا ارسال شد.",parse_mode="HTML")
    except Exception as exc: print(exc)
    await update.message.reply_text("✅ کد رهگیری ثبت شد و پیام برای مشتری ارسال گردید.")


async def send_order_search_result(update,context,order_code):
    cursor.execute("SELECT * FROM orders WHERE order_code=?",(order_code,)); order=cursor.fetchone()
    if not order:
        await update.message.reply_text("❌ سفارش پیدا نشد."); return
    text=build_order_invoice(order_code,True)+f"\n📌 وضعیت: <b>{format_status(order['status'])}</b>\n📮 کد رهگیری: <b>{html.escape(order['tracking_code'] or 'ثبت نشده')}</b>"
    await update.message.reply_text(text,parse_mode="HTML")


# ============================================================
# STOCK MANAGEMENT
# ============================================================

async def stock_adjust_start(update, context):
    query=update.callback_query
    await safe_answer(query)
    if not can_manage_inventory(query.from_user.id): return
    context.user_data["stock_step"]="product"
    await query.message.reply_text("📦 مدیریت موجودی\n\nکد محصول را وارد کنید:")


async def handle_stock_text(update, context):
    step=context.user_data.get("stock_step")
    if not step or not can_manage_inventory(update.effective_user.id):
        return False
    text=(update.message.text or "").strip()
    if step=="product":
        cursor.execute("SELECT name,stock FROM products WHERE code=?",(text,))
        row=cursor.fetchone()
        if not row:
            await update.message.reply_text("❌ محصول پیدا نشد."); return True
        context.user_data["stock_product"]=text
        context.user_data["stock_step"]="quantity"
        await update.message.reply_text(f"📦 {row[0]}\nموجودی فعلی: {row[1] or 0}\n\nتعداد جدید را وارد کنید:")
        return True
    if step=="quantity":
        try: qty=int(text)
        except ValueError:
            await update.message.reply_text("❌ عدد نامعتبر است."); return True
        if qty<0:
            await update.message.reply_text("❌ موجودی منفی مجاز نیست."); return True
        code=context.user_data.pop("stock_product")
        context.user_data.pop("stock_step",None)
        cursor.execute("UPDATE products SET stock=? WHERE code=?",(qty,code))
        commit()
        await update.message.reply_text(f"✅ موجودی {code} روی {qty} عدد تنظیم شد.")
        return True
    return False


# ============================================================
# REPORTS
# ============================================================

def build_order_report_text(start_date,end_date):
    cursor.execute("SELECT COUNT(*) FROM orders WHERE date(created_at)>=? AND date(created_at)<=?",(start_date,end_date)); count=cursor.fetchone()[0]
    cursor.execute("""
        SELECT product_code, product_name, unit_price, SUM(quantity) qty, SUM(subtotal) total
        FROM order_items oi JOIN orders o ON o.order_code=oi.order_code
        WHERE date(o.created_at)>=? AND date(o.created_at)<=? AND o.status IN ('approved','shipped')
        GROUP BY product_code,product_name,unit_price ORDER BY product_name
    """,(start_date,end_date)); items=cursor.fetchall()
    cursor.execute("SELECT COALESCE(SUM(total_amount),0) FROM orders WHERE date(created_at)>=? AND date(created_at)<=? AND status IN ('approved','shipped')",(start_date,end_date)); total=cursor.fetchone()[0]
    text=f"گزارش سفارش‌ها\n\nاز {start_date} تا {end_date}\n\nتعداد سفارش‌ها: {count}\n\nمحصولات فروخته‌شده:\n"
    for item in items: text += f"{item[0]} | {item[1]} | تعداد {item[3]} | قیمت {item[2]:,} | جمع {item[4]:,}\n"
    text += f"\nجمع کل مبلغ فروش: {total:,} ریال"
    return text


async def order_report(update,context):
    query=update.callback_query; await safe_answer(query)
    if not is_owner(query.from_user.id): return
    context.user_data["report_step"]="start_date"
    await query.message.reply_text("📊 گزارش سفارش‌ها\n\nاز تاریخ (YYYY-MM-DD) وارد کنید:")


async def customer_report(update,context):
    query=update.callback_query; await safe_answer(query)
    if not can_manage_customers(query.from_user.id): return
    keyboard=[[InlineKeyboardButton("📊 Excel",callback_data="customer_report_excel"),InlineKeyboardButton("📄 PDF",callback_data="customer_report_pdf")]]
    await query.message.reply_text("👥 گزارش مشتری\n\nخروجی را انتخاب کنید:",reply_markup=InlineKeyboardMarkup(keyboard))


async def handle_report_text(update,context):
    step=context.user_data.get("report_step")
    if not step: return False
    text=(update.message.text or "").strip()
    if step=="start_date":
        try: datetime.datetime.strptime(text,"%Y-%m-%d")
        except ValueError: await update.message.reply_text("❌ تاریخ نامعتبر است."); return True
        context.user_data["report_start"]=text; context.user_data["report_step"]="end_date"
        await update.message.reply_text("تا تاریخ (YYYY-MM-DD) وارد کنید:"); return True
    if step=="end_date":
        try: datetime.datetime.strptime(text,"%Y-%m-%d")
        except ValueError: await update.message.reply_text("❌ تاریخ نامعتبر است."); return True
        start=context.user_data.pop("report_start"); context.user_data.pop("report_step",None)
        await send_order_report_pdf(update,context,start,text); return True
    return False


async def send_order_report_pdf(update,context,start_date,end_date):
    from reportlab.platypus import SimpleDocTemplate, Table, TableStyle, Paragraph, Spacer
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4, landscape
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont

    bio=io.BytesIO()
    font_path=None
    for path in [
        "/system/fonts/NotoNaskhArabic-Regular.ttf",
        "/system/fonts/NotoSansArabic-Regular.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    ]:
        if os.path.exists(path):
            font_path=path
            break
    if not font_path:
        await update.message.reply_text("⚠️ فونت مناسب PDF روی دستگاه پیدا نشد. گزارش Excel همچنان قابل استفاده است.")
        return
    try:
        pdfmetrics.registerFont(TTFont("SaborFont",font_path))
    except Exception:
        pass
    try:
        import arabic_reshaper
        from bidi.algorithm import get_display
        def fa(x): return get_display(arabic_reshaper.reshape(str(x)))
    except Exception:
        def fa(x): return str(x)

    cursor.execute("""
        SELECT order_code,customer_code,full_name,phone,province_city,total_amount,status,tracking_code
        FROM orders WHERE date(created_at)>=? AND date(created_at)<=? ORDER BY id ASC
    """,(start_date,end_date))
    rows=cursor.fetchall()
    doc=SimpleDocTemplate(bio,pagesize=landscape(A4),rightMargin=15,leftMargin=15,topMargin=20,bottomMargin=20)
    style=ParagraphStyle("fa",fontName="SaborFont",fontSize=7,leading=9,alignment=2)
    data=[[fa("ردیف"),fa("شناسه سفارش"),fa("کد مشتری"),fa("نام و نام خانوادگی"),fa("تلفن"),fa("استان/شهرستان"),fa("مبلغ (ریال)"),fa("وضعیت"),fa("کد رهگیری")]]
    for i,r in enumerate(rows,1):
        data.append([str(i),r[0],r[1],Paragraph(fa(r[2]),style),r[3],Paragraph(fa(r[4]),style),f"{r[5]:,}",Paragraph(fa(format_status(r[6])),style),r[7] or "-"])
    table=Table(data,repeatRows=1,colWidths=[30,65,60,105,70,90,80,90,90])
    table.setStyle(TableStyle([
        ("FONTNAME",(0,0),(-1,-1),"SaborFont"),("FONTSIZE",(0,0),(-1,-1),7),
        ("GRID",(0,0),(-1,-1),0.5,colors.grey),("BACKGROUND",(0,0),(-1,0),colors.lightgrey),
        ("ALIGN",(0,0),(-1,-1),"CENTER"),("VALIGN",(0,0),(-1,-1),"MIDDLE")
    ]))
    title=Paragraph(fa(f"گزارش سفارش‌ها | از {start_date} تا {end_date}"),
                    ParagraphStyle("title",fontName="SaborFont",fontSize=12,leading=15,alignment=2))
    doc.build([title,Spacer(1,8),table])
    bio.seek(0)
    await context.bot.send_document(chat_id=update.effective_user.id,document=bio,filename=f"order_report_{start_date}_{end_date}.pdf")


async def customer_report_export(update,context,fmt):
    query=update.callback_query; await safe_answer(query)
    if not can_manage_customers(query.from_user.id): return
    cursor.execute("SELECT customer_code,telegram_username,telegram_user_id,full_name,phone,province_city,address_postcode FROM customers ORDER BY id ASC")
    rows=cursor.fetchall()
    if fmt=="excel":
        from openpyxl import Workbook
        wb=Workbook(); ws=wb.active; ws.title="Customers"
        ws.append(["شناسه مشتری","Username","Telegram ID","نام","تلفن","استان/شهرستان","آدرس","سابقه خرید"])
        for row in rows:
            cursor.execute("SELECT COUNT(*) FROM orders WHERE customer_code=? AND status IN ('approved','shipped')",(row[0],)); history=cursor.fetchone()[0]
            ws.append(list(row)+[history])
        bio=io.BytesIO(); wb.save(bio); bio.seek(0)
        await query.message.reply_document(document=bio,filename="customer_report.xlsx")
    else:
        from reportlab.platypus import SimpleDocTemplate, Table, TableStyle, Paragraph
        from reportlab.lib import colors
        from reportlab.lib.pagesizes import A4, landscape
        from reportlab.lib.styles import ParagraphStyle
        from reportlab.pdfbase import pdfmetrics
        from reportlab.pdfbase.ttfonts import TTFont
        bio=io.BytesIO()
        font_path=None
        for path in ["/system/fonts/NotoNaskhArabic-Regular.ttf","/system/fonts/NotoSansArabic-Regular.ttf","/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"]:
            if os.path.exists(path):
                font_path=path; break
        if not font_path:
            await query.message.reply_text("⚠️ فونت مناسب PDF روی دستگاه پیدا نشد."); return
        try: pdfmetrics.registerFont(TTFont("SaborFont2",font_path))
        except Exception: pass
        try:
            import arabic_reshaper
            from bidi.algorithm import get_display
            def fa(x): return get_display(arabic_reshaper.reshape(str(x)))
        except Exception:
            def fa(x): return str(x)
        style=ParagraphStyle("fa2",fontName="SaborFont2",fontSize=7,leading=9,alignment=2)
        data=[[fa("ردیف"),fa("کد مشتری"),fa("Username"),fa("Telegram ID"),fa("نام و نام خانوادگی"),fa("تلفن"),fa("استان/شهرستان"),fa("آدرس"),fa("سابقه خرید")]]
        for i,row in enumerate(rows,1):
            cursor.execute("SELECT COUNT(*) FROM orders WHERE customer_code=? AND status IN ('approved','shipped')",(row[0],))
            history=cursor.fetchone()[0]
            data.append([str(i),row[0],row[1] or "-",str(row[2]),Paragraph(fa(row[3]),style),row[4] or "-",Paragraph(fa(row[5]),style),Paragraph(fa(row[6]),style),str(history)])
        doc=SimpleDocTemplate(bio,pagesize=landscape(A4),rightMargin=10,leftMargin=10,topMargin=15,bottomMargin=15)
        table=Table(data,repeatRows=1)
        table.setStyle(TableStyle([
            ("FONTNAME",(0,0),(-1,-1),"SaborFont2"),("FONTSIZE",(0,0),(-1,-1),7),
            ("GRID",(0,0),(-1,-1),0.5,colors.grey),("BACKGROUND",(0,0),(-1,0),colors.lightgrey),
            ("ALIGN",(0,0),(-1,-1),"CENTER"),("VALIGN",(0,0),(-1,-1),"MIDDLE")
        ]))
        doc.build([table]); bio.seek(0)
        await query.message.reply_document(document=bio,filename="customer_report.pdf")



# ============================================================
# SECTION ROUTERS
# ============================================================

async def admin_inventory_router(update,context):
    query=update.callback_query
    await admin_inventory(update,context)


# ============================================================
# CALLBACK HANDLER
# ============================================================

async def callback_handler(update,context):
    data=update.callback_query.data or ""
    query=update.callback_query
    direct={
        "owner_set_shop":owner_set_shop,
        "owner_manage_shop_owner":owner_manage_shop_owner,
        "owner_subscription":owner_subscription,
        "subscription_unlimited":subscription_unlimited,
        "subscription_limited":subscription_limited,
        "subscription_ems":subscription_ems,
        "owner_system_settings":owner_system_settings,
        "owner_reset_shop":owner_reset_shop,
        "cancel_reset_shop":cancel_reset_shop,
        "confirm_reset_shop":confirm_reset_shop,
        "shop_owner_support":shop_owner_support,
        "bank_account_panel":bank_account_panel,
        "bank_edit":bank_edit,
        "online_payment_settings":online_payment_settings,
        "online_payment_edit":online_payment_edit,
        "online_payment_disable":online_payment_disable,
        "support_select_owner":support_select_owner,
        "support_select_admin":support_select_admin,
        "shop_owner_manage_admins":shop_owner_manage_admins,
        "shop_owner_add_admin":shop_owner_add_admin,
        "shop_owner_admin_list":shop_owner_admin_list,
        "shop_owner_remove_admin":shop_owner_remove_admin,
        "cancel_remove_admin":cancel_remove_admin,
        "shop_owner_admin_permissions":shop_owner_admin_permissions,
        "shop_owner_products":shop_owner_products,
        "admin_products":admin_products,
        "product_add":product_add,
        "product_discount_yes":product_discount_yes,
        "product_discount_no":product_discount_no,
        "private_cart_view":show_cart_callback,
        "inventory_search":search_order_start,
        "order_report":order_report,
        "customer_report":customer_report,
        "customer_report_excel":lambda u,c: customer_report_export(u,c,"excel"),
        "customer_report_pdf":lambda u,c: customer_report_export(u,c,"pdf"),
        "checkout_confirm":checkout_confirm,
    }
    if data in direct:
        await direct[data](update,context); return
    if data.startswith("payment_info_"): await payment_info(update,context); return
    if data.startswith("receipt_start_"): await receipt_start(update,context); return
    if data.startswith("payment_approve_"): await payment_approve(update,context); return
    if data=="stock_adjust": await stock_adjust_start(update,context); return
    if data.startswith("support_select_admin_"): await set_support_admin(update,context); return
    if data.startswith("remove_admin_"): await remove_admin_confirm(update,context); return
    if data.startswith("confirm_remove_admin_"): await confirm_remove_admin(update,context); return
    if data.startswith("select_permission_admin_"): await select_permission_admin(update,context); return
    if data.startswith("toggle_permission_"): await toggle_admin_permission(update,context); return
    if data.startswith("private_cart_add_"): await private_cart_add(update,context); return
    if data.startswith("cart_add_"):
        await add_product_to_cart(update,context,data.replace("cart_add_","",1)); return
    if data.startswith("cart_plus_"): await cart_plus(update,context); return
    if data.startswith("cart_minus_"): await cart_minus(update,context); return
    if data.startswith("cart_delete_"): await cart_delete(update,context); return
    if data.startswith("tracking_start_"): await tracking_start(update,context); return
    if data.startswith("order_approve_"): await order_approve(update,context); return
    if data.startswith("order_reject_"): await order_reject(update,context); return
    if data.startswith("order_follow_"): await order_follow(update,context); return
    if data=="shop_owner_orders": await shop_owner_orders(update,context); return
    if data=="admin_orders": await admin_orders(update,context); return
    if data=="shop_owner_inventory": await shop_owner_inventory(update,context); return
    if data=="admin_inventory": await admin_inventory(update,context); return
    if data=="shop_owner_customers": await shop_owner_customers(update,context); return
    if data=="admin_customers": await admin_customers(update,context); return
    await safe_answer(query,"⚠️ این گزینه هنوز فعال نشده است.")


# ============================================================
# TEXT ROUTER
# ============================================================

async def text_router(update,context):
    if await handle_checkout_text(update,context): return
    if await handle_payment_settings_text(update,context): return
    if await save_bank_account(update,context): return
    if await handle_stock_text(update,context): return
    if await handle_staff_text(update,context): return
    if await handle_report_text(update,context): return
    if await reply_keyboard_router(update,context): return
    await product_text_router(update,context)


# ============================================================
# MAIN
# ============================================================

def main():
    if not BOT_TOKEN:
        raise RuntimeError("BOT_TOKEN را در Settings وارد کنید.")
    app=Application.builder().token(BOT_TOKEN).build()
    app.add_handler(CommandHandler("start",start))
    app.add_handler(CommandHandler("owner",owner_panel))
    app.add_handler(CommandHandler("shopowner",shop_owner_command))
    app.add_handler(CommandHandler("admin",admin_panel))
    app.add_handler(MessageHandler(filters.PHOTO & ~filters.COMMAND,product_photo_router))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND,text_router))
    app.add_handler(CallbackQueryHandler(callback_handler))
    print("Saborashop Bot Started...")
    app.run_polling()


if __name__=="__main__":
    main()
