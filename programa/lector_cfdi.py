#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
lector_cfdi.py
Lee y clasifica las facturas CFDI del día desde la carpeta de XMLs de SAN.

Tipos detectados:
  'global'         — XAXX010101000 + nodo InformacionGlobal (factura global del día)
  'pm_efectivo'    — RFC 12 chars + FormaPago '01' (persona moral, cobró en efectivo)
  'pm_electronico' — RFC 12 chars + FormaPago 03/04/28 (tarjeta/transferencia)
  'nota_credito'   — TipoDeComprobante='E'
  'persona_fisica' — RFC 13 chars (cliente persona física con RFC)
  'otro'           — resto

Uso autónomo:
  python lector_cfdi.py              → facturas de hoy
  python lector_cfdi.py 2026-11-16   → fecha específica
"""
import os
import sys
import io
import glob
import re
from datetime import date, datetime
import xml.etree.ElementTree as ET

if sys.platform == 'win32':
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8', errors='replace')

# ── Rutas candidatas (se usan si RUTA_CFDI en config está vacío) ──────────────
RUTAS_CANDIDATAS = [
    r"C:\Program Files (x86)\Pain\San\Facturas",
    r"C:\Program Files (x86)\Pain\San\Fact_pend",
    r"C:\Program Files (x86)\Pain\San\CFDI",
    r"C:\Program Files (x86)\Pain\San\Timbradas",
    r"C:\Program Files (x86)\Pain\San\Emitidas",
    r"C:\Program Files (x86)\Pain\San\XML",
    r"C:\Program Files (x86)\Pain\San\Fact",
    r"C:\Program Files (x86)\Pain\San",
]

RFC_GLOBAL   = "XAXX010101000"
RFC_EXTRANJERO = "XEXX010101000"

FORMA_PAGO = {
    '01': 'Efectivo',
    '02': 'Cheque nominativo',
    '03': 'Transferencia electrónica',
    '04': 'Tarjeta de crédito',
    '05': 'Monedero electrónico',
    '06': 'Dinero electrónico',
    '28': 'Tarjeta de débito',
    '29': 'Tarjeta de servicios',
    '99': 'Por definir',
}


# ── Helpers ────────────────────────────────────────────────────────────────────

def _ns_cfdi(root):
    """Detecta namespace CFDI 3.3 o 4.0 y retorna dict de namespaces."""
    tag = root.tag
    if 'cfd/4' in tag:
        base = 'http://www.sat.gob.mx/cfd/4'
    elif 'cfd/3' in tag:
        base = 'http://www.sat.gob.mx/cfd/3'
    else:
        return None
    return {
        'cfdi': base,
        'tfd':  'http://www.sat.gob.mx/TimbreFiscalDigital',
    }


def _fecha_xml(root):
    """Extrae datetime del atributo Fecha del comprobante."""
    s = root.get('Fecha', '')
    if not s:
        return None
    try:
        return datetime.fromisoformat(s)
    except Exception:
        m = re.match(r'^(\d{4})-(\d{2})-(\d{2})T(\d{2}):(\d{2}):(\d{2})', s)
        if m:
            return datetime(*[int(x) for x in m.groups()])
    return None


def encontrar_carpeta_xmls(ruta_config=''):
    """Busca la carpeta donde SAN guarda los XMLs timbrados."""
    # Primero intentar la ruta de config
    if ruta_config and os.path.isdir(ruta_config):
        xmls = glob.glob(os.path.join(ruta_config, '*.xml'))
        if xmls:
            return ruta_config

    # Buscar en candidatas
    for ruta in RUTAS_CANDIDATAS:
        if not os.path.isdir(ruta):
            continue
        xmls = glob.glob(os.path.join(ruta, '*.xml'))
        if xmls:
            return ruta
        # Un nivel de subcarpetas
        try:
            for sub in os.scandir(ruta):
                if sub.is_dir():
                    xmls = glob.glob(os.path.join(sub.path, '*.xml'))
                    if xmls:
                        return sub.path
        except PermissionError:
            continue
    return None


# ── Parsear un XML ─────────────────────────────────────────────────────────────

def analizar_xml(path_xml, fecha_buscada):
    """
    Analiza un XML CFDI y retorna un dict clasificado, o None si no es del día
    o no es un CFDI válido.

    Campos del dict:
      tipo, archivo, fecha, hora, folio, rfc_receptor, nombre_receptor,
      total, subtotal, forma_pago, forma_pago_nombre, tipo_comprobante,
      uuid  (y campos extra según tipo)
    """
    try:
        tree = ET.parse(path_xml)
        root = tree.getroot()
    except Exception:
        return None

    ns = _ns_cfdi(root)
    if ns is None:
        return None  # No es CFDI

    dt = _fecha_xml(root)
    if dt is None or dt.date() != fecha_buscada:
        return None  # No es del día buscado

    receptor = root.find('cfdi:Receptor', ns)
    if receptor is None:
        return None

    rfc_receptor    = receptor.get('Rfc', '')
    nombre_receptor = receptor.get('Nombre', '')

    total            = float(root.get('Total',       '0') or 0)
    subtotal         = float(root.get('SubTotal',    '0') or 0)
    tipo_comprobante = root.get('TipoDeComprobante', 'I')
    forma_pago       = root.get('FormaPago', '')
    folio            = (root.get('Serie', '') or '') + (root.get('Folio', '') or '')
    folio            = folio.strip()

    # UUID del timbre
    tfd  = root.find('.//tfd:TimbreFiscalDigital', ns)
    uuid = tfd.get('UUID', '') if tfd is not None else ''

    base = {
        'archivo':          os.path.basename(path_xml),
        'fecha':            dt.date().strftime('%d/%m/%Y'),
        'hora':             dt.strftime('%H:%M'),
        'folio':            folio,
        'uuid':             uuid,
        'rfc_receptor':     rfc_receptor,
        'nombre_receptor':  nombre_receptor,
        'total':            total,
        'subtotal':         subtotal,
        'forma_pago':       forma_pago,
        'forma_pago_nombre': FORMA_PAGO.get(forma_pago, f'FP-{forma_pago}'),
        'tipo_comprobante': tipo_comprobante,
    }

    # ── Nota de crédito ────────────────────────────────────────
    if tipo_comprobante == 'E':
        relacionados = root.find('cfdi:CfdiRelacionados', ns)
        tipo_rel = relacionados.get('TipoRelacion', '') if relacionados is not None else ''
        conceptos = root.findall('cfdi:Conceptos/cfdi:Concepto', ns)
        no_id = conceptos[0].get('NoIdentificacion', '') if conceptos else ''
        base['tipo']             = 'nota_credito'
        base['tipo_relacion']    = tipo_rel
        base['ticket_relacionado'] = no_id
        return base

    # ── Factura global ─────────────────────────────────────────
    info_global = root.find('cfdi:InformacionGlobal', ns)
    if info_global is not None and rfc_receptor == RFC_GLOBAL:
        conceptos = root.findall('cfdi:Conceptos/cfdi:Concepto', ns)
        base['tipo']         = 'global'
        base['num_tickets']  = len(conceptos)
        base['periodicidad'] = info_global.get('Periodicidad', '')
        base['periodo']      = (f"{info_global.get('Meses','')}"
                                f"/{info_global.get('Año','')}")
        return base

    # ── Persona moral (RFC 12 chars) ───────────────────────────
    if len(rfc_receptor) == 12 and rfc_receptor not in (RFC_GLOBAL, RFC_EXTRANJERO):
        if forma_pago == '01':
            base['tipo'] = 'pm_efectivo'
        elif forma_pago in ('03', '04', '28', '29'):
            base['tipo'] = 'pm_electronico'
        else:
            base['tipo'] = 'pm_otro'
        return base

    # ── Persona física con RFC ─────────────────────────────────
    if len(rfc_receptor) == 13:
        base['tipo'] = 'persona_fisica'
        return base

    base['tipo'] = 'otro'
    return base


# ── Función principal: lee todas las facturas del día ─────────────────────────

def leer_facturas_del_dia(fecha=None, carpeta=None):
    """
    Lee todos los XMLs de `carpeta` y los clasifica para la fecha dada.

    Retorna dict:
      {
        'carpeta':          str,
        'total_xmls':       int,
        'global':           [dict, ...],
        'pm_efectivo':      [dict, ...],   ← facturas PM cobradas en efectivo
        'pm_electronico':   [dict, ...],
        'nota_credito':     [dict, ...],
        'otros':            [dict, ...],
        'total_global':     float,
        'total_pm_efectivo': float,
        'error':            str o None,
      }
    """
    if fecha is None:
        fecha = date.today()

    if carpeta is None:
        # Intentar importar desde config
        try:
            from config import RUTA_CFDI
            carpeta = encontrar_carpeta_xmls(RUTA_CFDI)
        except ImportError:
            carpeta = encontrar_carpeta_xmls()

    vacío = {
        'carpeta': carpeta,
        'total_xmls': 0,
        'global': [], 'pm_efectivo': [], 'pm_electronico': [],
        'nota_credito': [], 'otros': [],
        'total_global': 0.0, 'total_pm_efectivo': 0.0,
        'error': None,
    }

    if carpeta is None:
        vacío['error'] = 'No se encontró carpeta de XMLs CFDI'
        return vacío

    xmls = glob.glob(os.path.join(carpeta, '*.xml'))
    # También subcarpetas un nivel (sin recursión profunda)
    try:
        for sub in os.scandir(carpeta):
            if sub.is_dir():
                xmls += glob.glob(os.path.join(sub.path, '*.xml'))
    except Exception:
        pass
    xmls = list(set(xmls))

    vacío['total_xmls'] = len(xmls)

    for path in sorted(xmls):
        r = analizar_xml(path, fecha)
        if r is None:
            continue
        tipo = r.get('tipo', 'otro')
        if tipo == 'global':
            vacío['global'].append(r)
        elif tipo == 'pm_efectivo':
            vacío['pm_efectivo'].append(r)
        elif tipo in ('pm_electronico', 'pm_otro'):
            vacío['pm_electronico'].append(r)
        elif tipo == 'nota_credito':
            vacío['nota_credito'].append(r)
        else:
            vacío['otros'].append(r)

    vacío['total_global']      = sum(f['total'] for f in vacío['global'])
    vacío['total_pm_efectivo'] = sum(f['total'] for f in vacío['pm_efectivo'])

    return vacío


# ── Uso autónomo ───────────────────────────────────────────────────────────────

def _parsear_fecha_arg(arg):
    for fmt in ('%Y-%m-%d', '%d/%m/%Y', '%d-%m-%Y'):
        try:
            return datetime.strptime(arg.strip(), fmt).date()
        except ValueError:
            continue
    return None


def main():
    fecha = date.today()
    if len(sys.argv) > 1:
        fecha = _parsear_fecha_arg(sys.argv[1])
        if fecha is None:
            print(f"[!] Fecha no reconocida: {sys.argv[1]}")
            return

    print('=' * 65)
    print(f'  LECTOR CFDI — {fecha.strftime("%d/%m/%Y")}')
    print('=' * 65)

    res = leer_facturas_del_dia(fecha)

    if res['error']:
        print(f'\n  [!] {res["error"]}')
        return

    print(f'  Carpeta  : {res["carpeta"]}')
    print(f'  XMLs     : {res["total_xmls"]}')

    if res['global']:
        print(f'\n  ── FACTURA GLOBAL ──')
        for f in res['global']:
            print(f'  {f["archivo"]}  {f["hora"]}  tickets={f["num_tickets"]}  '
                  f'Total=${f["total"]:,.2f}')

    if res['pm_efectivo']:
        print(f'\n  ── PM EN EFECTIVO ({len(res["pm_efectivo"])}) ──')
        for f in res['pm_efectivo']:
            print(f'  Folio:{f["folio"]:<10}  {f["nombre_receptor"][:30]:<30}  '
                  f'${f["total"]:>10,.2f}')
        print(f'  SUBTOTAL PM efectivo: ${res["total_pm_efectivo"]:>10,.2f}')

    if res['pm_electronico']:
        print(f'\n  ── PM ELECTRÓNICO ({len(res["pm_electronico"])}) ──')
        for f in res['pm_electronico']:
            print(f'  Folio:{f["folio"]:<10}  {f["forma_pago_nombre"]:<20}  '
                  f'${f["total"]:>10,.2f}')

    if res['nota_credito']:
        print(f'\n  ── NOTAS DE CRÉDITO ({len(res["nota_credito"])}) ──')
        for f in res['nota_credito']:
            print(f'  {f["archivo"]}  ticket={f["ticket_relacionado"]}  '
                  f'${f["total"]:,.2f}')

    if not any([res['global'], res['pm_efectivo'], res['pm_electronico'],
                res['nota_credito']]):
        print('\n  Sin facturas CFDI para esta fecha.')

    print()
    print('=' * 65)


if __name__ == '__main__':
    main()
    if sys.platform == 'win32':
        input('\nEnter para cerrar...')
