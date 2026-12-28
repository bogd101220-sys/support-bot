import asyncio
import json
import os
import re
import threading
import time
from http.server import BaseHTTPRequestHandler, HTTPServer

from aiogram import Bot, Dispatcher, F, types
from aiogram.filters import Command
from aiogram.types import ReplyKeyboardRemove

BOT_TOKEN = os.getenv("BOT_TOKEN")
ADMIN_ID = int(os.getenv("ADMIN_ID", "0"))
PORT = int(os.getenv("PORT", "8080"))

STATE_FILE = "state.json"
MUTE_FILE = "mutes.json"
SPAM_FILE = "spam.json"

if not BOT_TOKEN:
    raise SystemExit("BOT_TOKEN не задан")

bot = Bot(token=BOT_TOKEN)
dp = Dispatcher()

waiting = {}  # user_id -> {"mode": ..., "prompt_id": ...}


def load_json(path):
    if os.path.exists(path):
        try:
            with open(path, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            return {}
    return {}


def save_json(path, data):
    try:
        with open(path, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False)
    except Exception:
        pass


mutes = load_json(MUTE_FILE)   # {uid_str: until_ts}  (-1 = навсегда)
spam = load_json(SPAM_FILE)    # {uid_str: {"text": ..., "ids": [...], "count": N}}

START_TEXT = (
    "👋 <b>Привет!</b> Я бот поддержки.\n\n"
    "📖 <b>Справка:</b>\n"
    "• Обращайся в поддержку только по <b>багам и проблемам</b>.\n"
    "• Идеи и предложения лучше отправлять через /ms.\n\n"
    "Команды:\n"
    "• /support — написать в поддержку (баги/проблемы)\n"
    "• /ms — отправить сообщение/идею\n\n"
    "Опиши всё одним сообщением — мы ответим прямо здесь."
)


# ---------- утилиты ----------

def parse_duration(s: str):
    """Возвращает (секунды, человекочитаемо) или None."""
    s = s.strip().lower()
    if s in ("n", "na", "навсегда", "forever"):
        return (-1, "навсегда")
    m = re.fullmatch(r"(\d+)([mhdwn])", s)
    if not m:
        return None
    num = int(m.group(1))
    unit = m.group(2)
    mult = {
        "m": 60,            # минуты
        "h": 3600,          # часы
        "d": 86400,         # дни
        "w": 604800,        # недели
        "n": 2592000,       # месяцы (30 дней)
    }[unit]
    sec = num * mult
    human = {
        "m": f"{num} минут",
        "h": f"{num} часов",
        "d": f"{num} дней",
        "w": f"{num} недель",
        "n": f"{num} месяцев",
    }[unit]
    return (sec, human)


def is_muted(uid: int):
    u = mutes.get(str(uid))
    if not u:
        return False
    if u == -1:
        return True
    if time.time() >= u:
        mutes.pop(str(uid), None)
        save_json(MUTE_FILE, mutes)
        return False
    return True


def mute_user(uid: int, sec: int):
    mutes[str(uid)] = -1 if sec < 0 else int(time.time()) + sec
    save_json(MUTE_FILE, mutes)


def unmute_user(uid: int):
    if str(uid) in mutes:
        mutes.pop(str(uid), None)
        save_json(MUTE_FILE, mutes)
        return True
    return False


# ---------- команды ----------

@dp.message(Command("start"))
async def cmd_start(message: types.Message):
    waiting.pop(message.from_user.id, None)
    await message.answer(START_TEXT, parse_mode="HTML", reply_markup=ReplyKeyboardRemove())


@dp.message(Command("support"))
async def cmd_support(message: types.Message):
    prompt = await message.answer(
        "🛠 Напиши свою проблему или баг одним сообщением:",
        reply_markup=ReplyKeyboardRemove(),
    )
    waiting[message.from_user.id] = {"mode": "support", "prompt_id": prompt.message_id}


@dp.message(Command("ms"))
async def cmd_ms(message: types.Message):
    prompt = await message.answer(
        "💡 Напиши своё сообщение или идею одним сообщением:",
        reply_markup=ReplyKeyboardRemove(),
    )
    waiting[message.from_user.id] = {"mode": "ms", "prompt_id": prompt.message_id}


# ---------- антиспам + заявки ----------

@dp.message(F.text & ~F.text.startswith("/"), F.chat.type == "private")
async def handle_support_message(message: types.Message):
    user = message.from_user
    uid = user.id

    # Админ-ответы/команды
    if uid == ADMIN_ID:
        await handle_admin_reply(message)
        return

    # Мут?
    if is_muted(uid):
        try:
            await message.delete()
        except Exception:
            pass
        return

    # --- антиспам ---
    text_norm = (message.text or "").strip().lower()
    rec = spam.get(str(uid))
    if rec and rec.get("text") == text_norm:
        rec["count"] += 1
        rec["ids"].append(message.message_id)
        if rec["count"] >= 5:
            # удаляем 4 предыдущих + текущее
            for mid in rec["ids"][:-1]:
                try:
                    await bot.delete_message(chat_id=message.chat.id, message_id=mid)
                except Exception:
                    pass
            try:
                await message.delete()
            except Exception:
                pass
            spam.pop(str(uid), None)
            save_json(SPAM_FILE, spam)

            mute_user(uid, 60)  # авто-мут 1 минута
            try:
                await bot.send_message(
                    uid,
                    "🚫 Вы были замучены до истечения мута — 1 минут\n"
                    "Причина: спам одинаковыми сообщениями.",
                )
            except Exception:
                pass
            return
        else:
            spam[str(uid)] = rec
            save_json(SPAM_FILE, spam)
    else:
        spam[str(uid)] = {"text": text_norm, "ids": [message.message_id], "count": 1}
        save_json(SPAM_FILE, spam)

    # --- обычная заявка ---
    data = waiting.pop(uid, None)
    if not data:
        return

    mode = data["mode"]
    prompt_id = data["prompt_id"]

    name = user.first_name or "Игрок"
    username = f"@{user.username}" if user.username else "без username"
    label = "Поддержка" if mode == "support" else "Сообщение"

    text_to_admin = f"{label} от {name} ({username}):\n{message.text}\n\n🆔 {uid}"

    try:
        await bot.send_message(ADMIN_ID, text_to_admin)
    except Exception:
        return

    if mode == "support":
        edited = "✅ Сообщение отправлено в поддержку, в ближайшее время ответим"
    else:
        edited = "✅ Сообщение отправлено"

    try:
        await bot.delete_message(chat_id=message.chat.id, message_id=prompt_id)
    except Exception:
        pass

    try:
        await message.edit_text(edited)
    except Exception:
        await message.answer(edited)


# ---------- админ: ответ, мут, анмут ----------

async def handle_admin_reply(message: types.Message):
    text = (message.text or "").strip()

    # /mute 30m
    if text.startswith("/mute"):
        parts = text.split(maxsplit=1)
        if not message.reply_to_message or len(parts) < 2:
            await message.answer("Используй: ответь реплаем на заявку и напиши /mute 30m (1h, 1d, 1w, 1m, n)")
            return
        parsed = parse_duration(parts[1])
        if not parsed:
            await message.answer("Не понял срок. Примеры: 30m, 1h, 1d, 1w, 1m, n")
            return
        uid = extract_uid(message.reply_to_message.text or "")
        if not uid:
            await message.answer("Не нашёл ID игрока в сообщении. Ответь реплаем на заявку.")
            return
        sec, human = parsed
        mute_user(uid, sec)
        try:
            await bot.send_message(uid, f"🚫 Вы были замучены до истечения мута — {human}")
        except Exception:
            pass
        await message.answer(f"✅ Игрок замучен ({human}).")
        return

    # /unmute
    if text.startswith("/unmute"):
        if not message.reply_to_message:
            await message.answer("Ответь реплаем на заявку и напиши /unmute")
            return
        uid = extract_uid(message.reply_to_message.text or "")
        if not uid:
            await message.answer("Не нашёл ID игрока.")
            return
        if unmute_user(uid):
            try:
                await bot.send_message(uid, "✅ Вы были размучены.")
            except Exception:
                pass
            await message.answer("✅ Мут снят.")
        else:
            await message.answer("Игрок не в муте.")
        return

    # Обычный ответ игроку
    if not message.reply_to_message:
        return
    uid = extract_uid(message.reply_to_message.text or "")
    if not uid:
        return
    try:
        await bot.send_message(uid, f"📩 Ответ поддержки:\n{message.text}")
        await message.answer("✅ Ответ отправлен игроку.")
    except Exception as e:
        await message.answer(f"⚠️ Не удалось: {e}")


def extract_uid(text: str):
    for line in text.splitlines():
        if line.strip().startswith("🆔"):
            try:
                return int(line.split("🆔")[1].strip())
            except Exception:
                return None
    return None


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.end_headers()
        self.wfile.write(b"Bot is running")

    def log_message(self, *args):
        pass


def run_web():
    server = HTTPServer(("0.0.0.0", PORT), Handler)
    server.serve_forever()


async def main():
    threading.Thread(target=run_web, daemon=True).start()
    await dp.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())
