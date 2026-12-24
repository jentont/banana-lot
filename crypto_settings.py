"""Owner-only Crypto Pay credentials, kept outside SQLite and its exports."""
import asyncio
import os
import re
import tempfile
import aiohttp


async def verify(token):
    async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=8)) as client:
        async with client.get('https://pay.crypt.bot/api/getMe',
                              headers={'Crypto-Pay-API-Token': token},
                              allow_redirects=False) as response:
            if response.status != 200:
                return False
            data = await response.json()
            return isinstance(data, dict) and data.get('ok') is True and bool(data.get('result'))


async def save_token(path, token, bot_token, *, sandbox=False):
    if token == bot_token or not re.fullmatch(r'[0-9]{1,16}:[A-Za-z0-9_-]{20,128}', token):
        return 'Нужен API-токен Crypto Pay. Настройки сохранены без изменений.'
    try:
        if sandbox:
            from testnet_pay import api
            if not await api(token,'getMe'):
                raise ValueError()
        elif not await verify(token):
            return 'Crypto Pay не подтвердил токен. Настройки не изменены.'
    except (aiohttp.ClientError, asyncio.TimeoutError, ValueError, OSError, AttributeError, KeyError, TypeError):
        if sandbox:return 'Testnet не подтвердил ключ. Нужен токен от @CryptoTestnetBot.'
        return 'Не удалось проверить токен. Повтори позже. Настройки не изменены.'
    try:
        with tempfile.NamedTemporaryFile(dir=path.parent, suffix='.key', delete=False) as tmp:
            try:
                tmp.write(token.encode('ascii'))
                tmp.flush()
                os.fsync(tmp.fileno())
            except OSError:
                tmp.close()
                os.unlink(tmp.name)
                raise
        try:
            os.replace(tmp.name, path)
        finally:
            if os.path.exists(tmp.name):
                os.unlink(tmp.name)
    except OSError:
        return 'Ошибка записи токена. Проверь права на каталог данных.'
    if sandbox:return 'Токен Testnet сохранён. Открой Пополнить → Crypto Pay · Testnet.'
    return 'Токен Crypto Pay проверен и сохранён. Пополнение по-прежнему через Stars.'
