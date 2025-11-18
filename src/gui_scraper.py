import sys
import streamlit as st
import pandas as pd
import plotly.graph_objects as go
import plotly.express as px
import os
import threading
import time
from datetime import datetime
import json

# RAÍZ DEL PROYECTO AL PATH (sube 1 nivel desde src/)
PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

# IMPORTAR RUTAS CENTRALIZADAS
from src.config.paths import (
    CONFIG_DIR,
    DATA_RAW_DIR,
    DATA_LOGS_DIR,
    REGIONS_FILE,
    ATTRACTIONS_FILE,
    REVIEWS_FILE,
    COOKIES_FILE,
    LOG_FILE,
    STOP_FILE,
    PROGRESS_FILE,
    LANGUAGE_STATUS_FILE
)

def log_to_gui(message, level="INFO"):
    """
    Función que tus scripts pueden usar para enviar logs a la GUI.
    Escribe en un archivo JSON en lugar de usar queue.
    """
    try:
        timestamp = datetime.now().strftime("%H:%M:%S")
        emoji_map = {
            "INFO": "ℹ️",
            "SUCCESS": "✅",
            "WARNING": "⚠️",
            "ERROR": "❌",
            "PROGRESS": "📊"
        }
        emoji = emoji_map.get(level, "•")
        log_entry = {
            "timestamp": timestamp,
            "emoji": emoji,
            "message": message,
            "level": level
        }
        
        # Leer logs existentes
        logs = []
        if os.path.exists(LOG_FILE):
            try:
                with open(LOG_FILE, "r", encoding="utf-8") as f:
                    logs = json.load(f)
            except:
                logs = []
        
        # Agregar nuevo log
        logs.append(log_entry)
        
        # Mantener solo los últimos 100
        if len(logs) > 100:
            logs = logs[-100:]
        
        # Escribir de vuelta
        with open(LOG_FILE, "w", encoding="utf-8") as f:
            json.dump(logs, f, ensure_ascii=False, indent=2)
            
    except Exception as e:
        # Fallback: escribir a archivo de texto plano
        with open("scraper_logs_error.txt", "a", encoding="utf-8") as f:
            f.write(f"{message}\n")

def should_stop_scraping():
    """
    Función que tus scripts pueden chequear para saber si deben detenerse.
    Lee un archivo flag en lugar de threading.Event
    """
    return os.path.exists(STOP_FILE)

def update_region_progress(region_name, current_count, total_count, status="searching"):
    """
    Actualiza el progreso de scraping de una región específica.
    
    Args:
        region_name: Nombre de la región
        current_count: Cantidad actual de atracciones encontradas
        total_count: Total esperado
        status: 'searching' o 'completed'
    """
    try:
        progress_file = os.path.join(DATA_LOGS_DIR, "region_progress.json")
        
        progress_data = {
            "region": region_name,
            "current": current_count,
            "total": total_count,
            "status": status,
            "percentage": (current_count / total_count * 100) if total_count > 0 else 0
        }
        
        with open(progress_file, "w", encoding="utf-8") as f:
            json.dump(progress_data, f)
    except Exception:
        pass

def update_progress(current, total, phase=""):
    """
    Actualiza el progreso del scraping.
    Uso en tus scripts: update_progress(5, 20, "Procesando atracciones")
    """
    try:
        progress_data = {
            "current": current,
            "total": total,
            "phase": phase,
            "percentage": (current / total * 100) if total > 0 else 0
        }
        with open(PROGRESS_FILE, "w", encoding="utf-8") as f:
            json.dump(progress_data, f)
    except Exception:
        pass

def update_language_status(language, status, count=0):
    """
    Actualiza el estado del scraping por idioma con contador en tiempo real.
    
    Args:
        language: 'english' o 'spanish'
        status: 'searching' o 'completed'
        count: Número actual de reseñas encontradas (se actualiza mientras scrapea)
    """
    try:
        status_file = LANGUAGE_STATUS_FILE
        
        # Leer estado actual
        current_status = {}
        if os.path.exists(status_file):
            try:
                with open(status_file, "r", encoding="utf-8") as f:
                    current_status = json.load(f)
            except:
                current_status = {}
        
        # Actualizar según idioma
        if language == 'english':
            current_status['english_status'] = status
            current_status['english_count'] = count  # ← Actualizar contador SIEMPRE
        elif language == 'spanish':
            current_status['spanish_status'] = status
            current_status['spanish_count'] = count  # ← Actualizar contador SIEMPRE
        
        # Guardar
        with open(status_file, "w", encoding="utf-8") as f:
            json.dump(current_status, f)
            
    except Exception:
        pass

def get_progress():
    """Lee el progreso actual"""
    if os.path.exists(PROGRESS_FILE):
        try:
            with open(PROGRESS_FILE, "r", encoding="utf-8") as f:
                return json.load(f)
        except:
            pass
    return None

# Configuración de la página
st.set_page_config(
    page_title="TripAdvisor Scraper",
    page_icon="🌎",
    layout="wide",
    initial_sidebar_state="expanded"
)

# CSS personalizado para tema morado oscuro
st.markdown("""
    <style>
    /* Fondo principal */
    .stApp {
        background: linear-gradient(135deg, #1a1625 0%, #2d1b3d 100%);
    }
    
    /* Botones */
    .stButton > button {
        background: linear-gradient(135deg, #7c3aed 0%, #a855f7 100%);
        color: white;
        border: none;
        border-radius: 12px;
        padding: 0.75rem 2rem;
        font-weight: 600;
        font-size: 1rem;
        transition: all 0.3s;
        box-shadow: 0 4px 15px rgba(124, 58, 237, 0.4);
    }
    
    .stButton > button:hover {
        transform: translateY(-2px);
        box-shadow: 0 6px 20px rgba(124, 58, 237, 0.6);
    }
    
    /* Botón de detener (rojo) */
    .stButton > button[kind="secondary"] {
        background: linear-gradient(135deg, #dc2626 0%, #ef4444 100%);
        box-shadow: 0 4px 15px rgba(220, 38, 38, 0.4);
    }
    
    .stButton > button[kind="secondary"]:hover {
        box-shadow: 0 6px 20px rgba(220, 38, 38, 0.6);
    }
    
    /* Títulos */
    h1, h2, h3 {
        color: #e5e7eb !important;
    }
    
    /* Sidebar */
    [data-testid="stSidebar"] {
        background: linear-gradient(180deg, #1f1629 0%, #2d1b3d 100%);
    }
    
    /* Expander */
    .streamlit-expanderHeader {
        background-color: #2d2438;
        color: #e5e7eb;
        border-radius: 10px;
    }
    
    /* Text area (logs) */
    .stTextArea textarea {
        background-color: #0f0a19;
        color: #10b981;
        font-family: 'Consolas', monospace;
        border-radius: 10px;
    }
    
    /* Dataframe */
    [data-testid="stDataFrame"] {
        background-color: #2d2438;
    }
    
    /* Selectbox deshabilitado */
    .stSelectbox [data-baseweb="select"]:has(+ .stSelectbox[disabled]) {
        opacity: 0.5;
    }
    </style>
""", unsafe_allow_html=True)

# Inicializar session state
if 'region_running' not in st.session_state:
    st.session_state.region_running = False
if 'review_running' not in st.session_state:
    st.session_state.review_running = False
if 'logs' not in st.session_state:
    st.session_state.logs = []
if 'last_update' not in st.session_state:
    st.session_state.last_update = datetime.now()
if 'attraction_limit' not in st.session_state:
    st.session_state.attraction_limit = 60
if 'review_limit' not in st.session_state:  # ← NUEVO
    st.session_state.review_limit = 100
if 'selected_region' not in st.session_state:
    st.session_state.selected_region = "Todas"
if 'selected_attraction' not in st.session_state:
    st.session_state.selected_attraction = None

def process_log_queue():
    """Lee logs desde el archivo JSON"""
    logs = []
    if os.path.exists(LOG_FILE):
        try:
            with open(LOG_FILE, "r", encoding="utf-8") as f:
                log_data = json.load(f)
                logs = [f"[{entry['timestamp']}] {entry['emoji']} {entry['message']}" 
                        for entry in log_data]
        except Exception as e:
            logs = [f"❌ Error leyendo logs: {e}"]
    
    st.session_state.logs = logs
    return len(logs)

def load_data():
    """Carga los datos de los archivos CSV"""
    attractions_count = 0
    reviews_count = 0
    reviews_df = None
    attractions_df = None
    
    # Atracciones
    if os.path.exists(ATTRACTIONS_FILE):
        try:
            attractions_df = pd.read_csv(ATTRACTIONS_FILE)
            attractions_count = len(attractions_df)
        except:
            pass
    
    # Opiniones
    if os.path.exists(REVIEWS_FILE):
        try:
            reviews_df = pd.read_csv(REVIEWS_FILE)
            reviews_count = len(reviews_df)
        except:
            pass
    
    return attractions_count, reviews_count, reviews_df, attractions_df

def get_regions_status(attractions_df):
    """Obtiene el estado de cada región"""
    if attractions_df is None or len(attractions_df) == 0:
        return pd.DataFrame()
    
    # Agrupar por región y contar
    region_counts = attractions_df.groupby('region').size().reset_index(name='atracciones')
    region_counts['estado'] = region_counts['atracciones'].apply(
        lambda x: '✅ Completo' if x > 0 else '⏳ Pendiente'
    )
    
    return region_counts

def get_region_progress():
    """Lee el progreso actual de la región"""
    progress_file = os.path.join(DATA_LOGS_DIR, "region_progress.json")
    if os.path.exists(progress_file):
        try:
            with open(progress_file, "r", encoding="utf-8") as f:
                return json.load(f)
        except:
            pass
    return None

def get_sentiment_stats(df):
    """Calcula estadísticas de sentimientos (sin filtro de región, ya se pasa filtrado)"""
    if df is None or len(df) == 0:
        return None
    
    sentiment_counts = df['sentimiento'].value_counts()
    
    # Clasificar en positivo/negativo
    positive = sentiment_counts.get('Muy positivo', 0) + sentiment_counts.get('Positivo', 0)
    negative = sentiment_counts.get('Muy negativo', 0) + sentiment_counts.get('Negativo', 0)
    neutral = sentiment_counts.get('Neutral', 0)
    
    return {
        'positive': positive,
        'negative': negative,
        'neutral': neutral,
        'total': len(df)
    }

def get_language_stats(df):
    """Calcula estadísticas de idiomas (sin filtro de región, ya se pasa filtrado)"""
    if df is None or len(df) == 0:
        return None
    
    lang_counts = df['idioma'].value_counts()
    return {
        'english': lang_counts.get('inglés', 0),
        'spanish': lang_counts.get('español', 0)
    }

def get_latest_reviews(df, language, count=3):
    """Obtiene las últimas N opiniones de un idioma específico"""
    if df is None or len(df) == 0:
        return []
    
    # Filtrar por idioma
    lang_df = df[df['idioma'] == language]
    
    if len(lang_df) == 0:
        return []
    
    # Ordenar por ID (las últimas agregadas tienen IDs más grandes)
    latest = lang_df.tail(count)
    
    return latest[['titulo', 'calificacion', 'sentimiento', 'nombre_atraccion']].to_dict('records')

def create_sentiment_chart(stats):
    """Crea gráfico de torta para sentimientos"""
    if not stats or stats['total'] == 0:
        return None
    
    labels = ['Positivas', 'Negativas', 'Neutrales']
    values = [stats['positive'], stats['negative'], stats['neutral']]
    colors = ['#10b981', '#ef4444', '#6b7280']
    
    fig = go.Figure(data=[go.Pie(
        labels=labels,
        values=values,
        hole=0.4,
        marker=dict(colors=colors),
        textinfo='percent+label',
        textfont=dict(size=14, color='white'),
        hovertemplate='<b>%{label}</b><br>%{value} opiniones<br>%{percent}<extra></extra>'
    )])
    
    fig.update_layout(
        paper_bgcolor='rgba(0,0,0,0)',
        plot_bgcolor='rgba(0,0,0,0)',
        font=dict(color='#e5e7eb', size=12),
        showlegend=True,
        legend=dict(
            orientation="h",
            yanchor="bottom",
            y=-0.2,
            xanchor="center",
            x=0.5
        ),
        height=380,
        margin=dict(l=20, r=20, t=50, b=20)
    )
    
    return fig

def create_language_chart(stats):
    """Crea gráfico de barras para idiomas"""
    if not stats:
        return None
    
    fig = go.Figure(data=[
        go.Bar(
            x=['Inglés', 'Español'],
            y=[stats['english'], stats['spanish']],
            marker=dict(
                color=['#7c3aed', '#a855f7'],
                line=dict(color='#5b21b6', width=2)
            ),
            text=[stats['english'], stats['spanish']],
            textposition='outside',
            textfont=dict(size=16, color='white', weight='bold')
        )
    ])
    
    fig.update_layout(
        paper_bgcolor='rgba(0,0,0,0)',
        plot_bgcolor='rgba(0,0,0,0)',
        font=dict(color='#e5e7eb'),
        yaxis=dict(
            showgrid=True,
            gridcolor='rgba(255,255,255,0.1)',
            title='Cantidad de opiniones',
            title_font=dict(size=14)
        ),
        xaxis=dict(
            showgrid=False,
            title_font=dict(size=14)
        ),
        height=380,
        margin=dict(l=20, r=20, t=40, b=20)
    )
    
    return fig

def create_correlation_chart(reviews_df, attractions_df, attraction_name):
    """Crea gráfico de correlación sentimiento vs rating"""
    if reviews_df is None or attractions_df is None:
        return None
    
    # Filtrar opiniones de la atracción
    attraction_reviews = reviews_df[reviews_df['nombre_atraccion'] == attraction_name].copy()
    
    if len(attraction_reviews) == 0:
        return None
    
    # Mapear sentimientos a valores numéricos
    sentiment_map = {
        'Muy negativo': 1,
        'Negativo': 2,
        'Neutral': 3,
        'Positivo': 4,
        'Muy positivo': 5
    }
    
    attraction_reviews['sentimiento_num'] = attraction_reviews['sentimiento'].map(sentiment_map)
    avg_sentiment = attraction_reviews['sentimiento_num'].mean()
    
    # Obtener rating de la atracción
    attraction_info = attractions_df[attractions_df['nombre'] == attraction_name]
    if len(attraction_info) == 0:
        return None
    
    rating = float(attraction_info.iloc[0]['rating'])
    
    # Crear gráfico comparativo
    fig = go.Figure()
    
    fig.add_trace(go.Bar(
        x=['Rating TripAdvisor', 'Sentimiento Promedio'],
        y=[rating, avg_sentiment],
        marker=dict(
            color=['#7c3aed', '#10b981'],
            line=dict(color='#5b21b6', width=2)
        ),
        text=[f"{rating:.2f}", f"{avg_sentiment:.2f}"],
        textposition='outside',
        textfont=dict(size=16, color='white', weight='bold')
    ))
    
    fig.update_layout(
        paper_bgcolor='rgba(0,0,0,0)',
        plot_bgcolor='rgba(0,0,0,0)',
        font=dict(color='#e5e7eb'),
        yaxis=dict(
            showgrid=True,
            gridcolor='rgba(255,255,255,0.1)',
            title='Puntuación (1-5)',
            range=[0, 5.5],
            title_font=dict(size=14)
        ),
        xaxis=dict(
            showgrid=False,
            title_font=dict(size=14)
        ),
        height=380,
        margin=dict(l=20, r=20, t=40, b=20)
    )
    
    return fig

def download_csv(df, filename):
    """Genera CSV para descarga"""
    return df.to_csv(index=False).encode('utf-8')

def run_region_scraper(limit):
    """Ejecuta el scraper de regiones"""
    log_to_gui("🚀 Iniciando scraper de regiones...", "INFO")
    
    try:
        print(f"🔍 DEBUG GUI: Límite desde session_state = {limit}")
        print(f"🔍 DEBUG GUI: Tipo de dato = {type(limit)}")
        log_to_gui(f"🔍 DEBUG: Enviando límite = {limit}", "INFO")

        import src.scrapers.ScraperRegion as ScraperRegion
        print(f"🔍 DEBUG GUI: Llamando a main(limit={limit})")
        ScraperRegion.main(limit=limit)
        log_to_gui("✅ Scraper de regiones completado exitosamente", "SUCCESS")
    except Exception as e:
        log_to_gui(f"❌ Error: {str(e)}", "ERROR")
    finally:
        st.session_state.region_running = False
        st.session_state.last_update = datetime.now()

def run_review_scraper(limit):
    """Ejecuta el scraper de opiniones"""
    if not os.path.exists(ATTRACTIONS_FILE):
        log_to_gui("❌ Error: Primero debes ejecutar el scraper de regiones", "ERROR")
        return
    
    log_to_gui("🚀 Iniciando scraper de opiniones...", "INFO")
    
    try:
        # Importar aquí para evitar import circular
        import src.scrapers.reviewScraper as reviewScraper
        reviewScraper.main(review_limit=limit)
        log_to_gui("✅ Scraper de opiniones completado exitosamente", "SUCCESS")
    except Exception as e:
        log_to_gui(f"❌ Error: {str(e)}", "ERROR")
    finally:
        st.session_state.review_running = False
        st.session_state.last_update = datetime.now()

# === HEADER ===
# Procesar logs de la cola global
logs_processed = process_log_queue()

col_header1, col_header2 = st.columns([3, 1])

with col_header1:
    st.markdown("# 🌎 TripAdvisor Scraper Dashboard")
    st.markdown("<p style='font-size: 1.2rem; color: #d1d5db; margin-top: -10px;'><strong>Extracción inteligente de datos turísticos del Perú</strong></p>", unsafe_allow_html=True)

with col_header2:
    st.markdown("<div style='display: flex; align-items: center; height: 100%; padding-top: 20px;'>", unsafe_allow_html=True)
    if st.button("🔄 Actualizar", key="btn_refresh_header", width="stretch"):
        st.rerun()
    st.markdown("</div>", unsafe_allow_html=True)

st.markdown("---")

# === MÉTRICAS PRINCIPALES ===
attractions_count, reviews_count, reviews_df, attractions_df = load_data()

col1, col2 = st.columns(2)

with col1:
    st.markdown("""
        <div style='text-align: center; padding: 20px 10px;'>
            <p style='font-size: 1.2rem; color: #d1d5db; margin-bottom: 8px; font-weight: 500;'>🏛️ Atracciones Totales</p>
            <p style='font-size: 2.8rem; color: #a78bfa; font-weight: 700; margin: 0;'>{:,}</p>
        </div>
    """.format(attractions_count), unsafe_allow_html=True)

with col2:
    st.markdown("""
        <div style='text-align: center; padding: 20px 10px;'>
            <p style='font-size: 1.2rem; color: #d1d5db; margin-bottom: 8px; font-weight: 500;'>💬 Opiniones Totales</p>
            <p style='font-size: 2.8rem; color: #a78bfa; font-weight: 700; margin: 0;'>{:,}</p>
        </div>
    """.format(reviews_count), unsafe_allow_html=True)

st.markdown("---")

# === PANEL DE CONTROL DE SCRAPING ===
st.markdown("### ⚙️ Panel de Control de Scraping")

scraper_col1, scraper_col2 = st.columns(2)

# COLUMNA 1: Scraper de Atracciones
with scraper_col1:
    st.markdown("#### 📍 Scraper de Atracciones")
    
    # Input para límite
    limit_input = st.number_input(
        "Límite de atracciones por región",
        min_value=10,
        max_value=500,
        value=st.session_state.attraction_limit,
        step=10,
        help="Cusco tiene más de 4000 atracciones.",
        key="limit_input"
    )

    # Solo actualizar si cambió
    if limit_input != st.session_state.attraction_limit:
        st.session_state.attraction_limit = limit_input
        log_to_gui(f"📊 Límite cambiado a: {limit_input} atracciones", "INFO")
    
    if st.session_state.region_running:
        progress_data = get_progress()
        region_progress = get_region_progress()  # Progreso específico de la región actual
        
        if progress_data:
            # Mostrar región actual con progreso específico
            if region_progress:
                current = region_progress['current']
                total = region_progress['total']
                status = region_progress['status']
                region_name = region_progress['region']
                
                # Cambiar color según estado
                if status == "completed":
                    st.success(f"✅ Región: {region_name} ({current}/{total} atracciones)")
                elif status == "waiting":
                    wait_msg = progress_data.get('phase', 'Esperando para evadir bloqueo...')
                    st.warning(f"⏸️ {region_name}: {wait_msg}")
                else: # searching
                    st.info(f"📊 Región: {region_name} ({current}/{total} atracciones)")
            else:
                is_waiting = "Esperando" in progress_data['phase']
                
                # Mostrar atracción actual con estilo dinámico
                if is_waiting:
                    st.warning(f"⏸️ {progress_data['phase']}")  # Amarillo/naranja
                else:
                    st.info(f"📊 {progress_data['phase']}")  # Azul normal
        
            # Barra de progreso general (regiones)
            st.progress(progress_data['percentage'] / 100)
            st.caption(f"📈 {progress_data['current']} de {progress_data['total']} regiones")
        else:
            st.warning("📊 Scraper en ejecución...")
            st.progress(1.0)
        
        if st.button("⏹️ Detener Scraper", key="stop_region", type="secondary", width="stretch"):
            with open(STOP_FILE, "w") as f:
                f.write("STOP")
            log_to_gui("⏹️ Señal de detención enviada", "WARNING")
            st.session_state.region_running = False

            # Limpiar archivo de progreso de región
            region_progress_file = os.path.join(DATA_LOGS_DIR, "region_progress.json")
            if os.path.exists(region_progress_file):
                os.remove(region_progress_file)
            
            time.sleep(1)
            st.rerun()
    else:
        if st.button("▶️ Iniciar Scraper", key="btn_region", width="stretch"):
            if os.path.exists(LOG_FILE):
                os.remove(LOG_FILE)
            if os.path.exists(STOP_FILE):
                os.remove(STOP_FILE)
            if os.path.exists(PROGRESS_FILE):
                os.remove(PROGRESS_FILE)

            # Limpiar progreso de región anterior
            region_progress_file = os.path.join(DATA_LOGS_DIR, "region_progress.json")
            if os.path.exists(region_progress_file):
                os.remove(region_progress_file)
            
            st.session_state.region_running = True

            current_limit = st.session_state.attraction_limit
            log_to_gui(f"📊 Iniciando con límite: {current_limit} atracciones", "INFO")

            thread = threading.Thread(
                target=run_region_scraper, 
                args=(current_limit,), 
                daemon=True
            )
            thread.start()
            time.sleep(0.5)
            st.rerun()
    
    # Tabla de estado de regiones
    st.markdown("##### 📊 Estado de Regiones")
    regions_status = get_regions_status(attractions_df)
    
    if len(regions_status) > 0:
        st.dataframe(
            regions_status,
            width='stretch',
            height=200,
            hide_index=True
        )
    else:
        st.info("No hay datos de regiones aún")

# COLUMNA 2: Scraper de Opiniones
with scraper_col2:
    st.markdown("#### 💬 Scraper de Opiniones")

    review_limit_input = st.number_input(
        "Límite de opiniones por atracción",
        min_value=10,
        max_value=500,
        value=st.session_state.review_limit,
        step=10,
        help="Cantidad de opiniones a recolectar por atracción (por idioma).",
        key="review_limit_input"
    )

    # Solo actualizar si cambió
    if review_limit_input != st.session_state.review_limit:
        st.session_state.review_limit = review_limit_input
        log_to_gui(f"📊 Límite de opiniones cambiado a: {review_limit_input}", "INFO")
    
    if st.session_state.review_running:
        progress_data = get_progress()
        
        if progress_data:
            # Mostrar atracción actual
            st.info(f"📊 {progress_data['phase']}")
            
            # Barra de progreso
            st.progress(progress_data['percentage'] / 100)
            
            # Mostrar contador debajo de la barra
            st.caption(f"📈 {progress_data['current']} atracciones procesadas de {progress_data['total']} totales")
            
            # Leer estado de idioma y contadores desde archivo temporal
            status_file = LANGUAGE_STATUS_FILE
            if os.path.exists(status_file):
                try:
                    with open(status_file, "r", encoding="utf-8") as f:
                        lang_status = json.load(f)
                    
                    # Mostrar estado de inglés
                    if lang_status.get('english_status') == 'searching':
                        current_count = lang_status.get('english_count', 0)
                        st.info(f"🇬🇧 Buscando en inglés... ({current_count} reseñas)")
                    elif lang_status.get('english_status') == 'completed':
                        total_count = lang_status.get('english_count', 0)
                        st.success(f"🇬🇧 Reseñas en inglés encontradas: {total_count}")
                    
                    # Mostrar estado de español
                    if lang_status.get('spanish_status') == 'searching':
                        current_count = lang_status.get('spanish_count', 0)
                        st.info(f"🇪🇸 Buscando en español... ({current_count} reseñas)")
                    elif lang_status.get('spanish_status') == 'completed':
                        st.success(f"🇪🇸 Reseñas en español encontradas: {lang_status.get('spanish_count', 0)}")
                        
                except Exception as e:
                    pass
        else:
            st.warning("📊 Scraper en ejecución... (esperar 30 segundos aproximadamente)")
            st.progress(1.0)
        
        if st.button("⏹️ Detener Scraper", key="stop_review", type="secondary", width="stretch"):
            with open(STOP_FILE, "w") as f:
                f.write("STOP")
            log_to_gui("⏹️ Señal de detención enviada", "WARNING")
            st.session_state.review_running = False
            time.sleep(1)
            st.rerun()
    else:
        if st.button("▶️ Iniciar Scraper", key="btn_review", width="stretch"):
            if os.path.exists(LOG_FILE):
                os.remove(LOG_FILE)
            if os.path.exists(STOP_FILE):
                os.remove(STOP_FILE)
            if os.path.exists(PROGRESS_FILE):
                os.remove(PROGRESS_FILE)
            if os.path.exists(LANGUAGE_STATUS_FILE):
                os.remove(LANGUAGE_STATUS_FILE)
                
            st.session_state.review_running = True
            current_review_limit = st.session_state.review_limit
            log_to_gui(f"📊 Iniciando con límite: {current_review_limit} opiniones por atracción", "INFO")
            thread = threading.Thread(
                target=run_review_scraper, 
                args=(current_review_limit,), 
                daemon=True
            )
            thread.start()
            time.sleep(0.5)
            st.rerun()

st.markdown("---")

# === ÚLTIMAS OPINIONES AGREGADAS ===
st.markdown("### 🆕 Últimas Opiniones Agregadas")

latest_col1, latest_col2 = st.columns(2)

with latest_col1:
    st.markdown("#### 🇬🇧 Inglés")
    latest_english = get_latest_reviews(reviews_df, 'inglés', 3)
    
    if latest_english:
        for review in latest_english:
            sentiment_colors = {
                'Muy positivo': '#10b981',
                'Positivo': '#10b981',
                'Neutral': '#6b7280',
                'Negativo': '#ef4444',
                'Muy negativo': '#ef4444'
            }
            color = sentiment_colors.get(review.get('sentimiento', 'Neutral'), '#6b7280')
            stars = "⭐" * int(review.get('calificacion', 0))
            
            st.markdown(f"""
                <div style='background-color: #2d2438; padding: 15px; border-radius: 10px; margin-bottom: 10px; border-left: 4px solid {color};'>
                    <p style='color: #e5e7eb; font-weight: 600; margin-bottom: 5px;'>{review.get('titulo', 'Sin título')}</p>
                    <p style='color: #9ca3af; font-size: 0.85rem; margin-bottom: 5px;'>📍 {review.get('nombre_atraccion', 'N/A')}</p>
                    <p style='color: {color}; font-size: 0.9rem;'>{stars} • {review.get('sentimiento', 'N/A')}</p>
                </div>
            """, unsafe_allow_html=True)
    else:
        st.info("No hay opiniones en inglés aún")

with latest_col2:
    st.markdown("#### 🇪🇸 Español")
    latest_spanish = get_latest_reviews(reviews_df, 'español', 3)
    
    if latest_spanish:
        for review in latest_spanish:
            sentiment_colors = {
                'Muy positivo': '#10b981',
                'Positivo': '#10b981',
                'Neutral': '#6b7280',
                'Negativo': '#ef4444',
                'Muy negativo': '#ef4444'
            }
            color = sentiment_colors.get(review.get('sentimiento', 'Neutral'), '#6b7280')
            stars = "⭐" * int(review.get('calificacion', 0))
            
            st.markdown(f"""
                <div style='background-color: #2d2438; padding: 15px; border-radius: 10px; margin-bottom: 10px; border-left: 4px solid {color};'>
                    <p style='color: #e5e7eb; font-weight: 600; margin-bottom: 5px;'>{review.get('titulo', 'Sin título')}</p>
                    <p style='color: #9ca3af; font-size: 0.85rem; margin-bottom: 5px;'>📍 {review.get('nombre_atraccion', 'N/A')}</p>
                    <p style='color: {color}; font-size: 0.9rem;'>{stars} • {review.get('sentimiento', 'N/A')}</p>
                </div>
            """, unsafe_allow_html=True)
    else:
        st.info("No hay opiniones en español aún")

st.markdown("---")

# === ANÁLISIS Y RESULTADOS ===
if not st.session_state.region_running and not st.session_state.review_running and reviews_df is not None and len(reviews_df) > 0:
    st.markdown("### 📊 Análisis y Resultados")
    
    # Selector de región y atracción
    selector_col1, selector_col2 = st.columns(2)
    
    with selector_col1:
        regions = ['Todas'] + sorted(reviews_df['region'].unique().tolist())
        selected_region = st.selectbox("🗺️ Seleccionar Región", regions, key="region_selector")
        st.session_state.selected_region = selected_region
    
    # Filtrar atracciones según región seleccionada
    if selected_region != "Todas":
        region_data = reviews_df[reviews_df['region'] == selected_region]
        attractions_in_region = ['Todas'] + sorted(region_data['nombre_atraccion'].unique().tolist())
    else:
        attractions_in_region = ['Todas'] + sorted(reviews_df['nombre_atraccion'].unique().tolist())
    
    with selector_col2:
        selected_attraction = st.selectbox(
            "🏛️ Seleccionar Atracción",
            attractions_in_region,
            key="attraction_selector",
            disabled = (selected_region == "Todas"),
            help= "Selecciona una región primero para filtrar las atracciones" if selected_region == "Todas" else None
        )
        st.session_state.selected_attraction = selected_attraction if selected_attraction != "Todas" else None
    
    # Filtrar datos según selección
    if selected_region != "Todas":
        filtered_data = reviews_df[reviews_df['region'] == selected_region]
    else:
        filtered_data = reviews_df
    
    if st.session_state.selected_attraction and selected_region != "Todas":
        filtered_data = filtered_data[filtered_data['nombre_atraccion'] == st.session_state.selected_attraction]
    elif st.session_state.selected_attraction and selected_region == "Todas":
        filtered_data = reviews_df[reviews_df['nombre_atraccion'] == st.session_state.selected_attraction]
    
    # Métricas de la región/atracción
    col_metric1, col_metric2 = st.columns(2)
    
    with col_metric1:
        st.metric("📝 Total de Opiniones", f"{len(filtered_data):,}")
    
    # Gráficos - estructura dinámica
    if st.session_state.selected_attraction and selected_region != "Todas":
        # 3 gráficos cuando hay atracción seleccionada
        chart_col1, chart_col2, chart_col3 = st.columns(3)
        
        with chart_col1:
            st.markdown("#### 📊 Sentimientos")
            sentiment_stats = get_sentiment_stats(filtered_data)
            if sentiment_stats and sentiment_stats['total'] > 0:
                fig_sentiment = create_sentiment_chart(sentiment_stats)
                st.plotly_chart(fig_sentiment, width='stretch')
            else:
                st.info("No hay datos de sentimientos")
        
        with chart_col2:
            st.markdown("#### 🌍 Idiomas")
            language_stats = get_language_stats(filtered_data)
            if language_stats:
                fig_language = create_language_chart(language_stats)
                st.plotly_chart(fig_language, width='stretch')
            else:
                st.info("No hay datos de idiomas")
        
        with chart_col3:
            st.markdown("#### 📈 Correlación: Sentimiento vs Rating")
            fig_correlation = create_correlation_chart(reviews_df, attractions_df, st.session_state.selected_attraction)
            if fig_correlation:
                st.plotly_chart(fig_correlation, width='stretch')
            else:
                st.warning("No hay suficientes datos")
    else:
        # 2 gráficos cuando no hay atracción seleccionada
        chart_col1, chart_col2 = st.columns(2)
        
        with chart_col1:
            st.markdown("#### 📊 Sentimientos")
            sentiment_stats = get_sentiment_stats(filtered_data)
            if sentiment_stats and sentiment_stats['total'] > 0:
                fig_sentiment = create_sentiment_chart(sentiment_stats)
                st.plotly_chart(fig_sentiment, width='stretch')
            else:
                st.info("No hay datos de sentimientos")
        
        with chart_col2:
            st.markdown("#### 🌍 Idiomas")
            language_stats = get_language_stats(filtered_data)
            if language_stats:
                fig_language = create_language_chart(language_stats)
                st.plotly_chart(fig_language, width='stretch')
            else:
                st.info("No hay datos de idiomas")
    
    # Botones de descarga
    st.markdown("---")
    st.markdown("#### 📥 Descargas")
    
    download_col1, download_col2 = st.columns(2)
    
    with download_col1:
        st.download_button(
            label="📥 Descargar CSV Completo",
            data=download_csv(reviews_df, REVIEWS_FILE),
            file_name="opiniones_peru_completo.csv",
            mime="text/csv",
            key="download_full"
        )
        
        if selected_region != "Todas":
            st.download_button(
                label=f"📥 Descargar CSV: Región {selected_region}",
                data=download_csv(
                    reviews_df[reviews_df['region'] == selected_region],
                    f"{selected_region}.csv"
                ),
                file_name=f"opiniones_{selected_region.replace(' ', '_')}.csv",
                mime="text/csv",
                key="download_region"
            )
    
    with download_col2:
        if st.session_state.selected_attraction and selected_region != "Todas":
            attraction_reviews = reviews_df[
                (reviews_df['region'] == selected_region) & 
                (reviews_df['nombre_atraccion'] == st.session_state.selected_attraction)
            ]
            st.download_button(
                label=f"📥 Descargar CSV: {st.session_state.selected_attraction}",
                data=download_csv(attraction_reviews, f"{st.session_state.selected_attraction}.csv"),
                file_name=f"opiniones_{st.session_state.selected_attraction.replace(' ', '_')}.csv",
                mime="text/csv",
                key="download_attraction"
            )

st.markdown("---")

# === LOGS ===
with st.expander("📋 Ver Logs de Actividad", expanded=False):
    # Información de debug
    col_debug1, col_debug2 = st.columns(2)
    with col_debug1:
        st.caption(f"📊 Total logs: {len(st.session_state.logs)}")
    with col_debug2:
        log_file_exists = os.path.exists(LOG_FILE)
        st.caption(f"📄 Archivo de logs: {'✅ Existe' if log_file_exists else '❌ No existe'}")
    
    if st.session_state.logs:
        log_text = "\n".join(st.session_state.logs[-50:])
        st.text_area("Logs", log_text, height=300, disabled=True, label_visibility="collapsed")
        
        col_log1, col_log2 = st.columns([1, 3])
        with col_log1:
            if st.button("🗑️ Limpiar Logs", key="btn_clear_logs"):
                st.session_state.logs = []
                if os.path.exists(LOG_FILE):
                    os.remove(LOG_FILE)
                st.rerun()
        with col_log2:
            if st.button("🔄 Actualizar Logs Ahora", key="btn_refresh_logs"):
                st.rerun()
    else:
        st.info("⏳ No hay logs disponibles. Inicia un scraper para ver la actividad.")
        if st.button("🔄 Verificar Logs", key="btn_check_logs"):
            st.rerun()

# === SIDEBAR ===
with st.sidebar:
    st.markdown("## 📊 Información del Sistema")
    
    st.markdown("### 📄 Archivos")

    files_to_check = [
        ("regionesPeru.json", REGIONS_FILE),
        ("atracciones_peru.csv", ATTRACTIONS_FILE),
        ("opiniones_Peru.csv", REVIEWS_FILE),
        ("cookies_tripadvisor.json", COOKIES_FILE)
    ]
    
    for display_name, file_path in files_to_check:
        if os.path.exists(file_path):
            st.success(f"✅ {display_name}")
        else:
            st.error(f"❌ {display_name}")
    
    st.markdown("---")
    
    st.markdown("### ⚡ Estado")
    if st.session_state.region_running or st.session_state.review_running:
        st.warning("📊 Procesando...")
    else:
        st.success("✅ Listo")
    
    st.markdown("---")
    
    st.markdown("### ⏰ Última Actualización")
    st.info(st.session_state.last_update.strftime("%H:%M:%S"))
    
    st.markdown("---")
    
    st.markdown("### 🔄 Auto-refresh")
    st.info("⚠️ **Activa esto para ver progreso en tiempo real**")
    auto_refresh = st.checkbox("Activar actualización automática (cada 5s)", value=True)
    
    if auto_refresh and (st.session_state.region_running or st.session_state.review_running):
        time.sleep(5)
        st.rerun()

# Footer
st.markdown("---")
st.markdown(
    "<div style='text-align: center; color: #9ca3af; padding: 20px;'>"
    "🌎 TripAdvisor Scraper Dashboard | Desarrollado con Streamlit y Plotly"
    "</div>",
    unsafe_allow_html=True
)
