import asyncio

import tgrtmp
from pytdbot import Client, types

client = Client(
    token="TOKEN",  # Your bot token from @BotFather
    api_id=0,  # From https://my.telegram.org/apps
    api_hash="API_HASH",
    files_directory="BotDB",  # Path where to store TDLib files
    database_encryption_key="1234tgrtmp$",
)

URL = "rtmps://dc4-1.rtmp.t.me/s/"
KEY = "YOUR_STREAM_KEY"
ADMIN = 123456789  # Your user id
player = None


def buttons():
    names = ("Play" if player.paused else "Pause", "Next", "Stop")
    return types.ReplyMarkupInlineKeyboard(
        rows=[
            [
                types.InlineKeyboardButton(
                    text=name,
                    type=types.InlineKeyboardButtonTypeCallback(data=name.encode()),
                )
                for name in names
            ]
        ]
    )


@client.on_message()
async def start(c: Client, message: types.Message):
    global player
    if message.from_id != ADMIN or message.text != "/live":
        return
    if player and not player.stopped:
        return await message.reply_text("It is live already.")

    player = tgrtmp.publish("movie.mp4", URL, KEY, playlist=["next.mp4"])
    await message.reply_text("Live!", reply_markup=buttons())


@client.on_updateNewCallbackQuery()
async def press(c: Client, query: types.UpdateNewCallbackQuery):
    if query.sender_user_id != ADMIN or not player or player.stopped:
        return

    match query.payload.data:
        case b"Pause":
            player.pause()
        case b"Play":
            player.play()
        case b"Next":
            player.next()
        case b"Stop":
            await asyncio.to_thread(player.stop)

    await c.answerCallbackQuery(callback_query_id=query.id)
    if not player.stopped:
        await c.editMessageReplyMarkup(
            chat_id=query.chat_id, message_id=query.message_id, reply_markup=buttons()
        )


asyncio.run(client.run())
