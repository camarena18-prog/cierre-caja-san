#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
CIERRE_CAJA.py
Programa de cierre de turno para negocios con Japain SAN.
(Originalmente hecho para Viva Papelería y Más.)

Uso: doble clic en ABRIR_CIERRE_CAJA.bat
Todos los datos del negocio van en config.py (ver config_ejemplo.py).

Genera:
  • PDF de cierre (igual a la hoja de papel)
  • Ticket de depósito en mini-impresora (turno tarde)
  • Mensaje por Telegram a la dueña
  • Correo a la auxiliar contable

No necesita instalar librerias: solo Python 3 (32 bits por Japain).
"""
import sys
import os
import io
import json
import threading
from datetime import date, datetime

# ── Fix encoding Windows ───────────────────────────────────────────────────────
if sys.platform == 'win32':
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8', errors='replace')
    sys.stderr = io.TextIOWrapper(sys.stderr.buffer, encoding='utf-8', errors='replace')

# ── Agregar carpeta del script al path ────────────────────────────────────────
_DIR = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, _DIR)

# ── Config ────────────────────────────────────────────────────────────────────
import ajustes
if ajustes.CONFIG_ERROR:
    import tkinter.messagebox as _mb
    _mb.showerror('Error de configuración',
                  f'No se pudo leer config.py:\n{ajustes.CONFIG_ERROR}\n\n'
                  'Ejecuta CONFIGURAR.bat para crearlo.')
    sys.exit(1)
from ajustes import (
    RUTAS, NOMBRE_NEGOCIO, NOMBRE_CORTO, TELEGRAM_TOKEN, TELEGRAM_CHAT_ID,
    FONDO_INICIAL, RUTA_CIERRES, RUTA_CFDI,
    BANCO_CUENTA_DEPOSITO, NOMBRE_IMPRESORA_TICKETS,
    EMAIL_REMITENTE, EMAIL_PASSWORD, EMAIL_DESTINO,
    EMAIL_SMTP_HOST, EMAIL_SMTP_PORT, LOGO_EMPRESA,
    MODO_CORTES, HORA_LIMITE_MANANA_MIN, TEXTO_TURNO_UNICO,
    IMPRESORAS_CONTADOR, DEPTO_COPIAS_NOMBRE, DEPTO_COPIAS_NUM,
)
import turnos as _turnos

import tkinter as tk
from tkinter import ttk, messagebox, scrolledtext

# ── Módulos propios ────────────────────────────────────────────────────────────
try:
    from lector_jrn import (cargar_tickets, agrupar_cortes_z_por_dia,
                             calcular_ventas)
except ImportError:
    cargar_tickets = agrupar_cortes_z_por_dia = calcular_ventas = None

try:
    from lector_cfdi import leer_facturas_del_dia
except ImportError:
    leer_facturas_del_dia = None

try:
    from generar_pdf_cierre import generar_pdf
except ImportError:
    generar_pdf = None

try:
    from ticket_deposito import imprimir_ticket, guardar_ticket_txt
except ImportError:
    imprimir_ticket = guardar_ticket_txt = None

try:
    from enviar_correo import enviar_cierre, construir_asunto, construir_cuerpo
except ImportError:
    enviar_cierre = construir_asunto = construir_cuerpo = None

try:
    from enviar_telegram import enviar_reporte
except ImportError:
    enviar_reporte = None

# ── Helpers ───────────────────────────────────────────────────────────────────

DIAS_ES = {
    'Monday': 'Lunes', 'Tuesday': 'Martes', 'Wednesday': 'Miércoles',
    'Thursday': 'Jueves', 'Friday': 'Viernes', 'Saturday': 'Sábado',
    'Sunday': 'Domingo',
}

def hoy_str():
    h = date.today()
    dia = DIAS_ES.get(h.strftime('%A'), h.strftime('%A'))
    return h, h.strftime('%d/%m/%Y'), dia

def ruta_json(turno_clave: str, fecha: date) -> str:
    os.makedirs(RUTA_CIERRES, exist_ok=True)
    return os.path.join(RUTA_CIERRES,
                        f'cierre_{fecha.strftime("%Y%m%d")}_{turno_clave}.json')

def guardar_json(datos: dict, ruta: str):
    with open(ruta, 'w', encoding='utf-8') as f:
        json.dump(datos, f, ensure_ascii=False, indent=2)

def cargar_json(ruta: str) -> dict | None:
    if not os.path.isfile(ruta):
        return None
    with open(ruta, encoding='utf-8') as f:
        return json.load(f)

def ruta_pdf(turno_clave: str, fecha: date) -> str:
    os.makedirs(RUTA_CIERRES, exist_ok=True)
    return os.path.join(RUTA_CIERRES,
                        f'CierreCaja_{fecha.strftime("%Y%m%d")}_{turno_clave}.pdf')

def datos_ticket_para(turno: str, datos_este: dict, pm_raw: list, fecha_fmt: str) -> dict:
    """Arma los datos del ticket de depósito/sobre de un turno.
    (Misma fórmula que antes; se usa al imprimir, al guardar y al reimprimir.)"""
    t_pm   = sum(p.get('total', 0) for p in pm_raw)

    if turno == 'manana':
        # Ticket del sobre de mañana: solo este turno
        titulo = 'TICKET DE SOBRE - MANANA'
    else:
        # Tarde o único: ticket de depósito solo de este turno
        # Cada corte es independiente; si mañana ya se depositó, su monto no aparece aquí
        titulo = 'TICKET DE DEPOSITO'
    turnos_ticket = [datos_este]

    tdc  = sum(t.get('tarjeta_san', 0) for t in turnos_ticket)
    tra  = sum(t.get('transferencia_san', 0) for t in turnos_ticket)

    def _ef_neto_turno(t):
        """Efectivo - gastos del turno, recalculado desde campos brutos.
        Evita usar a_sobre_entra guardado (que con código viejo incluía PM)."""
        ef_t  = t.get('efectivo_san', 0.0)
        glst  = t.get('gastos_lista', [])
        gast_t = (sum(g.get('monto', 0) for g in glst)
                  if glst else t.get('gastos_monto', 0.0))
        return ef_t - gast_t

    # Total a depositar = (ef - gastos) por turno + PM efectivo
    total_dep = sum(_ef_neto_turno(t) for t in turnos_ticket) + t_pm

    datos_ticket = {
        'negocio':           NOMBRE_NEGOCIO,
        'titulo_ticket':     titulo,
        'fecha':             fecha_fmt,
        'cuenta_deposito':   BANCO_CUENTA_DEPOSITO,
        'turnos': [
            {
                'empleada':      t.get('empleada', ''),
                'turno_label':   t.get('turno_label', ''),
                'a_sobre_entra': _ef_neto_turno(t),  # ef - gastos (sin PM)
            }
            for t in turnos_ticket
        ],
        'total_tarjeta':       tdc,
        'total_transferencia': tra,
        'facturas_pm':         pm_raw,
        'total_pm_efectivo':   t_pm,
        'total_deposito':      total_dep,
        'elaboro':             datos_este.get('empleada', ''),
    }
    return datos_ticket


def ruta_ticket_json(turno_clave: str, fecha: date) -> str:
    os.makedirs(RUTA_CIERRES, exist_ok=True)
    return os.path.join(RUTA_CIERRES,
                        f'ticket_{fecha.strftime("%Y%m%d")}_{turno_clave}.json')


def guardar_ticket_json(datos_ticket: dict, turno: str, fecha: date, impreso: bool):
    """Guarda copia exacta del ticket. 'impresiones' lleva la hora de cada impresión
    (se conservan las anteriores si el cierre se vuelve a generar)."""
    ruta = ruta_ticket_json(turno, fecha)
    previo = cargar_json(ruta) or {}
    d = dict(datos_ticket)
    d['turno'] = turno
    d['impresiones'] = list(previo.get('impresiones', []))
    if impreso:
        d['impresiones'].append(datetime.now().strftime('%d/%m/%Y %H:%M'))
    guardar_json(d, ruta)
    return ruta


# ── Cargar datos del JRN ──────────────────────────────────────────────────────

def _desglose_tarjetas(formas_pago) -> dict:
    """{'TARJETA DEBITO': 110.0, 'TARJETA CREDITO': 35.0} si el corte Z separa
    las tarjetas por tipo; {} si solo trae 'TARJETA' (como Viva)."""
    tarjetas = [(n, v) for n, v in (formas_pago or []) if str(n).startswith('TARJETA')]
    if not tarjetas or all(n == 'TARJETA' for n, _ in tarjetas):
        return {}
    d = {}
    for n, v in tarjetas:
        d[n] = round(d.get(n, 0.0) + (v or 0.0), 2)
    return d


def nombre_tarjeta(n: str) -> str:
    """'TARJETA DEBITO' → 'Débito', 'TARJETA CREDITO' → 'Crédito'."""
    t = str(n).upper().replace('TARJETA', '').strip()
    return {'DEBITO': 'Débito', 'CREDITO': 'Crédito', '': 'Tarjeta'}.get(t, t.title())


def _hora_24(hora: str) -> str:
    """'08:12:37pm' → '20:12:37'.  SAN escribe la hora del corte Z con am/pm;
    antes se cortaba a 8 caracteres y se perdía el 'pm'."""
    h = (hora or '').strip().lower()
    sufijo = h[-2:] if h[-2:] in ('am', 'pm') else ''
    h = h[:-2].strip() if sufijo else h
    try:
        partes = [int(x) for x in h.split(':')]
        while len(partes) < 3:
            partes.append(0)
        hh, mm, ss = partes[:3]
        if sufijo == 'pm' and hh != 12:
            hh += 12
        elif sufijo == 'am' and hh == 12:
            hh = 0
        return f'{hh:02d}:{mm:02d}:{ss:02d}'
    except (ValueError, TypeError):
        return h[:8]


def cargar_datos_jrn(fecha: date) -> list[dict]:
    """
    Carga los cortes Z del día desde los JRN de CAJA.
    Retorna lista de dicts con efectivo/tarjeta/transferencia calculados
    sumando los tickets individuales (calcular_ventas).

    La frontera mañana/tarde es la hora real del primer corte Z.
    """
    if cargar_tickets is None or agrupar_cortes_z_por_dia is None:
        return []
    try:
        todos, cortes_z = cargar_tickets(RUTAS, fecha, fecha)
        por_dia = agrupar_cortes_z_por_dia(cortes_z)
        # agrupar_cortes_z_por_dia usa str(fecha) → formato ISO 'YYYY-MM-DD'
        czs_hoy = por_dia.get(str(fecha), [])

        resultado = []
        for cz in czs_hoy:
            tv  = cz.get('total_venta',    0.0) or 0.0
            ti  = cz.get('total_impuesto', 0.0) or 0.0
            # Leer directamente la sección EN CAJA del JRN
            ef  = cz.get('en_caja_efectivo',      None)
            tdc = cz.get('en_caja_tarjeta',        None)
            tra = cz.get('en_caja_transferencia',  None)
            # DEPOSITOS A REALIZAR = solo efectivo.
            # Tarjeta y transferencia entran al banco vía terminal bancaria;
            # el cajero solo deposita el efectivo físico.
            # (El campo DEPOSITOS del JRN incluye tarjeta → lo ignoramos.)
            dep = ef if ef is not None else 0.0
            resultado.append({
                'folio_z':            cz.get('folio', ''),
                'hora_corte':         _hora_24(cz.get('hora', '')),
                'total_san':          tv + ti,
                'efectivo_san':       ef if ef is not None else 0.0,
                'tarjeta_san':        tdc if tdc is not None else 0.0,
                'transferencia_san':  tra if tra is not None else 0.0,
                'depositos_realizar': dep,
                'tarjetas_desglose':  _desglose_tarjetas(cz.get('formas_pago', [])),
            })
        return resultado
    except Exception as e:
        print(f'[JRN] Error: {e}')
        import traceback; traceback.print_exc()
        return []


def cargar_datos_cfdi(fecha: date) -> dict:
    """Carga facturas CFDI del día."""
    if leer_facturas_del_dia is None:
        return {}
    try:
        return leer_facturas_del_dia(fecha, RUTA_CFDI if RUTA_CFDI else None)
    except Exception as e:
        print(f'[CFDI] Error: {e}')
        return {}


# ══════════════════════════════════════════════════════════════════════════════
#  Ventana principal
# ══════════════════════════════════════════════════════════════════════════════

class AppCierreCaja(tk.Tk):

    def __init__(self):
        super().__init__()
        self.hoy, self.hoy_str_fmt, self.dia_semana = hoy_str()
        try:
            with open(os.path.join(_DIR, 'VERSION'), encoding='utf-8') as _fv:
                _ver = ' v' + _fv.read().strip()
        except OSError:
            _ver = ''
        self.title(f'Cierre de Caja{_ver} — {NOMBRE_NEGOCIO} — {self.dia_semana} {self.hoy_str_fmt}')
        self.resizable(True, True)
        self.configure(bg='#f0f4fa')
        # Iniciar maximizada en Windows; en otros SO usar geometría grande
        if sys.platform == 'win32':
            self.state('zoomed')
        else:
            self.geometry('900x820')
        self._estilo()

        # Estado
        self.turno_var = tk.StringVar(value='manana')
        self.datos_jrn = []    # lista de cortes Z del día
        self.datos_cfdi = {}   # facturas CFDI clasificadas
        self._vars = {}        # variables tk para cada campo
        self._gastos_lista   = []  # list of {'concepto': str, 'monto': float}
        self._ajustes_lista  = []  # list of {'descripcion': str, 'monto': float}
        self._faltantes_lista = []  # list of {'producto': str, 'cantidad': str}
        self._cb_empleada   = None    # referencia al Combobox de cajera
        self._cb_recibe_de  = None    # referencia al Combobox recibe_de
        self._cb_entrega_a  = None    # referencia al Combobox entrega_a
        self.cajeras_jrn = []         # nombres detectados en el JRN del día
        self._tarjetas_desglose = {}  # débito/crédito del corte Z (si el negocio los separa)
        self._ip_impresora = {}       # campo → IP actual de cada impresora con contador
        self._cajera_confirmada = False        # True una vez que el diálogo de cajera fue confirmado
        self._dialogo_cajera_abierto = False   # True mientras el diálogo está en pantalla (evita duplicados)
        self._faltantes_confirmados = False    # True cuando la cajera confirmó explícitamente faltantes del día
        self._sin_faltantes_hoy = False        # True si confirmó explícitamente que NO hubo faltantes
        # Folios por turno (mañana / tarde / único)
        self._corte_z_manana_min  = None  # minutos del 1er corte Z (frontera corte1/corte2)
        self._corte_z_manana2_min = None  # minutos del 2do corte Z (frontera corte2/tarde) — solo con 3 cortes
        self._folio_ini_manana   = ''
        self._folio_fin_manana   = ''
        self._num_tkt_manana     = ''
        self._folio_ini_manana2  = ''    # segundo corte de mañana (día especial con 3 cortes Z)
        self._folio_fin_manana2  = ''
        self._num_tkt_manana2    = ''
        self._folio_ini_tarde    = ''
        self._folio_fin_tarde    = ''
        self._num_tkt_tarde      = ''
        # Compatibilidad: alias del día completo (turno único)
        self._folio_inicial_jrn = ''
        self._folio_final_jrn   = ''
        self._num_tickets_jrn   = ''
        # Contador de referencia por impresora (clave hist -> valor)
        self._contador_ref      = {}

        self._construir_ui()
        self.protocol('WM_DELETE_WINDOW', self._salir)   # la X también pregunta
        self._cargar_datos_automatico()
        # Revisar actualizaciones en segundo plano (no bloquea ni interrumpe)
        self.after(4000, lambda: threading.Thread(
            target=self._revisar_actualizacion, daemon=True).start())

    # ── Actualizaciones desde GitHub ─────────────────────────────────────────

    def _mostrar_aviso_update(self, texto, boton=False):
        self._lbl_update.config(text=texto)
        self._lbl_update.pack(side='right', padx=8)
        if boton:
            self._btn_update.pack(side='right', padx=4, before=self._lbl_update)
        else:
            self._btn_update.pack_forget()

    def _revisar_actualizacion(self):
        try:
            import actualizar
            from ajustes import ACTUALIZACION_AUTOMATICA
            hay, local, remota = actualizar.hay_actualizacion(timeout=8)
            if not hay:
                return
            if ACTUALIZACION_AUTOMATICA:
                ok, msg = actualizar.aplicar(log=lambda m: None)
                if ok:
                    self.after(0, lambda: self._mostrar_aviso_update(
                        f'🔄 Actualizado a v{remota}: se usará la próxima vez que abras el programa'))
                else:
                    self.after(0, lambda: self._mostrar_aviso_update(
                        f'⚠ Hay versión {remota} pero no se pudo instalar', boton=True))
            else:
                self.after(0, lambda: self._mostrar_aviso_update(
                    f'🔄 Hay versión nueva {remota} (tienes {local})', boton=True))
        except Exception:
            pass   # sin internet o sin GitHub: el cierre sigue normal

    def _aplicar_actualizacion(self):
        self._btn_update.config(state='disabled')
        self._lbl_update.config(text='⏳ Actualizando…')

        def _tarea():
            try:
                import actualizar
                ok, msg = actualizar.aplicar(log=lambda m: None)
            except Exception as e:
                ok, msg = False, str(e)
            def _fin():
                if ok:
                    self._mostrar_aviso_update('✅ ' + msg + ' Cierra y vuelve a abrir el programa.')
                else:
                    self._btn_update.config(state='normal')
                    self._mostrar_aviso_update('⚠ No se pudo actualizar', boton=True)
                    messagebox.showwarning('Actualización', msg, parent=self)
            self.after(0, _fin)
        threading.Thread(target=_tarea, daemon=True).start()

    # ── Estilo ttk ────────────────────────────────────────────────────────────

    def _estilo(self):
        s = ttk.Style(self)
        s.theme_use('clam')
        s.configure('TFrame',       background='#f0f4fa')
        s.configure('TLabel',       background='#f0f4fa', font=('Segoe UI', 9))
        s.configure('TButton',      font=('Segoe UI', 9, 'bold'), padding=5)
        s.configure('Header.TLabel',font=('Segoe UI', 11, 'bold'),
                    background='#1e5aa0', foreground='white')
        s.configure('Section.TLabel',font=('Segoe UI', 9, 'bold'),
                    background='#dce8f8', foreground='#1e5aa0')
        s.configure('TEntry',       font=('Segoe UI', 9))
        s.configure('Readonly.TEntry', font=('Segoe UI', 9),
                    fieldbackground='#e8eff8')
        s.configure('OK.TLabel',    background='#f0f4fa',
                    foreground='#008000', font=('Segoe UI', 9, 'bold'))
        s.configure('ERR.TLabel',   background='#f0f4fa',
                    foreground='#cc0000', font=('Segoe UI', 9, 'bold'))
        s.configure('Big.TButton',  font=('Segoe UI', 10, 'bold'), padding=8)

    # ── Layout principal ──────────────────────────────────────────────────────

    def _construir_ui(self):
        # Header azul
        hdr = tk.Frame(self, bg='#1e5aa0', height=40)
        hdr.pack(fill='x')
        tk.Label(hdr, text=f'  {NOMBRE_NEGOCIO.upper()}  —  CIERRE DE CAJA',
                 bg='#1e5aa0', fg='white',
                 font=('Segoe UI', 12, 'bold')).pack(side='left', pady=8)
        self._lbl_header_fecha = tk.Label(
            hdr, text=f'{self.dia_semana} {self.hoy_str_fmt}  ',
            bg='#1e5aa0', fg='#add8ff',
            font=('Segoe UI', 10))
        self._lbl_header_fecha.pack(side='right', pady=8)
        # Aviso de actualización (oculto hasta que haya algo que decir)
        self._hdr = hdr
        self._lbl_update = tk.Label(hdr, text='', bg='#1e5aa0', fg='#ffe08a',
                                    font=('Segoe UI', 9, 'bold'))
        self._btn_update = tk.Button(hdr, text='Actualizar', relief='flat',
                                     bg='#ffe08a', fg='#1e3a5f',
                                     font=('Segoe UI', 8, 'bold'),
                                     command=self._aplicar_actualizacion)

        # Contenedor con scroll
        canvas = tk.Canvas(self, bg='#f0f4fa', width=860, height=720,
                           highlightthickness=0)
        sb = ttk.Scrollbar(self, orient='vertical', command=canvas.yview)
        canvas.configure(yscrollcommand=sb.set)
        canvas.pack(side='left', fill='both', expand=True)
        sb.pack(side='right', fill='y')

        self._frame_scroll = ttk.Frame(canvas)
        self._win_id = canvas.create_window((0, 0), window=self._frame_scroll,
                                            anchor='nw')

        self._frame_scroll.bind('<Configure>',
            lambda e: canvas.configure(scrollregion=canvas.bbox('all')))
        canvas.bind('<Configure>',
            lambda e: canvas.itemconfig(self._win_id, width=e.width))

        # Rueda del ratón
        self.bind_all('<MouseWheel>',
            lambda e: canvas.yview_scroll(-1*(e.delta//120), 'units'))

        f = self._frame_scroll

        self._bloque_fecha(f)
        self._bloque_turno(f)
        self._bloque_identificacion(f)
        self._bloque_san(f)
        self._bloque_captura(f)
        self._bloque_calculado(f)
        self._bloque_pm(f)
        self._bloque_notas(f)
        self._bloque_botones(f)

    # ── Bloque: selector de fecha ─────────────────────────────────────────────

    def _bloque_fecha(self, parent):
        from datetime import timedelta
        f = ttk.LabelFrame(parent, text='Fecha del cierre', padding=8)
        f.pack(fill='x', padx=10, pady=(8, 2))

        self._fecha_var = tk.StringVar(value=self.hoy.strftime('%d/%m/%Y'))

        ttk.Label(f, text='Fecha (DD/MM/AAAA):').grid(
            row=0, column=0, sticky='w', padx=(0, 8), pady=2)
        self._entry_fecha = ttk.Entry(f, textvariable=self._fecha_var, width=14)
        self._entry_fecha.grid(row=0, column=1, sticky='w', pady=2)

        # Botones de acceso rápido
        def _ir_relativo(delta):
            """Mueve la fecha actual ±delta días."""
            nueva = self.hoy + timedelta(days=delta)
            self._fecha_var.set(nueva.strftime('%d/%m/%Y'))
            self._aplicar_fecha()

        def _ir_hoy():
            """Regresa a la fecha de hoy."""
            self._fecha_var.set(date.today().strftime('%d/%m/%Y'))
            self._aplicar_fecha()

        ttk.Button(f, text='◀ Anterior', width=10,
                   command=lambda: _ir_relativo(-1)).grid(row=0, column=2, padx=(8, 2))
        ttk.Button(f, text='Siguiente ▶', width=10,
                   command=lambda: _ir_relativo(+1)).grid(row=0, column=3, padx=(2, 2))
        ttk.Button(f, text='Hoy', width=6,
                   command=_ir_hoy).grid(row=0, column=4, padx=(2, 2))

        self._btn_cargar_fecha = ttk.Button(
            f, text='📅  Cargar',
            command=self._aplicar_fecha)
        self._btn_cargar_fecha.grid(row=0, column=5, padx=(10, 0))

        self._lbl_fecha_estado = ttk.Label(f, text='', foreground='gray',
                                            font=('Segoe UI', 8))
        self._lbl_fecha_estado.grid(row=0, column=6, padx=(12, 0))

        # Enter en el campo también carga
        self._entry_fecha.bind('<Return>', lambda _e: self._aplicar_fecha())

    def _aplicar_fecha(self):
        """Parsea la fecha del campo y recarga todos los datos."""
        txt = self._fecha_var.get().strip()
        try:
            nueva = datetime.strptime(txt, '%d/%m/%Y').date()
        except ValueError:
            self._lbl_fecha_estado.config(
                text='⚠️ Formato inválido (usa DD/MM/AAAA)', foreground='red')
            return

        self.hoy = nueva
        # Recalcular strings de formato
        dia_en = nueva.strftime('%A')
        self.dia_semana = {
            'Monday': 'Lunes', 'Tuesday': 'Martes', 'Wednesday': 'Miércoles',
            'Thursday': 'Jueves', 'Friday': 'Viernes', 'Saturday': 'Sábado',
            'Sunday': 'Domingo',
        }.get(dia_en, dia_en)
        self.hoy_str_fmt = nueva.strftime('%d/%m/%Y')

        # Actualizar título y header
        self.title(
            f'Cierre de Caja — {NOMBRE_NEGOCIO} — {self.dia_semana} {self.hoy_str_fmt}')
        self._lbl_header_fecha.config(
            text=f'{self.dia_semana} {self.hoy_str_fmt}  ')

        hoy_real = date.today()
        if nueva == hoy_real:
            self._lbl_fecha_estado.config(text='📅 Hoy', foreground='#005500')
        elif nueva < hoy_real:
            diff = (hoy_real - nueva).days
            self._lbl_fecha_estado.config(
                text=f'📂 Histórico — hace {diff} día(s)',
                foreground='#994400')
        else:
            self._lbl_fecha_estado.config(
                text='⚠️ Fecha futura', foreground='red')

        # Limpiar campos y recargar datos
        self._cajera_confirmada = False
        self._dialogo_cajera_abierto = False
        self._faltantes_confirmados = False
        self._sin_faltantes_hoy = False
        self._corte_z_manana2_min = None
        self._folio_ini_manana2 = self._folio_fin_manana2 = self._num_tkt_manana2 = ''
        self._lbl_cajera_estado.config(
            text='⏳ Recargando JRN...', foreground='gray',
            font=('Segoe UI', 8, 'italic'))
        self._lbl_faltantes_estado.config(
            text='⏳ Deberás confirmar si hubo productos faltantes antes de generar.',
            foreground='gray', font=('Segoe UI', 7, 'italic'))
        self._lbl_san_estado.config(text='⏳ Recargando...', foreground='gray')
        for clave in ('folio_z', 'hora_corte', 'total_san',
                      'efectivo_san', 'tarjeta_san', 'transferencia_san',
                      'depositos_realizar'):
            v = self._vars.get(clave)
            if v:
                v.set('⏳')
        self._cargar_datos_automatico()

    # ── Bloque: selección de turno ────────────────────────────────────────────

    def _bloque_turno(self, parent):
        f = ttk.LabelFrame(parent, text='Turno', padding=8)
        f.pack(fill='x', padx=10, pady=(8, 4))

        self._rb_manana = ttk.Radiobutton(
            f, text='☀  TURNO MAÑANA  (abre caja, no tiene factura global)',
            variable=self.turno_var, value='manana',
            command=self._on_turno_change)
        self._rb_manana.pack(anchor='w')
        # TURNO MAÑANA 2 — aparece solo cuando el JRN detecta 3 cortes Z en el día
        self._rb_manana2 = ttk.Radiobutton(
            f, text='☀☀  TURNO MAÑANA 2  (segundo corte de la mañana — día especial)',
            variable=self.turno_var, value='manana2',
            command=self._on_turno_change)
        # Se muestra dinámicamente en _actualizar_ui_datos(); oculto hasta entonces
        ttk.Radiobutton(f, text='🌙  TURNO TARDE  (cierra día, incluye factura global y ticket de depósito)',
                        variable=self.turno_var, value='tarde',
                        command=self._on_turno_change).pack(anchor='w')
        ttk.Radiobutton(f, text=f'📅  TURNO ÚNICO  ({TEXTO_TURNO_UNICO})',
                        variable=self.turno_var, value='unico',
                        command=self._on_turno_change).pack(anchor='w')

        # Banda de confirmación de cajera (se actualiza al confirmar el diálogo)
        self._lbl_cajera_estado = ttk.Label(
            f,
            text='⏳ Esperando datos del JRN para confirmar cajera...',
            foreground='gray',
            font=('Segoe UI', 8, 'italic'))
        self._lbl_cajera_estado.pack(anchor='w', pady=(6, 0))

        # Turno preseleccionado por hora actual (o ÚNICO en modo 'unico')
        _ahora = datetime.now()
        self.turno_var.set(_turnos.turno_inicial(
            _ahora.hour * 60 + _ahora.minute, MODO_CORTES, HORA_LIMITE_MANANA_MIN))

    # ── Bloque: identificación del cajero ────────────────────────────────────

    def _bloque_identificacion(self, parent):
        f = ttk.LabelFrame(parent, text='Identificación del turno', padding=8)
        f.pack(fill='x', padx=10, pady=4)

        # Listas iniciales vacías — se rellenan desde el JRN al cargar
        # NO se usa config.EMPLEADAS para evitar mostrar empleados inactivos
        _OPCIONES_EMP   = []
        _OPCIONES_TURNO = ['INICIO DÍA', 'FIN DÍA']

        campos = [
            ('empleada',    'Empleada:',               True,  'combo_empleada'),
            ('hora_entrada','Hora inicio (HH:MM):',    True,  'entry'),
            ('hora_salida', 'Hora terminación (HH:MM):',True,  'entry'),
            ('recibe_de',   'Recibe caja de:',         False, 'combo_turno'),
            ('entrega_a',   'Entrega caja a:',         False, 'combo_turno'),
        ]
        for row, (clave, label, req, tipo) in enumerate(campos):
            var = tk.StringVar()
            self._vars[clave] = var
            lbl_txt = label + (' *' if req else '')
            ttk.Label(f, text=lbl_txt).grid(row=row, column=0, sticky='w',
                                            padx=(0, 10), pady=2)
            if clave == 'hora_entrada':
                var.set(datetime.now().strftime('%H:%M'))
            if clave == 'recibe_de':
                var.set('INICIO DÍA')
            if clave == 'entrega_a':
                var.set('FIN DÍA')

            if tipo == 'combo_empleada':
                cb = ttk.Combobox(f, textvariable=var, values=_OPCIONES_EMP,
                                  width=30)
                cb.grid(row=row, column=1, sticky='w', pady=2)
                self._cb_empleada = cb   # para actualizar dinámicamente desde JRN
            elif tipo == 'combo_turno':
                cb = ttk.Combobox(f, textvariable=var, values=_OPCIONES_TURNO,
                                  width=30)
                cb.grid(row=row, column=1, sticky='w', pady=2)
                # Guardar referencia para actualizar al cargar JRN
                if clave == 'recibe_de':
                    self._cb_recibe_de = cb
                elif clave == 'entrega_a':
                    self._cb_entrega_a = cb
            else:
                ttk.Entry(f, textvariable=var, width=32).grid(
                    row=row, column=1, sticky='w', pady=2)

        # Folio inicial del día (número del primer ticket al abrir)
        row_fi = len(campos)
        ttk.Label(f, text='Folio inicial del día (1er ticket):').grid(
            row=row_fi, column=0, sticky='w', padx=(0, 10), pady=2)
        v_folio_ini = tk.StringVar()
        self._vars['folio_inicial_dia'] = v_folio_ini
        ttk.Entry(f, textvariable=v_folio_ini, width=16).grid(
            row=row_fi, column=1, sticky='w', pady=2)
        ttk.Label(f, text='(auto desde JRN — editable si es necesario)',
                  foreground='gray', font=('Segoe UI', 7)).grid(
            row=row_fi, column=2, columnspan=2, sticky='w', padx=(8, 0))

        # Folio final del día
        row_ff = row_fi + 1
        ttk.Label(f, text='Folio final del día (últ. ticket):').grid(
            row=row_ff, column=0, sticky='w', padx=(0, 10), pady=2)
        v_folio_fin = tk.StringVar()
        self._vars['folio_final_dia'] = v_folio_fin
        ttk.Entry(f, textvariable=v_folio_fin, width=16).grid(
            row=row_ff, column=1, sticky='w', pady=2)
        ttk.Label(f, text='(auto desde JRN — editable si es necesario)',
                  foreground='gray', font=('Segoe UI', 7)).grid(
            row=row_ff, column=2, columnspan=2, sticky='w', padx=(8, 0))

        # Número de tickets del turno
        row_nt = row_fi + 2
        ttk.Label(f, text='No. de tickets del turno:').grid(
            row=row_nt, column=0, sticky='w', padx=(0, 10), pady=2)
        v_num_tkt = tk.StringVar()
        self._vars['num_tickets'] = v_num_tkt
        ttk.Entry(f, textvariable=v_num_tkt, width=16).grid(
            row=row_nt, column=1, sticky='w', pady=2)
        ttk.Label(f, text='(tickets emitidos en este turno, sin cancelados)',
                  foreground='gray', font=('Segoe UI', 7)).grid(
            row=row_nt, column=2, columnspan=2, sticky='w', padx=(8, 0))

        # Nota
        nota = ttk.Label(f, text='(* campos obligatorios)',
                         font=('Segoe UI', 7), foreground='gray')
        nota.grid(row=row_fi + 3, column=0, columnspan=2, sticky='w', pady=(4, 0))

    # ── Bloque: datos auto-cargados de SAN ───────────────────────────────────

    def _bloque_san(self, parent):
        f = ttk.LabelFrame(parent,
            text='Datos del corte Z — automáticos del JRN (sólo verificar)',
            padding=8)
        f.pack(fill='x', padx=10, pady=4)

        # Readonly: folio, hora y total (del JRN)
        for row, (clave, label) in enumerate([
                ('folio_z',    'Folio ticket inicial:'),
                ('hora_corte', 'Hora del corte Z:'),
        ]):
            var = tk.StringVar(value='⏳')
            self._vars[clave] = var
            ttk.Label(f, text=label).grid(row=row, column=0, sticky='w',
                                          padx=(0, 10), pady=1)
            ttk.Entry(f, textvariable=var, width=20,
                      style='Readonly.TEntry', state='readonly').grid(
                row=row, column=1, sticky='w', pady=1)

        ttk.Label(f, text='Total ventas (verificación):',
                  foreground='gray').grid(row=2, column=0, sticky='w',
                                          padx=(0, 10), pady=1)
        v_total = tk.StringVar(value='⏳')
        self._vars['total_san'] = v_total
        ttk.Entry(f, textvariable=v_total, width=20,
                  style='Readonly.TEntry', state='readonly').grid(
            row=2, column=1, sticky='w', pady=1)

        # Separador visual
        ttk.Separator(f, orient='horizontal').grid(
            row=3, column=0, columnspan=4, sticky='ew', pady=5)
        ttk.Label(f, text='↓  Calculado de tickets — sólo verificar',
                  foreground='#1e5aa0',
                  font=('Segoe UI', 8, 'bold')).grid(
            row=3, column=2, sticky='w', padx=(12, 0))

        # Readonly: efectivo, tarjeta, transferencia, depósitos (auto-calculados)
        campos_ro = [
            ('efectivo_san',      'Efectivo en caja ($):'),
            ('tarjeta_san',       'Tarjeta ($):'),
            ('transferencia_san', 'Transferencia ($):'),
            ('depositos_realizar','Ef. bruto JRN ($):'),
        ]
        for i, (clave, label) in enumerate(campos_ro):
            var = tk.StringVar(value='⏳')
            self._vars[clave] = var
            ttk.Label(f, text=label).grid(row=4+i, column=0, sticky='w',
                                          padx=(0, 10), pady=2)
            ttk.Entry(f, textvariable=var, width=20,
                      style='Readonly.TEntry', state='readonly').grid(
                row=4+i, column=1, sticky='w', pady=2)
            var.trace_add('write', lambda *_: self._recalcular())
            if clave == 'tarjeta_san':
                self._lbl_tdc_desglose = ttk.Label(f, text='', foreground='#1e5aa0',
                                                   font=('Segoe UI', 8))
                self._lbl_tdc_desglose.grid(row=4+i, column=2, columnspan=2,
                                            sticky='w', padx=(12, 0))

        self._lbl_san_estado = ttk.Label(f, text='⏳ Leyendo archivos JRN...',
                                         foreground='gray')
        self._lbl_san_estado.grid(row=4+len(campos_ro), column=0,
                                  columnspan=4, sticky='w', pady=(4, 0))

    # ── Bloque: captura manual ────────────────────────────────────────────────

    def _bloque_captura(self, parent):
        f = ttk.LabelFrame(parent, text='Capturar (llenar a mano)', padding=8)
        f.pack(fill='x', padx=10, pady=4)

        # Fondo inicial
        ttk.Label(f, text='Fondo inicial ($ en caja al abrir):').grid(
            row=0, column=0, sticky='w', padx=(0, 10), pady=2)
        v_fondo = tk.StringVar(value=f'{FONDO_INICIAL:.2f}')
        self._vars['fondo_inicial'] = v_fondo
        ttk.Entry(f, textvariable=v_fondo, width=14).grid(
            row=0, column=1, sticky='w', pady=2)

        # Contadores de impresoras/copiadoras (config.IMPRESORAS_CONTADOR)
        _IMPS = [(imp['campo'], imp['nombre'], imp['ip'], 1 + i)
                 for i, imp in enumerate(IMPRESORAS_CONTADOR)]
        _fila_sig = 1 + len(_IMPS)
        for var_key, label_ui, ip, row in _IMPS:
            ttk.Label(f, text=f'Contador {label_ui}:').grid(
                row=row, column=0, sticky='w', padx=(0, 10), pady=2)
            v_imp = tk.StringVar()
            self._vars[var_key] = v_imp
            ttk.Entry(f, textvariable=v_imp, width=14).grid(
                row=row, column=1, sticky='w', pady=2)
            # La IP se lee al momento del clic (se puede cambiar con ✏ IP)
            self._ip_impresora[var_key] = ip
            btn_leer = ttk.Button(
                f, text='🖨 Leer auto',
                command=lambda k=var_key: self._leer_contador_snmp(k, self._ip_impresora.get(k, '')))
            btn_leer.grid(row=row, column=2, sticky='w', padx=(10, 0))
            if not ip:
                btn_leer.state(['disabled'])
            fila_ip = ttk.Frame(f)
            fila_ip.grid(row=row, column=3, sticky='w', padx=(4, 0))
            lbl_ip = ttk.Label(fila_ip, text=f'({ip})' if ip else '(sin IP)',
                               foreground='gray', font=('Segoe UI', 7))
            lbl_ip.pack(side='left')
            ttk.Button(fila_ip, text='✏ IP', width=5,
                       command=lambda k=var_key, l=lbl_ip, b=btn_leer:
                           self._cambiar_ip_impresora(k, l, b)).pack(side='left', padx=(4, 0))

        # ── Gastos del turno (tabla múltiple) ────────────────────────────────
        fg = ttk.LabelFrame(f, text='Gastos del turno (efectivo tomado de caja)',
                            padding=6)
        fg.grid(row=_fila_sig, column=0, columnspan=4, sticky='ew', pady=(8, 2))

        # Fila de entrada
        ttk.Label(fg, text='Concepto:').grid(row=0, column=0, sticky='w', padx=(0, 4))
        self._entry_gast_concepto = ttk.Entry(fg, width=28)
        self._entry_gast_concepto.grid(row=0, column=1, sticky='w', padx=(0, 8))
        ttk.Label(fg, text='Monto $:').grid(row=0, column=2, sticky='w', padx=(0, 4))
        self._entry_gast_monto = ttk.Entry(fg, width=10)
        self._entry_gast_monto.grid(row=0, column=3, sticky='w', padx=(0, 8))
        ttk.Button(fg, text='+ Agregar', command=self._agregar_gasto).grid(
            row=0, column=4, sticky='w')
        # Permitir Enter para agregar rápido
        self._entry_gast_monto.bind('<Return>', lambda _: self._agregar_gasto())

        # Tabla de gastos
        self._tree_gastos = ttk.Treeview(
            fg, columns=('concepto', 'monto'), show='headings', height=3)
        self._tree_gastos.heading('concepto', text='Concepto')
        self._tree_gastos.heading('monto',    text='Monto')
        self._tree_gastos.column('concepto', width=270, anchor='w')
        self._tree_gastos.column('monto',    width=100, anchor='e')
        self._tree_gastos.grid(row=1, column=0, columnspan=4, sticky='ew',
                               pady=(4, 0))

        ttk.Button(fg, text='Quitar', command=self._quitar_gasto_sel).grid(
            row=1, column=4, sticky='n', padx=(4, 0))

        self._lbl_gastos_total = ttk.Label(
            fg, text='Total gastos: $0.00',
            font=('Segoe UI', 8, 'bold'), foreground='#8B0000')
        self._lbl_gastos_total.grid(row=2, column=0, columnspan=5,
                                    sticky='w', pady=(2, 0))

        # ── Correcciones de cobro (tabla múltiple) ───────────────────────────
        fc = ttk.LabelFrame(f,
            text='Correcciones de cobro ef↔TC (el ticket salió en un método pero se cobró en otro)',
            padding=6)
        fc.grid(row=_fila_sig + 1, column=0, columnspan=4, sticky='ew', pady=(4, 2))

        # Fila de entrada
        ttk.Label(fc, text='Descripción:',
                  foreground='#555').grid(row=0, column=0, sticky='w', padx=(0, 4))
        self._entry_ajuste_desc = ttk.Entry(fc, width=30)
        self._entry_ajuste_desc.grid(row=0, column=1, sticky='w', padx=(0, 8))
        ttk.Label(fc, text='Monto (+/-) $:',
                  foreground='#555').grid(row=0, column=2, sticky='w', padx=(0, 4))
        self._entry_ajuste_monto = ttk.Entry(fc, width=12)
        self._entry_ajuste_monto.grid(row=0, column=3, sticky='w', padx=(0, 8))
        ttk.Button(fc, text='+ Agregar',
                   command=self._agregar_ajuste).grid(row=0, column=4, sticky='w')
        self._entry_ajuste_monto.bind('<Return>', lambda _: self._agregar_ajuste())

        ttk.Label(fc,
            text='  Negativo = ef→TC (ticket impreso efectivo, cliente pagó tarjeta)   '
                 'Positivo = TC→ef (ticket en tarjeta, cliente pagó efectivo)',
            foreground='gray', font=('Segoe UI', 7)).grid(
            row=1, column=0, columnspan=5, sticky='w')

        # Tabla de ajustes
        self._tree_ajustes = ttk.Treeview(
            fc, columns=('desc', 'monto'), show='headings', height=2)
        self._tree_ajustes.heading('desc',  text='Descripción')
        self._tree_ajustes.heading('monto', text='Monto')
        self._tree_ajustes.column('desc',  width=320, anchor='w')
        self._tree_ajustes.column('monto', width=100, anchor='e')
        self._tree_ajustes.grid(row=2, column=0, columnspan=4, sticky='ew',
                                pady=(4, 0))

        ttk.Button(fc, text='Quitar',
                   command=self._quitar_ajuste_sel).grid(
            row=2, column=4, sticky='n', padx=(4, 0))

        self._lbl_ajustes_total = ttk.Label(
            fc, text='Total ajuste: $0.00',
            font=('Segoe UI', 8, 'bold'), foreground='#8B4000')
        self._lbl_ajustes_total.grid(row=3, column=0, columnspan=5,
                                     sticky='w', pady=(2, 0))

        # Traza solo fondo para recalcular
        v_fondo.trace_add('write', lambda *_: self._recalcular())

    # ── Gestión de gastos múltiples ───────────────────────────────────────────

    def _agregar_gasto(self):
        concepto = self._entry_gast_concepto.get().strip()
        monto_str = self._entry_gast_monto.get().strip().replace('$', '').replace(',', '')
        try:
            monto = float(monto_str) if monto_str else 0.0
        except ValueError:
            return
        if not concepto and monto == 0.0:
            return
        gasto = {'concepto': concepto or '(sin descripción)', 'monto': monto}
        self._gastos_lista.append(gasto)
        self._tree_gastos.insert('', 'end',
                                 values=(gasto['concepto'], f'${monto:,.2f}'))
        self._entry_gast_concepto.delete(0, 'end')
        self._entry_gast_monto.delete(0, 'end')
        self._entry_gast_concepto.focus_set()
        self._actualizar_total_gastos()

    def _quitar_gasto_sel(self):
        sel = self._tree_gastos.selection()
        if not sel:
            return
        idx = self._tree_gastos.index(sel[0])
        self._tree_gastos.delete(sel[0])
        if 0 <= idx < len(self._gastos_lista):
            del self._gastos_lista[idx]
        self._actualizar_total_gastos()

    def _actualizar_total_gastos(self):
        total = sum(g.get('monto', 0) for g in self._gastos_lista)
        self._lbl_gastos_total.config(text=f'Total gastos: ${total:,.2f}')
        self._recalcular()

    # ── Gestión de correcciones de cobro múltiples ────────────────────────────

    def _agregar_ajuste(self):
        desc  = self._entry_ajuste_desc.get().strip()
        monto_str = self._entry_ajuste_monto.get().strip().replace('$', '').replace(',', '')
        try:
            monto = float(monto_str) if monto_str else 0.0
        except ValueError:
            return
        if not desc and monto == 0.0:
            return
        ajuste = {'descripcion': desc or '(corrección)', 'monto': monto}
        self._ajustes_lista.append(ajuste)
        signo = '−' if monto < 0 else '+'
        self._tree_ajustes.insert('', 'end',
                                  values=(ajuste['descripcion'],
                                          f'{signo}${abs(monto):,.2f}'))
        self._entry_ajuste_desc.delete(0, 'end')
        self._entry_ajuste_monto.delete(0, 'end')
        self._entry_ajuste_desc.focus_set()
        self._actualizar_total_ajustes()

    def _quitar_ajuste_sel(self):
        sel = self._tree_ajustes.selection()
        if not sel:
            return
        idx = self._tree_ajustes.index(sel[0])
        self._tree_ajustes.delete(sel[0])
        if 0 <= idx < len(self._ajustes_lista):
            del self._ajustes_lista[idx]
        self._actualizar_total_ajustes()

    def _actualizar_total_ajustes(self):
        total = sum(a.get('monto', 0) for a in self._ajustes_lista)
        signo = '−' if total < 0 else '+'
        self._lbl_ajustes_total.config(
            text=f'Total ajuste al efectivo: {signo}${abs(total):,.2f}')
        self._recalcular()

    # ── Gestión de productos no disponibles (faltantes) ──────────────────────

    def _agregar_faltante(self):
        producto  = self._entry_falt_producto.get().strip()
        cantidad  = self._entry_falt_cantidad.get().strip()
        if not producto:
            return
        item = {'producto': producto, 'cantidad': cantidad}
        self._faltantes_lista.append(item)
        self._tree_faltantes.insert('', 'end', values=(producto, cantidad))
        self._entry_falt_producto.delete(0, 'end')
        self._entry_falt_cantidad.delete(0, 'end')
        self._entry_falt_producto.focus()

    def _quitar_faltante_sel(self):
        sel = self._tree_faltantes.selection()
        if not sel:
            return
        idx = self._tree_faltantes.index(sel[0])
        self._tree_faltantes.delete(sel[0])
        if 0 <= idx < len(self._faltantes_lista):
            del self._faltantes_lista[idx]

    # ── Historial contador copiadora ────────────────────────────────────────────

    def _hist_contador_path(self, key: str = 'kyocera') -> str:
        return os.path.join(RUTA_CIERRES, f'contador_{key}_hist.json')

    def _leer_hist_contador(self, key: str = 'kyocera') -> dict:
        path = self._hist_contador_path(key)
        try:
            if os.path.isfile(path):
                with open(path, 'r', encoding='utf-8') as fh:
                    return json.load(fh)
        except Exception:
            pass
        return {}

    def _leer_contador_ayer(self, key: str = 'kyocera') -> str:
        """Alias de compatibilidad. Usa _leer_referencia_contador con turno mañana."""
        return self._leer_referencia_contador(key, 'manana')

    def _leer_referencia_contador(self, key: str = 'kyocera',
                                   turno: str | None = None) -> str:
        """Devuelve el contador de referencia correcto según el turno.

        - mañana / único → último valor del día ANTERIOR  (tarde > unico > manana)
        - tarde           → valor del turno MAÑANA de HOY
        """
        from datetime import timedelta
        if turno is None:
            turno = self.turno_var.get()

        hist = self._leer_hist_contador(key)

        def _ultimo_val(registro) -> str:
            """Valor más reciente del día: tarde > unico > manana; compat. con int antiguo."""
            if isinstance(registro, int):
                return str(registro)
            if isinstance(registro, dict):
                for sub in ('tarde', 'unico', 'manana'):
                    if sub in registro:
                        return str(registro[sub])
            return ''

        if turno in ('manana', 'unico'):
            ayer = (self.hoy - timedelta(days=1)).strftime('%Y-%m-%d')
            return _ultimo_val(hist.get(ayer, {}))
        else:  # tarde
            hoy_str = self.hoy.strftime('%Y-%m-%d')
            reg_hoy = hist.get(hoy_str, {})
            if isinstance(reg_hoy, dict) and 'manana' in reg_hoy:
                return str(reg_hoy['manana'])
            # Fallback: si no hay cierre de mañana aún, usar ayer
            ayer = (self.hoy - timedelta(days=1)).strftime('%Y-%m-%d')
            return _ultimo_val(hist.get(ayer, {}))

    def _guardar_contador_en_hist(self, valor_str: str, key: str = 'kyocera',
                                   turno: str | None = None):
        """Guarda el contador separado por turno: {fecha: {turno: valor}}."""
        try:
            valor = int(valor_str)
        except (ValueError, TypeError):
            return
        if turno is None:
            turno = self.turno_var.get()

        path = self._hist_contador_path(key)
        hist = self._leer_hist_contador(key)
        fecha_str = self.hoy.strftime('%Y-%m-%d')

        # Migrar registro antiguo (int plano) al nuevo formato
        registro = hist.get(fecha_str, {})
        if isinstance(registro, int):
            registro = {'unico': registro}
        elif not isinstance(registro, dict):
            registro = {}

        registro[turno] = valor
        hist[fecha_str] = registro

        # Mantener solo últimos 90 días
        if len(hist) > 90:
            for k in sorted(hist.keys())[:-90]:
                del hist[k]
        try:
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path, 'w', encoding='utf-8') as fh:
                json.dump(hist, fh, indent=2, ensure_ascii=False)
        except Exception:
            pass

    # ── Copias cobradas en el corte Z del turno activo ───────────────────────────

    def _copias_corteZ(self) -> float:
        """Devuelve el monto ($) de ventas del depto COPIAS en el corte Z del turno activo."""
        if not self.datos_jrn:
            return 0.0
        turno = self.turno_var.get()
        cz = self.datos_jrn[0 if turno == 'manana' else -1]
        return sum(d.get('venta', 0.0) for d in cz.get('departamentos', [])
                   if d.get('nombre', '').upper() == DEPTO_COPIAS_NOMBRE
                   or str(d.get('num')) == DEPTO_COPIAS_NUM)

    # ── Leer contador de impresora/copiadora por SNMP (genérico) ─────────────────

    # Mapa: var_key → (hist_key, label)   (desde config.IMPRESORAS_CONTADOR)
    _SNMP_IMP_MAP = {imp['campo']: (imp['hist'], imp['nombre'])
                     for imp in IMPRESORAS_CONTADOR}

    def _cambiar_ip_impresora(self, var_key: str, lbl_ip, btn_leer):
        """Pide una IP nueva para la impresora y la guarda en config.py.
        El nombre interno (campo/hist) no cambia: el historial se conserva."""
        from tkinter import simpledialog
        import ipaddress
        imp = next((x for x in IMPRESORAS_CONTADOR if x['campo'] == var_key), None)
        if imp is None:
            return
        actual = self._ip_impresora.get(var_key, '')
        nueva = simpledialog.askstring(
            'Cambiar IP',
            f'IP nueva para {imp["nombre"]}:\n(actual: {actual or "sin IP"})',
            initialvalue=actual, parent=self)
        if nueva is None:
            return
        nueva = nueva.strip()
        try:
            ipaddress.IPv4Address(nueva)
        except ValueError:
            messagebox.showerror('IP no válida',
                                 f'"{nueva}" no es una IP válida (ej. 192.168.1.120).',
                                 parent=self)
            return
        if nueva == actual:
            return
        try:
            import config_util
            imp['ip'] = nueva
            lista = [{k: x[k] for k in ('campo', 'hist', 'nombre', 'corto', 'ip',
                                        'control_copias', 'campo_ayer')}
                     for x in IMPRESORAS_CONTADOR]
            config_util.fijar_valores({'IMPRESORAS_CONTADOR': lista},
                                      os.path.join(_DIR, 'config.py'))
        except Exception as e:
            imp['ip'] = actual
            messagebox.showerror('No se pudo guardar',
                                 f'No se pudo guardar la IP en config.py:\n{e}', parent=self)
            return
        self._ip_impresora[var_key] = nueva
        lbl_ip.config(text=f'({nueva})')
        btn_leer.state(['!disabled'])
        self._lbl_san_estado.config(
            text=f'✅ IP de {imp["nombre"]} cambiada a {nueva} (guardada en config.py; '
                 f'respaldo en config.py.bak). Prueba con "🖨 Leer auto".',
            foreground='#005500')

    def _leer_contador_snmp(self, var_key: str, ip: str):
        """Consulta el contador de páginas de una impresora vía SNMP v2c.

        Parámetros
        ----------
        var_key : str  clave en self._vars donde se escribe el resultado
        ip      : str  dirección IP de la impresora
        """
        hist_key, label = self._SNMP_IMP_MAP.get(var_key, (var_key, var_key))

        self._lbl_san_estado.config(
            text=f'⏳ Consultando {label}…', foreground='#1e5aa0')

        def _tarea():
            import socket, random

            port      = 161
            community = 'public'
            oid_str   = '1.3.6.1.2.1.43.10.2.1.4.1.1'  # prtMarkerLifeCount
            timeout   = 5

            # ── Helpers BER ──────────────────────────────────────────────────
            def ber_len(n):
                if n < 128:    return bytes([n])
                elif n < 256:  return bytes([0x81, n])
                else:          return bytes([0x82, n >> 8, n & 0xff])

            def tlv(tag, value):
                return bytes([tag]) + ber_len(len(value)) + value

            def encode_oid(s):
                parts  = list(map(int, s.split('.')))
                result = bytes([40 * parts[0] + parts[1]])
                for p in parts[2:]:
                    if p == 0:
                        result += b'\x00'
                    else:
                        enc = []
                        while p:
                            enc.append(p & 0x7f); p >>= 7
                        enc.reverse()
                        result += bytes(
                            [b | (0x80 if i < len(enc) - 1 else 0)
                             for i, b in enumerate(enc)])
                return result

            def encode_int(n):
                return n.to_bytes(max(1, (n.bit_length() + 7) // 8), 'big')

            def _tlv(buf, pos):
                tag = buf[pos]; pos += 1
                l   = buf[pos]; pos += 1
                if l & 0x80:
                    nb = l & 0x7f
                    l  = int.from_bytes(buf[pos:pos + nb], 'big')
                    pos += nb
                return tag, buf[pos:pos + l], pos + l

            # ── Construir paquete SNMP v2c GET ───────────────────────────────
            oid_bytes = encode_oid(oid_str)
            req_id    = random.randint(1, 0x7fffffff)
            varbind   = tlv(0x30, tlv(0x06, oid_bytes) + b'\x05\x00')
            pdu       = tlv(0xa0,
                            tlv(0x02, encode_int(req_id)) +
                            tlv(0x02, b'\x00') +
                            tlv(0x02, b'\x00') +
                            tlv(0x30, varbind))
            msg       = tlv(0x30,
                            tlv(0x02, b'\x01') +
                            tlv(0x04, community.encode()) +
                            pdu)

            # ── Enviar y recibir ─────────────────────────────────────────────
            try:
                sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
                sock.settimeout(timeout)
                sock.sendto(msg, (ip, port))
                resp, _ = sock.recvfrom(4096)
                sock.close()
            except socket.timeout:
                self.after(0, lambda: messagebox.showerror(
                    'Sin respuesta',
                    f'{label} ({ip}) no respondió en {timeout} s.\n'
                    '¿Está encendida y en la misma red?'))
                self.after(0, lambda: self._lbl_san_estado.config(
                    text=f'⚠️ Sin respuesta de {label}', foreground='red'))
                return
            except Exception as e:
                self.after(0, lambda m=str(e): messagebox.showerror('Error de red', m))
                self.after(0, lambda: self._lbl_san_estado.config(
                    text='', foreground='gray'))
                return

            # ── Parsear respuesta BER/TLV (navegación jerárquica) ────────────
            try:
                # Outer SEQUENCE → body
                _, outer, _ = _tlv(resp, 0)
                pp = 0
                _, _, pp = _tlv(outer, pp)           # version (skip)
                _, _, pp = _tlv(outer, pp)           # community (skip)
                pdu_tag, pdu_body, _ = _tlv(outer, pp)
                if pdu_tag != 0xA2:
                    raise ValueError(f'PDU inesperado: 0x{pdu_tag:02x} (esperado 0xA2)')

                pp = 0
                _, _, pp       = _tlv(pdu_body, pp)  # requestId
                _, eb, pp      = _tlv(pdu_body, pp)  # error-status
                err_status = int.from_bytes(eb, 'big') if eb else 0
                if err_status != 0:
                    raise ValueError(f'SNMP error-status={err_status}')
                _, _, pp       = _tlv(pdu_body, pp)  # error-index
                _, vbl, _      = _tlv(pdu_body, pp)  # VarBindList

                _, vb, _ = _tlv(vbl, 0)              # first VarBind
                vp = 0
                _, _, vp = _tlv(vb, vp)              # OID (skip)
                vt, vv, _ = _tlv(vb, vp)             # value

                if vt in (0x02, 0x41, 0x42, 0x43, 0x46):
                    valor = str(int.from_bytes(vv, 'big'))
                elif vt == 0x04:
                    valor = vv.decode('utf-8', errors='replace').strip()
                elif vt in (0x80, 0x81, 0x82):
                    raise ValueError('OID no soportado por esta impresora')
                else:
                    raise ValueError(f'Tipo SNMP inesperado: 0x{vt:02x}')

                if not valor:
                    raise ValueError('El valor SNMP recibido está vacío')

                # Guardar en historial y calcular diferencia con la referencia del turno
                turno_actual = self.turno_var.get()
                self._guardar_contador_en_hist(valor, hist_key, turno=turno_actual)
                ref_val = self._leer_referencia_contador(hist_key, turno_actual)
                # Re-lee la referencia ANTES del guardado de este valor para no tomar el mismo
                # (ya guardó; re-cargamos hist para buscar la referencia del turno anterior)
                try:
                    uso_turno = int(valor) - int(ref_val) if ref_val else None
                except (ValueError, TypeError):
                    uso_turno = None

                ref_lbl = ('Mañana' if turno_actual == 'tarde'
                           else 'Ayer')
                if uso_turno is not None:
                    msg_ok = (f'✅ {label}: {valor}  |  {ref_lbl}: {ref_val}'
                              f'  |  Este turno: {uso_turno}')
                else:
                    msg_ok = f'✅ {label}: {valor} (sin historial de referencia)'

                self.after(0, lambda v=valor:
                    self._vars[var_key].set(v))
                self.after(0, lambda m=msg_ok, c=uso_turno:
                    self._lbl_san_estado.config(
                        text=m,
                        foreground='green' if (c is None or c >= 0) else 'red'))

            except Exception as e:
                self.after(0, lambda m=str(e): messagebox.showerror(
                    'Error al leer respuesta', m))
                self.after(0, lambda: self._lbl_san_estado.config(
                    text='', foreground='gray'))

        threading.Thread(target=_tarea, daemon=True).start()

    # ── Bloque: valores calculados ────────────────────────────────────────────

    def _bloque_calculado(self, parent):
        f = ttk.LabelFrame(parent,
            text='Calculado automáticamente', padding=8)
        f.pack(fill='x', padx=10, pady=4)

        campos_calc = [
            ('ingreso_ventas', 'Efectivo en caja:'),
            ('a_sobre_entra',  'A sobre entra (ef. - gastos):'),
            ('queda_caja',     'Fondo en caja (referencia):'),
            ('diferencia',     'A depositar al banco:'),
        ]
        for row, (clave, label) in enumerate(campos_calc):
            var = tk.StringVar(value='—')
            self._vars[clave] = var
            ttk.Label(f, text=label).grid(row=row, column=0, sticky='w',
                                          padx=(0, 10), pady=2)
            ttk.Entry(f, textvariable=var, width=18,
                      style='Readonly.TEntry', state='readonly').grid(
                row=row, column=1, sticky='w', pady=2)

        self._lbl_diferencia = ttk.Label(f, text='')
        self._lbl_diferencia.grid(row=3, column=2, sticky='w', padx=(8, 0))

    # ── Bloque: facturas PM ───────────────────────────────────────────────────

    def _bloque_pm(self, parent):
        self._frame_pm = ttk.LabelFrame(parent,
            text='Facturas PM en efectivo (desde XMLs de SAN)',
            padding=8)
        self._frame_pm.pack(fill='x', padx=10, pady=4)

        self._lbl_pm_estado = ttk.Label(
            self._frame_pm,
            text='⏳ Leyendo XMLs CFDI...',
            foreground='gray')
        self._lbl_pm_estado.pack(anchor='w')

        # Tabla de PM
        cols = ('Folio', 'Cliente', 'Monto', 'Estado')
        self._tree_pm = ttk.Treeview(self._frame_pm, columns=cols,
                                     show='headings', height=4,
                                     selectmode='browse')
        anchos_pm = (80, 260, 100, 130)
        for col, w in zip(cols, anchos_pm):
            self._tree_pm.heading(col, text=col)
            self._tree_pm.column(col, width=w, anchor='w')
        self._tree_pm.pack(fill='x', expand=True)

        # Tag visual para facturas corregidas (pago real = tarjeta/transferencia)
        self._tree_pm.tag_configure('corregida', foreground='#b04000')

        self._lbl_pm_total = ttk.Label(self._frame_pm, text='')
        self._lbl_pm_total.pack(anchor='e', pady=(2, 0))

        # Botones
        btn_frame_pm = ttk.Frame(self._frame_pm)
        btn_frame_pm.pack(fill='x', pady=(4, 0))
        ttk.Button(btn_frame_pm, text='+ Agregar PM manualmente',
                   command=self._agregar_pm_manual).pack(side='left', padx=(0, 8))
        ttk.Button(btn_frame_pm, text='✏ Corregir forma de pago',
                   command=self._corregir_pago_pm).pack(side='left')
        ttk.Label(btn_frame_pm,
                  text='(si la factura PM fue cobrada con tarjeta o transferencia)',
                  foreground='gray', font=('Segoe UI', 7)).pack(side='left', padx=(8, 0))

        self._pm_lista = []  # lista de dicts

    # ── Bloque: productos no disponibles + notas ─────────────────────────────

    def _bloque_notas(self, parent):
        # ── Productos no disponibles (faltantes) ──────────────────────────────
        ff = ttk.LabelFrame(parent,
                            text='📦  Productos no disponibles hoy  (clientes preguntaron y no había)',
                            padding=8)
        ff.pack(fill='x', padx=10, pady=(4, 2))

        # Fila de entrada
        ttk.Label(ff, text='Producto:').grid(
            row=0, column=0, sticky='w', padx=(0, 4))
        self._entry_falt_producto = ttk.Entry(ff, width=32)
        self._entry_falt_producto.grid(row=0, column=1, sticky='w', padx=(0, 8))
        ttk.Label(ff, text='Cant. pedida:').grid(
            row=0, column=2, sticky='w', padx=(0, 4))
        self._entry_falt_cantidad = ttk.Entry(ff, width=10)
        self._entry_falt_cantidad.grid(row=0, column=3, sticky='w', padx=(0, 8))
        ttk.Button(ff, text='+ Agregar',
                   command=self._agregar_faltante).grid(
            row=0, column=4, sticky='w')
        self._entry_falt_cantidad.bind('<Return>', lambda _: self._agregar_faltante())

        # Tabla de faltantes
        self._tree_faltantes = ttk.Treeview(
            ff, columns=('producto', 'cantidad'), show='headings', height=3)
        self._tree_faltantes.heading('producto',  text='Producto')
        self._tree_faltantes.heading('cantidad',  text='Cant. pedida')
        self._tree_faltantes.column('producto',  width=330, anchor='w')
        self._tree_faltantes.column('cantidad',  width=100, anchor='w')
        self._tree_faltantes.grid(row=1, column=0, columnspan=4,
                                  sticky='ew', pady=(4, 0))

        ttk.Button(ff, text='Quitar',
                   command=self._quitar_faltante_sel).grid(
            row=1, column=4, sticky='n', padx=(4, 0))

        ttk.Label(ff, text='(anotar productos que pidieron clientes y no había en tienda)',
                  foreground='gray', font=('Segoe UI', 7)).grid(
            row=2, column=0, columnspan=5, sticky='w', pady=(2, 0))

        # Estado de confirmación de faltantes (se actualiza al confirmar o generar)
        self._lbl_faltantes_estado = ttk.Label(
            ff,
            text='⏳ Deberás confirmar si hubo productos faltantes antes de generar.',
            foreground='gray',
            font=('Segoe UI', 7, 'italic'))
        self._lbl_faltantes_estado.grid(row=3, column=0, columnspan=5, sticky='w', pady=(4, 0))

        # ── Notas ─────────────────────────────────────────────────────────────
        fn = ttk.LabelFrame(parent, text='Notas del turno', padding=8)
        fn.pack(fill='x', padx=10, pady=(2, 4))
        self._txt_notas = scrolledtext.ScrolledText(fn, height=3, width=85,
                                                    font=('Segoe UI', 9))
        self._txt_notas.pack(fill='x')

    # ── Bloque: botones de acción ────────────────────────────────────────────

    def _bloque_botones(self, parent):
        f = ttk.Frame(parent)
        f.pack(fill='x', padx=10, pady=(8, 12))

        self._lbl_estado = ttk.Label(f, text='', foreground='#1e5aa0',
                                     font=('Segoe UI', 9))
        self._lbl_estado.pack(anchor='w', pady=(0, 6))

        bframe = ttk.Frame(f)
        bframe.pack()

        ttk.Button(bframe,
                   text='📄  Generar PDF + Telegram + Correo',
                   style='Big.TButton',
                   command=self._accion_generar).pack(side='left', padx=4)

        self._btn_ticket = ttk.Button(bframe,
            text='🖨  Imprimir Ticket de Depósito',
            style='Big.TButton',
            command=self._accion_imprimir_ticket)
        self._btn_ticket.pack(side='left', padx=4)

        ttk.Button(bframe,
                   text='🖨  Reimprimir ticket guardado',
                   command=self._accion_reimprimir_ticket
        ).pack(side='left', padx=4)

        ttk.Button(bframe,
                   text='📂  Abrir carpeta',
                   command=lambda: os.startfile(RUTA_CIERRES)
                       if sys.platform == 'win32' else None
        ).pack(side='left', padx=4)

        ttk.Button(bframe,
                   text='🔗  Crear acceso directo',
                   command=self._crear_acceso_directo
        ).pack(side='left', padx=4)

        ttk.Button(bframe,
                   text='🚪  Salir',
                   command=self._salir
        ).pack(side='left', padx=4)

    # ── Crear acceso directo en Escritorio ───────────────────────────────────

    def _crear_acceso_directo(self):
        """Crea un acceso directo .lnk en el Escritorio de Windows."""
        import subprocess
        if sys.platform != 'win32':
            messagebox.showinfo('No aplica',
                                'Esta función solo está disponible en Windows.')
            return
        try:
            desktop = os.path.join(os.path.expanduser('~'), 'Desktop')
            script  = os.path.abspath(__file__)
            python  = sys.executable
            nombre_lnk = ''.join(c for c in f'Cierre de Caja {NOMBRE_CORTO}.lnk'
                                 if c not in '\\/:*?"<>|')
            # PowerShell crea el .lnk usando WScript.Shell
            ps = (
                f'$s = New-Object -ComObject WScript.Shell; '
                f'$l = $s.CreateShortcut("{desktop}\\{nombre_lnk}"); '
                f'$l.TargetPath = "{python}"; '
                f"$l.Arguments = '\"{script}\"'; "
                f'$l.WorkingDirectory = "{os.path.dirname(script)}"; '
                f'$l.Description = "Cierre de Caja - {NOMBRE_NEGOCIO}"; '
                f'$l.Save()'
            )
            result = subprocess.run(
                ['powershell', '-NoProfile', '-Command', ps],
                capture_output=True, text=True, timeout=15
            )
            if result.returncode == 0:
                messagebox.showinfo(
                    'Acceso directo creado',
                    f'Acceso directo creado en el Escritorio:\n'
                    f'"{nombre_lnk}"'
                )
            else:
                messagebox.showerror('Error',
                    f'No se pudo crear el acceso directo:\n{result.stderr[:300]}')
        except Exception as e:
            messagebox.showerror('Error', str(e))

    # ── Carga automática de datos ────────────────────────────────────────────

    def _cargar_datos_automatico(self):
        """Lanza la carga de JRN y CFDI en hilo separado para no bloquear UI."""
        t = threading.Thread(target=self._cargar_en_hilo, daemon=True)
        t.start()

    def _cargar_en_hilo(self):
        # Cargar JRN
        self.datos_jrn = cargar_datos_jrn(self.hoy)
        # Detectar cajeras activas desde los tickets del JRN
        try:
            if cargar_tickets is not None:
                todos, cortes_z_hoy = cargar_tickets(RUTAS, self.hoy, self.hoy)

                # ── Cajeras: solo las detectadas en tickets del JRN hoy
                # (evita mostrar empleados que ya no trabajan que solo
                #  persisten en config.py pero no tienen tickets recientes)
                from_tickets = sorted(set(
                    t.get('vendedor', '').strip().upper()
                    for t in todos
                    if t.get('vendedor', '').strip()
                ))
                # Si el ticket trae "Caj: NOMBRE" (quien opera la caja), esos
                # nombres van primero; los vendedores ("Vend:") después.
                cajeros = sorted(set(
                    (t.get('cajero') or '').strip().upper()
                    for t in todos if (t.get('cajero') or '').strip()))
                if cajeros:
                    from_tickets = cajeros + [v for v in from_tickets if v not in cajeros]
                # Solo empleados que aparecen hoy en el JRN (nunca config.py)
                self.cajeras_jrn = from_tickets

                # ── Frontera mañana/tarde: minutos del primer corte Z del día
                czs_hoy = sorted(
                    [cz for cz in cortes_z_hoy
                     if str(cz.get('fecha', '')) == str(self.hoy)],
                    key=lambda c: c.get('minutos', 9999)
                )
                self._corte_z_manana_min = (
                    czs_hoy[0].get('minutos', None) if czs_hoy else None
                )

                # ── Folios de tickets CAJA (excluyendo cancelados), con timestamp
                def _folio_int(t):
                    try:
                        return int(t['folio'])
                    except (KeyError, ValueError, TypeError):
                        return None

                tickets_caja = [
                    t for t in todos
                    if t.get('fuente') == 'CAJA'
                    and not t.get('es_cancelado')
                    and _folio_int(t) is not None
                    and str(t.get('folio', '?')) not in ('?', '0', '')
                ]

                if self._corte_z_manana_min is not None and len(czs_hoy) >= 3:
                    # 3 cortes Z en el día: dos en la mañana + uno en la tarde
                    # czs_hoy[0] = primer corte mañana; czs_hoy[1] = segundo corte mañana; czs_hoy[2] = tarde
                    min_c1 = self._corte_z_manana_min                    # frontera corte1/corte2
                    min_c2 = czs_hoy[1].get('minutos', min_c1 + 1)       # frontera corte2/tarde
                    self._corte_z_manana2_min = min_c2
                    tks_man  = [t for t in tickets_caja
                                if t.get('minutos', 0) <= min_c1]
                    tks_man2 = [t for t in tickets_caja
                                if min_c1 < t.get('minutos', 0) <= min_c2]
                    tks_tar  = [t for t in tickets_caja
                                if t.get('minutos', 0) > min_c2]
                elif self._corte_z_manana_min is not None and len(czs_hoy) >= 2:
                    # 2 cortes Z: mañana + tarde (caso normal)
                    minutos_corte = self._corte_z_manana_min
                    tks_man  = [t for t in tickets_caja
                                if t.get('minutos', 0) <= minutos_corte]
                    tks_man2 = []
                    tks_tar  = [t for t in tickets_caja
                                if t.get('minutos', 0) > minutos_corte]
                else:
                    # 1 corte Z o ninguno: todos los tickets aplican para cualquier turno
                    tks_man  = tickets_caja
                    tks_man2 = []
                    tks_tar  = tickets_caja

                def _rango(lst):
                    folios = [_folio_int(t) for t in lst]
                    if folios:
                        return str(min(folios)), str(max(folios)), str(len(folios))
                    return '', '', ''

                self._folio_ini_manana,  self._folio_fin_manana,  self._num_tkt_manana  = _rango(tks_man)
                self._folio_ini_manana2, self._folio_fin_manana2, self._num_tkt_manana2 = _rango(tks_man2)
                self._folio_ini_tarde,   self._folio_fin_tarde,   self._num_tkt_tarde   = _rango(tks_tar)
                # Día completo (para turno único)
                fi, ff, nt = _rango(tickets_caja)
                self._folio_inicial_jrn = fi
                self._folio_final_jrn   = ff
                self._num_tickets_jrn   = nt

        except Exception:
            self.cajeras_jrn = []
            self._folio_inicial_jrn  = ''
            self._folio_final_jrn    = ''
            self._num_tickets_jrn    = ''
            self._folio_ini_manana  = self._folio_fin_manana  = self._num_tkt_manana  = ''
            self._folio_ini_manana2 = self._folio_fin_manana2 = self._num_tkt_manana2 = ''
            self._folio_ini_tarde   = self._folio_fin_tarde   = self._num_tkt_tarde   = ''
        # Cargar CFDI
        self.datos_cfdi = cargar_datos_cfdi(self.hoy)
        # Actualizar UI en hilo principal
        self.after(0, self._actualizar_ui_datos)

    def _actualizar_ui_datos(self, skip_auto_detect=False):
        # Actualizar los tres combos con empleados del JRN (misma lista, sin config.py)
        opciones_emp   = self.cajeras_jrn           # solo los del JRN
        opciones_turno = ['INICIO DÍA', 'FIN DÍA'] + self.cajeras_jrn
        if self._cb_empleada is not None:
            self._cb_empleada['values'] = opciones_emp
        if self._cb_recibe_de is not None:
            self._cb_recibe_de['values'] = opciones_turno
        if self._cb_entrega_a is not None:
            self._cb_entrega_a['values'] = opciones_turno
        # ── Mostrar u ocultar radio button de MAÑANA 2 según cortes Z detectados ──
        if hasattr(self, '_rb_manana2'):
            if len(self.datos_jrn) >= 3:
                if not self._rb_manana2.winfo_ismapped():
                    # Insertar visualmente entre el radio de mañana y el de tarde
                    self._rb_manana2.pack(anchor='w', after=self._rb_manana)
            else:
                if self._rb_manana2.winfo_ismapped():
                    self._rb_manana2.pack_forget()
                    # Si el turno actual era manana2, regresar a mañana
                    if self.turno_var.get() == 'manana2':
                        self.turno_var.set('manana')
        # ── Auto-detectar turno desde la hora del corte Z ────────────────────
        # skip_auto_detect=True cuando se llama desde _on_turno_change para
        # que el usuario pueda cambiar turno manualmente sin que se sobreescriba
        if not skip_auto_detect:
            self._auto_detectar_turno_desde_corte_z()
        # ── Diálogo obligatorio de cajera — solo si no está confirmado y no hay uno abierto ──
        if not self._cajera_confirmada and not self._dialogo_cajera_abierto:
            self._lbl_cajera_estado.config(
                text='🔐 Confirma tu nombre y turno para continuar...',
                foreground='#8b1a00',
                font=('Segoe UI', 8, 'bold italic'))
            self.after(200, self._mostrar_dialogo_cajera)

        # Actualizar campos SAN
        if self.datos_jrn:
            cz = self.datos_jrn[0]
            if len(self.datos_jrn) > 1:
                turno = self.turno_var.get()
                if turno == 'manana':
                    idx = 0
                elif turno == 'manana2' and len(self.datos_jrn) >= 3:
                    idx = 1   # segundo corte Z del día
                else:
                    idx = -1  # tarde / único → último corte Z
                cz = self.datos_jrn[idx]

            self._vars['folio_z'].set(cz.get('folio_z', '—'))
            self._vars['hora_corte'].set(cz.get('hora_corte', '—'))
            # Total SAN (verificación)
            total_san = cz.get('total_san', 0.0) or 0.0
            self._vars['total_san'].set(f'${total_san:,.2f}')
            # Efectivo/tarjeta/transferencia calculados de tickets individuales
            ef  = cz.get('efectivo_san',       0.0) or 0.0
            tdc = cz.get('tarjeta_san',         0.0) or 0.0
            tra = cz.get('transferencia_san',   0.0) or 0.0
            dep = cz.get('depositos_realizar',  0.0) or 0.0
            self._vars['efectivo_san'].set(f'{ef:,.2f}')
            self._vars['tarjeta_san'].set(f'{tdc:,.2f}')
            self._vars['transferencia_san'].set(f'{tra:,.2f}')
            self._vars['depositos_realizar'].set(f'{dep:,.2f}')
            self._tarjetas_desglose = dict(cz.get('tarjetas_desglose') or {})
            self._lbl_tdc_desglose.config(text='   '.join(
                f'{nombre_tarjeta(n)}: ${v:,.2f}'
                for n, v in self._tarjetas_desglose.items()))
            # Auto-rellenar folios según turno
            self._rellenar_folios_por_turno(force=False)
            # Cargar referencia de contador según turno activo
            turno_carga = self.turno_var.get()
            self._contador_ref = {
                imp['hist']: self._leer_referencia_contador(imp['hist'], turno_carga)
                for imp in IMPRESORAS_CONTADOR}
            self._lbl_san_estado.config(
                text=(f'✅ {len(self.datos_jrn)} corte(s) Z encontrado(s).  '
                      f'Efectivo/tarjeta calculados automáticamente. Verifica con ticket impreso.'),
                foreground='#005500')
        else:
            self._lbl_san_estado.config(
                text='⚠️  No se encontraron cortes Z para hoy. Captura los valores manualmente.',
                foreground='orange')
            for clave in ('folio_z', 'hora_corte'):
                self._vars[clave].set('—')
            self._vars['total_san'].set('—')

        # Actualizar tabla PM
        self._actualizar_tabla_pm()
        self._recalcular()

    def _actualizar_tabla_pm(self):
        """Rellena la tabla de facturas PM con los datos CFDI."""
        for item in self._tree_pm.get_children():
            self._tree_pm.delete(item)
        self._pm_lista = []

        pm = self.datos_cfdi.get('pm_efectivo', []) if self.datos_cfdi else []

        if not pm:
            if self.datos_cfdi and not self.datos_cfdi.get('error'):
                msg = '✅ Sin facturas PM en efectivo para hoy.'
            elif self.datos_cfdi and self.datos_cfdi.get('error'):
                msg = f'⚠️  {self.datos_cfdi.get("error", "")}. Puedes agregar manualmente.'
            else:
                msg = '⚠️  No se leyeron XMLs. Puedes agregar PM manualmente.'
            self._lbl_pm_estado.config(text=msg, foreground='gray')
        # Paso 1: extraer hora_emision y acumular TODOS en _pm_lista (lista maestra)
        for f in pm:
            if not f.get('hora_emision') and f.get('hora'):
                # lector_cfdi entrega la hora del CFDI como 'hora' (HH:MM)
                f['hora_emision'] = str(f['hora'])[:5]
            if not f.get('hora_emision'):
                fh = f.get('fecha_hora', '') or f.get('fecha', '')
                if fh and 'T' in fh:
                    f['hora_emision'] = fh[11:16]
                elif fh and len(fh) >= 16 and ' ' in fh:
                    f['hora_emision'] = fh[11:16]
            self._pm_lista.append(f)

        # Paso 2: filtrar por turno activo para mostrar en treeview
        # (TARDE / ÚNICO muestran exactamente las PM que se van a contar)
        if self.turno_var.get() in ('tarde', 'unico'):
            pm_turno = self._pm_cierre_completo()
        else:
            pm_turno = self._pm_lista_para_turno()
        if pm:
            n_turno = len(pm_turno)
            n_total = len(pm)
            if n_turno < n_total:
                self._lbl_pm_estado.config(
                    text=f'✅ {n_turno} factura(s) PM de este turno ({n_total} en total en el día).',
                    foreground='green')
            else:
                self._lbl_pm_estado.config(
                    text=f'✅ {n_turno} factura(s) PM en efectivo encontrada(s).',
                    foreground='green')

        for f in pm_turno:
            hora_lbl  = f.get('hora_emision', '')
            corr      = f.get('_correccion_pago', '')   # '' = sin corrección
            estado    = f'⚠ CORREGIDO→{corr.upper()}' if corr else '✅ Efectivo'
            tag       = ('corregida',) if corr else ()
            self._tree_pm.insert('', 'end', tags=tag, values=(
                f.get('folio', ''),
                f.get('nombre_receptor', ''),
                f'${f.get("total", 0):,.2f}' + (f'  {hora_lbl}' if hora_lbl else ''),
                estado,
            ))

        self._actualizar_total_pm()

    def _actualizar_total_pm(self):
        pm_turno = self._pm_lista_para_turno()
        total_bruto = sum(f.get('total', 0) for f in pm_turno)
        # Facturas corregidas (cobradas con otro medio) se excluyen del total efectivo
        correg = sum(f.get('total', 0) for f in pm_turno
                     if f.get('_correccion_pago'))
        total_ef = total_bruto - correg
        if total_bruto:
            if correg:
                self._lbl_pm_total.config(
                    text=(f'PM bruto: ${total_bruto:,.2f}  |  '
                          f'Corregido: -${correg:,.2f}  |  '
                          f'PM efectivo neto: ${total_ef:,.2f}'),
                    foreground='#b04000', font=('Segoe UI', 8, 'bold'))
            else:
                self._lbl_pm_total.config(
                    text=f'TOTAL PM efectivo: ${total_ef:,.2f}',
                    foreground='#1e5aa0', font=('Segoe UI', 9, 'bold'))
        else:
            self._lbl_pm_total.config(text='')
        self._recalcular()

    def _pm_lista_para_turno(self, turno=None):
        """
        Filtra self._pm_lista devolviendo solo las facturas PM del turno indicado,
        usando hora_emision comparada con los límites de corte Z del día.

        'manana'  → hora_emision <= h1  (frontera primer corte Z)
        'manana2' → h1 < hora_emision <= h2  (solo cuando hay 3 cortes Z)
        'tarde'   → hora_emision > h1  (o > h2 si hay 3 cortes Z)
        'unico'   → todas (turno único, sin división horaria)
        Sin fronteras definidas → devuelve toda la lista.
        """
        if turno is None:
            turno = self.turno_var.get()

        # NOTA (v2.0): hasta v1.x las PM llegaban sin hora, así que en la práctica
        # MAÑANA recibía todas y MAÑANA 2 ninguna (todas se cuentan en la TARDE).
        # Se conserva ese reparto del dinero para no duplicar PM entre tickets
        # de depósito; la hora real se usa para la TARDE posterior a un ÚNICO y
        # para las etiquetas de turno del PDF.
        if turno == 'manana':
            return list(self._pm_lista)
        if turno == 'manana2':
            return []

        if turno == 'unico' or self._corte_z_manana_min is None:
            return list(self._pm_lista)

        def _mins_hhmm(m):
            return f'{m // 60:02d}:{m % 60:02d}'

        h1 = _mins_hhmm(self._corte_z_manana_min)
        h2 = _mins_hhmm(self._corte_z_manana2_min) if self._corte_z_manana2_min is not None else None

        def _hora(f):
            return f.get('hora_emision', '00:00') or '00:00'

        if turno == 'manana':
            return [f for f in self._pm_lista if _hora(f) <= h1]
        elif turno == 'manana2':
            if h2 is not None:
                return [f for f in self._pm_lista if h1 < _hora(f) <= h2]
            return []
        else:  # 'tarde'
            boundary = h2 if h2 is not None else h1
            return [f for f in self._pm_lista if _hora(f) > boundary]

    # ── Recalcular ────────────────────────────────────────────────────────────

    def _get_float(self, clave, default=0.0) -> float:
        try:
            s = self._vars.get(clave, tk.StringVar()).get()
            return float(s.replace(',', '').replace('$', '') or default)
        except Exception:
            return default

    def _get_float_var(self, var: 'tk.StringVar', default=0.0) -> float:
        """Lee un tk.StringVar y lo convierte a float."""
        try:
            return float(var.get().replace(',', '').replace('$', '').strip() or default)
        except Exception:
            return default

    def _recalcular(self):
        ef_base = self._get_float('efectivo_san')  # efectivo físico en caja (JRN)
        ajuste  = sum(a.get('monto', 0) for a in self._ajustes_lista)  # total correcciones cobro
        ef      = ef_base + ajuste                 # efectivo real tras correcciones
        gast = sum(g.get('monto', 0) for g in self._gastos_lista)  # gastos múltiples
        fond = self._get_float('fondo_inicial', FONDO_INICIAL)
        # PM efectivo = solo facturas del turno activo sin corrección
        pm   = sum(f.get('total', 0) for f in self._pm_lista_para_turno()
                   if not f.get('_correccion_pago'))

        # A SOBRE ENTRA = efectivo (con ajuste) + PM - gastos
        sobre = ef + pm - gast
        # Fondo: siempre queda en caja, es informativo (no forma parte del depósito)
        # efectivo_san ya es ventas puras; el fondo de apertura no entra en este cálculo
        queda = fond
        # Lo que se deposita = todo lo que "sobre entra" (ventas + PM - gastos)
        deposito = sobre

        self._vars['ingreso_ventas'].set(
            f'${ef:,.2f}' + (f'  (ajuste {ajuste:+,.2f})' if ajuste else ''))
        self._vars['a_sobre_entra'].set(f'${sobre:,.2f}')
        self._vars['queda_caja'].set(f'${queda:,.2f}')
        self._vars['diferencia'].set(f'${deposito:,.2f}')

        if deposito >= 0:
            self._lbl_diferencia.config(text='✅ A depositar', style='OK.TLabel')
        else:
            self._lbl_diferencia.config(
                text=f'⚠️  Faltante ${abs(deposito):,.2f}', style='ERR.TLabel')

    # ── Folio automático según turno ─────────────────────────────────────────

    def _rellenar_folios_por_turno(self, force: bool = False):
        """Rellena folio_inicial, folio_final y num_tickets según el turno activo.
        force=True: actualiza siempre, incluso limpiando si el turno no tiene datos.
        force=False: solo rellena campos vacíos."""
        turno = self.turno_var.get()
        if turno == 'manana':
            fi, ff, nt = self._folio_ini_manana,  self._folio_fin_manana,  self._num_tkt_manana
        elif turno == 'manana2':
            fi, ff, nt = self._folio_ini_manana2, self._folio_fin_manana2, self._num_tkt_manana2
        elif turno == 'tarde':
            fi, ff, nt = self._folio_ini_tarde,   self._folio_fin_tarde,   self._num_tkt_tarde
        else:  # único
            fi, ff, nt = self._folio_inicial_jrn, self._folio_final_jrn,  self._num_tickets_jrn

        for clave, valor in [('folio_inicial_dia', fi),
                              ('folio_final_dia',   ff),
                              ('num_tickets',        nt)]:
            v = self._vars.get(clave)
            if v is None:
                continue
            if force:
                # Siempre actualiza al cambiar turno (limpia si no hay dato)
                v.set(valor)
            elif not v.get().strip() and valor:
                # Solo rellena si el campo está vacío y tenemos valor
                v.set(valor)

    # ── Auto-detección de turno desde hora corte Z ────────────────────────────

    def _auto_detectar_turno_desde_corte_z(self):
        """Ajusta el turno automáticamente usando los cortes Z del JRN.

        La regla está en turnos.detectar_turno (probada aparte):
        • modo 'dos'   → 1 corte: por hora (antes de HORA_LIMITE_MANANA = mañana).
        • modo 'unico' → 1 corte: ÚNICO.
        • 2+ cortes    → según los cierres ya guardados hoy.
        """
        if not self.datos_jrn:
            return

        horas = [cz.get('hora_corte', '') or '' for cz in self.datos_jrn]
        turno_detectado, aviso = _turnos.detectar_turno(
            horas, self._turnos_guardados_hoy(), MODO_CORTES, HORA_LIMITE_MANANA_MIN)
        if turno_detectado is None:
            if aviso:
                self._lbl_san_estado.config(text=aviso, foreground='#bb0000')
            return

        turno_actual = self.turno_var.get()
        if turno_actual == turno_detectado:
            if aviso:
                self._lbl_san_estado.config(text=aviso, foreground='#8b4500')
            return   # Ya estaba correcto

        # Corregir y notificar
        self.turno_var.set(turno_detectado)
        self._on_turno_change()
        nombres = {'manana': 'MAÑANA', 'manana2': 'MAÑANA 2', 'tarde': 'TARDE', 'unico': 'ÚNICO'}
        hora_cz  = self.datos_jrn[0].get('hora_corte', '')
        self._lbl_san_estado.config(
            text=(f'✅ Turno auto-detectado: {nombres.get(turno_detectado, turno_detectado)}  '
                  f'(hora corte Z: {hora_cz}). '
                  f'Puedes cambiarlo manualmente si es necesario.'
                  + (f'\n{aviso}' if aviso else '')),
            foreground='#005500')

    def _turnos_guardados_hoy(self) -> set:
        """Turnos que ya tienen JSON de cierre guardado para hoy."""
        return {t for t in ('manana', 'manana2', 'tarde', 'unico')
                if os.path.exists(ruta_json(t, self.hoy))}

    def _pm_cierre_completo(self) -> list:
        """PM para TARDE / ÚNICO: todas las del día, salvo que hoy ya exista un
        cierre ÚNICO (sin MAÑANA): entonces solo las que NO se reportaron en ese
        cierre ÚNICO (se comparan por folio)."""
        if (self.turno_var.get() == 'tarde' and
                _turnos.pm_tarde_solo_despues_del_primer_corte(self._turnos_guardados_hoy())):
            previo = cargar_json(ruta_json('unico', self.hoy)) or {}
            ya = {str(p.get('folio', '')) for p in previo.get('pm_lista', [])}
            return [p for p in self._pm_lista if str(p.get('folio', '')) not in ya]
        return list(self._pm_lista)

    # ── Diálogo de confirmación obligatoria de cajera ────────────────────────

    def _mostrar_dialogo_cajera(self):
        """Diálogo de primer plano que obliga a la cajera a confirmar su nombre y turno.

        Se muestra SIEMPRE al terminar de leer el JRN, sin importar cuántas
        cajeras se detectaron. No se puede cerrar sin confirmar.
        """
        # Guard: no abrir si ya hay uno en pantalla o si ya fue confirmado
        if self._dialogo_cajera_abierto or self._cajera_confirmada:
            return
        self._dialogo_cajera_abierto = True

        nombres = {'manana': '☀ MAÑANA', 'manana2': '☀☀ MAÑANA 2',
                   'tarde': '🌙 TARDE', 'unico': '📅 ÚNICO'}

        win = tk.Toplevel(self)
        win.title('Confirmar cajera y turno')
        win.grab_set()
        win.attributes('-topmost', True)
        win.resizable(False, False)
        win.protocol('WM_DELETE_WINDOW', lambda: None)   # deshabilita el botón X

        # Centrar sobre la ventana principal
        self.update_idletasks()
        x = self.winfo_x() + (self.winfo_width()  - 420) // 2
        y = self.winfo_y() + (self.winfo_height() - 320) // 2
        alto_dialogo = 380 if len(self.datos_jrn) >= 3 else 340
        if MODO_CORTES == 'unico':
            alto_dialogo += 20
        win.geometry(f'420x{alto_dialogo}+{x}+{y}')

        # ── Encabezado ────────────────────────────────────────────────────────
        hdr = tk.Frame(win, bg='#1e3a5f', height=48)
        hdr.pack(fill='x')
        tk.Label(hdr,
                 text='🔐  Confirmar cajera en turno',
                 bg='#1e3a5f', fg='white',
                 font=('Segoe UI', 12, 'bold')).pack(pady=10)

        body = ttk.Frame(win)
        body.pack(fill='both', expand=True, padx=20, pady=12)

        # ── Empleada ──────────────────────────────────────────────────────────
        ttk.Label(body, text='Cajera que realiza este cierre:',
                  font=('Segoe UI', 9, 'bold')).grid(
            row=0, column=0, columnspan=2, sticky='w', pady=(0, 4))

        emp_var = tk.StringVar()
        # Pre-seleccionar si ya hay un valor en el formulario
        emp_actual = self._vars.get('empleada', tk.StringVar()).get().strip()
        if emp_actual:
            emp_var.set(emp_actual)
        elif len(self.cajeras_jrn) == 1:
            emp_var.set(self.cajeras_jrn[0])

        cb_emp = ttk.Combobox(body, textvariable=emp_var,
                              values=self.cajeras_jrn, width=28,
                              font=('Segoe UI', 10))
        cb_emp.grid(row=1, column=0, columnspan=2, sticky='w', pady=(0, 12))
        cb_emp.focus_set()

        if self.cajeras_jrn:
            ttk.Label(body,
                      text=f'Detectadas hoy en el JRN: {", ".join(self.cajeras_jrn)}',
                      foreground='gray', font=('Segoe UI', 7)).grid(
                row=2, column=0, columnspan=2, sticky='w', pady=(0, 8))
        else:
            ttk.Label(body,
                      text='⚠ No se detectaron cajeras en el JRN de hoy. Escríbelo manualmente.',
                      foreground='#b04000', font=('Segoe UI', 7)).grid(
                row=2, column=0, columnspan=2, sticky='w', pady=(0, 8))

        # ── Turno ─────────────────────────────────────────────────────────────
        ttk.Label(body, text='Turno de este cierre:',
                  font=('Segoe UI', 9, 'bold')).grid(
            row=3, column=0, columnspan=2, sticky='w', pady=(0, 4))

        turno_local = tk.StringVar(value=self.turno_var.get())
        turno_frame = ttk.Frame(body)
        turno_frame.grid(row=4, column=0, columnspan=2, sticky='w', pady=(0, 12))
        # Incluir MAÑANA 2 solo en días con 3 cortes Z
        opciones_dialogo = [('☀  MAÑANA',    'manana'),
                            ('🌙  TARDE',     'tarde'),
                            ('📅  ÚNICO',     'unico')]
        if len(self.datos_jrn) >= 3:
            opciones_dialogo.insert(1, ('☀☀ MAÑANA 2  (segundo corte del día)', 'manana2'))
        for texto, valor in opciones_dialogo:
            ttk.Radiobutton(turno_frame, text=texto,
                            variable=turno_local, value=valor).pack(
                anchor='w', pady=1)
        if MODO_CORTES == 'unico':
            ttk.Label(turno_frame,
                      text='Si hoy habrá 2 cortes Z, elige MAÑANA en el primero.',
                      foreground='gray', font=('Segoe UI', 7)).pack(anchor='w')

        # ── Botón confirmar ───────────────────────────────────────────────────
        lbl_error = ttk.Label(body, text='', foreground='red',
                              font=('Segoe UI', 8))
        lbl_error.grid(row=5, column=0, columnspan=2, sticky='w')

        def confirmar():
            nombre = emp_var.get().strip().upper()
            if not nombre:
                lbl_error.config(text='⚠ El nombre de la cajera es obligatorio.')
                cb_emp.focus_set()
                return
            # Marcar confirmado ANTES de cualquier llamada que pueda re-disparar el diálogo
            self._cajera_confirmada = True
            self._dialogo_cajera_abierto = False
            turno_elegido = turno_local.get()
            turno_txt = nombres.get(turno_elegido, turno_elegido)
            # Aplicar al formulario principal
            self._vars['empleada'].set(nombre)
            self.turno_var.set(turno_elegido)
            # Cerrar ventana antes de _on_turno_change para evitar re-entradas
            win.destroy()
            self._on_turno_change()
            self._lbl_cajera_estado.config(
                text=f'✅  {nombre}  ·  {turno_txt}  — confirmado',
                foreground='#005500',
                font=('Segoe UI', 8, 'bold'))

        ttk.Button(body, text='✔  Confirmar y continuar',
                   style='Big.TButton',
                   command=confirmar).grid(
            row=6, column=0, columnspan=2, pady=(4, 0))

    # ── Cambio de turno ───────────────────────────────────────────────────────

    def _on_turno_change(self):
        turno = self.turno_var.get()
        if turno == 'manana':
            self._vars.get('recibe_de', tk.StringVar()).set('INICIO DÍA')
        elif turno == 'tarde':
            self._vars.get('entrega_a', tk.StringVar()).set('FIN DÍA')
        elif turno == 'unico':
            self._vars.get('recibe_de', tk.StringVar()).set('INICIO DÍA')
            self._vars.get('entrega_a', tk.StringVar()).set('FIN DÍA')
        # manana2: sin valores automáticos de recibe_de / entrega_a (la cajera los llena)
        # Actualizar texto del botón de ticket según turno
        if hasattr(self, '_btn_ticket'):
            if turno == 'manana':
                self._btn_ticket.config(text='🖨  Ticket de Sobre (Mañana)')
            elif turno == 'manana2':
                self._btn_ticket.config(text='🖨  Ticket de Sobre (Mañana 2)')
            else:
                self._btn_ticket.config(text='🖨  Imprimir Ticket de Depósito')
        # Actualizar folios según nuevo turno seleccionado
        self._rellenar_folios_por_turno(force=True)
        # Reseleccionar corte Z si hay más de uno
        # skip_auto_detect=True para que el usuario pueda cambiar turno manualmente
        if len(self.datos_jrn) > 1:
            self._actualizar_ui_datos(skip_auto_detect=True)

    # ── Agregar PM manual ────────────────────────────────────────────────────

    def _agregar_pm_manual(self):
        win = tk.Toplevel(self)
        win.title('Agregar Factura PM')
        win.grab_set()
        win.resizable(False, False)
        win.configure(bg='#f0f4fa')

        campos = [
            ('folio',            'Folio (interno SAN):'),
            ('nombre_receptor',  'Cliente:'),
            ('total',            'Total ($):'),
            ('hora_emision',     'Hora emisión (HH:MM):'),
        ]
        vs = {}
        for row, (c, lbl) in enumerate(campos):
            ttk.Label(win, text=lbl).grid(row=row, column=0, padx=10, pady=4,
                                          sticky='w')
            v = tk.StringVar()
            if c == 'hora_emision':
                v.set(datetime.now().strftime('%H:%M'))
            ttk.Entry(win, textvariable=v, width=35).grid(row=row, column=1,
                                                           padx=10, pady=4)
            vs[c] = v
        ttk.Label(win, text='(hora de la factura; ayuda a asignarla al turno correcto)',
                  foreground='gray', font=('Segoe UI', 7)).grid(
            row=len(campos), column=0, columnspan=2, padx=10, sticky='w')

        def guardar():
            try:
                total = float(vs['total'].get().replace(',', '') or 0)
            except ValueError:
                messagebox.showerror('Error', 'El monto no es válido.',
                                     parent=win)
                return
            self._pm_lista.append({
                'folio':             vs['folio'].get(),
                'nombre_receptor':   vs['nombre_receptor'].get(),
                'total':             total,
                'hora_emision':      vs['hora_emision'].get().strip() or datetime.now().strftime('%H:%M'),
                'forma_pago_nombre': 'Efectivo (manual)',
            })
            self._tree_pm.insert('', 'end', values=(
                vs['folio'].get(),
                vs['nombre_receptor'].get(),
                f'${total:,.2f}',
                '✅ Efectivo',
            ))
            self._actualizar_total_pm()
            win.destroy()

        ttk.Button(win, text='Agregar', command=guardar).grid(
            row=len(campos), column=0, columnspan=2, pady=10)

    # ── Corrección de forma de pago PM ───────────────────────────────────────

    def _corregir_pago_pm(self):
        """Marca una factura PM como cobrada con tarjeta/transferencia (no efectivo).

        Efecto: la factura se excluye del total PM efectivo y queda visible
        en la tabla con el tag 'corregida' para referencia en el PDF.
        """
        sel = self._tree_pm.selection()
        if not sel:
            messagebox.showinfo(
                'Selección requerida',
                'Selecciona la factura PM que deseas corregir en la tabla.',
                parent=self)
            return

        # Obtener datos del item seleccionado
        item_id  = sel[0]
        vals     = self._tree_pm.item(item_id, 'values')
        folio    = vals[0] if vals else ''
        cliente  = vals[1] if len(vals) > 1 else ''
        monto    = vals[2] if len(vals) > 2 else ''
        estado   = vals[3] if len(vals) > 3 else ''

        # Si ya está corregida, preguntar si desea revertir
        if estado.startswith('⚠'):
            if messagebox.askyesno(
                'Ya corregida',
                f'La factura {folio} ya está marcada como corregida.\n'
                '¿Deseas revertirla a su estado original (Efectivo)?',
                parent=self):
                # Revertir
                for f in self._pm_lista:
                    if f.get('folio', '') == folio:
                        f.pop('_correccion_pago', None)
                        break
                self._tree_pm.item(item_id, tags=(), values=(folio, cliente, monto, '✅ Efectivo'))
                self._actualizar_total_pm()
            return

        # Elegir forma de pago real
        win = tk.Toplevel(self)
        win.title('Corregir forma de pago')
        win.grab_set()
        win.resizable(False, False)

        ttk.Label(win, text=f'Factura: {folio}  |  {cliente}  |  {monto}',
                  font=('Segoe UI', 9, 'bold')).pack(padx=12, pady=(10, 2))
        ttk.Label(win,
                  text='¿Con qué se cobró realmente esta factura PM?',
                  foreground='#5a2000').pack(padx=12, pady=(0, 8))

        forma_var = tk.StringVar(value='tarjeta')
        frm = ttk.Frame(win)
        frm.pack(padx=12, pady=(0, 8))
        for texto, valor in [('Tarjeta de crédito/débito', 'tarjeta'),
                              ('Transferencia bancaria',    'transferencia')]:
            ttk.Radiobutton(frm, text=texto, variable=forma_var,
                            value=valor).pack(anchor='w')

        ttk.Label(win,
                  text='La factura quedará marcada en el PDF.\n'
                       'El monto se quitará del total PM efectivo.',
                  foreground='gray', font=('Segoe UI', 7)).pack(padx=12, pady=(0, 6))

        def aplicar():
            forma = forma_var.get()
            # Marcar en _pm_lista
            for f in self._pm_lista:
                if f.get('folio', '') == folio:
                    f['_correccion_pago'] = forma
                    break
            # Actualizar visual en treeview
            etiqueta = f'⚠ CORREGIDO→{forma.upper()}'
            self._tree_pm.item(item_id, tags=('corregida',),
                               values=(folio, cliente, monto, etiqueta))
            self._actualizar_total_pm()
            win.destroy()

        btn_f = ttk.Frame(win)
        btn_f.pack(pady=(0, 10))
        ttk.Button(btn_f, text='Aplicar corrección', command=aplicar).pack(side='left', padx=4)
        ttk.Button(btn_f, text='Cancelar', command=win.destroy).pack(side='left', padx=4)

    # ── Recopilar datos del formulario ────────────────────────────────────────

    def _get_datos_turno(self) -> dict | None:
        """Recoge todos los campos del form y valida. Retorna dict o None."""
        turno    = self.turno_var.get()
        empleada = self._vars['empleada'].get().strip()
        h_ent    = self._vars['hora_entrada'].get().strip()
        h_sal    = self._vars['hora_salida'].get().strip()

        if not empleada:
            messagebox.showerror('Falta dato', 'El nombre de la empleada es obligatorio.')
            return None
        if not h_ent:
            messagebox.showerror('Falta dato', 'La hora de entrada es obligatoria.')
            return None
        if not h_sal:
            messagebox.showerror('Falta dato', 'La hora de salida es obligatoria.')
            return None

        ajuste  = sum(a.get('monto', 0) for a in self._ajustes_lista)
        ef_base = self._get_float('efectivo_san')
        ef      = ef_base + ajuste              # efectivo real tras correcciones de cobro
        tdc_base= self._get_float('tarjeta_san')
        tdc     = tdc_base - ajuste             # tarjeta real (inversa al ajuste total)
        tra     = self._get_float('transferencia_san')
        dep     = self._get_float('depositos_realizar')
        gast    = sum(g.get('monto', 0) for g in self._gastos_lista)
        fond    = self._get_float('fondo_inicial', FONDO_INICIAL)

        return {
            'turno':              turno,
            'turno_label':        {'manana': 'MAÑANA', 'manana2': 'MAÑANA 2',
                                   'unico': 'TURNO ÚNICO'}.get(turno, 'TARDE'),
            'empleada':           empleada.upper(),
            'hora_entrada':       h_ent,
            'hora_salida':        h_sal,
            'recibe_de':          self._vars['recibe_de'].get().strip(),
            'entrega_a':          self._vars['entrega_a'].get().strip(),
            'fondo_inicial':      fond,
            'efectivo_san':       ef,           # efectivo con ajustes aplicados
            'tarjeta_san':        tdc,          # tarjeta con ajuste inverso
            'transferencia_san':  tra,
            'tarjetas_desglose':  dict(self._tarjetas_desglose),   # según corte Z
            'depositos_realizar': dep,
            'ajuste_efectivo':    ajuste,       # total ajuste (compat. legado)
            'ajustes_lista':      [{'descripcion': a['descripcion'], 'monto': a['monto']}
                                   for a in self._ajustes_lista],
            'gastos_monto':       gast,
            'gastos_lista':       [{'concepto': g['concepto'], 'monto': g['monto']}
                                   for g in self._gastos_lista],
            'notas':              self._txt_notas.get('1.0', 'end').strip(),
            'faltantes_lista':    [{'producto': f['producto'], 'cantidad': f.get('cantidad', '')}
                                   for f in self._faltantes_lista],
            'folio_z':            self._vars['folio_z'].get().replace('—', ''),
            'folio_inicial_dia':  self._vars.get('folio_inicial_dia', tk.StringVar()).get().strip(),
            'folio_final_dia':    self._vars.get('folio_final_dia',   tk.StringVar()).get().strip(),
            'num_tickets':        self._vars.get('num_tickets',       tk.StringVar()).get().strip(),
            **{imp['campo']: self._vars.get(imp['campo'], tk.StringVar()).get().strip()
               for imp in IMPRESORAS_CONTADOR},
            **{imp['campo_ayer']: self._leer_referencia_contador(imp['hist'], turno)
               for imp in IMPRESORAS_CONTADOR},
            'copias_corteZ':      self._copias_corteZ(),
            'fecha_str':          self.hoy_str_fmt,
            # PM se contabiliza en tarde, único y manana2 (cada corte tiene sus propias facturas PM)
            # Solo facturas sin corrección se cuentan como efectivo
            # total_pm_efectivo: para tarde/único = TODA la PM del día (incluye mañana y mañana2)
            # para manana2 = solo las PM de ese período
            'total_pm_efectivo':  sum(p.get('total', 0) for p in
                                      (self._pm_cierre_completo() if turno in ('tarde', 'unico')
                                       else self._pm_lista_para_turno(turno))
                                      if not p.get('_correccion_pago'))
                                  if turno in ('tarde', 'unico', 'manana2') else 0.0,
            # a_sobre_entra = efectivo (con ajuste) - gastos (SIN PM); PM se suma en totales globales
            'a_sobre_entra':      ef - gast,
            # Lista completa de facturas PM persistida en el JSON para restauración futura
            'pm_lista':           [{'folio':             p.get('folio', ''),
                                    'nombre_receptor':   p.get('nombre_receptor', ''),
                                    'total':             p.get('total', 0),
                                    'hora_emision':      p.get('hora_emision', ''),
                                    'forma_pago_nombre': p.get('forma_pago_nombre', ''),
                                    'turno_pm':          p.get('turno_pm', turno),
                                    'correccion_pago':   p.get('_correccion_pago', '')}
                                   for p in (self._pm_cierre_completo() if turno in ('tarde', 'unico')
                                             else self._pm_lista_para_turno(turno))]
                                  if turno in ('tarde', 'unico', 'manana2') else [],
        }

    # ── Diálogo: confirmación obligatoria de productos faltantes ─────────────

    def _mostrar_dialogo_faltantes(self):
        """
        Muestra un diálogo modal que obliga a la cajera a confirmar:
          • Si hubo productos faltantes → debe haber ≥ 1 en la lista
          • Si NO hubo → confirma explícitamente
        Retorna True si quedó confirmado (o ya lo estaba), False si se canceló.
        """
        if self._faltantes_confirmados:
            return True

        hay_en_lista = len(self._faltantes_lista) > 0

        win = tk.Toplevel(self)
        win.title('Productos faltantes del día')
        win.grab_set()
        win.attributes('-topmost', True)
        win.resizable(False, False)
        win.protocol('WM_DELETE_WINDOW', lambda: None)
        self.update_idletasks()
        x = self.winfo_x() + (self.winfo_width() - 440) // 2
        y = self.winfo_y() + (self.winfo_height() - 310) // 2
        win.geometry(f'440x310+{x}+{y}')

        hdr = tk.Frame(win, bg='#8b4500', height=48)
        hdr.pack(fill='x')
        tk.Label(hdr, text='📦  Productos no disponibles hoy',
                 bg='#8b4500', fg='white',
                 font=('Segoe UI', 12, 'bold')).pack(pady=10)

        body = ttk.Frame(win)
        body.pack(fill='both', expand=True, padx=20, pady=12)

        # Pregunta principal
        ttk.Label(body,
                  text='¿Hubo productos que pidieron clientes\n'
                       'y NO había en tienda hoy?',
                  font=('Segoe UI', 10, 'bold'),
                  justify='center').pack(pady=(0, 8))

        # Resumen de lo ya anotado
        if hay_en_lista:
            resumen = ttk.Label(
                body,
                text=f'✅  Ya tienes {len(self._faltantes_lista)} producto(s) anotado(s).\n'
                     f'Al confirmar "SÍ" quedarán registrados en el reporte.',
                foreground='#005500',
                font=('Segoe UI', 8, 'bold'),
                justify='center')
            resumen.pack(pady=(0, 8))
        else:
            resumen = ttk.Label(
                body,
                text='ℹ  La lista está vacía.\n'
                     'Si eliges "SÍ HUBO", primero cierra este diálogo\n'
                     'y anota los productos en la sección de faltantes.',
                foreground='#8b4500',
                font=('Segoe UI', 8),
                justify='center')
            resumen.pack(pady=(0, 8))

        lbl_error = ttk.Label(body, text='', foreground='red',
                              font=('Segoe UI', 8))
        lbl_error.pack()

        resultado = {'valor': None}

        def confirmar_si():
            if not self._faltantes_lista:
                lbl_error.config(
                    text='⚠ Cierra este diálogo y anota al menos\n'
                         'un producto faltante antes de continuar.')
                return
            resultado['valor'] = 'si'
            self._faltantes_confirmados = True
            self._sin_faltantes_hoy = False
            self._lbl_faltantes_estado.config(
                text=f'✅  {len(self._faltantes_lista)} producto(s) faltante(s) confirmados en el reporte.',
                foreground='#005500',
                font=('Segoe UI', 7, 'bold'))
            win.destroy()

        def confirmar_no():
            resultado['valor'] = 'no'
            self._faltantes_confirmados = True
            self._sin_faltantes_hoy = True
            self._lbl_faltantes_estado.config(
                text='✅  Confirmado: NO hubo productos faltantes hoy.',
                foreground='#005500',
                font=('Segoe UI', 7, 'bold'))
            win.destroy()

        def cancelar():
            resultado['valor'] = 'cancelar'
            win.destroy()

        btn_frame = ttk.Frame(body)
        btn_frame.pack(pady=(8, 0))
        ttk.Button(btn_frame, text='✔  SÍ HUBO faltantes',
                   command=confirmar_si).pack(side='left', padx=(0, 8))
        ttk.Button(btn_frame, text='✘  NO hubo faltantes',
                   command=confirmar_no).pack(side='left', padx=(0, 8))
        ttk.Button(btn_frame, text='Cancelar',
                   command=cancelar).pack(side='left')

        win.wait_window()
        return self._faltantes_confirmados

    # ── Acción: Generar PDF + Telegram + Correo ───────────────────────────────

    def _accion_generar(self):
        # Verificar que la cajera fue confirmada; si no, mostrar diálogo primero
        nombre_actual = self._vars.get('empleada', tk.StringVar()).get().strip()
        if not self._cajera_confirmada or not nombre_actual:
            messagebox.showwarning(
                'Cajera no confirmada',
                'Debes confirmar el nombre de la cajera y el turno\n'
                'antes de generar el reporte.',
                parent=self)
            self._mostrar_dialogo_cajera()
            # Si después del diálogo sigue sin confirmarse, cancelar
            if not self._cajera_confirmada:
                return

        # Confirmación obligatoria de productos faltantes del día
        if not self._faltantes_confirmados:
            if not self._mostrar_dialogo_faltantes():
                return   # cancelado sin confirmar

        datos_este = self._get_datos_turno()
        if datos_este is None:
            return

        self._lbl_estado.config(text='⏳ Generando reporte...',
                                foreground='#1e5aa0')
        self.update()

        turno = datos_este['turno']

        # ── PROTECCIÓN ANTI-SOBREESCRITURA ────────────────────────────────────
        ruta_j = ruta_json(turno, self.hoy)
        if os.path.exists(ruta_j):
            _nombres_t = {'manana': 'MAÑANA', 'manana2': 'MAÑANA 2',
                          'tarde': 'TARDE', 'unico': 'ÚNICO'}
            nombre_t = _nombres_t.get(turno, turno.upper())
            continuar = messagebox.askyesno(
                '⚠ Cierre ya existe — posible sobreescritura',
                f'Ya existe un cierre guardado para el turno {nombre_t} '
                f'del día {self.hoy.strftime("%d/%m/%Y")}.\n\n'
                f'Si continúas, los datos anteriores de {nombre_t} '
                f'se PERDERÁN permanentemente.\n\n'
                f'¿Estás segura de que deseas reemplazar ese cierre?\n\n'
                f'Pulsa "No" si quieres verificar el turno seleccionado '
                f'antes de continuar.',
                icon='warning',
                parent=self
            )
            if not continuar:
                self._lbl_estado.config(
                    text=f'⚠ Operación cancelada. Verifica el turno seleccionado.',
                    foreground='#bb5500')
                return
        # ──────────────────────────────────────────────────────────────────────

        # ── Restaurar facturas PM del cierre anterior si no hay PM en sesión ──
        # Cuando se regenera un PDF sin haber cargado XMLs CFDI (ej. la app se
        # abrió solo para regenerar), self._pm_lista puede estar vacía aunque
        # el JSON anterior sí tenga facturas PM.  Las restauramos automáticamente
        # para que el nuevo PDF y Telegram incluyan los totales correctos.
        # Para tarde/único checar toda la lista; para manana2 solo el período específico
        _pm_vacio = (not self._pm_lista) if turno in ('tarde', 'unico') else (not self._pm_lista_para_turno(turno))
        if turno in ('tarde', 'unico', 'manana2') and _pm_vacio:
            _datos_previos = cargar_json(ruta_j) if os.path.exists(ruta_j) else None
            if _datos_previos and _datos_previos.get('pm_lista'):
                _n_rest = len(_datos_previos['pm_lista'])
                for _p in _datos_previos['pm_lista']:
                    self._pm_lista.append({
                        'folio':             _p.get('folio', ''),
                        'nombre_receptor':   _p.get('nombre_receptor', ''),
                        'total':             _p.get('total', 0),
                        'hora_emision':      _p.get('hora_emision', ''),
                        'forma_pago_nombre': _p.get('forma_pago_nombre', ''),
                        '_correccion_pago':  _p.get('correccion_pago', ''),
                        'turno_pm':          _p.get('turno_pm', turno),
                    })
                # Actualizar datos_este con los PM restaurados
                datos_este['total_pm_efectivo'] = sum(
                    _p.get('total', 0) for _p in _datos_previos['pm_lista']
                    if not _p.get('correccion_pago'))
                datos_este['pm_lista'] = _datos_previos['pm_lista']
                self._lbl_estado.config(
                    text=f'ℹ️  {_n_rest} factura(s) PM restauradas del cierre anterior.',
                    foreground='#005500')
                self.update()
        # ───────────────────────────────────────────────────────────────────────

        # Guardar JSON de este turno
        guardar_json(datos_este, ruta_j)

        # Si es tarde, intentar cargar datos de mañana (y manana2) para PDF combinado
        # Si es único (dom/festivo), solo hay un turno — no buscar mañana
        turnos_pdf = [datos_este]
        if turno == 'tarde':
            datos_man  = cargar_json(ruta_json('manana',  self.hoy))
            datos_man2 = cargar_json(ruta_json('manana2', self.hoy))
            if datos_man and datos_man2:
                # Día con 3 cortes Z: MAÑANA + MAÑANA 2 + TARDE en el mismo PDF
                turnos_pdf = [datos_man, datos_man2, datos_este]
            elif datos_man:
                turnos_pdf = [datos_man, datos_este]

        # PM efectivo
        # - TARDE y ÚNICO (PDF del día completo): se incluyen TODAS las PM del día
        #   para que el gran total refleje correctamente el efectivo PM recibido,
        #   independientemente de en qué turno se emitió la factura.
        # - MAÑANA 2: solo las PM del período de ese turno.
        # - MAÑANA: sin PM (rara vez hay facturas PM antes del primer corte Z).
        if turno in ('tarde', 'unico'):
            pm_pdf = [dict(p) for p in self._pm_cierre_completo()]  # todas las del día
        elif turno == 'manana2':
            pm_pdf = [dict(p) for p in self._pm_lista_para_turno('manana2')]
        else:
            pm_pdf = []
        # El total a mostrar en el PDF y Telegram es solo el efectivo neto (sin correcciones)
        total_pm = sum(p.get('total', 0) for p in pm_pdf if not p.get('_correccion_pago'))

        # Asignar turno_pm para saber en qué columna mostrar cada factura en el PDF
        if turno in ('tarde', 'unico') and turnos_pdf and len(turnos_pdf) > 1:
            # h1 = límite del primer turno (MAÑANA), h2 = límite de MAÑANA 2 (si existe)
            h1 = turnos_pdf[0].get('hora_salida', '') or ''
            h2 = turnos_pdf[1].get('hora_salida', '') if len(turnos_pdf) >= 3 else ''
            for p in pm_pdf:
                p_hora = p.get('hora_emision', '99:99') or '99:99'
                if h1 and p_hora <= h1:
                    p['turno_pm'] = 'MAÑANA'
                elif h2 and p_hora <= h2:
                    p['turno_pm'] = 'MAÑANA 2'
                else:
                    p['turno_pm'] = 'TARDE'

        # ── Generar PDF ────────────────────────────────────────
        ruta_p = ruta_pdf(turno, self.hoy)
        errores = []

        if generar_pdf:
            try:
                generar_pdf(
                    turnos_raw   = turnos_pdf,
                    facturas_pm  = pm_pdf,
                    total_pm     = total_pm,
                    fecha        = self.hoy,
                    ruta_salida  = ruta_p,
                    negocio      = NOMBRE_NEGOCIO,
                    logo_path    = LOGO_EMPRESA,
                )
                # Abrir PDF automáticamente en el visor predeterminado
                if sys.platform == 'win32':
                    def _abrir_pdf(ruta=ruta_p):
                        try:
                            os.startfile(ruta)   # abre en visor PDF predeterminado
                        except OSError:
                            pass
                    threading.Thread(target=_abrir_pdf, daemon=True).start()
            except Exception as e:
                errores.append(f'PDF: {e}')
        else:
            errores.append('generar_pdf_cierre.py / mini_fpdf.py no disponible (revisa que esten en la carpeta del programa)')

        # Guardar JSON con ruta del PDF
        datos_este['ruta_pdf'] = ruta_p
        guardar_json(datos_este, ruta_j)

        # Copia exacta del ticket de este cierre (para reimprimirlo después,
        # aunque se cierre el programa y se pierdan los gastos de la pantalla)
        try:
            _dt = datos_ticket_para(turno, datos_este, self._pm_para_ticket(turno),
                                    self.hoy_str_fmt)
            _dt['generado'] = datetime.now().strftime('%d/%m/%Y %H:%M')
            guardar_ticket_json(_dt, turno, self.hoy, impreso=False)
        except Exception as e:
            errores.append(f'Copia del ticket: {e}')

        # ── Telegram ───────────────────────────────────────────
        if enviar_reporte and TELEGRAM_TOKEN and TELEGRAM_CHAT_ID:
            try:
                turno_lbl = datos_este['turno_label']
                emp       = datos_este['empleada']
                ef        = datos_este['efectivo_san']
                tdc       = datos_este['tarjeta_san']
                gast      = datos_este['gastos_monto']
                folio_z   = datos_este['folio_z']

                # Descripción de gastos desde lista (nuevo) o campo legado
                glst      = datos_este.get('gastos_lista', [])
                if glst:
                    gast_desc = ', '.join(
                        f"{g['concepto']} ${g['monto']:,.2f}" for g in glst)
                else:
                    gast_desc = datos_este.get('gastos_descripcion', '')

                tra = datos_este.get('transferencia_san', 0.0)
                total_venta = ef + tdc + tra + total_pm
                # A depositar = ef + PM - gastos (el fondo siempre queda en caja, no se deposita)
                a_depositar = ef + total_pm - gast
                msg = (
                    f"Cierre {turno_lbl} - {self.hoy_str_fmt}\n"
                    f"Empleada: {emp}\n"
                    f"Folio Z:  {folio_z}\n"
                    f"Ventas totales: ${total_venta:,.2f}\n"
                    f"  Efectivo:      ${ef:,.2f}\n"
                    f"  Tarjeta:       ${tdc:,.2f}\n"
                )
                for _n, _v in (datos_este.get('tarjetas_desglose') or {}).items():
                    msg += f"    {nombre_tarjeta(_n)}: ${_v:,.2f}\n"
                if tra:
                    msg += f"  Transferencia: ${tra:,.2f}\n"
                if total_pm:
                    msg += f"  PM (facturas): ${total_pm:,.2f}\n"
                if gast:
                    msg += f"Gastos:   ${gast:,.2f} ({gast_desc})\n"
                flst = datos_este.get('faltantes_lista', [])
                if flst:
                    prods = ', '.join(
                        f['producto'] + (f' ({f["cantidad"]})' if f.get('cantidad') else '')
                        for f in flst
                    )
                    msg += f"📦 Productos no disp.: {prods}\n"
                # Desglose de depósito (para que el cálculo sea verificable)
                msg += "─────────────────────\n"
                if gast:
                    msg += f"Gastos:  -${gast:,.2f}\n"
                msg += f"💰 A depositar: ${a_depositar:,.2f}\n"

                enviar_reporte(TELEGRAM_TOKEN, TELEGRAM_CHAT_ID,
                               msg, ruta_p if os.path.isfile(ruta_p) else '')
            except Exception as e:
                errores.append(f'Telegram: {e}')

        # ── Correo ─────────────────────────────────────────────
        if (enviar_cierre and EMAIL_REMITENTE and
                EMAIL_PASSWORD and EMAIL_DESTINO):
            try:
                asunto = construir_asunto(
                    self.hoy_str_fmt, datos_este['turno_label'], NOMBRE_NEGOCIO)
                cuerpo = construir_cuerpo(datos_este, NOMBRE_NEGOCIO)
                ok, err = enviar_cierre(
                    EMAIL_REMITENTE, EMAIL_PASSWORD, EMAIL_DESTINO,
                    asunto, cuerpo,
                    smtp_host=EMAIL_SMTP_HOST,
                    smtp_port=EMAIL_SMTP_PORT,
                    adjunto=ruta_p,
                )
                if not ok:
                    errores.append(f'Correo: {err}')
            except Exception as e:
                errores.append(f'Correo: {e}')

        # ── Resultado ──────────────────────────────────────────
        if errores:
            resumen_err = '\n'.join(errores)
            messagebox.showwarning('Completado con advertencias',
                f'Reporte generado. Algunos pasos fallaron:\n\n{resumen_err}\n\n'
                f'El PDF se guardó en:\n{ruta_p}')
            self._lbl_estado.config(
                text=f'⚠️  Generado con advertencias. PDF: {os.path.basename(ruta_p)}',
                foreground='orange')
        else:
            msg_ok = f'✅ Reporte generado. PDF: {os.path.basename(ruta_p)}'
            if os.path.isfile(ruta_p):
                msg_ok += '  •  Enviado por Telegram'
                if EMAIL_REMITENTE:
                    msg_ok += ' y correo'
            messagebox.showinfo('Listo', f'Cierre de turno completado.\n\n'
                                         f'PDF guardado en:\n{ruta_p}')
            self._lbl_estado.config(text=msg_ok, foreground='green')

    # ── Acción: imprimir ticket de depósito ───────────────────────────────────

    # ── Salir (botón y X de la ventana) ──────────────────────────────────────

    def _pendientes_al_salir(self) -> list:
        nombres = {'manana': 'MAÑANA', 'manana2': 'MAÑANA 2', 'tarde': 'TARDE', 'unico': 'ÚNICO'}
        pend = []
        turno = self.turno_var.get()
        # Se capturó algo en esta sesión (gastos, hora de salida o faltantes)
        # y no se generó el cierre
        capturado = (bool(self._gastos_lista)
                     or self._vars.get('hora_salida', tk.StringVar()).get().strip()
                     or self._faltantes_confirmados)
        if capturado and not os.path.exists(ruta_json(turno, self.hoy)):
            pend.append(f'No has generado el cierre del turno {nombres.get(turno, turno)} '
                        f'(los gastos y datos capturados se perderán).')
        # Cierres guardados de la fecha cuyo ticket no se ha impreso
        for t in ('manana', 'manana2', 'tarde', 'unico'):
            tj = cargar_json(ruta_ticket_json(t, self.hoy)) if \
                os.path.exists(ruta_ticket_json(t, self.hoy)) else None
            if tj is not None and not tj.get('impresiones'):
                pend.append(f'El ticket del turno {nombres.get(t, t)} no se ha impreso.')
        return pend

    def _salir(self):
        try:
            pend = self._pendientes_al_salir()
        except Exception:
            pend = []
        if pend:
            if not messagebox.askyesno(
                    'Antes de salir',
                    'Falta lo siguiente:\n\n• ' + '\n• '.join(pend) +
                    '\n\n¿Salir de todos modos?',
                    icon='warning', default='no', parent=self):
                return
        self.destroy()

    # ── Reimprimir ticket guardado ───────────────────────────────────────────

    def _tickets_guardados(self) -> list:
        """[(turno, datos_ticket, exacto)] de la fecha seleccionada.
        exacto=False: se rearmó desde el JSON del cierre (cierres de antes de v2.2)."""
        res = []
        for t in ('manana', 'manana2', 'tarde', 'unico'):
            rt = ruta_ticket_json(t, self.hoy)
            if os.path.exists(rt):
                res.append((t, cargar_json(rt), True))
            elif os.path.exists(ruta_json(t, self.hoy)):
                cj = cargar_json(ruta_json(t, self.hoy)) or {}
                pm = [dict(p) for p in cj.get('pm_lista', []) if not p.get('_correccion_pago')]
                res.append((t, datos_ticket_para(t, cj, pm, self.hoy_str_fmt), False))
        return res

    def _accion_reimprimir_ticket(self):
        nombres = {'manana': 'MAÑANA', 'manana2': 'MAÑANA 2', 'tarde': 'TARDE', 'unico': 'ÚNICO'}
        guardados = self._tickets_guardados()
        if not guardados:
            messagebox.showinfo('Reimprimir ticket',
                                f'No hay cierres guardados del {self.hoy_str_fmt}.\n'
                                'Para otro día, cambia la fecha arriba y presiona Cargar.',
                                parent=self)
            return
        if len(guardados) == 1:
            elegido = guardados[0]
        else:
            elegido = self._elegir_ticket(guardados, nombres)
            if elegido is None:
                return
        turno, datos, exacto = elegido
        datos = dict(datos)
        impresiones = datos.get('impresiones', [])
        aviso = '' if exacto else (
            '\n\nEste cierre es de antes de la copia automática del ticket: se rearma '
            'con los datos guardados del cierre (gastos incluidos).')
        if not messagebox.askyesno(
                'Reimprimir ticket',
                f'Turno {nombres.get(turno, turno)} del {datos.get("fecha", self.hoy_str_fmt)}\n'
                f'Elaboró: {datos.get("elaboro", "")}\n'
                f'Total a depositar: ${datos.get("total_deposito", 0):,.2f}\n'
                f'Impreso antes: {", ".join(impresiones) if impresiones else "nunca"}'
                f'{aviso}\n\n¿Imprimir marcado como REIMPRESIÓN?',
                parent=self):
            return
        datos['reimpresion'] = datetime.now().strftime('%d/%m/%Y %H:%M')
        if not imprimir_ticket:
            messagebox.showerror('Error', 'ticket_deposito.py no disponible.', parent=self)
            return
        ok, err = imprimir_ticket(datos, NOMBRE_IMPRESORA_TICKETS)
        if exacto or ok:
            try:
                base = {k: v for k, v in datos.items() if k not in ('reimpresion', 'impresiones', 'turno')}
                if not exacto:
                    base['generado'] = base.get('generado') or ''
                guardar_ticket_json(base, turno, self.hoy, impreso=ok)
            except Exception:
                pass
        if ok:
            messagebox.showinfo('Ticket reimpreso',
                                f'Reimpresión enviada a: {NOMBRE_IMPRESORA_TICKETS}', parent=self)
        else:
            ruta_txt = os.path.join(RUTA_CIERRES,
                f'ticket_{self.hoy.strftime("%Y%m%d")}_{turno}_reimpresion.txt')
            guardar_ticket_txt(datos, ruta_txt)
            messagebox.showwarning('Impresora no disponible',
                                   f'No se pudo imprimir:\n{err}\n\n'
                                   f'Se guardó como texto en:\n{ruta_txt}', parent=self)

    def _elegir_ticket(self, guardados, nombres):
        win = tk.Toplevel(self)
        win.title('Reimprimir ticket')
        win.transient(self)
        win.grab_set()
        ttk.Label(win, text=f'¿Qué ticket del {self.hoy_str_fmt}?',
                  font=('Segoe UI', 10, 'bold')).pack(padx=16, pady=(12, 6))
        resultado = {'v': None}

        def elegir(g):
            resultado['v'] = g
            win.destroy()
        for g in guardados:
            t, d, _ = g
            ttk.Button(win, width=42,
                       text=f'{nombres.get(t, t)} — {d.get("elaboro", "")} — '
                            f'${d.get("total_deposito", 0):,.2f}',
                       command=lambda g=g: elegir(g)).pack(padx=16, pady=3)
        ttk.Button(win, text='Cancelar', command=win.destroy).pack(pady=(6, 12))
        self.wait_window(win)
        return resultado['v']

    def _pm_para_ticket(self, turno: str) -> list:
        # Para tarde/único: todas las PM del día (el sobre de mañana ya se depositó
        # por separado; las PM en efectivo se acumulan en el ticket de depósito del turno).
        # Para mañana/mañana2: solo las PM de ese período.
        if turno in ('tarde', 'unico'):
            return [dict(p) for p in self._pm_cierre_completo()
                    if not p.get('_correccion_pago')]
        return [dict(p) for p in self._pm_lista_para_turno(turno)
                if not p.get('_correccion_pago')]

    def _accion_imprimir_ticket(self):
        # Verificar que la cajera fue confirmada
        nombre_actual = self._vars.get('empleada', tk.StringVar()).get().strip()
        if not self._cajera_confirmada or not nombre_actual:
            messagebox.showwarning(
                'Cajera no confirmada',
                'Debes confirmar el nombre de la cajera y el turno\n'
                'antes de imprimir el ticket.',
                parent=self)
            self._mostrar_dialogo_cajera()
            if not self._cajera_confirmada:
                return

        turno = self.turno_var.get()

        datos_este = self._get_datos_turno()
        if datos_este is None:
            return

        datos_ticket = datos_ticket_para(turno, datos_este, self._pm_para_ticket(turno),
                                         self.hoy_str_fmt)
        datos_ticket['generado'] = datetime.now().strftime('%d/%m/%Y %H:%M')

        # Intentar imprimir; si falla, guardar txt
        if imprimir_ticket:
            ok, err = imprimir_ticket(datos_ticket, NOMBRE_IMPRESORA_TICKETS)
            try:
                guardar_ticket_json(datos_ticket, turno, self.hoy, impreso=ok)
            except Exception:
                pass
            if not ok:
                # Guardar como txt y mostrar advertencia
                sufijo = turno   # manana, manana2, tarde o unico
                ruta_txt = os.path.join(RUTA_CIERRES,
                    f'ticket_{self.hoy.strftime("%Y%m%d")}_{sufijo}.txt')
                os.makedirs(RUTA_CIERRES, exist_ok=True)
                guardar_ticket_txt(datos_ticket, ruta_txt)
                messagebox.showwarning('Impresora no disponible',
                    f'No se pudo imprimir:\n{err}\n\n'
                    f'El ticket se guardó como texto en:\n{ruta_txt}')
            else:
                messagebox.showinfo('Ticket impreso',
                    f'Ticket enviado a: {NOMBRE_IMPRESORA_TICKETS}')
        else:
            messagebox.showerror('Error',
                'ticket_deposito.py no encontrado o sin función imprimir_ticket.')


# ── Entry point ───────────────────────────────────────────────────────────────

def main():
    # Crear carpeta de cierres si no existe
    try:
        os.makedirs(RUTA_CIERRES, exist_ok=True)
    except Exception:
        pass

    # Generar en segundo plano los PDF que hayan quedado pendientes (solo JSON)
    try:
        import threading as _th
        from REGENERAR_PDFS import regenerar_pendientes as _rp
        _th.Thread(target=lambda: _rp(dias=10, log=lambda m: None),
                   daemon=True).start()
    except Exception:
        pass

    app = AppCierreCaja()
    app.mainloop()


if __name__ == '__main__':
    main()
