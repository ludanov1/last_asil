import asyncio
import logging
from datetime import datetime, timezone
import aiohttp
from aiogram import Bot, Dispatcher, types, F
from aiogram.filters import Command
from aiogram.utils.keyboard import InlineKeyboardBuilder

# === НАСТРОЙКИ ===
BOT_TOKEN = "9299198926:AAFsIYkGtyea_Sk4Wn4QqL8sy5I3ncl5pWw"
LAP_API_KEY = "lap_WiIvT8nh3022loCLsUWZfYdyqXZYZpbAq0LVyv7yTJ0"  # Ключ из панели Last Asylum Tracker
BASE_URL = "https://api.lastasylumtracker.com/v1"

# Cloudflare блокирует стандартный User-Agent Python, поэтому задаём свой
HEADERS = {
    "Authorization": f"Bearer {LAP_API_KEY}",
    "User-Agent": "LastAsylumTrackerBot/1.0 (TelegramBot)"
}

logging.basicConfig(level=logging.INFO)
bot = Bot(token=BOT_TOKEN)
dp = Dispatcher()


# === ВСПОМОГАТЕЛЬНЫЕ ФУНКЦИИ ===

def format_time_ago(unix_ts: int | None) -> str:
    """Переводит Unix-время в читаемый вид (сколько времени прошло)."""
    if not unix_ts:
        return "неизвестно"
    diff = int(datetime.now(timezone.utc).timestamp()) - unix_ts
    if diff < 60:
        return "только что"
    if diff < 3600:
        return f"{diff // 60} мин. назад"
    if diff < 86400:
        return f"{diff // 3600} ч. назад"
    return f"{diff // 86400} дн. назад"


async def api_get(endpoint: str) -> tuple[int, dict]:
    """Выполняет GET-запрос к API трекера."""
    url = f"{BASE_URL}{endpoint}"
    async with aiohttp.ClientSession() as session:
        async with session.get(url, headers=HEADERS, timeout=15) as resp:
            try:
                data = await resp.json()
            except Exception:
                data = {"error": await resp.text()}
            return resp.status, data


# === КОМАНДЫ БОТА ===

@dp.message(Command("start"))
async def cmd_start(message: types.Message):
    kb = InlineKeyboardBuilder()
    kb.button(text="🔍 Поиск игрока / отрядов", callback_data="help_player")
    kb.button(text="🏰 Альянс (актив и щиты)", callback_data="help_alliance")
    kb.button(text="📊 Лимит запросов API", callback_data="check_quota")
    kb.adjust(1)

    await message.answer(
        "👋 **Бот Last Asylum Tracker**\n\n"
        "**Доступные команды:**\n"
        "• `/player <UID или Ник>` — профиль игрока\n"
        "• `/player <Сервер> <Ник>` — точный поиск по серверу\n"
        "• `/squads <UID>` — отряды игрока (герои и тиры)\n"
        "• `/alliance <Сервер> <Тег>` — актив и щиты альянса\n"
        "• `/quota` — остаток запросов API на сегодня",
        parse_mode="Markdown",
        reply_markup=kb.as_markup()
    )


@dp.message(Command("quota"))
async def cmd_quota(message: types.Message):
    status, data = await api_get("/quota")
    if status != 200:
        await message.answer(f"❌ Ошибка API ({status}): `{data}`", parse_mode="Markdown")
        return

    q = data.get("quota", data)
    await message.answer(
        f"📊 **Квота API на сегодня:**\n"
        f"• Использовано: `{q.get('used')} / {q.get('limit')}`\n"
        f"• Осталось: `{q.get('remaining')}`\n"
        f"• Pro-статус: `{'Да' if q.get('pro') else 'Нет'}`\n"
        f"• Сброс: `{q.get('resets', '00:00 UTC')}`",
        parse_mode="Markdown"
    )


@dp.message(Command("player"))
async def cmd_player(message: types.Message):
    args = message.text.split()[1:]
    if not args:
        await message.answer(
            "⚠️ Укажите UID или ник.\nПримеры:\n"
            "`/player 145563254785`\n"
            "`/player PlayerNick`\n"
            "`/player 324 PlayerNick`",
            parse_mode="Markdown"
        )
        return

    wait_msg = await message.answer("⏳ Запрашиваю профиль...")

    if len(args) == 1 and args[0].isdigit():
        endpoint = f"/players/{args[0]}"
    elif len(args) >= 2 and args[0].isdigit():
        server = args[0]
        name = " ".join(args[1:])
        endpoint = f"/players/{server}/{name}"
    else:
        name = " ".join(args)
        endpoint = f"/players/name/{name}"

    status, data = await api_get(endpoint)

    if status == 404:
        await wait_msg.edit_text("❌ Игрок не найден в базе трекера.")
        return

    if status == 409:
        matches = data.get("matches", [])
        lines = ["⚠️ **Найдено несколько игроков с этим ником:**\n"]
        for m in matches[:10]:
            lines.append(f"• Сервер `{m.get('server')}` | **{m.get('nick', m.get('name'))}** — UID: `{m.get('uid')}`")
        lines.append("\nПовторите поиск по UID: `/player <UID>`")
        await wait_msg.edit_text("\n".join(lines), parse_mode="Markdown")
        return

    if status != 200:
        await wait_msg.edit_text(f"❌ Ошибка API ({status}): `{data}`", parse_mode="Markdown")
        return

    uid = data.get("uid")
    nick = data.get("nick", "Без имени")
    kid = data.get("kid", "?")
    power = f"{data.get('power', 0):,}".replace(",", " ")
    kills = f"{data.get('kills', 0):,}".replace(",", " ")

    # 1. Уровень святилища (плоский ключ или вложенный)
    sanc_obj = data.get("sanctuary") if isinstance(data.get("sanctuary"), dict) else {}
    sanc_lv = (
        data.get("sanctuary_lv")
        or data.get("sanctuary_level")
        or sanc_obj.get("lv")
        or sanc_obj.get("level")
        or "?"
    )

    # 2. Альянс (плоские ключи или вложенный объект)
    all_obj = data.get("alliance") if isinstance(data.get("alliance"), dict) else {}
    all_tag = (
        data.get("alliance_abbreviation")
        or data.get("alliance_tag")
        or all_obj.get("abbreviation")
        or all_obj.get("tag")
    )
    all_name = (
        data.get("alliance_name")
        or (data.get("alliance") if isinstance(data.get("alliance"), str) else None)
        or all_obj.get("name")
    )
    if all_tag and all_name:
        all_str = f"[{all_tag}] {all_name}"
    elif all_name or all_tag:
        all_str = f"[{all_tag}]" if all_tag else all_name
    else:
        all_str = "Без альянса"

    # 3. Координаты (из корня или вложенные)
    coord_obj = data.get("coordinates") if isinstance(data.get("coordinates"), dict) else {}
    x = data.get("x") if data.get("x") is not None else coord_obj.get("x")
    y = data.get("y") if data.get("y") is not None else coord_obj.get("y")
    coord_str = f"X:{x} Y:{y}" if x is not None and y is not None else "Скрыты (нет на карте)"


    age_sec = data.get("age_seconds", 0)
    fresh_str = "актуально" if age_sec == 0 else f"кэш ({age_sec // 60} мин. назад)"

    text = (
        f"👤 **{nick}** (UID: `{uid}`)\n"
        f"🌍 **Сервер:** #{kid} | 📍 `{coord_str}`\n"
        f"🏰 **Альянс:** {all_str}\n"
        f"🏛 **Убежище:** Ур. {sanc_lv}\n"
        f"⚔️ **Сила:** `{power}`\n"
        f"💀 **Убийства:** `{kills}`\n"
        f"🕒 _Данные: {fresh_str}_"
    )

    kb = InlineKeyboardBuilder()
    kb.button(text="🛡 Показать отряды", callback_data=f"squads:{uid}")

    await wait_msg.edit_text(text, parse_mode="Markdown", reply_markup=kb.as_markup())


@dp.message(Command("squads"))
async def cmd_squads(message: types.Message):
    args = message.text.split()
    if len(args) < 2 or not args[1].isdigit():
        await message.answer("⚠️ Укажите цифровой UID игрока. Пример:\n`/squads 145563254785`", parse_mode="Markdown")
        return

    await send_squads_info(message, args[1])


@dp.callback_query(F.data.startswith("squads:"))
async def cb_squads(callback: types.CallbackQuery):
    uid = callback.data.split(":")[1]
    await callback.answer("Загружаю отряды...")
    await send_squads_info(callback.message, uid)


async def send_squads_info(message: types.Message, uid: str):
    status, data = await api_get(f"/players/{uid}/squads")
    if status != 200:
        await message.answer(f"❌ Не удалось получить отряды (код {status}).")
        return

    squads = data.get("squads", [])
    if not squads:
        await message.answer(f"📭 У игрока `{uid}` нет сохранённых данных об отрядах.", parse_mode="Markdown")
        return

    lines = [f"🛡 **Отряды игрока** `{uid}`:\n"]
    for sq in squads:
        slot = sq.get("squad", "?")
        sq_power = f"{sq.get('power', 0):,}".replace(",", " ")
        soldiers = f"{sq.get('soldiers', 0):,}".replace(",", " ")

        heroes_list = []
        for h in sq.get("heroes", []):
            h_name = h.get("name", "Герой")
            tier = h.get("troop_tier")
            heroes_list.append(f"{h_name} (T{tier})" if tier else h_name)

        heroes_str = " + ".join(heroes_list) if heroes_list else "Нет героев"
        seen = format_time_ago(sq.get("seen_at"))

        lines.append(
            f"**Слот {slot}:** {heroes_str}\n"
            f"└ Сила: `{sq_power}` | Войска: `{soldiers}` _(замечен: {seen})_"
        )

    await message.answer("\n".join(lines), parse_mode="Markdown")


@dp.message(Command("alliance"))
async def cmd_alliance(message: types.Message):
    args = message.text.split()[1:]
    if not args:
        await message.answer(
            "⚠️ Укажите сервер и тег альянса (или название).\nПримеры:\n"
            "`/alliance 324 NML`\n"
            "`/alliance НазваниеАльянса`",
            parse_mode="Markdown"
        )
        return

    wait_msg = await message.answer("⏳ Загружаю состав альянса...")

    if len(args) >= 2 and args[0].isdigit():
        server = args[0]
        tag = args[1].strip("[]")
        endpoint = f"/alliances/{server}/{tag}"
    else:
        name = " ".join(args)
        endpoint = f"/alliances/name/{name}"

    status, data = await api_get(endpoint)

    if status == 404:
        await wait_msg.edit_text("❌ Альянс не найден.")
        return

    if status == 409:
        matches = data.get("matches", [])
        lines = ["⚠️ **Найдено несколько альянсов:**\n"]
        for m in matches[:10]:
            lines.append(f"• Сервер `{m.get('server')}` | `[{m.get('tag')}]` {m.get('name')}")
        lines.append("\nУточните запрос: `/alliance <Сервер> <Тег>`")
        await wait_msg.edit_text("\n".join(lines), parse_mode="Markdown")
        return

    if status != 200:
        await wait_msg.edit_text(f"❌ Ошибка API ({status}): `{data}`", parse_mode="Markdown")
        return

    a_name = data.get("name", "Альянс")
    a_tag = data.get("abbreviation", "")
    a_lv = data.get("level", "?")
    members = data.get("members", [])

    members_sorted = sorted(members, key=lambda x: x.get("active") or 0, reverse=True)

    no_shield_list = []
    shielded_count = 0
    latest_scan = 0

    for m in members_sorted:
        shielding = m.get("shielding")
        scan_ts = m.get("shield_scanned_at") or 0
        if scan_ts > latest_scan:
            latest_scan = scan_ts

        if shielding == 1:
            shielded_count += 1
        elif shielding == 0:
            no_shield_list.append(m)

    scan_info = format_time_ago(latest_scan) if latest_scan else "нет данных с карты"

    header = (
        f"🏰 **[{a_tag}] {a_name}** (Ур. {a_lv})\n"
        f"👥 Участников: `{len(members)}` | 🛡 Под щитом: `{shielded_count}` | ⚠️ Без щита: `{len(no_shield_list)}`\n"
        f"🗺 *Скан щитов на карте: {scan_info}*\n\n"
    )

    lines = [header]
    if no_shield_list:
        lines.append("🚨 **Без щита на карте:**")
        for m in no_shield_list[:15]:
            coords = f"({m.get('x')}:{m.get('y')})" if m.get("x") is not None else ""
            lines.append(f"• `{m.get('name')}` {coords} — Актив: `{m.get('active', 0)}`")
        if len(no_shield_list) > 15:
            lines.append(f"*...и ещё {len(no_shield_list) - 15} чел.*")
        lines.append("")

    lines.append("🔥 **Топ активности за неделю (макс. 2195):**")
    for m in members_sorted[:10]:
        act = m.get("active", 0)
        tech = m.get("daily_tech", 0)
        sh_icon = "🛡" if m.get("shielding") == 1 else ("⚠️" if m.get("shielding") == 0 else "❓")
        lines.append(f"{sh_icon} **{m.get('name')}** — Актив: `{act}` | Тех: `{tech}`")

    await wait_msg.edit_text("\n".join(lines), parse_mode="Markdown")


# === КНОПКИ ПОМОЩИ ===

@dp.callback_query(F.data == "help_player")
async def cb_help_player(callback: types.CallbackQuery):
    await callback.message.answer(
        "Отправьте команду:\n"
        "`/player 145563254785` — поиск по UID\n"
        "`/player НикИгрока` — поиск по нику",
        parse_mode="Markdown"
    )
    await callback.answer()


@dp.callback_query(F.data == "help_alliance")
async def cb_help_alliance(callback: types.CallbackQuery):
    await callback.message.answer(
        "Отправьте команду:\n"
        "`/alliance 1 NML` — где `1` это номер сервера, а `NML` тег альянса",
        parse_mode="Markdown"
    )
    await callback.answer()


@dp.callback_query(F.data == "check_quota")
async def cb_check_quota(callback: types.CallbackQuery):
    await callback.answer()
    await cmd_quota(callback.message)


# === ЗАПУСК ===

async def main():
    await bot.delete_webhook(drop_pending_updates=True)
    await dp.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())
