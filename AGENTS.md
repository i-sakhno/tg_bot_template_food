# Шаурма-бот «Шаурма у шефа» — контекст проекта

> Этот файл описывает проект для ИИ-агентов и новых разработчиков.
> Прочитай его ПЕРЕД изменениями кода, чтобы не разбирать проект с нуля.

## 1. Назначение
Telegram-бот для заказа шаурмы. Клиент выбирает точку продаж, собирает заказ
(шаурма + добавки, фри/напитки), оставляет имя и телефон, получает номер
заказа и прогноз готовности. Персонал видит очередь своих точек, меняет
статусы, управляет меню, точками и администраторами, может принять заказ по
телефону.

## 2. Стек
- Python 3.9+
- aiogram 3.7+ (FSM, роутеры, MemoryStorage)
- aiosqlite 0.20+ (асинхронная SQLite, WAL)
- python-dotenv 1.0+

## 3. Запуск
```
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
# заполнить .env (BOT_TOKEN, ADMIN_IDS, ...)
python bot.py
```
Команды бота: /start /menu /cart /orders /wait /cancel /admin

## 4. Структура проекта
- `bot.py` — точка входа (polling), подключение роутеров
- `config.py` — настройки из .env / окружения
- `data/shawarma.db` — SQLite (создаётся автоматически)
- `database/db.py` — подключение, схема, миграции, стартовое наполнение
- `database/repositories/` — menu, orders, cart, kv, locations, admins, invites
- `services/` — pricing (цены/снимки), queue (очередь/ETA), notifications, auth
- `keyboards/` — client.py, admin.py (+ общий хелпер `ikb`)
- `states/states.py` — FSM-состояния
- `handlers/client/` — start, common, menu, cart, ordering, my_orders
- `handlers/admin/` — menu_admin, orders_admin, locations_admin, admins_admin,
  phone_order

## 5. База данных (таблицы)
- `locations` — точки продаж (name, address, stations, working_hours,
  active, sort, created_at)
- `admins` — администраторы (user_id PK, name, username, is_superadmin,
  active, created_at)
- `admin_locations` — привязка админа к точкам (admin_user_id, location_id)
- `invite_tokens` — инвайт-ссылки для добавления админов (token PK,
  created_by, location_ids[json], is_superadmin, expires_at, used_by, used_at)
- `sizes` — размеры (name, grams, price, prep_seconds, sort, active, location_id)
- `shawarmas` — виды (name, description, price_surcharge, prep_seconds, ...,
  location_id)
- `addons` — добавки (name, price, prep_seconds, ..., location_id)
- `products` — фри/напитки (category, name, description, price, ...,
  location_id)
- `orders` — заказы (code, user_id, username, client_name, client_phone,
  items[json], total, work, status, created_at, started_at, ready_at, done_at,
  location_id, eta_minutes, eta_at, source['telegram'|'manual'],
  phone_order[устар.])
- `carts` — корзина (user_id PK, items[json], updated_at, location_id)
- `kv` — key-value (счётчики, seq дня)

Статусы заказа: `new → cooking → ready → done`, отдельно `canceled`.

Источник заказа (`orders.source`): `telegram` (бот), `manual` (оформлен
персоналом — по телефону или у кассы). Старые значения `phone`/`offline`
читаются как `manual` (`services/stats.order_source`). Колонка `phone_order` —
устаревшая (совместимость).

`location_id IS NULL` в таблицах меню = позиция «общая для всех точек».
Иначе позиция относится к конкретной точке.

## 6. Ключевые соглашения кода
- Авторизация персонала — `services/auth.py` (`is_admin`, `is_superadmin`,
  `allowed_locations`, `can_access_location`). Суперадмины также задаются
  через `config.ADMIN_IDS` (env) и автоматически заносятся в `admins`.
- Позиция в корзине/заказе — «снимок» (title/price/prep/qty/meta), чтобы заказ
  не менялся после правок меню (см. `services/pricing.py`).
- Очередь/ETA — `services/queue.py`: `stations` параллельных мест (берётся из
  точки), FIFO по `created_at`.
- Номер заказа `code` — дневной `seq` в разрезе точки (001, 002, ...).
- callback_data — строковые префиксы:
  - клиент: `cat:`, `sz:`, `sh:`, `shinfo:`, `ad:`, `ad_ok`, `prod:`, `cart`,
    `clear`, `checkout`, `confirm`, `cancel_checkout`, `home`,
    `menu`, `wait`, `orders`, `choose_loc`, `setloc:<id>`.
  - админ: `adm:list`, `adm:menu`, `adm:m:<scope>`, `adm:ent:<scope>:<ent>`,
    `adm:add:<scope>:<ent>`, `adm:edit:<scope>:<ent>:<id>`,
    `adm:del:<scope>:<ent>:<id>`, `adm:cat:<cat>`, `adm:cancel`,
    `adm:start:<id>`, `adm:ready:<id>`, `adm:done:<id>`, `adm:orderinfo:<id>`,
    `adm:locations`, `adm:loc*`, `adm:admins`, `adm:inv*`, `adm:order`,
    `adm:order_loc:<id>`, `adm:closeday`.
  - оформление заказа персоналом: префикс `po:` (`po:cat:shawarma`, `po:sz:<id>`,
    `po:sh:<id>`, `po:ad:<id>`, `po:ad_ok`, `po:prod:<id>`, `po:done`,
    `po:skip_name`, `po:skip_phone`, `po:confirm`, `po:home`, `po:cancel`).
- `carts.location_id` хранит выбранную клиентом точку между сообщениями
  (FSM-хранилище в памяти, поэтому не используем его для долгого хранения).

## 7. Флоу
- Клиент: /start → выбор точки (если их >1) → меню → категории → шаурма
  (размер→вид→добавки) / продукты → корзина → имя → телефон → подтверждение →
  заказ (номер + ETA очереди точки).
- Админ: /start или /admin → очередь заказов доступных ему точек → статусы;
  «📝 Меню» (выбор скоупа: общее / точка) — CRUD; «➕ Оформить заказ»
  (единый поток для телефона и кассы: состав → имя (опц.) → телефон (опц.) →
  подтверждение, источник `manual`);
  «📍 Точки» (суперадмин); «👥 Админы» (суперадмин); «🛒 Клиентский режим».
- Добавление админов: инвайт-ссылка (`t.me/<бот>?start=join_<token>`) или
  вручную по Telegram ID / @username.

## 8. Настройки (env)
- `BOT_TOKEN`, `ADMIN_IDS` (суперадмины), `DB_PATH`, `CURRENCY`, `SHOP_NAME`,
  `TIMEZONE` (IANA-пояс для отображения времени и границ дня, по умолчанию
  `Europe/Minsk`; применяется через `TZ` + `time.tzset()` в `config.py`).
  (`STATIONS`/`OVERHEAD` удалены — время готовки больше не считается.)
