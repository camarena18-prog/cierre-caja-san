# -*- coding: utf-8 -*-
"""
configurar.py - Crea o edita el config.py del negocio con preguntas sencillas.

Uso: CONFIGURAR.bat  (el instalador lo abre solo la primera vez)
Si config.py ya existe, propone los valores actuales (Enter = dejar igual).
"""
import glob
import os
import shutil
import subprocess
import sys

AQUI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, AQUI)
import config_util  # noqa: E402

RUTA_CONFIG = os.path.join(AQUI, 'config.py')
RUTA_PLANTILLA = os.path.join(AQUI, 'config_ejemplo.py')

CARPETAS_SAN = [
    r'C:\Program Files (x86)\Pain\San',
    r'C:\Program Files\Pain\San',
    r'C:\Pain\San',
    r'D:\Pain\San',
]

if sys.platform == 'win32':
    try:
        sys.stdout.reconfigure(encoding='utf-8', errors='replace')
    except Exception:
        pass


def preguntar(texto, defecto=''):
    sufijo = f' [{defecto}]' if defecto not in ('', None) else ''
    try:
        r = input(f'{texto}{sufijo}: ').strip()
    except EOFError:
        r = ''
    return r if r else (str(defecto) if defecto is not None else '')


def si(texto, defecto=True):
    r = preguntar(f'{texto} ({"S/n" if defecto else "s/N"})', '').lower()
    return defecto if not r else r.startswith('s')


def elegir(texto, opciones, defecto=1):
    for i, op in enumerate(opciones, 1):
        print(f'   {i}) {op}')
    while True:
        r = preguntar(texto, defecto)
        if r.isdigit() and 1 <= int(r) <= len(opciones):
            return int(r) - 1
        print('   Escribe el número de la opción.')


def hora_valida(txt):
    try:
        h, m = txt.split(':')
        return 0 <= int(h) < 24 and 0 <= int(m) < 60 and len(m) == 2
    except Exception:
        return False


def buscar_carpeta_jrn():
    """Devuelve (carpeta, patron) donde hay archivos j0101*.jrn, o ('', '')."""
    for base in CARPETAS_SAN:
        for carpeta in (base, os.path.join(base, 'Journal')):
            if glob.glob(os.path.join(carpeta, 'j01*.jrn')):
                return carpeta
    return ''


def terminales_en(carpeta):
    """Terminales detectadas (j<tienda><pos>) con su cantidad de archivos."""
    cuenta = {}
    for f in glob.glob(os.path.join(carpeta, 'j*.jrn')):
        b = os.path.basename(f)
        if len(b) >= 5:
            cuenta[b[:5]] = cuenta.get(b[:5], 0) + 1
    return sorted(cuenta.items())


def impresoras_windows():
    if sys.platform != 'win32':
        return []
    try:
        r = subprocess.run(['powershell', '-NoProfile', '-Command',
                            'Get-Printer | Select-Object -ExpandProperty Name'],
                           capture_output=True, text=True, timeout=20)
        return [l.strip() for l in r.stdout.splitlines() if l.strip()]
    except Exception:
        return []


def asistente():
    nuevo = not os.path.isfile(RUTA_CONFIG)
    if nuevo:
        shutil.copy2(RUTA_PLANTILLA, RUTA_CONFIG)
    v = config_util.leer_valores(RUTA_CONFIG)
    c = {}

    print('=' * 62)
    print('  CONFIGURACIÓN DEL NEGOCIO — CIERRE DE CAJA')
    print('=' * 62)
    print('Enter = dejar el valor entre corchetes.\n')

    # 1. Negocio
    nombre = preguntar('Nombre del negocio (como saldrá en el PDF)',
                       '' if v.get('NOMBRE_NEGOCIO') == 'Mi Negocio' else v.get('NOMBRE_NEGOCIO', ''))
    while not nombre:
        nombre = preguntar('Nombre del negocio (obligatorio)')
    c['NOMBRE_NEGOCIO'] = nombre
    corto_def = v.get('NOMBRE_CORTO', '')
    if not corto_def or corto_def == 'MI NEGOCIO':
        corto_def = nombre.split(',')[0].strip().upper()[:20]
    c['NOMBRE_CORTO'] = preguntar('Nombre corto (acceso directo, ticket)', corto_def).upper()

    # 2. Cortes Z
    print('\n¿Cuántos cortes Z hacen normalmente al día?')
    modo_def = 1 if v.get('MODO_CORTES', 'unico') == 'unico' else 2
    i = elegir('Opción', ['Uno (cierre único; si un día hay dos, se usa MAÑANA y TARDE)',
                          'Dos (turno mañana y turno tarde)'], modo_def)
    c['MODO_CORTES'] = 'unico' if i == 0 else 'dos'
    hl = preguntar('Un corte Z antes de qué hora es del turno MAÑANA (HH:MM)',
                   v.get('HORA_LIMITE_MANANA', '15:00'))
    while not hora_valida(hl):
        hl = preguntar('Hora no válida. Escribe HH:MM, ej. 15:00', '15:00')
    c['HORA_LIMITE_MANANA'] = hl

    # 3. Fondo
    while True:
        f = preguntar('Fondo fijo de caja al abrir ($)', v.get('FONDO_INICIAL', 2000.0))
        try:
            c['FONDO_INICIAL'] = float(f.replace('$', '').replace(',', ''))
            break
        except ValueError:
            print('   Escribe solo el número, ej. 2000')

    # 4. Carpeta de SAN
    rutas = dict(v.get('RUTAS', {}))
    caja_actual = rutas.get('CAJA', '')
    detectada = buscar_carpeta_jrn()
    defecto = caja_actual if caja_actual and os.path.isdir(caja_actual) else (detectada or caja_actual)
    print('\nCarpeta de Japain SAN donde están los archivos .jrn de la CAJA.')
    if detectada:
        print(f'   Encontrada: {detectada}')
    while True:
        caja = preguntar('Carpeta', defecto or r'C:\Program Files (x86)\Pain\San')
        if os.path.isdir(caja) or sys.platform != 'win32':
            break
        if si(f'   La carpeta "{caja}" no existe en esta PC. ¿Usarla de todos modos?', False):
            break
    rutas['CAJA'] = caja
    c['RUTAS'] = rutas
    term = terminales_en(caja) if os.path.isdir(caja) else []
    patrones = dict(v.get('PATRONES_JRN', {'CAJA': 'j0101*.jrn'}))
    if term:
        print('   Terminales encontradas: ' + ', '.join(f'{t} ({n} días)' for t, n in term))
        if len(term) > 1 or term[0][0] != 'j0101':
            t_def = patrones.get('CAJA', 'j0101*.jrn')[:5]
            t = preguntar('   ¿Cuál es la CAJA donde se hace el corte Z?', t_def)
            patrones['CAJA'] = t[:5] + '*.jrn'
    c['PATRONES_JRN'] = patrones

    # 5. Carpeta de cierres
    c['RUTA_CIERRES'] = preguntar('\nCarpeta donde se guardan los PDF de cierre',
                                  v.get('RUTA_CIERRES', r'C:\CierreCaja_Datos\Cierres'))

    # 6. Impresora de tickets
    imps = impresoras_windows()
    actual = v.get('NOMBRE_IMPRESORA_TICKETS', '')
    print('\nImpresora de tickets (la misma donde imprime SAN):')
    if imps:
        opciones = imps + ['(ninguna / escribir a mano)']
        d = imps.index(actual) + 1 if actual in imps else 1
        i = elegir('Número', opciones, d)
        c['NOMBRE_IMPRESORA_TICKETS'] = imps[i] if i < len(imps) else \
            preguntar('Nombre exacto de la impresora', actual)
    else:
        c['NOMBRE_IMPRESORA_TICKETS'] = preguntar('Nombre exacto de la impresora', actual)

    # 7. Banco
    c['BANCO_CUENTA_DEPOSITO'] = preguntar('Banco y cuenta para depósitos (sale en el ticket)',
                                           v.get('BANCO_CUENTA_DEPOSITO', ''))

    # 8. Contadores
    imp_cont = list(v.get('IMPRESORAS_CONTADOR', []))
    if 'IMPRESORAS_CONTADOR' not in v and not nuevo:
        # config.py viejo (Viva): las impresoras vienen de los valores heredados
        try:
            import ajustes
            imp_cont = [dict(x) for x in ajustes.IMPRESORAS_CONTADOR]
        except Exception:
            pass
    if imp_cont:
        print(f'\nHay {len(imp_cont)} copiadora(s) con contador:')
        for x in imp_cont:
            print(f"   - {x.get('nombre', '?')}  ({x.get('ip') or 'sin IP'})")
        op = elegir('¿Qué hacer?', ['Dejarlas así',
                                    'Cambiar la IP de alguna (conserva su historial)',
                                    'Darlas de alta otra vez'], 1)
        if op == 1:
            import ipaddress
            i = elegir('¿Cuál?', [f"{x.get('nombre', '?')} ({x.get('ip') or 'sin IP'})"
                                  for x in imp_cont], 1)
            while True:
                ip = preguntar('   IP nueva', imp_cont[i].get('ip', ''))
                try:
                    ipaddress.IPv4Address(ip)
                    break
                except ValueError:
                    print('   IP no válida, ej. 192.168.1.120')
            imp_cont[i] = dict(imp_cont[i], ip=ip)
        elif op == 2:
            imp_cont = []
    if not imp_cont and si('\n¿Llevar el contador de alguna copiadora/impresora de red?', False):
        n = 1
        while True:
            nom = preguntar(f'   Nombre de la copiadora {n} (ej. Kyocera TASKalfa)')
            if not nom:
                break
            ip = preguntar('   IP de la copiadora (ej. 192.168.1.245)')
            imp_cont.append({'campo': f'imp{n}_fin', 'hist': f'imp{n}', 'nombre': nom,
                             'corto': nom.split()[0], 'ip': ip,
                             'control_copias': n == 1})
            n += 1
            if n > 4 or not si('   ¿Agregar otra?', False):
                break
    c['IMPRESORAS_CONTADOR'] = imp_cont

    # 9. Correo
    if si('\n¿Mandar también el PDF por correo?', bool(v.get('EMAIL_REMITENTE'))):
        c['EMAIL_REMITENTE'] = preguntar('   Correo que envía', v.get('EMAIL_REMITENTE', ''))
        import getpass
        pw = ''
        try:
            pw = getpass.getpass('   Contraseña de aplicación (no se ve al escribir; Enter = dejar igual): ')
        except Exception:
            pass
        c['EMAIL_PASSWORD'] = pw.strip() or v.get('EMAIL_PASSWORD', '')
        c['EMAIL_DESTINO'] = preguntar('   Correo que recibe', v.get('EMAIL_DESTINO', ''))
        host_def = v.get('EMAIL_SMTP_HOST', '')
        if not host_def:
            dom = c['EMAIL_REMITENTE'].split('@')[-1].lower()
            host_def = 'smtp-mail.outlook.com' if dom in ('hotmail.com', 'outlook.com', 'live.com') \
                else 'smtp.gmail.com'
        c['EMAIL_SMTP_HOST'] = preguntar('   Servidor SMTP', host_def)
    else:
        c['EMAIL_REMITENTE'] = ''

    config_util.fijar_valores(c, RUTA_CONFIG, respaldo=not nuevo)
    os.makedirs(c['RUTA_CIERRES'], exist_ok=True) if sys.platform == 'win32' else None
    print('\n✅ config.py guardado.')

    # 10. Telegram
    if si('\n¿Configurar ahora los avisos por Telegram?'):
        import asistente_telegram
        asistente_telegram.asistente(RUTA_CONFIG)
    else:
        print('   Puedes hacerlo después con CONFIGURAR_TELEGRAM.bat')
    return True


if __name__ == '__main__':
    try:
        asistente()
    except KeyboardInterrupt:
        print('\nCancelado.')
    if sys.stdin and sys.stdin.isatty():
        input('\nPresiona Enter para cerrar...')
