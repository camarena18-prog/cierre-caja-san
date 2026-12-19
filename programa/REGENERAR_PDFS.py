# -*- coding: utf-8 -*-
"""
REGENERAR_PDFS.py - Crea los PDF de cierre que faltan a partir de los JSON.

Uso:  python REGENERAR_PDFS.py            (solo los que no tienen PDF)
      python REGENERAR_PDFS.py --todos    (rehace todos)
      python REGENERAR_PDFS.py 20261215   (rehace solo ese dia)
No necesita instalar nada.
"""
import glob
import json
import os
import re
import sys
from datetime import datetime, timedelta

AQUI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, AQUI)

from ajustes import RUTA_CIERRES, NOMBRE_NEGOCIO, LOGO_EMPRESA
from generar_pdf_cierre import generar_pdf

ORDEN = ['manana', 'manana2', 'tarde', 'unico']


def _json(ruta):
    with open(ruta, encoding='utf-8') as f:
        return json.load(f)


def regenerar(rutas_json_dia, fecha, turno, forzar=True):
    """Genera CierreCaja_<fecha>_<turno>.pdf. Devuelve la ruta o None."""
    pdf = os.path.join(RUTA_CIERRES, 'CierreCaja_%s_%s.pdf' % (fecha, turno))
    if os.path.isfile(pdf) and not forzar:
        return None
    datos = {t: _json(r) for t, r in rutas_json_dia.items()}
    d = datos[turno]
    if turno in ('tarde', 'unico'):
        turnos = [datos[t] for t in ('manana', 'manana2') if t in datos] + [d]
    elif turno == 'manana2' and 'manana' in datos:
        turnos = [datos['manana'], d]
    else:
        turnos = [d]
    pm = [dict(p) for p in (d.get('pm_lista') or [])]
    for p in pm:
        p['_correccion_pago'] = p.get('correccion_pago', '')
    if turno in ('tarde', 'unico') and len(turnos) > 1:
        h1 = turnos[0].get('hora_salida', '') or ''
        h2 = turnos[1].get('hora_salida', '') if len(turnos) >= 3 else ''
        for p in pm:
            h = p.get('hora_emision', '99:99') or '99:99'
            p['turno_pm'] = ('MAÑANA' if h1 and h <= h1 else
                             'MAÑANA 2' if h2 and h <= h2 else 'TARDE')
    total_pm = sum(p.get('total', 0) for p in pm if not p.get('_correccion_pago'))
    f = datetime.strptime(fecha, '%Y%m%d').date()
    generar_pdf(turnos_raw=turnos, facturas_pm=pm, total_pm=total_pm, fecha=f,
                ruta_salida=pdf, negocio=NOMBRE_NEGOCIO, logo_path=LOGO_EMPRESA)
    return pdf


def regenerar_pendientes(todos=False, solo_fecha=None, log=print, dias=None):
    porDia = {}
    for r in glob.glob(os.path.join(RUTA_CIERRES, 'cierre_*_*.json')):
        m = re.match(r'cierre_(\d{8})_(manana2|manana|tarde|unico)\.json$',
                     os.path.basename(r))
        if m:
            porDia.setdefault(m.group(1), {})[m.group(2)] = r
    hechos = []
    for fecha in sorted(porDia):
        if solo_fecha and fecha != solo_fecha:
            continue
        if dias is not None:
            lim = (datetime.now() - timedelta(days=dias)).strftime('%Y%m%d')
            if fecha < lim:
                continue
        for turno in ORDEN:
            if turno not in porDia[fecha]:
                continue
            try:
                r = regenerar(porDia[fecha], fecha, turno,
                              forzar=bool(todos or solo_fecha))
                if r:
                    log('[OK] ' + r)
                    hechos.append(r)
            except Exception as e:
                log('[ERROR] %s %s: %s' % (fecha, turno, e))
    return hechos


if __name__ == '__main__':
    args = sys.argv[1:]
    todos = '--todos' in args
    fecha = next((a for a in args if re.fullmatch(r'\d{8}', a)), None)
    h = regenerar_pendientes(todos, fecha)
    print('\nPDF generados: %d' % len(h))
    if sys.stdin and sys.stdin.isatty():
        input('Enter para cerrar...')
