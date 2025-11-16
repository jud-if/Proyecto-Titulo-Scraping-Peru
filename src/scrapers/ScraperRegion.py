import os
import sys
from parsel import Selector
import re
import json
import csv
import random
import time
import undetected_chromedriver as uc

from src.gui_scraper import update_progress

# ✅ AGREGAR RAÍZ AL PATH (sube 2 niveles desde src/scrapers/)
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

def scrape_and_save(driver: uc.Chrome, region_data: dict, output_file: str, domain: str):
    """Scrapea las atracciones de una URL y las guarda en un CSV."""
    
    region_name = region_data["nombre"]
    base_url = region_data["url"]
    all_attractions = []
    limite = 60  # Límite de atracciones por región

    for offset in range(0, limite, 30):
        paged_url = re.sub(r'oa\d+', f'oa{offset}', base_url)
        print(f"\n🌐 Scrapeando {region_name} - Página con offset={offset} -> {paged_url}")

        # Pausa anti-bot entre peticiones de página

        time.sleep(random.uniform(5.0, 8.0)) 
        html = get_html(driver, paged_url)
        if not html:
            # Si Selenium falla por Captcha, detenemos la región actual
            print(f"🚨 Deteniendo el scraping en {region_name} debido a un error.")
            break 

        selector = Selector(html)
        attraction_cards = selector.xpath('//article[contains(@class, "GTuVU")]')
        print(f"🔎 Encontradas {len(attraction_cards)} tarjetas en esta página")

        # 💡 LÓGICA DE DETENCIÓN: Si no hay tarjetas, es la última página.
        if not attraction_cards and offset > 0:
            print(f"✅ No se encontraron más tarjetas en {region_name} (offset {offset}). Fin de la región.")
            break
        
        print(f"🔎 Encontradas {len(attraction_cards)} tarjetas en {region_name} (Pág {offset/30 + 1})")

        attractions = [_parse_attraction_card(card, domain, region_name) for card in attraction_cards]
        attractions = [a for a in attractions if a]
        all_attractions.extend(attractions)

        # 💡 LÍMITE DE 60: Aunque el bucle solo va hasta 60, esta es una doble seguridad.
        if len(all_attractions) >= 60:
            print(f"🛑 Alcanzado el límite de 60 atracciones para {region_name}.")
            break

    # Eliminar duplicados dentro de la misma región
    unique_attractions = {}
    for attraction in all_attractions:
        unique_attractions[attraction["url"]] = attraction

    final_attractions = list(unique_attractions.values())

    print(f"\nSe encontraron {len(final_attractions)} atracciones en total para {region_name}:")
    save_to_csv(final_attractions, output_file)

    for attraction in final_attractions:
        print(f" - {attraction['posicion']}. {attraction['nombre']} ({attraction['tipo_lugar']})")
        print(f"   URL: {attraction['url']}")
        print(f"   Rating: {attraction['rating']} de 5 | Reseñas: {attraction['cantidad_reseñas']}")
        print("-" * 20)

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

def main():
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

        for i, region in enumerate(regions):
            if should_stop_scraping():  # ← AGREGAR ESTO
                log_to_gui("⏹️ Scraping detenido por el usuario", "WARNING")
                break

            print("="*60)
            #print(f"🚀 INICIANDO SCRAPING ({i+1}/{len(regions)}): {region['nombre']}")
            log_to_gui(f"🚀 INICIANDO SCRAPING ({i+1}/{len(regions)}): {region['nombre']}", "PROGRESS")
            from src.gui_scraper import update_progress
            update_progress(i+1, len(regions), f"Región: {region['nombre']}")
            # 3. Llamar a la función de scrapeo con los datos de la región
            scrape_and_save(driver, region, output_file_base, domain_base)
            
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