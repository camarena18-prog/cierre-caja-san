#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
enviar_correo.py
Envía el reporte de cierre por correo electrónico (SMTP).

Compatible con Gmail, Outlook, Hotmail y Proton Mail.

Para Gmail: usar "Contraseña de aplicación" (no la contraseña normal):
  Cuenta Google > Seguridad > Verificación en 2 pasos > Contraseñas de apps

Para Outlook/Hotmail:
  EMAIL_SMTP_HOST = "smtp-mail.outlook.com"
  EMAIL_SMTP_PORT = 587

Para Proton Mail Bridge:
  EMAIL_SMTP_HOST = "127.0.0.1"
  EMAIL_SMTP_PORT = 1025
"""
from __future__ import annotations
import smtplib
import ssl
import os
from email.mime.multipart import MIMEMultipart
from email.mime.base import MIMEBase
from email.mime.text import MIMEText
from email import encoders


def enviar_cierre(
    remitente:  str,
    password:   str,
    destinatario: str,
    asunto:     str,
    cuerpo:     str,
    smtp_host:  str = 'smtp.gmail.com',
    smtp_port:  int = 587,
    adjunto:    str = '',       # ruta al PDF
) -> tuple[bool, str]:
    """
    Envía el correo de cierre con el PDF adjunto.
    Retorna (True, '') si ok, o (False, mensaje_de_error).
    """
    if not remitente or not password or not destinatario:
        return False, (
            "Faltan datos en config.py:\n"
            "  EMAIL_REMITENTE, EMAIL_PASSWORD o EMAIL_DESTINO están vacíos.\n"
            "Consulta las instrucciones dentro de config.py."
        )

    try:
        msg = MIMEMultipart()
        msg['From']    = remitente
        msg['To']      = destinatario
        msg['Subject'] = asunto

        msg.attach(MIMEText(cuerpo, 'plain', 'utf-8'))

        # Adjuntar PDF si existe
        if adjunto and os.path.isfile(adjunto):
            with open(adjunto, 'rb') as fh:
                parte = MIMEBase('application', 'pdf')
                parte.set_payload(fh.read())
            encoders.encode_base64(parte)
            nombre_arch = os.path.basename(adjunto)
            parte.add_header(
                'Content-Disposition',
                f'attachment; filename="{nombre_arch}"'
            )
            msg.attach(parte)

        ctx = ssl.create_default_context()
        with smtplib.SMTP(smtp_host, smtp_port, timeout=20) as srv:
            srv.ehlo()
            srv.starttls(context=ctx)
            srv.ehlo()
            srv.login(remitente, password)
            srv.sendmail(remitente, destinatario, msg.as_string())

        return True, ''

    except smtplib.SMTPAuthenticationError:
        return False, (
            "Error de autenticación.\n"
            "• Gmail: usa una 'Contraseña de aplicación' (16 caracteres)\n"
            "  no tu contraseña normal.\n"
            "• Outlook: habilita SMTP en Configuración > Correo."
        )
    except smtplib.SMTPException as e:
        return False, f"Error SMTP: {e}"
    except OSError as e:
        return False, f"Error de red: {e}"
    except Exception as e:
        return False, f"Error inesperado: {e}"


def construir_asunto(fecha_str: str, turno: str, negocio: str) -> str:
    return f"[{negocio}] Cierre de caja {turno} — {fecha_str}"


def construir_cuerpo(datos_turno: dict, negocio: str) -> str:
    """Texto del correo a partir del dict del turno guardado."""
    empleada   = datos_turno.get('empleada', 'N/D')
    turno_lbl  = datos_turno.get('turno_label', '')
    fecha      = datos_turno.get('fecha_str', '')
    folio_z    = datos_turno.get('folio_z', 'N/D')
    ef         = datos_turno.get('efectivo_san', 0.0)
    tdc        = datos_turno.get('tarjeta_san', 0.0)
    gast       = datos_turno.get('gastos_monto', 0.0)
    gast_desc  = datos_turno.get('gastos_descripcion', '')
    sobre      = ef - gast
    deposito   = datos_turno.get('depositos_realizar', ef + tdc)
    pm_total   = datos_turno.get('total_pm_efectivo', 0.0)

    lineas = [
        f'{negocio}',
        f'Cierre de turno {turno_lbl} — {fecha}',
        '',
        f'Empleada   : {empleada}',
        f'Folio Z    : {folio_z}',
        '',
        f'Efectivo   : ${ef:,.2f}',
        f'Tarjeta    : ${tdc:,.2f}',
    ]
    for _n, _v in (datos_turno.get('tarjetas_desglose') or {}).items():
        _t = str(_n).upper().replace('TARJETA', '').strip().title() or 'Tarjeta'
        lineas.append(f'  {_t:<9}: ${_v:,.2f}')
    if gast:
        desc_txt = f'  ({gast_desc})' if gast_desc else ''
        lineas.append(f'Gastos     : ${gast:,.2f}{desc_txt}')
    lineas += [
        f'A sobre    : ${sobre:,.2f}',
        f'Dep. total : ${deposito:,.2f}',
    ]
    if pm_total:
        lineas.append(f'PM efectivo: ${pm_total:,.2f}')
    lineas += [
        '',
        'Se adjunta el PDF de cierre.',
        '',
        f'— Sistema de Cierre de Caja · {negocio}',
    ]
    return '\n'.join(lineas)
