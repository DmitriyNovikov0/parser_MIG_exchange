import logging
import os
import sys
import pandas as pd
import numpy as np
import matplotlib.pyplot as plt
from statsmodels.tsa.statespace.sarimax import SARIMAX

# --- НАСТРОЙКА ЛОГИРОВАНИЯ ---
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s [%(levelname)s] %(message)s'
)
logger = logging.getLogger(__name__)

# --- НАСТРОЙКИ ПРОГНОЗИРОВАНИЯ ---
CSV_FILE = "mig_currencies_database.csv"  # Имя вашего файла БД
SEP = ";"  # Разделитель из settings.toml
TARGET_CURRENCY = "USD"  # Какую валюту прогнозируем
TARGET_TYPE = "buy"  # "Покупка" или "Продажа"
FORECAST_DAYS = 30  # На сколько дней вперед строить прогноз


def load_and_prepare_data(file_name: str, sep: str, currency: str, price_type: str) -> pd.Series:
    """Загружает архив данных, фильтрует нужную колонку и готовит ровный дневной временной ряд."""
    if not os.path.exists(file_name):
        logger.critical(f"Файл данных '{file_name}' не найден! Сначала накопите историю парсером.")
        sys.exit(1)

    column_name = f"{currency}-{price_type}"
    logger.info(f"Загрузка данных из {file_name} для колонки {column_name}...")

    # Читаем только время и целевую колонку
    try:
        df = pd.read_csv(file_name, sep=sep, usecols=["date", column_name])
    except ValueError:
        logger.critical(f"В файле отсутствует колонка 'Время' или '{column_name}'!")
        sys.exit(1)

    # Преобразуем время в datetime
    df["date"] = pd.to_datetime(df["date"], format="%d.%m.%Y %H:%M")
    df = df.set_index("date").sort_index()

    # Избавляемся от внутридневных колебаний: берем среднее значение курса за каждый день
    # Это делает временной ряд стабильным для математических моделей
    daily_series = df[column_name].resample('D').mean()

    # Если в истории есть дни без записей (выходные), заполняем их методом forward fill
    total_nans = daily_series.isna().sum()
    if total_nans > 0:
        logger.info(f"Обнаружено {total_nans} дней без данных. Заполняем пропуски...")
        daily_series = daily_series.ffill().bfill()

    if len(daily_series.dropna()) < 10:
        logger.critical("Недостаточно данных для обучения модели! Накопите хотя бы 10-14 дней истории.")
        sys.exit(1)

    return daily_series


def train_and_forecast(series: pd.Series, steps: int) -> tuple[pd.Series, pd.DataFrame]:
    """Обучает модель SARIMAX и строит прогноз с доверительными интервалами."""
    logger.info("Запуск математического моделирования временного ряда...")

    # Базовая конфигурация ARIMA(1, 1, 1):
    # p=1 (зависимость от предыдущего дня), d=1 (учет тренда), q=1 (сглаживание шума)
    model = SARIMAX(series, order=(1, 1, 1), enforce_stationarity=False, enforce_invertibility=False)
    model_fitted = model.fit(disp=False)

    # Получаем прогноз и доверительные интервалы (границы погрешности)
    forecast_results = model_fitted.get_forecast(steps=steps)

    forecast_mean = forecast_results.predicted_mean
    confidence_intervals = forecast_results.conf_int(alpha=0.05)  # 95% уверенности

    return forecast_mean, confidence_intervals


def save_and_plot_results(history: pd.Series, forecast: pd.Series, conf_int: pd.DataFrame, currency: str,
                          price_type: str):
    """Выводит результаты в консоль, сохраняет их в CSV и строит график прогноза."""
    # 1. Вывод в консоль
    print(f"\n📈 --- ПРОГНОЗ КУРСА {currency} ({price_type}) НА {FORECAST_DAYS} ДНЕЙ ---")
    forecast_df = pd.DataFrame({
        "Ожидаемый_Курс": forecast.round(2),
        "Минимум_Граница": conf_int.iloc[:, 0].round(2),
        "Максимум_Граница": conf_int.iloc[:, 1].round(2)
    })
    print(forecast_df.head(10))  # Показываем первые 10 дней прогноза

    # 2. Сохранение в файл
    output_file = f"forecast_{currency.lower()}_{price_type.lower()}.csv"
    forecast_df.to_csv(output_file, sep=";")
    logger.info(f"Таблица прогноза успешно сохранена в файл: {output_file}")

    # 3. Визуализация (График)
    plt.figure(figsize=(12, 6))

    # Берем последние 30 дней истории для наглядности на графике
    history_tail = history.tail(30)

    plt.plot(history_tail.index, history_tail.values, label="История (последние 30 дней)", color="blue", lw=2)
    plt.plot(forecast.index, forecast.values, label="Прогноз", color="red", linestyle="--", lw=2)

    # Закрашиваем зону неопределенности (доверительный интервал)
    plt.fill_between(forecast.index, conf_int.iloc[:, 0], conf_int.iloc[:, 1], color="pink", alpha=0.3,
                     label="Погрешность (95%)")

    plt.title(f"Прогноз курса {currency} ({price_type}) на {FORECAST_DAYS} дней вперед")
    plt.xlabel("Дата")
    plt.ylabel("Курс в Теньге")
    plt.grid(True, linestyle=":", alpha=0.6)
    plt.legend(loc="upper left")

    # Сохраняем график в картинку
    graph_file = f"forecast_{currency.lower()}_chart.png"
    plt.savefig(graph_file, dpi=300, bbox_inches='tight')
    logger.info(f"График прогноза сохранен в картинку: {graph_file}")
    plt.show()


if __name__ == "__main__":
    # Шаг 1: Готовим данные
    data_series = load_and_prepare_data(CSV_FILE, SEP, TARGET_CURRENCY, TARGET_TYPE)

    # Шаг 2: Прогнозируем
    forecast_mean, confidence_intervals = train_and_forecast(data_series, steps=FORECAST_DAYS)

    # Шаг 3: Сохраняем и рисуем
    save_and_plot_results(data_series, forecast_mean, confidence_intervals, TARGET_CURRENCY, TARGET_TYPE)
