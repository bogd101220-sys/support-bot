import asyncio
import os
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

from aiogram import Bot, Dispatcher, F, types
from aiogram.filters import Command
from aiogram.types import ReplyKeyboardRemove

BOT_TOKEN = os.getenv("BOT_TOKEN")
ADMIN_ID = int(os.getenv("ADMIN_ID", "0"))
PORT = int(os.getenv("PORT", "8080"))

if not BOT_TOKEN:
    raise SystemExit("BOT_TOKEN не задан")

bot = Bot(token=BOT_TOKEN)
dp = Dispatcher()

# user_id -> {"mode": ..., "prompt_id": ...}  (в памяти)
waiting = {}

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


@dp.message(F.text & ~F.text.startswith("/"), F.chat.type == "private")
async def handle_support_message(message: types.Message):
    user = message.from_user
    uid = user.id

    if uid == ADMIN_ID:
        await handle_admin_reply(message)
        return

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
    except Exception as e:
        await message.answer(f"⚠️ Ошибка отправки админу: {e}")
        return

    if mode == "support":
        edited = "✅ Сообщение отправлено в поддержку, в ближайшее время ответим:"
    else:
        edited = "✅ Сообщение отправлено:"

    # Пытаемся отредактировать подсказку
    edited_ok = False
    try:
        await bot.edit_message_text(
            chat_id=message.chat.id,
            message_id=prompt_id,
            text=edited,
        )
        edited_ok = True
    except Exception:
        edited_ok = False

    # Если редактирование не вышло — удаляем подсказку и шлём новое
    if not edited_ok:
        try:
            await bot.delete_message(chat_id=message.chat.id, message_id=prompt_id)
        except Exception:
            pass
        await message.answer(edited)


async def handle_admin_reply(message: types.Message):
    if not message.reply_to_message:
        return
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
