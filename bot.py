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

# user_id -> {"mode": "support"/"ms", "prompt_id": id сообщения-подсказки}
waiting = {}
reply_map = {}  # admin_message_id -> user_id


@dp.message(Command("start"))
async def cmd_start(message: types.Message):
    waiting.pop(message.from_user.id, None)
    await message.answer(
        START_TEXT,
        parse_mode="HTML",
        reply_markup=ReplyKeyboardRemove(),
    )


@dp.message(Command("support"))
async def cmd_support(message: types.Message):
    prompt = await message.answer(
        "🛠 Напиши свою проблему или баг одним сообщением:",
        reply_markup=ReplyKeyboardRemove(),
    )
    waiting[message.from_user.id] = {
        "mode": "support",
        "prompt_id": prompt.message_id,
    }


@dp.message(Command("ms"))
async def cmd_ms(message: types.Message):
    prompt = await message.answer(
        "💡 Напиши своё сообщение или идею одним сообщением:",
        reply_markup=ReplyKeyboardRemove(),
    )
    waiting[message.from_user.id] = {
        "mode": "ms",
        "prompt_id": prompt.message_id,
    }


@dp.message(F.text & ~F.text.startswith("/"), F.chat.type == "private")
async def handle_support_message(message: types.Message):
    user = message.from_user
    uid = user.id

    # Ответ админа игроку (реплаем)
    if uid == ADMIN_ID:
        await handle_admin_reply(message)
        return

    if uid not in waiting:
        return

    data = waiting.pop(uid)
    mode = data["mode"]
    prompt_id = data["prompt_id"]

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

        if mode == "support":
            edited = "✅ Сообщение отправлено в поддержку, в ближайшее время ответим:"
        else:
            edited = "✅ Сообщение отправлено:"

        # Редактируем сообщение-подсказку бота
        try:
            await bot.edit_message_text(
                chat_id=message.chat.id,
                message_id=prompt_id,
                text=edited,
            )
        except Exception:
            pass

    except Exception:
        pass


async def handle_admin_reply(message: types.Message):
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
