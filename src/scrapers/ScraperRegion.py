import os
import sys
from parsel import Selector
import re
import json
import csv
import random
import time
import undetected_chromedriver as uc

from src.scrapers.reviewScraper import normalize_text_for_comparison
from src.config.paths import COOKIES_FILE

from src.gui_scraper import update_region_progress

# RAÍZ AL PATH (sube 2 niveles desde src/scrapers/)
PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

# IMPORTAR RUTAS CENTRALIZADAS
from src.config.paths import (
    REGIONS_FILE,
    ATTRACTIONS_FILE
)
# Importar funciones de la GUI (si existe)
try:
    import src.gui_scraper as gui_scraper
    log_to_gui = gui_scraper.log_to_gui
    should_stop_scraping = gui_scraper.should_stop_scraping
    GUI_AVAILABLE = True
except (ImportError, AttributeError):
    GUI_AVAILABLE = False
    def log_to_gui(msg, level="INFO"):
        print(msg)  # Fallback a print si no hay GUI
    def should_stop_scraping():
        return False
    
def save_cookies(driver, path=None):
    """Guarda las cookies actuales del navegador en un archivo JSON."""
    cookies = driver.get_cookies()
    if path is None:
        path = COOKIES_FILE
    try:
        with open(path, "w", encoding="utf-8") as f:
            json.dump(cookies, f, indent=2)
        print(f"💾 Cookies guardadas en {path}")
        log_to_gui(f"💾 Cookies guardadas", "SUCCESS")
    except Exception as e:
        print(f"❌ Error al guardar cookies: {e}")

def load_cookies(driver, path=None):
    """Carga cookies guardadas si existen."""
    if path is None:
        path = COOKIES_FILE

    try:
        if not os.path.exists(path):
            print("⚠️ No hay cookies guardadas.")
            return False
    
        with open(path, "r", encoding="utf-8") as f:
            cookies = json.load(f)

        current_domain = driver.current_url.split("/")[2]

        for cookie in cookies:
            try:
                # Limpiar campos problemáticos
                if "expiry" in cookie:
                    del cookie["expiry"]
                if "sameSite" in cookie:
                    del cookie["sameSite"]
                # Asegurarse que el dominio coincide
                if "domain" in cookie:
                    cookie_domain = cookie["domain"].lstrip(".")
                    if not current_domain.endswith(cookie_domain):
                        continue
                driver.add_cookie(cookie)
            except Exception as e:
                print(f"   ⚠️ No se pudo cargar cookie: {e}")
                continue
        
        print(f"🍪 Cookies cargadas desde {path}")
        log_to_gui(f"🍪 Cookies cargadas", "SUCCESS")
        return True
    except Exception as e:
        print(f"❌ Error al cargar cookies: {e}")
        return False
    
def limpiar_cookies(cookies_file: str, max_age_days: int = 7) -> bool:
    """
    Gestiona las cookies guardadas de forma inteligente.
    Retorna True si las cookies son válidas, False si se eliminaron/no existen.
    """
    if cookies_file is None:
        cookies_file = COOKIES_FILE
    try:
        if not os.path.exists(cookies_file):
            print("🍪 No hay cookies previas, se crearán nuevas.")
            return False
        
        # Verificar edad del archivo
        age_days = (time.time() - os.path.getmtime(cookies_file)) / 86400
        
        # Verificar si el archivo está corrupto o vacío
        try:
            with open(cookies_file, "r", encoding="utf-8") as f:
                cookies_data = json.load(f)
                
            if not isinstance(cookies_data, list) or len(cookies_data) == 0:
                print("⚠️ Archivo de cookies inválido, eliminando...")
                os.remove(cookies_file)
                return False
                
        except json.JSONDecodeError:
            print("⚠️ Archivo de cookies corrupto, eliminando...")
            try:
                os.remove(cookies_file)
            except:
                pass
            return False
        # Decisión basada en edad
        if age_days > max_age_days:
            try:
                os.remove(cookies_file)
                print(f"🧹 Cookies antiguas eliminadas (edad: {age_days:.1f} días)")
            except:
                pass
            return False
        else:
            print(f"🍪 Cookies recientes conservadas (edad: {age_days:.1f} días)")
            return True
            
    except Exception as e:
        print(f"⚠️ Error al gestionar cookies: {e}")
        return False

def get_html(driver: uc.Chrome, url: str) -> str:
    """
    Descarga el HTML usando Selenium con undetected-chromedriver para
    evitar el bloqueo de Captcha.
    """
    
    print(f"🤖 Iniciando navegador Selenium para: {url}")
    
    try:
        # Navegar a la URL
        driver.get(url)

        
        # 💡 Pausa inteligente: Espera un tiempo fijo para que JavaScript se ejecute y cargue las atracciones.
        # Esto reemplaza el 'raise_for_status' de httpx.
        print("⏳ Esperando 5 segundos para la carga completa del JavaScript...")
        time.sleep(5) 
        
        # Verificar si el Captcha sigue en el título (indicador de fallo grave)
        if "captcha" in driver.title.lower():
            print("❌ Bloqueo persistente de Captcha en Selenium. La huella digital ha sido detectada.")
            driver.quit()
            return ""

        # Obtener código fuente
        html_content = driver.page_source
        print("✅ HTML cargado con éxito por Selenium.")
        return html_content
        
    except Exception as e:
        print(f"❌ Error en la sesión de Selenium: {e}")
        return ""
    
def choose_output_file_action(filename: str) -> str | None:
    """
    Si el archivo existe, pregunta al usuario si desea:
    (O) Sobrescribir, (A) Añadir (append), (E) Salir.
    Devuelve 'w' (sobrescribir), 'a' (añadir) o None (salir).
    """
    if not os.path.exists(filename):
        return 'a'  # no existe, usar append (creará el archivo)
    prompt = (f"El archivo de salida '{filename}' ya existe.\n"
              "¿Qué quieres hacer? [O] Sobrescribir / [A] Añadir / [E] Salir (por defecto A): ")
    try:
        choice = input(prompt).strip().lower()
    except Exception:
        # En entornos no interactivos, por defecto append
        return 'a'
    if choice == 'o':
        return 'w'
    if choice == 'e':
        return None
    return 'a'


def _parse_attraction_card(card: Selector, domain: str, region_name: str) -> dict:
    """
    Extrae la información de una sola tarjeta de atracción.
    """
    try:
        # 1. Nombre y posicion de la atracción
        # Suponiendo que 'card' es el selector de una tarjeta de atracción
        name_div = card.xpath('.//div[contains(@class, "XfVdV") and contains(@class, "AIbhI")]')
        if name_div:
            full_text = name_div.xpath('string(.)').get() or ''
            # Ahora, limpia el texto para quitar la posición
            position = full_text.split('.', 1)[0].strip()
            name = full_text.split('.', 1)[-1].strip().strip('"')
            print(f"Nombre extraído: {name}")
        else:
            position = "SIN INFO"
            name = "SIN INFO"
            print("⚠️ No se encontró el nombre de la atracción.")
        
        # 3. URL
        url_relative = card.xpath('.//a[contains(@class, "BMQDV") and contains(@href, "/Attraction_Review-")]/@href').get()
        full_url = domain + url_relative if url_relative else None
        print(f"URL extraído: {full_url}")
        

        # 4. Rating[@data-automation='tab']
        rating = card.xpath('.//div[@data-automation="bubbleRatingValue"]/span/text()').get()
        if rating:
            rating = rating.strip() if rating else "0"
            print(f"Rating extraído: {rating}")
        else:
            rating = "SIN INFO"
            print("⚠️ No se encontró el rating de la atracción.")

        # 5. Cantidad de reseñas
        review_count_text = ''.join(card.xpath('.//div[@data-automation="bubbleReviewCount"]//text()').getall())
        if review_count_text:
            # review_count_text ahora es '("15,007")'
            clean_review_count = re.sub(r'\D', '', review_count_text)
            review_count = int(clean_review_count) if clean_review_count else 0
            print(f"Cantidad de reseñas: {review_count}")
        else:
            review_count = 0
            print("⚠️ No se encontró la cantidad de reseñas.")

        # 6. Tipo de lugar
        place_type = card.xpath('.//div[contains(@class, "alPVI") and contains(@class, "eNNhq")]/div[contains(@class, "biGQs")]/text()').get()
        if place_type:
            place_type = place_type.strip()
            print(f"Tipo de lugar: {place_type}")
        else:
            place_type = "SIN INFO"
            print("⚠️ No se encontró el tipo de lugar.")

        return {
            "posicion": position,
            "nombre": name.strip(),
            "rating": rating,
            "cantidad_reseñas": review_count,
            "tipo_lugar": place_type.strip(),
            "url": full_url,
            "region": region_name
        }
    except Exception as e:
        print(f"Error al parsear la tarjeta de la atracción: {e}")
        return None

def save_to_csv(attractions: list, filename: str):
    """
    Guarda resultados en un CSV, evitando duplicados.
    """
    # Cargar ya existentes para no duplicar
    existentes = set()
    if os.path.isfile(filename):
        with open(filename, "r", encoding="utf-8") as f:
            reader = csv.DictReader(f)
            for row in reader:
                existentes.add(row["url"])

    # Guardar
    with open(filename, "a", newline="", encoding="utf-8") as f:
        fieldnames = ["region", "posicion", "nombre", "rating", "cantidad_reseñas", "tipo_lugar", "url"]
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        if not existentes:  # si el archivo estaba vacío, escribe cabecera
            writer.writeheader()
        for a in attractions:
            if a["url"] not in existentes:
                writer.writerow(a)
                #print(f"💾 Guardado: {a['nombre']} ({a['url']})")
                log_to_gui(f"💾 Guardado: {a['nombre']}", "SUCCESS")
            else:
                print(f"⏭️ Saltado (ya estaba): {a['nombre']}")

def check_for_block(selector: Selector, region_name: str):
    """Verifica si la página ha sido bloqueada o redirigida."""
    h1_title = selector.xpath('//h1[contains(@class, "biGQs")]//text()').get()
    if h1_title:
        h1_title = h1_title.strip()
        h1_normalized = normalize_text_for_comparison(h1_title)
        region_normalized = normalize_text_for_comparison(region_name)
        if region_normalized not in h1_normalized:
            print(f"❌ ALERTA: El título H1 '{h1_title}' no coincide con la región '{region_name}'. Posible bloqueo o redirección.")
            log_to_gui(f"❌ ALERTA: Posible bloqueo o redirección.", "ERROR")
            return True
        return False
    else:
        print("❌ ALERTA: No se encontró el título H1 en la página. Posible bloqueo.")
        return True
    
def handle_block(driver: uc.Chrome, region_name: str, limite: int):
    """Maneja el bloqueo cerrando y reiniciando el driver."""
    print("🔄 Reiniciando el navegador para intentar evitar el bloqueo...")
    log_to_gui("🔄 Reiniciando el navegador para intentar evitar el bloqueo...", "INFO")

    try:
        save_cookies(driver)
        log_to_gui("💾 Cookies guardadas antes de reiniciar.", "SUCCESS")
    except Exception as e:
        print(f"❌ Error al guardar cookies antes de reiniciar: {e}")

    try:
        driver.quit()
    except Exception as e:
        print(f"❌ Error al cerrar el navegador: {e}")
    
    # 4. Pausa LARGA (2-3 minutos)
    wait_time = random.uniform(120, 180)  # segundos
    print(f"⏳ Esperando {wait_time/60:.1f} minutos para evadir bloqueo...")
    log_to_gui(f"⏳ Esperando {wait_time/60:.1f} minutos para evadir bloqueo...", "INFO")

    # Actualizar el cuadro de región con mensaje de espera
    update_region_progress(
        region_name=region_name,
        current_count=0,
        total_count=limite,
        status="waiting"  # ← Nuevo estado
    )
    
    from src.gui_scraper import update_progress
    update_progress(
        current=0,
        total=1,
        phase=f"Esperando para evadir bloqueo ({wait_time/60:.1f} min)"
    )
    time.sleep(wait_time)

    # Reiniciar el driver
    options = uc.ChromeOptions()

    # ✅ Rotación de User-Agent aleatorio
    user_agents = [
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36",
        "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36"
    ]
    options.add_argument(f'--user-agent={random.choice(user_agents)}')
    options.add_argument('--disable-blink-features=AutomationControlled')
    
    # options.add_argument('--headless')  # Opcional: modo headless
    try:
        new_driver = uc.Chrome(options=options, version_main=None)  # ✅ Auto-detectar versión

        new_driver.get("https://www.tripadvisor.com")
        time.sleep(random.uniform(3, 6))
        if load_cookies(new_driver):
            new_driver.refresh()
            time.sleep(random.uniform(3, 6))
        print("✅ Nuevo navegador iniciado correctamente")
        log_to_gui("✅ Nuevo navegador iniciado correctamente", "SUCCESS")
        return new_driver
    except Exception as e:
        print(f"❌ Error al reiniciar navegador: {e}")
        log_to_gui(f"❌ Error al reiniciar navegador: {e}", "ERROR")
        raise

def scrape_and_save(driver: uc.Chrome, region_data: dict, output_file: str, domain: str, limite: int = 60):
    """Scrapea las atracciones de una URL y las guarda en un CSV."""
    
    region_name = region_data["nombre"]
    base_url = region_data["url"]
    all_attractions = []

    for offset in range(0, limite, 30):
        paged_url = re.sub(r'oa\d+', f'oa{offset}', base_url)
        print(f"\n🌐 Scrapeando {region_name} - Página con offset={offset} -> {paged_url}")

        # Pausa anti-bot entre peticiones de página

        time.sleep(random.uniform(5.0, 8.0)) 
        html = get_html(driver, paged_url)

        selector = Selector(html)

        if check_for_block(selector, region_name) or not html:
            print(f"❌ Deteniendo el scrapeo para {region_name} debido a bloqueo o error de carga.")
            log_to_gui(f"❌ Deteniendo el scrapeo para {region_name} debido a bloqueo o error de carga.", "ERROR")
            driver = handle_block(driver, region_name, limite)
            print("🔄 Reintentando la página después de manejar el bloqueo...")
            update_region_progress(region_name, len(all_attractions), limite, "retrying")
            html = get_html(driver, paged_url)
            selector = Selector(html)
            # Si sigue fallando, saltar esta región
            if check_for_block(selector, region_name) or not html:
                print(f"❌ Bloqueo persistente. Saltando región {region_name}.")
                log_to_gui(f"❌ Bloqueo persistente. Saltando región {region_name}.", "ERROR")
                break

        attraction_cards = selector.xpath('//article[contains(@class, "GTuVU")]')
        print(f"🔎 Encontradas {len(attraction_cards)} tarjetas en esta página")

        # 💡 LÓGICA DE DETENCIÓN: Si no hay tarjetas, es la última página.
        if not attraction_cards:
            print(f"✅ No se encontraron más tarjetas en {region_name} (offset {offset}). Fin de la región.")
            break
        
        print(f"🔎 Encontradas {len(attraction_cards)} tarjetas en {region_name} (Pág {offset/30 + 1})")

        attractions = [_parse_attraction_card(card, domain, region_name) for card in attraction_cards]
        attractions = [a for a in attractions if a]
        all_attractions.extend(attractions)

        # Actualizar progreso con contador en tiempo real
        update_region_progress(region_name, len(all_attractions), limite, "searching")
        # LOG PARA DEBUG
        print(f"📊 Total acumulado: {len(all_attractions)}/{limite}")

        if len(all_attractions) >= limite:
            print(f"🛑 Alcanzado el límite de {limite} atracciones para {region_name}.")
            break

    # Eliminar duplicados dentro de la misma región
    unique_attractions = {}
    for attraction in all_attractions:
        unique_attractions[attraction["url"]] = attraction

    final_attractions = list(unique_attractions.values())

    print(f"\nSe encontraron {len(final_attractions)} atracciones en total para {region_name}:")
    save_to_csv(final_attractions, output_file)

    # ✅ Marcar como completada con el total final
    update_region_progress(region_name, len(final_attractions), limite, "completed")

    for attraction in final_attractions:
        print(f" - {attraction['posicion']}. {attraction['nombre']} ({attraction['tipo_lugar']})")
        print(f"   URL: {attraction['url']}")
        print(f"   Rating: {attraction['rating']} de 5 | Reseñas: {attraction['cantidad_reseñas']}")
        print("-" * 20)
    return driver

def load_regions(filename: str) -> list:
    """Carga la lista de regiones desde un archivo JSON."""
    try:
        with open(filename, 'r', encoding='utf-8') as f:
            return json.load(f)
    except FileNotFoundError:
        print(f"🚨 ERROR: No se encontró el archivo de regiones: {filename}")
        return []
    except json.JSONDecodeError:
        print(f"🚨 ERROR: El archivo {filename} no es un JSON válido.")
        return []

def main(limit: int = 60):
    """Función principal para ejecutar el scraping de las atracciones."""
    # URL base para construir URLs completas
    domain_base = "https://www.tripadvisor.com"
    
    # Archivo de salida csv
    output_file_base = ATTRACTIONS_FILE

    # Verificar existencia del archivo y acción del usuario
    action = choose_output_file_action(output_file_base)
    if action is None:
        print("Operación cancelada por el usuario. Saliendo.")
        return
    if action == 'w' and os.path.exists(output_file_base):
        try:
            os.remove(output_file_base)
            print(f"Archivo '{output_file_base}' eliminado (sobrescribir).")
        except Exception as e:
            print(f"No se pudo eliminar '{output_file_base}': {e}")
            return

    # Archivo de regiones
    regions_file = REGIONS_FILE

    # Cargar regiones
    regions = load_regions(regions_file)
    if not regions:
        print("🚨 No hay regiones para procesar. Saliendo.")
        return
    
    # ✅ NUEVO: Logging del límite
    print(f"📊 Límite de atracciones por región: {limit}")
    log_to_gui(f"📊 Límite configurado: {limit} atracciones por región", "INFO")

    cookies_valid = limpiar_cookies(COOKIES_FILE, max_age_days=7)

    # 1. 💡 INICIALIZACIÓN ÚNICA DEL DRIVER
    options = uc.ChromeOptions()
    # Opcional: Descomentar para evitar que se abran las ventanas de Chrome.
    # options.add_argument('--headless')
    # options.add_argument('--no-sandbox')
    driver = None

    # 2. Iterar sobre cada región
    try:
        driver = uc.Chrome(options=options)
        print(f"✅ WebDriver iniciado. Procesando {len(regions)} regiones.")

        # ✅ NUEVO: Navegar a página principal y cargar cookies
        driver.get("https://www.tripadvisor.com")
        time.sleep(random.uniform(4, 6))

        if cookies_valid:
            if load_cookies(driver):
                driver.refresh()
                time.sleep(random.uniform(3, 6))
            print("✅ Sesión iniciada con cookies existentes")
        else:
            print("🆕 Iniciando con sesión limpia (sin cookies)")

        for i, region in enumerate(regions):
            if should_stop_scraping():  # ← AGREGAR ESTO
                log_to_gui("⏹️ Scraping detenido por el usuario", "WARNING")
                break

            print("="*60)
            print(f"🚀 INICIANDO SCRAPING ({i+1}/{len(regions)}): {region['nombre']}")
            log_to_gui(f"🚀 INICIANDO SCRAPING ({i+1}/{len(regions)}): {region['nombre']}", "PROGRESS")
            from src.gui_scraper import update_progress
            update_progress(i+1, len(regions), f"Región: {region['nombre']}")

            # Inicializar progreso de la región
            update_region_progress(region['nombre'], 0, limit, "searching")

            # 3. Llamar a la función de scrapeo con los datos de la región
            driver = scrape_and_save(driver, region, output_file_base, domain_base, limite=limit)

            try:
                save_cookies(driver)
            except Exception as e:
                print(f"⚠️ No se pudieron guardar cookies: {e}")
            
            # 4. Pausa aleatoria APROPIADA (larga) entre regiones para simular actividad humana
            if i < len(regions) - 1:
                pause_time = random.uniform(30.0, 90.0) # Pausa de 30 segundos a 1.5 minutos
                print(f"😴 Pausa anti-bot larga ({pause_time:.1f}s) antes de la siguiente región...")
                time.sleep(pause_time)
    except Exception as e:
        print(f"🚨 ERROR FATAL: {e}")
    finally:
        # 4. 💡 CIERRE
        if driver:
            driver.quit()
            print("✅ WebDriver cerrado.")

if __name__ == "__main__":
    main()