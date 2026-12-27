import asyncio
import os
import re
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

from aiogram import Bot, Dispatcher, F, types
from aiogram.filters import Command
from aiogram.types import KeyboardButton, ReplyKeyboardMarkup, ReplyKeyboardRemove

BOT_TOKEN = os.getenv("BOT_TOKEN")
ADMIN_ID = int(os.getenv("ADMIN_ID", "0"))
PORT = int(os.getenv("PORT", "8080"))

if not BOT_TOKEN:
    raise SystemExit("BOT_TOKEN не задан")

bot = Bot(token=BOT_TOKEN)
dp = Dispatcher()

main_kb = ReplyKeyboardMarkup(
    keyboard=[
        [KeyboardButton(text="📖 Справка")],
        [KeyboardButton(text="📝 Написать в поддержку")],
    ],
    resize_keyboard=True,
)

SUPPORT_TEXT = (
    "📖 <b>Справка</b>\n\n"
    "Обращайся в поддержку только по <b>багам и проблемам</b>.\n"
    "Идеи и предложения лучше отправлять через /ms.\n\n"
    "Как написать:\n"
    "• Нажми «📝 Написать в поддержку» или введи /ms\n"
    "• Опиши проблему одним сообщением\n"
    "• Мы ответим тебе в этом чате"
)

# Пользователи, которые сейчас пишут в поддержку: {user_id: "ms"}
waiting = {}

# Ответы админа: {admin_message_id: user_id}
reply_map = {}


@dp.message(Command("start"))
async def cmd_start(message: types.Message):
    waiting.pop(message.from_user.id, None)
    await message.answer(
        f"Привет, {message.from_user.first_name}! 👋\n\n"
        "Я бот поддержки. Выбери действие на клавиатуре ниже.",
        reply_markup=main_kb,
    )


@dp.message(Command("support"))
async def cmd_support(message: types.Message):
    await message.answer(SUPPORT_TEXT, parse_mode="HTML")


@dp.message(F.text == "📖 Справка")
async def btn_support(message: types.Message):
    await cmd_support(message)


@dp.message(Command("ms"))
async def cmd_ms(message: types.Message):
    waiting[message.from_user.id] = "ms"
    await message.answer(
        "✍️ Напиши своё сообщение для поддержки одним сообщением:",
        reply_markup=ReplyKeyboardRemove(),
    )


@dp.message(F.text == "📝 Написать в поддержку")
async def btn_ms(message: types.Message):
    await cmd_ms(message)


# Сообщение от игрока в поддержку (только если он в режиме ожидания)
@dp.message(F.text & ~F.text.startswith("/"), F.chat.type == "private")
async def handle_support_message(message: types.Message):
    user = message.from_user
    uid = user.id

    # Если пишет админ — это может быть ответ игроку
    if uid == ADMIN_ID:
        await handle_admin_reply(message)
        return

    # Если игрок не нажимал /ms — подсказываем
    if uid not in waiting:
        await message.answer(
            "Чтобы написать в поддержку, нажми кнопку «📝 Написать в поддержку» "
            "или отправь команду /ms.",
            reply_markup=main_kb,
        )
        return

    mode = waiting.pop(uid)
    name = user.first_name or "Игрок"
    username = f"@{user.username}" if user.username else "без username"

    label = "Поддержка" if mode == "support" else "Сообщение"

    text_to_admin = (
        f"{label} от {name} ({username}):\n"
        f"{message.text}\n\n"
        f"🆔 {uid}"
    )

    try:
        sent = await bot.send_message(ADMIN_ID, text_to_admin)
        reply_map[sent.message_id] = uid
        await message.answer(
            "✅ Сообщение отправлено в поддержку. Мы ответим здесь.",
            reply_markup=main_kb,
        )
    except Exception:
        await message.answer(
            "⚠️ Не удалось отправить. Попробуй позже.",
            reply_markup=main_kb,
        )


async def handle_admin_reply(message: types.Message):
    """Админ отвечает реплаем на сообщение бота — пересылаем игроку."""
    if not message.reply_to_message:
        return

    target_msg_id = message.reply_to_message.message_id
    target_uid = reply_map.get(target_msg_id)

    if not target_uid:
        await message.answer("Не понял, кому ответить. Ответь реплаем на заявку.")
        return

    try:
        await bot.send_message(
            target_uid,
            f"📩 Ответ поддержки:\n{message.text}",
        )
        await message.answer("✅ Ответ отправлен игроку.")
    except Exception as e:
        await message.answer(f"⚠️ Не удалось отправить: {e}")


# --- фейковый веб-сервер для Render ---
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
