import json
import re
import time
from pathlib import Path

import pandas as pd
from selenium import webdriver
from selenium.common.exceptions import (
    NoSuchElementException,
    StaleElementReferenceException,
    TimeoutException,
    WebDriverException,
)
from selenium.webdriver.chrome.service import Service
from selenium.webdriver.common.by import By
from selenium.webdriver.support import expected_conditions as EC
from selenium.webdriver.support.ui import Select, WebDriverWait
from webdriver_manager.chrome import ChromeDriverManager


BASE_URL = "https://app.conagua.gob.mx/ConsultaRepda.aspx"
OUTPUT_CSV = Path("data/raw/coordenadas_repda_completo.csv")
STATE_FILE = Path("data/interim/repda_scraper_state.json")

SEARCH_MODE_ID = "ContentPlaceHolder1_RB_1"
DOWNLOAD_TYPE_ID = "ContentPlaceHolder1_RadioTipoAprovechamientoP_2"
CUENCA_ID = "ContentPlaceHolder1_CboOC"
ESTADO_ID = "ContentPlaceHolder1_CboEstadoP"
SEARCH_BUTTON_ID = "ContentPlaceHolder1_BtnBuscarP"
RESULTS_TABLE_ID = "ContentPlaceHolder1_GVRepda"
PAGER_LINK_ID_PREFIX = "ContentPlaceHolder1_rptPager_lnkPage_"
DETAIL_DOWNLOAD_TYPE_ID = "ContentPlaceHolder1_RadioTipoAprovechamiento1_2"
DETAIL_COORDS_TABLE_ID = "ContentPlaceHolder1_GVResidualesF1"
DETAIL_BACK_BUTTON_IDS = [
    "ContentPlaceHolder1_BtnRegresar",
    "ContentPlaceHolder1_BtnVolver",
]


def normalize_space(value):
    if value is None:
        return ""
    return re.sub(r"\s+", " ", str(value)).strip()


def load_existing_rows(path):
    if not path.exists():
        return []
    try:
        df = pd.read_csv(path)
        return df.fillna("").to_dict("records")
    except Exception:
        return []


def infer_resume_point(rows):
    if not rows:
        return {"page_number": 1, "row_offset": 0}

    page_to_indices = {}
    for row in rows:
        try:
            page = int(float(row.get("pagina_resultados", 0)))
            index = int(float(row.get("indice_pagina", -1)))
        except (TypeError, ValueError):
            continue
        page_to_indices.setdefault(page, set()).add(index)

    if not page_to_indices:
        return {"page_number": 1, "row_offset": 0}

    max_page = max(page_to_indices)
    max_index = max(page_to_indices[max_page])

    # REPDA está mostrando 100 registros por página en lo que verificamos.
    if max_index >= 99:
        return {"page_number": max_page + 1, "row_offset": 0}

    return {"page_number": max_page, "row_offset": max_index + 1}


def write_rows(rows, path):
    pd.DataFrame(rows).to_csv(path, index=False)


def save_state(page_number, row_offset):
    STATE_FILE.write_text(
        json.dumps({"page_number": page_number, "row_offset": row_offset}, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )


def load_state():
    if not STATE_FILE.exists():
        return {"page_number": 1, "row_offset": 0}
    try:
        return json.loads(STATE_FILE.read_text(encoding="utf-8"))
    except Exception:
        return {"page_number": 1, "row_offset": 0}


def build_driver():
    options = webdriver.ChromeOptions()
    options.add_argument("--start-maximized")
    options.add_argument("--disable-blink-features=AutomationControlled")
    options.add_argument("--disable-notifications")
    return webdriver.Chrome(
        service=Service(ChromeDriverManager().install()),
        options=options,
    )


def wait_for_results_table(driver, wait):
    return wait.until(EC.presence_of_element_located((By.ID, RESULTS_TABLE_ID)))


def wait_for_page_ready(driver, timeout=20):
    WebDriverWait(driver, timeout).until(
        lambda d: d.execute_script("return document.readyState") == "complete"
    )


def click_when_ready(driver, wait, by, value):
    element = wait.until(EC.presence_of_element_located((by, value)))
    wait.until(lambda d: element.is_displayed())
    try:
        wait.until(EC.element_to_be_clickable((by, value))).click()
    except Exception:
        driver.execute_script("arguments[0].click();", element)
    return element


def run_search(driver, wait):
    last_error = None
    for attempt in range(3):
        try:
            driver.get(BASE_URL)
            wait_for_page_ready(driver, 30)

            click_when_ready(driver, wait, By.ID, SEARCH_MODE_ID)
            click_when_ready(driver, wait, By.ID, DOWNLOAD_TYPE_ID)

            cuenca_select = Select(wait.until(EC.presence_of_element_located((By.ID, CUENCA_ID))))
            cuenca_select.select_by_visible_text("LERMA SANTIAGO PACIFICO")
            time.sleep(2)

            estado_select = Select(wait.until(EC.presence_of_element_located((By.ID, ESTADO_ID))))
            estado_select.select_by_visible_text("JALISCO")
            time.sleep(2)

            click_when_ready(driver, wait, By.ID, SEARCH_BUTTON_ID)
            wait_for_results_table(driver, wait)
            return
        except Exception as exc:
            last_error = exc
            time.sleep(2)

    raise last_error


def current_page_number(driver):
    pager_links = driver.find_elements(By.XPATH, "//a[starts-with(@id, 'ContentPlaceHolder1_rptPager_lnkPage_')]")
    for item in pager_links:
        text = normalize_space(item.text)
        class_name = (item.get_attribute("class") or "").lower()
        if text.isdigit() and "page_disabled" in class_name:
            return int(text)

    for item in pager_links:
        text = normalize_space(item.text)
        if text.isdigit():
            try:
                page_num = int(text)
                class_name = (item.get_attribute("class") or "").lower()
                if "page_disabled" not in class_name:
                    return max(1, page_num - 1)
            except ValueError:
                continue

    active_page = driver.find_elements(By.XPATH, "//*[contains(@class,'page_disabled') and normalize-space(text()) != '']")
    for item in active_page:
        text = normalize_space(item.text)
        if text.isdigit():
            return int(text)
    return 1


def click_page(driver, wait, page_number):
    pager_links = driver.find_elements(By.XPATH, "//a[starts-with(@id, 'ContentPlaceHolder1_rptPager_lnkPage_')]")
    for link in pager_links:
        if normalize_space(link.text) != str(page_number):
            continue
        class_name = (link.get_attribute("class") or "").lower()
        if "page_disabled" in class_name and current_page_number(driver) == page_number:
            return True
        try:
            driver.execute_script("arguments[0].click();", link)
            wait_for_results_table(driver, wait)
            wait.until(lambda d: current_page_number(d) == page_number)
            time.sleep(1.5)
            return True
        except Exception:
            continue
    return False


def find_detail_links(driver):
    table = driver.find_element(By.ID, RESULTS_TABLE_ID)
    return table.find_elements(By.XPATH, ".//a[contains(@href, 'lnkDetalles')]")


def read_result_row(link):
    row = link.find_element(By.XPATH, "./ancestor::tr")
    cells = row.find_elements(By.TAG_NAME, "td")
    return {
        "titular": normalize_space(cells[0].text) if len(cells) > 0 else "",
        "registro": normalize_space(link.text),
        "uso": normalize_space(cells[2].text) if len(cells) > 2 else "",
        "autoridad_emisora": normalize_space(cells[3].text) if len(cells) > 3 else "",
        "fecha_registro": normalize_space(cells[4].text) if len(cells) > 4 else "",
        "volumen_extraccion_m3_anio": normalize_space(cells[5].text) if len(cells) > 5 else "",
        "anexos_superficiales": normalize_space(cells[6].text) if len(cells) > 6 else "",
        "volumen_superficiales_m3_anio": normalize_space(cells[7].text) if len(cells) > 7 else "",
        "anexos_subterraneas": normalize_space(cells[8].text) if len(cells) > 8 else "",
        "volumen_subterraneas_m3_anio": normalize_space(cells[9].text) if len(cells) > 9 else "",
        "numero_anexos_descarga": normalize_space(cells[10].text) if len(cells) > 10 else "",
        "volumen_descarga_m3_dia_resultado": normalize_space(cells[11].text) if len(cells) > 11 else "",
        "anexos_zonas_federales": normalize_space(cells[12].text) if len(cells) > 12 else "",
        "superficie_m2": normalize_space(cells[13].text) if len(cells) > 13 else "",
    }


def safe_text(element):
    try:
        return normalize_space(element.text)
    except StaleElementReferenceException:
        return ""


def extract_coords_from_detail(driver, wait):
    try:
        wait.until(EC.element_to_be_clickable((By.ID, DETAIL_DOWNLOAD_TYPE_ID))).click()
    except TimeoutException:
        pass

    coords_table = wait.until(EC.presence_of_element_located((By.ID, DETAIL_COORDS_TABLE_ID)))
    rows = coords_table.find_elements(By.TAG_NAME, "tr")

    descarga_rows = []
    for row in rows[1:]:
        cells = row.find_elements(By.TAG_NAME, "td")
        if len(cells) >= 14:
            descarga_rows.append(
                {
                    "numero_descarga": normalize_space(cells[0].text),
                    "latitud": normalize_space(cells[1].text),
                    "longitud": normalize_space(cells[2].text),
                    "estado_descarga": normalize_space(cells[3].text),
                    "municipio_descarga": normalize_space(cells[4].text),
                    "region_hidrologica": normalize_space(cells[5].text),
                    "cuenca": normalize_space(cells[6].text),
                    "cuerpo_receptor": normalize_space(cells[7].text),
                    "descarga_afluente": normalize_space(cells[8].text),
                    "procedencia": normalize_space(cells[9].text),
                    "forma_descargar": normalize_space(cells[10].text),
                    "tipo_descarga": normalize_space(cells[11].text),
                    "volumen_descarga_m3_dia_detalle": normalize_space(cells[12].text),
                    "volumen_descarga_m3_anio_detalle": normalize_space(cells[13].text),
                }
            )

    return descarga_rows


def go_back_to_results(driver, wait):
    for button_id in DETAIL_BACK_BUTTON_IDS:
        try:
            button = driver.find_element(By.ID, button_id)
            driver.execute_script("arguments[0].click();", button)
            wait_for_results_table(driver, wait)
            time.sleep(1)
            return
        except NoSuchElementException:
            continue
        except TimeoutException:
            continue

    driver.back()
    wait_for_results_table(driver, wait)
    time.sleep(1)


def recover_results_context(driver, wait, page_number):
    run_search(driver, wait)
    if page_number > 1:
        moved = click_page(driver, wait, page_number)
        if not moved:
            raise RuntimeError(f"No fue posible restaurar la página {page_number}")
    wait_for_results_table(driver, wait)
    time.sleep(1)


def build_record_key(result_row, href):
    registro = normalize_space(result_row.get("registro", ""))
    titular = normalize_space(result_row.get("titular", ""))
    fecha = normalize_space(result_row.get("fecha_registro", ""))

    if registro:
        return f"registro::{registro}"
    if titular or fecha:
        return f"titular_fecha::{titular}::{fecha}"
    return f"href::{href}"


def process_page(driver, wait, page_number, row_offset, rows, seen_ids):
    links = find_detail_links(driver)
    total_links = len(links)
    print(f"Procesando página {page_number} con {total_links} registros visibles")

    for index in range(row_offset, total_links):
        links = find_detail_links(driver)
        link = links[index]
        title = safe_text(link)
        result_row = read_result_row(link)
        detail_href = link.get_attribute("href") or ""
        identifier = build_record_key(result_row, detail_href)

        if identifier and identifier in seen_ids:
            print(f"Saltando registro ya guardado: {title}")
            continue

        print(f"Abrir {index + 1}/{total_links}: {title}")
        try:
            driver.execute_script("arguments[0].scrollIntoView({block: 'center'});", link)
            driver.execute_script("arguments[0].click();", link)

            anexos_descarga = result_row.get("numero_anexos_descarga", "")
            if anexos_descarga in {"0", "0.00", "0,00", ""}:
                descarga_rows = []
            else:
                descarga_rows = extract_coords_from_detail(driver, wait)

            if descarga_rows:
                for descarga in descarga_rows:
                    rows.append(
                        {
                            **result_row,
                            **descarga,
                            "record_key": identifier,
                            "detalle_href": detail_href,
                            "pagina_resultados": page_number,
                            "indice_pagina": index,
                        }
                    )
            else:
                rows.append(
                        {
                            **result_row,
                            "record_key": identifier,
                            "detalle_href": detail_href,
                            "numero_descarga": "",
                            "latitud": "",
                            "longitud": "",
                        "estado_descarga": "",
                        "municipio_descarga": "",
                        "region_hidrologica": "",
                        "cuenca": "",
                        "cuerpo_receptor": "",
                        "descarga_afluente": "",
                        "procedencia": "",
                        "forma_descargar": "",
                        "tipo_descarga": "",
                        "volumen_descarga_m3_dia_detalle": "",
                        "volumen_descarga_m3_anio_detalle": "",
                        "pagina_resultados": page_number,
                        "indice_pagina": index,
                        "error": "sin_filas_detalle",
                    }
                )

            if identifier:
                seen_ids.add(identifier)

            write_rows(rows, OUTPUT_CSV)
            save_state(page_number, index + 1)
            print(f"Guardado: {title} -> {len(descarga_rows)} descarga(s)")
        except TimeoutException:
            rows.append(
                {
                    "record_key": identifier,
                    "detalle_href": detail_href,
                    **result_row,
                    "numero_descarga": "",
                    "latitud": "",
                    "longitud": "",
                    "estado_descarga": "",
                    "municipio_descarga": "",
                    "region_hidrologica": "",
                    "cuenca": "",
                    "cuerpo_receptor": "",
                    "descarga_afluente": "",
                    "procedencia": "",
                    "forma_descargar": "",
                    "tipo_descarga": "",
                    "volumen_descarga_m3_dia_detalle": "",
                    "volumen_descarga_m3_anio_detalle": "",
                    "pagina_resultados": page_number,
                    "indice_pagina": index,
                    "error": "timeout_detalle",
                }
            )
            if identifier:
                seen_ids.add(identifier)
            write_rows(rows, OUTPUT_CSV)
            save_state(page_number, index + 1)
            print(f"Timeout en detalle: {title}")
        except WebDriverException as exc:
            print(f"Error con {title}: {exc}")
            rows.append(
                {
                    **result_row,
                    "record_key": identifier,
                    "detalle_href": detail_href,
                    "numero_descarga": "",
                    "latitud": "",
                    "longitud": "",
                    "estado_descarga": "",
                    "municipio_descarga": "",
                    "region_hidrologica": "",
                    "cuenca": "",
                    "cuerpo_receptor": "",
                    "descarga_afluente": "",
                    "procedencia": "",
                    "forma_descargar": "",
                    "tipo_descarga": "",
                    "volumen_descarga_m3_dia_detalle": "",
                    "volumen_descarga_m3_anio_detalle": "",
                    "pagina_resultados": page_number,
                    "indice_pagina": index,
                    "error": f"webdriver:{type(exc).__name__}",
                }
            )
            if identifier:
                seen_ids.add(identifier)
            write_rows(rows, OUTPUT_CSV)
            save_state(page_number, index + 1)
        except Exception as exc:
            print(f"Error inesperado con {title}: {exc}")
            rows.append(
                {
                    **result_row,
                    "record_key": identifier,
                    "detalle_href": detail_href,
                    "numero_descarga": "",
                    "latitud": "",
                    "longitud": "",
                    "estado_descarga": "",
                    "municipio_descarga": "",
                    "region_hidrologica": "",
                    "cuenca": "",
                    "cuerpo_receptor": "",
                    "descarga_afluente": "",
                    "procedencia": "",
                    "forma_descargar": "",
                    "tipo_descarga": "",
                    "volumen_descarga_m3_dia_detalle": "",
                    "volumen_descarga_m3_anio_detalle": "",
                    "pagina_resultados": page_number,
                    "indice_pagina": index,
                    "error": f"unexpected:{type(exc).__name__}",
                }
            )
            if identifier:
                seen_ids.add(identifier)
            write_rows(rows, OUTPUT_CSV)
            save_state(page_number, index + 1)
        finally:
            try:
                recover_results_context(driver, wait, page_number)
            except Exception as exc:
                print(f"No fue posible volver limpiamente a resultados: {exc}")
                raise

    save_state(page_number + 1, 0)


def no_more_rows(driver):
    try:
        return len(find_detail_links(driver)) == 0
    except Exception:
        return True


def main():
    rows = load_existing_rows(OUTPUT_CSV)
    seen_ids = set()
    for row in rows:
        record_key = row.get("record_key", "")
        if record_key:
            seen_ids.add(record_key)
            continue

        registro = normalize_space(row.get("registro", ""))
        titular = normalize_space(row.get("titular", ""))
        fecha = normalize_space(row.get("fecha_registro", ""))
        href = row.get("detalle_href", "")

        if registro:
            seen_ids.add(f"registro::{registro}")
        elif titular or fecha:
            seen_ids.add(f"titular_fecha::{titular}::{fecha}")
        elif href:
            seen_ids.add(f"href::{href}")
    state = load_state()
    inferred = infer_resume_point(rows)

    try:
        state_page = max(1, int(state.get("page_number", 1)))
        state_row = max(0, int(state.get("row_offset", 0)))
    except (TypeError, ValueError):
        state_page = 1
        state_row = 0

    inferred_page = inferred["page_number"]
    inferred_row = inferred["row_offset"]

    # Si el state quedó adelantado respecto a lo realmente guardado, confiamos en el CSV.
    if state_page > inferred_page:
        start_page = inferred_page
        start_row = inferred_row
    elif state_page == inferred_page:
        start_page = state_page
        start_row = min(state_row, inferred_row) if rows else state_row
    else:
        start_page = state_page
        start_row = state_row

    print(f"Registros previos: {len(rows)}")
    print(f"Reanudando desde página {start_page}, fila {start_row}")

    driver = build_driver()
    wait = WebDriverWait(driver, 20)

    try:
        run_search(driver, wait)

        if start_page > 1:
            moved = click_page(driver, wait, start_page)
            if not moved:
                raise RuntimeError(f"No fue posible llegar a la página {start_page}")

        page_number = start_page
        row_offset = start_row

        while True:
            if no_more_rows(driver):
                print("No hay registros visibles; se detiene el scraping.")
                break

            process_page(driver, wait, page_number, row_offset, rows, seen_ids)
            next_page = page_number + 1

            if not click_page(driver, wait, next_page):
                print("No se encontró una página siguiente; scraping terminado.")
                break

            page_number = next_page
            row_offset = 0

    finally:
        write_rows(rows, OUTPUT_CSV)
        driver.quit()


if __name__ == "__main__":
    main()
