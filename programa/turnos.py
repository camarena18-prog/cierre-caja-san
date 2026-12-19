# -*- coding: utf-8 -*-
"""
turnos.py - Decide que turno corresponde al cierre segun los cortes Z del dia.

Funcion pura (sin ventanas) para poder probarla.
"""

NOMBRES = {'manana': 'MAÑANA', 'manana2': 'MAÑANA 2',
           'tarde': 'TARDE', 'unico': 'ÚNICO'}


def _min(hhmm):
    try:
        h, m = str(hhmm).split(':')[:2]
        return int(h) * 60 + int(m)
    except Exception:
        return None


def turno_inicial(hora_actual_min, modo='dos', limite_min=15 * 60):
    """Turno que se preselecciona al abrir, antes de leer el JRN."""
    if modo == 'unico':
        return 'unico'
    return 'tarde' if hora_actual_min >= limite_min else 'manana'


def detectar_turno(horas_cortes, existentes, modo='dos', limite_min=15 * 60):
    """
    horas_cortes : lista de horas 'HH:MM[:SS]' de los cortes Z de hoy, en orden.
    existentes   : conjunto de turnos que ya tienen JSON guardado hoy
                   ({'manana', 'manana2', 'tarde', 'unico'}).
    modo         : 'dos' (Viva) o 'unico' (normalmente un corte al dia).
    limite_min   : minutos; un corte antes de esta hora es de la manana.

    Devuelve (turno | None, aviso | None).  turno None = no cambiar.
    """
    n = len(horas_cortes)
    if n == 0:
        return None, None

    hora1 = _min(horas_cortes[0])

    def _por_hora():
        if hora1 is None:
            return 'manana'
        return 'manana' if hora1 < limite_min else 'tarde'

    if n == 1:
        if modo == 'unico':
            if 'unico' in existentes:
                return None, ('⚠ El cierre ÚNICO de hoy ya está guardado. '
                              'No es necesario hacer otro cierre.')
            if 'manana' in existentes:
                # Ya se cerro una "manana" a proposito: falta la tarde
                return 'tarde', None
            return 'unico', None
        # modo 'dos' con un solo corte: antes de la hora límite = MAÑANA;
        # después = el único corte del día (domingo / festivo) -> ÚNICO
        if _por_hora() == 'manana':
            return 'manana', None
        return ('tarde' if 'manana' in existentes else 'unico'), None

    if n >= 3:
        man, man2, tar = ('manana' in existentes, 'manana2' in existentes,
                          'tarde' in existentes)
        if man and man2 and tar:
            return None, ('⚠ Los 3 cierres del día ya están guardados '
                          '(MAÑANA, MAÑANA 2, TARDE). No es necesario hacer otro cierre.')
        if man and man2:
            return 'tarde', None
        if man:
            return 'manana2', None
        return 'manana', None

    # n == 2
    man, tar = 'manana' in existentes, 'tarde' in existentes
    if man and tar:
        return None, ('⚠ Los 2 cierres del día ya están guardados '
                      '(MAÑANA y TARDE). No es necesario hacer otro cierre.')
    if man:
        return 'tarde', None
    if 'unico' in existentes:
        # Se cerro como ÚNICO y despues hubo un segundo corte Z
        if tar:
            return None, ('⚠ Ya están guardados el cierre ÚNICO y el de TARDE de hoy.')
        return 'tarde', ('ℹ Hoy ya hay un cierre ÚNICO y hubo un segundo corte Z: '
                         'este cierre es TARDE y solo incluye las facturas PM '
                         'que no entraron en el cierre ÚNICO.')
    return _por_hora(), None


def pm_tarde_solo_despues_del_primer_corte(existentes):
    """True cuando la TARDE debe llevar solo las PM que no se reportaron en el
    cierre ÚNICO de ese mismo día."""
    return 'unico' in existentes and 'manana' not in existentes
