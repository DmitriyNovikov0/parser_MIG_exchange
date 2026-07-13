import logging
import requests
from bs4 import BeautifulSoup
import pandas as pd
from datetime import datetime
from dateutil.relativedelta import relativedelta
import numpy as np
import os


#потом убрать!
import sys

# Настройка логирования
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s [%(levelname)s] %(message)s',
    handlers=[
        logging.FileHandler("parser.log", encoding="utf-8"),
        logging.StreamHandler()
    ]
)
logger = logging.getLogger(__name__)


class MigParser:
    """Класс для парсинга и предобработки архивных курсов валют с сайта mig.kz."""

    # ИСПРАВЛЕНО: Добавлен точный URL для архивного поиска
    BASE_URL = 'https://mig.kz'

    def __init__(self):
        self.session = requests.Session()
        self.session.headers.update({
            'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36'
        })


    def _get_soup(self, html)->BeautifulSoup:
        """Вспомогательный метод для создания объекта BeautifulSoup."""
        return BeautifulSoup(html, 'lxml')

    def _request_page(self, url: str, page_number: int, payload: dict) -> str:
        """
        функция возвращает текст htnl страницы
        :param page_number:
        :param payload:
        :return:
        """
        payload['page'] = str(page_number)
        try:
            url = url #f'{self.BASE_URL}/archive/search'
            response = self.session.post(url, data=payload, timeout=15)
            response.raise_for_status()
            return response.text
        except requests.RequestException as e:
            logger.error(f"Сетевая ошибка при запросе страницы {page_number}: {e}")
            return ""

    def _get_pages_count(self, html: str) -> int:
        if not html:
            return 0
        soup = self._get_soup(html)
        pagination = soup.find('ul', class_='pagination')
        return len(pagination.find_all('li')) if pagination else 1

    def get_table_data(self, html: str) -> pd.DataFrame | None:
        if not html:
            logger.warning(f"Данных для парсинга не найдено!")
            return None

        soup = self._get_soup(html)
        table = soup.find('tbody')

        if table is None:
            logger.warning(f"Таблица пустая - нет строк!")
            return None

        cell_name =[]
        out_table = []
        for row in table.find_all('tr'):
            cells = row.find_all(['td', 'th'])
            if not cells:
                continue

            if not cell_name:
                cell_name = [cell.get("class")[0] if cell.get("class") else f"col_{i}"
                             for i, cell in enumerate(cells)]

            row_data = [cell.get_text(strip=True) for cell in cells]
            # Если строка не пустая добавляем в список
            if row_data:
                out_table.append(row_data)

        if not out_table:
            logger.warning("Не удалось собрать строки из таблицы!")
            return None

        df = pd.DataFrame(out_table, columns=cell_name)
        return df

    def _change_data_to_df(self, df: pd.DataFrame, delite_data_coll = True) -> pd.DataFrame:
        months_map = {
            r'\bянваря\b': '.01.', r'\bфевраля\b': '.02.', r'\bмарта\b': '.03.',
            r'\bапреля\b': '.04.', r'\bмая\b': '.05.', r'\bиюня\b': '.06.',
            r'\bиюля\b': '.07.', r'\bавгуста\b': '.08.', r'\bсентября\b': '.09.',
            r'\bоктября\b': '.10.', r'\bноября\b': '.11.', r'\bдекабря\b': '.12.'
        }

        clean_date = df['date-label'].str.lower().replace(months_map, regex=True)
        # Убираем пробелы вокруг точек, если они есть
        clean_date = clean_date.str.replace(r'\s+\.\s*', '.', regex=True).str.replace(r'\s*\.\s+', '.', regex=True)

        df.insert(0, 'date', clean_date)
        if delite_data_coll:
            df.drop('date-label', axis=1, inplace=True)
        return df

    def get_archive_date(self, from_date=datetime.now(), to_date=datetime.now(),
                         currencies_filter:list | None = None) -> pd.DataFrame|None:
        payload = {
            'page': 1,
            'from[day]': f"{from_date.day:02d}",
            'from[month]': f"{from_date.month:02d}",
            'from[year]': str(from_date.year),
            'to[day]': f"{to_date.day:02d}",
            'to[month]': f"{to_date.month:02d}",
            'to[year]': str(to_date.year),
        }

        archive_url = f'{self.BASE_URL}/archive/search'
        html_data = self._request_page(url=archive_url, page_number=1, payload=payload)
        if not html_data:
            logger.error("Прерывание работы: не удалось собрать HTML-код таблиц.")
            return

        county_pages = self._get_pages_count(html_data)

        collected_df = self.get_table_data(html_data)
        if collected_df is None:
            logger.error("Сбор данных завершился неудачей. DataFrame пуст.")
            return
        collected_df = self._change_data_to_df(collected_df)

        if county_pages > 1:
            for page_nmb in range(2, county_pages + 1):
                logger.info(f"Парсим страницу: {page_nmb}")
                html_data = self._request_page(url=archive_url, page_number=page_nmb, payload=payload)
                df = self.get_table_data(html_data)
                if df.empty is None:
                    logger.error(f"Ошибка получения данных на итерации {page_nmb}")
                    continue
                df = self._change_data_to_df(df)
                collected_df = pd.concat([collected_df, df], ignore_index=True)

        if currencies_filter:
            currencies_filter.append('date')
            columns_to_drop = [
                col for col in collected_df.columns
                if not any(word in col for word in currencies_filter)
            ]
            collected_df.drop(columns=columns_to_drop, inplace=True)
        return collected_df

    def get_archive_from_period(self, from_date=pd.to_datetime('01.01.2026', format='%d.%m.%Y'), to_date=datetime.now(),
                                currencies_filter:list | None = None) -> None:
        """т.к. на сайте у мига хрень с пагинацией делаем костыли"""
        logger.info("Старт сбора данных...")
        try:
            self.session.get(self.BASE_URL, timeout=10)
        except requests.RequestException as e:
            logger.critical(f"Не удалось установить начальное соединение с сайтом: {e}")
            return

        frames = []
        while from_date <= to_date:
            logger.info(f"Парсим за дату {from_date}")
            end_date = from_date + pd.offsets.MonthEnd(0)
            df = self.get_archive_date(from_date=from_date, to_date=end_date)
            if not df.empty:
                frames.append(df)

            from_date  += relativedelta(months=1)

        if frames:
            collected_df = pd.concat(frames, ignore_index=True)
            collected_df = collected_df.drop_duplicates(subset=['date'])
            collected_df.sort_values(by='date', ascending=True, inplace=True)
            collected_df.reset_index(drop=True, inplace=True)

            if currencies_filter:
                currencies_filter.append('date')
                columns_to_drop = [
                    col for col in collected_df.columns
                    if not any(word in col for word in currencies_filter)
                ]
                collected_df.drop(columns=columns_to_drop, inplace=True)

            return collected_df
        else:
            logger.warning("Данные не найдены ни за один период")

    def save_df_to_csv(self, df: pd.DataFrame, file_name: str = 'result.csv') -> None:
        try:
            df.to_csv(file_name, index=False, sep=';', encoding='utf-8-sig')
            logger.info(f"Файл '{file_name}' успешно сохранен.")
        except PermissionError:
            logger.error(
                f"Ошибка доступа! Возможно, файл '{file_name}' открыт. Закройте его и повторите попытку.")
        except OSError as e:
            logger.error(f"Системная ошибка при сохранении файла: {e}")
        except Exception as e:
            logger.error(f"Критическая ошибка записи. Исходный файл не поврежден. Детали: {e}")
            if os.path.exists(file_name):
                os.remove(file_name)
        return
# для отладки, потом убрать!
#список валют
#'["RUB","USD","EUR","KGS","GBP","CNY","GLD","CHF","HKD","GEL","AED","INR","CAD","MYR","PLN","TRY","THB","UZS","UAH","CZK","ILS","KRW","JPY"]'