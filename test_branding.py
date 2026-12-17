import unittest
from unittest.mock import AsyncMock
from types import SimpleNamespace as NS
from telegram.error import BadRequest
from branding import apply_profile,admin_pack
from store import Store
from telegram_admin import Panel

class BrandingTests(unittest.IsolatedAsyncioTestCase):
    async def test_profile(self):
        store=Store(':memory:')
        bot=NS(id=88,set_my_name=AsyncMock(return_value=True),set_my_description=AsyncMock(return_value=True),set_my_short_description=AsyncMock(return_value=True),set_my_profile_photo=AsyncMock(return_value=True))
        await apply_profile(bot,store)
        await apply_profile(bot,store)
        self.assertEqual(bot.set_my_name.await_count,2)
        self.assertEqual(bot.set_my_description.await_count,2)
        self.assertEqual(bot.set_my_short_description.await_count,2)
        bot.set_my_profile_photo.assert_awaited_once()
        self.assertTrue(bot.set_my_profile_photo.call_args.args[0].photo.attach_uri)
    async def test_pack(self):
        bot=NS(username='examplebot',get_sticker_set=AsyncMock(side_effect=[BadRequest('STICKERSET_INVALID'),NS(stickers=[])]),create_new_sticker_set=AsyncMock())
        await admin_pack(bot,1)
        self.assertEqual(len(bot.create_new_sticker_set.call_args.args[3]),9)
    async def test_menu(self):
        msg=NS(photo=[NS(file_id='photo')],chat=NS(type='private',id=1),text='/admin')
        bot=NS(send_photo=AsyncMock(side_effect=[BadRequest('emoji'),msg]))
        panel=Panel(bot,Store(':memory:'),1)
        panel.icons={'📊':'123'}
        update=NS(effective_user=NS(id=1),effective_message=msg,callback_query=None)
        await panel.receive(update)
        self.assertEqual(bot.send_photo.await_count,2)
        options=bot.send_photo.call_args_list[0].kwargs['reply_markup'].inline_keyboard[0][0]
        self.assertEqual(options.icon_custom_emoji_id,'123')
        update.callback_query=NS(answer=AsyncMock(),data=options.callback_data,edit_message_media=AsyncMock(return_value=msg))
        await panel.receive(update)
        update.callback_query.edit_message_media.assert_awaited_once()
        self.assertIn('stats',panel.files)
