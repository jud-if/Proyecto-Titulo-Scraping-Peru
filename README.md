# 🌎 Scraper de Reseñas de Peru con Análisis de sentimientos

Sistema que utiliza tecnicas de scraping para la extracción de las opiniones de atracciones en Perú desde la plataforma de TripAdvisor, con análisis de sentimientos mediante BERT y visualización interactiva.

![Python](https://img.shields.io/badge/Python-3.8+-blue)
![Streamlit](https://img.shields.io/badge/Streamlit-1.40-red)
![License](https://img.shields.io/badge/License-MIT-green)

---

## 📋 Descripción

Este proyecto académico, busca ser útil para tener una visión acerca de las opiniones turísticas de Perú desde los mismos comentarios de TripAdvisor. Se utilizan técnicas de web scraping y un Modelo de Lenguaje Basado en Transformers (TLM) para el análisis de sentimientos de las opiniones.

### ✨ Características Principales

- 🔍 **Web Scraping Inteligente**: Extracción automatizada con estrategias anti-bloqueo
- 🧠 **Análisis de Sentimientos**: Clasificación usando modelo BERT multilingüe
- 📊 **Dashboard Interactivo**: Visualización en tiempo real con Streamlit y Plotly
- 🌐 **Soporte Bilingüe**: Procesamiento de opiniones en inglés y español
- 🎯 **Filtrado Dinámico**: Análisis por región y atracción.
- 📈 **Análisis Comparativo**: Correlación entre sentimientos y ratings oficiales
- 💾 **Exportación Flexible**: Descarga de datos filtrados en formato CSV

---

## 📸 Screenshots

### Dashboard Principal
![Dashboard Principal](screenshots/dashboard_principal.png)

### Proceso de Scraping
![Scraping en Proceso](screenshots/scraping_proceso.png)

### Análisis de Resultados
![Análisis de Resultados](screenshots/analisis_resultados.png)

---

## 🚀 Instalación

### Requisitos Previos

- Python 3.8 o superior
- Google Chrome instalado (para Selenium/ChromeDriver)
- 4GB RAM mínimo (8GB recomendado para el modelo BERT)

### Paso 1: Clonar el repositorio

```bash
git clone https://github.com/jud-if/proyecto-peru-scraping.git
cd proyecto-peru-scraping
```

### Paso 2: Crear entorno virtual

```bash
# Crear entorno virtual
python -m venv env

# Activar entorno virtual
# Windows CMD:
env\Scripts\activate

# Windows PowerShell:
.\env\Scripts\Activate.ps1

# Linux/Mac:
source env/bin/activate
```

### Paso 3: Instalar dependencias

```bash
pip install --upgrade pip
pip install -r requirements.txt
```

**Nota:** La primera ejecución de 'requirements.txt' descargará el modelo BERT (~500MB). Esto puede tardar varios minutos.

---

## 📂 Estructura del Proyecto

```
ProyectoTítuloScrapingPeru/
├── README.md                      # Este archivo
├── requirements.txt               # Dependencias Python
├── .gitignore                     # Archivos ignorados por Git
├── LICENSE                        # Licencia MIT
│
├── config/                        # 🔧 Configuración
│   ├── regionesPeru.json          # Regiones a scrapear
│   └── cookies_tripadvisor.json   # Cookies de sesión (gitignored)
│
├── src/                           # 💻 Código fuente
│   ├── config/
│   │   ├── __init__.py
│   │   └── paths.py               # ✨ Rutas centralizadas del proyecto
│   ├── gui_scraper.py            # Dashboard principal (Streamlit)
│   └── scrapers/
│       ├── ScraperRegion.py      # Scraper de atracciones por región
│       └── reviewScraper.py      # Scraper de opiniones con análisis
│
├── data/                          # 📊 Datos
│   ├── ejemplos/                  # Datos de muestra (subidos a Git)
│   │   ├── muestra_atracciones.csv
│   │   └── muestra_opiniones.csv
│   ├── raw/                       # Datos completos (gitignored)
│   │   ├── atracciones_peru.csv
│   │   └── opiniones_Peru.csv
│   └── logs/                      # 📝 Logs de ejecución (gitignored)
│       ├── scraper_logs.json
│       ├── scraper_progress.json
│       ├── scraper_language_status.json
│       └── scraper_stop.flag
│
└── screenshots/                   # Capturas del dashboard
```
### 🗂️ Descripción de Carpetas

| Carpeta | Propósito | Git |
|---------|-----------|-----|
| `config/` | Archivos de configuración (regiones, cookies) | ⚠️ Parcial |
| `src/` | Código fuente Python | ✅ Incluido |
| `data/ejemplos/` | Datos de muestra (10 registros) | ✅ Incluido |
| `data/raw/` | Datos completos extraídos | ❌ Ignorado |
| `data/logs/` | Logs de ejecución en tiempo real | ❌ Ignorado |
| `screenshots/` | Capturas del dashboard | ✅ Incluido |

---

## 🎮 Uso

### 1. Iniciar el Dashboard

```bash
# Activar entorno virtual (si no está activado)
env\Scripts\activate

# Ejecutar dashboard
streamlit run src/gui_scraper.py
```

El dashboard se abrirá automáticamente en tu navegador en `http://localhost:8501`

### 2. Proceso de Scraping

#### **Paso 1: Extraer Atracciones por Región**

1. Busca **"📍 Scraper de Atracciones"**
2. Configura el límite de atracciones por región
3. Click en **"▶️ Iniciar Scraper"**
4. Observa el progreso en la tabla de estado de regiones
5. Los datos se guardarán en `data/raw/atracciones_peru.csv`

**Características del proceso:**
- ✅ Evita duplicados automáticamente
- ✅ Guarda progreso después de cada región
- ✅ Puede reanudarse si se detiene
- ✅ Muestra contador en tiempo real

#### **Paso 2: Extraer Opiniones con Análisis de Sentimientos**

1. Busca **"💬 Scraper de Opiniones"**
2. Click en **"▶️ Iniciar Scraper"**
3. El sistema procesará cada atracción en dos idiomas:
   - 🇬🇧 Inglés: Extrae opiniones originales en inglés
   - 🇪🇸 Español: Extrae opiniones originales en español
4. Activa el **auto-refresh** en el sidebar para ver el progreso en tiempo real
5. Observa los contadores de opiniones por idioma
6. Los datos se guardarán en `data/raw/opiniones_peru.csv`

**Tiempo estimado:** 2-5 horas (depende de la cantidad de atracciones y opiniones)

**Características del proceso:**
- ✅ Análisis de sentimientos con BERT en tiempo real
- ✅ Detección automática de idioma
- ✅ Sistema anti-bloqueo con rotación de user-agents
- ✅ Manejo de cookies para sesiones persistentes
- ✅ Pausas aleatorias entre requests (5-15 segundos)
- ✅ Reintentos automáticos en caso de errores

**Nota:** El scraper incluye pausas automáticas para evitar bloqueos de TripAdvisor.

### 4. Análisis de Datos

Una vez completado el scraping, puedes:

#### Filtros Disponibles
- **Por Región**: Selecciona una región específica del Perú
- **Por Atracción**: Selecciona una atracción dentro de la región

#### Visualizaciones
- 📊 **Distribución de sentimientos**: Gráfico de torta (positivo, neutral, negativo)
- 🌐 **Opiniones por idioma**: Comparación inglés vs español
- 📈 **Correlación sentimiento-rating**: Cuando seleccionas una atracción específica
- 🆕 **Últimas opiniones agregadas**: Vista de las 3 más recientes por idioma

#### Exportación de Datos
- 💾 **CSV completo**: Todos los datos sin filtros
- 💾 **CSV por región**: Datos filtrados por región seleccionada
- 💾 **CSV por atracción**: Datos filtrados por atracción específica

---

## 📊 Características del Dashboard

### Panel de Control de Scraping
- 📍 **Tabla de estado** de regiones procesadas
- 🔄 **Indicadores en tiempo real**:
  - Progreso de atracciones/opiniones
  - Atracción actual en proceso
  - Contador de opiniones por idioma
- ⏹️ **Botón de detención** de emergencia
- 🔄 **Auto-refresh configurable**: Actualización automática cada 5 segundos

### Visualización de Datos
- 🆕 **Últimas opiniones agregadas**: Vista de las 3 más recientes por idioma
- 📊 **Gráficos interactivos** (Plotly):
  - Torta: Distribución de sentimientos
  - Barras: Comparación inglés vs español
  - Comparativo: Sentimiento promedio vs Rating TripAdvisor
- 🎯 **Métricas dinámicas**: Se actualizan según filtros seleccionados

### Sistema de Logs
- 📋 **Registro detallado** de progreso del scraper
- 🔍 **Niveles de log**: INFO, SUCCESS, WARNING, ERROR
- 💾 **Persistencia** en `data/logs/scraper_logs.json`
- 🎨 **Código de colores** según nivel de importancia

---

## 🛠️ Tecnologías Utilizadas

### Backend & Scraping
| Tecnología | Versión | Propósito |
|------------|---------|-----------|
| **Python** | 3.8+ | Lenguaje base |
| **Selenium** | 4.x | Automatización de navegador |
| **undetected-chromedriver** | 3.x | Evasión de detección anti-bot |
| **Parsel** | 1.x | Parsing eficiente de HTML con selectores CSS/XPath |
| **Pandas** | 2.x | Manipulación y análisis de datos |
| **Transformers (Hugging Face)** | 4.x | Análisis de sentimientos con BERT |

### Frontend & Visualización
| Tecnología | Versión | Propósito |
|------------|---------|-----------|
| **Streamlit** | 1.40+ | Framework de dashboard interactivo |
| **Plotly** | 5.x | Gráficos interactivos y responsivos |
| **JSON** | - | Comunicación entre threads y persistencia |

### Modelo de TLM (transformers)
- **BERT Multilingüe**: `nlptown/bert-base-multilingual-uncased-sentiment`
  - Entrenado en 6 idiomas (incluye inglés y español)
  - 5 clases de sentimiento (1-5 estrellas)
  - Precisión: ~80% en opiniones turísticas
  - Tamaño: ~500MB

---

## ⚖️ Consideraciones Éticas y Legales

Este proyecto fue desarrollado con **fines académicos**, por lo que se tienen las siguientes consideraciones:

### ✅ Cumplimiento y Buenas Prácticas

- **Datos Públicos**: Solo se extraen opiniones públicas de TripAdvisor
- **Respeto al `robots.txt`**: Se respetan las directrices de scraping del sitio
- **Rate Limiting**: Pausas automáticas entre requests (5-15 segundos)
- **No Comercialización**: Los datos NO se utilizan con fines comerciales
- **Uso Académico**: Proyecto desarrollado para investigación universitaria
---

## ⚠️ Troubleshooting

### Problema: Bloqueo de TripAdvisor (Captcha)

**Síntoma:** El navegador muestra una página de verificación

**Solución:**

1. Detener el scraper
2. Eliminar cookies antiguas

**Windows CMD:**
```cmd
del /F /Q config\cookies_tripadvisor.json 2>nul
```

**Linux/Mac:**
```bash
rm -f config/cookies_tripadvisor.json
```
3. Esperar 30-60 minutos antes de reintentar
4. Reducir el límite de atracciones por región

### Problema: Modelo BERT no se descarga

**Síntoma:** Error al iniciar el scraper de opiniones

**Solución:**
```bash
# Descargar modelo manualmente
python -c "from transformers import pipeline; pipeline('sentiment-analysis', model='nlptown/bert-base-multilingual-uncased-sentiment')"
```

### Problema: ChromeDriver no compatible

**Síntoma:** Error de versión de ChromeDriver

**Solución:**
```bash
# Actualizar Chrome y reinstalar dependencias
pip install --upgrade selenium undetected-chromedriver webdriver-manager
```

### Problema: Puerto ocupado (Streamlit)

**Síntoma:** Error "Address already in use"

**Solución:**
```bash
# Usar un puerto diferente
streamlit run src/gui_scraper.py --server.port 8502
```

