# Торговый бот для Freedom Broker (KASE)

Бот на Python для акций Казахстанской фондовой биржи (KASE). Каждые 5 минут в торговое время он получает котировки через API Freedom Broker, считает сигналы стратегий и отправляет их в Telegram. Для Казатомпрома (KZAP) есть отдельный модуль с громким оповещением: сирена, окно поверх всех окон, голос и сообщения в Telegram.

> ⚠️ Бот **не исполняет сделки**: он только присылает сигналы. Это учебный и исследовательский проект, а не инвестиционная рекомендация. Результаты на истории не гарантируют будущей доходности.

## Возможности

- **Котировки:** загрузка истории 5-минутных свечей и текущих котировок через API Freedom Broker, повторные попытки при сбоях сети.
- **Мониторинг:** 8 бумаг KASE по умолчанию (AIRA, ASBN, CCBN, HSBK, KEGC, KMGZ, KSPI, KZAP), анализ каждые 5 минут с 11:20 до 19:00.
- **Сигналы в Telegram:** BUY/SELL с ценой и значениями индикаторов.
- **Восстановление после перезапуска:** котировки текущего дня сохраняются в CSV и подхватываются при новом запуске.
- **Несколько стратегий:**
  - `TechnicalStrategy` — исходная: EMA 200 + MACD + Stochastic на 5-минутных свечах;
  - `OptimizedStrategy` — четыре стратегии, найденные бэктестом (подробности ниже).
- **Оповещение по KZAP** (`kzap_watch.py`) — пробой 200-часового максимума с прогнозом роста по истории прошлых сигналов.
- **Бэктест** (`backtest_strategies.py`) — сравнение стратегий на архивных CSV, без ключей и без обращения к бирже.
- **Логирование** в `app.log` и папку `logs/`.

## Стратегии из `OptimizedStrategy.py`

| Класс | Идея | Портфель из 8 бумаг, 2026 г. (проверка) |
|---|---|---|
| `DonchianBreakoutStrategy` | Покупка при пробое максимума за 50 часов; выход при пробое минимума за 10 часов или по трейлинг-стопу 5 ATR | +11,6%, просадка −4,3% |
| `DonchianEnsembleStrategy` | 10 вариантов пробоя; доля капитала = доля вариантов «за» | +9,1%, просадка −6,4% |
| `DonchianScaledStrategy` | Тот же ансамбль, но сделки частями по силе сигнала (100 / 80 / 50%) | +8,4%, просадка −6,8% |
| `MomentumRotationStrategy` | Держать 4 бумаги с наибольшим ростом за 20 дней | +2,7%, просадка −12,1% |
| *Купить и держать (ориентир)* | — | +1,5%, просадка −8,4% |

Параметры подбирались на данных 2025 года, проверка — на 2026 годе (по 13.11.2026), который при подборе не использовался. Издержки — 0,15% на сделку (допущение). Подробности — в [OPTIMIZATION_REPORT.md](OPTIMIZATION_REPORT.md).

Позиции стратегий вычисляются из истории котировок, поэтому перезапуск бота не сбрасывает их состояние.

## Структура проекта

```
main.py                  — главный цикл: котировки → стратегия → Telegram
FreedomBroker.py         — работа с API Freedom Broker (история, текущие котировки)
TechnicalStrategy.py     — исходная стратегия (EMA200 + MACD + Stochastic)
OptimizedStrategy.py     — стратегии пробоя канала, ансамбль, ротация, шаблон сообщения
kzap_watch.py            — отдельное отслеживание KZAP с громким оповещением
backtest_strategies.py   — бэктест на CSV из папки проекта
OPTIMIZATION_REPORT.md   — отчёт об оптимизации стратегий
settings.example.toml    — шаблон настроек (скопируйте в settings.toml)
requirements.txt         — зависимости
```

Файлы, которые создаются при работе и не хранятся в репозитории: `settings.toml`, `history_*.csv`, `quotes_*.csv`, `kzap_state.json`, `app.log`, `logs/`.

## Установка

Нужен Python 3.11 или новее.

```bash
git clone https://github.com/DmitriyNovikov0/Trading-bot-for-Freedom-Finance.git
cd Trading-bot-for-Freedom-Finance
python -m venv .venv
.venv\Scripts\activate          # Windows
# source .venv/bin/activate     # Linux / macOS
pip install -r requirements.txt
```

## Настройка

Скопируйте шаблон и впишите свои данные:

```bash
copy settings.example.toml settings.toml      # Windows
# cp settings.example.toml settings.toml      # Linux / macOS
```

| Раздел | Параметр | Что это |
|---|---|---|
| `[credentials]` | `public_key`, `private_key` | API-ключи Freedom Broker |
| `[telegram]` | `bot_token` | токен бота от @BotFather |
| `[telegram]` | `chat_id` | чат, куда приходят сигналы |
| `[strategy]` | `tickers` | список бумаг, например `["KZAP.KZ", "HSBK.KZ"]` |
| `[strategy]` | `start_date` | с какой даты загружать историю (`ДД.ММ.ГГГГ`) |
| `[strategy]` | `interval_minutes`, `interval_seconds` | таймфрейм свечей и пауза между проверками |
| `[strategy]` | `min_rows_required` | минимум свечей для анализа (для `OptimizedStrategy` — не меньше 1000) |

> 🔒 **Никогда не коммитьте `settings.toml`.** Он указан в `.gitignore`.

## Запуск

```bash
python main.py                          # мониторинг и сигналы в Telegram
python main.py --save_history_tickers   # только сохранить историю в history_*.csv и выйти
python backtest_strategies.py           # бэктест стратегий на сохранённых CSV
python kzap_watch.py --status           # текущее состояние сигнала по KZAP
python kzap_watch.py --test             # проверить сирену, окно и голос
```

Звуковое оповещение и всплывающее окно работают в Windows. В других системах остаются сообщения в Telegram и звуковой сигнал терминала.

### Подключение стратегии из `OptimizedStrategy`

```python
import OptimizedStrategy as os_

strategy = os_.DonchianBreakoutStrategy()          # или DonchianEnsembleStrategy(), DonchianScaledStrategy()
signal, ind = strategy.analyze_market(full_data, ticker=ticker)
if signal in ("BUY", "SELL"):
    send_telegram_message(os_.format_signal_message(ticker, signal, ind, len(full_data)))
```

## Планы

- [ ] Методы покупки и продажи в `FreedomBroker` (баланс, позиции, заявки, отмена)
- [ ] Режим «без реальных заявок» (dry run) по умолчанию, лимитные заявки, лимиты суммы
- [ ] Журнал сделок и уведомления о каждой заявке

## Отказ от ответственности

Проект создан в учебных целях. Торговля на бирже связана с риском потери денег. Автор не несёт ответственности за решения, принятые на основе сигналов бота.
