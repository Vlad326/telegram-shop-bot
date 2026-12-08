# Telegram Shop Bot

[English](README.md) | [Русский](README_RU.md)

[![Python 3.11+](https://img.shields.io/badge/python-3.11%2B-blue)](https://www.python.org/)
[![aiogram 3](https://img.shields.io/badge/aiogram-3.x-2CA5E0)](https://docs.aiogram.dev/)
[![License: MIT](https://img.shields.io/badge/license-MIT-green)](LICENSE)
[![CI](https://github.com/Vlad326/telegram-shop-bot/actions/workflows/ci.yml/badge.svg)](https://github.com/Vlad326/telegram-shop-bot/actions/workflows/ci.yml)

A config-driven Telegram bot for appointment-based service businesses: booking,
schedules, admin approval and a customer's own bookings. The bundled
`configs/barbershop.json` is a barbershop demo, but the core knows nothing about
barbershops — all content and business settings live in JSON.

Built with **aiogram 3**, **SQLite**, **APScheduler** and **pydantic**.

## Demo

Recordings of both flows (MP4):

- ▶ [User flow](docs/user.mp4)
- ▶ [Admin flow](docs/admin.mp4)

## Features

- **Config-driven.** Shop details, texts, services, schedule and menu buttons are
  defined in `configs/*.json`; rebranding requires no code changes.
- **Real booking flow.** Service → date → time → name → phone → confirmation.
- **Schedule-aware slots.** Times are generated from working hours, service
  duration and existing bookings, with timezone and minimum lead time.
- **No double bookings.** Availability is re-checked before writing, and a
  partial unique index protects identical start times.
- **Admin tools.** Notifications with decision buttons, a paginated `/bookings`
  list (today, all upcoming, pending or a specific date), and cancellation.
- **Two booking modes.** Manual approval or `auto_confirm`, plus optional
  expiry for unconfirmed requests.
- **Customer area.** "My bookings" lists upcoming visits and allows cancellation.
- **Strict config validation.** Unknown keys, bad timezones or `close <= open`
  fail at startup with a readable error.

## How booking works

1. The customer chooses a service, a date and a free time slot.
2. The booking is stored as `pending` (or `confirmed` when `auto_confirm` is on).
3. Admins receive a notification with the visit details and decision buttons.
4. The decision is sent back to the customer; cancelled slots become available.
5. Expired, declined and cancelled bookings no longer block time.

All times are stored in UTC and rendered in the shop's timezone from
`schedule.timezone`.

## Architecture

```mermaid
flowchart LR
    customer[Customer] --> handlers["aiogram handlers"]
    admin[Admin] --> handlers
    cfg["configs/*.json"] --> validation["pydantic validation"]
    validation --> handlers
    handlers --> service["BookingService"]
    handlers --> views["Views and keyboards"]
    service --> repository["BookingRepository"]
    repository --> db[(SQLite)]
    service --> notifications["Admin and user notifications"]
    notifications --> customer
    notifications --> admin
```

Handlers receive the validated config and `BookingService` through aiogram's
workflow data. The scheduler uses the same service to expire stale requests.

## Project structure

```
core/
  bot.py            entry point: settings, DI, polling, scheduler
  config.py         config loading and validation (pydantic)
  handlers.py       main menu
  admin.py          admin commands, notifications and decisions
  admin_views.py    admin list texts and keyboards
  utils.py          shared helpers
  views.py          menu texts and keyboards
  booking/          domain: models, repository, slots, service, FSM, jobs
configs/            four example configs (two businesses, EN/RU)
data/bookings.db    SQLite database (created on first run)
tests/              pytest suite: unit, repository, handlers, views
pyproject.toml      ruff and pytest configuration
requirements.txt    Python dependencies
requirements-dev.txt  test and lint dependencies
.env                BOT_TOKEN, ADMIN_IDS and CONFIG_PATH
LICENSE             MIT license
```

Handlers do not contain SQL, `BookingService` does not import aiogram, and slot
calculation is a pure function.

## Quick start

Requires **Python 3.11+**.

```bash
python -m venv .venv
.venv\Scripts\activate        # Windows
# source .venv/bin/activate   # Linux/macOS
pip install -r requirements.txt
```

Create `.env` from `.env.example`:

```env
BOT_TOKEN=123456789:your-token-from-botfather
ADMIN_IDS=123456789,987654321
CONFIG_PATH=configs/barbershop.json
```

- `BOT_TOKEN` — from [@BotFather](https://t.me/BotFather).
- `ADMIN_IDS` — numeric Telegram user ids, comma-separated (see
  [@userinfobot](https://t.me/userinfobot)).
- `CONFIG_PATH` — shop config to load; defaults to `configs/barbershop.json`.

Run `python -m core.bot`. The SQLite database is created automatically in
`data/bookings.db`.

## Admin

Admin commands work only for ids listed in `ADMIN_IDS`:

| Command    | Description                                                        |
|------------|--------------------------------------------------------------------|
| `/bookings today`   | Active bookings for today with confirm, decline and cancel actions |
| `/bookings all`     | All upcoming active bookings, 10 per page with prev/next navigation |
| `/bookings pending` | All unconfirmed requests with the same actions                     |
| `/bookings 12.12`   | Active bookings for a date. Accepts `12.12`, `12.12.2026`, `2026-12-12` |

Each list has a refresh button. With manual approval, a new booking is also
delivered as a separate notification, but the lists remain the source of truth
if the notification is deleted.

## Configuration

All shop content lives in `configs/`:

| File                         | Business     | Language | Booking mode   |
|------------------------------|--------------|----------|----------------|
| `configs/barbershop.json`    | Barbershop   | English  | Admin approval |
| `configs/barbershop_ru.json` | Barbershop   | Russian  | Admin approval |
| `configs/nails.json`         | Nail studio  | English  | Auto-confirm   |
| `configs/nails_ru.json`      | Nail studio  | Russian  | Auto-confirm   |

Set `CONFIG_PATH` in `.env` to switch without touching the code:

```env
CONFIG_PATH=configs/nails.json
```

| Key        | Purpose                                                                |
|------------|------------------------------------------------------------------------|
| `shop`     | Name, tagline, phone, address, display hours, admin username           |
| `texts`    | Every user-facing string and button label                              |
| `schedule` | Timezone, slot step, horizon, lead time, working days                  |
| `booking`  | `auto_confirm` and `pending_ttl_minutes`                               |
| `services` | `id`, `name`, `price`, `duration_minutes`, optional display label      |
| `menu`     | Main buttons; actions: `services`, `booking`, `my_bookings`, `about`, `contacts` |

- **Scheduling.** Slots are generated between `open` and `close`, stepping by
  `slot_step_minutes`, within `days_ahead`, and no earlier than
  `now + min_lead_minutes`. A weekday missing from `week` is a day off.
- **Approval.** `auto_confirm: true` creates confirmed bookings immediately;
  otherwise requests wait for an admin. `pending_ttl_minutes` cancels stale
  pending requests, and `null` disables expiry.
- **Services.** `duration_minutes` drives slot calculation; `duration` is only a
  display label.
- **Texts.** Placeholders include `{shop_name}`, `{tagline}`, `{phone}`,
  `{address}`, `{working_hours}`, `{admin_username}`, `{service}`, `{price}`,
  `{date}`, `{time}`, `{name}`, `{username}` and `{status}`.

## Adding another shop

The core fits any appointment-based service business:

1. Copy `configs/barbershop.json` to `configs/my-shop.json`.
2. Update `shop`, `texts`, `services`, `schedule`, `booking` and `menu`.
3. Set `CONFIG_PATH=configs/my-shop.json` in `.env`.
4. Restart the bot; the config is validated before polling begins.

A product catalog with photos or delivery would require new handlers, not just
another config.

## Troubleshooting

| Symptom | What to check |
|---------|---------------|
| `TelegramUnauthorizedError` on startup | `BOT_TOKEN` is invalid, revoked or still the placeholder. Copy a fresh token from BotFather and restart. |
| `/bookings` does not respond | `ADMIN_IDS` must contain numeric ids (not usernames). Use a private chat and restart after editing `.env`. |
| `ADMIN_IDS is empty` in the logs | Notifications are disabled; add at least one id. |
| `ZoneInfoNotFoundError` | Install the timezone database: `pip install tzdata`. |
| Config validation error | The message names the field. Unknown keys are rejected; `close` must be later than `open`. |
| “Booking not found or already processed” | The booking was cancelled, declined or expired. Admins can use `/bookings pending`. |
| `database is locked` | More than one bot instance is using the same SQLite file. |

## Security

- `.env` contains the bot token and is git-ignored. Never commit or screenshot it.
- A leaked token gives full control of the bot. Revoke it with `/revoke` in
  BotFather and update `.env`.
- `data/bookings.db` stores customer names and phone numbers; it is git-ignored.
- Admin commands and buttons are restricted to ids in `ADMIN_IDS`.

## Design notes

- **Thin handlers, rich domain.** `BookingService` owns availability, booking
  lifecycle and admin decisions; aiogram code only routes input.
- **Testable core.** `BookingRepository` is a protocol, `generate_slots()` is a
  pure function, and `BookingService` accepts a `clock`.
- **Consistent invariants.** Times are stored in UTC; status changes use
  conditional `UPDATE ... WHERE status IN (...)`; a partial unique index prevents
  duplicate active starts.
- **Safe output.** User input is HTML-escaped. Booking drafts live in aiogram's
  in-memory FSM, so a restart loses the draft; confirmed bookings are persisted.

## Development

Install the development dependencies (they include the runtime ones):

```bash
pip install -r requirements-dev.txt
ruff check .
pytest
pytest --cov=core --cov-report=term-missing
```

The suite runs offline in a few seconds: no Telegram token, network access or
shared database is needed. Tests use a temporary SQLite file, a controllable
clock and small Telegram stand-ins, while the bundled configs are validated on
every run. CI repeats the same commands on Python 3.11, 3.12 and 3.13 for every
push and pull request.

## Roadmap

- Dockerfile and `docker-compose.yml` for one-command deployment
- Appointment reminders

## License

Released under the MIT License. See [LICENSE](LICENSE).
