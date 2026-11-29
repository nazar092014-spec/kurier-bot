
import os
import sqlite3
from datetime import datetime, date, timedelta
from threading import Thread
from flask import Flask
from telegram import Update, ReplyKeyboardMarkup
from telegram.ext import Application, CommandHandler, MessageHandler, ConversationHandler, ContextTypes, filters

TOKEN = os.getenv("BOT_TOKEN")
if not TOKEN:
    raise RuntimeError("BOT_TOKEN не встановлено!")

DATABASE_URL = os.getenv("DATABASE_URL")

def get_conn():
    if DATABASE_URL:
        try:
            import psycopg2
            return psycopg2.connect(DATABASE_URL, sslmode='require')
        except Exception as e:
            print(f"Postgres failed: {e}, fallback sqlite")
            return sqlite3.connect("shifts.db")
    return sqlite3.connect("shifts.db")

def is_pg(conn):
    return DATABASE_URL is not None and not isinstance(conn, sqlite3.Connection)


def init_db():
    conn = get_conn()
    cur = conn.cursor()
    pg = is_pg(conn)
    try:
        # Спроба перевірити чи є нові колонки - якщо немає, видаляємо стару таблицю
        if pg:
            cur.execute("SELECT column_name FROM information_schema.columns WHERE table_name='shifts'")
            cols = [r[0] for r in cur.fetchall()]
            if cols and 'total_brutto' not in cols:
                print("Old schema detected, dropping shifts table...")
                cur.execute("DROP TABLE IF EXISTS shifts")
                cur.execute("DROP TABLE IF EXISTS payouts")
                conn.commit()
        else:
            # SQLite - перевіряємо колонки
            cur.execute("PRAGMA table_info(shifts)")
            cols = [r[1] for r in cur.fetchall()]
            if cols and 'total_brutto' not in cols:
                print("Old SQLite schema detected, dropping...")
                cur.execute("DROP TABLE IF EXISTS shifts")
                cur.execute("DROP TABLE IF EXISTS payouts")
                conn.commit()
    except Exception as e:
        print(f"Migration check: {e}")

    if pg:
        cur.execute("""
            CREATE TABLE IF NOT EXISTS shifts (
                id SERIAL PRIMARY KEY,
                user_id BIGINT,
                date TEXT,
                start_mileage REAL,
                end_mileage REAL,
                mileage REAL,
                earn_glovo REAL,
                earn_uber REAL,
                total_brutto REAL,
                total_netto REAL,
                zus_percent REAL,
                note TEXT,
                created_at TEXT
            )
        """)
        cur.execute("""
            CREATE TABLE IF NOT EXISTS payouts (
                id SERIAL PRIMARY KEY,
                user_id BIGINT,
                amount REAL,
                period_label TEXT,
                period_start TEXT,
                period_end TEXT,
                created_at TEXT
            )
        """)
    else:
        cur.execute("""
            CREATE TABLE IF NOT EXISTS shifts (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER,
                date TEXT,
                start_mileage REAL,
                end_mileage REAL,
                mileage REAL,
                earn_glovo REAL,
                earn_uber REAL,
                total_brutto REAL,
                total_netto REAL,
                zus_percent REAL,
                note TEXT,
                created_at TEXT
            )
        """)
        cur.execute("""
            CREATE TABLE IF NOT EXISTS payouts (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER,
                amount REAL,
                period_label TEXT,
                period_start TEXT,
                period_end TEXT,
                created_at TEXT
            )
        """)
    conn.commit()
    conn.close()
    print("DB init done - new schema ready")

MAIN_KB = ReplyKeyboardMarkup([
    ["🚕 Почати зміну", "🏁 Закінчити зміну"],
    ["📊 Сьогодні", "📅 Тиждень", "📆 Місяць"],
    ["📋 Всі зміни", "💳 Виплата на карту"],
    ["❓ Допомога"]
], resize_keyboard=True)

START_MILEAGE, END_MILEAGE, EARN_GLOVO, EARN_UBER, NOTE = range(5)
PAYOUT_AMOUNT, PAYOUT_PERIOD = range(5, 7)

ZUS = 0.09

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        "Привіт! 👋 Я твій бот кур'єра Glovo + Uber.\n\n🚕 Почати зміну - пробіг на старті\n🏁 Закінчити - пробіг в кінці + заробіток БРУТО\nБот сам порахує НЕТТО (мінус 9% ЗУС)\n💳 Виплата на карту - запис скільки реально прийшло\n\nПочни з «🚕 Почати зміну»",
        reply_markup=MAIN_KB)

async def help_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        "Як користуватись:\n1. Перед роботою: 🚕 Почати зміну -> пробіг\n2. Після: 🏁 Закінчити -> пробіг кінець, Glovo БРУТО, Uber БРУТО\nБот покаже: Бруто, Мінус 9% ЗУС, Нетто\n3. Коли приходить зарплата на карту: 💳 Виплата на карту -> сума + період\n\nКоманди: /today /week /month /payouts",
        reply_markup=MAIN_KB)

async def start_shift(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text("Введи пробіг на ПОЧАТКУ зміни (наприклад: 152340):")
    return START_MILEAGE

async def get_start_mileage(update: Update, context: ContextTypes.DEFAULT_TYPE):
    try:
        val = float(update.message.text.replace(",", ".").replace(" ", ""))
    except:
        await update.message.reply_text("Тільки число, напр. 152340")
        return START_MILEAGE
    conn = get_conn()
    cur = conn.cursor()
    today = date.today().isoformat()
    ph = "%s" if is_pg(conn) else "?"
    cur.execute(f"SELECT id FROM shifts WHERE user_id={ph} AND date={ph} AND end_mileage IS NULL", (update.effective_user.id, today))
    row = cur.fetchone()
    if row:
        cur.execute(f"UPDATE shifts SET start_mileage={ph} WHERE id={ph}", (val, row[0]))
    else:
        cur.execute(f"INSERT INTO shifts (user_id, date, start_mileage, created_at) VALUES ({ph}, {ph}, {ph}, {ph})", (update.effective_user.id, today, val, datetime.now().isoformat()))
    conn.commit()
    conn.close()
    await update.message.reply_text(f"✅ Старт: {val} км. Гарної зміни! 🚕", reply_markup=MAIN_KB)
    return ConversationHandler.END

async def end_shift(update: Update, context: ContextTypes.DEFAULT_TYPE):
    conn = get_conn()
    cur = conn.cursor()
    ph = "%s" if is_pg(conn) else "?"
    cur.execute(f"SELECT start_mileage FROM shifts WHERE user_id={ph} AND date={ph} AND end_mileage IS NULL ORDER BY id DESC LIMIT 1", (update.effective_user.id, date.today().isoformat()))
    row = cur.fetchone()
    conn.close()
    if not row:
        await update.message.reply_text("Спочатку почни зміну! 🚕", reply_markup=MAIN_KB)
        return ConversationHandler.END
    context.user_data["start_mileage"] = row[0]
    await update.message.reply_text(f"Старт був: {row[0]} км\nВведи пробіг в КІНЦІ:")
    return END_MILEAGE

async def get_end_mileage(update: Update, context: ContextTypes.DEFAULT_TYPE):
    try:
        val = float(update.message.text.replace(",", ".").replace(" ", ""))
    except:
        await update.message.reply_text("Тільки число")
        return END_MILEAGE
    context.user_data["end_mileage"] = val
    await update.message.reply_text("Заробіток Glovo 🟢 БРУТО (напр. 250):")
    return EARN_GLOVO

async def get_earn_glovo(update: Update, context: ContextTypes.DEFAULT_TYPE):
    try:
        val = float(update.message.text.replace(",", ".").replace(" ", ""))
    except:
        await update.message.reply_text("Тільки число")
        return EARN_GLOVO
    context.user_data["earn_glovo"] = val
    await update.message.reply_text("Заробіток Uber ⚫ БРУТО (якщо 0 - пиши 0):")
    return EARN_UBER

async def get_earn_uber(update: Update, context: ContextTypes.DEFAULT_TYPE):
    try:
        val = float(update.message.text.replace(",", ".").replace(" ", ""))
    except:
        await update.message.reply_text("Тільки число")
        return EARN_UBER
    context.user_data["earn_uber"] = val
    await update.message.reply_text("Нотатка (або /skip):")
    return NOTE

async def get_note(update: Update, context: ContextTypes.DEFAULT_TYPE):
    note = "" if update.message.text == "/skip" else update.message.text
    return await save_shift(update, context, note)

async def skip_note(update: Update, context: ContextTypes.DEFAULT_TYPE):
    return await save_shift(update, context, "")

async def save_shift(update: Update, context: ContextTypes.DEFAULT_TYPE, note):
    start = context.user_data["start_mileage"]
    end = context.user_data["end_mileage"]
    e_glovo = context.user_data["earn_glovo"]
    e_uber = context.user_data["earn_uber"]
    mileage = round(end - start, 1)
    brutto = round(e_glovo + e_uber, 2)
    zus_amount = round(brutto * ZUS, 2)
    netto = round(brutto - zus_amount, 2)
    per_km_brutto = round(brutto / mileage, 2) if mileage else 0
    per_km_netto = round(netto / mileage, 2) if mileage else 0

    conn = get_conn()
    cur = conn.cursor()
    ph = "%s" if is_pg(conn) else "?"
    cur.execute(f"UPDATE shifts SET end_mileage={ph}, mileage={ph}, earn_glovo={ph}, earn_uber={ph}, total_brutto={ph}, total_netto={ph}, zus_percent={ph}, note={ph} WHERE user_id={ph} AND date={ph} AND end_mileage IS NULL",
                (end, mileage, e_glovo, e_uber, brutto, netto, ZUS*100, note, update.effective_user.id, date.today().isoformat()))
    conn.commit()
    conn.close()

    await update.message.reply_text(
        f"🏁 Зміну закрито!\n\n📅 {date.today().strftime('%d.%m.%Y')}\n🛣 {start} → {end} = {mileage} км\n\n💰 Glovo 🟢: {e_glovo} zł (бруто)\n💰 Uber ⚫: {e_uber} zł (бруто)\n💵 БРУТО разом: {brutto} zł\n🏛 ЗУС 9%: -{zus_amount} zł\n💳 НЕТТО на руки: {netto} zł\n\n📈 {per_km_brutto} zł/км бруто | {per_km_netto} zł/км нетто\n📝 {note or '-'}",
        reply_markup=MAIN_KB)
    context.user_data.clear()
    return ConversationHandler.END

async def cancel(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text("Скасовано.", reply_markup=MAIN_KB)
    return ConversationHandler.END

def get_stats(user_id, where, params):
    conn = get_conn()
    cur = conn.cursor()
    ph = "%s" if is_pg(conn) else "?"
    where_pg = where.replace("?", ph)
    cur.execute(f"SELECT COUNT(*), COALESCE(SUM(mileage),0), COALESCE(SUM(earn_glovo),0), COALESCE(SUM(earn_uber),0), COALESCE(SUM(total_brutto),0), COALESCE(SUM(total_netto),0) FROM shifts WHERE user_id={ph} AND end_mileage IS NOT NULL AND {where_pg}", (user_id, *params))
    row = cur.fetchone()
    conn.close()
    return row

async def today_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    row = get_stats(update.effective_user.id, "date=?", (date.today().isoformat(),))
    cnt, km, eg, eu, brutto, netto = row
    if cnt == 0:
        await update.message.reply_text("Сьогодні ще немає закритих змін.", reply_markup=MAIN_KB)
        return
    zus = round(brutto*ZUS,2)
    await update.message.reply_text(f"📊 Сьогодні {date.today().strftime('%d.%m')}:\nЗмін: {cnt}\n🛣 {km} км\n💰 Glovo: {eg} zł\n💰 Uber: {eu} zł\n💵 БРУТО: {brutto} zł\n🏛 ЗУС 9%: -{zus} zł\n💳 НЕТТО: {netto} zł\n📈 {round(netto/km,2) if km else 0} zł/км нетто", reply_markup=MAIN_KB)

async def week_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    monday = (date.today() - timedelta(days=date.today().weekday())).isoformat()
    row = get_stats(update.effective_user.id, "date>=?", (monday,))
    cnt, km, eg, eu, brutto, netto = row
    zus = round(brutto*ZUS,2)
    await update.message.reply_text(f"📅 Тиждень:\nЗмін: {cnt}\n🛣 {km} км\n💰 Glovo: {eg} zł | Uber: {eu} zł\n💵 БРУТО: {brutto} zł\n🏛 ЗУС: -{zus} zł\n💳 НЕТТО: {netto} zł", reply_markup=MAIN_KB)

async def month_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    first = date.today().replace(day=1).isoformat()
    row = get_stats(update.effective_user.id, "date>=?", (first,))
    cnt, km, eg, eu, brutto, netto = row
    zus = round(brutto*ZUS,2)
    await update.message.reply_text(f"📆 Місяць:\nЗмін: {cnt}\n🛣 {km} км\n💰 Glovo: {eg} zł | Uber: {eu} zł\n💵 БРУТО: {brutto} zł\n🏛 ЗУС: -{zus} zł\n💳 НЕТТО: {netto} zł", reply_markup=MAIN_KB)

async def all_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    conn = get_conn()
    cur = conn.cursor()
    ph = "%s" if is_pg(conn) else "?"
    cur.execute(f"SELECT date, mileage, earn_glovo, earn_uber, total_brutto, total_netto FROM shifts WHERE user_id={ph} AND end_mileage IS NOT NULL ORDER BY date DESC LIMIT 15", (update.effective_user.id,))
    rows = cur.fetchall()
    conn.close()
    if not rows:
        await update.message.reply_text("Ще немає записів.", reply_markup=MAIN_KB)
        return
    text = "📋 Останні зміни (Бруто / Нетто):\n\n"
    for r in rows:
        text += f"{r[0]} | {r[1]} км | {r[2]}+{r[3]}={r[4]}→{r[5]} zł\n"
    await update.message.reply_text(text, reply_markup=MAIN_KB)

# --- PAYOUTS ---
async def payout_start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text("💳 Скільки прийшло на карту за минулий тиждень? (наприклад: 1245.50):")
    return PAYOUT_AMOUNT

async def payout_amount(update: Update, context: ContextTypes.DEFAULT_TYPE):
    try:
        val = float(update.message.text.replace(",", ".").replace(" ", ""))
    except:
        await update.message.reply_text("Введи тільки число, напр. 1245.50")
        return PAYOUT_AMOUNT
    context.user_data["payout_amount"] = val
    # Автоматично рахуємо минулий тиждень
    today = date.today()
    last_monday = today - timedelta(days=today.weekday()+7)
    last_sunday = last_monday + timedelta(days=6)
    auto_label = f"{last_monday.strftime('%d.%m')}-{last_sunday.strftime('%d.%m')}"
    context.user_data["auto_start"] = last_monday.isoformat()
    context.user_data["auto_end"] = last_sunday.isoformat()
    context.user_data["auto_label"] = auto_label
    await update.message.reply_text(f"За який період це?\nЯ підставив автоматично минулий тиждень: {auto_label}\n\nНапиши період як є (наприклад: 17.11-23.11) або напиши /auto щоб залишити {auto_label}:")
    return PAYOUT_PERIOD

async def payout_period(update: Update, context: ContextTypes.DEFAULT_TYPE):
    text = update.message.text.strip()
    if text == "/auto":
        label = context.user_data["auto_label"]
        p_start = context.user_data["auto_start"]
        p_end = context.user_data["auto_end"]
    else:
        label = text
        # пробуємо розпарсити, якщо не вийде - ставимо авто
        p_start = context.user_data.get("auto_start")
        p_end = context.user_data.get("auto_end")
    
    amount = context.user_data["payout_amount"]
    conn = get_conn()
    cur = conn.cursor()
    ph = "%s" if is_pg(conn) else "?"
    cur.execute(f"INSERT INTO payouts (user_id, amount, period_label, period_start, period_end, created_at) VALUES ({ph}, {ph}, {ph}, {ph}, {ph}, {ph})",
                (update.effective_user.id, amount, label, p_start, p_end, datetime.now().isoformat()))
    conn.commit()
    conn.close()
    await update.message.reply_text(f"✅ Збережено!\n\n💳 Виплата: {amount} zł\n📅 Період: {label}\n\nТепер можеш порівняти скільки нарахував бот БРУТО/НЕТТО і скільки реально прийшло.", reply_markup=MAIN_KB)
    context.user_data.clear()
    return ConversationHandler.END

async def payouts_list(update: Update, context: ContextTypes.DEFAULT_TYPE):
    conn = get_conn()
    cur = conn.cursor()
    ph = "%s" if is_pg(conn) else "?"
    cur.execute(f"SELECT amount, period_label, created_at FROM payouts WHERE user_id={ph} ORDER BY id DESC LIMIT 10", (update.effective_user.id,))
    rows = cur.fetchall()
    conn.close()
    if not rows:
        await update.message.reply_text("Ще немає виплат. Натисни 💳 Виплата на карту", reply_markup=MAIN_KB)
        return
    text = "💳 Останні виплати на карту:\n\n"
    for r in rows:
        text += f"{r[1]} → {r[0]} zł (додано {r[2][:10]})\n"
    await update.message.reply_text(text, reply_markup=MAIN_KB)

async def error_handler(update, context):
    print(f"ERROR: {context.error}")
    import traceback
    traceback.print_exception(type(context.error), context.error, context.error.__traceback__)
    try:
        if update and update.message:
            await update.message.reply_text(f"Сталася помилка: {context.error}. Спробуй ще раз /cancel")
    except:
        pass

def run_bot():
    import asyncio
    asyncio.set_event_loop(asyncio.new_event_loop())
    app = Application.builder().token(TOKEN).build()
    app.add_error_handler(error_handler)

    conv_shift = ConversationHandler(
        entry_points=[MessageHandler(filters.Regex("^🚕 Почати зміну$"), start_shift), MessageHandler(filters.Regex("^🏁 Закінчити зміну$"), end_shift)],
        states={
            START_MILEAGE: [MessageHandler(filters.TEXT & ~filters.COMMAND, get_start_mileage)],
            END_MILEAGE: [MessageHandler(filters.TEXT & ~filters.COMMAND, get_end_mileage)],
            EARN_GLOVO: [MessageHandler(filters.TEXT & ~filters.COMMAND, get_earn_glovo)],
            EARN_UBER: [MessageHandler(filters.TEXT & ~filters.COMMAND, get_earn_uber)],
            NOTE: [MessageHandler(filters.TEXT & ~filters.COMMAND, get_note), CommandHandler("skip", skip_note)],
        },
        fallbacks=[CommandHandler("cancel", cancel)],
        allow_reentry=True
    )

    conv_payout = ConversationHandler(
        entry_points=[MessageHandler(filters.Regex("^💳 Виплата на карту$"), payout_start)],
        states={
            PAYOUT_AMOUNT: [MessageHandler(filters.TEXT & ~filters.COMMAND, payout_amount)],
            PAYOUT_PERIOD: [MessageHandler(filters.TEXT & ~filters.COMMAND, payout_period), CommandHandler("auto", payout_period)],
        },
        fallbacks=[CommandHandler("cancel", cancel)],
        allow_reentry=True
    )

    app.add_handler(conv_shift)
    app.add_handler(conv_payout)
    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("help", help_cmd))
    app.add_handler(CommandHandler("today", today_cmd))
    app.add_handler(CommandHandler("week", week_cmd))
    app.add_handler(CommandHandler("month", month_cmd))
    app.add_handler(CommandHandler("payouts", payouts_list))
    app.add_handler(MessageHandler(filters.Regex("^📊 Сьогодні$"), today_cmd))
    app.add_handler(MessageHandler(filters.Regex("^📅 Тиждень$"), week_cmd))
    app.add_handler(MessageHandler(filters.Regex("^📆 Місяць$"), month_cmd))
    app.add_handler(MessageHandler(filters.Regex("^📋 Всі зміни$"), all_cmd))
    app.add_handler(MessageHandler(filters.Regex("^❓ Допомога$"), help_cmd))

    print("Bot thread started - polling...")
    app.run_polling(stop_signals=None, close_loop=False)

flask_app = Flask(__name__)
@flask_app.route('/')
def home():
    db_type = "Postgres ✅ (вічне збереження)" if DATABASE_URL else "SQLite (тимчасово, пропаде при деплої)"
    return f"Bot is running! Kurier bot live 🚕 | DB: {db_type}"

if __name__ == "__main__":
    Thread(target=run_bot, daemon=True).start()
    port = int(os.environ.get("PORT", 10000))
    print(f"Starting Flask on port {port} | DB: {'Postgres' if DATABASE_URL else 'SQLite'}")
    flask_app.run(host="0.0.0.0", port=port)
