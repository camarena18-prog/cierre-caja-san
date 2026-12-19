# -*- coding: utf-8 -*-
"""
actualizar.py - Actualiza el programa de Cierre de Caja desde GitHub.

  python actualizar.py              revisa y actualiza si hay version nueva
  python actualizar.py --revisar    solo dice si hay version nueva
  python actualizar.py --forzar     reinstala la version de GitHub aunque sea igual
  python actualizar.py --revertir   regresa a la version anterior (ultimo respaldo)

Reglas de seguridad:
  * Solo reemplaza los archivos que vienen en la carpeta programa/ del repositorio.
  * NUNCA toca config.py, python32.txt, la carpeta de cierres ni archivos .json.
  * Antes de reemplazar, compila todos los .py nuevos; si alguno falla, no instala nada.
  * Guarda respaldo de lo reemplazado en _respaldos/<version>/.
Solo usa la libreria estandar de Python.
"""
import io
import os
import shutil
import sys
import tempfile
import urllib.request
import zipfile
from datetime import datetime

AQUI = os.path.dirname(os.path.abspath(__file__))
ARCHIVO_VERSION = os.path.join(AQUI, 'VERSION')
CARPETA_RESPALDOS = os.path.join(AQUI, '_respaldos')

# Archivos que jamas se sobrescriben, aunque vinieran en el zip
PROTEGIDOS = {'config.py', 'python32.txt', 'version_anterior.txt'}
EXT_PROTEGIDAS = {'.json', '.pdf', '.bak'}

# Para pruebas se puede apuntar a otro servidor
BASE_RAW = os.environ.get('CIERRE_BASE_RAW', 'https://raw.githubusercontent.com')
BASE_ZIP = os.environ.get('CIERRE_BASE_ZIP', 'https://codeload.github.com')


def _repo():
    try:
        sys.path.insert(0, AQUI)
        import ajustes
        return ajustes.REPO_GITHUB, ajustes.RAMA_GITHUB
    except Exception:
        return 'camarena18-prog/cierre-caja-san', 'main'


def version_local():
    try:
        with open(ARCHIVO_VERSION, encoding='utf-8') as f:
            return f.read().strip() or '0.0.0'
    except OSError:
        return '0.0.0'


def _tupla(v):
    partes = []
    for p in str(v).strip().lstrip('vV').split('.'):
        num = ''.join(ch for ch in p if ch.isdigit())
        partes.append(int(num) if num else 0)
    while len(partes) < 3:
        partes.append(0)
    return tuple(partes)


def es_mas_nueva(remota, local):
    return _tupla(remota) > _tupla(local)


def _descargar(url, timeout=20):
    req = urllib.request.Request(url, headers={'User-Agent': 'CierreCaja-Actualizador'})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


def version_remota(timeout=8):
    repo, rama = _repo()
    url = f'{BASE_RAW}/{repo}/{rama}/VERSION'
    return _descargar(url, timeout).decode('utf-8').strip()


def hay_actualizacion(timeout=8):
    """Devuelve (hay, local, remota). Nunca lanza excepcion: si falla, hay=False."""
    local = version_local()
    try:
        remota = version_remota(timeout)
    except Exception:
        return False, local, ''
    return es_mas_nueva(remota, local), local, remota


def _extraer_programa(zip_bytes, destino):
    """Extrae la carpeta programa/ y el VERSION del zip de GitHub en destino.
    Devuelve la lista de nombres de archivo (relativos) extraidos."""
    nombres = []
    with zipfile.ZipFile(io.BytesIO(zip_bytes)) as z:
        for info in z.infolist():
            partes = info.filename.split('/')
            # GitHub: <repo>-<rama>/programa/archivo  o  <repo>-<rama>/VERSION
            if len(partes) < 2 or info.is_dir():
                continue
            if partes[1] == 'VERSION' and len(partes) == 2:
                rel = 'VERSION'
            elif partes[1] == 'programa' and len(partes) >= 3:
                rel = '/'.join(partes[2:])
            else:
                continue
            if not rel or '..' in rel.split('/') or rel.startswith('/'):
                continue
            base = os.path.basename(rel)
            if base in PROTEGIDOS or os.path.splitext(base)[1].lower() in EXT_PROTEGIDAS:
                continue
            ruta = os.path.join(destino, *rel.split('/'))
            os.makedirs(os.path.dirname(ruta), exist_ok=True)
            with z.open(info) as src, open(ruta, 'wb') as dst:
                shutil.copyfileobj(src, dst)
            nombres.append(rel)
    return nombres


def _compilar_todo(carpeta, nombres):
    errores = []
    for rel in nombres:
        if rel.endswith('.py'):
            ruta = os.path.join(carpeta, *rel.split('/'))
            try:
                with open(ruta, 'rb') as f:
                    compile(f.read(), ruta, 'exec')
            except SyntaxError as e:
                errores.append(f'{rel}: linea {e.lineno}: {e.msg}')
            except Exception as e:
                errores.append(f'{rel}: {e}')
    return errores


def aplicar(log=print, forzar=False, timeout=30):
    """Descarga e instala la version de GitHub. Devuelve (ok, mensaje)."""
    local = version_local()
    try:
        remota = version_remota(min(timeout, 10))
    except Exception as e:
        return False, f'No se pudo consultar GitHub: {e}'
    if not forzar and not es_mas_nueva(remota, local):
        return True, f'Ya tienes la version mas reciente ({local}).'

    repo, rama = _repo()
    url_zip = f'{BASE_ZIP}/{repo}/zip/refs/heads/{rama}'
    log(f'Descargando version {remota}...')
    try:
        datos = _descargar(url_zip, timeout)
    except Exception as e:
        return False, f'No se pudo descargar: {e}'

    tmp = tempfile.mkdtemp(prefix='cierre_upd_')
    try:
        try:
            nombres = _extraer_programa(datos, tmp)
        except zipfile.BadZipFile:
            return False, 'El archivo descargado no es un zip valido.'
        if 'CIERRE_CAJA.py' not in nombres:
            return False, 'La descarga no contiene CIERRE_CAJA.py; no se instalo nada.'
        errores = _compilar_todo(tmp, nombres)
        if errores:
            return False, 'La version nueva tiene errores; no se instalo nada:\n' + '\n'.join(errores[:5])

        # Respaldo de lo que se va a reemplazar
        sello = datetime.now().strftime('%Y%m%d_%H%M%S')
        resp = os.path.join(CARPETA_RESPALDOS, f'{local}_{sello}')
        os.makedirs(resp, exist_ok=True)
        for rel in nombres:
            actual = os.path.join(AQUI, *rel.split('/'))
            if os.path.isfile(actual):
                dst = os.path.join(resp, *rel.split('/'))
                os.makedirs(os.path.dirname(dst), exist_ok=True)
                shutil.copy2(actual, dst)
        with open(os.path.join(resp, 'LISTA.txt'), 'w', encoding='utf-8') as f:
            f.write('\n'.join(nombres))

        # Reemplazo (VERSION al final: si algo falla, se reintenta la proxima vez)
        for rel in sorted(nombres, key=lambda r: r == 'VERSION'):
            src = os.path.join(tmp, *rel.split('/'))
            dst = os.path.join(AQUI, *rel.split('/'))
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            tmp_dst = dst + '.nuevo'
            shutil.copy2(src, tmp_dst)
            os.replace(tmp_dst, dst)
        _limpiar_respaldos()
        return True, f'Actualizado de {local} a {remota}.'
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def _limpiar_respaldos(conservar=5):
    try:
        dirs = sorted(d for d in os.listdir(CARPETA_RESPALDOS)
                      if os.path.isdir(os.path.join(CARPETA_RESPALDOS, d)))
        for d in dirs[:-conservar]:
            shutil.rmtree(os.path.join(CARPETA_RESPALDOS, d), ignore_errors=True)
    except OSError:
        pass


def revertir(log=print):
    """Restaura los archivos del respaldo mas reciente."""
    try:
        dirs = sorted(d for d in os.listdir(CARPETA_RESPALDOS)
                      if os.path.isdir(os.path.join(CARPETA_RESPALDOS, d)))
    except OSError:
        dirs = []
    if not dirs:
        return False, 'No hay respaldos para revertir.'
    ult = os.path.join(CARPETA_RESPALDOS, dirs[-1])
    n = 0
    for raiz, _, archivos in os.walk(ult):
        for a in archivos:
            if a == 'LISTA.txt':
                continue
            src = os.path.join(raiz, a)
            rel = os.path.relpath(src, ult)
            if os.path.basename(rel) in PROTEGIDOS:
                continue
            dst = os.path.join(AQUI, rel)
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            shutil.copy2(src, dst)
            n += 1
    shutil.rmtree(ult, ignore_errors=True)
    return True, f'Se restauraron {n} archivos (version {version_local()}).'


def main(args):
    if '--revisar' in args:
        hay, local, remota = hay_actualizacion()
        if not remota:
            print(f'Version instalada: {local}. No se pudo consultar GitHub.')
        elif hay:
            print(f'Hay version nueva: {remota} (tienes {local}).')
        else:
            print(f'Tienes la version mas reciente ({local}).')
        return 0
    if '--revertir' in args:
        ok, msg = revertir()
    else:
        ok, msg = aplicar(forzar='--forzar' in args)
    print(('[OK] ' if ok else '[ERROR] ') + msg)
    return 0 if ok else 1


if __name__ == '__main__':
    codigo = main(sys.argv[1:])
    if sys.stdin and sys.stdin.isatty() and '--sin-pausa' not in sys.argv:
        input('\nPresiona Enter para cerrar...')
    sys.exit(codigo)
