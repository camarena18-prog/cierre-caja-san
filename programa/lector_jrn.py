# ============================================================
#  Lector de archivos .jrn — Japain SAN
# ============================================================
import re, glob, os
from datetime import datetime, date, timedelta

PATRON_DESC     = re.compile(r'DESC\.\s*(?:VENTA|ART\.)-(\d+\.?\d*)%\s+-?\$?([\d,]+\.?\d*)')
PATRON_DESC_M   = re.compile(r'DESC\.\s*MONTO\s+-?\$?([\d,]+\.?\d*)')   # descuento por monto fijo
PATRON_SALDO_ANT= re.compile(r'SALDO ANTERIOR\s+\$?([\d,]+\.?\d*)')     # precio antes del desc.monto
PATRON_ARTS     = re.compile(r'(\d+)\s+ARTICULOS\s+VENDIDOS')
PATRON_FOLIO    = re.compile(r'#[*!](\d+)')
PATRON_FOLIO_Z  = re.compile(r'#&(\d+)')
PATRON_VEND     = re.compile(r'Vend:\s*([^\n]+)')
PATRON_HORA     = re.compile(r'(\d{2}/\d{2}/\d{4})\s+(\d{2}:\d{2}:\d{2}(?:am|pm)?)')
PATRON_SALDO_M  = re.compile(r'SALDO PENDIENTE\s*\*+\s*(\d+)\s*\*+')
PATRON_SALDO_C  = re.compile(r'SALDO PENDIENTE\s+([\d,\s\n]+)')
PATRON_TOTAL    = re.compile(r'T\s*O\s*T\s*A\s*L\s+\$?([\d,]+\.\d{2})')
PATRON_AUTORIZACION = re.compile(
    r'(?:Aut(?:orizo?)?|Sup(?:ervisor)?|Clave\s*sup)[:\s]+([^\n]+)',
    re.IGNORECASE
)

# Pagos por tipo (en tickets individuales)
# El POS imprime "EFECTIVO   $100.00" con signo $ antes del monto
PATRON_EFECTIVO      = re.compile(r'\bEFECTIVO\s+\$?([\d,]+\.\d{2})')
PATRON_TARJETA       = re.compile(r'\bTARJETA\s+\$?([\d,]+\.\d{2})')
# Tarjeta con o sin tipo: "TARJETA $x", "TARJETA DEBITO $x", "TARJETA CREDITO $x"
PATRON_TARJETA_TIPO  = re.compile(
    r'^\s*(TARJETA(?:\s+(?:DEBITO|DÉBITO|CREDITO|CRÉDITO))?)\s+\$?([\d,]+\.\d{2})\s*$',
    re.IGNORECASE | re.MULTILINE)
# Cajero del ticket (algunos negocios imprimen "Caj: NOMBRE")
PATRON_CAJERO        = re.compile(r'^\s*Caj:\s*(.+?)\s*$', re.MULTILINE)
# Renglón de la sección INFORMACION DE FORMAS DE PAGO: NOMBRE  $declarado  $en_caja
PATRON_Z_FORMA_PAGO  = re.compile(
    r'^([A-ZÁÉÍÓÚÑ][A-ZÁÉÍÓÚÑ0-9 .]*?)\s+\$([\d,]+\.\d{2})\s+\$([\d,]+\.\d{2})\s*$',
    re.MULTILINE)
# Variante de DEPOSITOS A REALIZAR: "EN CAJA+RETIROS  $x" (incluye tarjetas)
PATRON_Z_DEP_RETIROS = re.compile(
    r'DEPOSITOS\s+A\s+REALIZAR\s*\*{0,3}\s*EN\s+CAJA\s*\+\s*RETIROS\s+\$([\d,]+\.\d{2})',
    re.IGNORECASE)
PATRON_TRANSFERENCIA = re.compile(r'\bTRANSFERENCIA\s+\$?([\d,]+\.\d{2})')
PATRON_CAMBIO        = re.compile(r'\b(?:CAMBIO|C\s*A\s*M\s*B\s*I\s*O)\s+\$?([\d,]+\.\d{2})')

# Cancelaciones
PATRON_CANCELADO = re.compile(r'CANCEL|ANULAD', re.IGNORECASE)

# Corte Z — línea de departamento: número + venta + impuesto
# Ejemplo: "1              -$172.18        -$27.55"
PATRON_DEPTO_LINEA = re.compile(
    r'^\s*(\d+)\s+(-?\$[\d,]+\.\d{2})\s+(-?\$[\d,]+\.\d{2})',
    re.MULTILINE
)
# Totales en corte Z — sección INFORMACION DE FORMAS DE PAGO → columna EN CAJA
# Formato: EFECTIVO    $0.00   $3,010.75   (DECLARADO  EN_CAJA)
# El patrón captura el SEGUNDO monto (EN CAJA), ignorando TIEMPO AIRE que sólo tiene uno.
PATRON_Z_EN_CAJA_EF  = re.compile(
    r'EFECTIVO\s+\$[\d,]+\.\d{2}\s+\$([\d,]+\.\d{2})', re.IGNORECASE)
PATRON_Z_EN_CAJA_TDC = re.compile(
    r'TARJETA\s+\$[\d,]+\.\d{2}\s+\$([\d,]+\.\d{2})', re.IGNORECASE)
PATRON_Z_EN_CAJA_TRA = re.compile(
    r'TRANSFERENCIA\s+\$[\d,]+\.\d{2}\s+\$([\d,]+\.\d{2})', re.IGNORECASE)
# DEPOSITOS A REALIZAR — monto en la línea siguiente al encabezado
PATRON_Z_DEPOSITOS   = re.compile(
    r'DEPOSITOS\s+A\s+REALIZAR\s*\*{0,3}\s*\$([\d,]+\.\d{2})', re.IGNORECASE)
PATRON_Z_TOTAL_VENTA   = re.compile(r'TOTAL\s+VENTA[S]?\s+\$?([\d,]+\.\d{2})', re.IGNORECASE)
# Patrones legacy (sólo un monto) — se usan como fallback
PATRON_Z_EFECTIVO      = re.compile(r'EFECTIVO\s+\$?([\d,]+\.\d{2})', re.IGNORECASE)
PATRON_Z_TARJETA       = re.compile(r'TARJETA\s+\$?([\d,]+\.\d{2})', re.IGNORECASE)
PATRON_Z_TRANSFERENCIA = re.compile(r'TRANSFERENCIA\s+\$?([\d,]+\.\d{2})', re.IGNORECASE)

# Nombre de departamentos estándar Japain SAN
DEPTOS_STD = {
    '1': 'ESCOLAR', '2': 'MERCERIA', '3': 'OFICINA', '4': 'IMPRENTA',
    '5': 'FIESTAS Y REGALOS', '6': 'COMPUTACION', '7': 'VARIOS',
    '8': 'JUGUETERIA', '9': 'DEPORTES', '10': 'ARTE Y DIBUJO',
    '11': 'DULCERIA', '12': 'COPIAS', '13': 'ENCUADERNACION',
    '14': 'FOTOGRAFIA', '15': 'BEBIDAS', '16': 'ROPA',
    '17': 'SERVICIOS', '18': 'OTROS',
}

# Palabras clave que NO son líneas de artículo
_EXCLUIR = {
    'SALDO ANTERIOR', 'SALDO PENDIENTE', 'DESC.', 'T O T A L', 'TOTAL PAGOS',
    'EFECTIVO', 'CAMBIO', 'C A M B I O', 'A GRAV', 'PIEZAS TOTAL',
    'TARJETA', 'CHEQUE', 'CREDITO', 'TRANSFERENCIA', 'GRACIAS', 'REGRESE',
    'DESCRIPCION', 'PRECIO', 'FOLIO', 'VEND:', 'IVA', 'ARTICULOS VENDIDOS',
    'VIVA,', 'MARIA', 'TEL:', 'EMAIL', 'C.P.', 'AV ', 'CURP', 'TIMH',
    'WHATSAPP', 'SUBTOTAL', 'RETENCION', 'MONEDA', 'TIPO CAMBIO',
}

# Palabras extra del encabezado del ticket de cada negocio (config.py)
try:
    import ajustes as _aj
    _EXCLUIR |= {str(p).upper() for p in _aj.PALABRAS_ENCABEZADO_TICKET if str(p).strip()}
    _HORA_CORTE_DEF = _aj.HORA_CORTE_TURNOS_MIN
    _ENCABEZADO_EXTRA = tuple(str(p).upper() for p in _aj.PALABRAS_ENCABEZADO_TICKET
                              if str(p).strip())
except Exception:
    _HORA_CORTE_DEF = 14 * 60
    _ENCABEZADO_EXTRA = ()

_PATRONES_JRN = {'CAJA': 'j0101*.jrn', 'MOSTRADOR1': 'j0102*.jrn', 'MOSTRADOR2': 'j0103*.jrn'}
try:
    _PATRONES_JRN.update(_aj.PATRONES_JRN)
except Exception:
    pass

PATRON_PRECIO_LINEA = re.compile(r'\$([0-9,]+\.\d{2})[A-Za-z]?\s*$')

# Línea de cantidad del POS Japain SAN. Variantes observadas:
#   "N PZA X $unit= $total"   "N PIEZ X $unit= $total"
#   "N PIEZX $unit= $total"   "N PZ X $unit= $total"  (sin espacio entre PIEZ y X)
PATRON_QTY_LINE = re.compile(
    r'^\s*\d+\s+(?:PIE(?:Z(?:AS?)?)?X?|PZA?S?)\s*X?\s+\$[\d,]+\.\d{2}=\s+\$([\d,]+\.\d{2})[A-Za-z]?\s*$',
    re.IGNORECASE
)


def _precio_qty(m):
    """Extrae el precio total de un match de PATRON_QTY_LINE."""
    return float(m.group(1).replace(',', ''))


def _es_linea_articulo(linea):
    l = linea.strip()
    if not l or l.startswith('-') or l.startswith('=') or l.startswith('#'):
        return False
    if not PATRON_PRECIO_LINEA.search(l):
        return False
    lu = l.upper()
    if any(kw in lu for kw in _EXCLUIR):
        return False
    if re.search(r'-\s*\$', l):
        return False
    return True


def parsear_articulos(bloque):
    """
    Extrae la lista de artículos de un bloque de ticket.

    Maneja dos formatos de Japain SAN:
      • Artículo sencillo:  DESCRIPCION           $PRECIO
      • Artículo múltiple:  DESCRIPCION
                                N PZA X $UNIT= $TOTAL
    """
    es_pago_saldo = bool(PATRON_SALDO_ANT.search(bloque))
    if es_pago_saldo:
        return [], True

    articulos = []
    lineas = bloque.split('\n')
    desc_pendiente = None  # descripción de la línea anterior sin precio

    for linea in lineas:
        l = linea.strip()

        # Línea vacía o separador → reset
        if not l or l.startswith('-') or l.startswith('=') or l.startswith('#'):
            desc_pendiente = None
            continue

        # ── Línea de cantidad "N PZA X $X= $TOTAL" ──────────────────────────
        m_qty = PATRON_QTY_LINE.match(linea)
        if m_qty:
            precio = _precio_qty(m_qty)
            if desc_pendiente and len(desc_pendiente) >= 2:
                articulos.append({'desc': desc_pendiente, 'precio': precio})
            desc_pendiente = None
            continue

        # ── Artículo sencillo con precio al final ────────────────────────────
        m_p = PATRON_PRECIO_LINEA.search(l)
        if m_p:
            lu = l.upper()
            if not any(kw in lu for kw in _EXCLUIR) and not re.search(r'-\s*\$', l):
                precio = float(m_p.group(1).replace(',', ''))
                desc = l[:m_p.start()].strip()
                if len(desc) >= 2:
                    articulos.append({'desc': desc, 'precio': precio})
            desc_pendiente = None
            continue

        # ── Línea de descripción sin precio (candidato a multi-línea) ────────
        lu = l.upper()
        if not any(kw in lu for kw in _EXCLUIR):
            desc_pendiente = l
        else:
            desc_pendiente = None

    return articulos, False


def leer_archivo(path):
    for enc in ('latin-1', 'utf-8', 'cp1252'):
        try:
            with open(path, encoding=enc) as f:
                return f.read()
        except Exception:
            pass
    return ""


def parsear_fecha(nombre_archivo):
    """j[TTTT][DD][MM][YY].jrn → date"""
    base = os.path.basename(nombre_archivo)
    try:
        dd = int(base[5:7])
        mm = int(base[7:9])
        yy = int(base[9:11])
        return date(2000 + yy, mm, dd)
    except Exception:
        return None


def _hora_a_minutos(hora_str):
    """'14:30:00' o '02:30:00pm' → minutos desde medianoche."""
    try:
        h = hora_str.strip().lower()
        es_pm = h.endswith('pm')
        es_am = h.endswith('am')
        h = h.replace('am', '').replace('pm', '').strip()
        partes = h.split(':')
        hh = int(partes[0])
        mm = int(partes[1]) if len(partes) > 1 else 0
        if es_pm and hh != 12:
            hh += 12
        elif es_am and hh == 12:
            hh = 0
        return hh * 60 + mm
    except Exception:
        return -1


def es_bloque_corte_z(bloque):
    """True si el bloque es un Corte Z (#& + 'CORTE DIARIO Z' o 'CORTE Z')."""
    if not bloque.strip().startswith('#&'):
        return False
    return bool(re.search(r'CORTE\s+(?:DIARIO\s+)?[ZX]|REPORTE\s+DEPARTAMENTAL', bloque, re.IGNORECASE))


def parsear_corte_z(bloque, fuente, fecha_archivo):
    """
    Parsea un bloque de Corte Z (#&NNNN).
    Extrae: folio, fecha, hora, departamentos con venta/impuesto, totales.
    """
    fm = PATRON_FOLIO_Z.search(bloque)
    folio = fm.group(1).lstrip('0') or '0' if fm else '?'

    hm = PATRON_HORA.search(bloque)
    if hm:
        try:
            fecha = datetime.strptime(hm.group(1), '%d/%m/%Y').date()
            hora  = hm.group(2)
        except Exception:
            fecha = fecha_archivo
            hora  = ''
    else:
        fecha = fecha_archivo
        hora  = ''

    minutos = _hora_a_minutos(hora)

    # Parsear departamentos: buscar nombre en línea anterior al número
    departamentos = []
    lines = bloque.split('\n')
    dept_nombre_pendiente = None
    for linea in lines:
        linea_s = linea.strip()
        # ¿Línea de datos de depto? número + $venta + $impuesto
        m = PATRON_DEPTO_LINEA.match(linea)
        if m:
            num    = m.group(1)
            venta  = float(m.group(2).replace('$', '').replace(',', ''))
            impuesto = float(m.group(3).replace('$', '').replace(',', ''))
            nombre = dept_nombre_pendiente or DEPTOS_STD.get(num, f'Dept {num}')
            departamentos.append({
                'num': num, 'nombre': nombre,
                'venta': venta, 'impuesto': impuesto
            })
            dept_nombre_pendiente = None
            continue
        # ¿Línea de nombre de depto? Todo mayúsculas, sin números al inicio, longitud razonable
        if (linea_s and re.match(r'^[A-ZÁÉÍÓÚÜÑ\s/&]+$', linea_s)
                and len(linea_s) >= 3 and len(linea_s) <= 30
                and not any(kw in linea_s for kw in
                            ('VIVA', 'DEPTO', 'VENTA', 'IMPUESTO', 'REPORTE',
                             'CORTE', 'FOLIO', 'TOTAL', 'DEPARTAMENTAL')
                            + _ENCABEZADO_EXTRA)):
            dept_nombre_pendiente = linea_s

    total_venta = sum(d['venta'] for d in departamentos)
    total_impuesto = sum(d['impuesto'] for d in departamentos)

    # ── Sección INFORMACION DE FORMAS DE PAGO → EN CAJA (valores reales) ──────
    # El JRN tiene dos columnas: DECLARADO  EN_CAJA.
    # El patrón EN_CAJA captura el segundo monto (y no confunde con TIEMPO AIRE,
    # que sólo tiene un monto por línea).
    ef_m  = PATRON_Z_EN_CAJA_EF.search(bloque)
    tdc_m = PATRON_Z_EN_CAJA_TDC.search(bloque)
    tra_m = PATRON_Z_EN_CAJA_TRA.search(bloque)
    dep_m = PATRON_Z_DEPOSITOS.search(bloque)

    en_caja_efectivo      = float(ef_m.group(1).replace(',', ''))  if ef_m  else None
    en_caja_tarjeta       = float(tdc_m.group(1).replace(',', '')) if tdc_m else None
    en_caja_transferencia = float(tra_m.group(1).replace(',', '')) if tra_m else None
    depositos_realizar    = float(dep_m.group(1).replace(',', '')) if dep_m else None

    # Todas las formas de pago de la sección (cada negocio puede tener otras:
    # TARJETA DEBITO, TARJETA CREDITO, CHEQUE, VALES...).  [(nombre, en_caja)]
    formas_pago = []
    i_fp = bloque.upper().find('INFORMACION DE FORMAS DE PAGO')
    if i_fp >= 0:
        seccion = bloque[i_fp:]
        for corte in ('\n-', 'TOTAL ', 'DEPOSITOS'):
            j = seccion.find(corte, 10)
            if j > 0:
                seccion = seccion[:j]
        for m in PATRON_Z_FORMA_PAGO.finditer(seccion):
            nombre = ' '.join(m.group(1).split()).upper()
            if nombre in ('TOTAL', 'FALTANTE', 'SOBRANTE'):
                continue
            formas_pago.append((nombre, float(m.group(3).replace(',', ''))))
    tarjetas = [(n, v) for n, v in formas_pago if n.startswith('TARJETA')]
    if en_caja_tarjeta is None and tarjetas:
        en_caja_tarjeta = round(sum(v for _, v in tarjetas), 2)
    if en_caja_transferencia is None:
        tr = [v for n, v in formas_pago if n.startswith('TRANSFER')]
        if tr:
            en_caja_transferencia = round(sum(tr), 2)

    # "EN CAJA+RETIROS" incluye tarjetas y transferencias: se restan para
    # dejar solo el efectivo bruto (efectivo en caja + retiros), como en Viva.
    if depositos_realizar is None:
        dr = PATRON_Z_DEP_RETIROS.search(bloque)
        if dr:
            no_efectivo = sum(v for n, v in formas_pago if n != 'EFECTIVO')
            depositos_realizar = round(float(dr.group(1).replace(',', '')) - no_efectivo, 2)

    # El label definitivo se asigna en agrupar_cortes_z_por_dia (por posición en el día).
    label_corte = 'Corte Z'

    return {
        'tipo': 'corte_z',
        'folio': folio,
        'fuente': fuente,
        'fecha': fecha,
        'hora': hora,
        'minutos': minutos,
        'label_corte': label_corte,
        'departamentos': departamentos,
        'total_venta': total_venta,
        'total_impuesto': total_impuesto,
        # Valores reales (sección EN CAJA del JRN):
        'en_caja_efectivo':      en_caja_efectivo,
        'en_caja_tarjeta':       en_caja_tarjeta,
        'en_caja_transferencia': en_caja_transferencia,
        'formas_pago':           formas_pago,
        'depositos_realizar':    depositos_realizar,
    }


def parsear_ticket(bloque, fuente, fecha_archivo):
    fm = PATRON_FOLIO.match(bloque)
    folio = fm.group(1).lstrip('0') or '0' if fm else '?'

    vm = PATRON_VEND.search(bloque)
    vendedor = vm.group(1).strip() if vm else ''

    hm = PATRON_HORA.search(bloque)
    if hm:
        try:
            fecha = datetime.strptime(hm.group(1), '%d/%m/%Y').date()
            hora  = hm.group(2)
        except Exception:
            fecha = fecha_archivo
            hora  = ''
    else:
        fecha = fecha_archivo
        hora  = ''

    descs = []
    for dm in PATRON_DESC.finditer(bloque):
        pct   = float(dm.group(1))
        monto = abs(float(dm.group(2).replace(',', '')))
        descs.append({'pct': pct, 'monto': monto, 'tipo': '%'})

    sam = PATRON_SALDO_ANT.search(bloque)
    saldo_ant = float(sam.group(1).replace(',', '')) if sam else 0.0
    for dm in PATRON_DESC_M.finditer(bloque):
        monto = abs(float(dm.group(1).replace(',', '')))
        pct = round(monto / saldo_ant * 100, 1) if saldo_ant > 0 else 0.0
        descs.append({'pct': pct, 'monto': monto, 'tipo': 'MONTO'})

    am = PATRON_ARTS.search(bloque)
    num_arts = int(am.group(1)) if am else 0

    tm = PATRON_TOTAL.search(bloque)
    total = float(tm.group(1).replace(',', '')) if tm else 0.0

    em = PATRON_EFECTIVO.search(bloque)
    efectivo = float(em.group(1).replace(',', '')) if em else 0.0

    tarjeta_tipos = {}
    for tm_ in PATRON_TARJETA_TIPO.finditer(bloque):
        nom = ' '.join(tm_.group(1).upper().replace('É', 'E').split())
        tarjeta_tipos[nom] = tarjeta_tipos.get(nom, 0.0) + float(tm_.group(2).replace(',', ''))
    if tarjeta_tipos:
        tarjeta = round(sum(tarjeta_tipos.values()), 2)
    else:
        tam = PATRON_TARJETA.search(bloque)
        tarjeta = float(tam.group(1).replace(',', '')) if tam else 0.0

    cjm = PATRON_CAJERO.search(bloque)
    cajero = cjm.group(1).strip() if cjm else None

    tram = PATRON_TRANSFERENCIA.search(bloque)
    transferencia = float(tram.group(1).replace(',', '')) if tram else 0.0

    cam = PATRON_CAMBIO.search(bloque)
    cambio = float(cam.group(1).replace(',', '')) if cam else 0.0
    efectivo_neto = max(0.0, efectivo - cambio)

    es_cancelado = bool(PATRON_CANCELADO.search(bloque))

    saldo_ref = None
    sp_m = PATRON_SALDO_M.search(bloque)
    if sp_m:
        saldo_ref = sp_m.group(1).lstrip('0') or '0'

    saldo_refs_caja = []
    sp2 = PATRON_SALDO_C.search(bloque)
    if sp2 and 'SALDO ANTERIOR' in bloque:
        saldo_refs_caja = [x.strip().lstrip('0') or '0'
                           for x in re.findall(r'\d{4,}', sp2.group(1))]

    articulos, es_pago_saldo = parsear_articulos(bloque)

    autm = PATRON_AUTORIZACION.search(bloque)
    autorizador = autm.group(1).strip() if autm else None

    minutos = _hora_a_minutos(hora)

    return {
        'folio': folio,
        'fuente': fuente,
        'fecha': fecha,
        'hora': hora,
        'minutos': minutos,
        'vendedor': vendedor,
        'descs': descs,
        'num_arts': num_arts,
        'total': total,
        'efectivo': efectivo,
        'tarjeta': tarjeta,
        'tarjeta_tipos': tarjeta_tipos,
        'cajero': cajero,
        'transferencia': transferencia,
        'cambio': cambio,
        'efectivo_neto': efectivo_neto,
        'es_cancelado': es_cancelado,
        'saldo_ref': saldo_ref,
        'saldo_refs_caja': saldo_refs_caja,
        'articulos': articulos,
        'es_pago_saldo': es_pago_saldo,
        'autorizador': autorizador,
        'bloque': bloque,
    }


def cargar_tickets(rutas, fecha_inicio=None, fecha_fin=None):
    """
    Lee todos los .jrn y separa tickets normales de cortes Z (#&).
    Retorna (tickets, cortes_z).
    """
    PATRONES = dict(_PATRONES_JRN)
    tickets = []
    cortes_z = []

    for fuente, patron in PATRONES.items():
        directorio = rutas.get(fuente, '')
        if not directorio or not os.path.isdir(directorio):
            continue
        for path in sorted(glob.glob(os.path.join(directorio, patron))):
            if os.path.getsize(path) == 0:
                continue
            fecha_arch = parsear_fecha(path)
            if fecha_arch is None:
                continue
            if fecha_inicio and fecha_arch < fecha_inicio:
                continue
            if fecha_fin and fecha_arch > fecha_fin:
                continue
            texto = leer_archivo(path)
            # Dividir en bloques: #* tickets normales, #! cancelados, #& cortes Z
            bloques = re.split(r'(?=#[*!&]\d)', texto)
            for b in bloques:
                if not b.strip():
                    continue
                if es_bloque_corte_z(b):
                    cz = parsear_corte_z(b, fuente, fecha_arch)
                    cortes_z.append(cz)
                elif b.strip().startswith('#'):
                    t = parsear_ticket(b, fuente, fecha_arch)
                    tickets.append(t)

    # ── Cruzar tickets de CAJA (pago de saldo) con originales de MOSTRADOR ──
    idx_mostrador = {}
    for t in tickets:
        if t['fuente'] in ('MOSTRADOR1', 'MOSTRADOR2') and t['saldo_ref']:
            idx_mostrador[t['saldo_ref']] = t

    for t in tickets:
        if t['es_pago_saldo'] and not t['articulos']:
            refs = t.get('saldo_refs_caja') or []
            m = re.search(r'SALDO PENDIENTE\s+(\d+)', t['bloque'])
            if m:
                refs = list(set(refs + [m.group(1).lstrip('0') or '0']))
            for ref in refs:
                if ref in idx_mostrador:
                    orig = idx_mostrador[ref]
                    t['articulos'] = orig['articulos']
                    t['ref_original'] = {
                        'folio': orig['folio'],
                        'fuente': orig['fuente'],
                        'fecha': orig['fecha'],
                    }
                    break

    return tickets, cortes_z


def tickets_con_descuento(tickets):
    return [t for t in tickets if t['descs']]


def tickets_cancelados(tickets):
    return [t for t in tickets if t.get('es_cancelado')]


def tickets_no_venta(tickets):
    return [t for t in tickets
            if t['total'] == 0.0 and t['num_arts'] == 0
            and not t.get('es_cancelado')
            and not t['descs']
            and t['folio'] != '?']


def calcular_ventas(todos_tickets, hora_corte=None):
    """
    Ventas por corte desde tickets individuales (como referencia/respaldo).
    Separa ventas reales de cobros de saldo (cartera).
    """
    if hora_corte is None:
        hora_corte = _HORA_CORTE_DEF
    def _sumar(lista):
        return {
            'tickets':       len(lista),
            'total':         sum(t['total'] for t in lista),
            'efectivo_neto': sum(t['efectivo_neto'] for t in lista),
            'tarjeta':       sum(t['tarjeta'] for t in lista),
            'transferencia': sum(t['transferencia'] for t in lista),
        }
    # Ventas reales: excluir cobros de saldo y cancelaciones
    ventas = [t for t in todos_tickets
              if t['total'] > 0
              and not t.get('es_cancelado')
              and not t.get('es_pago_saldo')]
    # Cobros de cartera: clientes pagando saldo pendiente (no son ventas nuevas)
    cobros = [t for t in todos_tickets
              if t['total'] > 0
              and not t.get('es_cancelado')
              and t.get('es_pago_saldo')]
    c1 = [t for t in ventas if 0 <= t['minutos'] < hora_corte]
    c2 = [t for t in ventas if t['minutos'] >= hora_corte]
    return {
        'corte1':       _sumar(c1),
        'corte2':       _sumar(c2),
        'total':        _sumar(ventas),
        'cobros_saldo': _sumar(cobros),
    }


def agrupar_cortes_z_por_dia(cortes_z):
    """
    Agrupa cortes Z por fecha, ordenados por hora.
    Asigna etiqueta secuencial: Corte 1, Corte 2... (o Corte Único si sólo hay uno).
    """
    from collections import defaultdict
    por_dia = defaultdict(list)
    for cz in sorted(cortes_z, key=lambda c: (c['fecha'] or date.today(), c['minutos'])):
        por_dia[str(cz['fecha'])].append(cz)

    NOMBRES = {1: 'Mañana', 2: 'Tarde', 3: 'Noche', 4: 'Extra'}
    for dia, czs in por_dia.items():
        total = len(czs)
        for i, cz in enumerate(czs, 1):
            if total == 1:
                cz['label_corte'] = 'Corte Único'
            else:
                sufijo = NOMBRES.get(i, f'#{i}')
                cz['label_corte'] = f'Corte {i} — {sufijo}'

    return dict(por_dia)


def alerta_politica(ticket, min_arts=8):
    n = ticket['num_arts']
    if n == 0:       return 'CRITICO'
    elif n <= 3:     return 'SOSPECHOSO'
    elif n < min_arts: return 'MODERADO'
    else:            return 'OK'


def total_descontado(ticket):
    return sum(d['monto'] for d in ticket['descs'])


def pcts_str(ticket):
    parts = []
    for d in ticket['descs']:
        if d.get('tipo') == 'MONTO':
            parts.append(f"${d['monto']:.2f} monto ({d['pct']:.0f}%)")
        else:
            parts.append(f"{d['pct']:.0f}%")
    return ', '.join(parts)


def arts_str(ticket):
    arts = ticket.get('articulos', [])
    if not arts:
        if ticket.get('es_pago_saldo'):
            ref = ticket.get('ref_original')
            if ref:
                return f"[Ver ticket {ref['fuente']} #{ref['folio']} del {ref['fecha']}]"
            m = re.search(r'SALDO PENDIENTE\s+(\d+)', ticket.get('bloque', ''))
            ref_num = m.group(1) if m else '?'
            return f"[Pago de saldo — buscar ref {ref_num} en Mostrador]"
        return "—"
    return " | ".join(f"{a['desc']} ${a['precio']:.2f}" for a in arts)


def ventas_por_departamento(todos_tickets, catalogo_desc, catalogo_code=None):
    """
    Calcula ventas totales por departamento desde tickets de CAJA
    (ventas directas + cobros de saldo pendiente), usando el catálogo
    para asociar cada artículo a su departamento.

    IMPORTANTE — qué se cuenta y qué no:
      ✅ CAJA directo         — ventas cobradas al momento en caja
      ✅ CAJA es_pago_saldo   — cobros de tickets de Mostrador (mercancía ya salió)
      ❌ MOSTRADOR1 / MOSTRADOR2 — tickets de pedido, no ventas completadas
      ❌ Cancelados           — no hubo venta
      ❌ total=0              — sin movimiento económico

    Nota: el total resultante se aproxima al Corte Z de CAJA.
    Las facturas a personas morales (SAN Admin) NO aparecen en .jrn;
    para incluirlas usa el archivo Venta_MMDDAAAA.txt.

    Devuelve:
        deptos        : dict {depto_num → total_vendido}
        sin_match     : total $ de artículos sin departamento
        n_arts        : total de líneas de artículo procesadas
        sin_match_list: list[(desc, total_$)] ordenada descendente
        por_terminal  : dict {fuente → total_vendido} — solo CAJA aquí
    """
    from catalogo import lookup_depto

    deptos       = {}
    sin_match    = 0.0
    n_arts       = 0
    sin_match_acc = {}
    por_terminal  = {}

    for t in todos_tickets:
        # Solo tickets de CAJA con movimiento real
        if t.get('es_cancelado'):
            continue
        if t['total'] <= 0:
            continue
        if t.get('fuente') in ('MOSTRADOR1', 'MOSTRADOR2'):
            continue    # pedidos de mostrador — no son ventas completadas

        fuente = t.get('fuente', '?')
        for art in t.get('articulos', []):
            n_arts += 1
            depto  = lookup_depto(art['desc'], catalogo_desc, catalogo_code)
            precio = art['precio']
            por_terminal[fuente] = por_terminal.get(fuente, 0.0) + precio
            if depto is not None:
                deptos[depto] = deptos.get(depto, 0.0) + precio
            else:
                sin_match += precio
                key = art['desc'].strip().upper()
                sin_match_acc[key] = sin_match_acc.get(key, 0.0) + precio

    sin_match_list = sorted(sin_match_acc.items(), key=lambda x: -x[1])
    return deptos, sin_match, n_arts, sin_match_list, por_terminal
