import os
import sqlite3
import logging
from datetime import datetime
from telegram import (
    Update, ReplyKeyboardMarkup, KeyboardButton,
    InlineKeyboardMarkup, InlineKeyboardButton
)
from telegram.ext import (
    Application, CommandHandler, MessageHandler, CallbackQueryHandler,
    ContextTypes, filters
)

# Render Environment Variables:
# BOT_TOKEN = your BotFather token
# ADMIN_ID = 7598546698 (already set as default below)
TOKEN = os.environ["BOT_TOKEN"]
ADMIN_ID = int(os.getenv("ADMIN_ID", "7598546698"))
DB_PATH = os.getenv("DB_PATH", "referral_bot.db")

logging.basicConfig(
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    level=logging.INFO
)
log = logging.getLogger(__name__)

# ---------- Database ----------
def db():
    con = sqlite3.connect(DB_PATH)
    con.row_factory = sqlite3.Row
    return con

def init_db():
    with db() as con:
        con.executescript("""
        CREATE TABLE IF NOT EXISTS users (
            user_id INTEGER PRIMARY KEY,
            username TEXT,
            first_name TEXT,
            balance REAL NOT NULL DEFAULT 0,
            referred_by INTEGER,
            joined_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS tasks (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            title TEXT NOT NULL,
            description TEXT NOT NULL,
            reward REAL NOT NULL,
            active INTEGER NOT NULL DEFAULT 1
        );
        CREATE TABLE IF NOT EXISTS submissions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            task_id INTEGER NOT NULL,
            proof TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'pending',
            created_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS withdrawals (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            amount REAL NOT NULL,
            method TEXT NOT NULL,
            account TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'pending',
            created_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS settings (
            key TEXT PRIMARY KEY,
            value TEXT NOT NULL
        );
        """)
        con.execute(
            "INSERT OR IGNORE INTO settings(key,value) VALUES('ref_reward','5')"
        )

def get_setting(key, default):
    with db() as con:
        row = con.execute("SELECT value FROM settings WHERE key=?", (key,)).fetchone()
        return row["value"] if row else str(default)

def set_setting(key, value):
    with db() as con:
        con.execute(
            "INSERT INTO settings(key,value) VALUES(?,?) "
            "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
            (key, str(value))
        )

def register_user(user, referrer_id=None):
    with db() as con:
        exists = con.execute(
            "SELECT user_id FROM users WHERE user_id=?", (user.id,)
        ).fetchone()
        if exists:
            con.execute(
                "UPDATE users SET username=?, first_name=? WHERE user_id=?",
                (user.username or "", user.first_name or "", user.id)
            )
            return False

        valid_ref = None
        if referrer_id and referrer_id != user.id:
            ref = con.execute(
                "SELECT user_id FROM users WHERE user_id=?", (referrer_id,)
            ).fetchone()
            if ref:
                valid_ref = referrer_id

        con.execute(
            "INSERT INTO users(user_id,username,first_name,referred_by,joined_at) "
            "VALUES(?,?,?,?,?)",
            (user.id, user.username or "", user.first_name or "",
             valid_ref, datetime.utcnow().isoformat())
        )
        if valid_ref:
            reward = float(get_setting("ref_reward", 5))
            con.execute(
                "UPDATE users SET balance=balance+? WHERE user_id=?",
                (reward, valid_ref)
            )
        return True

def main_menu(is_admin=False):
    rows = [
        [KeyboardButton("👤 প্রোফাইল"), KeyboardButton("💰 ব্যালেন্স")],
        [KeyboardButton("🔗 রেফার লিংক"), KeyboardButton("🏆 লিডারবোর্ড")],
        [KeyboardButton("📋 কাজ দেখুন"), KeyboardButton("💸 টাকা তুলুন")],
        [KeyboardButton("📨 সাহায্য")]
    ]
    if is_admin:
        rows.append([KeyboardButton("🛠 অ্যাডমিন প্যানেল")])
    return ReplyKeyboardMarkup(rows, resize_keyboard=True)

def is_admin(user_id):
    return user_id == ADMIN_ID

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    ref_id = None
    if context.args:
        try:
            ref_id = int(context.args[0])
        except ValueError:
            pass
    new_user = register_user(update.effective_user, ref_id)
    if new_user and ref_id and ref_id != update.effective_user.id:
        try:
            await context.bot.send_message(
                ref_id, f"🎉 নতুন রেফার যোগ হয়েছে!\nআপনার রেফার বোনাস: ৳{get_setting('ref_reward', 5)}"
            )
        except Exception:
            pass
    await update.message.reply_text(
        "আসসালামু আলাইকুম! ❤️\nস্বাগতম আমাদের রেফার ও আর্নিং বটে।\nনিচের মেনু থেকে একটি অপশন বেছে নিন।",
        reply_markup=main_menu(is_admin(update.effective_user.id))
    )

async def help_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        "কাজ করতে 📋 কাজ দেখুন চাপুন। প্রমাণ জমা দিলে অ্যাডমিন যাচাই করবেন।\n"
        "টাকা তুলতে 💸 টাকা তুলুন চাপুন। কোনো সমস্যা হলে অ্যাডমিনের সঙ্গে যোগাযোগ করুন।",
        reply_markup=main_menu(is_admin(update.effective_user.id))
    )

async def show_profile(update, context):
    uid = update.effective_user.id
    with db() as con:
        u = con.execute("SELECT * FROM users WHERE user_id=?", (uid,)).fetchone()
        refs = con.execute("SELECT COUNT(*) n FROM users WHERE referred_by=?", (uid,)).fetchone()["n"]
    await update.message.reply_text(
        f"👤 আপনার প্রোফাইল\nনাম: {u['first_name'] or 'নেই'}\n"
        f"ইউজার আইডি: {uid}\nইউজারনেম: @{u['username'] or 'নেই'}\n"
        f"💰 ব্যালেন্স: ৳{u['balance']:.2f}\n🔗 মোট রেফার: {refs}"
    )

async def show_balance(update, context):
    with db() as con:
        u = con.execute("SELECT balance FROM users WHERE user_id=?",
                        (update.effective_user.id,)).fetchone()
    await update.message.reply_text(f"💰 আপনার বর্তমান ব্যালেন্স: ৳{u['balance']:.2f}")

async def referral(update, context):
    me = await context.bot.get_me()
    link = f"https://t.me/{me.username}?start={update.effective_user.id}"
    with db() as con:
        n = con.execute("SELECT COUNT(*) n FROM users WHERE referred_by=?",
                        (update.effective_user.id,)).fetchone()["n"]
    await update.message.reply_text(
        f"🔗 আপনার রেফার লিংক:\n{link}\n\n"
        f"👥 মোট রেফার: {n}\nপ্রতি বৈধ নতুন রেফারে বোনাস: ৳{float(get_setting('ref_reward', 5)):.2f}\n"
        "লিংকটি বন্ধুদের পাঠান। একই ব্যক্তি একবারই গণনা হবে।"
    )

async def leaderboard(update, context):
    with db() as con:
        rows = con.execute(
            "SELECT first_name,username,balance,(SELECT COUNT(*) FROM users r "
            "WHERE r.referred_by=u.user_id) refs FROM users u "
            "ORDER BY refs DESC,balance DESC LIMIT 10"
        ).fetchall()
    lines = ["🏆 টপ ১০ লিডারবোর্ড"]
    for i, r in enumerate(rows, 1):
        name = r["first_name"] or (f"@{r['username']}" if r["username"] else "User")
        lines.append(f"{i}. {name} — {r['refs']} রেফার")
    await update.message.reply_text("\n".join(lines))

async def list_tasks(update, context):
    with db() as con:
        tasks = con.execute("SELECT * FROM tasks WHERE active=1 ORDER BY id DESC").fetchall()
    if not tasks:
        await update.message.reply_text("এখন কোনো কাজ দেওয়া হয়নি। পরে আবার দেখুন।")
        return
    for t in tasks:
        await update.message.reply_text(
            f"📋 কাজ #{t['id']}: {t['title']}\n{t['description']}\n"
            f"🎁 পুরস্কার: ৳{t['reward']:.2f}\n\n"
            f"প্রমাণ জমা দিতে লিখুন:\n/proof {t['id']} আপনার প্রমাণ/লিংক"
        )

async def proof_command(update, context):
    if len(context.args) < 2:
        await update.message.reply_text("ব্যবহার: /proof কাজের_ID প্রমাণ বা লিংক")
        return
    try:
        task_id = int(context.args[0])
    except ValueError:
        await update.message.reply_text("সঠিক কাজের ID দিন।")
        return
    proof = " ".join(context.args[1:])
    with db() as con:
        task = con.execute("SELECT id FROM tasks WHERE id=? AND active=1",
                           (task_id,)).fetchone()
        if not task:
            await update.message.reply_text("এই কাজটি পাওয়া যায়নি বা বন্ধ আছে।")
            return
        prior = con.execute(
            "SELECT id FROM submissions WHERE user_id=? AND task_id=? AND status IN ('pending','approved')",
            (update.effective_user.id, task_id)
        ).fetchone()
        if prior:
            await update.message.reply_text("এই কাজের প্রমাণ আগেই জমা দিয়েছেন।")
            return
        cur = con.execute(
            "INSERT INTO submissions(user_id,task_id,proof,created_at) VALUES(?,?,?,?)",
            (update.effective_user.id, task_id, proof, datetime.utcnow().isoformat())
        )
        sid = cur.lastrowid
    await update.message.reply_text("✅ প্রমাণ জমা হয়েছে। অ্যাডমিন যাচাই করবেন।")
    try:
        await context.bot.send_message(
            ADMIN_ID,
            f"📥 নতুন কাজের প্রমাণ #{sid}\nইউজার: {update.effective_user.id}\n"
            f"কাজ: #{task_id}\nপ্রমাণ: {proof}",
            reply_markup=InlineKeyboardMarkup([[
                InlineKeyboardButton("✅ Approve", callback_data=f"approve:{sid}"),
                InlineKeyboardButton("❌ Reject", callback_data=f"reject:{sid}")
            ]])
        )
    except Exception:
        log.exception("Could not notify admin")

async def withdrawal_start(update, context):
    context.user_data["state"] = "withdraw_amount"
    await update.message.reply_text("কত টাকা তুলতে চান? শুধু সংখ্যা লিখুন।")

async def handle_text(update, context):
    text = update.message.text.strip()
    uid = update.effective_user.id
    state = context.user_data.get("state")

    if state == "withdraw_amount":
        try:
            amount = float(text)
            if amount <= 0:
                raise ValueError
        except ValueError:
            await update.message.reply_text("সঠিক টাকার পরিমাণ লিখুন।")
            return
        with db() as con:
            row = con.execute("SELECT balance FROM users WHERE user_id=?", (uid,)).fetchone()
        if amount > row["balance"]:
            await update.message.reply_text("আপনার ব্যালেন্সের চেয়ে বেশি তুলতে পারবেন না।")
            context.user_data.pop("state", None)
            return
        context.user_data["withdraw_amount"] = amount
        context.user_data["state"] = "withdraw_method"
        await update.message.reply_text("পেমেন্ট মাধ্যম লিখুন (বিকাশ/নগদ/রকেট):")
        return

    if state == "withdraw_method":
        context.user_data["withdraw_method"] = text
        context.user_data["state"] = "withdraw_account"
        await update.message.reply_text("আপনার পেমেন্ট নম্বর লিখুন:")
        return

    if state == "withdraw_account":
        amount = context.user_data["withdraw_amount"]
        method = context.user_data["withdraw_method"]
        with db() as con:
            row = con.execute("SELECT balance FROM users WHERE user_id=?", (uid,)).fetchone()
            if amount > row["balance"]:
                await update.message.reply_text("ব্যালেন্স পরিবর্তিত হয়েছে; আবার চেষ্টা করুন।")
                context.user_data.clear()
                return
            con.execute("UPDATE users SET balance=balance-? WHERE user_id=?", (amount, uid))
            cur = con.execute(
                "INSERT INTO withdrawals(user_id,amount,method,account,created_at) VALUES(?,?,?,?,?)",
                (uid, amount, method, text, datetime.utcnow().isoformat())
            )
            wid = cur.lastrowid
        context.user_data.clear()
        await update.message.reply_text("✅ উত্তোলনের অনুরোধ জমা হয়েছে। অ্যাডমিন যাচাই করবেন।")
        await context.bot.send_message(
            ADMIN_ID,
            f"💸 উত্তোলন #{wid}\nইউজার: {uid}\nপরিমাণ: ৳{amount:.2f}\n"
            f"মাধ্যম: {method}\nনম্বর: {text}",
            reply_markup=InlineKeyboardMarkup([[
                InlineKeyboardButton("✅ Paid", callback_data=f"paid:{wid}"),
                InlineKeyboardButton("↩️ Refund", callback_data=f"refund:{wid}")
            ]])
        )
        return

    if state == "add_task":
        parts = text.split("|", 2)
        if len(parts) != 3:
            await update.message.reply_text("এইভাবে দিন: কাজের নাম | পুরস্কার | বিবরণ")
            return
        try:
            reward = float(parts[1].strip())
            if reward <= 0:
                raise ValueError
        except ValueError:
            await update.message.reply_text("পুরস্কার সঠিক সংখ্যা হতে হবে।")
            return
        with db() as con:
            cur = con.execute("INSERT INTO tasks(title,description,reward) VALUES(?,?,?)",
                              (parts[0].strip(), parts[2].strip(), reward))
            tid = cur.lastrowid
        context.user_data.pop("state", None)
        await update.message.reply_text(f"✅ কাজ #{tid} যোগ হয়েছে।")
        return

    if state == "set_ref_reward":
        try:
            reward = float(text)
            if reward < 0:
                raise ValueError
        except ValueError:
            await update.message.reply_text("সঠিক সংখ্যা লিখুন।")
            return
        set_setting("ref_reward", reward)
        context.user_data.pop("state", None)
        await update.message.reply_text(f"✅ রেফার বোনাস ৳{reward:.2f} করা হয়েছে।")
        return

    if state == "add_balance":
        parts = text.split()
        if len(parts) != 2:
            await update.message.reply_text("এইভাবে দিন: USER_ID পরিমাণ")
            return
        try:
            target, amount = int(parts[0]), float(parts[1])
            if amount <= 0:
                raise ValueError
        except ValueError:
            await update.message.reply_text("সঠিক USER_ID ও পরিমাণ লিখুন।")
            return
        with db() as con:
            cur = con.execute("UPDATE users SET balance=balance+? WHERE user_id=?", (amount, target))
        context.user_data.pop("state", None)
        await update.message.reply_text("✅ ব্যালেন্স যোগ হয়েছে।" if cur.rowcount else "ইউজার পাওয়া যায়নি।")
        if cur.rowcount:
            try:
                await context.bot.send_message(target, f"🎉 আপনার ব্যালেন্সে ৳{amount:.2f} যোগ হয়েছে।")
            except Exception:
                pass
        return

    # Menu actions
    if text == "👤 প্রোফাইল":
        await show_profile(update, context)
    elif text == "💰 ব্যালেন্স":
        await show_balance(update, context)
    elif text == "🔗 রেফার লিংক":
        await referral(update, context)
    elif text == "🏆 লিডারবোর্ড":
        await leaderboard(update, context)
    elif text == "📋 কাজ দেখুন":
        await list_tasks(update, context)
    elif text == "💸 টাকা তুলুন":
        await withdrawal_start(update, context)
    elif text == "📨 সাহায্য":
        await help_command(update, context)
    elif text == "🛠 অ্যাডমিন প্যানেল" and is_admin(uid):
        await admin_panel(update, context)
    else:
        await update.message.reply_text("মেনু থেকে একটি বাটন বেছে নিন।",
                                        reply_markup=main_menu(is_admin(uid)))

async def admin_panel(update, context):
    if not is_admin(update.effective_user.id):
        return
    keyboard = [
        [KeyboardButton("➕ নতুন কাজ"), KeyboardButton("📋 সব কাজ")],
        [KeyboardButton("📥 পেন্ডিং প্রমাণ"), KeyboardButton("💸 পেন্ডিং উইথড্র")],
        [KeyboardButton("👥 ইউজার সংখ্যা"), KeyboardButton("➕ ব্যালেন্স যোগ")],
        [KeyboardButton("🎁 রেফার বোনাস সেট"), KeyboardButton("📢 ব্রডকাস্ট")],
        [KeyboardButton("⬅️ মূল মেনু")]
    ]
    await update.message.reply_text("🛠 অ্যাডমিন কন্ট্রোল প্যানেল",
                                    reply_markup=ReplyKeyboardMarkup(keyboard, resize_keyboard=True))

async def admin_text(update, context):
    # Admin-only commands are handled here before normal menu routing.
    if not is_admin(update.effective_user.id):
        return
    text = update.message.text.strip()
    if text == "➕ নতুন কাজ":
        context.user_data["state"] = "add_task"
        await update.message.reply_text("এইভাবে লিখুন:\nকাজের নাম | পুরস্কার | কাজের বিবরণ")
    elif text == "🎁 রেফার বোনাস সেট":
        context.user_data["state"] = "set_ref_reward"
        await update.message.reply_text("প্রতি নতুন বৈধ রেফারে কত টাকা দেবেন?")
    elif text == "➕ ব্যালেন্স যোগ":
        context.user_data["state"] = "add_balance"
        await update.message.reply_text("এইভাবে লিখুন: USER_ID পরিমাণ\nউদাহরণ: 123456789 50")
    elif text == "👥 ইউজার সংখ্যা":
        with db() as con:
            n = con.execute("SELECT COUNT(*) n FROM users").fetchone()["n"]
        await update.message.reply_text(f"👥 মোট ইউজার: {n}")
    elif text == "📋 সব কাজ":
        with db() as con:
            rows = con.execute("SELECT * FROM tasks ORDER BY id DESC LIMIT 30").fetchall()
        if not rows:
            await update.message.reply_text("কোনো কাজ নেই।")
        else:
            await update.message.reply_text("\n".join(
                f"#{r['id']} {'🟢' if r['active'] else '🔴'} {r['title']} — ৳{r['reward']:.2f}"
                for r in rows
            ))
    elif text == "📥 পেন্ডিং প্রমাণ":
        with db() as con:
            rows = con.execute("SELECT * FROM submissions WHERE status='pending' ORDER BY id LIMIT 20").fetchall()
        if not rows:
            await update.message.reply_text("পেন্ডিং প্রমাণ নেই।")
        for r in rows:
            await update.message.reply_text(
                f"প্রমাণ #{r['id']} | User {r['user_id']} | Task #{r['task_id']}\n{r['proof']}",
                reply_markup=InlineKeyboardMarkup([[
                    InlineKeyboardButton("✅ Approve", callback_data=f"approve:{r['id']}"),
                    InlineKeyboardButton("❌ Reject", callback_data=f"reject:{r['id']}")
                ]])
            )
    elif text == "💸 পেন্ডিং উইথড্র":
        with db() as con:
            rows = con.execute("SELECT * FROM withdrawals WHERE status='pending' ORDER BY id LIMIT 20").fetchall()
        if not rows:
            await update.message.reply_text("পেন্ডিং উত্তোলন নেই।")
        for r in rows:
            await update.message.reply_text(
                f"উত্তোলন #{r['id']} | User {r['user_id']}\n৳{r['amount']:.2f} | "
                f"{r['method']} | {r['account']}",
                reply_markup=InlineKeyboardMarkup([[
                    InlineKeyboardButton("✅ Paid", callback_data=f"paid:{r['id']}"),
                    InlineKeyboardButton("↩️ Refund", callback_data=f"refund:{r['id']}")
                ]])
            )
    elif text == "📢 ব্রডকাস্ট":
        context.user_data["state"] = "broadcast"
        await update.message.reply_text("সব ইউজারকে পাঠানোর মেসেজ লিখুন।")
    elif context.user_data.get("state") == "broadcast":
        context.user_data.pop("state", None)
        with db() as con:
            ids = [r["user_id"] for r in con.execute("SELECT user_id FROM users").fetchall()]
        ok = 0
        for target in ids:
            try:
                await context.bot.send_message(target, text)
                ok += 1
            except Exception:
                pass
        await update.message.reply_text(f"📢 পাঠানো হয়েছে: {ok}/{len(ids)}")
    elif text == "⬅️ মূল মেনু":
        await update.message.reply_text("মূল মেনু", reply_markup=main_menu(True))
    else:
        await handle_text(update, context)

async def admin_callback(update, context):
    query = update.callback_query
    await query.answer()
    if not is_admin(query.from_user.id):
        await query.edit_message_text("অনুমতি নেই।")
        return
    action, raw_id = query.data.split(":", 1)
    item_id = int(raw_id)

    if action in ("approve", "reject"):
        with db() as con:
            row = con.execute("SELECT * FROM submissions WHERE id=?", (item_id,)).fetchone()
            if not row or row["status"] != "pending":
                await query.edit_message_text("এটি আগে থেকেই প্রসেস করা হয়েছে।")
                return
            status = "approved" if action == "approve" else "rejected"
            con.execute("UPDATE submissions SET status=? WHERE id=?", (status, item_id))
            if action == "approve":
                task = con.execute("SELECT reward FROM tasks WHERE id=?", (row["task_id"],)).fetchone()
                if task:
                    con.execute("UPDATE users SET balance=balance+? WHERE user_id=?",
                                (task["reward"], row["user_id"]))
                    reward = task["reward"]
                else:
                    reward = 0
        await query.edit_message_text(f"{'Approved' if action == 'approve' else 'Rejected'} — proof #{item_id}")
        try:
            msg = f"✅ আপনার কাজের প্রমাণ অনুমোদিত হয়েছে। ৳{reward:.2f} যোগ হয়েছে।" if action == "approve" else "❌ আপনার কাজের প্রমাণ গ্রহণ করা হয়নি।"
            await context.bot.send_message(row["user_id"], msg)
        except Exception:
            pass

    elif action in ("paid", "refund"):
        with db() as con:
            row = con.execute("SELECT * FROM withdrawals WHERE id=?", (item_id,)).fetchone()
            if not row or row["status"] != "pending":
                await query.edit_message_text("এটি আগে থেকেই প্রসেস করা হয়েছে।")
                return
            status = "paid" if action == "paid" else "refunded"
            con.execute("UPDATE withdrawals SET status=? WHERE id=?", (status, item_id))
            if action == "refund":
                con.execute("UPDATE users SET balance=balance+? WHERE user_id=?",
                            (row["amount"], row["user_id"]))
        await query.edit_message_text(f"উত্তোলন #{item_id}: {status}")
        try:
            await context.bot.send_message(
                row["user_id"],
                "✅ আপনার উত্তোলন সম্পন্ন হয়েছে।" if action == "paid"
                else f"↩️ উত্তোলন বাতিল; ৳{row['amount']:.2f} ব্যালেন্সে ফেরত দেওয়া হয়েছে।"
            )
        except Exception:
            pass

async def route_text(update, context):
    if not update.message or not update.message.text:
        return
    if is_admin(update.effective_user.id):
        await admin_text(update, context)
    else:
        await handle_text(update, context)

def main():
    init_db()
    app = Application.builder().token(TOKEN).build()
    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("help", help_command))
    app.add_handler(CommandHandler("proof", proof_command))
    app.add_handler(CallbackQueryHandler(admin_callback))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, route_text))
    log.info("Bot is running...")
    app.run_polling()

if __name__ == "__main__":
    main()
