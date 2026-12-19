# ============================================================
#  CONFIGURACIÓN DEL NEGOCIO — Cierre de Caja (Japain SAN)
#
#  Este archivo es la PLANTILLA. El instalador (CONFIGURAR.bat) la copia
#  como config.py y llena los datos del negocio.
#  config.py NUNCA se sube a GitHub ni lo toca el actualizador.
# ============================================================

# ── Negocio ─────────────────────────────────────────────────
NOMBRE_NEGOCIO = "Mi Negocio"
NOMBRE_CORTO = "MI NEGOCIO"          # acceso directo y ticket

# ── Carpetas de Japain SAN con los archivos .jrn ────────────
# CAJA es la terminal donde se hace el corte Z (archivos j0101*.jrn).
# MOSTRADOR1 / MOSTRADOR2 son opcionales (otras terminales en red).
RUTAS = {
    "CAJA": r"C:\Program Files (x86)\Pain\San",
}
# Patrón de archivo por terminal (tienda 01, POS 01 = j0101*.jrn)
PATRONES_JRN = {
    "CAJA": "j0101*.jrn",
    "MOSTRADOR1": "j0102*.jrn",
    "MOSTRADOR2": "j0103*.jrn",
}

# Carpeta donde SAN guarda los XML timbrados ("" = buscar sola)
RUTA_CFDI = ""

# Dónde se guardan los PDF y JSON de cierre (fuera de la carpeta del programa)
RUTA_CIERRES = r"C:\CierreCaja_Datos\Cierres"

# ── Caja ─────────────────────────────────────────────────────
FONDO_INICIAL = 2000.0
BANCO_CUENTA_DEPOSITO = ""           # ej. "BANORTE 0123456789" (sale en el ticket)
NOMBRE_IMPRESORA_TICKETS = ""        # nombre exacto en Windows (Dispositivos e impresoras)

# ── Cortes Z ─────────────────────────────────────────────────
# "unico" = normalmente 1 corte Z al día (si un día hay 2: MAÑANA y TARDE)
# "dos"   = normalmente 2 cortes Z (mañana y tarde)
MODO_CORTES = "unico"
# Un corte Z hecho antes de esta hora se toma como turno MAÑANA (modo "dos")
HORA_LIMITE_MANANA = "15:00"
# Hora que separa mañana y tarde en reportes de ventas por ticket
HORA_CORTE_TURNOS = "14:00"

# ── Contadores de copiadoras / impresoras por red (SNMP) ────
# [] = no se usa.  Ejemplo:
# IMPRESORAS_CONTADOR = [
#     {"campo": "copiadora_fin", "hist": "kyocera", "nombre": "Kyocera TASKalfa",
#      "corto": "Kyocera", "ip": "192.168.1.245", "control_copias": True},
# ]
# "campo" y "hist" no se cambian una vez en uso (son claves del historial).
IMPRESORAS_CONTADOR = []
# Departamento de copias en el corte Z (control de copias cobradas)
DEPTO_COPIAS_NOMBRE = "COPIAS"
DEPTO_COPIAS_NUM = "12"

# ── Textos ───────────────────────────────────────────────────
TITULO_PM_PDF = "FACTURAS PM EN EFECTIVO (incluir en sobre depósito)"
TEXTO_PIE_PDF = "Generado: {fecha}  -  {negocio}"
LOGO_EMPRESA = ""                    # ruta a un .png (opcional)
# Palabras del encabezado del ticket (nombre del negocio, calle) para que
# no se confundan con artículos. Opcional.
PALABRAS_ENCABEZADO_TICKET = []

# ── Telegram (usar CONFIGURAR_TELEGRAM.bat) ──────────────────
TELEGRAM_TOKEN = ""
TELEGRAM_CHAT_ID = []

# ── Correo (opcional) ────────────────────────────────────────
# Gmail: usar "contraseña de aplicación", no la contraseña normal.
EMAIL_REMITENTE = ""
EMAIL_PASSWORD = ""
EMAIL_DESTINO = ""
EMAIL_SMTP_HOST = "smtp.gmail.com"   # Outlook/Hotmail: smtp-mail.outlook.com
EMAIL_SMTP_PORT = 587

# ── Actualizaciones ──────────────────────────────────────────
REPO_GITHUB = "camarena18-prog/cierre-caja-san"
RAMA_GITHUB = "main"
ACTUALIZACION_AUTOMATICA = True
