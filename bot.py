import asyncio
import io
import json
import logging
import os
import random
import time
from dataclasses import dataclass
from typing import Dict, List, Optional, Tuple

import aiosqlite
from aiogram import Bot, Dispatcher, F, Router
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from aiogram.filters import Command, CommandStart
from aiogram.types import (
    BufferedInputFile,
    CallbackQuery,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    KeyboardButton,
    Message,
    ReplyKeyboardMarkup,
)
from PIL import Image, ImageDraw, ImageEnhance, ImageFont

# =====================================================================
# НАСТРОЙКИ БОТА
# =====================================================================
BOT_TOKEN = os.getenv("BOT_TOKEN", "ВСТАВЬ_СЮДА_СВОЙ_ТОКЕН_ОТ_BOTFATHER")
CARDS_DIR = "cards"
DB_PATH = "hryak_cards.db"
COOLDOWN_SECONDS = 3 * 3600  # 3 часа кулдаун на /hryak
SHOP_ROLL_PRICE = 50         # Цена внеочередного куска в желудях
DUPLICATE_REWARD = 15        # Награда за повторный кусок
COMPLETE_REWARD_ACORNS = 100 # Награда за сбор всего пазла (жёлуди)
PAGE_SIZE = 8                # Карточек на одной странице в /my

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
)
logger = logging.getLogger("hryak_bot")


# =====================================================================
# КОНФИГУРАЦИЯ РЕДКОСТЕЙ И СПИСОК 34 МЕМНЫХ ХРЯКОВ
# =====================================================================
RARITY_CONFIG = {
    "common": {
        "name": "Обычный",
        "emoji": "⚪",
        "grid": (2, 2),   # cols, rows -> 4 куска
        "weight": 55,
        "score": 100,
        "color": (130, 140, 150),
    },
    "rare": {
        "name": "Редкий",
        "emoji": "🔵",
        "grid": (3, 2),   # cols, rows -> 6 кусков
        "weight": 30,
        "score": 250,
        "color": (52, 152, 219),
    },
    "epic": {
        "name": "Эпический",
        "emoji": "🟣",
        "grid": (3, 3),   # cols, rows -> 9 кусков
        "weight": 12,
        "score": 600,
        "color": (155, 89, 182),
    },
    "legendary": {
        "name": "Легендарный",
        "emoji": "🟡",
        "grid": (3, 3),   # cols, rows -> 9 кусков
        "weight": 3,
        "score": 1500,
        "color": (241, 196, 15),
    },
}


@dataclass
class CardMeta:
    card_id: int
    title: str
    rarity: str
    description: str
    image_path: Optional[str] = None


# Ровно 34 уникальные мемные карточки:
# 18 Обычных (1..18), 9 Редких (19..27), 5 Эпических (28..32), 2 Легендарные (33..34)
CARDS_CATALOG: List[CardMeta] = [
    # --- 18 ОБЫЧНЫХ (2x2 = 4 куска, шанс 55%) ---
    CardMeta(1, "Хряк с чёлкой-полубоксом", "common", "Только вышел из барбершопа, смотрит на всех свысока и поправляет пробор."),
    CardMeta(2, "Сонный хряк в понедельник", "common", "Будильник прозвенел 6 раз, но он всё ещё морально лежит в тёплом сене."),
    CardMeta(3, "Хряк после шашлыков", "common", "Переел маринованного лука и картошки, теперь перекатывается вместо ходьбы."),
    CardMeta(4, "Хряк в маршрутке у окна", "common", "Прислонился пятаком к холодному стеклу и грустит под осенний дождик."),
    CardMeta(5, "Хряк с пакетом из Пятёрочки", "common", "Несёт домой батон, майонез и акционные сосиски с видом победителя."),
    CardMeta(6, "Хряк на даче в шлёпках", "common", "Надел носки под сланцы и пошёл инспектировать грядки с кабачками."),
    CardMeta(7, "Хряк-студент перед парой", "common", "За 5 минут до зачёта пытается прочитать конспект, который даже не открывал."),
    CardMeta(8, "Хряк с полным ртом жёлудей", "common", "Щёки раздулись до критического размера, но делиться он категорически отказывается."),
    CardMeta(9, "Хряк в тёплом пледе", "common", "Замотался в кокон и пьёт горячий какао, игнорируя все звонки."),
    CardMeta(10, "Хряк-огородник", "common", "Выкопал три ведра картошки и считает себя главным агрономом района."),
    CardMeta(11, "Хряк после бани", "common", "Красный, распаренный и максимально довольный жизнью с веником под мышкой."),
    CardMeta(12, "Хряк-геймер в 3 ночи", "common", "Говорит «последняя катка и спать», хотя на часах уже рассвет."),
    CardMeta(13, "Хряк в очереди в поликлинику", "common", "Он просто спросить, но сидит под дверью терапевта с 6 утра."),
    CardMeta(14, "Хряк с арбузной коркой", "common", "Доел сладкую мякоть до самой зелёной кожуры и ни о чём не жалеет."),
    CardMeta(15, "Хряк на рыбалке без клёва", "common", "Сидит с удочкой четыре часа, поймал старый сапог, но говорит, что главное — процесс."),
    CardMeta(16, "Хряк в зимней шапке-ушанке", "common", "Завязал уши под подбородком — теперь ему не страшен никакой мороз."),
    CardMeta(17, "Хряк с бутербродом колбасой вниз", "common", "Смотрит на пол с выражением вселенской скорби и философского принятия."),
    CardMeta(18, "Хряк-домосед", "common", "Отменил все планы на выходные, чтобы профессионально лежать на диване."),

    # --- 9 РЕДКИХ (3x2 = 6 кусков, шанс 30%) ---
    CardMeta(19, "Хряк на суете", "rare", "Два телефона, три перекуса на ходу и вечный движ без секунды покоя."),
    CardMeta(20, "Хряк-темщик", "rare", "Знает, где взять жёлуди дешевле и продать дороже уже к вечеру."),
    CardMeta(21, "Хряк в спортивках Абибас", "rare", "Три полоски на штанах автоматически прибавляют +50 к скорости бега по двору."),
    CardMeta(22, "Хряк-шашлычник 80 уровня", "rare", "Определяет готовность углей одним взглядом и никому не даёт махать картонкой."),
    CardMeta(23, "Хряк-философ на пеньке", "rare", "Смотрит в закат и размышляет, кто первым придумал хрюкать."),
    CardMeta(24, "Хряк-механик в гараже", "rare", "Весь в мазуте, с гаечным ключом на 13 и легендарной фразой «ща всё сделаем»."),
    CardMeta(25, "Хряк на самокате", "rare", "Летит по тротуару со скоростью ветра, уши развеваются как плащ супергероя."),
    CardMeta(26, "Хряк-диджей на сельской дискотеке", "rare", "Крутит бас-треки так, что вибрирует даже забор соседнего огорода."),
    CardMeta(27, "Хряк в солнцезащитных очках ночью", "rare", "Слишком крут для этого освещения, стиль важнее видимости."),

    # --- 5 ЭПИЧЕСКИХ (3x3 = 9 кусков, шанс 12%) ---
    CardMeta(28, "Хряк-сигма", "epic", "Ледяной взгляд, идеальная линия челюсти и ноль эмоций при виде пустой кормушки."),
    CardMeta(29, "Кибер-хряк 2077", "epic", "Пятак с неоновой подсветкой и встроенный сканер элитных трюфелей."),
    CardMeta(30, "Хряк-качок после протеина", "epic", "Жмёт от груди мешок комбикорма и не пропускает день копыт."),
    CardMeta(31, "Хряк-мафиози в шляпе", "epic", "Делает предложение, от которого невозможно отказаться — особенно если речь о жёлудях."),
    CardMeta(32, "Хряк-сенсей в кимоно", "epic", "Постиг дзен, ловит мух палочками и учит молодых поросят искусству тихого хрюка."),

    # --- 2 ЛЕГЕНДАРНЫЕ (3x3 = 9 кусков, шанс 3%) ---
    CardMeta(33, "Золотой Боров", "legendary", "Отлит из чистого 999-пробного золота. Приносит несметное богатство и удачу в дропах."),
    CardMeta(34, "Древний Хряк", "legendary", "Первородный дух леса, помнящий времена, когда жёлуди были размером с тыкву."),
]

CARDS_BY_ID: Dict[int, CardMeta] = {c.card_id: c for c in CARDS_CATALOG}


# =====================================================================
# АВТО-ПОДХВАТ КАРТИНОК ИЗ ПАПКИ cards/*.jpg
# =====================================================================
def scan_and_bind_images() -> int:
    """Сканирует папку cards/, сортирует .jpg/.JPG по имени и привязывает к 34 карточкам."""
    if not os.path.exists(CARDS_DIR):
        os.makedirs(CARDS_DIR, exist_ok=True)
        logger.warning("Папка '%s' не найдена — создана пустая папка. Будут использоваться заглушки.", CARDS_DIR)
        return 0

    jpg_files = sorted(
        f for f in os.listdir(CARDS_DIR)
        if os.path.isfile(os.path.join(CARDS_DIR, f)) and f.lower().endswith(".jpg")
    )

    bound_count = 0
    for idx, card in enumerate(CARDS_CATALOG):
        if idx < len(jpg_files):
            card.image_path = os.path.join(CARDS_DIR, jpg_files[idx])
            bound_count += 1
        else:
            card.image_path = None

    logger.info(
        "Найдено .jpg файлов в '%s': %d. Привязано к карточкам: %d/%d.",
        CARDS_DIR,
        len(jpg_files),
        bound_count,
        len(CARDS_CATALOG),
    )
    return bound_count


# =====================================================================
# РАБОТА С ИЗОБРАЖЕНИЯМИ (PILLOW)
# =====================================================================
def _load_font(size: int) -> ImageFont.ImageFont:
    font_candidates = [
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
        "arialbd.ttf",
        "arial.ttf",
    ]
    for path in font_candidates:
        if os.path.exists(path):
            try:
                return ImageFont.truetype(path, size=size)
            except Exception:
                pass
    return ImageFont.load_default()


def load_or_generate_card_image(card: CardMeta) -> Image.Image:
    """Загружает .jpg карточки или генерирует красивую цветную заглушку через Pillow."""
    if card.image_path and os.path.exists(card.image_path):
        try:
            with Image.open(card.image_path) as img:
                return img.convert("RGB")
        except Exception as e:
            logger.error("Ошибка чтения файла %s: %s. Генерирую заглушку.", card.image_path, e)

    # Генерация цветной заглушки 900x900
    w, h = 900, 900
    base_color = RARITY_CONFIG[card.rarity]["color"]
    rng = random.Random(card.card_id * 777)

    bg = Image.new("RGB", (w, h), base_color)
    draw = ImageDraw.Draw(bg)

    # Декоративные круги и полосы на фоне
    for _ in range(12):
        cx = rng.randint(0, w)
        cy = rng.randint(0, h)
        r = rng.randint(60, 220)
        shade = tuple(min(255, max(0, c + rng.randint(-35, 35))) for c in base_color)
        draw.ellipse((cx - r, cy - r, cx + r, cy + r), fill=shade)

    # Рамка карточки
    draw.rectangle((24, 24, w - 24, h - 24), outline=(255, 255, 255), width=8)

    # Рисуем схематичный мемный пятачок в центре заглушки
    draw.ellipse((320, 240, 580, 440), fill=(255, 182, 193), outline=(90, 40, 50), width=6)
    draw.ellipse((395, 305, 430, 375), fill=(90, 40, 50))
    draw.ellipse((470, 305, 505, 375), fill=(90, 40, 50))

    font_big = _load_font(48)
    font_med = _load_font(34)

    id_text = f"#{card.card_id:02d} • {RARITY_CONFIG[card.rarity]['name'].upper()}"
    draw.text((w // 2, 520), id_text, fill=(255, 255, 255), font=font_med, anchor="mm")

    # Перенос длинного названия
    words = card.title.split()
    lines, cur = [], ""
    for word in words:
        test = f"{cur} {word}".strip()
        if len(test) <= 22:
            cur = test
        else:
            lines.append(cur)
            cur = word
    if cur:
        lines.append(cur)

    y_text = 610
    for line in lines[:3]:
        draw.text((w // 2, y_text), line, fill=(255, 255, 255), font=font_big, anchor="mm")
        y_text += 60

    return bg


def image_to_bytes(img: Image.Image) -> bytes:
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=90)
    return buf.getvalue()


def crop_puzzle_piece(card: CardMeta, piece_index: int) -> bytes:
    """
    Вырезает фрагмент карточки по сетке редкости.
    piece_index: от 1 до total_pieces (слева направо, сверху вниз).
    """
    img = load_or_generate_card_image(card)
    cols, rows = RARITY_CONFIG[card.rarity]["grid"]
    w, h = img.size

    zero_idx = piece_index - 1
    row = zero_idx // cols
    col = zero_idx % cols

    x1 = int(col * w / cols)
    y1 = int(row * h / rows)
    x2 = int((col + 1) * w / cols)
    y2 = int((row + 1) * h / rows)

    piece = img.crop((x1, y1, x2, y2))

    # Аккуратная белая рамка вокруг фрагмента для красоты
    draw = ImageDraw.Draw(piece)
    pw, ph = piece.size
    draw.rectangle((0, 0, pw - 1, ph - 1), outline=(255, 255, 255), width=4)

    return image_to_bytes(piece)


def render_puzzle_progress_image(card: CardMeta, owned_pieces: List[int]) -> bytes:
    """
    Склеивает превью прогресса карточки:
    - открытые куски цветные;
    - закрытые куски сильно затемнены с крупной белой цифрой номера фрагмента по центру.
    """
    full_img = load_or_generate_card_image(card)
    cols, rows = RARITY_CONFIG[card.rarity]["grid"]
    w, h = full_img.size

    # Подготавливаем затемнённую версию картинки
    dark_img = ImageEnhance.Brightness(full_img).enhance(0.22)
    dark_img = ImageEnhance.Color(dark_img).enhance(0.35)

    canvas = Image.new("RGB", (w, h))
    draw = ImageDraw.Draw(canvas)

    owned_set = set(owned_pieces)
    cell_w = w / cols
    cell_h = h / rows
    font_size = max(28, int(min(cell_w, cell_h) * 0.35))
    font = _load_font(font_size)

    for idx in range(1, cols * rows + 1):
        zero_idx = idx - 1
        r = zero_idx // cols
        c = zero_idx % cols

        x1 = int(c * cell_w)
        y1 = int(r * cell_h)
        x2 = int((c + 1) * cell_w)
        y2 = int((r + 1) * cell_h)

        if idx in owned_set:
            tile = full_img.crop((x1, y1, x2, y2))
            canvas.paste(tile, (x1, y1))
        else:
            tile = dark_img.crop((x1, y1, x2, y2))
            canvas.paste(tile, (x1, y1))

            cx = (x1 + x2) // 2
            cy = (y1 + y2) // 2
            label = str(idx)
            # Тень под цифрой и белая цифра по центру
            draw.text((cx + 3, cy + 3), label, fill=(0, 0, 0), font=font, anchor="mm")
            draw.text((cx, cy), label, fill=(255, 255, 255), font=font, anchor="mm")

        # Сетка-разделитель между кусочками пазла
        draw.rectangle((x1, y1, x2 - 1, y2 - 1), outline=(255, 255, 255), width=3)

    return image_to_bytes(canvas)


# =====================================================================
# БАЗА ДАННЫХ (AIOSQLITE)
# =====================================================================
async def init_db() -> None:
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute(
            """
            CREATE TABLE IF NOT EXISTS users (
                user_id INTEGER PRIMARY KEY,
                username TEXT,
                full_name TEXT,
                acorns INTEGER NOT NULL DEFAULT 0,
                score INTEGER NOT NULL DEFAULT 0,
                completed_count INTEGER NOT NULL DEFAULT 0,
                last_roll_ts INTEGER NOT NULL DEFAULT 0
            )
            """
        )
        await db.execute(
            """
            CREATE TABLE IF NOT EXISTS cards (
                card_id INTEGER PRIMARY KEY,
                title TEXT NOT NULL,
                rarity TEXT NOT NULL,
                description TEXT NOT NULL,
                image_path TEXT
            )
            """
        )
        await db.execute(
            """
            CREATE TABLE IF NOT EXISTS user_puzzles (
                user_id INTEGER NOT NULL,
                card_id INTEGER NOT NULL,
                pieces_json TEXT NOT NULL DEFAULT '[]',
                is_completed INTEGER NOT NULL DEFAULT 0,
                PRIMARY KEY (user_id, card_id)
            )
            """
        )

        # Синхронизация каталога 34 карточек и путей к .jpg в БД
        for card in CARDS_CATALOG:
            await db.execute(
                """
                INSERT INTO cards (card_id, title, rarity, description, image_path)
                VALUES (?, ?, ?, ?, ?)
                ON CONFLICT(card_id) DO UPDATE SET
                    title = excluded.title,
                    rarity = excluded.rarity,
                    description = excluded.description,
                    image_path = excluded.image_path
                """,
                (card.card_id, card.title, card.rarity, card.description, card.image_path),
            )
        await db.commit()


async def ensure_user(user_id: int, username: Optional[str], full_name: str) -> dict:
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        await db.execute(
            """
            INSERT INTO users (user_id, username, full_name)
            VALUES (?, ?, ?)
            ON CONFLICT(user_id) DO UPDATE SET
                username = excluded.username,
                full_name = excluded.full_name
            """,
            (user_id, username or "", full_name),
        )
        await db.commit()

        async with db.execute("SELECT * FROM users WHERE user_id = ?", (user_id,)) as cur:
            row = await cur.fetchone()
            return dict(row)


async def get_user_puzzle_progress(user_id: int) -> Dict[int, Tuple[List[int], bool]]:
    """Возвращает словарь {card_id: (sorted_pieces_list, is_completed)}."""
    result: Dict[int, Tuple[List[int], bool]] = {}
    async with aiosqlite.connect(DB_PATH) as db:
        async with db.execute(
            "SELECT card_id, pieces_json, is_completed FROM user_puzzles WHERE user_id = ?",
            (user_id,),
        ) as cur:
            async for row in cur:
                card_id, pieces_json, is_completed = row
                try:
                    pieces = sorted(set(json.loads(pieces_json)))
                except Exception:
                    pieces = []
                result[card_id] = (pieces, bool(is_completed))
    return result


async def get_card_user_pieces(user_id: int, card_id: int) -> Tuple[List[int], bool]:
    async with aiosqlite.connect(DB_PATH) as db:
        async with db.execute(
            "SELECT pieces_json, is_completed FROM user_puzzles WHERE user_id = ? AND card_id = ?",
            (user_id, card_id),
        ) as cur:
            row = await cur.fetchone()
            if not row:
                return [], False
            pieces = sorted(set(json.loads(row[0])))
            return pieces, bool(row[1])


# =====================================================================
# ИГРОВАЯ ЛОГИКА ВЫПАДЕНИЯ ФРАГМЕНТА
# =====================================================================
def roll_random_card_and_piece() -> Tuple[CardMeta, int, int]:
    rarities = list(RARITY_CONFIG.keys())
    weights = [RARITY_CONFIG[r]["weight"] for r in rarities]
    chosen_rarity = random.choices(rarities, weights=weights, k=1)[0]

    pool = [c for c in CARDS_CATALOG if c.rarity == chosen_rarity]
    card = random.choice(pool)

    cols, rows = RARITY_CONFIG[card.rarity]["grid"]
    total_pieces = cols * rows
    piece_num = random.randint(1, total_pieces)
    return card, piece_num, total_pieces


async def process_drop_for_user(
    user_id: int,
    username: Optional[str],
    full_name: str,
    use_cooldown: bool = True,
    acorn_cost: int = 0,
) -> dict:
    """
    Обрабатывает попытку выбить фрагмент (бесплатно по таймеру или за 50 желудей в магазине).
    Возвращает словарь с результатом операции.
    """
    user = await ensure_user(user_id, username, full_name)
    now = int(time.time())

    if use_cooldown:
        elapsed = now - user["last_roll_ts"]
        if elapsed < COOLDOWN_SECONDS:
            return {
                "ok": False,
                "reason": "cooldown",
                "remaining": COOLDOWN_SECONDS - elapsed,
            }
    else:
        if user["acorns"] < acorn_cost:
            return {
                "ok": False,
                "reason": "no_acorns",
                "acorns": user["acorns"],
                "needed": acorn_cost,
            }

    card, piece_num, total_pieces = roll_random_card_and_piece()
    owned_pieces, already_completed = await get_card_user_pieces(user_id, card.card_id)

    is_duplicate = piece_num in owned_pieces
    just_completed = False

    acorns_delta = -acorn_cost
    score_delta = 0
    completed_delta = 0

    if is_duplicate:
        acorns_delta += DUPLICATE_REWARD
    else:
        owned_pieces.append(piece_num)
        owned_pieces = sorted(set(owned_pieces))
        if len(owned_pieces) >= total_pieces and not already_completed:
            just_completed = True
            already_completed = True
            acorns_delta += COMPLETE_REWARD_ACORNS
            score_delta += RARITY_CONFIG[card.rarity]["score"]
            completed_delta = 1

    new_last_roll = now if use_cooldown else user["last_roll_ts"]

    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute(
            """
            INSERT INTO user_puzzles (user_id, card_id, pieces_json, is_completed)
            VALUES (?, ?, ?, ?)
            ON CONFLICT(user_id, card_id) DO UPDATE SET
                pieces_json = excluded.pieces_json,
                is_completed = excluded.is_completed
            """,
            (user_id, card.card_id, json.dumps(owned_pieces), int(already_completed)),
        )
        await db.execute(
            """
            UPDATE users
            SET acorns = acorns + ?,
                score = score + ?,
                completed_count = completed_count + ?,
                last_roll_ts = ?
            WHERE user_id = ?
            """,
            (acorns_delta, score_delta, completed_delta, new_last_roll, user_id),
        )
        await db.commit()

        async with db.execute("SELECT acorns, score, completed_count FROM users WHERE user_id = ?", (user_id,)) as cur:
            updated_user = await cur.fetchone()

    return {
        "ok": True,
        "card": card,
        "piece_num": piece_num,
        "total_pieces": total_pieces,
        "owned_count": len(owned_pieces),
        "is_duplicate": is_duplicate,
        "just_completed": just_completed,
        "acorns_total": updated_user[0],
        "score_total": updated_user[1],
        "completed_total": updated_user[2],
    }


# =====================================================================
# КЛАВИАТУРЫ И ФОРМАТИРОВАНИЕ
# =====================================================================
def get_main_reply_keyboard() -> ReplyKeyboardMarkup:
    return ReplyKeyboardMarkup(
        keyboard=[
            [KeyboardButton(text="🧩 Выбить хряка"), KeyboardButton(text="🖼 Мои пазлы")],
            [KeyboardButton(text="🛒 Магазин"), KeyboardButton(text="🏆 Топ")],
        ],
        resize_keyboard=True,
        input_field_placeholder="Выбери действие с хряками...",
    )


def build_my_puzzles_keyboard(
    owner_id: int,
    progress: Dict[int, Tuple[List[int], bool]],
    page: int = 0,
) -> InlineKeyboardMarkup:
    total_cards = len(CARDS_CATALOG)
    total_pages = (total_cards + PAGE_SIZE - 1) // PAGE_SIZE
    page = max(0, min(page, total_pages - 1))

    start = page * PAGE_SIZE
    end = start + PAGE_SIZE
    slice_cards = CARDS_CATALOG[start:end]

    rows: List[List[InlineKeyboardButton]] = []
    for card in slice_cards:
        cols, r_cnt = RARITY_CONFIG[card.rarity]["grid"]
        total_pieces = cols * r_cnt
        owned, is_done = progress.get(card.card_id, ([], False))
        r_emoji = RARITY_CONFIG[card.rarity]["emoji"]
        status_mark = " ✅" if is_done or len(owned) >= total_pieces else ""
        btn_text = f"{r_emoji} #{card.card_id} {card.title} ({len(owned)}/{total_pieces}{status_mark})"

        rows.append([
            InlineKeyboardButton(
                text=btn_text,
                callback_data=f"pzl_view:{owner_id}:{card.card_id}:{page}",
            )
        ])

    nav_buttons: List[InlineKeyboardButton] = []
    if page > 0:
        nav_buttons.append(
            InlineKeyboardButton(text="⬅️ Назад", callback_data=f"pzl_page:{owner_id}:{page - 1}")
        )
    nav_buttons.append(
        InlineKeyboardButton(text=f"📄 {page + 1}/{total_pages}", callback_data="noop")
    )
    if page < total_pages - 1:
        nav_buttons.append(
            InlineKeyboardButton(text="Вперёд ➡️", callback_data=f"pzl_page:{owner_id}:{page + 1}")
        )

    rows.append(nav_buttons)
    return InlineKeyboardMarkup(inline_keyboard=rows)


def build_shop_keyboard(owner_id: int) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text=f"🎲 Купить фрагмент за {SHOP_ROLL_PRICE} 🌰",
                    callback_data=f"shop_buy:{owner_id}",
                )
            ]
        ]
    )


def format_seconds_ru(seconds: int) -> str:
    h = seconds // 3600
    m = (seconds % 3600) // 60
    s = seconds % 60
    parts = []
    if h > 0:
        parts.append(f"{h} ч")
    if m > 0:
        parts.append(f"{m} мин")
    if s > 0 and h == 0:
        parts.append(f"{s} сек")
    return " ".join(parts) if parts else "меньше секунды"


# =====================================================================
# ХЭНДЛЕРЫ БОТА (AIOGRAM 3.X)
# =====================================================================
router = Router()


@router.message(CommandStart())
async def cmd_start(message: Message) -> None:
    user = message.from_user
    if not user:
        return
    await ensure_user(user.id, user.username, user.full_name)

    text = (
        f"🐷 <b>Привет, {user.first_name}! Добро пожаловать в «ХРЯК КАРДС»!</b>

"
        "Собирай пазлы из <b>34 легендарных мемных хряков</b>!
"
        "• ⚪ <b>Обычные</b> — сетка 2×2 (4 куска)
"
        "• 🔵 <b>Редкие</b> — сетка 3×2 (6 кусков)
"
        "• 🟣 <b>Эпические</b> — сетка 3×3 (9 кусков)
"
        "• 🟡 <b>Легендарные</b> — сетка 3×3 (9 кусков)

"
        "🧩 Жми <b>«Выбить хряка»</b> (или <code>/hryak</code>) раз в 3 часа.
"
        "🌰 Повторные куски дают <b>+15 Жёлудей</b>, а сбор полного пазла — <b>+100 Жёлудей</b> и очки рейтинга!"
    )
    await message.answer(text, reply_markup=get_main_reply_keyboard())


async def send_drop_result(target_message: Message, user_id: int, username: Optional[str], full_name: str, use_cooldown: bool, acorn_cost: int = 0) -> None:
    res = await process_drop_for_user(
        user_id=user_id,
        username=username,
        full_name=full_name,
        use_cooldown=use_cooldown,
        acorn_cost=acorn_cost,
    )

    if not res["ok"]:
        if res["reason"] == "cooldown":
            wait_str = format_seconds_ru(res["remaining"])
            await target_message.answer(
                f"⏳ <b>Хряк ещё спит!</b>
"
                f"Следующая попытка через: <b>{wait_str}</b>.
"
                f"<i>Не хочешь ждать? Загляни в 🛒 Магазин (/shop)!</i>",
                reply_markup=get_main_reply_keyboard(),
            )
        elif res["reason"] == "no_acorns":
            await target_message.answer(
                f"🌰 <b>Не хватает Жёлудей!</b>
"
                f"У тебя: <b>{res['acorns']} 🌰</b>, а нужно: <b>{res['needed']} 🌰</b>.
"
                f"Выбивай бесплатных хряков раз в 3 часа и получай жёлуди за повторки и полные пазлы!",
                reply_markup=get_main_reply_keyboard(),
            )
        return

    card: CardMeta = res["card"]
    r_cfg = RARITY_CONFIG[card.rarity]
    piece_num = res["piece_num"]
    total_pieces = res["total_pieces"]

    if res["just_completed"]:
        # Собран последний кусок — присылаем ЦЕЛУЮ картинку!
        full_img = load_or_generate_card_image(card)
        photo_bytes = image_to_bytes(full_img)
        photo = BufferedInputFile(photo_bytes, filename=f"hryak_{card.card_id}_full.jpg")

        caption = (
            f"🎉 <b>ПАЗЛ СОБРАН ПОЛНОСТЬЮ!</b> 🎉

"
            f"{r_cfg['emoji']} <b>{card.title}</b> (#{card.card_id})
"
            f"Редкость: <b>{r_cfg['name']}</b>
"
            f"Последний фрагмент: <b>{piece_num}/{total_pieces}</b>

"
            f"💬 <i>{card.description}</i>

"
            f"🎁 Награда: <b>+{COMPLETE_REWARD_ACORNS} 🌰 Жёлудей</b> и <b>+{r_cfg['score']} 🏆 очков</b>!
"
            f"💰 Баланс: <b>{res['acorns_total']} 🌰</b> | Собрано пазлов: <b>{res['completed_total']}/34</b>"
        )
        await target_message.answer_photo(photo=photo, caption=caption, reply_markup=get_main_reply_keyboard())
    else:
        # Вырезаем конкретный фрагмент через Pillow
        piece_bytes = crop_puzzle_piece(card, piece_num)
        photo = BufferedInputFile(piece_bytes, filename=f"hryak_{card.card_id}_p{piece_num}.jpg")

        if res["is_duplicate"]:
            status_line = f"♻️ <b>Повторный фрагмент!</b> Начислено <b>+{DUPLICATE_REWARD} 🌰</b>"
        else:
            status_line = f"✨ <b>Новый фрагмент в коллекцию!</b> ({res['owned_count']}/{total_pieces})"

        caption = (
            f"🧩 <b>Выпал фрагмент пазла!</b>

"
            f"{r_cfg['emoji']} <b>{card.title}</b> (#{card.card_id})
"
            f"Редкость: <b>{r_cfg['name']}</b>
"
            f"Фрагмент: <b>№{piece_num} из {total_pieces}</b>
"
            f"{status_line}

"
            f"💬 <i>{card.description}</i>

"
            f"💰 Баланс: <b>{res['acorns_total']} 🌰</b>"
        )
        await target_message.answer_photo(photo=photo, caption=caption, reply_markup=get_main_reply_keyboard())


@router.message(Command("hryak"))
@router.message(F.text == "🧩 Выбить хряка")
async def cmd_hryak(message: Message) -> None:
    user = message.from_user
    if not user:
        return
    await send_drop_result(
        target_message=message,
        user_id=user.id,
        username=user.username,
        full_name=user.full_name,
        use_cooldown=True,
    )


@router.message(Command("my"))
@router.message(F.text == "🖼 Мои пазлы")
async def cmd_my(message: Message) -> None:
    user = message.from_user
    if not user:
        return
    u_data = await ensure_user(user.id, user.username, user.full_name)
    progress = await get_user_puzzle_progress(user.id)

    completed_total = sum(
        1 for c in CARDS_CATALOG
        if len(progress.get(c.card_id, ([], False))[0]) >= (RARITY_CONFIG[c.rarity]["grid"][0] * RARITY_CONFIG[c.rarity]["grid"][1])
    )
    total_pieces_owned = sum(len(v[0]) for v in progress.values())
    total_pieces_all = sum(RARITY_CONFIG[c.rarity]["grid"][0] * RARITY_CONFIG[c.rarity]["grid"][1] for c in CARDS_CATALOG)

    text = (
        f"🖼 <b>Коллекция пазлов — {user.first_name}</b>

"
        f"✅ Собрано карточек: <b>{completed_total} / {len(CARDS_CATALOG)}</b>
"
        f"🧩 Открыто фрагментов: <b>{total_pieces_owned} / {total_pieces_all}</b>
"
        f"🌰 Жёлудей: <b>{u_data['acorns']}</b> | 🏆 Очков: <b>{u_data['score']}</b>

"
        "<i>Нажми на любого хряка ниже, чтобы посмотреть склейку прогресса:</i>"
    )
    kb = build_my_puzzles_keyboard(owner_id=user.id, progress=progress, page=0)
    await message.answer(text, reply_markup=kb)


@router.callback_query(F.data == "noop")
async def cb_noop(callback: CallbackQuery) -> None:
    await callback.answer()


@router.callback_query(F.data.startswith("pzl_page:"))
async def cb_puzzle_page(callback: CallbackQuery) -> None:
    if not callback.data or not callback.from_user or not callback.message:
        return
    _, owner_id_str, page_str = callback.data.split(":")
    owner_id = int(owner_id_str)
    page = int(page_str)

    if callback.from_user.id != owner_id:
        await callback.answer("Это меню другого игрока! Напиши /my, чтобы открыть своё.", show_alert=True)
        return

    progress = await get_user_puzzle_progress(owner_id)
    kb = build_my_puzzles_keyboard(owner_id=owner_id, progress=progress, page=page)
    try:
        await callback.message.edit_reply_markup(reply_markup=kb)
    except Exception:
        pass
    await callback.answer()


@router.callback_query(F.data.startswith("pzl_view:"))
async def cb_puzzle_view(callback: CallbackQuery) -> None:
    if not callback.data or not callback.from_user or not callback.message:
        return
    _, owner_id_str, card_id_str, page_str = callback.data.split(":")
    owner_id = int(owner_id_str)
    card_id = int(card_id_str)
    page = int(page_str)

    if callback.from_user.id != owner_id:
        await callback.answer("Это коллекция другого игрока! Открой свою через /my.", show_alert=True)
        return

    card = CARDS_BY_ID.get(card_id)
    if not card:
        await callback.answer("Карточка не найдена.", show_alert=True)
        return

    await callback.answer("Склеиваю пазл...")

    owned_pieces, is_done = await get_card_user_pieces(owner_id, card_id)
    cols, rows = RARITY_CONFIG[card.rarity]["grid"]
    total_pieces = cols * rows
    r_cfg = RARITY_CONFIG[card.rarity]

    preview_bytes = render_puzzle_progress_image(card, owned_pieces)
    photo = BufferedInputFile(preview_bytes, filename=f"preview_{card_id}.jpg")

    status_txt = "✅ <b>СОБРАНА ПОЛНОСТЬЮ!</b>" if len(owned_pieces) >= total_pieces else f"🧩 Собрано: <b>{len(owned_pieces)}/{total_pieces}</b>"
    caption = (
        f"{r_cfg['emoji']} <b>#{card.card_id} {card.title}</b>
"
        f"Редкость: <b>{r_cfg['name']}</b> ({cols}×{rows})
"
        f"Статус: {status_txt}

"
        f"💬 <i>{card.description}</i>"
    )

    back_kb = InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="🔙 Назад к списку пазлов", callback_data=f"pzl_back:{owner_id}:{page}")]
        ]
    )
    await callback.message.answer_photo(photo=photo, caption=caption, reply_markup=back_kb)


@router.callback_query(F.data.startswith("pzl_back:"))
async def cb_puzzle_back(callback: CallbackQuery) -> None:
    if not callback.data or not callback.from_user or not callback.message:
        return
    _, owner_id_str, page_str = callback.data.split(":")
    owner_id = int(owner_id_str)
    page = int(page_str)

    if callback.from_user.id != owner_id:
        await callback.answer("Это меню другого игрока!", show_alert=True)
        return

    progress = await get_user_puzzle_progress(owner_id)
    kb = build_my_puzzles_keyboard(owner_id=owner_id, progress=progress, page=page)
    await callback.message.answer("🖼 <b>Выбери пазл для просмотра:</b>", reply_markup=kb)
    await callback.answer()


@router.message(Command("shop"))
@router.message(F.text == "🛒 Магазин")
async def cmd_shop(message: Message) -> None:
    user = message.from_user
    if not user:
        return
    u_data = await ensure_user(user.id, user.username, user.full_name)

    text = (
        f"🛒 <b>Магазин Хряк-Маркет</b>

"
        f"Твой баланс: <b>{u_data['acorns']} 🌰 Жёлудей</b>

"
        f"🎲 <b>Внеочередной фрагмент пазла</b>
"
        f"• Цена: <b>{SHOP_ROLL_PRICE} 🌰</b>
"
        f"• Мгновенный дроп случайного куска без ожидания таймера!
"
        f"• Шансы стандартные: 55% Обычный / 30% Редкий / 12% Эпический / 3% Легендарный."
    )
    await message.answer(text, reply_markup=build_shop_keyboard(user.id))


@router.callback_query(F.data.startswith("shop_buy:"))
async def cb_shop_buy(callback: CallbackQuery) -> None:
    if not callback.data or not callback.from_user or not callback.message:
        return
    _, owner_id_str = callback.data.split(":")
    owner_id = int(owner_id_str)

    if callback.from_user.id != owner_id:
        await callback.answer("Открой свой магазин командой /shop!", show_alert=True)
        return

    await callback.answer()
    await send_drop_result(
        target_message=callback.message,
        user_id=callback.from_user.id,
        username=callback.from_user.username,
        full_name=callback.from_user.full_name,
        use_cooldown=False,
        acorn_cost=SHOP_ROLL_PRICE,
    )


@router.message(Command("top"))
@router.message(F.text == "🏆 Топ")
async def cmd_top(message: Message) -> None:
    async with aiosqlite.connect(DB_PATH) as db:
        async with db.execute(
            """
            SELECT full_name, username, completed_count, score, acorns
            FROM users
            ORDER BY completed_count DESC, score DESC, acorns DESC
            LIMIT 10
            """
        ) as cur:
            rows = await cur.fetchall()

    if not rows:
        await message.answer("🏆 Топ пока пуст! Стань первым, кто выбьет хряка через /hryak!")
        return

    medals = ["🥇", "🥈", "🥉"]
    lines = ["🏆 <b>ТОП-10 КОЛЛЕКЦИОНЕРОВ ХРЯКОВ</b>
"]
    for idx, (full_name, username, completed_count, score, acorns) in enumerate(rows, start=1):
        prefix = medals[idx - 1] if idx <= 3 else f"<b>{idx}.</b>"
        display_name = full_name or (f"@{username}" if username else "Анонимный Хряк")
        lines.append(
            f"{prefix} <b>{display_name}</b> — 🧩 {completed_count}/34 пазлов | ⭐ {score} очков | 🌰 {acorns}"
        )

    await message.answer("
".join(lines), reply_markup=get_main_reply_keyboard())


# =====================================================================
# ТОЧКА ВХОДА
# =====================================================================
async def main() -> None:
    if BOT_TOKEN == "ВСТАВЬ_СЮДА_СВОЙ_ТОКЕН_ОТ_BOTFATHER":
        logger.warning("ВНИМАНИЕ: Укажи токен бота в переменной окружения BOT_TOKEN или в константе BOT_TOKEN в bot.py!")

    scan_and_bind_images()
    await init_db()

    bot = Bot(
        token=BOT_TOKEN,
        default=DefaultBotProperties(parse_mode=ParseMode.HTML),
    )
    dp = Dispatcher()
    dp.include_router(router)

    logger.info("Бот «ХРЯК КАРДС» запущен и готов к работе!")
    await dp.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())
