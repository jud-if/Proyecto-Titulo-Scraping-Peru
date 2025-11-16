"""
Configuración centralizada de rutas del proyecto.
Todas las rutas son absolutas y relativas a la raíz del proyecto.
"""
import os

# Directorio raíz del proyecto (sube 2 niveles desde src/config/)
BASE_DIR = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

# Directorios de configuración
CONFIG_DIR = os.path.join(BASE_DIR, 'config')

# Directorios de datos
DATA_DIR = os.path.join(BASE_DIR, 'data')
DATA_RAW_DIR = os.path.join(DATA_DIR, 'raw')
DATA_LOGS_DIR = os.path.join(DATA_DIR, 'logs')
# Para futuro:
# DATA_PROCESSED_DIR = os.path.join(DATA_DIR, 'processed')
# DATA_EXTERNAL_DIR = os.path.join(DATA_DIR, 'external')

# Directorios de código
SRC_DIR = os.path.join(BASE_DIR, 'src')
SCRAPERS_DIR = os.path.join(SRC_DIR, 'scrapers')

# Crear directorios si no existen
for directory in [CONFIG_DIR, DATA_RAW_DIR, DATA_LOGS_DIR]:
    os.makedirs(directory, exist_ok=True)

# Archivos de configuración
REGIONS_FILE = os.path.join(CONFIG_DIR, 'regionesPeru.json')
COOKIES_FILE = os.path.join(CONFIG_DIR, 'cookies_tripadvisor.json')

# Archivos de datos
ATTRACTIONS_FILE = os.path.join(DATA_RAW_DIR, 'atracciones_peru.csv')
REVIEWS_FILE = os.path.join(DATA_RAW_DIR, 'opiniones_Peru.csv')

# Archivos de logs
LOG_FILE = os.path.join(DATA_LOGS_DIR, 'scraper_logs.json')
STOP_FILE = os.path.join(DATA_LOGS_DIR, 'scraper_stop.flag')
PROGRESS_FILE = os.path.join(DATA_LOGS_DIR, 'scraper_progress.json')
LANGUAGE_STATUS_FILE = os.path.join(DATA_LOGS_DIR, 'scraper_language_status.json')