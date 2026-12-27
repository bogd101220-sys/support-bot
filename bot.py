import asyncio
import json
import os
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

from aiogram import Bot, Dispatcher, F, types
from aiogram.filters import Command
from aiogram.types import ReplyKeyboardRemove

BOT_TOKEN = os.getenv("BOT_TOKEN")
ADMIN_ID = int(os.getenv("ADMIN_ID", "0"))
PORT = int(os.getenv("PORT", "8080"))
STATE_FILE = "state.json"

if not BOT_TOKEN:
    raise SystemExit("BOT_TOKEN не задан")

bot = Bot(token=BOT_TOKEN)
dp = Dispatcher()

# --- состояние в файле ---
def load_state():
    if os.path.exists(STATE_FILE):
        try:
            with open(STATE_FILE, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            return {}
    return {}

def save_state(state):
    with open(STATE_FILE, "w", encoding="utf-8") as f:
        json.dump(state, f)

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


@dp.message(Command("start"))
async def cmd_start(message: types.Message):
    state = load_state()
    state.pop(str(message.from_user.id), None)
    save_state(state)
    await message.answer(START_TEXT, parse_mode="HTML", reply_markup=ReplyKeyboardRemove())


@dp.message(Command("support"))
async def cmd_support(message: types.Message):
    prompt = await message.answer(
        "🛠 Напиши свою проблему или баг одним сообщением:",
        reply_markup=ReplyKeyboardRemove(),
    )
    state = load_state()
    state[str(message.from_user.id)] = {"mode": "support", "prompt_id": prompt.message_id}
    save_state(state)


@dp.message(Command("ms"))
async def cmd_ms(message: types.Message):
    prompt = await message.answer(
        "💡 Напиши своё сообщение или идею одним сообщением:",
        reply_markup=ReplyKeyboardRemove(),
    )
    state = load_state()
    state[str(message.from_user.id)] = {"mode": "ms", "prompt_id": prompt.message_id}
    save_state(state)


@dp.message(F.text & ~F.text.startswith("/"), F.chat.type == "private")
async def handle_support_message(message: types.Message):
    user = message.from_user
    uid = user.id
    state = load_state()

    if uid == ADMIN_ID:
        await handle_admin_reply(message)
        return

    data = state.pop(str(uid), None)
    if not data:
        return

    mode = data["mode"]
    prompt_id = data["prompt_id"]
    save_state(state)

    name = user.first_name or "Игрок"
    username = f"@{user.username}" if user.username else "без username"
    label = "Поддержка" if mode == "support" else "Сообщение"

    text_to_admin = f"{label} от {name} ({username}):\n{message.text}\n\n🆔 {uid}"

    try:
        await bot.send_message(ADMIN_ID, text_to_admin)
    except Exception as e:
        await message.answer(f"⚠️ Ошибка отправки админу: {e}")
        return

    if mode == "support":
        edited = "✅ Сообщение отправлено в поддержку, в ближайшее время ответим:"
    else:
        edited = "✅ Сообщение отправлено:"

    try:
        await bot.edit_message_text(
            chat_id=message.chat.id,
            message_id=prompt_id,
            text=edited,
        )
    except Exception as e:
        # Если редактирование не удалось — отправляем новое сообщение
        await message.answer(edited)
        # И сообщаем тебе об ошибке
        try:
            await bot.send_message(ADMIN_ID, f"⚠️ Не удалось отредактировать: {e}")
        except Exception:
            pass


async def handle_admin_reply(message: types.Message):
    if not message.reply_to_message:
        return
    # Если ты отвечаешь реплаем на заявку — шлём игроку
    # ID игрока хранится в конце текста (🆔 ...)
    txt = message.reply_to_message.text or ""
    uid = None
    for line in txt.splitlines():
        if line.strip().startswith("🆔"):
            try:
                uid = int(line.split("🆔")[1].strip())
            except Exception:
                pass
    if not uid:
        return
    try:
        await bot.send_message(uid, f"📩 Ответ поддержки:\n{message.text}")
        await message.answer("✅ Ответ отправлен игроку.")
    except Exception as e:
        await message.answer(f"⚠️ Не удалось: {e}")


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
