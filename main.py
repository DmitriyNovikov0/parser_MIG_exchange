import logging
import os
import sys
import time
from datetime import datetime
from dateutil.relativedelta import relativedelta
import pandas as pd
import json
import urllib.request
import requests
from MigParser import MigParser

# Поддержка чтения TOML для разных версий Python (встроенный tomllib появился в 3.11)
if sys.version_info >= (3, 11):
    import tomllib
else:
    try:
        import tomli as tomllib
    except ImportError:
        print("Критическая ошибка: Для Python < 3.11 необходимо установить библиотеку tomli (pip install tomli)")
        sys.exit(1)

# --- КОНФИГУРАЦИЯ ЛОГИРОВАНИЯ ---
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s [%(levelname)s] %(message)s',
    handlers=[
        logging.FileHandler("parser_service.log", encoding="utf-8"),
        logging.StreamHandler()
    ]
)
logger = logging.getLogger(__name__)
df_main : pd.DataFrame = pd.DataFrame()


def load_config(config_path: str = "settings.toml") -> dict:
    """Загружает конфигурацию из TOML-файла."""
    if not os.path.exists(config_path):
        logger.critical(f"Файл конфигурации '{config_path}' не найден! Создайте его перед запуском.")
        sys.exit(1)

    try:
        with open(config_path, "rb") as f:
            config = tomllib.load(f)
        logger.info(f"Конфигурация успешно загружена из {config_path}")
        return config
    except Exception as e:
        logger.critical(f"Ошибка при чтении файла конфигурации {config_path}: {e}")
        sys.exit(1)


def send_telegram_message(text: str='', TG_TOKEN:str = None, TG_CHAT_ID:str = None) -> None:
    if not TG_TOKEN or not TG_CHAT_ID:
        return

    text = text[:4000]

    # Очищаем токен от случайных пробелов
    token = str(TG_TOKEN).strip()
    url = f"https://api.telegram.org/bot{token}/sendMessage"
    payload = {"chat_id": str(TG_CHAT_ID).strip(), "text": text, "parse_mode": "HTML"}

    try:
        data = json.dumps(payload).encode('utf-8')
        req = urllib.request.Request(
            url,
            data=data,
            headers={'Content-Type': 'application/json'},
            method='POST'
        )
        with urllib.request.urlopen(req, timeout=5) as response:
            if response.status == 200:
                logging.info("Уведомление в Telegram успешно отправлено!")
            else:
                logging.error(f"Ошибка Telegram API. Код ответа: {response.status}")
    except Exception as e:
        logging.error(f"Не удалось отправить уведомление в Telegram: {e}")


def process_and_append_data(df: pd.DataFrame, file_name: str, sep: str, currencies: list, date_col: str = "date")->None:
    """Функция одного цикла сбора данных: запрашивает, проверяет лимиты, дедуплицирует и сохраняет."""
    if df is None or df.empty:
        logger.warning("На вход передан пустой датафрейм. Сохранение отменено.")
        return

    # Фильтруем колонки, если передан список нужных валют (включая колонку даты)
    keep_cols = [date_col]
    if currencies:
        for curr in currencies:
            keep_cols.append(f"{curr}-buy")
            keep_cols.append(f"{curr}-sell")

    # Оставляем только те колонки, которые реально присутствуют в исходном df
    available_cols = [col for col in keep_cols if col in df.columns]
    df_new = df[available_cols].copy()

    try:
        df_new[date_col] = pd.to_datetime(df_new[date_col], format="%d.%m.%Y %H:%M", errors='coerce')
        # Удаляем строки, если дата не распарсилась (стала NaT)
        df_new = df_new.dropna(subset=[date_col])
    except Exception as e:
        logger.error(f"Ошибка преобразования дат в новых данных: {e}")
        return


    file_exists = os.path.isfile(file_name)

    # Дедупликация
    if file_exists:
        try:
            # Читаем только колонку с датами для экономии памяти
            df_existing = pd.read_csv(file_name, sep=sep)
            df_existing[date_col] = pd.to_datetime(df_existing[date_col], format="%d.%m.%Y %H:%M", errors='coerce')
            df_existing = df_existing.dropna(subset=[date_col])

            # Запоминаем сколько строк было изначально
            old_count = len(df_existing)
            df_combined = pd.concat([df_existing, df_new], ignore_index=True)
            df_combined.drop_duplicates(subset=[date_col], keep='first', inplace=True)

            # Вычисляем, сколько реально новых строк добавилось
            new_rows_count = len(df_combined) - old_count

            if new_rows_count <= 0:
                logger.info("Новых уникальных записей нет. Файл истории не изменялся.")
                return

            logger.info(f"Найдено новых уникальных строк для добавления: {new_rows_count}")
            df_final = df_combined

        except Exception as e:
            logger.error(f"Ошибка обработки и дедупликации файла: {e}. Запись прервана во избежание порчи данных.")
            return
    else:
        # Если файла нет, финальным датафреймом становятся новые данные
        df_final = df_new

    # Сортировка по дате (от старых к новым) перед сохранением
    df_final.sort_values(by=date_col, ascending=True, inplace=True)

    # Атомарная запись в файл (защита от повреждения файла при сбое)
    temp_file = f"{file_name}.tmp"

    # Запись в файл
    try:
        df_to_save = df_final.copy()
        # Переводим дату обратно в строковый формат для красивого хранения в CSV
        df_to_save[date_col] = df_to_save[date_col].dt.strftime('%d.%m.%Y %H:%M')

        df_to_save.to_csv(temp_file, sep=sep, index=False, encoding="utf-8-sig")

        if os.path.exists(temp_file):
            os.replace(temp_file, file_name)

        logger.info(f"Файл '{file_name}' успешно сохранен. Всего строк в базе: {len(df_to_save)}.")

    except Exception as e:
        logger.critical(f"Критическая ошибка записи в CSV: {e}")
        if os.path.exists(temp_file):
            os.remove(temp_file)

def run_parser_service():
    # Загружаем настройки
    config = load_config("settings.toml")

    # Распаковываем секции
    tg_config = config.get("telegram", {})
    parser_config = config.get("parser", {})
    limits_config = config.get("limits", {})

    # Извлекаем список валют прямо из названий секций лимитов
    target_currencies = list(limits_config.keys())
    # Инициализируем парсер
    parser = MigParser()
    interval_hours = parser_config.get("interval_hours", 3.0)
    seconds_to_sleep = int(interval_hours * 3600)
    csv_file_name = parser_config.get("file_name", "result.csv")
    csv_separator = parser_config.get("csv_separator", ";")
    #данные для телеграм
    TG_TOKEN = tg_config.get("bot_token", "")
    TG_CHAT_ID = tg_config.get("chat_id", "")


    logger.info("🤖 Служба периодического парсинга и Telegram-мониторинга запущена.")
    logger.info("Получаем исторические данные за год.....")
    # Первичный сбор базы данных за прошлый период
    df_main = parser.get_archive_from_period(
        from_date=pd.to_datetime('01.01.2025', format='%d.%m.%Y'),
        to_date=datetime.now(),
        currencies_filter=target_currencies
    )

    if df_main is None or df_main.empty:
        logger.error("Критическая ошибка! Не удалось получить стартовые архивные данные!")
        return

    logger.info(f"Параметры: Интервал={interval_hours}ч, Файл={parser_config.get('file_name')}, Валюты={target_currencies}")

    try:
        while True:
            logger.info("=== Запуск плановой сессии сбора данных ===")
            df_tmp = parser.get_archive_date(currencies_filter=target_currencies)

            # Если свежие данные пришли и они не пустые — запускаем мониторинг лимитов
            if df_tmp is not None and not df_tmp.empty:

                # Проверяем лимиты ТОЛЬКО для вновь пришедших строк (df_tmp), а не для всей базы
                for currency in target_currencies:
                    #если дата просто пропускаем итерацию
                    if currency == 'date':
                        continue

                    column_name_buy = f'{currency}-buy'
                    # Проверяем, есть ли вообще колонка этой валюты в свежем ответе парсера
                    if column_name_buy not in df_tmp.columns:
                        continue

                    try:
                        # Берем значение из последней строки ИМЕННО СВЕЖЕГО ответа парсера
                        current_value = float(df_tmp[column_name_buy].iloc[-1])
                        limit_min = float(limits_config.get(currency)['min'])
                        limit_max = float(limits_config.get(currency)['max'])
                    except (ValueError, TypeError) as e:
                        logger.error(f"Не удалось перевести котировки {currency} в числовой формат: {e}")
                        continue

                    # Логика триггера лимитов
                    if current_value < limit_min or current_value > limit_max:
                        logger.info(
                            f"Отправляем в Telegram сообщение: стоимость {currency} ({current_value}) вышла из коридора.")

                        # Текст изменен с "продажи" на "покупки" в соответствии с логикой column_name_buy
                        if current_value < limit_min:
                            emoji = f"🟢 - цена покупки {currency.upper()} опустилась ниже заданного предела"
                        else:
                            emoji = f"🔴 - цена покупки {currency.upper()} поднялась выше заданного предела"

                        msg_text = (
                            f"{emoji}\n"
                            f"📊 <b>Текущая цена: {current_value}</b>\n\n"
                            f"💰 Заданный порог: <code>{limit_min} - {limit_max}</code>\n"
                        )
                        send_telegram_message(text=msg_text, TG_TOKEN=TG_TOKEN, TG_CHAT_ID=TG_CHAT_ID)

                    # Объединяем глобальную базу с новыми данными
                df_combined = pd.concat([df_main, df_tmp], ignore_index=True)
                df_main = df_combined.drop_duplicates(subset=['date'], keep='first')
            else:
                logger.warning("Текущая сессия парсинга вернула пустые данные. Лимиты не проверяются.")

            #parser.save_df_to_csv(df_main, file_name=csv_file_name)
            #дозапись с проверкой
            process_and_append_data(
                df=df_main,
                file_name=csv_file_name,
                sep=csv_separator,
                currencies=target_currencies,
                date_col="date"
            )
            logger.info(f"Сессия завершена. Следующий запуск через {interval_hours} ч. Ожидание...")
            time.sleep(seconds_to_sleep)
    except KeyboardInterrupt:
        logger.info("🛑 Служба автозапуска остановлена оператором вручную (Ctrl+C).")
        # ИСПРАВЛЕНО: Переданы точные параметры сохранения, чтобы данные не стерлись при закрытии скрипта
        process_and_append_data(
            df=df_main,
            file_name=csv_file_name,
            sep=csv_separator,
            currencies=target_currencies,
            date_col="date"
        )
        logger.info("Данные перед выходом успешно заархивированы.")


if __name__ == '__main__':
    run_parser_service()
