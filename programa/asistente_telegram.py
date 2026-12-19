# -*- coding: utf-8 -*-
"""
asistente_telegram.py - Configura los avisos de Telegram paso a paso.

1. El dueno crea un bot con @BotFather y pega aqui el token.
2. Cada persona que debe recibir los cierres abre el bot y le manda un mensaje.
3. El programa detecta solo su chat_id, le manda un mensaje de prueba y lo
   guarda en config.py (con respaldo config.py.bak).

Telegram no permite mandar mensajes a un numero de telefono: la persona tiene
que escribirle primero al bot. Por eso se pide ese mensaje.

Uso: CONFIGURAR_TELEGRAM.bat   (o: python asistente_telegram.py)
"""
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

AQUI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, AQUI)

API = os.environ.get('CIERRE_TELEGRAM_API', 'https://api.telegram.org')
ESPERA_MAX = int(os.environ.get('CIERRE_TELEGRAM_ESPERA', '180'))   # segundos

if sys.platform == 'win32':
    try:
        sys.stdout.reconfigure(encoding='utf-8', errors='replace')
    except Exception:
        pass


# ── API de Telegram ───────────────────────────────────────────────────────────

def llamar(token, metodo, espera_http=15, **params):
    url = f'{API}/bot{token}/{metodo}'
    data = urllib.parse.urlencode(params).encode() if params else None
    try:
        with urllib.request.urlopen(urllib.request.Request(url, data=data),
                                    timeout=espera_http) as r:
            return json.loads(r.read().decode())
    except urllib.error.HTTPError as e:
        try:
            return json.loads(e.read().decode())
        except Exception:
            return {'ok': False, 'error_code': e.code, 'description': str(e)}
    except Exception as e:
        return {'ok': False, 'description': f'Sin conexion: {e}'}


def token_con_formato_valido(token):
    return bool(re.fullmatch(r'\d{5,15}:[A-Za-z0-9_-]{30,50}', token or ''))


def validar_token(token):
    """Devuelve (ok, nombre_usuario_del_bot | mensaje_error)."""
    if not token_con_formato_valido(token):
        return False, ('El token no tiene el formato correcto. Debe verse asi: '
                       '123456789:AAH... (lo da @BotFather).')
    r = llamar(token, 'getMe')
    if r.get('ok'):
        return True, r['result'].get('username', '')
    if r.get('error_code') == 401:
        return False, 'Telegram rechazo el token (no existe o fue revocado).'
    return False, r.get('description', 'Error desconocido')


def _actualizaciones(token, offset=None, timeout=0):
    params = {'timeout': timeout, 'allowed_updates': json.dumps(['message', 'my_chat_member'])}
    if offset is not None:
        params['offset'] = offset
    r = llamar(token, 'getUpdates', espera_http=timeout + 10, **params)
    if not r.get('ok') and r.get('error_code') == 409:
        # El bot tiene webhook: se quita para poder leer mensajes
        llamar(token, 'deleteWebhook')
        r = llamar(token, 'getUpdates', espera_http=timeout + 10, **params)
    return r


def _chat_de(update):
    for clave in ('message', 'edited_message', 'my_chat_member', 'channel_post'):
        if clave in update and 'chat' in update[clave]:
            return update[clave]['chat']
    return None


def nombre_chat(chat):
    if chat.get('type') in ('group', 'supergroup', 'channel'):
        return f"Grupo «{chat.get('title', '')}»"
    nom = ' '.join(x for x in (chat.get('first_name'), chat.get('last_name')) if x)
    if chat.get('username'):
        nom += f" (@{chat['username']})"
    return nom or str(chat.get('id'))


def ultimo_offset(token):
    """offset para ignorar mensajes viejos que el bot ya tenia."""
    r = _actualizaciones(token)
    ids = [u['update_id'] for u in r.get('result', [])] if r.get('ok') else []
    return (max(ids) + 1) if ids else None


def esperar_chats(token, offset, espera_max=ESPERA_MAX, ya=(), avisar=print):
    """Espera mensajes nuevos al bot. Devuelve (lista_de_chats, nuevo_offset)."""
    encontrados = {}
    limite = time.time() + espera_max
    while time.time() < limite and not encontrados:
        r = _actualizaciones(token, offset, timeout=min(20, max(1, int(limite - time.time()))))
        if not r.get('ok'):
            avisar('   ⚠ ' + r.get('description', 'Error leyendo mensajes'))
            time.sleep(3)
            continue
        for u in r.get('result', []):
            offset = u['update_id'] + 1
            chat = _chat_de(u)
            if chat and str(chat.get('id')) not in ya:
                encontrados[str(chat['id'])] = chat
    return list(encontrados.values()), offset


def mandar_prueba(token, chat_id, negocio):
    texto = (f'✅ Prueba de avisos de Cierre de Caja\n'
             f'Negocio: {negocio}\n'
             f'Este chat recibirá el resumen y el PDF de cada cierre.')
    r = llamar(token, 'sendMessage', chat_id=chat_id, text=texto)
    return bool(r.get('ok')), r.get('description', '')


# ── Asistente en consola ─────────────────────────────────────────────────────

def _preguntar(texto, defecto=''):
    try:
        resp = input(texto).strip()
    except EOFError:
        resp = ''
    return resp or defecto


def _si(texto, defecto=True):
    op = '[S/n]' if defecto else '[s/N]'
    r = _preguntar(f'{texto} {op}: ').lower()
    if not r:
        return defecto
    return r.startswith('s')


def asistente(ruta_config=None, guardar=True):
    import config_util
    ruta_config = ruta_config or os.path.join(AQUI, 'config.py')
    vals = config_util.leer_valores(ruta_config) if os.path.isfile(ruta_config) else {}
    negocio = vals.get('NOMBRE_NEGOCIO', 'mi negocio')

    print('=' * 60)
    print('  CONFIGURAR AVISOS DE TELEGRAM')
    print('=' * 60)
    print('\nPaso 1. En Telegram busca @BotFather, mándale /newbot y sigue')
    print('        los pasos. Al final te da un TOKEN (ej. 123456789:AAH...).')
    print('        (Para pegar en esta ventana: clic derecho.)\n')

    token_actual = vals.get('TELEGRAM_TOKEN', '') or ''
    bot = ''
    while True:
        if token_actual:
            ok, info = validar_token(token_actual)
            if ok:
                t = _preguntar(f'Ya hay un bot configurado (@{info}). '
                               'Enter para usarlo, o pega un token nuevo: ')
                token = t or token_actual
            else:
                token = _preguntar('Pega el token del bot: ')
        else:
            token = _preguntar('Pega el token del bot: ')
        token = token.strip().strip('"').strip("'")
        if not token:
            print('   Cancelado: no se cambió nada.')
            return False
        ok, info = validar_token(token)
        if ok:
            bot = info
            print(f'   ✅ Bot válido: @{bot}')
            break
        print(f'   ❌ {info}\n')
        token_actual = ''

    destinatarios = []
    actuales = vals.get('TELEGRAM_CHAT_ID', [])
    if isinstance(actuales, (str, int)):
        actuales = [str(actuales)] if str(actuales).strip() else []
    actuales = [str(x) for x in actuales if str(x).strip()]
    if actuales and token == token_actual:
        if _si(f'\nYa hay {len(actuales)} destinatario(s) guardado(s). ¿Conservarlos?'):
            destinatarios = list(actuales)

    offset = ultimo_offset(token)
    while True:
        print(f'\nPaso 2. Desde el celular de quien recibirá los cierres, abre:')
        print(f'        https://t.me/{bot}')
        print('        presiona INICIAR (o Start) y mándale cualquier mensaje, ej. "hola".')
        print(f'        Esperando el mensaje (hasta {max(1, round(ESPERA_MAX / 60))} min)...')
        chats, offset = esperar_chats(token, offset, ya=set(destinatarios))
        if not chats:
            print('   ⚠ No llegó ningún mensaje nuevo.')
            if _si('   ¿Esperar otra vez?'):
                continue
            break
        for chat in chats:
            cid = str(chat['id'])
            if _si(f'   Llegó mensaje de: {nombre_chat(chat)}  (id {cid}). ¿Agregarlo?'):
                ok, err = mandar_prueba(token, cid, negocio)
                if ok:
                    print('   ✅ Mensaje de prueba enviado. Revisa ese Telegram.')
                    destinatarios.append(cid)
                else:
                    print(f'   ❌ No se pudo enviar la prueba: {err}')
        if not _si('\n¿Agregar otra persona (por ejemplo, la encargada)?', defecto=False):
            break

    if not destinatarios:
        print('\nNo hay destinatarios: no se cambió config.py.')
        return False

    if guardar:
        valor = destinatarios if len(destinatarios) > 1 else destinatarios[0]
        config_util.fijar_valores({'TELEGRAM_TOKEN': token, 'TELEGRAM_CHAT_ID': valor},
                                  ruta_config)
        print(f'\n✅ Guardado en config.py: bot @{bot}, {len(destinatarios)} destinatario(s).')
        print('   (Respaldo del archivo anterior: config.py.bak)')
    return True


if __name__ == '__main__':
    try:
        asistente()
    except KeyboardInterrupt:
        print('\nCancelado.')
    if sys.stdin and sys.stdin.isatty():
        input('\nPresiona Enter para cerrar...')
