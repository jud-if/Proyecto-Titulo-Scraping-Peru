import os
import random
import sys
from parsel import Selector
import re
import pandas as pd
import csv
from datetime import datetime
import time
from selenium import webdriver
from selenium.webdriver.chrome.service import Service
from webdriver_manager.chrome import ChromeDriverManager
from selenium.webdriver.support.ui import WebDriverWait
import undetected_chromedriver as uc
from selenium.webdriver.support import expected_conditions as EC
from selenium.webdriver.common.by import By
from selenium.webdriver.common.action_chains import ActionChains
from selenium.webdriver.common.keys import Keys
from selenium.common.exceptions import TimeoutException, NoSuchElementException
import json
import shutil, tempfile
import hashlib
from transformers import pipeline
import unicodedata

# ✅ AGREGAR RAÍZ AL PATH (sube 2 niveles desde src/scrapers/)
PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

# IMPORTAR RUTAS CENTRALIZADAS
from src.config.paths import (
    ATTRACTIONS_FILE,
    REVIEWS_FILE,
    COOKIES_FILE
)

# Importar funciones de la GUI (si existe)
# === LOGGING PARA GUI ===
try:
    import src.gui_scraper as gui_scraper
    log_to_gui = gui_scraper.log_to_gui
    should_stop_scraping = gui_scraper.should_stop_scraping
    update_progress = gui_scraper.update_progress
    update_language_status = gui_scraper.update_language_status
    GUI_AVAILABLE = True
    print("✅ GUI detectada - logs habilitados")
except (ImportError, AttributeError) as e:
    GUI_AVAILABLE = False
    print(f"⚠️ GUI no disponible: {e}")
    def log_to_gui(msg, level="INFO"):
        print(msg)
    def should_stop_scraping():
        return False
    def update_progress(current, total, phase):  # ← AGREGAR
        print(f"[{current}/{total}] {phase}")
    def update_language_status(lang, status, count=0):  # ← AGREGAR
        print(f"{lang}: {status} ({count})")

# === INICIALIZAR MODELO DE SENTIMIENTO ===
print("Cargando modelo de sentimientos (BERT)...")
try:
    clasificador_sentimientos = pipeline("sentiment-analysis", model="nlptown/bert-base-multilingual-uncased-sentiment")
    print("✅ Modelo de sentimientos cargado.")
    log_to_gui("✅ Modelo de sentimientos cargado.", "SUCCESS")
except Exception as e:
    print(f"⚠️ No se pudo cargar el modelo de sentimientos: {e}")
    clasificador_sentimientos = None

def analizar_sentimientos(titulo, texto):
    """
    Analiza el sentimiento combinando título y texto.
    Usa las nuevas etiquetas: Muy negativo, Negativo, Neutral, Positivo, Muy positivo.
    """
    global clasificador_sentimientos
    
    # Combinar título y texto
    str_titulo = str(titulo) if titulo else ""
    str_texto = str(texto) if texto else ""
    opinion_completa = str_titulo + ". " + str_texto
    
    # Si falló la carga o el texto está vacío, devolver Neutral
    if not clasificador_sentimientos or opinion_completa.strip() == "" or opinion_completa.strip() == ".":
        return "Neutral", 0.0
    
    try:
        # Truncar el texto combinado
        palabras = opinion_completa.split()
        if len(palabras) > 300: # Límite conservador
            opinion_completa = " ".join(palabras[:300])
            
        resultado = clasificador_sentimientos(opinion_completa)[0]
        
        # --- CLASIFICACIÓN CORREGIDA ---
        if resultado["label"] == "1 star":
            return "Muy negativo", resultado['score']
        elif resultado["label"] == "2 stars":
            return "Negativo", resultado['score']
        elif resultado["label"] == "3 stars":
            return "Neutral", resultado['score']
        elif resultado["label"] == "4 stars":
            return "Positivo", resultado['score']  # ✅ CORREGIDO: 4 estrellas = Positivo
        elif resultado["label"] == "5 stars":
            return "Muy positivo", resultado['score']
        else:
            return "Neutral", resultado['score'] # Fallback
            
    except Exception as e:
        print(f"Error al analizar sentimientos: {e}")
        return "Error", 0.0


def save_cookies(driver, path=None):
    """Guarda las cookies actuales del navegador en un archivo JSON."""
    cookies = driver.get_cookies()
    if path is None:
        path = COOKIES_FILE
    try:
        with open(path, "w", encoding="utf-8") as f:
            json.dump(cookies, f, indent=2)
        print(f"💾 Cookies guardadas en {path}")
        log_to_gui(f"💾 Cookies guardadas en {path}", "SUCCESS")
    except Exception as e:
        print(f"❌ Error al guardar cookies: {e}")
        log_to_gui(f"❌ Error al guardar cookies: {e}", "ERROR")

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
            if "expiry" in cookie:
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
        log_to_gui(f"🍪 Cookies cargadas desde {path}", "SUCCESS")
        return True
    except Exception as e:
        print(f"❌ Error al cargar cookies: {e}")
        return False

# === Normalizar fecha ===
def normalize_date(date_str: str) -> str:
    """
    Normaliza fechas en inglés y español al formato YYYY-MM-DD.
    Ejemplos soportados:
    - Inglés: "Written October 25, 2025", "Oct 2025"
    - Español: "Escrita el 14 de octubre de 2025", "octubre de 2025"
    """
    if not date_str or "Sin fecha" in date_str:
        return date_str

    # Limpieza inicial
    clean = date_str.lower().strip()
    clean = clean.replace("written ", "")
    clean = clean.replace("escrita el ", "")
    clean = clean.replace(" de ", " ")

    # Diccionario de meses español -> inglés
    months_es_to_en = {
        'enero': 'january', 'ene': 'jan',
        'febrero': 'february', 'feb': 'feb',
        'marzo': 'march', 'mar': 'mar',
        'abril': 'april', 'abr': 'apr',
        'mayo': 'may', 'may': 'may',
        'junio': 'june', 'jun': 'jun',
        'julio': 'july', 'jul': 'jul',
        'agosto': 'august', 'ago': 'aug',
        'septiembre': 'september', 'sep': 'sep',
        'octubre': 'october', 'oct': 'oct',
        'noviembre': 'november', 'nov': 'nov',
        'diciembre': 'december', 'dic': 'dec'
    }

    # Convertir meses en español a inglés
    for es, en in months_es_to_en.items():
        if es in clean:
            clean = clean.replace(es, en)
            break

    # Formatos posibles
    formats = [
        "%d %B %Y",     # 14 october 2025
        "%d %b %Y",     # 14 oct 2025
        "%B %d, %Y",    # october 14, 2025
        "%b %d, %Y",    # oct 14, 2025
        "%B %Y",        # october 2025
        "%b %Y",        # oct 2025
    ]

    for fmt in formats:
        try:
            parsed = datetime.strptime(clean, fmt)
            return parsed.strftime("%Y-%m-%d")
        except ValueError:
            continue

    return clean

def parse_contributions(contrib_str: str) -> int:
    """
    Extrae el primer número de un string, sin importar el idioma.
    Ejemplos:
    - "169 contribuciones" → 169
    - "5 contributions" → 5
    - "1,678 contributions" → 1678
    Si no hay número, retorna 0.
    """
    if not contrib_str:
        return 0
        
    # Extrae el primer número que encuentre, incluso si tiene comas
    match = re.search(r'(\d+(?:,\d+)*)', contrib_str)
    if match:
        # Elimina comas y convierte a entero
        return int(match.group(1).replace(',', ''))
    return 0

def load_existing_ids(filename)-> set:
    """
    Carga todos los IDs de reseñas existentes en el CSV.
    Devuelve un set() para búsqueda rápida.
    """
    ids = set()
    if os.path.isfile(filename):
        try:
            with open(filename, "r", encoding="utf-8") as f:
                reader = csv.DictReader(f)
                for row in reader:
                    ids.add(str(row["id"]))
            print(f"📂 Se cargaron {len(ids)} IDs existentes desde {filename}")
        except Exception as e:
            print(f"⚠️ No se pudieron cargar IDs existentes: {e}")
    return ids

def already_scraped(review_id, existing_ids):
    """
    Verifica si una reseña (por ID) ya fue scrapeada antes.
    """
    return str(review_id) in existing_ids

def save_to_csv(reviews: list, filename: str, existing_ids: set):
    """
    Guarda todas las reseñas en un archivo CSV.
    Si el archivo ya existe, agrega sin duplicar.
    """
    new_count = 0
    mode = "a" if os.path.exists(filename) else "w"

    with open(filename, mode, newline="", encoding="utf-8") as f:
        fieldnames = [
            "id",
            "region",
            "nombre_atraccion",
            "titulo",
            "texto",
            "idioma",
            "fecha_escritura",
            "fecha_visita",
            "tipo_viaje",
            "calificacion",
            "contribuciones",
            "localizacion",
            "sentimiento",
            "sentimiento_score"
        ]
        writer = csv.DictWriter(f, fieldnames=fieldnames)

        # Escribir encabezado si es un archivo nuevo
        if mode == "w":
            writer.writeheader()
            print(f"📝 Creando nuevo archivo: {filename}")
            log_to_gui(f"📝 Creando nuevo archivo: {filename}", "INFO")

        for review in reviews:
            rid = str(review["id"])
            if rid not in existing_ids:
                writer.writerow(review)
                existing_ids.add(rid)  # actualizar lista
                new_count += 1
                #print(f"💾 Guardada reseña nueva: {review['titulo']}")
                log_to_gui(f"💾 Guardada reseña nueva: {review['titulo']}", "SUCCESS")

    print(f"💾✅ {new_count} nuevas reseñas añadidas en {filename}")
    log_to_gui(f"💾✅ {new_count} nuevas reseñas añadidas en {filename}", "SUCCESS")

def load_attractions(filename: str) -> list:
    """
    Carga los datos de las atracciones desde el archivo CSV y filtra las que tienen reseñas.
    Returns:
        list: Lista de atracciones que tienen reseñas (cantidad_reseñas > 0)
    """
    attractions = []
    try:
        if not os.path.isfile(filename):
            print(f"🚨 ERROR: No se encontró el archivo de entrada: {filename}")
            return []

        with open(filename, "r", encoding="utf-8") as f:
            reader = csv.DictReader(f)
            attractions = list(reader)
        
        print(f"📝 Se cargaron {len(attractions)} atracciones del CSV.")
        
        # Filtrar atracciones con reseñas
        filtered_attractions = exist_reviews(attractions)
        print(f"✅ Se procesarán {len(filtered_attractions)} atracciones con reseñas.")
        
        return filtered_attractions

    except Exception as e:
        print(f"❌ Error al leer el CSV: {e}")
        return []

def is_driver_alive(driver):
    """Verifica si el navegador de Selenium sigue activo."""
    try:
        driver.title  # acceso simple
        return True
    except Exception:
        return False
    
def clear_browser_data(driver: uc.Chrome, keep_cookies: bool = True) -> bool:
    """
    Limpia caché y almacenamiento local del navegador.
    
    Args:
        driver: Instancia del Chrome driver
        keep_cookies: Si es True, mantiene las cookies (recomendado)
    """
    try:
        if not is_driver_alive(driver):
            print("⚠️ No se puede limpiar: navegador cerrado")
            return False
        
        # ✅ Esperar a que cualquier navegación pendiente termine
        try:
            # Asegurarse de que el documento esté completamente cargado
            driver.execute_script("return document.readyState") 
            time.sleep(0.5)  # Pausa corta para estabilizar
        except Exception:
            print("⚠️ No se pudo verificar estado de carga")
            return False

        try:
            # Limpiar almacenamiento local y de sesión
            driver.execute_script("window.localStorage.clear();")
            driver.execute_script("window.sessionStorage.clear();")
            print("   ✓ localStorage y sessionStorage limpiados")
        except Exception as e:
            print(f"⚠️ Error al limpiar almacenamiento: {e}")

        try:
            # Limpiar SOLO caché, NO cookies (a menos que se especifique)
            # Verificar que el driver sigue vivo antes de usar CDP
            if not is_driver_alive(driver):
                print("⚠️ Driver cerrado durante limpieza")
                return False
            
            driver.execute_cdp_cmd('Network.clearBrowserCache', {})
            print("   ✓ Caché del navegador limpiado")

            time.sleep(0.5) # Pausa para que el comando termine

            if not is_driver_alive(driver):
                print("🚨 Driver murió durante limpieza de caché CDP")
                return False
            
            if not keep_cookies:
                driver.execute_cdp_cmd('Network.clearBrowserCookies', {})
                print("   ✓ Cookies eliminadas")
            # ✅ NUEVO: Pequeña pausa tras comandos CDP
            time.sleep(0.3)
        except Exception as e:
            error_msg = str(e).lower()
            # Detectar si el error es por crash del navegador
            if "chrome not reachable" in error_msg or "session deleted" in error_msg:
                print(f"🚨 CRASH durante limpieza de caché: {e}")
                return False
            
            print(f"⚠️ Error al limpiar caché (continuando): {e}")
        
        print("🧹 Limpieza de datos completada")
        return True
        
    except Exception as e:
        print(f"⚠️ Error en clear_browser_data: {e}")
        return False

def create_chrome_options(user_agents):
    options = uc.ChromeOptions()

    # 🌐 1. Crear un perfil temporal único por sesión
    temp_profile = os.path.join(tempfile.gettempdir(), f"uc_profile_{random.randint(1000,9999)}")

    # Estrategia de carga que NO espera imágenes
    options.page_load_strategy = 'eager'
    # 🎯 2. Clonar todas tus configuraciones importantes aquí
    options.add_argument(f'user-agent={random.choice(user_agents)}')
    options.add_argument('--no-sandbox')
    options.add_argument('--disable-dev-shm-usage')
    options.add_argument('--start-maximized')
    options.add_argument('--disable-blink-features=AutomationControlled')
    options.add_argument('--disable-gpu')
    options.add_argument('--enable-javascript')
    options.add_argument("--disable-extensions")
    #options.add_argument("--disable-popup-blocking")
    options.add_argument("--disable-default-apps")
    options.add_argument("--disable-infobars")
    options.add_argument("--disable-notifications")
    options.add_argument(f"--user-data-dir={temp_profile}")
    print(f"🧹 Perfil temporal creado: {temp_profile}")
    # Mas argumentos anti-detección
    options.add_argument('--disable-web-security')
    options.add_argument('--disable-features=IsolateOrigins,site-per-process')
    options.add_argument('--allow-running-insecure-content')

    # 3. Argumentos para deshabilitar caché
    options.add_argument("--disable-application-cache")
    options.add_argument("--disable-cache")
    options.add_argument("--disable-offline-load-stale-cache")
    options.add_argument("--disk-cache-size=0")

    # 🧱 4. Headers falsos típicos de usuario humano
    # 🧱 4. Headers falsos típicos de usuario humano
    prefs = {
        "profile.default_content_setting_values.notifications": 2,
        "credentials_enable_service": False,
        "profile.password_manager_enabled": False,
        "intl.accept_languages": ["en-US", "es-ES", "es"],
        "download.prompt_for_download": False,
        "download.directory_upgrade": True,
        "safebrowsing.enabled": True,
        "profile.default_content_settings.popups": 0,
        "profile.content_settings.exceptions.automatic_downloads.*.setting": 1,
        "profile.managed_default_content_settings.images": 2,
    }

    options.add_experimental_option("prefs", prefs)

    # 🧠 5. Quitar posibles identificadores de Selenium
    options.arguments.extend(["--disable-automation"])

    return options

def limpiar_cookies(cookies_file: str, max_age_days: int = 7) -> bool:
    """
    Gestiona las cookies guardadas de forma inteligente.
    
    Args:
        cookies_file: Ruta al archivo de cookies JSON
        max_age_days: Días máximos antes de considerar cookies "antiguas" (default: 7)
    
    Returns:
        bool: True si las cookies son válidas y se conservaron, False si se eliminaron/no existen
    """
    if cookies_file is None:
        cookies_file = COOKIES_FILE
    try:
        # 1. Verificar si el archivo existe
        if not os.path.exists(cookies_file):
            print("🍪 No hay cookies previas, se crearán nuevas.")
            return False
        
        # 2. Verificar edad del archivo
        age_days = (time.time() - os.path.getmtime(cookies_file)) / 86400
        
        # 3. Verificar si el archivo está corrupto o vacío
        try:
            with open(cookies_file, "r", encoding="utf-8") as f:
                cookies_data = json.load(f)
                
            # Verificar que sea una lista válida y no esté vacía
            if not isinstance(cookies_data, list):
                print("⚠️ Archivo de cookies con formato inválido, eliminando...")
                os.remove(cookies_file)
                return False
            
            if len(cookies_data) == 0:
                print("⚠️ Archivo de cookies vacío, eliminando...")
                os.remove(cookies_file)
                return False
                
        except json.JSONDecodeError:
            print("⚠️ Archivo de cookies corrupto (JSON inválido), eliminando...")
            try:
                os.remove(cookies_file)
            except Exception as remove_err:
                print(f"⚠️ No se pudo eliminar archivo corrupto: {remove_err}")
            return False
        
        # 4. Decisión basada en edad
        if age_days > max_age_days:
            try:
                os.remove(cookies_file)
                print(f"🧹 Cookies antiguas eliminadas (edad: {age_days:.1f} días > {max_age_days} días)")
            except Exception as remove_err:
                print(f"⚠️ No se pudieron eliminar cookies antiguas: {remove_err}")
            return False
        else:
            print(f"🍪 Cookies recientes conservadas (edad: {age_days:.1f} días)")
            return True
            
    except Exception as e:
        print(f"⚠️ Error inesperado al gestionar cookies: {e}")
        # En caso de error crítico, intentar eliminar el archivo por seguridad
        try:
            if os.path.exists(cookies_file):
                os.remove(cookies_file)
                print("🧹 Archivo de cookies eliminado por precaución tras error")
        except Exception:
            pass
        return False

def normalize_text_for_comparison(text: str) -> str:
    """
    Normaliza un texto para comparación:
    - Elimina tildes/acentos
    - Convierte ñ → n
    - Convierte a minúsculas
    - Elimina espacios extras
    
    Ejemplos:
        "Señor de Muruhuay" → "senor de muruhuay"
        "Capilla Del Señor" → "capilla del senor"
    """
    if not text:
        return ""
    
    # 1. Convertir a minúsculas
    text = text.lower()

    # ✅ 2. Reemplazar ñ ANTES de normalizar (porque NFD no la descompone)
    text = text.replace('ñ', 'n')
    
    # 2. Normalizar unicode (NFD = descomponer caracteres acentuados)
    # Ejemplo: "é" → "e" + "´" (acento separado)
    text = unicodedata.normalize('NFD', text)

    # 3. Eliminar marcas diacríticas (tildes, acentos)
    # Mantener solo caracteres ASCII
    text = ''.join(
        char for char in text 
        if unicodedata.category(char) != 'Mn'  # Mn = Marca no espaciadora (tildes)
    )
    
    # 4. Normalizar espacios múltiples a uno solo
    text = ' '.join(text.split())
    
    return text
    
def check_for_block(driver: uc.Chrome, attraction_name: str = None) -> bool:
    """
    Verifica si la página muestra el bloqueo REAL de TripAdvisor.
    Versión corregida con detección precisa.
    """
    try:
        if not is_driver_alive(driver):
            print("⚠️ Driver cerrado, no se puede verificar bloqueo")
            return False
        
        # Obtener HTML y crear selector
        html = driver.page_source
        selector = Selector(html)

        # ✅ VERIFICACIÓN PRINCIPAL: ¿El nombre de la atracción está presente?
        if attraction_name:
            # Buscar el h1 principal con el nombre de la atracción
            h1_title = selector.xpath('//h1[contains(@class, "biGQs")]//text()').get()
            
            if h1_title:
                h1_title = h1_title.strip()
                print(f"   🔍 H1 encontrado: '{h1_title}'")

                h1_normalized = normalize_text_for_comparison(h1_title)
                attraction_normalized = normalize_text_for_comparison(attraction_name)
                
                # ✅ COMPARACIÓN: Si coinciden, NO hay bloqueo
                if attraction_normalized == h1_normalized:
                    #print(f"✅ Nombre de atracción coincide: '{attraction_name}'")
                    return False  # NO hay bloqueo
                else:
                    print(f"⚠️ Nombre NO coincide (esperado: '{attraction_name}', encontrado: '{h1_title}')")
                    # Continuar con otras verificaciones
            else:
                print(f"⚠️ No se encontró el h1 con el nombre de atracción")
                return True  # Posible bloqueo si no se encuentra el h1

        # 1. ✅ VERIFICACIÓN PRIMARIA: Título de la página
        page_title = driver.title.lower()
        
        blocked_titles = [
            "has sido bloqueado",
            "you have been blocked",
            "attention required",
            "verificación",
            "just a moment"
        ]
        
        for blocked_title in blocked_titles:
            if blocked_title in page_title:
                print(f"🚫 Bloqueo CONFIRMADO (título: '{page_title}')")
                log_to_gui(f"🚫 BLOQUEO en'{page_title}. Esperar de 3 a 5 minutos antes de reintentar.')", "ERROR")
                return True
        
        # 2. ✅ VERIFICACIÓN SECUNDARIA: URL contiene dominio de captcha
        current_url = driver.current_url.lower()
        
        if "captcha-delivery.com" in current_url or "geo.captcha-delivery.com" in current_url:
            print(f"🚫 Bloqueo CONFIRMADO (URL de captcha)")
            log_to_gui(f"🚫 BLOQUEO en URL de captcha. Esperar de 3 a 5 minutos antes de reintentar.')", "ERROR")
            return True
        
        # 3. ✅ VERIFICACIÓN TERCIARIA: Buscar el contenedor de captcha (CORREGIDO)
        # Opción A: Buscar por ID solamente
        captcha_by_id = selector.xpath('//div[@id="captcha-container"]')
        
        if captcha_by_id:
            print("🚫 Bloqueo CONFIRMADO (div#captcha-container detectado)")
            log_to_gui("🚫 BLOQUEO detectado: div#captcha-container presente. Esperar de 3 a 5 minutos antes de reintentar.", "ERROR")
            return True
        
        # Opción B: Buscar por el atributo data-dd-captcha-container (sin valor)
        captcha_by_attr = selector.xpath('//div[@data-dd-captcha-container]')
        
        if captcha_by_attr:
            print("🚫 Bloqueo CONFIRMADO (atributo data-dd-captcha-container detectado)")
            log_to_gui("🚫 BLOQUEO detectado: data-dd-captcha-container presente. Esperar de 3 a 5 minutos antes de reintentar.", "ERROR")
            return True
        
        # 4. ✅ VERIFICACIÓN CUATERNARIA: Buscar clases específicas de DataDome
        datadome_elements = selector.xpath(
            '//*[contains(@class, "captcha__human") or '
            'contains(@class, "captcha__robot") or '
            'contains(@class, "captcha__header")]'
        )
        
        if datadome_elements:
            print("🚫 Bloqueo CONFIRMADO (elementos DataDome detectados)")
            log_to_gui("🚫 BLOQUEO detectado: elementos DataDome presentes. Esperar de 3 a 5 minutos antes de reintentar.", "ERROR")
            return True
        
        # 5. ✅ VERIFICACIÓN ADICIONAL: Buscar texto MUY específico del bloqueo
        html_lower = html.lower()
        
        blocked_phrases = [
            "has sido bloqueado",                    # Español
            "you have been blocked",                 # Inglés
            "¿por qué este bloqueo?",               # Español
            "why have i been blocked",               # Inglés
            "algo sobre el comportamiento del navegador", # Español específico
            "something about the behavior"           # Inglés específico
        ]
        
        for phrase in blocked_phrases:
            if phrase in html_lower:
                print(f"🚫 Bloqueo CONFIRMADO (texto: '{phrase}')")
                log_to_gui(f"🚫 BLOQUEO detectado: '{phrase}'. Esperar de 3 a 5 minutos antes de reintentar.", "ERROR")
                return True
        
        # Si llegamos aquí, NO hay bloqueo
        return False

    except Exception as e:
        print(f"⚠️ Error verificando bloqueo: {e}")
        return False
    
def handle_block(driver: uc.Chrome, USER_AGENTS: list) -> uc.Chrome:
    """Maneja el bloqueo mediante diferentes estrategias."""
    try:
        print("🔄 Iniciando protocolo anti-bloqueo...")

        # 1. Limpiar caché antes de cerrar
        clear_browser_data(driver, keep_cookies=False)  # Limpiar

        # 2. Guardar cookies actuales (si aún son útiles)
        save_cookies(driver)

        # 3. CERRAR el driver actual
        try:
            driver.quit()
            print("✅ Driver anterior cerrado")
            log_to_gui("✅ Driver anterior cerrado", "SUCCESS")
        except Exception as e:
            print(f"⚠️ Error al cerrar driver: {e}")

        # 4. Pausa LARGA (2-3 minutos)
        wait_time = random.uniform(120, 180)  # segundos
        print(f"⏳ Esperando {wait_time/60:.1f} minutos para evadir bloqueo...")

        # Notificar a la GUI sobre la pausa
        update_progress(
            current=0,  # No importa el valor
            total=1,    # No importa el valor
            phase=f"⏸️ Esperando {wait_time/60:.1f} minutos para continuar..."
        )
        log_to_gui(f"⏸️ Pausa de mantenimiento: esperando {wait_time/60:.1f} minutos", "WARNING")
        time.sleep(wait_time)

        # 5. Crear NUEVAS opciones con nuevo user agent
        options = create_chrome_options(USER_AGENTS)
        
        # 6. Crear NUEVO servicio
        service = Service(ChromeDriverManager().install())

        # 7. Iniciar NUEVO driver
        print("🌐 Iniciando nuevo navegador...")
        new_driver = uc.Chrome(service=service, options=options)
        new_driver.set_page_load_timeout(180)

        # 8. Navegar a página inicial y cargar cookies
        new_driver.get("https://www.tripadvisor.com")
        time.sleep(random.uniform(3, 6))
        
        # Cargar cookies guardadas
        load_cookies(new_driver)
        new_driver.refresh()
        time.sleep(random.uniform(2, 4))

        print("✅ Nuevo navegador iniciado correctamente")
        log_to_gui("✅ Nuevo navegador iniciado correctamente", "SUCCESS")
        return new_driver

    except Exception as e:
        print(f"❌ Error en handle_block: {str(e)}")
        # En caso de error crítico, intentar crear driver limpio
        try:
            print("🔄 Intentando crear driver de emergencia...")
            emergency_driver = uc.Chrome(options=create_chrome_options(USER_AGENTS))
            emergency_driver.set_page_load_timeout(180)
            return emergency_driver
        except Exception as e2:
            print(f"❌ Error crítico al crear nuevo driver: {e2}")
            log_to_gui(f"❌ Error crítico al crear nuevo driver: {e2}", "ERROR")
            raise
    
def cleanup_temp_profiles():
    """Elimina perfiles temporales antiguos de undetected-chromedriver."""
    try:
        temp_dir = tempfile.gettempdir()
        profiles = [d for d in os.listdir(temp_dir) if d.startswith("uc_profile_")]
        
        for profile in profiles:
            profile_path = os.path.join(temp_dir, profile)
            try:
                shutil.rmtree(profile_path)
                print(f"🧹 Perfil temporal eliminado: {profile}")
            except Exception as e:
                print(f"⚠️ No se pudo eliminar {profile}: {e}")
        
        if profiles:
            print(f"✅ Se limpiaron {len(profiles)} perfiles temporales")
    except Exception as e:
        print(f"⚠️ Error al limpiar perfiles: {e}")

def get_html(driver: uc.Chrome, url: str, USER_AGENTS: list, attraction_name: str = None) -> str:
    """
    Descarga el HTML usando Selenium con undetected-chromedriver para
    evitar el bloqueo de Captcha.
    """
    MAX_RETRIES = 3
    # Crear objeto Actions para movimientos de mouse
    attempt = 0
    
    for attempt in range(MAX_RETRIES):
        try:
            """
            if not is_driver_alive(driver):
                print("⚠️ El navegador ya está cerrado. Reiniciando sesión...")
                driver = uc.Chrome(options=create_chrome_options(USER_AGENTS))
                driver.set_page_load_timeout(180)
            """

            # Verificar driver ANTES de intentar cualquier cosa
            if not is_driver_alive(driver):
                print("🚨 El navegador está cerrado. Intentando recrear...")
                log_to_gui("🚨 Navegador cerrado detectado. Reiniciando...", "ERROR")
                
                # 1. Intentar cerrar limpiamente (por si acaso)
                try:
                    driver.quit()
                except:
                    pass
                
                # 2. Limpiar perfiles temporales
                cleanup_temp_profiles()
                
                # 3. Pausa antes de recrear
                wait_time = random.uniform(5, 10)
                print(f"⏳ Esperando {wait_time:.1f}s antes de recrear driver...")
                time.sleep(wait_time)
                        
                # 4. Recrear driver
                try:
                    options = create_chrome_options(USER_AGENTS)
                    service = Service(ChromeDriverManager().install())
                    driver = uc.Chrome(service=service, options=options)
                    driver.set_page_load_timeout(120)
                    
                    # Navegar a dominio base
                    base_domain = "https://www.tripadvisor.es" if "tripadvisor.es" in url else "https://www.tripadvisor.com"
                    driver.get(base_domain)
                    time.sleep(random.uniform(3, 5))
                    
                    # Cargar cookies
                    if load_cookies(driver):
                        driver.refresh()
                        time.sleep(random.uniform(2, 4))
                    
                    print("✅ Driver recreado exitosamente")
                    log_to_gui("✅ Navegador reiniciado correctamente", "SUCCESS")
                    
                    # IMPORTANTE: Reintentar la navegación a la URL original
                    # (El bucle for ya lo hará en el siguiente intento)
                    
                except Exception as recreate_err:
                    print(f"❌ Error crítico al recrear driver: {recreate_err}")
                    log_to_gui(f"❌ No se pudo recrear el navegador: {recreate_err}", "ERROR")
                    return "", driver
            #print(f"🌐 Navegando a: {url}")
            log_to_gui(f"🌎 Navegando a: {url}", "PROGRESS")
            # Navegar a la URL
            try:
                driver.get(url)
            except Exception as nav_error:
                error_msg = str(nav_error).lower()

                if "read timed out" in error_msg or "httpconnectionpool" in error_msg:
                    print(f"🚨 TIMEOUT DE CONEXIÓN: ChromeDriver no responde")
                    log_to_gui("🚨 ChromeDriver perdió conexión. Reiniciando...", "ERROR")
                    
                    # Intentar cerrar el driver muerto
                    try:
                        driver.quit()
                    except:
                        pass
                    
                    # Limpiar perfiles
                    cleanup_temp_profiles()
                    
                    # Pausa antes de recrear
                    wait_time = random.uniform(10, 15)
                    print(f"⏳ Esperando {wait_time:.1f}s antes de recrear driver...")
                    time.sleep(wait_time)
                    
                    # Recrear driver
                    try:
                        options = create_chrome_options(USER_AGENTS)
                        service = Service(ChromeDriverManager().install())
                        driver = uc.Chrome(service=service, options=options)
                        driver.set_page_load_timeout(120)
                        
                        # Navegar a página principal
                        driver.get("https://www.tripadvisor.com")
                        time.sleep(random.uniform(3, 5))
                        
                        # Cargar cookies
                        if load_cookies(driver):
                            driver.refresh()
                            time.sleep(random.uniform(2, 4))
                        
                        print("✅ Driver recreado después de timeout de conexión")
                        log_to_gui("✅ Driver recreado exitosamente", "SUCCESS")

                        # Reintentar la navegación
                        if attempt < MAX_RETRIES - 1:
                            continue
                        else:
                            return "", driver
                            
                    except Exception as recreate_err:
                        print(f"❌ Error crítico al recrear driver: {recreate_err}")
                        log_to_gui(f"❌ Error crítico: {recreate_err}", "ERROR")
                        return "", driver

                # Detectar crashes específicos
                if "chrome not reachable" in error_msg or "session deleted" in error_msg or "invalid session id" in error_msg:
                    print(f"🚨 CRASH detectado durante navegación: {nav_error}")
                    return "", driver  # Retornar inmediatamente
                
                # Timeout NO es crítico si la página ya tiene contenido
                if "timeout" in error_msg or "timed out" in error_msg:
                    print(f"⏰ TIMEOUT al cargar {url[:80]}... intentando recuperar contenido")
                    log_to_gui(f"⏰ TIMEOUT al cargar {url}... intentando recuperar contenido", "WARNING")
                    try:
                        # Verificar si hay contenido útil a pesar del timeout
                        html_content = driver.page_source

                        if len(html_content) > 5000:  # Si tiene suficiente HTML
                            print("✅ Contenido recuperado a pesar del timeout")
                            log_to_gui("✅ Contenido recuperado a pesar del timeout", "SUCCESS")
                            return html_content, driver
                        else:
                            print("⚠️ Contenido insuficiente tras timeout")
                            log_to_gui("⚠️ Contenido insuficiente tras timeout", "WARNING")
                    except Exception as stop_err:
                        print(f"⚠️ Error al detener carga: {stop_err}")
                        log_to_gui(f"⚠️ Error al detener carga: {stop_err}", "ERROR")
                    
                    # Si no se recuperó contenido, reintentar
                    if attempt < MAX_RETRIES - 1:
                        wait_time = random.uniform(5, 10)
                        print(f"🔄 Reintentando en {wait_time:.1f}s...")
                        time.sleep(wait_time)
                        continue
                    else:
                        return "", driver
                # Otros errores de navegación
                print(f"⚠️ Error durante navegación: {nav_error}")
                if attempt < MAX_RETRIES - 1:
                    time.sleep(5)
                    continue
                else:
                    return "", driver
            # Verificar nuevamente que el driver siga vivo después de navegar
            if not is_driver_alive(driver):
                print("🚨 Driver cerrado inmediatamente después de driver.get()")
                return "", driver

            # Verificar estado de la página ANTES de check_for_block
            print(f"   📄 Título de página: {driver.title[:50]}...")
            print(f"   🌐 URL actual: {driver.current_url[:80]}...")
            
            if check_for_block(driver, attraction_name=attraction_name):
                print("🚫 Bloqueo detectado (Captcha u otro)")
                driver = handle_block(driver, USER_AGENTS=USER_AGENTS)

                # RE-INTENTAR LA NAVEGACIÓN después del bloqueo
                print(f"🔄 Re-intentando navegación a: {url}")
                try:
                    driver.get(url)
                except Exception as retry_nav_error:
                    error_msg = str(retry_nav_error).lower()
                    if "chrome not reachable" in error_msg or "session deleted" in error_msg:
                        print(f"🚨 CRASH durante re-intento: {retry_nav_error}")
                        return "", driver
                
                # Verificar si sigue bloqueado
                if check_for_block(driver, attraction_name=attraction_name):
                    print("🚫 Aún bloqueado después del protocolo. Abortando intento...")
                    if attempt < MAX_RETRIES - 1:
                        time.sleep(random.uniform(30, 60))
                        continue
                    else:
                        return "", driver

            # Espera a que el contenido del body esté completamente renderizado
            try:
                WebDriverWait(driver, 15).until(
                    EC.presence_of_element_located((By.TAG_NAME, "body"))
                )
            except TimeoutException:
                print("⏰ Timeout esperando al body de la página")
                # Intentar obtener HTML de todos modos
                try:
                    html_content = driver.page_source
                    if len(html_content) > 5000:
                        print("✅ Contenido obtenido a pesar del timeout de WebDriverWait")
                        return html_content, driver
                except:
                    pass
                
                if attempt < MAX_RETRIES - 1:
                    continue
                else:
                    return "", driver

            # Crear ActionChains AQUÍ (después de verificar que todo esté OK)
            try:
                # Verificación rápida antes de crear ActionChains
                _ = driver.current_url
                # Scroll aleatorio para simular lectura
                scroll_amount = random.randint(100, 400)
                driver.execute_script(f"window.scrollBy(0, {scroll_amount});")
                time.sleep(random.uniform(0.5, 1.5))
            except Exception as scroll_error:
                error_msg = str(scroll_error).lower()
                if any(keyword in error_msg for keyword in ["connection", "session", "reachable"]):
                    print(f"🚨 Crash durante scroll: {scroll_error}")
                    return "", driver
                print(f"⚠️ Error durante scroll (continuando): {scroll_error}")

            # Obtener código fuente
            try:
                html_content = driver.page_source
            except Exception as source_error:
                error_msg = str(source_error).lower()
                if "chrome not reachable" in error_msg or "session deleted" in error_msg:
                    print(f"🚨 CRASH al obtener page_source: {source_error}")
                    return "", driver
                else:
                    print(f"⚠️ Error al obtener HTML: {source_error}")
                    log_to_gui(f"⚠️ Error al obtener HTML: {source_error}", "ERROR")
                    return "", driver
            
            if html_content:
                print("✅ HTML descargado correctamente")
                return html_content, driver
            else:
                print("⚠️ HTML vacío recibido")
            
        except TimeoutException as e:
            print(f"⏰ Timeout en intento {attempt + 1}/{MAX_RETRIES}")
            # Limpiar caché tras timeout
            try:
                clear_browser_data(driver)
            except:
                pass

            if attempt < MAX_RETRIES - 1:
                wait_time = random.uniform(10, 20)
                print(f"⏳ Esperando {wait_time:.1f}s antes de reintentar...")
                time.sleep(wait_time)
            else:
                print(f"🚫 Fallaron todos los {MAX_RETRIES} reintentos por timeout.")
                return "", driver
                
        except Exception as e:
            error_msg = str(e).lower()

            # ✅ MEJORADO: Lista ampliada de indicadores de crash
            crash_keywords = [
                "chrome not reachable",
                "session deleted",
                "invalid session id",
                "no such window",
                "max retries exceeded",
                "failed to establish a new connection",
                "connection refused",
                "winerror 10061"
            ]

            is_crash = any(keyword in error_msg for keyword in crash_keywords)

            if is_crash:
                print(f"🚨 CRASH CRÍTICO: Conexión perdida con ChromeDriver")
                print(f"   Detalle: {str(e)[:80]}...")
                return "", driver
        
            # Detectar si el navegador se cerró
            if "no such window" in error_msg:
                print("🚨 Navegador cerrado inesperadamente.")
                return "", driver
            
            # Otros errores
            print(f"❌ Error de Selenium (intento {attempt + 1}/{MAX_RETRIES})")
            print(f"   Tipo: {type(e).__name__}")
            print(f"   Detalle: {str(e)[:100]}...")
            
            if attempt < MAX_RETRIES - 1:
                wait_time = random.uniform(10, 20)
                print(f"⏳ Reintento {attempt + 1}/{MAX_RETRIES} en {wait_time:.1f}s...")
                time.sleep(wait_time)
            else:
                return "", driver
    
    # Si salimos del loop sin éxito
    print(f"🚫 No se pudo obtener HTML después de {MAX_RETRIES} intentos")
    log_to_gui(f"🚫 No se pudo obtener HTML después de {MAX_RETRIES} intentos", "ERROR")
    return "", driver

def exist_reviews(attractions: list) -> list:
    """Filtra las atracciones para quedarse solo con las que tienen reseñas.""" 
    filtered = []
    for attr in attractions:
        if int(attr["cantidad_reseñas"]) > 0:
            filtered.append(attr)
    print(f" Atracciones filtradas: solo con reseñas existentes → {len(filtered)}")
    return filtered

def buscar_modal(driver: uc.Chrome) -> bool:
    try:
        # Se busca un div que debe aparecer si o si, si no aparece, probablemente hay un modal
        div_base = driver.find_element(
            By.XPATH, '//div[@data-test-target="fusion-screen-detail"]'
        )
        #print(div_base.text)
        print("Modal no encontrado")
        #time.sleep(200) # Pequeña pausa
        return False
    except NoSuchElementException:
        print("✅ Probable modal")
        return True

def btn_filter_language(driver: uc.Chrome, USER_AGENTS: list, attraction_name: str = None) -> str:
    try:
        """
        # 1. Intenta encontrar el botón de filtro
        filtro_abrir = WebDriverWait(driver, 10).until(
            EC.element_to_be_clickable((By.XPATH, '//button[contains(@class, "Datwj") and contains(@aria-label, "Click to open the filter") or contains(@aria-label, "Hacer clic para abrir el filtro")]'))
        )
        print("   🔍 Botón de filtro encontrado, intentando click...")"""

        # ✅ CORREGIDO: XPath con precedencia correcta
        filtro_abrir = WebDriverWait(driver, 10).until(
            EC.element_to_be_clickable((By.XPATH, 
                '//button[contains(@class, "Datwj") and '
                '(contains(@aria-label, "Click to open the filter") or '
                'contains(@aria-label, "Hacer clic para abrir el filtro"))]'
            ))
        )

        # 2. Clic normal (si falla por intercepción, el 'except' lo maneja)
        try:
            filtro_abrir.click()
            print("   🔍 Click realizado en filtro")
        except Exception as click_error:
            error_msg = str(click_error).lower()
            
            if "intercepted" in error_msg:
                print("   ⚠️ Click interceptado, intentando con JavaScript...")
                try:
                    driver.execute_script("arguments[0].click();", filtro_abrir)
                    print("   ✅ Click con JavaScript exitoso")
                except Exception as js_err:
                    print(f"   ❌ Error con JavaScript: {js_err}")
                    return ""
            else:
                raise
        print("   🔍 Click realizado en filtro")

        # 3. Esperar y procesar el dialog
        dialog = WebDriverWait(driver, 10).until(
            EC.visibility_of_element_located((By.XPATH, '//div[contains(@class, "WMIKb") and @role="dialog"]'))
        )
        print("   🔍 Filtro abierto")

        button_idioma = dialog.find_element(By.XPATH, './/button[@aria-haspopup="listbox"]')
        span_idioma = button_idioma.find_element(By.XPATH, './/div[contains(@class, "SXRwk")]//span[contains(@class, "biGQs")]')
        idioma_texto = span_idioma.text if span_idioma else ""

        print(f"   🔍 Idioma actual en filtro: {idioma_texto}")
        return idioma_texto
    except TimeoutException:
        print("⚠️ Timeout: No se encontró el botón de filtro en 10s")
        return ""
    except NoSuchElementException as e:
        print(f"⚠️ Elemento no encontrado: {e}")
        return ""
    except Exception as e:
        error_msg = str(e).lower()

        if check_for_block(driver, attraction_name=attraction_name):
            handle_block(driver, USER_AGENTS=USER_AGENTS)
            print("🚫 Bloqueo detectado durante la verificación de idioma.")
        
        # ✅ NUEVO: Detectar si es un crash del driver
        if "chrome not reachable" in error_msg or "session deleted" in error_msg:
            print("🚨 CRASH DETECTADO: Chrome se cerró inesperadamente")
            raise  # Propagar el error para que main() lo capture
        
        print(f"⚠️ Error al verificar idioma de reseñas: {str(e)}")
        return ""

def idiom_reviews_exist(selector: Selector, driver: uc.Chrome, idioma: str, USER_AGENTS: list, attraction_name: str = None) -> bool:
    """ 
    Verifica si existen reseñas en el idioma especificado en la atracción. 
    Si se encuentra "All languages", es porque no existen opiniones en ese idioma. 
    """

    all_languages_text = selector.xpath('//button[contains(@class, "Datwj") and contains(@aria-label, "Español (España)") or contains(@aria-label, "English") or contains(@aria-label, "Todos los idiomas") or contains(@aria-label, "All languages")]//span[contains(@class, "biGQs")]/text()')
    all_languages = ["All languages", "Todos los idiomas"]
    
    target_language = "Español" if idioma.lower() == "español" else "English"
    print(f"   🔍 Texto de 'All languages': {all_languages_text.get()}")

    if not all_languages_text:
        # Si no lo encuentra, probablemente hay un modal
        print("entro aqui")
        ActionChains(driver).send_keys(Keys.ESCAPE).perform()
        time.sleep(0.3) # Pequeña pausa
        ActionChains(driver).send_keys(Keys.ENTER).perform()
        print("✅ (Plan C) Se enviaron ESC y ENTER.")
        print("✅ Modal cerrado exitosamente")
        idioma_filtro = btn_filter_language(driver, USER_AGENTS=USER_AGENTS, attraction_name=attraction_name)

        # Si ya está en español o inglés, perfecto
        if target_language in idioma_filtro:
            return True
        
        # Si está en "Todos los Idiomas", no hay reseñas en el idioma objetivo
        if idioma_filtro in all_languages:
            print(f"⚠️ No hay reseñas en {target_language}.")
            return False
        
        if idioma_filtro == "":
            print("⚠️ No se pudo determinar el idioma de las reseñas, continuar igualmente")
            return True

    else:
        if target_language in all_languages_text.get():
            print("Hay reseñas en el idioma objetivo.")
            return True
        if all_languages_text.get() in all_languages:
            print(f"⚠️ No hay reseñas en {target_language}.")
            return False

def count_reviews_by_attraction_and_lang(filename: str, attraction_name: str, idioma: str) -> int:
    """Cuenta el número de reseñas en un idioma para una atracción específica en el CSV."""
    if not os.path.isfile(filename) or os.stat(filename).st_size == 0:
        return 0
    
    try:
        # Usar sólo las columnas necesarias
        df = pd.read_csv(filename, usecols=["nombre_atraccion", "idioma"])
        
        # El filtro usa el nombre exacto de la atracción y el idioma
        count = len(df[
            (df["nombre_atraccion"] == attraction_name) & 
            (df["idioma"] == idioma)
        ])
        
        return count
    except Exception as e:
        print(f"⚠️ Error al contar reseñas para {attraction_name} en {idioma}: {e}")
        return 0

def scrape_reviews_paginated(region, nombre_attr, driver: uc.Chrome, url_attraction: str, 
                             idioma: str, desired_reviews: int = 100, step: int = 10, 
                             existing_ids: set = None, total_pages_scraped: int = 0, 
                             USER_AGENTS: list = None, id_title_map: dict = None, output_file=None) -> list:
    """
    Recorre las páginas de reseñas de TripAdvisor hasta reunir 'desired_reviews'
    reseñas o hasta que no haya más páginas disponibles.

    Parámetros:
      - region (str): Región del lugar.
      - nombre_attr (str): Nombre de la atracción.
      - driver (uc.Chrome): Instancia de undetected_chromedriver en uso (puede ser recreada y devuelta).
      - url_attraction (str): URL base de la atracción (página 1).
      - idioma (str): Idioma a scrapear ("inglés" o "español").
      - desired_reviews (int): Cantidad objetivo de reseñas a recolectar.
      - step (int): Número de reseñas por página (por defecto 10).
      - existing_ids (set): Conjunto mutable de IDs ya existentes en el CSV (se actualiza con nuevas IDs para evitar duplicados).
      - total_pages_scraped (int): Contador acumulado de páginas scrapeadas en todo el proceso (se incrementa y devuelve).
      - USER_AGENTS (list): Lista de user-agent strings para rotación/creación de nuevos drivers.
      - id_title_map (dict): Mapa mutable ID -> título cargado desde el CSV (se actualiza con nuevas reseñas para resolver colisiones).
      - output_file (str): Ruta al archivo CSV de salida (usado por save_to_csv y para registros).

    Comportamiento:
      - Navega paginando la URL construida con offsets y descarga HTML con get_html.
      - Filtra reseñas ya scrapeadas usando existing_ids / id_title_map, y genera IDs únicos en caso de colisiones (añadiendo hash al ID base).
      - Guarda reseñas nuevas en el CSV mediante save_to_csv (que también realiza análisis de sentimiento).
      - Puede limpiar caché, guardar/cargar cookies y recrear el driver si detecta bloqueos o crashes.
      - existing_ids e id_title_map son mutados in-place para mantener consistencia entre llamadas.

    Retorna:
      (all_reviews, total_pages_scraped, driver)
        - all_reviews (list): Lista de reseñas nuevas extraídas en esta llamada.
        - total_pages_scraped (int): Contador actualizado de páginas visitadas (valor incrementado).
        - driver (uc.Chrome): Instancia de WebDriver actual (puede ser la misma o una nueva si fue recreada).
    """
    all_reviews = []
    page = 0
    repeated_pages = 0
    max_retries_per_page = 3
    
    language_key = 'english' if idioma.lower() == 'inglés' else 'spanish'



    while len(all_reviews) < desired_reviews:
        # Verificar detención al inicio de cada página
        if should_stop_scraping():
            log_to_gui("⏹️ Scraping detenido durante paginación", "WARNING")
            return all_reviews, total_pages_scraped, driver
        offset = page * step

        # Armar la URL para la página actual
        if offset == 0:
            url = re.sub(r'Reviews-or\d+-', 'Reviews-', url_attraction)
        else:
            url = re.sub(r'Reviews(-or\d+)?-', f'Reviews-or{offset}-', url_attraction)

        print(f"\n🌍 Scrapeando página {page + 1} → {url}")

        # Limpieza periódica de caché
        if page > 0 and page % 3 == 0:
            try:
                save_cookies(driver)
            except Exception as e:
                pass

            if clear_browser_data(driver):
                print("🧹 Caché limpiado exitosamente")
                # Verificar que el driver sigue vivo después de la limpieza
                if not is_driver_alive(driver):
                    print("🚨 Driver murió durante limpieza de caché. Reiniciando...")
                    
                    # Recrear driver
                    try:
                        driver.quit()
                    except:
                        pass
                    
                    cleanup_temp_profiles()
                    time.sleep(random.uniform(3, 6))
                    
                    options = create_chrome_options(USER_AGENTS)
                    service = Service(ChromeDriverManager().install())
                    driver = uc.Chrome(service=service, options=options)
                    driver.set_page_load_timeout(120)
                    
                    # Navegar a dominio base
                    if "tripadvisor.es" in url:
                        driver.get("https://www.tripadvisor.es")
                    else:
                        driver.get("https://www.tripadvisor.com")
                    
                    time.sleep(random.uniform(3, 5))
                    
                    # Cargar cookies
                    if load_cookies(driver):
                        driver.refresh()
                        time.sleep(random.uniform(2, 4))
                    
                    print("✅ Driver recreado después de limpieza")
            else:
                print("⚠️ No se pudo limpiar caché, continuando...")
            
            time.sleep(random.uniform(1, 3))

        # INTENTAR OBTENER HTML CON REINTENTOS
        retry_count = 0
        html = ""
        
        while retry_count < max_retries_per_page:
            html, driver = get_html(driver, url, USER_AGENTS, attraction_name=nombre_attr)
            
            if html:
                break  # HTML obtenido exitosamente

            # Si falla por driver cerrado, intentar reiniciar
            if not is_driver_alive(driver):
                print("🚨 Driver cerrado durante get_html. Intentando reiniciar...")
                log_to_gui("🚨 Conexión cerrada. Intentando reiniciar...", "ERROR")
                # Intentar cerrar limpiamente
                try:
                    driver.quit()
                    print("✅ Driver anterior cerrado")
                except Exception as quit_err:
                    print(f"⚠️ Error al cerrar driver (ya estaba muerto): {quit_err}")
                    pass
            
                # Limpiar perfiles temporales
                cleanup_temp_profiles()
                
                # Pausa antes de recrear
                wait_time = random.uniform(5, 10)
                print(f"⏳ Esperando {wait_time:.1f}s antes de recrear driver...")
                time.sleep(wait_time)
                
                
                # Cargar cookies
                try:
                    # Recrear driver
                    options = create_chrome_options(USER_AGENTS)
                    service = Service(ChromeDriverManager().install())
                    driver = uc.Chrome(service=service, options=options)
                    driver.set_page_load_timeout(60)

                    # Navegar a dominio correcto según URL
                    base_domain = "https://www.tripadvisor.es" if "tripadvisor.es" in url else "https://www.tripadvisor.com"
                    driver.get(base_domain)
                    time.sleep(random.uniform(3, 5))

                    driver.get(USER_AGENTS[0].split('/')[2])  # Navegar a dominio base
                    if load_cookies(driver):
                        driver.refresh()
                        time.sleep(2)
                    
                    print("✅ Nuevo driver creado")
                    log_to_gui("✅ Nuevo navegador iniciado correctamente", "SUCCESS")
                    continue
                except Exception as recreate_err:
                    print(f"❌ Error crítico al recrear driver: {recreate_err}")
                    # Si falla la recreación, salir completamente
                    return all_reviews, total_pages_scraped, driver
            # ✅ Solo incrementar retry_count si el driver está vivo pero falló por otro motivo
            retry_count += 1
            if retry_count < max_retries_per_page:
                wait_time = random.uniform(10, 20)
                print(f"⏳ Reintento {retry_count}/{max_retries_per_page} en {wait_time:.1f}s...")
                time.sleep(wait_time)
            else:
                print(f"🚫 No se pudo obtener HTML después de {max_retries_per_page} reintentos.")
        
        # Si después de todos los reintentos no hay HTML, detener
        if not html:
            print("⚠️ No se pudo obtener HTML después de múltiples intentos.")
            return all_reviews, total_pages_scraped, driver  # ← Retornar aquí

        total_pages_scraped += 1
        smart_sleep_sync(page+1, total_pages_scraped, base_delay=4.0)

        selector = Selector(html)

        # Verificar si hay reseñas en este idioma
        if page == 0:
            if not idiom_reviews_exist(selector, driver, idioma, USER_AGENTS=USER_AGENTS, attraction_name=nombre_attr):
                print(f"⚠️ No hay reseñas en {idioma}")
                break

        page_reviews, num_cards = get_reviews(selector, region, idioma, nombre_attr, existing_ids=existing_ids, id_title_map=id_title_map)

        if num_cards == 0:
            print("🚫 No se encontraron reseñas en esta página → deteniendo.")
            break

        if num_cards < 10:
            print(f"🚫 Página con menos de 10 reseñas ({num_cards}) → última página detectada.")

        # Filtrar reseñas nuevas
        new_reviews = []
        for r in page_reviews:
            rid = str(r["id"])
            if not existing_ids or not already_scraped(r["id"], existing_ids):
                new_reviews.append(r)
            else:
                # 💡 Cambio de mensaje: Esto solo se imprime si realmente existía una reseña ORIGINAL con ID
                print(f"⏭️ Reseña ORIGINAL con ID {rid} ya existía en el CSV.")

        if new_reviews:
            save_to_csv(new_reviews, output_file, existing_ids)
            # actualizar id_title_map
            for review in new_reviews:
                review_id = str(review["id"])
                id_title_map[review_id] = review["titulo"]  # ← Agregar al mapa ID→Título
                
            all_reviews.extend(new_reviews)

            # ✅ ACTUALIZAR CONTADOR EN TIEMPO REAL
            update_language_status(language_key, 'searching', len(all_reviews))  # ← AGREGAR contador

            print(f"   ➕ {len(new_reviews)} nuevas reseñas (total {len(all_reviews)})")
            log_to_gui(f"   ➕ {len(new_reviews)} nuevas reseñas (total {len(all_reviews)})", "SUCCESS")
            print(f"   📊 IDs en memoria: {len(existing_ids)}, Mapa: {len(id_title_map)}")  # ← Debug
        else:
            print("   ⚠️ No se encontraron nuevas reseñas en esta página")
            repeated_pages += 1

        # 1. Si ya alcanzamos o superamos el objetivo, cortamos el bucle
        if len(all_reviews) >= desired_reviews:
            print(f"✅ Se alcanzó el objetivo de {desired_reviews} reseñas.")
            break

        # 2. Si la página actual no estaba llena (es la última página)
        if num_cards < step:
            print("🏁 Última página alcanzada.")
            break
            
        # 3. Si encontramos 2 páginas seguidas LLENAS pero de duplicados

        if repeated_pages >= 2:
            print("🚫 Pagina sin reseñas nuevas → deteniendo.")
            print(f"   Total recolectadas: {len(all_reviews)}/{desired_reviews}")
            break

        page += 1

        # Pausa aleatoria entre páginas
        wait_btw_pages = random.uniform(2.0, 4.0)
        print(f"⏳ Esperando {wait_btw_pages:.1f} segundos antes de la siguiente página...")
        time.sleep(wait_btw_pages)
    
    print(f"   🏁 Total recolectadas: {len(all_reviews)} reseñas ({idioma}) para {nombre_attr}")
    log_to_gui(f"   🏁 Total recolectadas: {len(all_reviews)} reseñas ({idioma}) para {nombre_attr}", "SUCCESS")

    # Listado breve de reseñas
    for r in all_reviews[:5]:  # Mostrar solo las primeras 5 para no saturar
        print(f"   - {r['titulo']} ({r['calificacion']}⭐)")
    
    print(f"\n📊 Resumen {nombre_attr} ({idioma}):")
    print(f"   Total reseñas: {len(all_reviews)}")


    update_language_status(language_key, 'completed', len(all_reviews))

    return all_reviews, total_pages_scraped, driver

def load_existing_id_title_map(filename: str) -> dict:
    """
    Carga un diccionario que mapea IDs → títulos desde el CSV.
    Esto es MUCHO más rápido que buscar en el CSV cada vez.
    
    Returns:
        dict: {"123456": "Título 1", "123456_abc123": "Título 2", ...}
    """
    id_title_map = {}
    
    if os.path.isfile(filename):
        try:
            with open(filename, "r", encoding="utf-8") as f:
                reader = csv.DictReader(f)
                for row in reader:
                    id_title_map[str(row["id"])] = row["titulo"]
            print(f"📂 Se cargaron {len(id_title_map)} pares (ID, Título) desde {filename}")
        except Exception as e:
            print(f"⚠️ No se pudo cargar mapa ID→Título: {e}")
    
    return id_title_map

def get_title_by_id(filename: str, review_id: str) -> str:
    """
    Busca el título de una reseña existente por su ID en el CSV.
    
    Args:
        filename: Ruta del archivo CSV
        review_id: ID de la reseña a buscar
    
    Returns:
        str: Título de la reseña, o None si no se encuentra
    """
    if not os.path.isfile(filename):
        return None
    
    try:
        with open(filename, "r", encoding="utf-8") as f:
            reader = csv.DictReader(f)
            for row in reader:
                if str(row["id"]) == str(review_id):
                    return row["titulo"]
        return None
    except Exception as e:
        print(f"⚠️ Error al buscar título por ID: {e}")
        return None

def get_reviews(selector: Selector, region: str, idioma: str, nombre_attr: str, existing_ids: set, id_title_map: dict) -> list:
    """Extrae reseñas de la página actual (solo originales)."""
    reviews_data = []

    try:
        
        # Obtener tarjetas de reseñas
        review_cards = selector.xpath('//div[contains(@class, "_c") and @data-automation="reviewCard"]')
        if not review_cards:
            print("⚠️ No se encontraron tarjetas de reseñas.")
            return [], 0
        
        print(f"Se encontraron {len(review_cards)} tarjetas de reseñas.")

        # Procesar cada reseña
        for card in review_cards:

            try:
                # --- FILTRO: excluir reseñas traducidas ---
                # Busca si contiene el texto que indica traducción automática
                traduccion_auto = card.xpath(
                    './/span[contains(text(), "Automatically translated") or contains(text(), "Generado con traducción automática")]'
                )
                # Detectar también spans con atributo lang que contenga "-x-mtfrom-"
                traduccion_auto = traduccion_auto or card.xpath('.//span[contains(@lang, "-x-mtfrom-")]')
                if traduccion_auto:
                    print("⏭️ Reseña omitida (traducción automática).")
                    continue


                # Título
                # 1. Búsqueda del Título y el Enlace
                #title_link = card.xpath('.//h3[contains(@class, "biGQs")]/a[contains(@class, "BMQDV")] | .//div[contains(@class, "biGQs") and contains(@class, "SewaP")]/a[contains(@class, "BMQDV")]')
                title_link = card.xpath('.//a[contains(@class, "BMQDV") and contains(@href, "ShowUserReviews")]')

                # La función .get() de Parsel devolverá el primer resultado encontrado por la expresión OR.
                #print(f"title_link encontrado: {title_link.get()}")
                if not title_link:
                    # Esto solo debería saltarse si la reseña es traducida.
                    print(f"⚠️ No se encontró el enlace del título. Saltando la tarjeta.")
                    continue

                # 2. Extracción de Título y ID.
                title = title_link.xpath('.//span[contains(@class, "yCeTE")]/text()').get(default="Sin título").strip()

                if title == "Sin título":
                    print("⚠️ No se pudo extraer título (estructura diferente).")
                    continue
                else:
                    print(f"   📝 Título original: {title}")

                # 2. Obtener el ID único de la URL
                review_url_path = title_link.xpath('./@href').get()
                review_id_base = None
                
                if review_url_path:
                    # 💡 CAMBIO CRÍTICO: Simplificar la regex para capturar el número después de '-r'
                    # Esto capturará los dígitos sin importar si terminan en '-' o '.'
                    match = re.search(r'-r(\d+)[-.]', review_url_path) 

                    if match:
                        review_id_base = match.group(1) # ¡Este es el ID ÚNICO!
                
                if not review_id_base:
                    # Si sigue sin ID, imprimimos el error y saltamos.
                    # La URL del título SIEMPRE debe estar.
                    print(f"⚠️ No se pudo obtener ID único para la reseña: {title}. URL: {review_url_path}")
                    continue

                # ✅ CORRECCIÓN: Inicializar variables ANTES de buscar
                review_id = review_id_base  # ID por defecto (sin hash)
                needs_hash = False  # ← CRÍTICO: Inicializar en False
                is_duplicate = False  # ← NUEVO: Flag para duplicados reales
                
                # Buscar si existe algún ID con este base
                matching_ids = [eid for eid in existing_ids if eid.startswith(review_id_base)]

                # Buscar si existe ALGÚN ID que empiece con este base
                if matching_ids:
                    for existing_id in matching_ids:
                        existing_title = id_title_map.get(existing_id, "")
                        
                        if existing_title == title:
                            # Duplicado real (mismo ID base + mismo título)
                            print(f"   ⏭️ Duplicado real (ID: {existing_id}). Saltando.")
                            is_duplicate = True
                            break
                    # Si NO es duplicado pero SÍ existe el ID base, necesitamos hash
                    if not is_duplicate:
                        needs_hash = True
                    
                if is_duplicate:
                    continue
                
                if needs_hash:
                    title_hash = hashlib.md5(title.encode('utf-8')).hexdigest()[:6]
                    review_id = f"{review_id_base}_{title_hash}"
                    print(f"   🔀 Colisión ID con hash → {review_id}")

                # Texto
                try:
                    text_card = card.xpath('.//span[contains(@class, "JguWG")]')
                    text = text_card.xpath('.//span[contains(@class, "yCeTE")]/text()').get(default="Sin texto").replace('\n', ' ').strip()
                except Exception:
                    text = "   Sin texto"

                # Fecha de escritura
                try:
                    date_written = card.xpath('.//div[contains(@class, "TreSq")]/div[contains(@class, "biGQs") and contains(@class, "ncFvv")]/text()').get(default="Sin fecha").strip()
                    date_written = normalize_date(date_written)
                except Exception:
                    date_written = "   Sin fecha"

                # Fecha de visita y tipo de viaje
                try:
                    visit_and_type = card.xpath('.//div[contains(@class, "RpeCd")]/text()').get().strip()
                    if "•" in visit_and_type:
                        date_visit_raw, travel_type = [part.strip() for part in visit_and_type.split("•", 1)]
                        date_visit = normalize_date(date_visit_raw)
                    else:
                        date_visit = normalize_date(visit_and_type) if visit_and_type else "   NO INFO"
                        travel_type = "   NO INFO"

                except Exception as e:
                    date_visit = "   NO INFO"
                    travel_type = "   NO INFO"

                # Calificación
                try:
                    rating_text = card.xpath('.//svg[@data-automation="bubbleRatingImage"]/title/text()').get(default=0)
                    # Extraer el primer número encontrado usando regex
                    rating_match = re.search(r'\d+', rating_text)
                    rating = int(rating_match.group()) if rating_match else 0
                except Exception as e:
                    print(f"   ⚠️ No se pudo extraer la calificación ({e}).")
                    rating = 0

                # Contribuciones y localización del usuario 
                try:
                    navcl_div = card.xpath('.//div[@class="biGQs _P navcl"]')
                    location = "   NO INFO"
                    contributions = 0
                    #print("NAVCL_DIV:", navcl_div.get())

                    spans = navcl_div.xpath("./span")
                    #print(f"   NUMERO SPANS: {len(spans)} .")

                    if len(spans) == 2:
                        # Localización → primer span sin clase
                        location_raw = navcl_div.xpath('./span[not(@class)]/text()').get()
                        if location_raw:
                            location = location_raw.strip()
                        else:
                            location = "   NO INFO"

                        # Contribuciones → span con clase IugUm
                        contributions_raw = navcl_div.xpath('./span[contains(@class,"IugUm")]/text()').get()
                        if contributions_raw:
                            contributions = parse_contributions(contributions_raw)
                    elif len(spans) == 1:
                        contributions_raw = navcl_div.xpath('./span[contains(@class,"")]/text()').get()
                        contributions = parse_contributions(contributions_raw)
                except Exception as e:
                    location = "NO INFO"
                    contributions = 0
                    print(f"   ⚠️ No se pudo extraer contribuciones o localización ({e}).")
                #if title != "Sin título":
                sentimiento, score = analizar_sentimientos(title, text)

                reviews_data.append({
                    "id": review_id,
                    "region": region,
                    "nombre_atraccion": nombre_attr,
                    "titulo": title,
                    "texto": text,
                    "idioma": idioma,
                    "fecha_escritura": date_written,
                    "fecha_visita": date_visit,
                    "tipo_viaje": travel_type,
                    "calificacion": rating,
                    "contribuciones": contributions,
                    "localizacion": location,
                    "sentimiento": sentimiento,
                    "sentimiento_score": score
                })
                print(f"   ✔️ Reseña procesada: {title} (ID: {review_id})")
            except Exception as e:
                print(f"⚠️ Error procesando una reseña: {e}")
                continue

    except TimeoutException:   
        print("⏳ Tiempo de espera agotado, no se encontraron reseñas en esta página.") 

    return reviews_data, len(review_cards)

def get_last_scraped_attraction(filename: str) -> str:
    """
    Lee el CSV y retorna el nombre de la última atracción procesada.
    Retorna None si el archivo no existe o está vacío.
    """
    if not os.path.isfile(filename) or os.stat(filename).st_size == 0:
        return None
    
    last_attraction_name = None
    try:
        # Abrir el archivo y buscar la última línea
        with open(filename, 'r', encoding='utf-8') as f:
            # Leer todas las líneas. Esto es rápido ya que el archivo no es excesivamente grande.
            # Alternativamente, si el archivo fuera GIGANTE, usarías un paquete como 'tail' o 'linecache'.
            lines = f.readlines()
            if len(lines) > 1:
                # La última línea es lines[-1]. Usamos csv.DictReader para parsearla
                # Necesitamos un lector temporal para obtener la columna "nombre_atraccion"
                
                # Crear un archivo temporal que contenga solo el encabezado y la última línea
                temp_content = lines[0] + lines[-1]
                
                # Usar StringIO para leer el contenido como si fuera un archivo real
                from io import StringIO
                reader = csv.DictReader(StringIO(temp_content))
                
                # El lector ahora solo tiene una fila (la última)
                for row in reader:
                    last_attraction_name = row["nombre_atraccion"]
                    
        return last_attraction_name
    except Exception as e:
        print(f"⚠️ Error al obtener la última atracción procesada: {e}")
        return None

def smart_sleep_sync(current_page: int, total_pages_scraped: int, base_delay: float = 4.0):
    """
    PAUSA INTELIGENTE para Selenium.
    Incrementa delays progresivamente y añade pausas largas en intervalos.
    
    current_page: Número de página dentro de la atracción (1, 2, 3...)
    total_pages_scraped: Número total de páginas scrapeadas en TODO el proceso (global)
    base_delay: Retraso mínimo inicial.
    """
    
    # Usaremos el contador global 'total_pages_scraped' para incrementar la agresividad del delay.
    delay = base_delay
    
    # Nivel de agresividad basado en el total de páginas visitadas (simulando fatiga del bot)
    aggressiveness_level = total_pages_scraped // 50
    
    # 1. Pausas Largas (Humanización de intervalos)
    if current_page % 10 == 0:
        # Pausa larga cada 10 páginas para simular que el usuario se distrajo o leyó mucho.
        delay = random.uniform(10, 20)
        print(f"😴 Pausa Larga (Página {current_page} Múltiplo de 10): {delay:.1f}s")
    
    # 2. Pausa con Incremento Gradual
    else:
        # Pausa normal + incremento gradual basado en el total ya scrapeado
        extra_delay = aggressiveness_level * 0.5 # Aumenta 0.5s cada 50 páginas totales
        delay += extra_delay + random.uniform(1.0, 3.0) # Suma random de lectura
    
    # 3. Nunca menos del mínimo base
    actual_delay = max(delay, base_delay)
    
    print(f"⏳ Pausa Inteligente: {actual_delay:.1f} segundos...")
    time.sleep(actual_delay)

def main(review_limit: int = 100):

    """Función principal para ejecutar el scraping de las atracciones."""
    # Inicializar semilla de random una sola vez al inicio
    random.seed(int(time.time() * 1000) ^ os.getpid())
    cleanup_temp_profiles()

    # 1. 🌍 CONFIGURACIÓN INICIAL
    domain_base_en = "https://www.tripadvisor.com"
    domain_base_es = "https://www.tripadvisor.es"

    USER_AGENTS = [
        # Lista de user-agents comunes
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/91.0.4472.124 Safari/537.36",
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/14.0.3 Safari/605.1.15",
        "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/88.0.4324.96 Safari/537.36",
        "Mozilla/5.0 (iPhone; CPU iPhone OS 14_6 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/14.0 Mobile/15E148 Safari/604.1",
        "Mozilla/5.0 (iPad; CPU OS 14_6 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/14.0 Mobile/15E148 Safari/604.1",
    ]

    # Archivo de salida csv (en data/raw/)
    output_file = REVIEWS_FILE

    # Archivo de atracciones (en data/raw/)
    attractions_file = ATTRACTIONS_FILE

    # Archivo de cookies (en config/)
    cookies_file = COOKIES_FILE

    # 2. 🧹 LIMPIAR COOKIES ANTIGUAS
    cookies_valid = limpiar_cookies(cookies_file, max_age_days=7)

    DESIRED_COUNT = review_limit  # Cantidad deseada de reseñas por idioma
    total_pages_scraped = 0  # Contador global de páginas scrapeadas

    # ✅ NUEVO: Logging del límite
    print(f"📊 Límite de opiniones por atracción: {DESIRED_COUNT}")
    log_to_gui(f"📊 Límite configurado: {DESIRED_COUNT} opiniones por atracción (por idioma)", "INFO")

    # Preparar WebDriver
    options = create_chrome_options(USER_AGENTS)
    service = Service(ChromeDriverManager().install())
    driver = uc.Chrome(service=service, options=options)
    driver.set_page_load_timeout(120)
    
    # Configura un tiempo de espera de conexión de 180 segundos (3 minutos)
    # options.add_argument("--remote-debugging-port=9222")

    try:
        driver.get(domain_base_en)
        #driver.set_page_load_timeout(180)
        time.sleep(random.uniform(4, 6))  # Espera inicial para carga
        if cookies_valid:
            if load_cookies(driver):
                driver.refresh()
                time.sleep(random.uniform(2, 4))  # Espera adicional tras cargar cookies
            print("✅ WebDriver iniciado correctamente.")
        else:
            print("🆕 Iniciando con sesión limpia (sin cookies).")
        
        attractions = load_attractions(attractions_file)
        if not attractions:
            print("❌ No se encontraron atracciones para procesar")
            return
        
        # 💡 PASO 1: Determinar la última atracción totalmente scrapeada
        existing_ids = load_existing_ids(output_file)
        id_title_map = load_existing_id_title_map(output_file)
        last_scraped_name = get_last_scraped_attraction(output_file)
        start_processing = (last_scraped_name is None) # True si el CSV está vacío/nuevo


        ATTRACTIONS_BEFORE_RESTART = random.randint(5, 10)  # Reiniciar entre 5 y 10 atracciones
        attractions_processed_in_session = 0
        
        print(f"    Procesando {len(attractions)} atracciones.")
        log_to_gui(f"    Procesando {len(attractions)} atracciones.", "INFO")

        # 2. 🌟 MAIN LOOP
        # Procesar cada atracción
        for i, attraction in enumerate(attractions, 1):
            if should_stop_scraping():  # ← AGREGAR ESTO
                log_to_gui("⏹️ Scraping detenido por el usuario", "WARNING")
                break

            attr_name = attraction["nombre"]
            attr_url = attraction["url"]

            # PASO 1: Verificar si debemos saltarla (antes de hacer NADA)
            if not start_processing:
                if attr_name == last_scraped_name:
                    start_processing = True
                    print(f"⏩ Reanudando desde: {attr_name}")
                    log_to_gui(f"⏩ Reanudando desde: {attr_name}", "INFO")
                else:
                    print(f"⏭️ Saltando atracción ya procesada: {attr_name}")
                    continue  # Saltar a la siguiente atracción

            """
            if count_en >= DESIRED_COUNT and count_es >= DESIRED_COUNT:
                print(f"✅ Atracción COMPLETA: {attr_name}.")
                continue 
            """

            # PASO 3: AHORA SÍ vamos a scrapear, preparar el navegador
            #print(f"\n🎯 [{i}/{len(attractions)}] Procesando: {attr_name}")
            log_to_gui(f"🎯 [{i}/{len(attractions)}] Procesando: {attr_name}", "PROGRESS")
            

            update_progress(i, len(attractions), f"Procesando: {attr_name}")

            if not is_driver_alive(driver):
                print("⚠️ Driver cerrado. Reiniciando...")
                driver = uc.Chrome(options=create_chrome_options(USER_AGENTS))
                load_cookies(driver)

            # Reinicio periódico del driver
            if attractions_processed_in_session >= ATTRACTIONS_BEFORE_RESTART:
                print(f"\n🔄 Reiniciando WebDriver (sesión alcanzó {ATTRACTIONS_BEFORE_RESTART} atracciones)...")
                log_to_gui(f"🔄 REINICIANDO para evitar bloqueo, espere unos segundos ", "INFO")
                # ✅ CERRAR EXPLÍCITAMENTE antes de crear nuevo
                if is_driver_alive(driver):
                    clear_browser_data(driver)
                    save_cookies(driver)
                    try:
                        driver.quit()
                        print("✅ Driver anterior cerrado correctamente")
                    except:
                        print("⚠️ Error al cerrar driver anterior")
                # Pausa con notificación a la GUI
                seconds_time = random.uniform(5, 10)
                
                update_progress(
                    current=i,  # Mantener el progreso actual
                    total=len(attractions),
                    phase=f"⏸️ Esperando {seconds_time:.1f} segundos para continuar..."
                )
                log_to_gui(f"⏸️ Pausa de mantenimiento: esperando {seconds_time:.1f} segundos", "WARNING")
                
                print(f"⏳ Esperando {seconds_time:.1f}s antes de reiniciar...")
                time.sleep(seconds_time)

                print("🆕 Iniciando nuevo WebDriver...")
                # RECREAR OPTIONS ANTES DE INICIAR EL NUEVO DRIVER
                options = create_chrome_options(USER_AGENTS)

                driver = uc.Chrome(service=service, options=options)
                driver.get(domain_base_en)
                load_cookies(driver)
                driver.refresh()

                attractions_processed_in_session = 0

            reviews_en, reviews_es = [], []

            #print(f"📊 Progreso: {attr_name} (EN: {count_en}/{DESIRED_COUNT}, ES: {count_es}/{DESIRED_COUNT})")
            
            large_wait = random.uniform(8, 15)
            print(f"😴 Pausa obligatoria entre atracciones: {large_wait:.1f} segundos...")
            time.sleep(large_wait)

            try:
                # Verificar antes de scrapear inglés
                if should_stop_scraping():
                    log_to_gui("⏹️ Scraping detenido antes de inglés", "WARNING")
                    break
                # A. Inglés

                # ✅ A. INGLÉS 
                print(f"🧭 Scrapeando INGLÉS: Buscando {DESIRED_COUNT} nuevas reseñas.")
                log_to_gui(f"🧭 Scrapeando {DESIRED_COUNT} reseñas en inglés", "PROGRESS")

                #needed_en = DESIRED_COUNT - count_en
                #print(f"🧭 Scrapeando INGLÉS: Faltan {needed_en} reseñas.")
                update_language_status('english', 'searching')
                reviews_en, total_pages_scraped, driver = scrape_reviews_paginated(
                    attraction["region"], 
                    attr_name,
                    driver=driver, 
                    url_attraction=attr_url, 
                    idioma="inglés",
                    desired_reviews=DESIRED_COUNT,
                    existing_ids=existing_ids,
                    total_pages_scraped=total_pages_scraped,
                    USER_AGENTS=USER_AGENTS,
                    id_title_map=id_title_map,
                    output_file=output_file
                )
                update_language_status('english', 'completed', len(reviews_en))

                if not reviews_en: # <-- Se activa si la lista está vacía (0 reseñas)
                    print(f"⚠️ No se encontraron reseñas en inglés para {attr_name}.")

                #Verificar antes de scrapear español
                if should_stop_scraping():
                    log_to_gui("⏹️ Scraping detenido antes de español", "WARNING")
                    break

                # B. Español
                clear_browser_data(driver, keep_cookies=True)
                print("🧹 Caché limpiado antes de cambiar a español.")
                save_cookies(driver)

                random_time = random.uniform(2, 5)
                print(f"⏳ Esperando {random_time:.2f} segundos antes de cambiar a español...")
                time.sleep(random_time)

                update_language_status('spanish', 'searching')

                # 4. Navegar PRIMERO a la página principal del dominio español
                print("🌐 Navegando a página principal de TripAdvisor España...")
                try:
                    driver.get(domain_base_es)
                    time.sleep(random.uniform(4, 7))
                except Exception as nav_error:
                    continue
                # 5. Cargar cookies en el nuevo dominio
                load_cookies(driver)
                driver.refresh()
                time.sleep(random.uniform(2, 4))

                # Cambiar dominio a .es para reseñas en español
                attr_url_es = attr_url.replace(domain_base_en, domain_base_es)

                print(f"🧭 Scrapeando ESPAÑOL: Buscando {DESIRED_COUNT} nuevas reseñas.")
                log_to_gui(f"🧭 Scrapeando {DESIRED_COUNT} reseñas en español", "PROGRESS")
                
                #needed_es = DESIRED_COUNT - count_es
                #print(f"\n🌐 Scrapeando reseñas en español de: {attr_name} ({attr_url_es})")
                #print(f"🧭 Scrapeando ESPAÑOL: Faltan {needed_es} reseñas.")
                reviews_es, total_pages_scraped, driver= scrape_reviews_paginated(
                    attraction["region"], 
                    attr_name,
                    driver=driver, 
                    url_attraction=attr_url_es, 
                    idioma="español",
                    desired_reviews=DESIRED_COUNT,
                    existing_ids=existing_ids,
                    total_pages_scraped=total_pages_scraped,
                    USER_AGENTS=USER_AGENTS,
                    id_title_map=id_title_map,
                    output_file=output_file
                )
                update_language_status('spanish', 'completed', len(reviews_es))
                

                if not reviews_es:
                    print(f"⚠️ No se encontraron reseñas para {attr_name}.")

                total_reviews = reviews_en + reviews_es

                if total_reviews:
                    save_to_csv(total_reviews, output_file, existing_ids)
                    save_cookies(driver)
                    log_to_gui(f"✅ Procesadas {len(total_reviews)} reseñas de {attr_name}", "SUCCESS")
                else:
                    print("⚠️ No se encontraron reseñas nuevas para guardar.")
                    log_to_gui(f"⚠️ No se encontraron reseñas nuevas para {attr_name}.", "WARNING")

                # Aumentar contador solo si el scraping se intentó (o se completó)
                attractions_processed_in_session += 1
            except Exception as e:
                print(f"❌ Error procesando {attr_name}: {e}")
                # ✅ TAMBIÉN guardar cookies en caso de error (opcional)
                try:
                    save_cookies(driver)
                    print("💾 Cookies guardadas a pesar del error")
                except:
                    print("⚠️ No se pudieron guardar cookies tras el error")
            finally:
                wait_time = random.uniform(8, 15)
                print(f"😴 Esperando {wait_time:.1f}s antes de la siguiente atracción...")
                time.sleep(wait_time)

    except Exception as e:
        print(f"❌ Error inesperado en el proceso principal: {e}")
    finally:
        if is_driver_alive(driver):
            print("🧹 Cerrando navegador correctamente...")
            driver.quit()
        print("🏁 Scraping finalizado correctamente.")

if __name__ == "__main__":
    main()