#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
generar_pdf_cierre.py
Genera el PDF de cierre de turno/día (impresoras, textos y negocio en config.py).

El PDF replica la hoja de papel:
  - 1 turno  → una columna de datos
  - 2 turnos → dos columnas de datos (igual que el sábado de las fotos)

No requiere librerias externas (usa mini_fpdf.py).
"""
from __future__ import annotations
import os
from datetime import date
from typing import Optional

# Motor PDF propio (sin dependencias, funciona en Python 32/64 bits).
# Si por alguna razon no esta, se intenta fpdf2.
try:
    from mini_fpdf import FPDF
except ImportError:
    try:
        from fpdf import FPDF
    except ImportError:
        raise ImportError("Falta mini_fpdf.py junto a generar_pdf_cierre.py")

# Textos e impresoras desde config.py (via ajustes.py); valores heredados si falta
try:
    import ajustes as _aj
    _IMPRESORAS = _aj.IMPRESORAS_CONTADOR
    _TITULO_PM  = _aj.TITULO_PM_PDF
    _PIE_PDF    = _aj.TEXTO_PIE_PDF
except Exception:
    _IMPRESORAS = [
        {'campo': 'copiadora_fin', 'campo_ayer': 'copiadora_ayer', 'corto': 'Kyocera', 'control_copias': True},
        {'campo': 'brother_fin', 'campo_ayer': 'brother_ayer', 'corto': 'Brother', 'control_copias': False},
        {'campo': 'epson_fin', 'campo_ayer': 'epson_ayer', 'corto': 'Epson', 'control_copias': False},
    ]
    _TITULO_PM = 'FACTURAS PM EN EFECTIVO (incluir en sobre depósito)'
    _PIE_PDF   = 'Generado: {fecha}  -  {negocio}'

def _nombre_tarjeta(n: str) -> str:
    t = str(n).upper().replace('TARJETA', '').strip()
    return {'DEBITO': 'DÉBITO', 'CREDITO': 'CRÉDITO', '': 'TARJETA'}.get(t, t)


def _tipos_tarjeta(turnos: list) -> list:
    """Tipos de tarjeta presentes en los turnos, en orden de aparición."""
    tipos = []
    for t in turnos:
        for n in (t.get('tarjetas_desglose') or {}):
            if n not in tipos:
                tipos.append(n)
    return tipos


DIAS_ES = {
    'Monday': 'LUNES', 'Tuesday': 'MARTES', 'Wednesday': 'MIÉRCOLES',
    'Thursday': 'JUEVES', 'Friday': 'VIERNES', 'Saturday': 'SÁBADO',
    'Sunday': 'DOMINGO',
}


def _sanitize_pdf(txt: str) -> str:
    """Reemplaza caracteres fuera de Latin-1 (Helvetica no los soporta)."""
    if not isinstance(txt, str):
        txt = str(txt)
    # Sustituciones comunes
    _REPL = {
        '—': '--',   # em dash  —
        '–': '-',    # en dash  –
        '―': '--',   # horizontal bar
        '→': '->',   # →
        '←': '<-',   # ←
        '↔': '<->',  # ↔
        '…': '...',  # …
        '«': '<<',   # «
        '»': '>>',   # »
        '‘': "'",    # '
        '’': "'",    # '
        '“': '"',    # "
        '”': '"',    # "
        '•': '*',    # •
        '►': '>',    # ►
        '◄': '<',    # ◄
    }
    for char, repl in _REPL.items():
        txt = txt.replace(char, repl)
    # Cualquier otro carácter fuera de Latin-1: reemplazar con '?'
    return txt.encode('latin-1', errors='replace').decode('latin-1')

# ── Colores ────────────────────────────────────────────────────────────────────
AZUL_HEADER  = (30,  90, 160)   # azul oscuro título
GRIS_FILA    = (240, 243, 248)  # gris muy claro para filas alternas
NEGRO        = (20,  20,  20)
GRIS_LABEL   = (90,  90,  90)
VERDE_OK     = (0,  130,   0)
ROJO_ALT     = (200,  30,  30)


class CierrePDF(FPDF):
    def __init__(self, negocio: str, logo_path: str = ''):
        super().__init__(orientation='P', unit='mm', format='Letter')
        self.negocio   = negocio
        self.titulo_pm = _TITULO_PM
        self.texto_pie = _PIE_PDF
        self.logo_path = logo_path
        self.set_margins(10, 10, 10)
        self.set_auto_page_break(False)
        # Registrar fuentes (fpdf2 usa fuentes core sin instalación extra)

    # ── Helpers de dibujo ──────────────────────────────────────────────────────

    def _rect_fill(self, x, y, w, h, r, g, b):
        self.set_fill_color(r, g, b)
        self.rect(x, y, w, h, 'F')

    def _text_cell(self, x, y, w, h, txt, bold=False,
                   align='L', size=8, color=(20, 20, 20), italic=False):
        self.set_xy(x, y)
        style = ('B' if bold else '') + ('I' if italic else '')
        self.set_font('Helvetica', style, size)
        self.set_text_color(*color)
        self.cell(w, h, _sanitize_pdf(txt), border=0, align=align)

    def _h_line(self, x, y, w, lw=0.3, color=(180, 180, 180)):
        self.set_draw_color(*color)
        self.set_line_width(lw)
        self.line(x, y, x + w, y)

    def _box(self, x, y, w, h, lw=0.3, color=(180, 180, 180)):
        self.set_draw_color(*color)
        self.set_line_width(lw)
        self.rect(x, y, w, h)

    # ── Encabezado ─────────────────────────────────────────────────────────────

    def _encabezado(self, fecha: date, folio_z: str):
        ancho = 195.9   # 215.9 - 2×10 márgenes
        x0    = 10.0
        y0    = 10.0

        # Banda azul título
        self._rect_fill(x0, y0, ancho, 11, *AZUL_HEADER)
        self.set_xy(x0, y0)
        self.set_font('Helvetica', 'B', 13)
        self.set_text_color(255, 255, 255)
        self.cell(ancho * 0.6, 11, f'  {self.negocio.upper()}', border=0, align='L')

        dia_en  = fecha.strftime('%A')
        dia_es  = DIAS_ES.get(dia_en, dia_en.upper())
        self.set_xy(x0 + ancho * 0.6, y0)
        self.set_font('Helvetica', 'B', 13)
        self.cell(ancho * 0.4 - 1, 11, dia_es, border=0, align='R')

        y1 = y0 + 11

        # Segunda línea: CORTE DIARIO Z | FOLIO | FECHA
        self._rect_fill(x0, y1, ancho, 8, 220, 230, 245)
        self._text_cell(x0 + 1, y1 + 1, 55, 6,
                        'CORTE DIARIO Z', bold=True, size=7.5, color=GRIS_LABEL)
        self._text_cell(x0 + 56, y1 + 1, 40, 6,
                        f'FOLIO:  {folio_z}', bold=False, size=7.5, color=NEGRO)
        self._text_cell(x0 + 100, y1 + 1, ancho - 100, 6,
                        f'FECHA:  {fecha.strftime("%d / %m / %Y")}',
                        bold=False, size=7.5, color=NEGRO, align='L')

        self._box(x0, y0, ancho, 19, lw=0.5, color=AZUL_HEADER)
        return y1 + 8  # siguiente Y disponible

    # ── Tabla de turno(s) ──────────────────────────────────────────────────────

    def _tabla_turnos(self, y_start: float, turnos: list[dict]):
        """
        turnos: lista de 1 o 2 dicts de turno.
        Dibuja la tabla central con columnas de datos.
        """
        x0    = 10.0
        ancho = 195.9
        alt_f = 7.5    # alto de cada fila

        n_turnos = len(turnos)
        col_etiq = 52.0            # ancho columna etiqueta
        col_dato = (ancho - col_etiq) / n_turnos   # ancho columna por turno

        FILAS = [
            ('EMPLEADA',               'empleada'),
            ('HORA INICIO / TERMINAC.','hora_rango'),
            ('FOLIO INICIAL DIA',      'folio_inicial_str'),
            ('FOLIO FINAL DIA',        'folio_final_str'),
            ('No. TICKETS TURNO',      'num_tickets_str'),
            ('ABRO CAJA CON',          'fondo_str'),
            ('GASTOS',                'gastos_str'),
            ('EFECTIVO EN CAJA',      'ingreso_str'),
            ('TARJETA',               'tarjeta_str'),
        ]
        # Desglose por tipo de tarjeta (solo si el corte Z lo separa)
        for _n in _tipos_tarjeta(turnos):
            FILAS.append((f'   - {_nombre_tarjeta(_n)}', 'tdc_tipo:' + _n))
        FILAS += [
            ('TRANSFERENCIA',         'transferencia_str'),
            ('TOTAL VENTAS (EF+TC+TR)','total_ventas_str'),
            ('A SOBRE ENTRA',         'sobre_str'),
            ('TOTAL EN CAJA QUEDA',   'queda_str'),
        ]

        # Cabecera columnas de turno (si hay 2)
        y = y_start
        if n_turnos > 1:
            self._rect_fill(x0 + col_etiq, y, ancho - col_etiq, 6, *AZUL_HEADER)
            for i, t in enumerate(turnos):
                xcol = x0 + col_etiq + i * col_dato
                self._text_cell(xcol, y, col_dato, 6,
                                t.get('turno_label', f'TURNO {i+1}').upper(),
                                bold=True, size=7, color=(255, 255, 255), align='C')
            y += 6

        # Filas de datos
        for idx, (etiqueta, clave) in enumerate(FILAS):
            fill = GRIS_FILA if idx % 2 == 0 else (255, 255, 255)
            self._rect_fill(x0, y, ancho, alt_f, *fill)

            # Etiqueta
            self._text_cell(x0 + 1, y + 1, col_etiq - 2, alt_f - 2,
                            etiqueta, bold=True, size=7.5, color=GRIS_LABEL)

            # Dato(s)
            for i, t in enumerate(turnos):
                xcol = x0 + col_etiq + i * col_dato
                if clave.startswith('tdc_tipo:'):
                    _m = (t.get('tarjetas_desglose') or {}).get(clave[9:])
                    valor = f'${_m:,.2f}' if _m is not None else '-'
                else:
                    valor = t.get(clave, '')

                # Color especial para diferencias
                color_val = NEGRO
                if clave == 'sobre_str' and t.get('diferencia', 0) != 0:
                    color_val = ROJO_ALT

                self._text_cell(xcol + 1, y + 1, col_dato - 2, alt_f - 2,
                                str(valor), bold=False, size=8,
                                color=color_val, align='C')

                # Separador vertical entre columnas de turno
                if i < n_turnos - 1:
                    self._h_line(x0 + col_etiq + (i + 1) * col_dato, y,
                                 0, lw=0.2, color=(150, 150, 150))
                    self.line(x0 + col_etiq + (i + 1) * col_dato, y,
                              x0 + col_etiq + (i + 1) * col_dato, y + alt_f)

            # Borde inferior de fila
            self._h_line(x0, y + alt_f, ancho, lw=0.2, color=(200, 200, 200))
            y += alt_f

        # Borde exterior de la tabla
        total_alto = y - y_start
        self._box(x0, y_start, ancho, total_alto, lw=0.4, color=(100, 130, 180))

        return y   # siguiente Y

    # ── Fila de totales ────────────────────────────────────────────────────────

    def _fila_totales(self, y_start: float, turnos: list[dict],
                      total_pm_global: float = 0.0):
        x0    = 10.0
        ancho = 195.9

        self._rect_fill(x0, y_start, ancho, 8, 220, 230, 245)

        # Totales del día sumando todos los turnos
        # total_pm_global viene del parámetro — NO sumar desde turnos para evitar doble conteo
        total_pm       = total_pm_global
        total_ef       = sum(t.get('efectivo_san', 0.0)       for t in turnos)
        total_tdc      = sum(t.get('tarjeta_san', 0.0)        for t in turnos)
        total_tra      = sum(t.get('transferencia_san', 0.0)  for t in turnos)
        total_ventas   = total_ef + total_tdc + total_tra + total_pm

        # A DEPOSITAR = (ef - gastos) por turno + PM global
        # Se recalcula desde campos brutos para no depender de depositos_realizar (valor del JRN, sin descontar gastos)
        def _ef_neto(t: dict) -> float:
            ef   = t.get('efectivo_san', 0.0)
            glst = t.get('gastos_lista', [])
            gast = sum(g.get('monto', 0) for g in glst) if glst else t.get('gastos_monto', 0.0)
            return ef - gast

        total_deposito = sum(_ef_neto(t) for t in turnos) + total_pm

        # Fila 1: total ventas + desglose
        _tipos = _tipos_tarjeta(turnos)
        if _tipos:
            _txt_tdc = '   '.join(
                f"{ {'DÉBITO': 'TD', 'CRÉDITO': 'TC'}.get(_nombre_tarjeta(n), _nombre_tarjeta(n)[:6])}: "
                f"${sum((t.get('tarjetas_desglose') or {}).get(n, 0.0) for t in turnos):,.2f}"
                for n in _tipos)
        else:
            _txt_tdc = f'TC: ${total_tdc:,.2f}'
        ventas_detalle = (f'Ef: ${total_ef:,.2f}   {_txt_tdc}'
                         f'   TR: ${total_tra:,.2f}'
                         + (f'   PM: ${total_pm:,.2f}' if total_pm else ''))
        self._text_cell(x0 + 1, y_start + 1, 90, 6,
                        f'VENTAS TOTALES: ${total_ventas:,.2f}',
                        bold=True, size=9, color=AZUL_HEADER)
        self._text_cell(x0 + 92, y_start + 1, 103, 6,
                        ventas_detalle,
                        bold=False, size=8, color=GRIS_LABEL, align='R')

        # Fila 2: A DEPOSITAR (efectivo + PM si aplica)
        deposito_detalle = ('(efectivo + PM)' if total_pm else '(solo efectivo)')
        self._rect_fill(x0, y_start + 8, ancho, 7, 230, 240, 255)
        self._text_cell(x0 + 1, y_start + 9, 90, 6,
                        f'A DEPOSITAR: ${total_deposito:,.2f}',
                        bold=True, size=9, color=(0, 100, 0))
        self._text_cell(x0 + 92, y_start + 9, 103, 6,
                        deposito_detalle,
                        bold=False, size=7.5, color=GRIS_LABEL, align='R')

        # Fila 3 (solo cuando hay 2 turnos): total de tickets del día
        alto_extra = 0
        if len(turnos) > 1:
            self._rect_fill(x0, y_start + 15, ancho, 7, 240, 248, 255)
            # Sumar tickets de ambos turnos si son numéricos
            totales_tkt = []
            for t in turnos:
                try:
                    totales_tkt.append(int(t.get('num_tickets', 0) or 0))
                except (ValueError, TypeError):
                    totales_tkt.append(0)
            total_tkt = sum(totales_tkt)
            detalle_tkt = '  +  '.join(
                f"{t.get('turno_label','T')} {n}"
                for t, n in zip(turnos, totales_tkt)
            )
            self._text_cell(x0 + 1, y_start + 16, 110, 6,
                            f'TOTAL TICKETS DIA: {total_tkt}',
                            bold=True, size=8.5, color=AZUL_HEADER)
            self._text_cell(x0 + 112, y_start + 16, 82, 6,
                            detalle_tkt,
                            bold=False, size=7.5, color=GRIS_LABEL, align='R')
            alto_extra = 7

        self._box(x0, y_start, ancho, 15 + alto_extra, lw=0.4, color=(100, 130, 180))
        return y_start + 16 + alto_extra

    # ── Sección de descripción de gastos ──────────────────────────────────────

    def _seccion_gastos(self, y_start: float, turnos: list[dict]):
        x0    = 10.0
        ancho = 195.9

        self._text_cell(x0, y_start + 1, 80, 5,
                        'Descripción de gastos:', bold=True, size=7, color=GRIS_LABEL)
        y = y_start + 6
        for t in turnos:
            emp   = t.get('empleada', '')
            glst  = t.get('gastos_lista', [])
            if glst:
                # Nuevo formato: lista de gastos
                for g in glst:
                    texto = f'{emp}: {g.get("concepto","(gasto)")}  -  ${g.get("monto",0):,.2f}'
                    self._text_cell(x0 + 2, y, ancho - 4, 5, texto, size=7.5, color=NEGRO)
                    y += 5
            else:
                # Compatibilidad con JSONs guardados en el formato antiguo
                desc  = t.get('gastos_descripcion', '')
                monto = t.get('gastos_monto', 0.0)
                if desc or monto:
                    texto = (f'{emp}: ${monto:,.2f}  -  {desc}'
                             if desc else f'{emp}: ${monto:,.2f}')
                    self._text_cell(x0 + 2, y, ancho - 4, 5, texto, size=7.5, color=NEGRO)
                    y += 5

        # Líneas en blanco para llenado a mano si está vacío
        if y < y_start + 20:
            for _ in range(3):
                self._h_line(x0 + 20, y + 4, ancho - 30, lw=0.3, color=(190, 190, 190))
                y += 7

        self._h_line(x0, y + 2, ancho, lw=0.5, color=(150, 180, 220))
        return y + 4

    # ── Sección correcciones de cobro (nota aclaratoria) ─────────────────────

    def _seccion_ajustes(self, y_start: float, turnos: list[dict]):
        """Muestra nota aclaratoria de correcciones ef↔TC si las hay."""
        x0    = 10.0
        ancho = 195.9

        # Recopilar todos los ajustes de todos los turnos
        ajustes = []
        for t in turnos:
            for a in t.get('ajustes_lista', []):
                ajustes.append({
                    'empleada':    t.get('empleada', ''),
                    'descripcion': a.get('descripcion', ''),
                    'monto':       a.get('monto', 0.0),
                })
            # Compatibilidad: ajuste único legado (campo ajuste_efectivo simple)
            if not t.get('ajustes_lista') and t.get('ajuste_efectivo', 0.0) != 0.0:
                ajustes.append({
                    'empleada':    t.get('empleada', ''),
                    'descripcion': 'Corrección cobro',
                    'monto':       t.get('ajuste_efectivo', 0.0),
                })

        if not ajustes:
            return y_start

        y = y_start
        self._rect_fill(x0, y, ancho, 6, 255, 240, 220)
        self._text_cell(x0 + 1, y + 1, ancho - 2, 4,
                        'NOTA ACLARATORIA — CORRECCIONES DE COBRO ef↔TC',
                        bold=True, size=7, color=(180, 60, 0))
        y += 6

        for a in ajustes:
            emp  = a['empleada'][:16]
            desc = a['descripcion'][:40]
            mnt  = a['monto']
            signo = '-' if mnt < 0 else '+'
            tipo  = 'ef→TC (efectivo cobrado en tarjeta)' if mnt < 0 else 'TC→ef (tarjeta cobrada en efectivo)'
            linea = f'  {emp}  |  {desc}  |  Ajuste: {signo}${abs(mnt):,.2f}  ({tipo})'
            self._text_cell(x0 + 2, y, ancho - 4, 5, linea, size=7.5, color=(150, 40, 0))
            y += 5

        self._h_line(x0, y + 1, ancho, lw=0.5, color=(220, 160, 100))
        return y + 3

    # ── Sección copiadora / impresiones ───────────────────────────────────────

    def _seccion_copiadora(self, y_start: float, turnos: list[dict],
                           impresoras: list | None = None):
        if impresoras is None:
            impresoras = _IMPRESORAS
        if not impresoras:
            return y_start          # negocio sin contadores: no se muestra
        x0    = 10.0
        ancho = 195.9
        y     = y_start + 1

        self._text_cell(x0, y, 60, 6,
                        'COPIADORA / IMPRESIONES:', bold=True, size=7.5, color=GRIS_LABEL)
        y += 6

        # Tomamos datos del turno tarde (fin de día); fallback: último turno
        turno_tarde = next(
            (t for t in reversed(turnos) if 'TA' in t.get('turno_label', '').upper()),
            turnos[-1]
        )

        # Tres impresoras: (label, fin_key, ayer_key, es_kyocera)
        # Para Kyocera se muestra además el comparativo con copias cobradas en corte Z
        _IMPS = [(imp['corto'], imp['campo'], imp['campo_ayer'],
                  bool(imp.get('control_copias')))
                 for imp in impresoras]

        # Para el desglose por turno buscamos ambos turnos si existen
        turno_man = next(
            (t for t in turnos if 'MA' in t.get('turno_label', '').upper()), None)

        for imp_label, fin_key, ayer_key, es_kyocera in _IMPS:
            # Encabezado de impresora
            self._text_cell(x0 + 2, y, 30, 5,
                            f'{imp_label}:', size=7, color=GRIS_LABEL, bold=True)

            # --- Fila turno mañana (si existe y tiene dato)
            if turno_man and turno_man.get(fin_key, ''):
                fin_m  = turno_man.get(fin_key,  '')
                ayer_m = turno_man.get(ayer_key, '')
                ref_lbl_m = 'Ayer'
                try:
                    diff_m = int(fin_m) - int(ayer_m) if ayer_m else None
                except (ValueError, TypeError):
                    diff_m = None

                if diff_m is not None:
                    txt_m = (f'Mañana — Contador: {fin_m}  |  {ref_lbl_m}: {ayer_m}'
                             f'  |  Uso: {diff_m}')
                    color_m = (0, 120, 0) if diff_m >= 0 else (180, 0, 0)
                else:
                    txt_m = f'Mañana — Contador: {fin_m}  (sin referencia)'
                    color_m = NEGRO

                self._text_cell(x0 + 34, y, ancho - 36, 5,
                                txt_m, size=7, color=color_m)
                y += 5

            # --- Fila turno tarde / único
            fin  = turno_tarde.get(fin_key,  '')
            ayer = turno_tarde.get(ayer_key, '')
            turno_lbl_txt = turno_tarde.get('turno_label', 'TARDE')
            # Referencia: si hay turno mañana, la referencia de tarde es el contador mañana
            ref_lbl = 'Mañana' if (turno_man and turno_man.get(fin_key)) else 'Ayer'

            if fin:
                try:
                    diff = int(fin) - int(ayer) if ayer else None
                except (ValueError, TypeError):
                    diff = None

                if diff is not None:
                    txt = (f'{turno_lbl_txt} — Contador: {fin}  |  {ref_lbl}: {ayer}'
                           f'  |  Uso: {diff}')
                    color_txt = (0, 120, 0) if diff >= 0 else (180, 0, 0)
                else:
                    txt = f'{turno_lbl_txt} — Contador al cierre: {fin}  (sin referencia)'
                    color_txt = NEGRO

                self._text_cell(x0 + 34, y, ancho - 36, 5,
                                txt, size=7, color=color_txt)
                y += 5

                # --- Comparativo antirrobo (solo Kyocera)
                if es_kyocera and diff is not None:
                    # Suma copias cobradas de ambos turnos
                    copias_cobrz = (turno_tarde.get('copias_corteZ', 0.0) or 0.0)
                    if turno_man:
                        copias_cobrz += (turno_man.get('copias_corteZ', 0.0) or 0.0)

                    # Uso total del día = fin_tarde - referencia_manana
                    fin_tarde_i = int(fin)
                    # Si hay turno mañana, uso total = fin_tarde - ayer_manana
                    if turno_man and turno_man.get(fin_key) and turno_man.get(ayer_key):
                        try:
                            uso_total = fin_tarde_i - int(turno_man.get(ayer_key))
                        except (ValueError, TypeError):
                            uso_total = diff
                    else:
                        uso_total = diff

                    # Copias estimadas = uso_total (todas las del físico)
                    # Cobradas en sistema = copias_cobrz / precio_prom (no podemos dividir sin precio)
                    # Mejor mostrar: uso físico vs monto cobrado
                    delta_txt = ''
                    color_delta = NEGRO
                    if copias_cobrz > 0:
                        # Aproximación: si precio promedio es ~$1 por página, copias_cobrz ≈ piezas
                        # Mostramos ambos datos para que la cajera compare
                        delta_txt = (f'⚠ Control: Uso físico {uso_total} pgs'
                                     f'   |   Cobrado en sistema: ${copias_cobrz:,.2f}'
                                     f'   (verificar con precio de copia)')
                        color_delta = (120, 60, 0)
                    else:
                        delta_txt = (f'Control: Uso físico {uso_total} pgs'
                                     f'   |   Sin ventas de copias en corte Z')
                        color_delta = GRIS_LABEL

                    self._text_cell(x0 + 36, y, ancho - 38, 5,
                                    delta_txt, size=6.5, color=color_delta)
                    y += 5

            else:
                # Sin dato: línea para llenado manual
                self._text_cell(x0 + 34, y, 40, 5,
                                'Contador al cierre:', size=7, color=GRIS_LABEL)
                self._h_line(x0 + 76, y + 3.5, 60, lw=0.3, color=(180, 180, 180))
                if ayer:
                    self._text_cell(x0 + 90, y, 60, 5,
                                    f'({ref_lbl}: {ayer})', size=6.5, color=GRIS_LABEL)
                y += 5

            y += 1  # separador entre impresoras

        self._h_line(x0, y + 1, ancho, lw=0.5, color=(150, 180, 220))
        return y + 3

    # ── Sección notas ─────────────────────────────────────────────────────────

    def _seccion_notas(self, y_start: float, notas: str = ''):
        x0    = 10.0
        ancho = 195.9
        y     = y_start + 1

        self._text_cell(x0, y, 20, 5, 'NOTAS:', bold=True, size=7.5, color=GRIS_LABEL)
        y += 5

        if notas:
            self._text_cell(x0 + 2, y, ancho - 4, 5, notas, size=7.5, color=NEGRO)
            y += 5

        # 3 líneas para escritura manual
        for _ in range(3):
            self._h_line(x0 + 2, y + 4, ancho - 10, lw=0.3, color=(190, 190, 190))
            y += 7

        self._h_line(x0, y + 1, ancho, lw=0.5, color=(150, 180, 220))
        return y + 3

    # ── Sección faltante del día ──────────────────────────────────────────────

    def _seccion_faltante(self, y_start: float, turnos: list[dict]):
        """Muestra productos no disponibles si algún turno los registró."""
        NARANJA_FONDO = (255, 243, 220)
        NARANJA_HDR   = (180, 110,  10)
        x0    = 10.0
        ancho = 195.9

        # Recopilar todos los productos de todos los turnos
        filas = []
        for t in turnos:
            flst = t.get('faltantes_lista', [])
            # compatibilidad con JSONs viejos que traían faltante_descripcion
            if not flst:
                fd = t.get('faltante_descripcion', '') or ''
                if fd and fd not in ('', '0'):
                    flst = [{'producto': fd, 'cantidad': ''}]
            for item in flst:
                filas.append({
                    'empleada': t.get('empleada', ''),
                    'producto': item.get('producto', ''),
                    'cantidad': item.get('cantidad', '') or '',
                })

        if not filas:
            return y_start

        y = y_start + 1
        alt_hdr = 6.5

        # Cabecera naranja
        self._rect_fill(x0, y, ancho, alt_hdr, *NARANJA_HDR)
        self._text_cell(x0 + 1, y + 1, ancho - 2, alt_hdr - 2,
                        'PRODUCTOS NO DISPONIBLES HOY',
                        bold=True, size=7.5, color=(255, 255, 255))
        y += alt_hdr

        # Sub-cabecera de columnas
        self._rect_fill(x0, y, ancho, 5.5, 255, 245, 230)
        self._text_cell(x0 + 2,   y + 0.5, 70, 4.5, 'Empleada',  bold=True, size=6.5, color=NARANJA_HDR)
        self._text_cell(x0 + 75,  y + 0.5, 95, 4.5, 'Producto',  bold=True, size=6.5, color=NARANJA_HDR)
        self._text_cell(x0 + 173, y + 0.5, 25, 4.5, 'Cant. ped.', bold=True, size=6.5, color=NARANJA_HDR)
        y += 5.5

        for idx, fila in enumerate(filas):
            fill = (255, 255, 255) if idx % 2 == 0 else NARANJA_FONDO
            self._rect_fill(x0, y, ancho, 6.5, *fill)
            self._text_cell(x0 + 2,   y + 1, 70, 5, fila['empleada'][:22],
                            size=7.5, color=(20, 20, 20))
            self._text_cell(x0 + 75,  y + 1, 95, 5, fila['producto'][:48],
                            size=7.5, color=(20, 20, 20))
            self._text_cell(x0 + 173, y + 1, 25, 5, fila['cantidad'][:12],
                            size=7.5, color=(20, 20, 20))
            y += 6.5

        self._h_line(x0, y + 1, ancho, lw=0.5, color=NARANJA_HDR)

        # Espacio de firma para responsable del turno
        y += 5
        self._text_cell(x0 + 2, y, 30, 5, 'Firma:', size=7, color=GRIS_LABEL)
        self._h_line(x0 + 20, y + 4, 85, lw=0.4, color=(120, 120, 120))
        self._text_cell(x0 + 22, y + 5, 85, 4, 'Responsable del turno', size=6, color=GRIS_LABEL, align='C')
        return y + 11

    # ── Sección facturas PM ───────────────────────────────────────────────────

    def _seccion_pm(self, y_start: float, facturas_pm: list[dict],
                    total_pm: float):
        if not facturas_pm:
            return y_start

        x0    = 10.0
        ancho = 195.9

        self._rect_fill(x0, y_start, ancho, 7, *AZUL_HEADER)
        self._text_cell(x0 + 1, y_start + 1, ancho - 2, 5,
                        self.titulo_pm,
                        bold=True, size=7.5, color=(255, 255, 255))

        y = y_start + 7
        alt = 6.5
        cabeceras = ('Folio', 'Cliente', 'Turno', 'Forma de pago', 'Total')
        anchos    = (25, 80, 22, 33, 35)

        # Cabecera de columnas
        self._rect_fill(x0, y, ancho, alt, 220, 230, 245)
        xi = x0 + 1
        for cab, aw in zip(cabeceras, anchos):
            self._text_cell(xi, y + 1, aw, alt - 2,
                            cab, bold=True, size=7, color=GRIS_LABEL)
            xi += aw
        y += alt

        for idx, f in enumerate(facturas_pm):
            corr = f.get('correccion_pago', '') or f.get('_correccion_pago', '')
            fill = (255, 240, 230) if corr else ((255, 255, 255) if idx % 2 == 0 else GRIS_FILA)
            self._rect_fill(x0, y, ancho, alt, *fill)
            forma_lbl = f.get('forma_pago_nombre', '')[:18]
            if corr:
                forma_lbl = f'⚠ REAL: {corr.upper()}'[:18]
            vals = (
                f.get('folio', '')[:12],
                f.get('nombre_receptor', '')[:35],
                f.get('turno_pm', '')[:8],
                forma_lbl,
                f'${f.get("total", 0):,.2f}',
            )
            color_fila = (160, 60, 0) if corr else NEGRO
            xi = x0 + 1
            for val, aw in zip(vals, anchos):
                self._text_cell(xi, y + 1, aw, alt - 2, str(val), size=7.5, color=color_fila)
                xi += aw
            self._h_line(x0, y + alt, ancho, lw=0.2, color=(200, 200, 200))
            y += alt
            # Nota de corrección debajo de la fila
            if corr:
                self._rect_fill(x0, y, ancho, 4.5, 255, 240, 230)
                self._text_cell(x0 + 2, y + 0.5, ancho - 4, 3.5,
                                f'  ↳ Cobrada con {corr.upper()} — excluida del total efectivo PM. '
                                f'Corregir CFDI ante el SAT.',
                                size=6, color=(160, 60, 0), italic=True)
                self._h_line(x0, y + 4.5, ancho, lw=0.2, color=(200, 160, 140))
                y += 4.5

        # Total PM
        self._rect_fill(x0, y, ancho, 7, 220, 230, 245)
        self._text_cell(x0 + 1, y + 1, ancho - 40, 5,
                        f'  SUBTOTAL FACTURAS PM:',
                        bold=True, size=8, color=GRIS_LABEL)
        self._text_cell(x0 + ancho - 38, y + 1, 36, 5,
                        f'${total_pm:,.2f}',
                        bold=True, size=9, color=AZUL_HEADER, align='R')
        y += 7

        # ── Área de firma para facturas PM ───────────────────────────────────
        y += 4
        self._text_cell(x0 + 2, y, 55, 5,
                        'Recibí conforme (facturas PM):',
                        bold=True, size=7.5, color=GRIS_LABEL)
        # Línea de firma
        self._h_line(x0 + 60, y + 4, 90, lw=0.5, color=(80, 80, 80))
        y += 5
        self._text_cell(x0 + 60, y, 90, 4,
                        'Nombre y firma del responsable',
                        size=6.5, color=(160, 160, 160), align='C')
        y += 5

        self._box(x0, y_start, ancho, y - y_start, lw=0.4, color=(100, 130, 180))
        return y

    # ── Sección firma / pie ───────────────────────────────────────────────────

    def _firma(self, y_start: float, turnos: list[dict], fecha: date):
        x0    = 10.0
        ancho = 195.9
        y     = y_start + 3

        # Entregar a / recibir de
        for t in turnos:
            turno_lbl  = t.get('turno_label', '')
            entrega_a  = t.get('entrega_a', '')
            recibe_de  = t.get('recibe_de', '')
            empleada   = t.get('empleada', '')

            info = []
            if recibe_de:
                info.append(f'Recibe de: {recibe_de}')
            if entrega_a:
                info.append(f'Entrega a: {entrega_a}')

            linea = f'{turno_lbl}  {empleada}'
            if info:
                linea += '    |    ' + '    |    '.join(info)

            self._text_cell(x0, y, ancho - 2, 5, linea, size=7, color=GRIS_LABEL)
            y += 5

        y += 2
        self._h_line(x0, y, ancho, lw=0.3, color=(180, 180, 180))
        y += 4

        # Líneas de firma
        col_w = ancho / len(turnos)
        for i, t in enumerate(turnos):
            xc    = x0 + i * col_w
            emp   = t.get('empleada', '')
            turno = t.get('turno_label', '')

            # Línea de firma
            self._h_line(xc + 5, y + 10, col_w - 15, lw=0.5, color=(80, 80, 80))
            self._text_cell(xc + 5, y + 11, col_w - 15, 5,
                            f'{emp}  ({turno})', size=6.5, color=GRIS_LABEL, align='C')

        y += 20
        # Fecha y folio al pie
        try:
            pie = self.texto_pie.format(fecha=fecha.strftime("%d/%m/%Y"),
                                        negocio=self.negocio)
        except Exception:
            pie = f'Generado: {fecha.strftime("%d/%m/%Y")}  -  {self.negocio}'
        self._text_cell(x0, y, ancho, 4, pie, size=6, color=(160, 160, 160), align='C')

        return y + 5


# ── Función pública ────────────────────────────────────────────────────────────

def _fmt_monto(m: float) -> str:
    """Formatea monto con signo +."""
    return f'+ ${m:,.2f}' if m >= 0 else f'- ${abs(m):,.2f}'


def preparar_turno(t: dict) -> dict:
    """
    Recibe un dict de datos en bruto (de la GUI o del JSON guardado)
    y agrega las cadenas formateadas para las celdas de la tabla.
    """
    ef   = t.get('efectivo_san', 0.0)
    # Usar lista de gastos si existe, si no usar monto total (compat. con JSONs viejos)
    glst = t.get('gastos_lista', [])
    gast = sum(g.get('monto', 0) for g in glst) if glst else t.get('gastos_monto', 0.0)
    fond = t.get('fondo_inicial', 2000.0)

    sobre    = ef - gast           # lo que va al sobre (efectivo menos gastos)
    queda    = fond                # siempre el fondo

    tdc  = t.get('tarjeta_san', 0.0)
    tra  = t.get('transferencia_san', 0.0)
    total_venta = ef + tdc + tra

    t['ingreso_str']       = _fmt_monto(ef)
    t['tarjeta_str']       = f'${tdc:,.2f}' if tdc else '$0.00'
    t['transferencia_str'] = f'${tra:,.2f}' if tra else '$0.00'
    t['total_ventas_str']  = f'${total_venta:,.2f}'
    t['sobre_str']         = _fmt_monto(sobre)
    t['queda_str']         = f'+ ${queda:,.2f} ='
    t['fondo_str']         = f'+ ${fond:,.2f} ='
    if gast:
        if glst:
            conceptos = ', '.join(g.get('concepto', '') for g in glst
                                  if g.get('concepto'))
            t['gastos_str'] = (f'${gast:,.2f}  ({conceptos[:42]})'
                               if conceptos else f'${gast:,.2f}')
        else:
            t['gastos_str'] = f'${gast:,.2f}'
    else:
        t['gastos_str'] = ''
    t['hora_rango']        = (f"{t.get('hora_entrada','__:__')} "
                              f"a {t.get('hora_salida','__:__')}")
    folio_ini              = t.get('folio_inicial_dia', '') or t.get('folio_inicial', '')
    folio_fin              = t.get('folio_final_dia', '')
    num_tkt                = t.get('num_tickets', '')
    t['folio_inicial_str'] = str(folio_ini) if folio_ini else '---'
    t['folio_final_str']   = str(folio_fin) if folio_fin else '---'
    t['num_tickets_str']   = str(num_tkt)   if num_tkt   else '---'
    t['diferencia']        = sobre - t.get('depositos_realizar', 0.0)
    return t


def generar_pdf(turnos_raw: list[dict],
                facturas_pm: list[dict],
                total_pm: float,
                fecha: date,
                ruta_salida: str,
                negocio: str = '',
                logo_path: str = '',
                impresoras: list | None = None) -> str:
    """
    Genera el PDF de cierre y lo guarda en ruta_salida.

    turnos_raw : lista de 1 o 2 dicts de turno (ver preparar_turno)
    facturas_pm: lista de dicts de facturas PM en efectivo
    total_pm   : suma de facturas PM
    fecha      : date del día
    ruta_salida: path completo del PDF a generar
    Retorna ruta_salida.
    """
    # Preparar datos calculados de cada turno
    turnos = [preparar_turno(dict(t)) for t in turnos_raw]

    # Folio(s) del corte Z para el encabezado
    folios = '/'.join(t.get('folio_z', '-') for t in turnos)

    # Notas (usar las del último turno, o combinar)
    notas = '  |  '.join(
        t.get('notas', '') for t in turnos if t.get('notas', '')
    )

    if not negocio:
        try:
            negocio = _aj.NOMBRE_NEGOCIO
        except Exception:
            negocio = 'Cierre de caja'
    pdf = CierrePDF(negocio, logo_path)
    pdf.add_page()

    # Logo (opcional)
    y = 10.0
    if logo_path and os.path.isfile(logo_path):
        try:
            pdf.image(logo_path, x=160, y=y, h=10)
        except Exception:
            pass

    # Encabezado
    y = pdf._encabezado(fecha, folios)
    y += 1

    # Tabla de turnos
    y = pdf._tabla_turnos(y, turnos)
    y += 1

    # Fila de totales (total_pm viene del parámetro global — no de los turnos)
    y = pdf._fila_totales(y, turnos, total_pm_global=total_pm)
    y += 1

    # Descripción de gastos
    y = pdf._seccion_gastos(y, turnos)

    # Nota aclaratoria correcciones ef↔TC (si las hay)
    y = pdf._seccion_ajustes(y, turnos)

    # Copiadora / impresiones
    y = pdf._seccion_copiadora(y, turnos, impresoras)

    # Notas
    y = pdf._seccion_notas(y, notas)

    # ── Helper: salto de página si no hay espacio suficiente ─────────────────
    # La firma dibuja su último elemento (texto pie) a y_start + 29 + len(turnos)*5
    # Se deja 6 mm de margen para impresora, más 2 mm de holgura.
    MARGEN_INF = 8    # mm de margen inferior (impresoras Letter suelen tener 6-8 mm)
    FIRMA_H    = 29 + len(turnos) * 5 + 4   # alto del contenido real de la firma

    def _page_break_if_needed(current_y, needed):
        """Añade nueva página si current_y + needed supera el área imprimible."""
        if current_y + needed > pdf.h - MARGEN_INF:
            pdf.add_page()
            return 10.0
        return current_y

    # Faltante del día (si lo hay) — salto de página previo si es necesario
    n_falt = sum(len(t.get('faltantes_lista', [])) for t in turnos)
    # compatibilidad con key antigua 'faltante_descripcion'
    if n_falt == 0:
        for t in turnos:
            fd = t.get('faltante_descripcion', '') or ''
            if fd and fd not in ('', '0'):
                n_falt += 1
    if n_falt > 0:
        falt_estimado = 25 + n_falt * 7 + 20   # cabecera + filas + firma interna
        y = _page_break_if_needed(y, falt_estimado)
    y = pdf._seccion_faltante(y, turnos)

    # Facturas PM (solo tarde, si las hay) — salto de página previo si es necesario
    if facturas_pm:
        n_corr   = sum(1 for p in facturas_pm
                       if p.get('correccion_pago') or p.get('_correccion_pago'))
        pm_estimado = 7 + 7 + len(facturas_pm) * 7 + n_corr * 5 + 7 + 20
        y = _page_break_if_needed(y, pm_estimado)
        y = pdf._seccion_pm(y, facturas_pm, total_pm)

    # Firma al pie — salto de página si no cabe en la hoja actual
    y = _page_break_if_needed(y, FIRMA_H)
    pdf._firma(y, turnos, fecha)

    os.makedirs(os.path.dirname(ruta_salida), exist_ok=True)
    pdf.output(ruta_salida)
    return ruta_salida


# ── Demo / prueba rápida ───────────────────────────────────────────────────────

if __name__ == '__main__':
    import sys, io as _io
    if sys.platform == 'win32':
        sys.stdout = _io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8', errors='replace')

    hoy = date.today()
    turno1 = {
        'turno_label':       'MAÑANA',
        'empleada':          'CAJERA MAÑANA',
        'hora_entrada':      '09:00',
        'hora_salida':       '14:00',
        'recibe_de':         'INICIO DÍA',
        'entrega_a':         'CAJERA TARDE',
        'fondo_inicial':     2000.0,
        'efectivo_san':      3286.56,
        'tarjeta_san':       1113.50,
        'transferencia_san': 0.0,
        'depositos_realizar':4400.06,
        'gastos_monto':      440.0,
        'gastos_descripcion':'Galletas de la casa',
        'copiadora_fin':     '12345',
        'folio_z':           '177505',
        'notas':             '',
    }
    turno2 = {
        'turno_label':       'TARDE',
        'empleada':          'CAJERA TARDE',
        'hora_entrada':      '15:00',
        'hora_salida':       '20:00',
        'recibe_de':         'CAJERA MAÑANA',
        'entrega_a':         'FIN DÍA',
        'fondo_inicial':     2000.0,
        'efectivo_san':      3417.50,
        'tarjeta_san':       728.0,
        'transferencia_san': 0.0,
        'depositos_realizar':4145.50,
        'gastos_monto':      0.0,
        'gastos_descripcion':'',
        'copiadora_fin':     '12398',
        'folio_z':           '177506',
        'notas':             '',
    }
    pm = [
        {'folio': 'F-0012', 'nombre_receptor': 'EMPRESA SA DE CV',
         'forma_pago_nombre': 'Efectivo', 'total': 5000.0},
    ]

    import tempfile
    salida = os.path.join(tempfile.gettempdir(), 'cierre_prueba.pdf')

    ruta = generar_pdf([turno1, turno2], pm, 5000.0, hoy, salida)
    print(f'PDF generado: {ruta}')
    if sys.platform == 'win32':
        input('Enter para cerrar...')
