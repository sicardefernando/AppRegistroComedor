import tkinter as tk
import sqlite3
from datetime import datetime
import cv2
from pyzbar.pyzbar import decode
import numpy as np
import time
import threading
from PIL import Image, ImageTk
import json
import base64
import os
import sys

# Cargar configuración desde JSON
with open("config.json", "r", encoding="utf-8") as f:
    config = json.load(f)

ARCHIVO_DB = config["ARCHIVO_DB"]
TABLA = config["TABLA"]
CLAVE_ADMIN = config["CLAVE_ADMIN"]
FRAMES_SIN_MOVIMIENTO = config["FRAMES_SIN_MOVIMIENTO"]

# ---------------- VARIABLES GLOBALES ----------------
camera_index = 0
available_cameras = []
latest_frame = None
frame_lock = threading.Lock()
camera_thread = None
switch_camera_req = threading.Event()
stop_camera_req = threading.Event()
zoom_levels = [1, 1.5, 2, 2.5]
foco_manual = 128
current_zoom_index = config.get("ULTIMO_ZOOM_INDEX", 0)
if current_zoom_index >= len(zoom_levels):
    current_zoom_index = 0

# ---------------- DETECCIÓN DE MOVIMIENTO ----------------
movimiento_detectado = True
frame_sin_movimiento = 0
umbral_sin_movimiento = FRAMES_SIN_MOVIMIENTO  # ~30 frames sin movimiento (~1 seg)


def mostrar_pantalla_negra():
    if not hasattr(root, "pantalla_negra"):
        root.pantalla_negra = tk.Label(root, bg="black")
        root.pantalla_negra.place(x=0, y=0, relwidth=1, relheight=1)
    root.pantalla_negra.lift()

def ocultar_pantalla_negra():
    if hasattr(root, "pantalla_negra"):
        root.pantalla_negra.destroy()
        del root.pantalla_negra


# ---------------- BASE DE DATOS ----------------
def inicializar_bd():
    conn = sqlite3.connect(ARCHIVO_DB)
    cursor = conn.cursor()
    cursor.execute(f"""
        CREATE TABLE IF NOT EXISTS {TABLA} (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            fecha TEXT NOT NULL
        )
    """)
    conn.commit()
    conn.close()

def obtener_columnas():
    conn = sqlite3.connect(ARCHIVO_DB)
    cursor = conn.cursor()
    cursor.execute(f"PRAGMA table_info({TABLA})")
    columnas = [col[1] for col in cursor.fetchall()]
    conn.close()
    return columnas

def agregar_columnas_nuevas(keys):
    columnas_actuales = obtener_columnas()
    conn = sqlite3.connect(ARCHIVO_DB)
    cursor = conn.cursor()
    for key in keys:
        if key not in columnas_actuales:
            cursor.execute(f"ALTER TABLE {TABLA} ADD COLUMN '{key}' TEXT")
    conn.commit()
    conn.close()

def guardar_en_sqlite(data_dict):
    data_dict['fecha'] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    agregar_columnas_nuevas(data_dict.keys())
    columnas = ', '.join(f"'{k}'" for k in data_dict.keys())
    placeholders = ', '.join('?' for _ in data_dict)
    valores = list(data_dict.values())
    conn = sqlite3.connect(ARCHIVO_DB)
    cursor = conn.cursor()
    cursor.execute(f"INSERT INTO {TABLA} ({columnas}) VALUES ({placeholders})", valores)
    conn.commit()
    conn.close()
    actualizar_lista_ultimos()

def obtener_ultimos():
    conn = sqlite3.connect(ARCHIVO_DB)
    cursor = conn.cursor()
    cursor.execute(f"SELECT * FROM {TABLA} ORDER BY id DESC LIMIT 5")
    registros = cursor.fetchall()
    columnas = [col[1] for col in cursor.execute(f"PRAGMA table_info({TABLA})")]
    conn.close()
    return registros, columnas

def actualizar_lista_ultimos():
    registros, columnas = obtener_ultimos()
    lista_ultimos.delete(0, tk.END)
    for reg in registros:
        reg_items = dict(zip(columnas, reg))
        if "employeeName" in reg_items and reg_items["employeeName"]:
            display = f"{reg_items['employeeName']} - {reg_items['fecha']}"
        else:
            display = f"ID {reg_items['id']} - {reg_items['fecha']}"
        lista_ultimos.insert(tk.END, display)

# ---------------- NOTIFICACIÓN ----------------
def mostrar_notificacion_temporal(texto, duracion=2000, bg="lightgreen", fondo=False):
    if fondo:
        color_original = root.cget("bg")
        root.config(bg=bg)
        root.after(duracion, lambda: root.config(bg=color_original))
    notif = tk.Label(root, text=texto, bg=bg, font=("Arial", 16), bd=2, relief="solid")
    notif.update_idletasks()
    ancho = notif.winfo_reqwidth()
    alto = notif.winfo_reqheight()
    w_root = root.winfo_width()
    h_root = root.winfo_height()
    notif.place(x=(w_root-ancho)//2, y=(h_root-alto)//2)
    root.after(duracion, notif.destroy)

# ---------------- CONTROL DE CIERRE ----------------
def pedir_clave_admin(cerrar_app=True, callback=None):
    top = tk.Toplevel(root)
    top.title("Autenticación")
    top.geometry("300x150+600+300")
    top.transient(root)
    top.grab_set()
    top.attributes("-topmost", True)
    tk.Label(top, text="Ingrese clave de administrador:", font=("Arial", 12)).pack(pady=10)
    clave_entry = tk.Entry(top, show="*", font=("Arial", 12))
    clave_entry.pack(pady=5)
    clave_entry.focus()
    mensaje = tk.Label(top, text="", fg="red", font=("Arial", 10))
    mensaje.pack()
    def validar(_event=None):
        valor = clave_entry.get().strip()
        if valor == CLAVE_ADMIN:
            top.destroy()
            if cerrar_app:
                cerrar_aplicacion()
            elif callback:
                callback()
        else:
            mensaje.config(text="❌ Clave incorrecta")
            clave_entry.delete(0, tk.END)
    tk.Button(top, text="Aceptar", command=validar, font=("Arial", 12)).pack(pady=10)
    clave_entry.bind("<Return>", validar)

def cerrar_aplicacion():
    stop_camera_req.set()
    if camera_thread and camera_thread.is_alive():
        camera_thread.join(timeout=1.0)
    root.destroy()
    os._exit(0)

# ---------------- UTIL CAMARAS ----------------
def escanear_camaras(max_idx=8):
    disponibles = []
    actuales = {camera_index}
    for i in range(max_idx):
        if i in actuales:
            disponibles.append(i)
            continue
        test = cv2.VideoCapture(i, cv2.CAP_DSHOW)
        ok, _ = test.read()
        test.release()
        if ok:
            disponibles.append(i)
    # evitar duplicados
    vistos = set()
    ordenados = []
    for i in disponibles:
        if i not in vistos:
            ordenados.append(i)
            vistos.add(i)
    return ordenados

def ciclo_camara():
    global camera_index, available_cameras
    available_cameras = escanear_camaras()
    if not available_cameras:
        mostrar_notificacion_temporal("❌ No hay cámaras disponibles", bg="tomato")
        return
    if camera_index not in available_cameras:
        camera_index = available_cameras[0]
    else:
        idx = available_cameras.index(camera_index)
        camera_index = available_cameras[(idx + 1) % len(available_cameras)]
    switch_camera_req.set()
    mostrar_notificacion_temporal(f"📷 Cámara cambiada a {camera_index}")

def seleccionar_camara():
    pedir_clave_admin(cerrar_app=False, callback=ciclo_camara)

def guardar_zoom_en_config():
    global config, current_zoom_index
    config["ULTIMO_ZOOM_INDEX"] = current_zoom_index
    with open("config.json", "w", encoding="utf-8") as f:
        json.dump(config, f, indent=4, ensure_ascii=False)

# ---------------- CONFIGURACIÓN DE CÁMARA ----------------
def abrir_config_camara():
    global available_cameras, camera_index
    available_cameras = escanear_camaras()
    top = tk.Toplevel(root)
    top.title("Configuración de Cámara")
    top.geometry("400x300+600+300")
    top.transient(root)
    top.grab_set()
    top.attributes("-topmost", True)

    tk.Label(top, text="Seleccionar cámara:", font=("Arial", 12)).pack(pady=5)
    cam_var = tk.IntVar(value=camera_index)
    tk.OptionMenu(top, cam_var, *available_cameras).pack()

    tk.Label(top, text="Zoom:", font=("Arial", 12)).pack(pady=10)
    zoom_var = tk.IntVar(value=current_zoom_index)
    tk.OptionMenu(top, zoom_var, *range(len(zoom_levels))).pack()

    tk.Label(top, text="Foco (0-255):", font=("Arial", 12)).pack(pady=10)
    foco_scale = tk.Scale(top, from_=0, to=255, orient=tk.HORIZONTAL)
    foco_scale.set(foco_manual)
    foco_scale.pack(pady=5, fill="x", padx=20)

    def aplicar_config():
        global current_zoom_index, foco_manual, camera_index
        current_zoom_index = zoom_var.get()
        foco_manual = foco_scale.get()
        camera_index = cam_var.get()
        guardar_zoom_en_config()
        
        # Forzar reapertura de la cámara para aplicar zoom/foco aunque no cambie cámara
        switch_camera_req.set()
        
        mostrar_notificacion_temporal("⚙ Configuración aplicada", 1500, "lightblue")
        top.destroy()


    tk.Button(top, text="Aplicar", font=("Arial", 12), command=aplicar_config).pack(pady=20)

# ---------------- HILO DE CÁMARA + DECODIFICACIÓN ----------------
def hilo_camara():
    global latest_frame, movimiento_detectado, frame_sin_movimiento
    cap = None
    abierto_en = None
    ultimo_dato = ""
    ultima_lectura = 0.0
    fail_count = 0
    tiempo_ultimo_evento = time.time()
    DURACION_PANTALLA = 5  # segundos que se mantiene encendida al detectar movimiento+cuadrado

    while not stop_camera_req.is_set():
        if cap is None or switch_camera_req.is_set() or abierto_en != camera_index:
            if cap is not None:
                try: cap.release()
                except: pass
            cap = cv2.VideoCapture(camera_index, cv2.CAP_DSHOW)
            abierto_en = camera_index
            cap.set(cv2.CAP_PROP_AUTOFOCUS, 0)
            cap.set(cv2.CAP_PROP_FOCUS, foco_manual)
            switch_camera_req.clear()
            time.sleep(0.2)

        if not cap or not cap.isOpened():
            time.sleep(0.2)
            continue

        ok, frame = cap.read()
        if not ok or frame is None:
            fail_count += 1
            if fail_count > 10:
                cap.release()
                cap = None
                fail_count = 0
            time.sleep(0.05)
            continue
        else:
            fail_count = 0

        # Procesamiento
        try:
            frame_proc = cv2.resize(frame, (320, 240))
            gray = cv2.cvtColor(frame_proc, cv2.COLOR_BGR2GRAY)
            blur = cv2.GaussianBlur(gray, (5, 5), 0)
            edges = cv2.Canny(blur, 30, 100)  # umbral más sensible
            contornos, _ = cv2.findContours(edges, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        except Exception as e:
            print("Error procesamiento contornos:", e)
            frame_proc = frame.copy()
            contornos = []

        hay_contorno_cuadrado = False
        movimiento_detectado_local = False

        h_scale = frame.shape[0] / frame_proc.shape[0]
        w_scale = frame.shape[1] / frame_proc.shape[1]

        # Detectar movimiento y cuadrados (solo para lógica, NO dibujar)
        for c in contornos:
            area = cv2.contourArea(c)
            if area < 150:
                continue
            movimiento_detectado_local = True
            c_scaled = (c * [w_scale, h_scale]).astype(int)
            rect = cv2.minAreaRect(c_scaled)
            ancho, alto = rect[1]
            if ancho < 15 or alto < 15:
                continue
            ratio = ancho / alto if ancho > alto else alto / ancho
            if 0.8 <= ratio <= 1.2:
                hay_contorno_cuadrado = True
                # <- NO dibujar contornos aquí

        # QR también cuenta como movimiento y se dibuja
        try:
            codigos = decode(frame_proc)
            if codigos:
                movimiento_detectado_local = True
        except Exception as e:
            codigos = []
            print("Error decodificación QR:", e)

        # Pantalla negra / encendida
        if movimiento_detectado_local and hay_contorno_cuadrado:
            tiempo_ultimo_evento = time.time()  # se detectó evento válido

        if time.time() - tiempo_ultimo_evento < DURACION_PANTALLA:
            root.after(0, ocultar_pantalla_negra)
            movimiento_detectado = True
            frame_sin_movimiento = 0
        else:
            root.after(0, mostrar_pantalla_negra)
            movimiento_detectado = False
            frame_sin_movimiento += 1

        # Dibujar solo QR leídos y procesar datos
        for codigo in codigos:
            try:
                dato = codigo.data.decode('utf-8').strip()
            except:
                dato = ""
            if dato:
                pts = np.array([[int(p.x * w_scale), int(p.y * h_scale)] for p in codigo.polygon], np.int32)
                cv2.polylines(frame, [pts], True, (0, 255, 0), 2)  # solo QR visible

                if dato != ultimo_dato or (time.time() - ultima_lectura) > 3.0:
                    ultimo_dato = dato
                    ultima_lectura = time.time()
                    if dato == CLAVE_ADMIN:
                        root.after(0, cerrar_aplicacion)
                        return
                    try:
                        decoded_bytes = base64.b64decode(dato)
                        decoded_str = decoded_bytes.decode('utf-8')
                        data_dict = json.loads(decoded_str)
                        if "employeeId" not in data_dict:
                            root.after(0, mostrar_notificacion_temporal, "❌ QR inválido: falta employeeId", 2000, "tomato", True)
                        else:
                            root.after(0, guardar_en_sqlite, data_dict)
                            root.after(0, mostrar_notificacion_temporal, "✅ Código guardado", 1500, "lightgreen", True)
                    except:
                        root.after(0, mostrar_notificacion_temporal, "❌ QR inválido", 2000, "tomato", True)

        with frame_lock:
            latest_frame = frame.copy()
        time.sleep(0.02)

    if cap is not None:
        try: cap.release()
        except: pass


# ---------------- UI: REFRESCO VIDEO ----------------
def refrescar_video():
    with frame_lock:
        frame = None if latest_frame is None else latest_frame.copy()
    if frame is not None:
        try:
            zoom = zoom_levels[current_zoom_index]
            if zoom > 1:
                h, w = frame.shape[:2]
                new_w, new_h = int(w / zoom), int(h / zoom)
                x1 = (w - new_w) // 2
                y1 = (h - new_h) // 2
                frame = frame[y1:y1+new_h, x1:x1+new_w]
            frame_resized = cv2.resize(frame, (320, 240))
            frame_rgb = cv2.cvtColor(frame_resized, cv2.COLOR_BGR2RGB)
            img = Image.fromarray(frame_rgb)
            imgtk = ImageTk.PhotoImage(image=img)
            lbl_video.imgtk = imgtk
            lbl_video.configure(image=imgtk)
        except Exception:
            pass
    root.after(30, refrescar_video)

# ---------------- INTERFAZ ----------------
def lanzar_app():
    global root, lista_ultimos, lbl_video, camera_thread, available_cameras
    inicializar_bd()
    available_cameras = escanear_camaras()
    root = tk.Tk()
    root.title("Registro de usuarios")
    root.attributes("-fullscreen", True)
    root.attributes("-topmost", True)
    root.protocol("WM_DELETE_WINDOW", lambda: None)
    root.bind("<Alt-F4>", lambda e: "break")
    root.bind_all("<Alt-KeyPress>", lambda e: "break")
    root.bind("<F12>", lambda e: pedir_clave_admin())
    root.bind("<F11>", lambda e: seleccionar_camara())
    root.bind("<F10>", lambda e: pedir_clave_admin(cerrar_app=False, callback=abrir_config_camara))
    tk.Label(root, text="Registro de usuarios", font=("Arial", 20), bg="lightblue", pady=10).pack(fill="x")
    tk.Label(root, text="Escanear QR", font=("Arial", 16), bg="white", pady=10).pack(fill="x")
    global lbl_video
    lbl_video = tk.Label(root)
    lbl_video.pack(pady=10)
    tk.Label(root, text="Últimos registros", font=("Arial", 16), bg="white", pady=5).pack()
    global lista_ultimos
    lista_ultimos = tk.Listbox(root, font=("Arial", 14), width=50, height=6)
    lista_ultimos.pack(pady=(0, 20))
    actualizar_lista_ultimos()
    stop_camera_req.clear()
    switch_camera_req.set()
    camera_thread = threading.Thread(target=hilo_camara, daemon=True)
    camera_thread.start()
    root.after(30, refrescar_video)
    try:
        root.mainloop()
    except Exception:
        relanzar()

def relanzar():
    python = sys.executable
    os.execl(python, python, *sys.argv)

if __name__ == "__main__":
    while True:
        try:
            lanzar_app()
        except Exception as e:
            print("Error detectado, reiniciando...", e)
            time.sleep(1)
            relanzar()