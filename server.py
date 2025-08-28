from flask import Flask, render_template_string, request, send_file
import sqlite3
import pandas as pd
from io import BytesIO
import smtplib
from email.message import EmailMessage
from io import BytesIO
from datetime import datetime, timedelta
import schedule
import time
import threading
import json
import socket
import ctypes

app = Flask(__name__)


# Cargar configuración desde JSON
with open("config.json", "r", encoding="utf-8") as f:
    config = json.load(f)

SMTP_SERVIDOR = config["SMTP_SERVIDOR"]
SMTP_PUERTO = config["SMTP_PUERTO"]
REMITENTE = config["REMITENTE"]
DESTINATARIO = config["DESTINATARIO"]
ARCHIVO_DB = config["ARCHIVO_DB"]
TABLA = config["TABLA"]
DIA_ENVIO = config["DIA_ENVIO"]
HORA_ENVIO = config["HORA_ENVIO"]
MINUTO_ENVIO = config["MINUTO_ENVIO"]


# ---------------- FUNCIONES ----------------
def generar_excel_mes_actual():
    """Genera un Excel con todos los registros del mes actual y devuelve el buffer."""
    hoy = datetime.now()
    inicio_mes = hoy.replace(day=1).strftime("%Y-%m-%d")
    fin_mes = (hoy.replace(day=28) + timedelta(days=4)).replace(day=1) - timedelta(days=1)
    fin_mes = fin_mes.strftime("%Y-%m-%d")

    conn = sqlite3.connect(ARCHIVO_DB)
    query = f"SELECT * FROM {TABLA} WHERE DATE(fecha) BETWEEN ? AND ?"
    df = pd.read_sql_query(query, conn, params=(inicio_mes, fin_mes))
    conn.close()

    output = BytesIO()
    df.to_excel(output, index=False)
    output.seek(0)
    return output, inicio_mes, fin_mes

def generar_excel_mes_actual_resumido():
    """Genera un Excel con los registros del mes actual con columnas Fecha, Nombre y N° de empleado."""
    hoy = datetime.now()
    inicio_mes = hoy.replace(day=1).strftime("%Y-%m-%d")
    fin_mes = (hoy.replace(day=28) + timedelta(days=4)).replace(day=1) - timedelta(days=1)
    fin_mes = fin_mes.strftime("%Y-%m-%d")

    conn = sqlite3.connect(ARCHIVO_DB)
    query = f"""
        SELECT fecha, employeeName, employeeCode
        FROM {TABLA}
        WHERE DATE(fecha) BETWEEN ? AND ?
    """
    df = pd.read_sql_query(query, conn, params=(inicio_mes, fin_mes))
    conn.close()

    # Renombrar columnas para que aparezcan en español en el Excel
    df.rename(columns={
        "fecha": "Fecha",
        "employeeName": "Nombre",
        "employeeCode": "N° de empleado"
    }, inplace=True)

    output = BytesIO()
    df.to_excel(output, index=False)
    output.seek(0)
    return output, inicio_mes, fin_mes


def enviar_correo_mensual():
    """Genera el Excel del mes y lo envía por correo."""
    try:
        buffer, inicio, fin = generar_excel_mes_actual_resumido()

        asunto = f"Registro de usuarios - {inicio} a {fin}"
        cuerpo = f"Adjunto se envía el registro completo de usuarios del {inicio} al {fin}."

        msg = EmailMessage()
        msg["Subject"] = asunto
        msg["From"] = REMITENTE
        msg["To"] = DESTINATARIO
        msg.set_content(cuerpo)

        # Adjuntar el Excel
        msg.add_attachment(
            buffer.read(),
            maintype="application",
            subtype="vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            filename=f"registro_{inicio}_a_{fin}.xlsx"
        )

        with smtplib.SMTP(SMTP_SERVIDOR, SMTP_PUERTO) as smtp:
            smtp.send_message(msg)

        print("✅ Correo mensual enviado correctamente.")
    except Exception as e:
        print("❌ Error enviando correo mensual:", e)

    
def enviar_correo_todo():
    """Genera un Excel con todos los registros y lo envía por correo."""
    try:
        # Obtener todos los registros
        registros, columnas = obtener_datos_filtrado()
        df = pd.DataFrame(registros, columns=columnas)

        output = BytesIO()
        df.to_excel(output, index=False)
        output.seek(0)

        asunto = "Registro completo de usuarios - Todos los registros"
        cuerpo = "Adjunto se envía el registro completo de usuarios sin filtros."

        msg = EmailMessage()
        msg["Subject"] = asunto
        msg["From"] = REMITENTE
        msg["To"] = DESTINATARIO
        msg.set_content(cuerpo)

        msg.add_attachment(
            output.read(),
            maintype="application",
            subtype="vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            filename="registro_completo.xlsx"
        )

        with smtplib.SMTP(SMTP_SERVIDOR, SMTP_PUERTO) as smtp:
            smtp.send_message(msg)

        print("✅ Correo con todos los registros enviado correctamente.")
    except Exception as e:
        print("❌ Error enviando correo con todos los registros:", e)


# ---------------- PROGRAMADOR ----------------

def programar_envio_mensual():
    def loop_mensual():
        while True:
            now = datetime.now()
            if now.day == DIA_ENVIO and now.hour == HORA_ENVIO and now.minute == MINUTO_ENVIO:
                enviar_correo_mensual()
                time.sleep(60)  # Espera 1 minuto para no enviar varias veces
            time.sleep(10)  # Revisar cada 10 segundos
    threading.Thread(target=loop_mensual, daemon=True).start()

# Lanzar en un hilo separado al iniciar Flask
threading.Thread(target=programar_envio_mensual, daemon=True).start()


# --------------- ENVIO MANUAL ----------------

@app.route("/enviar_correo", methods=["POST"])
def enviar_correo_manual():
    try:
        enviar_correo_mensual()
        return "✅ Correo enviado correctamente."
    except Exception as e:
        return f"❌ Error enviando correo: {e}"
    
@app.route("/enviar_todo", methods=["POST"])
def enviar_todo():
    try:
        enviar_correo_todo()
        return "✅ Correo con todos los registros enviado correctamente."
    except Exception as e:
        return f"❌ Error enviando correo: {e}"





# ----------------- CSS pseudo-bootstrap -----------------
CSS_BASE = """
<style>
body { font-family: Arial, sans-serif; background: #f5f5f5; margin:0; padding:0; }
.container { max-width: 1200px; margin: auto; padding: 20px; }
.bg-light { background: #f5f5f5; }
.bg-primary { background: #007bff !important; }
.bg-info { background: #17a2b8 !important; }
.text-white { color: white !important; }
.p-3 { padding: 1rem; }
.py-4 { padding-top: 1.5rem; padding-bottom: 1.5rem; }
.rounded { border-radius: .5rem; }
.my-3 { margin-top: 1rem; margin-bottom: 1rem; }
.mb-3 { margin-bottom: 1rem; }
.btn { padding: .5rem 1rem; border: none; border-radius: .3rem; cursor: pointer; }
.btn-primary { background: #007bff; color: white; }
.btn-secondary { background: #6c757d; color: white; }
.btn-info { background: #17a2b8; color: white; }
.btn-success { background: #28a745; color: white; }
.form-label { font-weight: bold; display: block; margin-bottom: .3rem; }
.form-control, .form-select { width: 100%; padding: .4rem; border: 1px solid #ccc; border-radius: .3rem; }
.row { display: flex; flex-wrap: wrap; gap: 1rem; }
.col-md-3 { flex: 1 1 calc(25% - 1rem); min-width: 200px; }
.col-12 { flex: 1 1 100%; }
.table-responsive { overflow-x: auto; }
.table { width: 100%; border-collapse: collapse; margin-top: 1rem; }
.table th, .table td { border: 1px solid #ccc; padding: .5rem; text-align: left; }
.table-striped tbody tr:nth-child(odd) { background: #f9f9f9; }
.table-bordered th, .table-bordered td { border: 1px solid #ddd; }
.table-light { background: #f1f1f1; }
</style>
"""

# ----------------- HTML GENERAL -----------------
HTML_GENERAL = """
<!DOCTYPE html>
<html lang="es">
<head>
<meta charset="UTF-8">
<title>Registro de usuarios</title>
""" + CSS_BASE + """
</head>
<body class="bg-light">
<div class="container py-4">
    <h1 class="bg-primary text-white p-3 rounded">Registro completo de usuarios</h1>

    <form method="post" class="my-3" style="display:flex; gap:10px;">
        <button type="submit" formaction="/enviar_correo" class="btn btn-info">Enviar correo mensual ahora</button>
        <button type="submit" formaction="/enviar_todo" class="btn btn-success">Enviar todos los registros por correo</button>
    </form>




    <form method="get" class="row my-3">
        <div class="col-md-3">
            <label class="form-label">Fecha desde:</label>
            <input type="date" class="form-control" name="fecha_desde" value="{{ fecha_desde }}">
        </div>
        <div class="col-md-3">
            <label class="form-label">Fecha hasta:</label>
            <input type="date" class="form-control" name="fecha_hasta" value="{{ fecha_hasta }}">
        </div>
        <div class="col-md-3">
            <label class="form-label">Nombre:</label>
            <select class="form-select" name="employeeName">
                <option value="">Todos</option>
                {% for name in nombres %}
                <option value="{{ name }}" {% if name==employeeName %}selected{% endif %}>{{ name }}</option>
                {% endfor %}
            </select>
        </div>
        <div class="col-md-3">
            <label class="form-label">N° de empleado:</label>
            <select class="form-select" name="employeeCode">
                <option value="">Todos</option>
                {% for code in codigos %}
                <option value="{{ code }}" {% if code==employeeCode %}selected{% endif %}>{{ code }}</option>
                {% endfor %}
            </select>
        </div>
        <div class="col-12">
            <button type="submit" class="btn btn-primary">Filtrar</button>
            <button type="submit" name="reset" value="1" class="btn btn-secondary">Mostrar todo</button>
        </div>
    </form>

    <form method="get" class="mb-3">
        <input type="hidden" name="fecha_desde" value="{{ fecha_desde }}">
        <input type="hidden" name="fecha_hasta" value="{{ fecha_hasta }}">
        <input type="hidden" name="employeeName" value="{{ employeeName }}">
        <input type="hidden" name="employeeCode" value="{{ employeeCode }}">
        <button type="submit" name="download" value="1" class="btn btn-success">Descargar Excel</button>
    </form>

    <div class="table-responsive">
        <table class="table table-striped table-bordered">
            <thead class="table-light">
                <tr>
                {% for col in columnas %}
                    <th>{{ col }}</th>
                {% endfor %}
                </tr>
            </thead>
            <tbody>
            {% for reg in registros %}
                <tr>
                {% for val in reg %}
                    <td>{{ val }}</td>
                {% endfor %}
                </tr>
            {% endfor %}
            </tbody>
        </table>
    </div>
</div>
</body>
</html>
"""

# ----------------- HTML VISUALIZADOR -----------------
HTML_VISUALIZADOR = """
<!DOCTYPE html>
<html lang="es">
<head>
<meta charset="UTF-8">
<title>Visualizador de usuarios</title>
""" + CSS_BASE + """
</head>
<body class="bg-light">
<div class="container py-4">
    <h1 class="bg-info text-white p-3 rounded">Visualizador de usuarios</h1>

    <form method="get" class="row my-3">
        <div class="col-md-3">
            <label class="form-label">Fecha desde:</label>
            <input type="date" class="form-control" name="fecha_desde" value="{{ fecha_desde }}">
        </div>
        <div class="col-md-3">
            <label class="form-label">Fecha hasta:</label>
            <input type="date" class="form-control" name="fecha_hasta" value="{{ fecha_hasta }}">
        </div>
        <div class="col-md-3">
            <label class="form-label">Nombre:</label>
            <select class="form-select" name="employeeName">
                <option value="">Todos</option>
                {% for name in nombres %}
                <option value="{{ name }}" {% if name==employeeName %}selected{% endif %}>{{ name }}</option>
                {% endfor %}
            </select>
        </div>
        <div class="col-md-3">
            <label class="form-label">N° de empleado:</label>
            <select class="form-select" name="employeeCode">
                <option value="">Todos</option>
                {% for code in codigos %}
                <option value="{{ code }}" {% if code==employeeCode %}selected{% endif %}>{{ code }}</option>
                {% endfor %}
            </select>
        </div>
        <div class="col-12">
            <button type="submit" class="btn btn-info">Filtrar</button>
            <button type="submit" name="reset" value="1" class="btn btn-secondary">Mostrar todo</button>
        </div>
    </form>

    <form method="get" class="mb-3">
        <input type="hidden" name="fecha_desde" value="{{ fecha_desde }}">
        <input type="hidden" name="fecha_hasta" value="{{ fecha_hasta }}">
        <input type="hidden" name="employeeName" value="{{ employeeName }}">
        <input type="hidden" name="employeeCode" value="{{ employeeCode }}">
        <button type="submit" name="download" value="1" class="btn btn-success">Descargar Excel</button>
    </form>

    <div class="table-responsive">
        <table class="table table-striped table-bordered">
            <thead class="table-light">
                <tr>
                    <th>Fecha</th>
                    <th>Nombre</th>
                    <th>N° de empleado</th>
                </tr>
            </thead>
            <tbody>
            {% for reg in registros %}
                <tr>
                    <td>{{ reg[0] }}</td>
                    <td>{{ reg[1] }}</td>
                    <td>{{ reg[2] }}</td>
                </tr>
            {% endfor %}
            </tbody>
        </table>
    </div>
</div>
</body>
</html>
"""

# ----------------- FUNCIONES -----------------
def obtener_valores_unicos(columna):
    conn = sqlite3.connect(ARCHIVO_DB)
    cursor = conn.cursor()
    try:
        cursor.execute(f"SELECT DISTINCT {columna} FROM {TABLA} WHERE {columna} IS NOT NULL")
        valores = [row[0] for row in cursor.fetchall()]
    except sqlite3.OperationalError:
        valores = []
    conn.close()
    return valores

def obtener_datos_filtrado(fecha_desde=None, fecha_hasta=None, employeeName=None, employeeCode=None, columnas=None):
    conn = sqlite3.connect(ARCHIVO_DB)
    cursor = conn.cursor()

    if columnas is None:
        cursor.execute(f"PRAGMA table_info({TABLA})")
        columnas = [col[1] for col in cursor.fetchall()]

    query = f"SELECT {', '.join(columnas)} FROM {TABLA} WHERE 1=1"
    params = []

    if fecha_desde:
        query += " AND DATE(fecha) >= ?"
        params.append(fecha_desde)
    if fecha_hasta:
        query += " AND DATE(fecha) <= ?"
        params.append(fecha_hasta)
    if "employeeName" in columnas and employeeName:
        query += " AND employeeName = ?"
        params.append(employeeName)
    if "employeeCode" in columnas and employeeCode:
        query += " AND employeeCode = ?"
        params.append(employeeCode)

    cursor.execute(query, tuple(params))
    registros = cursor.fetchall()
    conn.close()
    return registros, columnas

# ----------------- RUTAS -----------------
@app.route("/", methods=["GET"])
def index():
    if request.args.get("reset"):
        fecha_desde = fecha_hasta = employeeName = employeeCode = ""
    else:
        fecha_desde = request.args.get("fecha_desde", "")
        fecha_hasta = request.args.get("fecha_hasta", "")
        employeeName = request.args.get("employeeName", "")
        employeeCode = request.args.get("employeeCode", "")

    registros, columnas = obtener_datos_filtrado(
        fecha_desde=fecha_desde or None,
        fecha_hasta=fecha_hasta or None,
        employeeName=employeeName or None,
        employeeCode=employeeCode or None,
        columnas=None
    )

    if request.args.get("download"):
        df = pd.DataFrame(registros, columns=columnas)
        output = BytesIO()
        df.to_excel(output, index=False)
        output.seek(0)
        return send_file(output, download_name="registro_completo.xlsx", as_attachment=True)

    nombres = obtener_valores_unicos("employeeName")
    codigos = obtener_valores_unicos("employeeCode")

    return render_template_string(
        HTML_GENERAL,
        registros=registros,
        columnas=columnas,
        fecha_desde=fecha_desde,
        fecha_hasta=fecha_hasta,
        employeeName=employeeName,
        employeeCode=employeeCode,
        nombres=nombres,
        codigos=codigos
    )

@app.route("/visualizador", methods=["GET"])
def visualizador():
    if request.args.get("reset"):
        fecha_desde = fecha_hasta = employeeName = employeeCode = ""
    else:
        fecha_desde = request.args.get("fecha_desde", "")
        fecha_hasta = request.args.get("fecha_hasta", "")
        employeeName = request.args.get("employeeName", "")
        employeeCode = request.args.get("employeeCode", "")

    columnas = ["fecha", "employeeName", "employeeCode"]
    registros, _ = obtener_datos_filtrado(
        fecha_desde=fecha_desde or None,
        fecha_hasta=fecha_hasta or None,
        employeeName=employeeName or None,
        employeeCode=employeeCode or None,
        columnas=columnas
    )

    if request.args.get("download"):
        df = pd.DataFrame(registros, columns=["Fecha", "Nombre", "N° de empleado"])
        output = BytesIO()
        df.to_excel(output, index=False)
        output.seek(0)
        return send_file(output, download_name="visualizador.xlsx", as_attachment=True)

    nombres = obtener_valores_unicos("employeeName")
    codigos = obtener_valores_unicos("employeeCode")

    return render_template_string(
        HTML_VISUALIZADOR,
        registros=registros,
        fecha_desde=fecha_desde,
        fecha_hasta=fecha_hasta,
        employeeName=employeeName,
        employeeCode=employeeCode,
        nombres=nombres,
        codigos=codigos
    )


# ---------------- Función para notificación tipo toast ----------------
def mostrar_toast(titulo, mensaje, duracion=5):
    """
    Muestra un toast de Windows en la esquina inferior derecha que se va solo.
    titulo: str, título del toast
    mensaje: str, mensaje del toast
    duracion: int, segundos que dura
    """
    def _toast():
        class NOTIFYICONDATA(ctypes.Structure):
            _fields_ = [
                ("cbSize", ctypes.c_uint),
                ("hWnd", ctypes.c_void_p),
                ("uID", ctypes.c_uint),
                ("uFlags", ctypes.c_uint),
                ("uCallbackMessage", ctypes.c_uint),
                ("hIcon", ctypes.c_void_p),
                ("szTip", ctypes.c_wchar * 128),
                ("dwState", ctypes.c_uint),
                ("dwStateMask", ctypes.c_uint),
                ("szInfo", ctypes.c_wchar * 256),
                ("uTimeoutOrVersion", ctypes.c_uint),
                ("szInfoTitle", ctypes.c_wchar * 64),
                ("dwInfoFlags", ctypes.c_uint),
                ("guidItem", ctypes.c_byte * 16),
                ("hBalloonIcon", ctypes.c_void_p)
            ]

        NIF_INFO = 0x10
        NIIF_INFO = 0x1

        nid = NOTIFYICONDATA()
        nid.cbSize = ctypes.sizeof(nid)
        nid.hWnd = 0
        nid.uID = 0
        nid.uFlags = NIF_INFO
        nid.szInfo = mensaje
        nid.szInfoTitle = titulo
        nid.dwInfoFlags = NIIF_INFO
        nid.uTimeoutOrVersion = duracion * 1000  # milisegundos

        # Mostrar el toast
        ctypes.windll.shell32.Shell_NotifyIconW(0x0, ctypes.byref(nid))

    threading.Thread(target=_toast, daemon=True).start()


# ---------------- Función para obtener IP ----------------
def obtener_ip_local():
    """Devuelve la IP local de la máquina."""
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("8.8.8.8", 80))
        ip = s.getsockname()[0]
        s.close()
        return ip
    except:
        return "127.0.0.1"


# ----------------- SERVIDOR -----------------
if __name__ == "__main__":
    ip = obtener_ip_local()
    puerto = 5000

    # Mostrar notificación tipo toast
    mostrar_toast("Servidor Flask iniciado", f"Está corriendo en http://{ip}:{puerto}", duracion=5)

    app.run(host="0.0.0.0", port=puerto, debug=False)

