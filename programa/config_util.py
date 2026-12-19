# -*- coding: utf-8 -*-
"""
config_util.py - Cambia valores en config.py sin perder el resto del archivo.

Solo lo usan los asistentes (CONFIGURAR / CONFIGURAR_TELEGRAM), nunca el
actualizador. Antes de escribir guarda config.py.bak.
"""
import ast
import os
import shutil


def _ruta_por_defecto():
    return os.path.join(os.path.dirname(os.path.abspath(__file__)), 'config.py')


def leer_valores(ruta=None):
    """Devuelve {NOMBRE: valor} de las asignaciones simples con valor literal."""
    ruta = ruta or _ruta_por_defecto()
    with open(ruta, encoding='utf-8') as f:
        arbol = ast.parse(f.read())
    vals = {}
    for nodo in arbol.body:
        if isinstance(nodo, ast.Assign) and len(nodo.targets) == 1 \
                and isinstance(nodo.targets[0], ast.Name):
            try:
                vals[nodo.targets[0].id] = ast.literal_eval(nodo.value)
            except Exception:
                pass
    return vals


def fijar_valores(cambios, ruta=None, respaldo=True):
    """
    cambios: {NOMBRE: valor_python}.  Reemplaza la asignacion existente
    (aunque ocupe varias lineas) o la agrega al final.
    """
    ruta = ruta or _ruta_por_defecto()
    with open(ruta, encoding='utf-8') as f:
        texto = f.read()
    lineas = texto.splitlines(keepends=True)
    arbol = ast.parse(texto)

    # ubicacion (inicio, fin) 1-based de cada asignacion a reemplazar
    ubic = {}
    for nodo in arbol.body:
        if isinstance(nodo, ast.Assign) and len(nodo.targets) == 1 \
                and isinstance(nodo.targets[0], ast.Name) \
                and nodo.targets[0].id in cambios:
            ubic[nodo.targets[0].id] = (nodo.lineno, nodo.end_lineno)

    # reemplazar de abajo hacia arriba para no mover los numeros de linea
    for nombre, (ini, fin) in sorted(ubic.items(), key=lambda kv: -kv[1][0]):
        nueva = f'{nombre} = {_repr(cambios[nombre])}\n'
        lineas[ini - 1:fin] = [nueva]
    faltan = [n for n in cambios if n not in ubic]
    if faltan:
        if lineas and not lineas[-1].endswith('\n'):
            lineas[-1] += '\n'
        for n in faltan:
            lineas.append(f'{n} = {_repr(cambios[n])}\n')

    nuevo = ''.join(lineas)
    ast.parse(nuevo)          # si quedara mal, no se escribe
    if respaldo and os.path.isfile(ruta):
        shutil.copy2(ruta, ruta + '.bak')
    tmp = ruta + '.tmp'
    with open(tmp, 'w', encoding='utf-8') as f:
        f.write(nuevo)
    os.replace(tmp, ruta)


def _repr(valor):
    if isinstance(valor, list) and valor and all(isinstance(x, str) for x in valor):
        return '[' + ', '.join(repr(x) for x in valor) + ']'
    return repr(valor)
