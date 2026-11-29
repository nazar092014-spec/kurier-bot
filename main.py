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
                cur.execute("DROP TABLE IF EXISTS shifts"); cur.execute("DROP TABLE IF EXISTS payouts"); cur.execute("DROP TABLE IF EXISTS fuel"); cur.execute("DROP TABLE IF EXISTS goals"); conn.commit()
    except: pass
    if pg:
        cur.execute("CREATE TABLE IF NOT EXISTS shifts (id SERIAL PRIMARY KEY, user_id BIGINT, date TEXT, start_mileage REAL, end_mileage REAL, mileage REAL, earn_glovo REAL, earn_uber REAL, total_brutto REAL, total_netto REAL, zus_percent REAL, note TEXT, created_at TEXT)")
        cur.execute("CREATE TABLE IF NOT EXISTS payouts (id SERIAL PRIMARY KEY, user_id BIGINT, amount REAL, period_label TEXT, period_start TEXT, period_end TEXT, created_at TEXT)")
        cur.execute("CREATE TABLE IF NOT EXISTS fuel (id SERIAL PRIMARY KEY, user_id BIGINT, date TEXT, amount REAL, liters REAL, note TEXT, created_at TEXT)")
        cur.execute("CREATE TABLE IF NOT EXISTS goals (id SERIAL PRIMARY KEY, user_id BIGINT, target REAL, created_at TEXT, is_active BOOLEAN DEFAULT TRUE)")
    else:
        cur.execute("CREATE TABLE IF NOT EXISTS shifts (id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER, date TEXT, start_mileage REAL, end_mileage REAL, mileage REAL, earn_glovo REAL, earn_uber REAL, total_brutto REAL, total_netto REAL, zus_percent REAL, note TEXT, created_at TEXT)")
        cur.execute("CREATE TABLE IF NOT EXISTS payouts (id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER, amount REAL, period_label TEXT, period_start TEXT, period_end TEXT, created_at TEXT)")
        cur.execute("CREATE TABLE IF NOT EXISTS fuel (id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER, date TEXT, amount REAL, liters REAL, note TEXT, created_at TEXT)")
        cur.execute("CREATE TABLE IF NOT EXISTS goals (id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER, target REAL, created_at TEXT, is_active BOOLEAN DEFAULT TRUE)")
    conn.commit(); conn.close(); print("DB V3 init")
init_db()
MAIN_KB=ReplyKeyboardMarkup([["🚕 Почати зміну","🏁 Закінчити зміну"],["📊 Сьогодні","📅 Тиждень","📆 Місяць"],["📋 Всі зміни","💳 Виплата на карту"],["⛽ Бензин","🎯 Ціль"],["📈 Графік","🏆 Ачивки","❓ Допомога"]],resize_keyboard=True)
START_MILEAGE,END_MILEAGE,EARN_GLOVO,EARN_UBER,NOTE=range(5)
PAYOUT_AMOUNT,PAYOUT_PERIOD=5,6
FUEL_AMOUNT,FUEL_LITERS=7,8
GOAL_AMOUNT=9
ZUS=0.09
async def error_handler(update,context):
    print(f"ERROR: {context.error}")
    import traceback; traceback.print_exception(type(context.error), context.error, context.error.__traceback__)
async def start(update,context): await update.message.reply_text("Привіт! V3 ULTIMATE\n🚕 Почати\n🏁 Закінчити (БРУТО/НЕТТО)\n⛽ Бензин\n🎯 Ціль\n📈 Графік\n🏆 Ачивки\n💳 Виплата",reply_markup=MAIN_KB)
async def help_cmd(update,context): await update.message.reply_text("V3: 🚕/🏁 зміни, ⛽ бензин, 🎯 ціль, 📈 графік 7днів, 🏆 рекорди, 💳 виплата",reply_markup=MAIN_KB)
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
    context.user_data["end_mileage"]=val; await update.message.reply_text("Glovo БРУТО:"); return EARN_GLOVO
async def get_earn_glovo(update,context):
    try: val=float(update.message.text.replace(",",".").replace(" ",""))
    except: await update.message.reply_text("Число"); return EARN_GLOVO
    context.user_data["earn_glovo"]=val; await update.message.reply_text("Uber БРУТО:"); return EARN_UBER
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
    cur.execute(f"SELECT COALESCE(SUM(amount),0) FROM fuel WHERE user_id={ph} AND date={ph}",(update.effective_user.id,date.today().isoformat()))
    fuel_today=cur.fetchone()[0] or 0
    cur.execute(f"UPDATE shifts SET end_mileage={ph}, mileage={ph}, earn_glovo={ph}, earn_uber={ph}, total_brutto={ph}, total_netto={ph}, zus_percent={ph}, note={ph} WHERE user_id={ph} AND date={ph} AND end_mileage IS NULL",(e,mileage,eg,eu,brutto,netto,ZUS*100,note,update.effective_user.id,date.today().isoformat()))
    conn.commit(); conn.close()
    clean=round(netto-fuel_today,2)
    conn=get_conn(); cur=conn.cursor(); cur.execute(f"SELECT target FROM goals WHERE user_id={ph} AND is_active=TRUE ORDER BY id DESC LIMIT 1",(update.effective_user.id,))
    gr=cur.fetchone(); conn.close()
    goal_txt=""
    if gr: t=gr[0]; pct=round(netto/t*100,0) if t else 0; goal_txt=f"\n🎯 Ціль {t}zł - {'ВИКОНАНА '+str(pct)+'% 🔥' if netto>=t else str(pct)+'%'}"
    await update.message.reply_text(f"🏁 Закрито! {date.today().strftime('%d.%m')}\n🛣 {s}→{e}={mileage}км\n💵 БРУТО {brutto} | ЗУС -{zus_a} | НЕТТО {netto}\n⛽ Бензин {fuel_today} | ЧИСТИМИ {clean}{goal_txt}",reply_markup=MAIN_KB)
    context.user_data.clear(); return ConversationHandler.END
async def cancel(update,context): await update.message.reply_text("Скасовано",reply_markup=MAIN_KB); return ConversationHandler.END
def get_stats(uid,where,params):
    conn=get_conn(); cur=conn.cursor(); ph="%s" if is_pg(conn) else "?"; wp=where.replace("?",ph)
    cur.execute(f"SELECT COUNT(*), COALESCE(SUM(mileage),0), COALESCE(SUM(earn_glovo),0), COALESCE(SUM(earn_uber),0), COALESCE(SUM(total_brutto),0), COALESCE(SUM(total_netto),0) FROM shifts WHERE user_id={ph} AND end_mileage IS NOT NULL AND {wp}",(uid,*params))
    row=cur.fetchone()
    cur.execute(f"SELECT COALESCE(SUM(amount),0) FROM fuel WHERE user_id={ph} AND {wp}",(uid,*params))
    fuel=cur.fetchone()[0] or 0; conn.close(); return (*row,fuel)
async def today_cmd(update,context):
    r=get_stats(update.effective_user.id,"date=?",(date.today().isoformat(),)); cnt,km,eg,eu,brutto,netto,fuel=r
    if cnt==0 and fuel==0: await update.message.reply_text("Немає",reply_markup=MAIN_KB); return
    clean=round(netto-fuel,2); await update.message.reply_text(f"📊 Сьогодні: {cnt} змін, {km}км, БРУТО {brutto}, НЕТТО {netto}, Бензин {fuel}, ЧИСТИМИ {clean}",reply_markup=MAIN_KB)
async def week_cmd(update,context):
    mon=(date.today()-timedelta(days=date.today().weekday())).isoformat(); r=get_stats(update.effective_user.id,"date>=?",(mon,)); cnt,km,eg,eu,brutto,netto,fuel=r; clean=round(netto-fuel,2); await update.message.reply_text(f"📅 Тиждень: {cnt} змін, {km}км, БРУТО {brutto}, НЕТТО {netto}, Бензин {fuel}, ЧИСТИМИ {clean}",reply_markup=MAIN_KB)
async def month_cmd(update,context):
    first=date.today().replace(day=1).isoformat(); r=get_stats(update.effective_user.id,"date>=?",(first,)); cnt,km,eg,eu,brutto,netto,fuel=r; clean=round(netto-fuel,2); await update.message.reply_text(f"📆 Місяць: {cnt} змін, {km}км, БРУТО {brutto}, НЕТТО {netto}, Бензин {fuel}, ЧИСТИМИ {clean}",reply_markup=MAIN_KB)
async def all_cmd(update,context):
    conn=get_conn(); cur=conn.cursor(); ph="%s" if is_pg(conn) else "?"; cur.execute(f"SELECT date,mileage,total_brutto,total_netto FROM shifts WHERE user_id={ph} AND end_mileage IS NOT NULL ORDER BY date DESC LIMIT 15",(update.effective_user.id,)); rows=cur.fetchall(); conn.close()
    if not rows: await update.message.reply_text("Немає",reply_markup=MAIN_KB); return
    await update.message.reply_text("📋 Останні:\n"+"\n".join([f"{r[0]} {r[1]}км {r[2]}→{r[3]}" for r in rows]),reply_markup=MAIN_KB)
async def fuel_start(update,context): await update.message.reply_text("⛽ Скільки zł?"); return FUEL_AMOUNT
async def fuel_amount(update,context):
    try: val=float(update.message.text.replace(",",".").replace(" ",""))
    except: await update.message.reply_text("Число"); return FUEL_AMOUNT
    context.user_data["fuel_amount"]=val; await update.message.reply_text("Літрів? /skip"); return FUEL_LITERS
async def fuel_liters(update,context):
    txt=update.message.text.strip(); lit=0
    if txt!="/skip":
        try: lit=float(txt.replace(",",".").replace(" ",""))
        except: lit=0
    conn=get_conn(); cur=conn.cursor(); ph="%s" if is_pg(conn) else "?"; cur.execute(f"INSERT INTO fuel (user_id,date,amount,liters,created_at) VALUES ({ph},{ph},{ph},{ph},{ph})",(update.effective_user.id,date.today().isoformat(),context.user_data["fuel_amount"],lit,datetime.now().isoformat())); conn.commit(); conn.close()
    await update.message.reply_text(f"✅ Бензин {context.user_data['fuel_amount']}zł",reply_markup=MAIN_KB); context.user_data.clear(); return ConversationHandler.END
async def goal_start(update,context): await update.message.reply_text("🎯 Ціль НЕТТО?"); return GOAL_AMOUNT
async def goal_amount(update,context):
    try: val=float(update.message.text.replace(",",".").replace(" ",""))
    except: await update.message.reply_text("Число"); return GOAL_AMOUNT
    conn=get_conn(); cur=conn.cursor(); ph="%s" if is_pg(conn) else "?"; cur.execute(f"UPDATE goals SET is_active=FALSE WHERE user_id={ph}",(update.effective_user.id,)); cur.execute(f"INSERT INTO goals (user_id,target,created_at,is_active) VALUES ({ph},{ph},{ph},TRUE)",(update.effective_user.id,val,datetime.now().isoformat())); conn.commit(); conn.close()
    await update.message.reply_text(f"🎯 Ціль {val}zł!",reply_markup=MAIN_KB); return ConversationHandler.END
async def achievements(update,context):
    conn=get_conn(); cur=conn.cursor(); ph="%s" if is_pg(conn) else "?"; cur.execute(f"SELECT date FROM shifts WHERE user_id={ph} AND end_mileage IS NOT NULL ORDER BY date ASC",(update.effective_user.id,)); dates=[r[0] for r in cur.fetchall()]
    cur.execute(f"SELECT COUNT(*), COALESCE(SUM(mileage),0), COALESCE(MAX(total_brutto),0), COALESCE(MAX(total_netto),0), COALESCE(SUM(total_brutto),0), COALESCE(SUM(total_netto),0) FROM shifts WHERE user_id={ph} AND end_mileage IS NOT NULL",(update.effective_user.id,)); cnt,km,max_b,max_n,sum_b,sum_n=cur.fetchone()
    cur.execute(f"SELECT COALESCE(SUM(amount),0) FROM fuel WHERE user_id={ph}",(update.effective_user.id,)); fuel=cur.fetchone()[0]; conn.close()
    streak=0
    if dates:
        uniq=set(dates); d=date.today()
        while d.isoformat() in uniq: streak+=1; d-=timedelta(days=1)
        if streak==0 and (date.today()-timedelta(days=1)).isoformat() in uniq:
            d=date.today()-timedelta(days=1)
            while d.isoformat() in uniq: streak+=1; d-=timedelta(days=1)
    clean_all=round(sum_n-fuel,2)
    await update.message.reply_text(f"🏆 Ачивки:\n🔥 Стрік {streak} днів\n📦 {cnt} змін\n🛣 {km} км\n💵 БРУТО {sum_b} | НЕТТО {sum_n}\n⛽ Бензин {fuel}\n💸 ЧИСТИМИ {clean_all}\n🏅 Макс {max_b}/{max_n}",reply_markup=MAIN_KB)
async def payout_start(update,context): await update.message.reply_text("💳 Скільки на карту?"); return PAYOUT_AMOUNT
async def payout_amount(update,context):
    try: val=float(update.message.text.replace(",",".").replace(" ",""))
    except: await update.message.reply_text("Число"); return PAYOUT_AMOUNT
    context.user_data["payout_amount"]=val; today=date.today(); lm=today-timedelta(days=today.weekday()+7); ls=lm+timedelta(days=6); label=f"{lm.strftime('%d.%m')}-{ls.strftime('%d.%m')}"; context.user_data["auto_start"]=lm.isoformat(); context.user_data["auto_end"]=ls.isoformat(); context.user_data["auto_label"]=label; await update.message.reply_text(f"Період? {label} /auto"); return PAYOUT_PERIOD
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
async def chart_cmd(update,context):
    try:
        import matplotlib; matplotlib.use('Agg'); import matplotlib.pyplot as plt; from io import BytesIO
        conn=get_conn(); cur=conn.cursor(); ph="%s" if is_pg(conn) else "?"; days=[(date.today()-timedelta(days=i)).isoformat() for i in range(6,-1,-1)]; bv=[]; nv=[]; labs=[]
        for d in days:
            cur.execute(f"SELECT COALESCE(SUM(total_brutto),0), COALESCE(SUM(total_netto),0) FROM shifts WHERE user_id={ph} AND date={ph} AND end_mileage IS NOT NULL",(update.effective_user.id,d)); b,n=cur.fetchone(); bv.append(b); nv.append(n); labs.append(d[5:])
        conn.close()
        plt.figure(figsize=(8,4)); plt.plot(labs,bv,label='Бруто',marker='o'); plt.plot(labs,nv,label='Нетто',marker='o'); plt.title('7 днів'); plt.legend(); plt.grid(True,alpha=0.3); plt.tight_layout()
        buf=BytesIO(); plt.savefig(buf,format='png'); buf.seek(0); plt.close()
        await update.message.reply_photo(photo=buf,caption="📈 7 днів")
    except Exception as e: await update.message.reply_text(f"Графік помилка: {e}",reply_markup=MAIN_KB)
def run_bot():
    import asyncio; asyncio.set_event_loop(asyncio.new_event_loop())
    app=Application.builder().token(TOKEN).build()
    app.add_error_handler(error_handler)
    conv_shift=ConversationHandler(entry_points=[MessageHandler(filters.Regex("^🚕 Почати зміну$"),start_shift),MessageHandler(filters.Regex("^🏁 Закінчити зміну$"),end_shift)],states={START_MILEAGE:[MessageHandler(filters.TEXT & ~filters.COMMAND,get_start_mileage)],END_MILEAGE:[MessageHandler(filters.TEXT & ~filters.COMMAND,get_end_mileage)],EARN_GLOVO:[MessageHandler(filters.TEXT & ~filters.COMMAND,get_earn_glovo)],EARN_UBER:[MessageHandler(filters.TEXT & ~filters.COMMAND,get_earn_uber)],NOTE:[MessageHandler(filters.TEXT & ~filters.COMMAND,get_note),CommandHandler("skip",skip_note)]},fallbacks=[CommandHandler("cancel",cancel)],allow_reentry=True)
    conv_payout=ConversationHandler(entry_points=[MessageHandler(filters.Regex("^💳 Виплата на карту$"),payout_start)],states={PAYOUT_AMOUNT:[MessageHandler(filters.TEXT & ~filters.COMMAND,payout_amount)],PAYOUT_PERIOD:[MessageHandler(filters.TEXT & ~filters.COMMAND,payout_period),CommandHandler("auto",payout_period)]},fallbacks=[CommandHandler("cancel",cancel)],allow_reentry=True)
    conv_fuel=ConversationHandler(entry_points=[MessageHandler(filters.Regex("^⛽ Бензин$"),fuel_start)],states={FUEL_AMOUNT:[MessageHandler(filters.TEXT & ~filters.COMMAND,fuel_amount)],FUEL_LITERS:[MessageHandler(filters.TEXT & ~filters.COMMAND,fuel_liters),CommandHandler("skip",fuel_liters)]},fallbacks=[CommandHandler("cancel",cancel)],allow_reentry=True)
    conv_goal=ConversationHandler(entry_points=[MessageHandler(filters.Regex("^🎯 Ціль$"),goal_start)],states={GOAL_AMOUNT:[MessageHandler(filters.TEXT & ~filters.COMMAND,goal_amount)]},fallbacks=[CommandHandler("cancel",cancel)],allow_reentry=True)
    app.add_handler(conv_shift); app.add_handler(conv_payout); app.add_handler(conv_fuel); app.add_handler(conv_goal)
    app.add_handler(CommandHandler("start",start)); app.add_handler(CommandHandler("help",help_cmd)); app.add_handler(CommandHandler("today",today_cmd)); app.add_handler(CommandHandler("week",week_cmd)); app.add_handler(CommandHandler("month",month_cmd)); app.add_handler(CommandHandler("payouts",payouts_list)); app.add_handler(CommandHandler("achievements",achievements)); app.add_handler(CommandHandler("chart",chart_cmd))
    app.add_handler(MessageHandler(filters.Regex("^📊 Сьогодні$"),today_cmd)); app.add_handler(MessageHandler(filters.Regex("^📅 Тиждень$"),week_cmd)); app.add_handler(MessageHandler(filters.Regex("^📆 Місяць$"),month_cmd)); app.add_handler(MessageHandler(filters.Regex("^📋 Всі зміни$"),all_cmd)); app.add_handler(MessageHandler(filters.Regex("^📈 Графік$"),chart_cmd)); app.add_handler(MessageHandler(filters.Regex("^🏆 Ачивки$"),achievements)); app.add_handler(MessageHandler(filters.Regex("^❓ Допомога$"),help_cmd))
    print("Bot V3 thread started"); app.run_polling(stop_signals=None,close_loop=False)
flask_app=Flask(__name__)
@flask_app.route('/')
def home(): return f"Bot V3 ULTIMATE running!"
if __name__=="__main__":
    Thread(target=run_bot,daemon=True).start()
    port=int(os.environ.get("PORT",10000))
    print(f"Starting Flask V3 on {port}"); flask_app.run(host="0.0.0.0",port=port)
