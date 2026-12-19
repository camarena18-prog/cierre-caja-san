#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Envío de reporte por Telegram (gratuito)
Manda el resumen de texto Y el archivo Excel adjunto.
Configurar en config.py: TELEGRAM_TOKEN y TELEGRAM_CHAT_ID
"""
import urllib.request, urllib.parse, urllib.error, json


def _safe_print(*args, **kwargs):
    """Print que nunca falla aunque stdout esté cerrado (app sin consola)."""
    try:
        print(*args, **kwargs)
    except Exception:
        pass


def _api(token, metodo, params=None):
    url = f"https://api.telegram.org/bot{token}/{metodo}"
    if params:
        data = urllib.parse.urlencode(params).encode()
        req  = urllib.request.Request(url, data=data)
    else:
        req  = urllib.request.Request(url)
    try:
        with urllib.request.urlopen(req, timeout=15) as r:
            return json.loads(r.read().decode())
    except urllib.error.HTTPError as e:
        # Leer el cuerpo del error para obtener el mensaje real de Telegram
        try:
            resp_body = e.read()
            err_data  = json.loads(resp_body.decode())
            desc      = err_data.get('description', str(e))
        except Exception:
            desc = str(e)
        return {"ok": False, "description": desc, "_http_status": e.code}
    except urllib.error.URLError as e:
        return {"ok": False, "description": f"Sin conexión: {e.reason}"}
    except Exception as e:
        return {"ok": False, "description": f"Error inesperado: {e}"}


def _sugerir_solucion(desc):
    """Imprime una sugerencia específica según el mensaje de error de Telegram."""
    d = desc.lower()
    if 'chat not found' in d:
        _safe_print("   → El Chat ID no existe o el bot no puede escribirte.")
        _safe_print("   → SOLUCIÓN: Abre Telegram, busca tu bot y presiona INICIAR.")
        _safe_print("               Luego corre PROBAR_TELEGRAM.bat para confirmar.")
    elif 'bot was blocked' in d:
        _safe_print("   → El bot está bloqueado. Búscalo en Telegram y presiona Desbloquear.")
    elif 'unauthorized' in d or 'token' in d:
        _safe_print("   → El Token del bot es inválido.")
        _safe_print("   → SOLUCIÓN: Verifica TELEGRAM_TOKEN en config.py.")
        _safe_print("               El token tiene formato: 123456789:ABCdef...")
    elif 'chat_id' in d:
        _safe_print("   → El Chat ID tiene formato incorrecto.")
        _safe_print("   → SOLUCIÓN: El Chat ID debe ser un número (ej: 123456789).")
        _safe_print("               Usa @userinfobot en Telegram para obtenerlo.")
    elif 'parse' in d:
        _safe_print("   → Error de formato HTML en el mensaje.")
        _safe_print("   → SOLUCIÓN: El mensaje contiene caracteres especiales sin escapar (<, >, &).")


def enviar_mensaje(token, chat_id, texto):
    """Envía un mensaje de texto con formato HTML."""
    try:
        resp = _api(token, "sendMessage", {
            "chat_id": chat_id,
            "text": texto,
            "parse_mode": "HTML",
        })
        if resp.get("ok"):
            _safe_print("   ✅ Mensaje Telegram enviado.")
            return True
        else:
            desc = resp.get('description', '')
            _safe_print(f"   ⚠️  Error Telegram: {desc}")
            _sugerir_solucion(desc)
            return False
    except Exception as e:
        _safe_print(f"   ❌ Error enviando mensaje Telegram: {e}")
        return False


def enviar_archivo(token, chat_id, path_archivo, caption=""):
    """Envía un archivo (Excel, HTML) como adjunto."""
    import os
    if not os.path.exists(path_archivo):
        _safe_print(f"   ⚠️  Archivo no encontrado: {path_archivo}")
        return False

    url = f"https://api.telegram.org/bot{token}/sendDocument"
    nombre = os.path.basename(path_archivo)

    # Construir multipart/form-data manualmente (sin dependencias externas)
    boundary = "----MonitorDescuentosBoundary"
    with open(path_archivo, "rb") as f:
        contenido = f.read()

    cuerpo = (
        f"--{boundary}\r\n"
        f'Content-Disposition: form-data; name="chat_id"\r\n\r\n'
        f"{chat_id}\r\n"
        f"--{boundary}\r\n"
        f'Content-Disposition: form-data; name="caption"\r\n\r\n'
        f"{caption}\r\n"
        f"--{boundary}\r\n"
        f'Content-Disposition: form-data; name="document"; filename="{nombre}"\r\n'
        f"Content-Type: application/octet-stream\r\n\r\n"
    ).encode() + contenido + f"\r\n--{boundary}--\r\n".encode()

    req = urllib.request.Request(url, data=cuerpo)
    req.add_header("Content-Type", f"multipart/form-data; boundary={boundary}")
    req.add_header("Content-Length", str(len(cuerpo)))

    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            resp = json.loads(r.read().decode())
    except urllib.error.HTTPError as e:
        try:
            resp_body = e.read()
            err_data  = json.loads(resp_body.decode())
            desc      = err_data.get('description', str(e))
        except Exception:
            desc = str(e)
        resp = {"ok": False, "description": desc}
    except Exception as e:
        _safe_print(f"   ❌ Error enviando archivo Telegram: {e}")
        return False

    if resp.get("ok"):
        _safe_print(f"   ✅ Archivo Telegram enviado: {nombre}")
        return True
    else:
        desc = resp.get('description', '')
        _safe_print(f"   ⚠️  Error Telegram al enviar archivo: {desc}")
        _sugerir_solucion(desc)
        return False


def enviar_reporte(token, chat_id, mensaje, path_xlsx):
    """
    Envía mensaje de resumen + archivo Excel.
    chat_id puede ser un string (un destinatario) o una lista de strings
    (varios destinatarios). Todos reciben el mismo reporte.
    """
    if not token or not chat_id:
        _safe_print("   ⚠️  Telegram no configurado (falta TELEGRAM_TOKEN o TELEGRAM_CHAT_ID en config.py)")
        return

    # Normalizar: siempre trabajar con lista
    destinatarios = chat_id if isinstance(chat_id, list) else [chat_id]
    # Quitar vacíos
    destinatarios = [str(d).strip() for d in destinatarios if str(d).strip()]

    if not destinatarios:
        _safe_print("   ⚠️  TELEGRAM_CHAT_ID está vacío.")
        return

    resultados = []
    for dest in destinatarios:
        try:
            _safe_print(f"   → Enviando a chat {dest}...")
        except Exception:
            pass
        ok_msg  = enviar_mensaje(token, dest, mensaje)
        ok_xlsx = enviar_archivo(token, dest, path_xlsx,
                                 caption="Reporte completo 📊")
        resultados.append(ok_msg and ok_xlsx)

    return all(resultados)


def construir_mensaje(desc, todos, cortes_z, periodo_label, min_arts, nombre_negocio):
    """Texto HTML para el mensaje de Telegram."""
    from lector_jrn import (alerta_politica, total_descontado, pcts_str, arts_str,
                             calcular_ventas, tickets_cancelados, tickets_no_venta,
                             agrupar_cortes_z_por_dia)
    from collections import defaultdict

    # Ventas desde tickets (para tipo de pago)
    ventas = calcular_ventas(todos)
    vt = ventas['total']
    co = ventas['cobros_saldo']   # cobros de cartera (colectas de ventas de MOSTRADOR)

    # Gran total real = todo el dinero que entró (ventas directas + cobros de cartera)
    gran_ef   = vt['efectivo_neto'] + co['efectivo_neto']
    gran_tdc  = vt['tarjeta']       + co['tarjeta']
    gran_tra  = vt['transferencia'] + co['transferencia']
    gran_total = gran_ef + gran_tdc + gran_tra

    # Cancelaciones / no-ventas
    cancelados    = tickets_cancelados(todos)
    no_ventas_lst = tickets_no_venta(todos)

    # Descuentos
    criticos    = [t for t in desc if alerta_politica(t, min_arts) == 'CRITICO']
    sospechosos = [t for t in desc if alerta_politica(t, min_arts) == 'SOSPECHOSO']
    moderados   = [t for t in desc if alerta_politica(t, min_arts) == 'MODERADO']
    total_d     = sum(total_descontado(t) for t in desc)

    lineas = [
        f"<b>📊 {nombre_negocio}</b>",
        f"📅 {periodo_label}",
        "",
        "━━━━━ 💰 VENTAS ━━━━━",
    ]

    # Cortes Z: referencia de ventas directas en caja física
    if cortes_z:
        por_dia_z = agrupar_cortes_z_por_dia(cortes_z)
        for dia, czs in sorted(por_dia_z.items()):
            lineas.append(f"📅 <b>{dia}</b>")
            for cz in czs:
                hora_s = cz['hora'][:5] if cz['hora'] else ''
                lineas.append(f"  {cz['label_corte']} {hora_s}: <b>${cz['total_venta']:,.2f}</b>")
        total_z = sum(cz['total_venta'] for cz in cortes_z)
        lineas.append(f"  Cortes Z (caja directa): ${total_z:,.2f}")

    # Total real del día (ventas directas + cobros de cartera de MOSTRADOR)
    lineas += [
        f"💵 <b>TOTAL DEL DÍA: ${gran_total:,.2f}</b>",
        f"  Efectivo neto:  ${gran_ef:,.2f}",
        f"  Tarjeta:        ${gran_tdc:,.2f}",
        f"  Transferencia:  ${gran_tra:,.2f}",
    ]
    if co['tickets']:
        co_total = co['efectivo_neto'] + co['tarjeta'] + co['transferencia']
        lineas.append(f"  ↳ Cobros cartera ({co['tickets']} tickets): ${co_total:,.2f}")

    if cancelados:
        monto_cancel = sum(t['total'] for t in cancelados)
        lineas.append(f"\n❌ Cancelaciones: <b>{len(cancelados)}</b> (${monto_cancel:,.2f})")

    if no_ventas_lst:
        lineas.append(f"🚫 No-ventas: <b>{len(no_ventas_lst)}</b>")

    lineas += [
        "",
        "━━━━━ 🏷️ DESCUENTOS ━━━━━",
        f"💳 Con descuento: <b>{len(desc)}</b>",
        f"💰 Total descontado: <b>${total_d:,.2f}</b>",
        "",
    ]

    if not desc:
        lineas.append("✅ Sin descuentos registrados.")
    else:
        if criticos:
            lineas.append(f"🔴 <b>CRÍTICOS (0 arts): {len(criticos)}</b>")
        if sospechosos:
            lineas.append(f"🚨 Sospechosos (1-3 arts): {len(sospechosos)}")
        if moderados:
            lineas.append(f"⚠️ Moderados (4-7 arts): {len(moderados)}")

        # Por empleada
        lineas.append("")
        lineas.append("<b>👥 Por empleada:</b>")
        by_emp = defaultdict(list)
        for t in desc:
            by_emp[t['vendedor'].upper()].append(t)
        for emp in sorted(by_emp.keys()):
            tks = by_emp[emp]
            irr = sum(1 for t in tks if alerta_politica(t, min_arts) in ('CRITICO','SOSPECHOSO'))
            tot = sum(total_descontado(t) for t in tks)
            flag = " ⚠️" if irr else ""
            lineas.append(f"  {emp.title()}: {len(tks)} desc  ${tot:,.2f}{flag}")

        # Detalle irregulares
        irregulares = criticos + sospechosos
        if irregulares:
            lineas.append("")
            lineas.append("<b>🔍 Irregulares (primeros 4):</b>")
            for t in irregulares[:4]:
                arts = arts_str(t)
                arts_c = arts[:55] + "…" if len(arts) > 55 else arts
                lineas.append(
                    f"  Folio <code>{t['folio']}</code> {t['fuente']} "
                    f"{t['hora'][:5] if t['hora'] else ''}  {t['vendedor'].title()}\n"
                    f"  └ {pcts_str(t)} — {arts_c}"
                )
            if len(irregulares) > 4:
                lineas.append(f"  …y {len(irregulares)-4} más en el Excel adjunto.")

    return "\n".join(lineas)
