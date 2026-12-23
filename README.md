# Cierre de Caja para Japain SAN

Programa de cierre de turno para negocios que usan el punto de venta **Japain SAN**:
lee los cortes Z del journal (`.jrn`), las facturas CFDI del día (incluye la regla de
**facturas a personas morales en efectivo**), genera el PDF de cierre, imprime el
ticket de depósito y avisa por Telegram y correo.

No necesita librerías externas: solo **Python 3.10 o más nuevo, de 32 bits** (Japain lo requiere).

---

## Instalar en una PC nueva

1. Descarga **[INSTALAR.bat](https://raw.githubusercontent.com/camarena18-prog/cierre-caja-san/main/INSTALAR.bat)**
   (clic derecho → *Guardar enlace como…*).
2. Doble clic en `INSTALAR.bat`. Si Windows avisa "protegió su PC": *Más información → Ejecutar de todas formas*.
3. El instalador:
   - busca Python de 32 bits y, si no hay, instala Python 3.14 (32 bits) solo para ese usuario;
   - copia el programa a `C:\CierreCaja`;
   - abre el asistente de configuración (nombre del negocio, cortes Z, carpeta de SAN,
     impresora de tickets, banco, copiadoras, correo y Telegram);
   - crea el acceso directo **Cierre de Caja &lt;NEGOCIO&gt;** en el escritorio.

Opciones: `INSTALAR.bat -Destino D:\Cierre` · `-SinConfigurar` · `-SinAccesoDirecto`.

## Archivos de la carpeta del programa

| Archivo | Para qué |
|---|---|
| `ABRIR_CIERRE_CAJA.bat` | Abre el programa (lo usa el acceso directo) |
| `CONFIGURAR.bat` | Cambiar los datos del negocio (Enter = dejar igual) |
| `CONFIGURAR_TELEGRAM.bat` | Asistente de Telegram |
| `ACTUALIZAR.bat` | Buscar e instalar la versión nueva a mano |
| `REVERTIR_ACTUALIZACION.bat` | Regresar a la versión anterior |
| `REGENERAR_PDFS.bat` | Rehacer PDF de cierre desde los JSON |

Dentro del programa: **🖨 Reimprimir ticket guardado** imprime de nuevo el ticket de
depósito exactamente como se generó (con sus gastos), marcado como *REIMPRESIÓN*, aunque
se haya cerrado el programa. Al salir (botón **🚪 Salir** o la X) avisa si falta generar
el cierre o imprimir el ticket.
| `config.py` | **Datos del negocio. No se sube a GitHub ni lo toca el actualizador.** |

## Telegram

Telegram no permite mandar mensajes a un número de teléfono: cada persona tiene que escribirle primero al bot.

1. En Telegram, buscar **@BotFather** → `/newbot` → copiar el token.
2. `CONFIGURAR_TELEGRAM.bat` → pegar el token.
3. Desde el celular de quien recibirá los cierres: abrir el enlace que muestra el asistente, **Iniciar** y mandar "hola".
4. El programa detecta el chat, manda un mensaje de prueba y lo guarda. Se pueden agregar varias personas.

## Modo de cortes Z (`MODO_CORTES` en config.py)

- `"dos"`: normalmente 2 cortes al día (mañana y tarde). Un solo corte antes de
  `HORA_LIMITE_MANANA` = MAÑANA; un solo corte después = ÚNICO (domingo/festivo).
- `"unico"`: normalmente 1 corte al día → ÚNICO. Si un día hay 2 cortes, se usa
  MAÑANA y TARDE. Si ya se hizo un ÚNICO y después hubo otro corte Z, el cierre
  TARDE solo lleva las facturas PM que no entraron en el ÚNICO.

La cajera siempre confirma su nombre y el turno antes de generar.

## Actualizaciones

Al abrir, el programa compara su `VERSION` con la de GitHub. Si hay una nueva:

- `ACTUALIZACION_AUTOMATICA = True` (default): la descarga e instala en segundo plano;
  se usa la próxima vez que se abra. Aparece un aviso amarillo en la barra superior.
- `False`: solo muestra el aviso con botón **Actualizar**.

Garantías del actualizador: solo reemplaza archivos de `programa/`; **nunca** toca
`config.py`, `python32.txt`, archivos `.json`/`.pdf` ni la carpeta de cierres; compila
todo antes de instalar (si algo tiene error, no instala nada); guarda respaldo en
`_respaldos/` (últimos 5) y se puede revertir.

### Publicar una versión nueva (para el administrador)

1. Cambiar el código dentro de `programa/`.
2. Subir el número en `VERSION` (ej. `2.0.0` → `2.0.1`).
3. Hacer *commit* y *push* a `main`. Las PC se actualizan al abrir el programa
   (GitHub puede tardar ~5 minutos en mostrar el `VERSION` nuevo).

## Configuración heredada (Viva Papelería)

Si en `config.py` falta una clave nueva, el programa usa el valor que tenía fijo
antes (impresoras Kyocera/Brother/Epson con sus IP, corte de mañana antes de las 15:00,
modo `"dos"`). Así la PC de Viva sigue igual al actualizar sin tocar su `config.py`.
Las claves disponibles y su explicación están en `programa/config_ejemplo.py`.
