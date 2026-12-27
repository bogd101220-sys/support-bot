import asyncio
import os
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
    "Здесь ты можешь задать вопрос поддержке.\n\n"
    "• Нажми «📝 Написать в поддержку» или введи /ms\n"
    "• Опиши свою проблему одним сообщением\n"
    "• Мы ответим тебе в этом чате\n\n"
    "По другим вопросам — /support"
)


@dp.message(Command("start"))
async def cmd_start(message: types.Message):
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
    await message.answer(
        "✍️ Напиши своё сообщение для поддержки одним сообщением:",
        reply_markup=ReplyKeyboardRemove(),
    )


@dp.message(F.text == "📝 Написать в поддержку")
async def btn_ms(message: types.Message):
    await cmd_ms(message)


@dp.message(F.text & ~F.text.startswith("/"))
async def handle_support_message(message: types.Message):
    user = message.from_user
    name = user.first_name or "Игрок"
    username = f"@{user.username}" if user.username else f"id {user.id}"

    text_to_admin = f"Поддержка/сообщение {name} ({username}):\n{message.text}"

    try:
        await bot.send_message(ADMIN_ID, text_to_admin)
        await message.answer(
            "✅ Сообщение отправлено в поддержку. Мы ответим здесь.",
            reply_markup=main_kb,
        )
    except Exception:
        await message.answer(
            "⚠️ Не удалось отправить. Попробуй позже.",
            reply_markup=main_kb,
        )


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
