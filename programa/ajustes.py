# -*- coding: utf-8 -*-
"""
ajustes.py - Lee config.py y completa las claves que falten.

Regla: si config.py no define una clave, se usa el valor que el programa
tenia fijo antes (comportamiento de Viva Papeleria). Asi, al actualizar el
codigo en una PC con un config.py viejo, todo sigue funcionando igual.
Los negocios nuevos reciben un config.py completo desde configurar.py.

NO editar este archivo para configurar un negocio: editar config.py.
"""
import os
import sys

_DIR = os.path.dirname(os.path.abspath(__file__))
if _DIR not in sys.path:
    sys.path.insert(0, _DIR)

try:
    import config as _cfg
    CONFIG_ERROR = ''
except Exception as _e:          # config.py ausente o con error de sintaxis
    _cfg = None
    CONFIG_ERROR = str(_e)


def _get(nombre, defecto):
    return getattr(_cfg, nombre, defecto) if _cfg is not None else defecto


def hhmm_a_minutos(txt, defecto=0):
    """'14:00' -> 840.  Acepta tambien un entero de horas (15 -> 900)."""
    if isinstance(txt, (int, float)):
        return int(txt) * 60
    try:
        h, m = str(txt).strip().split(':')[:2]
        return int(h) * 60 + int(m)
    except Exception:
        return defecto


# ── Negocio ───────────────────────────────────────────────────────────────────
NOMBRE_NEGOCIO = _get('NOMBRE_NEGOCIO', 'Mi Negocio')
# Nombre corto: acceso directo del escritorio, trabajo de impresion, etc.
NOMBRE_CORTO = _get('NOMBRE_CORTO', NOMBRE_NEGOCIO.split(',')[0].strip().upper())

# ── Rutas ─────────────────────────────────────────────────────────────────────
RUTAS        = _get('RUTAS', {'CAJA': r'C:\Program Files (x86)\Pain\San'})
PATRONES_JRN = dict(_get('PATRONES_JRN', {}))
RUTA_CIERRES = _get('RUTA_CIERRES', r'C:\CierreCaja_Datos\Cierres')
RUTA_CFDI    = _get('RUTA_CFDI', '')
LOGO_EMPRESA = _get('LOGO_EMPRESA', '')

# ── Caja ──────────────────────────────────────────────────────────────────────
FONDO_INICIAL            = float(_get('FONDO_INICIAL', 2000.00))
BANCO_CUENTA_DEPOSITO    = _get('BANCO_CUENTA_DEPOSITO', '')
NOMBRE_IMPRESORA_TICKETS = _get('NOMBRE_IMPRESORA_TICKETS', '')

# ── Cortes Z / turnos ─────────────────────────────────────────────────────────
# 'dos'   = normalmente 2 cortes Z al dia (manana y tarde).  Viva.
# 'unico' = normalmente 1 corte Z al dia; si un dia hay 2, se usa manana/tarde.
MODO_CORTES = str(_get('MODO_CORTES', 'dos')).strip().lower()
if MODO_CORTES not in ('dos', 'unico'):
    MODO_CORTES = 'dos'
# Un corte Z hecho ANTES de esta hora se considera del turno manana.
HORA_LIMITE_MANANA = _get('HORA_LIMITE_MANANA', '15:00')
HORA_LIMITE_MANANA_MIN = hhmm_a_minutos(HORA_LIMITE_MANANA, 15 * 60)
# Hora que separa manana/tarde en los reportes de ventas por ticket.
HORA_CORTE_TURNOS = _get('HORA_CORTE_TURNOS', '14:00')
HORA_CORTE_TURNOS_MIN = hhmm_a_minutos(HORA_CORTE_TURNOS, 14 * 60)

TEXTO_TURNO_UNICO = _get(
    'TEXTO_TURNO_UNICO',
    'un solo corte Z en el dia - cierre completo' if MODO_CORTES == 'unico'
    else 'domingo / dia festivo - cierre completo del dia')

# ── Contadores de impresoras / copiadoras (lectura SNMP) ─────────────────────
# Lista vacia [] = no se muestra la seccion.  'campo' y 'hist' NO se deben
# cambiar una vez en uso (son las claves guardadas en los JSON e historial).
_IMPRESORAS_VIVA = [
    {'campo': 'copiadora_fin', 'hist': 'kyocera', 'nombre': 'Kyocera TASKalfa',
     'corto': 'Kyocera', 'ip': '192.168.1.245', 'control_copias': True},
    {'campo': 'brother_fin', 'hist': 'brother', 'nombre': 'Brother MFC-4500DW',
     'corto': 'Brother', 'ip': '192.168.1.117', 'control_copias': False},
    {'campo': 'epson_fin', 'hist': 'epson', 'nombre': 'Epson L6270',
     'corto': 'Epson', 'ip': '192.168.1.116', 'control_copias': False},
]


def _normalizar_impresoras(lista):
    out = []
    for i, imp in enumerate(list(lista or [])[:6]):
        if not isinstance(imp, dict):
            continue
        campo = imp.get('campo') or f'imp{i + 1}_fin'
        d = {
            'campo': campo,
            'campo_ayer': imp.get('campo_ayer') or
                          (campo[:-4] if campo.endswith('_fin') else campo) + '_ayer',
            'hist': imp.get('hist') or campo.replace('_fin', ''),
            'nombre': imp.get('nombre') or campo,
            'ip': str(imp.get('ip', '')).strip(),
            'control_copias': bool(imp.get('control_copias', False)),
        }
        d['corto'] = imp.get('corto') or d['nombre'].split()[0]
        out.append(d)
    return out


IMPRESORAS_CONTADOR = _normalizar_impresoras(
    _get('IMPRESORAS_CONTADOR', _IMPRESORAS_VIVA))

# Departamento de copias en el corte Z (para el control de copias cobradas)
DEPTO_COPIAS_NOMBRE = str(_get('DEPTO_COPIAS_NOMBRE', 'COPIAS')).upper()
DEPTO_COPIAS_NUM    = str(_get('DEPTO_COPIAS_NUM', '12'))

# ── Textos del PDF ────────────────────────────────────────────────────────────
TITULO_PM_PDF = _get('TITULO_PM_PDF',
                     'FACTURAS PM EN EFECTIVO (incluir en sobre depósito)')
# Pie del PDF.  {fecha} y {negocio} se reemplazan.
TEXTO_PIE_PDF = _get('TEXTO_PIE_PDF', 'Generado: {fecha}  -  {negocio}')

# Palabras de los renglones de encabezado del ticket de este negocio (nombre,
# calle, telefono) para que no se lean como articulos. Opcional.
PALABRAS_ENCABEZADO_TICKET = list(_get('PALABRAS_ENCABEZADO_TICKET', []))

# ── Avisos ────────────────────────────────────────────────────────────────────
TELEGRAM_TOKEN   = _get('TELEGRAM_TOKEN', '')
TELEGRAM_CHAT_ID = _get('TELEGRAM_CHAT_ID', '')

EMAIL_REMITENTE = _get('EMAIL_REMITENTE', '')
EMAIL_PASSWORD  = _get('EMAIL_PASSWORD', '')
EMAIL_DESTINO   = _get('EMAIL_DESTINO', '')
EMAIL_SMTP_HOST = _get('EMAIL_SMTP_HOST', 'smtp.gmail.com')
EMAIL_SMTP_PORT = int(_get('EMAIL_SMTP_PORT', 587))

# ── Actualizaciones ──────────────────────────────────────────────────────────
REPO_GITHUB = _get('REPO_GITHUB', 'camarena18-prog/cierre-caja-san')
RAMA_GITHUB = _get('RAMA_GITHUB', 'main')
# True = al abrir, si hay version nueva se descarga e instala sola (se usa
# la proxima vez que se abra).  False = solo avisa con un boton.
ACTUALIZACION_AUTOMATICA = bool(_get('ACTUALIZACION_AUTOMATICA', True))
