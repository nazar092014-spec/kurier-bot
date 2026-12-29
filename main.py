
import os, sqlite3
from datetime import datetime, date, timedelta
from threading import Thread
from flask import Flask
from telegram import Update, ReplyKeyboardMarkup
from telegram.ext import Application, CommandHandler, MessageHandler, ConversationHandler, ContextTypes, filters

TOKEN=os.getenv("BOT_TOKEN")
if not TOKEN: raise RuntimeError("BOT_TOKEN missing!")
DATABASE_URL=os.getenv("DATABASE_URL")

def get_conn():
    if DATABASE_URL:
        try:
            import psycopg2
            return psycopg2.connect(DATABASE_URL,sslmode='require')
        except: return sqlite3.connect("shifts.db")
    return sqlite3.connect("shifts.db")

def is_pg(conn): return DATABASE_URL is not None and not isinstance(conn,sqlite3.Connection)

def init_db():
    conn=get_conn(); cur=conn.cursor(); pg=is_pg(conn)
    try:
        if pg:
            cur.execute("SELECT column_name FROM information_schema.columns WHERE table_name='shifts'")
            cols=[r[0] for r in cur.fetchall()]
            if cols and 'total_brutto' not in cols:
                cur.execute("DROP TABLE IF EXISTS shifts"); cur.execute("DROP TABLE IF EXISTS payouts"); conn.commit()
    except: pass
    if pg:
        cur.execute("CREATE TABLE IF NOT EXISTS shifts (id SERIAL PRIMARY KEY, user_id BIGINT, date TEXT, start_mileage REAL, end_mileage REAL, mileage REAL, earn_glovo REAL, earn_uber REAL, total_brutto REAL, total_netto REAL, zus_percent REAL, note TEXT, created_at TEXT)")
        cur.execute("CREATE TABLE IF NOT EXISTS payouts (id SERIAL PRIMARY KEY, user_id BIGINT, amount REAL, period_label TEXT, period_start TEXT, period_end TEXT, created_at TEXT)")
    else:
        cur.execute("CREATE TABLE IF NOT EXISTS shifts (id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER, date TEXT, start_mileage REAL, end_mileage REAL, mileage REAL, earn_glovo REAL, earn_uber REAL, total_brutto REAL, total_netto REAL, zus_percent REAL, note TEXT, created_at TEXT)")
        cur.execute("CREATE TABLE IF NOT EXISTS payouts (id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER, amount REAL, period_label TEXT, period_start TEXT, period_end TEXT, created_at TEXT)")
    conn.commit(); conn.close(); print("DB V2+delete+month init")

init_db()

MAIN_KB=ReplyKeyboardMarkup([["🚕 Почати зміну","🏁 Закінчити зміну"],["📊 Сьогодні","⏪ Вчора"],["📅 Тиждень","⏪ Минулий тиждень"],["📆 Місяць","📋 Всі зміни"],["🗓 Минулий місяць","🗑 Видалити зміну"],["❓ Допомога"]],resize_keyboard=True)

START_MILEAGE,END_MILEAGE,EARN_GLOVO,EARN_UBER,NOTE=range(5)
PAYOUT_AMOUNT,PAYOUT_PERIOD=5,6
DELETE_ID,DELETE_CONFIRM=7,8

ZUS=0.09

async def error_handler(update,context):
    print(f"ERROR: {context.error}")
    import traceback; traceback.print_exception(type(context.error), context.error, context.error.__traceback__)

async def start(update,context): await update.message.reply_text("Привіт! V2 БРУТО/НЕТТО + ВИДАЛЕННЯ + МІСЯЦЬ ПО ТИЖНЯХ\n🚕 Почати\n🏁 Закінчити\n🗓 Минулий місяць\n🗑 Видалити\n⏪ Минулий тиждень\n📆 Місяць = по тижнях",reply_markup=MAIN_KB)
async def help_cmd(update,context): await update.message.reply_text("🚕 Почати - старт пробіг\n🏁 Закінчити - кінець + Glovo БРУТО + Uber БРУТО\n🗓 Минулий місяць - дані минулого місяця по тижнях\n🗑 Видалити - видалити зміну\n📊 Сьогодні / 📅 Тиждень / ⏪ Минулий / 📆 Місяць по тижнях\nКоманди: /today /week /lastweek /month /lastmonth /delete",reply_markup=MAIN_KB)

async def start_shift(update,context): await update.message.reply_text("Пробіг ПОЧАТОК:"); return START_MILEAGE
async def get_start_mileage(update,context):
    try: val=float(update.message.text.replace(",",".").replace(" ",""))
    except: await update.message.reply_text("Тільки число"); return START_MILEAGE
    conn=get_conn(); cur=conn.cursor(); today=date.today().isoformat(); ph="%s" if is_pg(conn) else "?"
    cur.execute(f"SELECT id FROM shifts WHERE user_id={ph} AND date={ph} AND end_mileage IS NULL",(update.effective_user.id,today))
    row=cur.fetchone()
    if row: cur.execute(f"UPDATE shifts SET start_mileage={ph} WHERE id={ph}",(val,row[0]))
    else: cur.execute(f"INSERT INTO shifts (user_id,date,start_mileage,created_at) VALUES ({ph},{ph},{ph},{ph})",(update.effective_user.id,today,val,datetime.now().isoformat()))
    conn.commit(); conn.close()
    await update.message.reply_text(f"✅ Старт {val} км",reply_markup=MAIN_KB); return ConversationHandler.END

async def end_shift(update,context):
    conn=get_conn(); cur=conn.cursor(); ph="%s" if is_pg(conn) else "?"
    cur.execute(f"SELECT start_mileage FROM shifts WHERE user_id={ph} AND date={ph} AND end_mileage IS NULL ORDER BY id DESC LIMIT 1",(update.effective_user.id,date.today().isoformat()))
    row=cur.fetchone(); conn.close()
    if not row: await update.message.reply_text("Спочатку 🚕!",reply_markup=MAIN_KB); return ConversationHandler.END
    context.user_data["start_mileage"]=row[0]; await update.message.reply_text(f"Старт {row[0]} км\nКІНЕЦЬ:"); return END_MILEAGE

async def get_end_mileage(update,context):
    try: val=float(update.message.text.replace(",",".").replace(" ",""))
    except: await update.message.reply_text("Число"); return END_MILEAGE
    context.user_data["end_mileage"]=val; await update.message.reply_text("Glovo 🟢 БРУТО:"); return EARN_GLOVO

async def get_earn_glovo(update,context):
    try: val=float(update.message.text.replace(",",".").replace(" ",""))
    except: await update.message.reply_text("Число"); return EARN_GLOVO
    context.user_data["earn_glovo"]=val; await update.message.reply_text("Uber ⚫ БРУТО:"); return EARN_UBER

async def get_earn_uber(update,context):
    try: val=float(update.message.text.replace(",",".").replace(" ",""))
    except: await update.message.reply_text("Число"); return EARN_UBER
    context.user_data["earn_uber"]=val; await update.message.reply_text("Нотатка /skip:"); return NOTE

async def get_note(update,context): return await save_shift(update,context, "" if update.message.text=="/skip" else update.message.text)
async def skip_note(update,context): return await save_shift(update,context,"")

async def save_shift(update,context,note):
    s=context.user_data["start_mileage"]; e=context.user_data["end_mileage"]; eg=context.user_data["earn_glovo"]; eu=context.user_data["earn_uber"]
    mileage=round(e-s,1); brutto=round(eg+eu,2); zus_a=round(brutto*ZUS,2); netto=round(brutto-zus_a,2)
    conn=get_conn(); cur=conn.cursor(); ph="%s" if is_pg(conn) else "?"
    cur.execute(f"UPDATE shifts SET end_mileage={ph}, mileage={ph}, earn_glovo={ph}, earn_uber={ph}, total_brutto={ph}, total_netto={ph}, zus_percent={ph}, note={ph} WHERE user_id={ph} AND date={ph} AND end_mileage IS NULL",(e,mileage,eg,eu,brutto,netto,ZUS*100,note,update.effective_user.id,date.today().isoformat()))
    conn.commit(); conn.close()
    await update.message.reply_text(f"🏁 Закрито! {date.today().strftime('%d.%m')}\n🛣 {s}→{e}={mileage}км\n💵 БРУТО {brutto} | ЗУС -{zus_a} | НЕТТО {netto}",reply_markup=MAIN_KB)
    context.user_data.clear(); return ConversationHandler.END

async def cancel(update,context): await update.message.reply_text("Скасовано",reply_markup=MAIN_KB); return ConversationHandler.END

def get_stats(uid,where,params):
    conn=get_conn(); cur=conn.cursor(); ph="%s" if is_pg(conn) else "?"
    wp=where.replace("?",ph)
    cur.execute(f"SELECT COUNT(*), COALESCE(SUM(mileage),0), COALESCE(SUM(earn_glovo),0), COALESCE(SUM(earn_uber),0), COALESCE(SUM(total_brutto),0), COALESCE(SUM(total_netto),0) FROM shifts WHERE user_id={ph} AND end_mileage IS NOT NULL AND {wp}",(uid,*params))
    row=cur.fetchone(); conn.close(); return row

def format_report(title, date_range, cnt, km, eg, eu, brutto, netto):
    if cnt==0:
        return f"{title}:{date_range}\nЗмін: 0\n🛣 0.0 км\n⛽ Паливо: 0.0 л (10л/100км)\n💰 Glovo: 0.0 zł | Uber: 0.0 zł\n💵 БРУТО: 0.0 zł\n🏛 ЗУС: -0.0 zł\n💳 НЕТТО: 0.0 zł"
    zus=round(brutto*ZUS,2)
    fuel=round(km*10/100,1)
    return f"{title}:{date_range}\nЗмін: {cnt}\n🛣 {km} км\n⛽ Паливо: {fuel} л (10л/100км)\n💰 Glovo: {round(eg,2)} zł | Uber: {round(eu,2)} zł\n💵 БРУТО: {round(brutto,2)} zł\n🏛 ЗУС: -{zus} zł\n💳 НЕТТО: {round(netto,2)} zł"

async def today_cmd(update,context):
    today_str=date.today().isoformat()
    r=get_stats(update.effective_user.id,"date=?",(today_str,))
    cnt,km,eg,eu,brutto,netto=r
    if cnt==0: await update.message.reply_text(f"📊 Сьогодні:{date.today().strftime('%d.%m')}\nЗмін: 0",reply_markup=MAIN_KB); return
    dr=date.today().strftime("%d.%m")
    await update.message.reply_text(format_report("📊 Сьогодні",dr,cnt,km,eg,eu,brutto,netto),reply_markup=MAIN_KB)


async def week_cmd(update,context):
    today=date.today()
    mon=today-timedelta(days=today.weekday())
    sun=mon+timedelta(days=6)
    txt=build_week_detail(update.effective_user.id, mon, sun, "📅 Тиждень")
    await update.message.reply_text(txt, reply_markup=MAIN_KB)

async def last_week_cmd(update,context):
    today=date.today()
    this_mon=today-timedelta(days=today.weekday())
    last_mon=this_mon-timedelta(days=7)
    last_sun=last_mon+timedelta(days=6)
    txt=build_week_detail(update.effective_user.id, last_mon, last_sun, "⏪ Минулий тиждень")
    await update.message.reply_text(txt, reply_markup=MAIN_KB)

def build_week_detail(uid, mon, sun, title):
    day_names = ["Понеділок", "Вівторок", "Середа", "Четвер", "П\u0027ятниця", "Субота", "Неділя"]
    dr=f"{mon.strftime('%d.%m')}-{sun.strftime('%d.%m')}"
    text=f"{title}:{dr}\n\n"
    total_cnt=0; total_km=0; total_eg=0; total_eu=0; total_brutto=0; total_netto=0
    for i in range(7):
        d = mon + timedelta(days=i)
        r = get_stats(uid, "date=?", (d.isoformat(),))
        cnt, km, eg, eu, brutto, netto = r
        total_cnt+=cnt; total_km+=km; total_eg+=eg; total_eu+=eu; total_brutto+=brutto; total_netto+=netto
        zus = round(brutto*ZUS,2) if brutto else 0.0
        fuel = round(km*10/100,1) if km else 0.0
        text+=f"🗓️ {day_names[i]} {d.strftime('%d.%m.%Y')}\nЗмін: {cnt}\n🛣 {km} км\n⛽ Паливо: {fuel} л (10л/100км)\n💰 Glovo: {round(eg,2)} zł | Uber: {round(eu,2)} zł\n💵 БРУТО: {round(brutto,2)} zł\n🏛 ЗУС: -{zus} zł\n💳 Glovo НЕТТО: {round(eg*(1-ZUS),2)} zł | Uber НЕТТО: {round(eu*(1-ZUS),2)} zł\n💳 НЕТТО разом: {round(netto,2)} zł\n\n"
    conn2=get_conn(); cur2=conn2.cursor(); ph2="%s" if is_pg(conn2) else "?"
    try:
        q = f"SELECT COALESCE(SUM(amount),0) FROM payouts WHERE user_id={ph2} AND period_start>=%s AND period_start<=%s" if is_pg(conn2) else f"SELECT COALESCE(SUM(amount),0) FROM payouts WHERE user_id={ph2} AND period_start>=? AND period_start<=?"
        cur2.execute(q, (uid, mon.isoformat(), sun.isoformat()))
        payout=cur2.fetchone()[0] or 0
    except:
        payout=0
    conn2.close()
    total_zus = round(total_brutto*ZUS,2) if total_brutto else 0.0
    total_fuel = round(total_km*10/100,1) if total_km else 0.0
    payout_str = f"{round(payout,2)} zł" if payout and payout!=0 else "0.0 zł"
    text+=f"📊 ПІДСУМОК ТИЖНЯ:\nЗмін: {total_cnt}\n🛣 {total_km} км\n⛽ Паливо: {total_fuel} л (10л/100км)\n💰 Glovo: {round(total_eg,2)} zł | Uber: {round(total_eu,2)} zł\n💵 БРУТО: {round(total_brutto,2)} zł\n🏛 ЗУС: -{total_zus} zł\n💳 Glovo НЕТТО: {round(total_eg*(1-ZUS),2)} zł | Uber НЕТТО: {round(total_eu*(1-ZUS),2)} zł\n💳 НЕТТО разом: {round(total_netto,2)} zł"
    return text

async def yesterday_cmd(update,context):
    yest=date.today()-timedelta(days=1)
    r=get_stats(update.effective_user.id,"date=?",(yest.isoformat(),))
    cnt,km,eg,eu,brutto,netto=r
    dr=yest.strftime("%d.%m")
    await update.message.reply_text(format_report("⏪ Вчора",dr,cnt,km,eg,eu,brutto,netto),reply_markup=MAIN_KB)

async def show_month(update,context,year,month,title):
    first_day=date(year,month,1)
    if month==12:
        last_day=date(year+1,1,1)-timedelta(days=1)
    else:
        last_day=date(year,month+1,1)-timedelta(days=1)
    start_monday=first_day-timedelta(days=first_day.weekday())
    text=f"{title}:{first_day.strftime('%m.%Y')}\n\n"
    week_start=start_monday
    while week_start<=last_day:
        week_end=week_start+timedelta(days=6)
        if week_end>=first_day and week_start<=last_day:
            r=get_stats(update.effective_user.id,"date>=? AND date<=?",(week_start.isoformat(),week_end.isoformat()))
            cnt,km,eg,eu,brutto,netto=r
            conn2=get_conn(); cur2=conn2.cursor(); ph2="%s" if is_pg(conn2) else "?"
            try:
                q = f"SELECT COALESCE(SUM(amount),0) FROM payouts WHERE user_id={ph2} AND period_start>=%s AND period_start<=%s" if is_pg(conn2) else f"SELECT COALESCE(SUM(amount),0) FROM payouts WHERE user_id={ph2} AND period_start>=? AND period_start<=?"
                cur2.execute(q, (update.effective_user.id, week_start.isoformat(), week_end.isoformat()))
                payout=cur2.fetchone()[0] or 0
            except:
                payout=0
            conn2.close()
            dr=f"{week_start.strftime('%d.%m')}-{week_end.strftime('%d.%m')}"
            zus=round(brutto*ZUS,2) if brutto else 0.0
            fuel=round(km*10/100,1) if km else 0.0
            payout_str=f"{round(payout,2)} zł" if payout and payout!=0 else "0.0 zł"
            text+=f"📅 Тиждень:{dr}\nЗмін: {cnt}\n🛣 {km} км\n⛽ Паливо: {fuel} л (10л/100км)\n💰 Glovo: {round(eg,2)} zł | Uber: {round(eu,2)} zł\n💵 БРУТО: {round(brutto,2)} zł\n🏛 ЗУС: -{zus} zł\n💳 НЕТТО: {round(netto,2)} zł\n\n"
        week_start+=timedelta(days=7)
    if text.strip()==f"{title}:{first_day.strftime('%m.%Y')}":
        text+="Немає змін в цьому місяці"
    await update.message.reply_text(text.strip(),reply_markup=MAIN_KB)

async def month_cmd(update,context):
    today=date.today()
    await show_month(update,context,today.year,today.month,"📆 Місяць")

async def last_month_cmd(update,context):
    today=date.today()
    year,month=(today.year-1,12) if today.month==1 else (today.year,today.month-1)
    await show_month(update,context,year,month,"🗓 Минулий місяць")

async def all_cmd(update,context):
    conn=get_conn(); cur=conn.cursor(); ph="%s" if is_pg(conn) else "?"; cur.execute(f"SELECT id,date,mileage,total_brutto,total_netto FROM shifts WHERE user_id={ph} AND end_mileage IS NOT NULL ORDER BY id DESC LIMIT 15",(update.effective_user.id,)); rows=cur.fetchall(); conn.close()
    if not rows: await update.message.reply_text("Немає",reply_markup=MAIN_KB); return
    await update.message.reply_text("📋 Останні (ID | Дата | Км | Бруто→Нетто):\n"+"\n".join([f"{r[0]} | {r[1]} {r[2]}км {r[3]}→{r[4]}" for r in rows]),reply_markup=MAIN_KB)

async def payout_start(update,context): await update.message.reply_text("💳 Скільки на карту?"); return PAYOUT_AMOUNT
async def payout_amount(update,context):
    try: val=float(update.message.text.replace(",",".").replace(" ",""))
    except: await update.message.reply_text("Число"); return PAYOUT_AMOUNT
    context.user_data["payout_amount"]=val; today=date.today(); lm=today-timedelta(days=today.weekday()+7); ls=lm+timedelta(days=6); label=f"{lm.strftime('%d.%m')}-{ls.strftime('%d.%m')}"; context.user_data["auto_start"]=lm.isoformat(); context.user_data["auto_end"]=ls.isoformat(); context.user_data["auto_label"]=label; await update.message.reply_text(f"Період? {label} /auto або свій:"); return PAYOUT_PERIOD
async def payout_period(update,context):
    txt=update.message.text.strip()
    if txt=="/auto": label=context.user_data["auto_label"]; ps=context.user_data["auto_start"]; pe=context.user_data["auto_end"]
    else: label=txt; ps=context.user_data.get("auto_start"); pe=context.user_data.get("auto_end")
    amt=context.user_data["payout_amount"]; conn=get_conn(); cur=conn.cursor(); ph="%s" if is_pg(conn) else "?"; cur.execute(f"INSERT INTO payouts (user_id,amount,period_label,period_start,period_end,created_at) VALUES ({ph},{ph},{ph},{ph},{ph},{ph})",(update.effective_user.id,amt,label,ps,pe,datetime.now().isoformat())); conn.commit(); conn.close()
    await update.message.reply_text(f"✅ {amt}zł за {label}!",reply_markup=MAIN_KB); context.user_data.clear(); return ConversationHandler.END
async def payouts_list(update,context):
    conn=get_conn(); cur=conn.cursor(); ph="%s" if is_pg(conn) else "?"; cur.execute(f"SELECT amount,period_label FROM payouts WHERE user_id={ph} ORDER BY id DESC LIMIT 10",(update.effective_user.id,)); rows=cur.fetchall(); conn.close()
    if not rows: await update.message.reply_text("Немає виплат",reply_markup=MAIN_KB); return
    await update.message.reply_text("💳 Виплати:\n"+"\n".join([f"{r[1]} → {r[0]}" for r in rows]),reply_markup=MAIN_KB)

async def delete_start(update,context):
    conn=get_conn(); cur=conn.cursor(); ph="%s" if is_pg(conn) else "?"
    cur.execute(f"SELECT id,date,mileage,total_brutto,total_netto FROM shifts WHERE user_id={ph} AND end_mileage IS NOT NULL ORDER BY id DESC LIMIT 10",(update.effective_user.id,))
    rows=cur.fetchall(); conn.close()
    if not rows:
        await update.message.reply_text("Немає змін для видалення",reply_markup=MAIN_KB)
        return ConversationHandler.END
    text="🗑 Вибери ID зміни для видалення:\n\n"
    for r in rows:
        text+=f"ID {r[0]} | {r[1]} | {r[2]}км | {r[3]}→{r[4]}zł\n"
    text+="\nНапиши ID (наприклад 5) або /cancel"
    await update.message.reply_text(text)
    return DELETE_ID

async def delete_id(update,context):
    try:
        del_id=int(update.message.text.strip())
    except:
        await update.message.reply_text("Введи тільки ID числом, наприклад 5")
        return DELETE_ID
    conn=get_conn(); cur=conn.cursor(); ph="%s" if is_pg(conn) else "?"
    cur.execute(f"SELECT id,date,mileage,total_brutto,total_netto FROM shifts WHERE user_id={ph} AND id={ph}",(update.effective_user.id,del_id))
    row=cur.fetchone(); conn.close()
    if not row:
        await update.message.reply_text(f"Зміну з ID {del_id} не знайдено. Спробуй інший ID.")
        return DELETE_ID
    context.user_data["delete_id"]=del_id
    context.user_data["delete_info"]=row
    await update.message.reply_text(f"Ти хочеш видалити:\nID {row[0]} | {row[1]} | {row[2]}км | {row[3]}→{row[4]}zł\n\nПідтверди: напиши ТАК або НІ")
    return DELETE_CONFIRM

async def delete_confirm(update,context):
    txt=update.message.text.strip().lower()
    if txt not in ["так","tak","yes","y","да"]:
        await update.message.reply_text("Скасовано видалення",reply_markup=MAIN_KB)
        context.user_data.clear()
        return ConversationHandler.END
    del_id=context.user_data["delete_id"]
    conn=get_conn(); cur=conn.cursor(); ph="%s" if is_pg(conn) else "?"
    cur.execute(f"DELETE FROM shifts WHERE user_id={ph} AND id={ph}",(update.effective_user.id,del_id))
    conn.commit(); conn.close()
    await update.message.reply_text(f"✅ Зміну ID {del_id} видалено!",reply_markup=MAIN_KB)
    context.user_data.clear()
    return ConversationHandler.END

def run_bot():
    import asyncio; asyncio.set_event_loop(asyncio.new_event_loop())
    app=Application.builder().token(TOKEN).build()
    app.add_error_handler(error_handler)
    conv_shift=ConversationHandler(entry_points=[MessageHandler(filters.Regex("^🚕 Почати зміну$"),start_shift),MessageHandler(filters.Regex("^🏁 Закінчити зміну$"),end_shift)],states={START_MILEAGE:[MessageHandler(filters.TEXT & ~filters.COMMAND,get_start_mileage)],END_MILEAGE:[MessageHandler(filters.TEXT & ~filters.COMMAND,get_end_mileage)],EARN_GLOVO:[MessageHandler(filters.TEXT & ~filters.COMMAND,get_earn_glovo)],EARN_UBER:[MessageHandler(filters.TEXT & ~filters.COMMAND,get_earn_uber)],NOTE:[MessageHandler(filters.TEXT & ~filters.COMMAND,get_note),CommandHandler("skip",skip_note)]},fallbacks=[CommandHandler("cancel",cancel)],allow_reentry=True)
    conv_payout=ConversationHandler(entry_points=[MessageHandler(filters.Regex("^__payout_disabled__$"),payout_start)],states={PAYOUT_AMOUNT:[MessageHandler(filters.TEXT & ~filters.COMMAND,payout_amount)],PAYOUT_PERIOD:[MessageHandler(filters.TEXT & ~filters.COMMAND,payout_period),CommandHandler("auto",payout_period)]},fallbacks=[CommandHandler("cancel",cancel)],allow_reentry=True)
    conv_delete=ConversationHandler(entry_points=[MessageHandler(filters.Regex("^🗑 Видалити зміну$"),delete_start),CommandHandler("delete",delete_start)],states={DELETE_ID:[MessageHandler(filters.TEXT & ~filters.COMMAND,delete_id)],DELETE_CONFIRM:[MessageHandler(filters.TEXT & ~filters.COMMAND,delete_confirm)]},fallbacks=[CommandHandler("cancel",cancel)],allow_reentry=True)
    app.add_handler(conv_shift); app.add_handler(conv_payout); app.add_handler(conv_delete)
    app.add_handler(CommandHandler("start",start)); app.add_handler(CommandHandler("help",help_cmd)); app.add_handler(CommandHandler("today",today_cmd)); app.add_handler(CommandHandler("yesterday",yesterday_cmd)); app.add_handler(CommandHandler("week",week_cmd)); app.add_handler(CommandHandler("lastweek",last_week_cmd)); app.add_handler(CommandHandler("month",month_cmd)); app.add_handler(CommandHandler("lastmonth",last_month_cmd)); app.add_handler(CommandHandler("delete",delete_start))
    app.add_handler(MessageHandler(filters.Regex("^📊 Сьогодні$"),today_cmd)); app.add_handler(MessageHandler(filters.Regex("^⏪ Вчора$"),yesterday_cmd)); app.add_handler(MessageHandler(filters.Regex("^📅 Тиждень$"),week_cmd)); app.add_handler(MessageHandler(filters.Regex("^⏪ Минулий тиждень$"),last_week_cmd)); app.add_handler(MessageHandler(filters.Regex("^📆 Місяць$"),month_cmd)); app.add_handler(MessageHandler(filters.Regex("^🗓 Минулий місяць$"),last_month_cmd)); app.add_handler(MessageHandler(filters.Regex("^📋 Всі зміни$"),all_cmd)); app.add_handler(MessageHandler(filters.Regex("^❓ Допомога$"),help_cmd))
    print("Bot V2+delete+lastmonth started"); app.run_polling(stop_signals=None,close_loop=False)

flask_app=Flask(__name__)
@flask_app.route('/')
def home(): return f"Bot V2+delete+lastmonth running! | DB: {'Postgres' if DATABASE_URL else 'SQLite'}"

if __name__=="__main__":
    Thread(target=run_bot,daemon=True).start()
    port=int(os.environ.get("PORT",10000))
    print(f"Starting Flask V2+delete+month on {port}"); flask_app.run(host="0.0.0.0",port=port)
