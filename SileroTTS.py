#░░░███░███░███░███░███
#░░░░░█░█░░░░█░░█░░░█░█
#░░░░█░░███░░█░░█░█░█░█
#░░░█░░░█░░░░█░░█░█░█░█
#░░░███░███░░█░░███░███

__version__ = (1, 1, 0)

import asyncio
import io
import logging
import re

from telethon.tl.custom import Message
from telethon.tl.types import DocumentAttributeAudio

from .. import loader, utils

logger = logging.getLogger(__name__)

SILERO_USERNAME = "@silero_voice_bot"
SUB_PROMPT_RE = re.compile(r"Подпишись на канал новостей бота: @([a-zA-Z][a-zA-Z0-9_]{4,30})")

@loader.tds
class SileroTTSMod(loader.Module):
    """Бубубубубубубубубубубубубубубубубубубубубубубубубубубубубубубубубубубубубубубубубубубу"""
    strings = {
        "name": "SileroTTS",
        "no_args": "Нечего обрабатывать. Вы не указали текст для озвучки",
        "no_audio": "Не удалось озвучить: в ответе от бота не оказалось файла",
        "bot_is_not_responding": "Не удалось дождаться ответа от бота. Попробуйте позже",
        "processing": "Обрабатываю...",
        "sub": (
            "Для работы команды подпишитесь на @{channel}."
            "После подписки вы сможете пользоваться модулем и снова ввести команду <code>{command}</code>"
        ),
    }
    
    async def _to_voice(self, result: Message):
        """Всегда перегоняет медиа от бота в ogg/opus гс. Возвращает (файл, атрибуты) или None."""
        if not getattr(result, "media", None):
            return None

        try:
            data = await self.client.download_media(result, file=bytes)
            if not data:
                return None
            proc = await asyncio.create_subprocess_exec(
                "ffmpeg", "-hide_banner", "-loglevel", "error", "-i", "pipe:0",
                "-vn", "-map_metadata", "-1", "-c:a", "libopus", "-b:a", "48k",
                "-ar", "48000", "-ac", "1", "-application", "voip", "-f", "ogg", "pipe:1",
                stdin=asyncio.subprocess.PIPE,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
            )
            out, err = await asyncio.wait_for(proc.communicate(data), timeout=60)
            if proc.returncode != 0 or not out:
                logger.error("ffmpeg failed: %s", err.decode(errors="ignore"))
                return None
            duration = self._duration(out)
        except Exception:
            logger.exception("Failed to convert audio to voice")
            return None

        buf = io.BytesIO(out)
        buf.name = "voice.ogg"
        return buf, [DocumentAttributeAudio(duration=duration, voice=True)]

    @staticmethod
    def _duration(data: bytes) -> int:
        """Длительность ogg/opus по granule position последней страницы (48 кГц)."""
        try:
            i = data.rfind(b"OggS")
            granule = int.from_bytes(data[i + 6:i + 14], "little")
            return max(1, round(granule / 48000))
        except Exception:
            return 0

    async def _process_tts(self, message: Message, tts_text: str, caption: str = ""):
        async with self.client.conversation(SILERO_USERNAME) as conv:
            for _ in range(2):
                await conv.send_message(tts_text)

                try:
                    result: Message = await conv.get_response()
                except TimeoutError:
                    return await utils.answer(message, self.strings["bot_is_not_responding"])

                await conv.mark_read()

                if _match := SUB_PROMPT_RE.search(result.text):
                    click = await result.click()

                    if click.message == "Вас нет в списке подписчиков.":
                        return await utils.answer(message, self.strings["sub"].format(channel=_match.group(1), command=message.message))

                    elif click.message == "Успешно!":
                        continue

                else:
                    break
        
        if not result.media:
            return await utils.answer(message, self.strings["no_audio"])
        
        if message.out:
            await message.delete()

        reply_to = getattr(message.reply_to, "reply_to_msg_id", None)

        if converted := await self._to_voice(result):
            file, attrs = converted
            return await self.client.send_file(
                message.chat_id, file, caption=caption, voice_note=True,
                attributes=attrs, reply_to=reply_to,
            )

        return await self.client.send_message(message.chat_id, caption, file=result.media, reply_to=reply_to)


    @loader.command()
    async def tts(self, message: Message):
        """[текст] - озвучить текст"""
        text = utils.get_args_raw(message)

        if not text:
            return await utils.answer(message, self.strings["no_args"])

        return await self._process_tts(message, text)

    @loader.command()
    async def ttst(self, message: Message):
        """[текст для озвучки] / [подпись] - озвучить текст и оставить подпись под гс

        .ttst текст - оставит в подписи озвученный текст
        .ttst текст / подпись - оставит в подписи ваш собственный текст"""
        args = utils.get_args_html(message)

        if not args:
            return await utils.answer(message, self.strings["no_args"])
        
        if len(args := args.split("/", maxsplit=1)) < 2:
            text = args[0]
            caption = text
        else:
            text, caption = args

        return await self._process_tts(message, text, caption)

