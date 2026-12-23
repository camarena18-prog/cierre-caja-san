#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
ticket_deposito.py
Imprime el ticket de depósito en la mini-impresora de tickets (Windows, RAW ESC/POS).

No requiere librerias: usa la API de Windows (ctypes). La impresora se toma
de NOMBRE_IMPRESORA_TICKETS en config.py (la misma en que imprime SAN).
"""
from __future__ import annotations
from datetime import datetime


def _linea(char='-', n=32):
    return (char * n) + '\n'


def construir_ticket(datos: dict) -> bytes:
    """
    Construye los bytes ESC/POS del ticket de depósito.

    datos esperados:
      negocio              str
      titulo_ticket        str  (opcional, def. 'TICKET DE DEPOSITO')
      fecha                str  (ej. '16/11/2026')
      cuenta_deposito      str  (ej. 'BBVA 0123456789')
      turnos               list de dicts: empleada, turno_label, a_sobre_entra
      total_tarjeta        float
      total_transferencia  float
      facturas_pm          list de dicts: folio, nombre_receptor, total
      total_pm_efectivo    float
      total_deposito       float
      elaboro              str  (nombre de quien generó)
    """
    ESC = b'\x1b'
    GS  = b'\x1d'

    def cmd(*bytes_list):
        return b''.join(bytes_list)

    CENTER   = ESC + b'\x61\x01'
    LEFT     = ESC + b'\x61\x00'
    BOLD_ON  = ESC + b'\x45\x01'
    BOLD_OFF = ESC + b'\x45\x00'
    BIG      = GS  + b'\x21\x11'   # 2x ancho + 2x alto
    NORMAL   = GS  + b'\x21\x00'
    CUT      = GS  + b'\x56\x41\x03'  # corte parcial

    def enc(s: str) -> bytes:
        return s.encode('cp850', errors='replace')

    negocio     = (datos.get('negocio') or 'CIERRE DE CAJA')[:28].upper()
    titulo      = datos.get('titulo_ticket', 'TICKET DE DEPOSITO').upper()
    fecha       = datos.get('fecha', '')
    cuenta      = datos.get('cuenta_deposito', 'BANCO XXXXXXXXXX').upper()
    turnos      = datos.get('turnos', [])
    tarjeta     = datos.get('total_tarjeta', 0.0)
    transferencia = datos.get('total_transferencia', 0.0)
    facturas_pm = datos.get('facturas_pm', [])
    total_pm    = datos.get('total_pm_efectivo', 0.0)
    total_dep   = datos.get('total_deposito', 0.0)
    elaboro     = datos.get('elaboro', '')
    # En una reimpresión se conserva la hora original y se marca el ticket
    hora_gen    = datos.get('generado') or datetime.now().strftime('%d/%m/%Y %H:%M')
    reimpresion = datos.get('reimpresion', '')

    t  = b''
    t += CENTER
    t += BOLD_ON
    t += enc(f'{negocio}\n')
    t += BOLD_OFF
    t += enc(f'{titulo}\n')
    if reimpresion:
        t += BOLD_ON
        t += enc('*** REIMPRESION ***\n')
        t += BOLD_OFF
    t += enc(_linea('='))

    # Fecha y elaboró
    t += LEFT
    t += enc(f'Fecha  : {fecha}\n')
    t += enc(f'Elaboro: {elaboro}\n')
    t += enc(_linea())

    # Cuenta de depósito
    t += BOLD_ON
    t += enc('DEPOSITAR EN:\n')
    t += enc(f'  {cuenta}\n')
    t += BOLD_OFF
    t += enc(_linea())

    # Efectivo por turno
    total_ef_turnos = 0.0
    if turnos:
        t += enc('EFECTIVO POR TURNO:\n')
        for tr in turnos:
            emp   = tr.get('empleada', '')[:16]
            turno = tr.get('turno_label', '')[:8]
            monto = tr.get('a_sobre_entra', 0.0)
            total_ef_turnos += monto
            linea = f'  {emp:<16} ${monto:>8,.2f}\n'
            t += enc(linea)
        t += enc(f'  {"SUBTOTAL EF":<16} ${total_ef_turnos:>8,.2f}\n')
        t += enc(_linea())

    # Facturas PM en efectivo
    if facturas_pm:
        t += enc('FACTURAS PM EN EFECTIVO:\n')
        for f in facturas_pm:
            folio  = f.get('folio', '')[:10]
            nombre = f.get('nombre_receptor', '')[:14]
            monto  = f.get('total', 0.0)
            linea  = f'  {folio:<10} {nombre:<14} ${monto:>8,.2f}\n'
            t += enc(linea)
        t += enc(f'  {"SUBTOTAL PM":<24} ${total_pm:>8,.2f}\n')
        t += enc(_linea())

    # Tarjeta / transferencia (anotación, va electrónica)
    if tarjeta > 0 or transferencia > 0:
        t += enc('PAGOS ELECTRONICOS (auto):\n')
        if tarjeta > 0:
            t += enc(f'  {"Tarjeta":<24} ${tarjeta:>8,.2f}\n')
        if transferencia > 0:
            t += enc(f'  {"Transferencia":<24} ${transferencia:>8,.2f}\n')
        t += enc(_linea())

    # Total a depositar (efectivo físico)
    t += enc(_linea('='))
    t += CENTER
    t += BOLD_ON
    t += enc('TOTAL A DEPOSITAR:\n')
    t += BIG
    t += enc(f'${total_dep:,.2f}\n')
    t += NORMAL
    t += BOLD_OFF
    t += enc(_linea('='))

    # Firma
    t += LEFT
    t += enc('\n')
    t += enc('Firma: ___________________________\n')
    t += enc('\n')
    t += enc(f'Generado: {hora_gen}\n')
    if reimpresion:
        t += enc(f'Reimpreso: {reimpresion}\n')
    t += enc('\n\n\n')
    t += CUT

    return t


def _imprimir_win_raw(ticket_bytes: bytes, nombre_impresora: str) -> tuple[bool, str]:
    """
    Envía bytes ESC/POS directo al spooler de Windows via ctypes.
    No requiere pywin32 ni python-escpos — solo la DLL winspool.drv
    que viene incluida en todas las versiones de Windows.
    """
    import ctypes
    import ctypes.wintypes as wt

    try:
        winspool = ctypes.WinDLL('winspool.drv')
    except (AttributeError, OSError) as _e:
        return False, f"No se pudo cargar winspool.drv: {_e}"

    # OpenPrinter
    hPrinter = wt.HANDLE(0)
    # Forzar errores de Windows visibles via GetLastError
    winspool.OpenPrinterW.restype  = wt.BOOL
    winspool.OpenPrinterW.argtypes = [wt.LPWSTR, ctypes.POINTER(wt.HANDLE), ctypes.c_void_p]
    if not winspool.OpenPrinterW(nombre_impresora, ctypes.byref(hPrinter), None):
        err = ctypes.get_last_error()
        return False, (
            f"No se pudo abrir la impresora '{nombre_impresora}' (error Win32: {err}).\n"
            f"Verifica el nombre exacto en:\n"
            f"  Panel de Control > Dispositivos e impresoras"
        )

    # DOC_INFO_1 — descriptor del trabajo de impresión
    class DOC_INFO_1(ctypes.Structure):
        _fields_ = [
            ('pDocName',    ctypes.c_wchar_p),
            ('pOutputFile', ctypes.c_wchar_p),
            ('pDatatype',   ctypes.c_wchar_p),
        ]

    di = DOC_INFO_1("Ticket Deposito - Cierre de Caja", None, "RAW")

    winspool.StartDocPrinterW.restype  = wt.DWORD
    winspool.StartDocPrinterW.argtypes = [wt.HANDLE, wt.DWORD, ctypes.POINTER(DOC_INFO_1)]
    job_id = winspool.StartDocPrinterW(hPrinter, 1, ctypes.byref(di))
    if not job_id:
        winspool.ClosePrinter(hPrinter)
        return False, "StartDocPrinter falló. La impresora puede estar sin papel o sin energía."

    winspool.StartPagePrinter.restype  = wt.BOOL
    winspool.StartPagePrinter.argtypes = [wt.HANDLE]
    if not winspool.StartPagePrinter(hPrinter):
        winspool.EndDocPrinter(hPrinter)
        winspool.ClosePrinter(hPrinter)
        return False, "StartPagePrinter falló."

    # Escribir bytes ESC/POS al spooler
    buf     = (ctypes.c_char * len(ticket_bytes)).from_buffer_copy(ticket_bytes)
    written = wt.DWORD(0)
    winspool.WritePrinter.restype  = wt.BOOL
    winspool.WritePrinter.argtypes = [wt.HANDLE, ctypes.c_void_p,
                                      wt.DWORD, ctypes.POINTER(wt.DWORD)]
    ok = winspool.WritePrinter(hPrinter, buf, len(ticket_bytes), ctypes.byref(written))

    winspool.EndPagePrinter(hPrinter)
    winspool.EndDocPrinter(hPrinter)
    winspool.ClosePrinter(hPrinter)

    if not ok or written.value == 0:
        return False, f"WritePrinter falló (bytes escritos: {written.value}/{len(ticket_bytes)})."
    return True, ''


def imprimir_ticket(datos: dict, nombre_impresora: str) -> tuple[bool, str]:
    """
    Genera e imprime el ticket de depósito.
    Usa Windows API (ctypes) directamente — no requiere pywin32.
    Retorna (True, '') si ok, o (False, msg_error).
    """
    import sys
    if sys.platform != 'win32':
        return False, "La impresión directa solo funciona en Windows."

    try:
        ticket_bytes = construir_ticket(datos)
    except Exception as e:
        return False, f"Error construyendo ticket: {e}"

    return _imprimir_win_raw(ticket_bytes, nombre_impresora)


def guardar_ticket_txt(datos: dict, ruta: str):
    """
    Guarda una versión de texto del ticket (para debug o respaldo).
    """
    ticket_bytes = construir_ticket(datos)
    # Decodificar cp850 para txt legible
    texto = ticket_bytes.decode('cp850', errors='replace')
    # Limpiar bytes de control ESC/POS
    import re
    texto = re.sub(r'[\x00-\x1f\x7f-\x9f]', '', texto)
    with open(ruta, 'w', encoding='utf-8') as f:
        f.write(texto)


# ── Demo ───────────────────────────────────────────────────────────────────────

if __name__ == '__main__':
    import sys, io
    if sys.platform == 'win32':
        sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8', errors='replace')

    datos_demo = {
        'negocio':          'Negocio de Prueba',
        'fecha':            '16/11/2026',
        'cuenta_deposito':  'BBVA 0123456789',
        'turnos': [
            {'empleada': 'CAJERA MANANA', 'turno_label': 'MANANA',
             'a_sobre_entra': 2846.56},
            {'empleada': 'CAJERA TARDE',  'turno_label': 'TARDE',
             'a_sobre_entra': 3417.50},
        ],
        'total_tarjeta':       1841.50,
        'total_transferencia': 0.0,
        'facturas_pm': [
            {'folio': 'F-0012', 'nombre_receptor': 'EMPRESA SA DE CV', 'total': 5000.0},
        ],
        'total_pm_efectivo': 5000.0,
        'total_deposito':    11264.06,
        'elaboro':           'CAJERA TARDE',
    }

    # Solo guardar txt en demo
    import os, tempfile
    salida = os.path.join(tempfile.gettempdir(), 'ticket_demo.txt')

    guardar_ticket_txt(datos_demo, salida)
    print(f'Ticket guardado como txt: {salida}')

    if sys.platform == 'win32':
        input('Enter para cerrar...')
