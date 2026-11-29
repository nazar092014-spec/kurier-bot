
# bot.py - Бот для обліку змін водія
# Встановлення: pip install python-telegram-bot==20.7
# Запуск: python bot.py
# Токен береться з змінної BOT_TOKEN або встав сюди

import sqlite3
from datetime import datetime, date
import os
from telegram import Update, ReplyKeyboardMarkup, InlineKeyboardMarkup, InlineKeyboardButton
from telegram.ext import Application, CommandHandler, MessageHandler, CallbackQueryHandler, ConversationHandler, ContextTypes, filters

TOKEN = os.getenv("BOT_TOKEN")
if not TOKEN:
    raise RuntimeError("BOT_TOKEN не встановлено в Environment Variables на Render!")

# Стани розмови
START_MILEAGE, END_MILEAGE, EARN1, EARN2, NOTE = range(5)

DB = "shifts.db"

def init_db():
    conn = sqlite3.connect(DB)
    c = conn.cursor()
    c.execute("""CREATE TABLE IF NOT EXISTS shifts (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER,
        date TEXT,
        start_mileage REAL,
        end_mileage REAL,
        mileage REAL,
        earn_app1 REAL,
        earn_app2 REAL,
        total_earn REAL,
        note TEXT,
        created_at TEXT
    )""")
    conn.commit()
    conn.close()

init_db()

MAIN_KB = ReplyKeyboardMarkup([
    ["🚕 Почати зміну", "🏁 Закінчити зміну"],
    ["📊 Сьогодні", "📅 Тиждень", "📆 Місяць"],
    ["📋 Всі зміни", "❓ Допомога"]
], resize_keyboard=True)

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        "Привіт! 👋 Я твій бот для обліку змін.\n\n"
        "Що я вмію:\n"
        "🚕 Почати зміну - записати пробіг на старті\n"
        "🏁 Закінчити зміну - записати пробіг в кінці + заробіток з Glovo і Uber\n"
        "📊 Дивитись статистику за день / тиждень / місяць\n\n"
        "Натисни «🚕 Почати зміну»",
        reply_markup=MAIN_KB
    )

async def help_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        "Як користуватись:\n\n"
        "1. Перед виїздом: «🚕 Почати зміну» -> введи пробіг\n"
        "2. Після роботи: «🏁 Закінчити зміну» -> введи пробіг в кінці, заробіток з Glovo, заробіток з Uber\n"
        "3. Бот сам порахує: скільки проїхав, скільки заробив всього, скільки за км\n\n"
        "Команди:\n"
        "/start - старт\n"
        "/today - сьогодні\n"
        "/week - тиждень\n"
        "/month - місяць\n"
        "/cancel - скасувати введення",
        reply_markup=MAIN_KB
    )

# --- ПОЧАТОК ЗМІНИ ---
async def start_shift(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text("Введи пробіг на ПОЧАТКУ зміни (наприклад: 152340):")
    return START_MILEAGE

async def get_start_mileage(update: Update, context: ContextTypes.DEFAULT_TYPE):
    try:
        val = float(update.message.text.replace(",", ".").replace(" ", ""))
    except:
        await update.message.reply_text("Введи тільки число, наприклад 152340")
        return START_MILEAGE
    context.user_data["start_mileage"] = val
    conn = sqlite3.connect(DB)
    c = conn.cursor()
    today = date.today().isoformat()
    # якщо сьогодні вже є незакрита зміна - оновлюємо
    c.execute("SELECT id FROM shifts WHERE user_id=? AND date=? AND end_mileage IS NULL", (update.effective_user.id, today))
    row = c.fetchone()
    if row:
        c.execute("UPDATE shifts SET start_mileage=? WHERE id=?", (val, row[0]))
    else:
        c.execute("INSERT INTO shifts (user_id, date, start_mileage, created_at) VALUES (?,?,?,?)",
                  (update.effective_user.id, today, val, datetime.now().isoformat()))
    conn.commit()
    conn.close()
    await update.message.reply_text(f"✅ Початок записано: {val} км\nГарної зміни! 🚕\n\nВ кінці натисни «🏁 Закінчити зміну»", reply_markup=MAIN_KB)
    return ConversationHandler.END

# --- КІНЕЦЬ ЗМІНИ ---
async def end_shift(update: Update, context: ContextTypes.DEFAULT_TYPE):
    conn = sqlite3.connect(DB)
    c = conn.cursor()
    c.execute("SELECT start_mileage FROM shifts WHERE user_id=? AND date=? AND end_mileage IS NULL ORDER BY id DESC LIMIT 1", (update.effective_user.id, date.today().isoformat()))
    row = c.fetchone()
    conn.close()
    if not row:
        await update.message.reply_text("Спочатку треба почати зміну! Натисни «🚕 Почати зміну»", reply_markup=MAIN_KB)
        return ConversationHandler.END
    context.user_data["start_mileage_db"] = row[0]
    await update.message.reply_text(f"Пробіг на старті був: {row[0]} км\n\nВведи пробіг в КІНЦІ зміни:")
    return END_MILEAGE

async def get_end_mileage(update: Update, context: ContextTypes.DEFAULT_TYPE):
    try:
        val = float(update.message.text.replace(",", ".").replace(" ", ""))
    except:
        await update.message.reply_text("Введи тільки число")
        return END_MILEAGE
    context.user_data["end_mileage"] = val
    await update.message.reply_text("Введи заробіток з Glovo 🟢 (наприклад: 450):")
    return EARN1

async def get_earn1(update: Update, context: ContextTypes.DEFAULT_TYPE):
    try:
        val = float(update.message.text.replace(",", ".").replace(" ", ""))
    except:
        await update.message.reply_text("Введи тільки число, наприклад 450")
        return EARN1
    context.user_data["earn1"] = val
    await update.message.reply_text("Введи заробіток з Uber ⚫ (якщо 0 - напиши 0):")
    return EARN2

async def get_earn2(update: Update, context: ContextTypes.DEFAULT_TYPE):
    try:
        val = float(update.message.text.replace(",", ".").replace(" ", ""))
    except:
        await update.message.reply_text("Введи тільки число")
        return EARN2
    context.user_data["earn2"] = val
    await update.message.reply_text("Додай коментар / нотатку (або натисни /skip щоб пропустити):")
    return NOTE

async def get_note(update: Update, context: ContextTypes.DEFAULT_TYPE):
    note = "" if update.message.text == "/skip" else update.message.text
    return await save_shift(update, context, note)

async def skip_note(update: Update, context: ContextTypes.DEFAULT_TYPE):
    return await save_shift(update, context, "")

async def save_shift(update: Update, context: ContextTypes.DEFAULT_TYPE, note):
    start = context.user_data["start_mileage_db"]
    end = context.user_data["end_mileage"]
    e1 = context.user_data["earn1"]
    e2 = context.user_data["earn2"]
    mileage = round(end - start, 1)
    total = round(e1 + e2, 2)
    per_km = round(total / mileage, 2) if mileage > 0 else 0

    conn = sqlite3.connect(DB)
    c = conn.cursor()
    c.execute("""UPDATE shifts SET end_mileage=?, mileage=?, earn_app1=?, earn_app2=?, total_earn=?, note=?
                 WHERE user_id=? AND date=? AND end_mileage IS NULL""",
              (end, mileage, e1, e2, total, note, update.effective_user.id, date.today().isoformat()))
    conn.commit()
    conn.close()

    await update.message.reply_text(
        f"🏁 Зміну закрито!\n\n"
        f"📅 {date.today().strftime('%d.%m.%Y')}\n"
        f"🛣 Пробіг: {start} -> {end} = {mileage} км\n"
        f"💰 Glovo 🟢: {e1} zł\n"
        f"💰 Uber ⚫: {e2} zł\n"
        f"💵 Всього: {total} zł\n"
        f"📈 За 1 км: {per_km} zł/км\n"
        f"📝 Нотатка: {note or '-'}",
        reply_markup=MAIN_KB
    )
    context.user_data.clear()
    return ConversationHandler.END

async def cancel(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text("Скасовано.", reply_markup=MAIN_KB)
    return ConversationHandler.END

# --- СТАТИСТИКА ---
def get_stats(user_id, where, params):
    conn = sqlite3.connect(DB)
    c = conn.cursor()
    c.execute(f"SELECT COUNT(*), COALESCE(SUM(mileage),0), COALESCE(SUM(earn_app1),0), COALESCE(SUM(earn_app2),0), COALESCE(SUM(total_earn),0) FROM shifts WHERE user_id=? AND end_mileage IS NOT NULL AND {where}", (user_id, *params))
    row = c.fetchone()
    conn.close()
    return row

async def today_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    row = get_stats(update.effective_user.id, "date=?", (date.today().isoformat(),))
    cnt, km, e1, e2, total = row
    if cnt == 0:
        await update.message.reply_text("Сьогодні ще немає закритих змін.", reply_markup=MAIN_KB)
        return
    await update.message.reply_text(f"📊 Сьогодні ({date.today().strftime('%d.%m')}):\n\nЗмін: {cnt}\n🛣 Пробіг: {km} км\n💰 Glovo 🟢: {e1} zł\n💰 Uber ⚫: {e2} zł\n💵 Всього: {total} zł\n📈 За км: {round(total/km,2) if km else 0} zł/км", reply_markup=MAIN_KB)

async def week_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    from datetime import timedelta
    monday = (date.today() - timedelta(days=date.today().weekday())).isoformat()
    row = get_stats(update.effective_user.id, "date>=?", (monday,))
    cnt, km, e1, e2, total = row
    await update.message.reply_text(f"📅 Цей тиждень:\n\nЗмін: {cnt}\n🛣 Пробіг: {km} км\n💰 Glovo 🟢: {e1} zł\n💰 Uber ⚫: {e2} zł\n💵 Всього: {total} zł", reply_markup=MAIN_KB)

async def month_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    first = date.today().replace(day=1).isoformat()
    row = get_stats(update.effective_user.id, "date>=?", (first,))
    cnt, km, e1, e2, total = row
    await update.message.reply_text(f"📆 Цей місяць:\n\nЗмін: {cnt}\n🛣 Пробіг: {km} км\n💰 Glovo 🟢: {e1} zł\n💰 Uber ⚫: {e2} zł\n💵 Всього: {total} zł", reply_markup=MAIN_KB)

async def all_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    conn = sqlite3.connect(DB)
    c = conn.cursor()
    c.execute("SELECT date, start_mileage, end_mileage, mileage, earn_app1, earn_app2, total_earn FROM shifts WHERE user_id=? AND end_mileage IS NOT NULL ORDER BY date DESC LIMIT 15", (update.effective_user.id,))
    rows = c.fetchall()
    conn.close()
    if not rows:
        await update.message.reply_text("Ще немає записів.", reply_markup=MAIN_KB)
        return
    text = "📋 Останні зміни:\n\n"
    for r in rows:
        text += f"{r[0]} | {r[3]} км | {r[4]}+{r[5]} = {r[6]} zł\n"
    await update.message.reply_text(text, reply_markup=MAIN_KB)


# --- Render Web Service fix: маленький веб-сервер ---
from threading import Thread
try:
    from flask import Flask
    app_web = Flask(__name__)
    @app_web.route('/')
    def home():
        return "Bot is running!"
    def run_web():
        import os
        port = int(os.environ.get("PORT", 10000))
        app_web.run(host="0.0.0.0", port=port)
    Thread(target=run_web, daemon=True).start()
except Exception as e:
    print(f"Web server not started: {e}")
# --- кінець фікса ---

def main():
    app = Application.builder().token(TOKEN).build()
    conv = ConversationHandler(
        entry_points=[
            MessageHandler(filters.Regex("^🚕 Почати зміну$"), start_shift),
            MessageHandler(filters.Regex("^🏁 Закінчити зміну$"), end_shift),
        ],
        states={
            START_MILEAGE: [MessageHandler(filters.TEXT & ~filters.COMMAND, get_start_mileage)],
            END_MILEAGE: [MessageHandler(filters.TEXT & ~filters.COMMAND, get_end_mileage)],
            EARN1: [MessageHandler(filters.TEXT & ~filters.COMMAND, get_earn1)],
            EARN2: [MessageHandler(filters.TEXT & ~filters.COMMAND, get_earn2)],
            NOTE: [MessageHandler(filters.TEXT & ~filters.COMMAND, get_note), CommandHandler("skip", skip_note)],
        },
        fallbacks=[CommandHandler("cancel", cancel)],
        allow_reentry=True
    )
    app.add_handler(conv)
    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("help", help_cmd))
    app.add_handler(CommandHandler("today", today_cmd))
    app.add_handler(CommandHandler("week", week_cmd))
    app.add_handler(CommandHandler("month", month_cmd))
    app.add_handler(MessageHandler(filters.Regex("^📊 Сьогодні$"), today_cmd))
    app.add_handler(MessageHandler(filters.Regex("^📅 Тиждень$"), week_cmd))
    app.add_handler(MessageHandler(filters.Regex("^📆 Місяць$"), month_cmd))
    app.add_handler(MessageHandler(filters.Regex("^📋 Всі зміни$"), all_cmd))
    app.add_handler(MessageHandler(filters.Regex("^❓ Допомога$"), help_cmd))
    print("Бот запущено...")
    app.run_polling()

if __name__ == "__main__":
    main()

main()
